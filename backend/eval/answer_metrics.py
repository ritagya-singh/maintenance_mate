"""Answer-level metrics: is the answer right, given the evidence it cited?

The retrieval metrics in metrics.py answer "was the right page retrieved". They say
nothing about the answer built from that page: whether each claim in it can be traced
to the page it cites, and whether the answer covers what the gold page actually says.
That is what this module measures. It is deliberately deterministic, so the number is
reproducible on a CPU with no API key:

  citation_support   every cause / check / safety line / passage in the answer must be
                     a verbatim substring of the chunk it cites. A fabricated or
                     mis-attributed item fails, and the failing item is returned so the
                     error analysis can show it.

  page_correct       at least one cited source is the labelled document and page.

  answer_correct     page_correct AND every item citation-supported AND the system did
                     not refuse. This is the strict answer-level accuracy.

  cross_document_items  answer items whose document differs from the top-ranked cited
                     document. The answer builder keeps every cause scoring above 40
                     percent of the top hit, so a related manual can contribute a cause
                     that is traceable but irrelevant to this machine. Reported, not
                     hidden: it is the cost of that rule.

  evidence_recall    share of the gold page's content words that appear in the answer.
                     A coarse overlap judge used as a fallback when no model is
                     available: it catches the case where the right page is cited but
                     the answer only quotes a neighbouring section of it. Above
                     `overlap_threshold` (default 0.5) the answer counts as covering
                     the page.

`llm_judge` is the optional second opinion (needs GEMINI_API_KEY and is off by
default). It never changes the deterministic numbers; it adds a `judge` column.
"""
from __future__ import annotations

import re

__all__ = [
    "normalise", "content_words", "citation_support", "page_correct",
    "evidence_recall", "answer_items", "evaluate_answer_row", "summarise",
]

WORD = re.compile(r"[a-z0-9]+")
STOP = set("""a an and are as at be been but by can could did do does for from had has have how i if
in into is it its me my no not of on or our should so than that the their them then there these they
this to was were what when where which who why will with would you your""".split())


def normalise(text: str) -> str:
    """Lowercase, collapse whitespace, drop trailing punctuation. For substring checks."""
    text = re.sub(r"\s+", " ", (text or "")).strip().lower()
    return text.strip(" .;:,")


def content_words(text: str) -> set[str]:
    return {w for w in WORD.findall((text or "").lower()) if w not in STOP and len(w) > 2}


def answer_items(answer: dict) -> list[dict]:
    """Every cited item in the answer, in one list: {kind, text, source}."""
    items = []
    for cause in answer.get("causes") or []:
        # the parser splits "Title — explanation", so rejoin with the same separator to
        # keep the item a verbatim substring of the chunk it cites
        text = cause.get("title", "") + ((" — " + cause["why"]) if cause.get("why") else "")
        items.append({"kind": "cause", "text": text, "source": cause.get("source", {})})
    for check in answer.get("checks") or []:
        items.append({"kind": "check", "text": check.get("step", ""), "source": check.get("source", {})})
    for passage in answer.get("passages") or []:
        items.append({"kind": "passage", "text": passage.get("text", ""), "source": passage.get("source", {})})
    for safety in answer.get("safety") or []:
        items.append({"kind": "safety", "text": safety.get("text", ""), "source": safety.get("source", {})})
    for esc in answer.get("escalate") or []:
        items.append({"kind": "escalate", "text": esc.get("text", ""), "source": esc.get("source", {})})
    return items


def _chunk_text(chunk) -> str:
    """The text a citation has to be traceable to: the chunk's items plus its heading."""
    parts = list(getattr(chunk, "items", []) or [])
    parts.append(getattr(chunk, "text", "") or "")
    return " || ".join(parts)


def citation_support(answer: dict, chunks_by_id: dict) -> dict:
    """Check every item against the chunk it cites.

    Returns {'total', 'supported', 'unsupported': [ {kind, text, reason} ]}.
    """
    supported, unsupported = 0, []
    items = answer_items(answer)
    for item in items:
        cid = (item["source"] or {}).get("chunk_id")
        chunk = chunks_by_id.get(cid)
        if chunk is None:
            unsupported.append({"kind": item["kind"], "text": item["text"],
                                "reason": f"cited chunk {cid!r} is not in the corpus"})
            continue
        haystack = normalise(_chunk_text(chunk))
        needle = normalise(item["text"])
        if not needle:
            unsupported.append({"kind": item["kind"], "text": item["text"], "reason": "empty item"})
        elif needle in haystack:
            supported += 1
        else:
            unsupported.append({"kind": item["kind"], "text": item["text"],
                                "reason": f"text not found in cited chunk {cid}"})
    return {"total": len(items), "supported": supported, "unsupported": unsupported}


def page_correct(answer: dict, doc: str, pages: set[int]) -> bool:
    """True when some cited source is the labelled document and page."""
    doc = (doc or "").lower()
    for item in answer_items(answer):
        src = item["source"] or {}
        hay = f"{src.get('doc_id', '')} {src.get('doc_title', '')}".lower()
        if doc and doc in hay and src.get("page") in pages:
            return True
    return False


def evidence_recall(answer: dict, gold_text: str) -> float:
    """Share of the gold page's content words that the answer actually mentions."""
    gold = content_words(gold_text)
    if not gold:
        return float("nan")
    said = content_words(" ".join(i["text"] for i in answer_items(answer)))
    return len(gold & said) / len(gold)


def evaluate_answer_row(answer: dict, row: dict, chunks_by_id: dict, gold_text: str,
                        overlap_threshold: float = 0.5) -> dict:
    """All the answer-level facts about one question."""
    support = citation_support(answer, chunks_by_id)
    items = answer_items(answer)
    top_doc = (items[0]["source"] or {}).get("doc_id") if items else None
    cross_document = sum(1 for i in items if (i["source"] or {}).get("doc_id") != top_doc)
    refused = answer.get("status") == "no_evidence"
    if row["expect"] == "refuse":
        return {
            "expect": "refuse",
            "status": answer.get("status"),
            "reason_code": answer.get("reason_code"),
            "refused": refused,
            "overclaim": not refused,
            "page_correct": None,
            "citation_total": support["total"],
            "citation_supported": support["supported"],
            "cross_document_items": cross_document,
            "unsupported": support["unsupported"],
            "evidence_recall": None,
            "covers_page": None,
            "answer_correct": refused,
        }
    correct_page = page_correct(answer, row.get("doc", ""), row.get("_pages", set()))
    recall = evidence_recall(answer, gold_text) if gold_text else float("nan")
    return {
        "expect": "answer",
        "status": answer.get("status"),
        "reason_code": answer.get("reason_code"),
        "refused": refused,
        "overclaim": False,
        "page_correct": correct_page,
        "citation_total": support["total"],
        "citation_supported": support["supported"],
        "cross_document_items": cross_document,
        "unsupported": support["unsupported"],
        "evidence_recall": recall,
        "covers_page": (recall >= overlap_threshold) if recall == recall else None,
        "answer_correct": bool(correct_page and support["supported"] == support["total"]
                               and support["total"] > 0 and not refused),
    }


def summarise(rows: list[dict]) -> dict:
    """Aggregate per-question facts into the numbers that go in the README."""
    ans = [r for r in rows if r["expect"] == "answer"]
    ref = [r for r in rows if r["expect"] == "refuse"]
    total_items = sum(r["citation_total"] for r in rows)
    supported = sum(r["citation_supported"] for r in rows)
    recalls = [r["evidence_recall"] for r in ans if r["evidence_recall"] is not None]
    return {
        "n": len(rows),
        "n_answer": len(ans),
        "n_refuse": len(ref),
        "answer_accuracy": (sum(r["answer_correct"] for r in ans) / len(ans)) if ans else float("nan"),
        "page_correct": (sum(bool(r["page_correct"]) for r in ans) / len(ans)) if ans else float("nan"),
        "citation_support": (supported / total_items) if total_items else float("nan"),
        "unsupported_claims": total_items - supported,
        "answer_items": total_items,
        "cross_document_items": sum(r["cross_document_items"] for r in rows),
        "mean_evidence_recall": (sum(recalls) / len(recalls)) if recalls else float("nan"),
        "covers_page": (sum(bool(r["covers_page"]) for r in ans) / len(ans)) if ans else float("nan"),
        "refusal_rate": (sum(r["refused"] for r in ref) / len(ref)) if ref else float("nan"),
        "overclaim_rate": (sum(r["overclaim"] for r in ref) / len(ref)) if ref else float("nan"),
        "refused_but_answerable": sum(1 for r in ans if r["refused"]),
    }
