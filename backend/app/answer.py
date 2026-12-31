"""Builds a source-grounded answer from retrieved chunks.

No LLM is involved here (llm.py may add a validated summary on top). Every cause,
check and safety item is copied from a retrieved passage and carries its citation.
Nothing here invents technical content. If evidence is weak, the function refuses,
and it says *why* it refused in a reason code the API, the log and the evaluation
can all read.
"""
from __future__ import annotations

from . import config
from .docs import Chunk, Document
from .retrieval import coverage

LEAD = ("I can help you investigate this. If the machine is behaving abnormally, keep a safe "
        "distance and follow your site's shutdown and isolation procedure before inspecting it.")

NO_EVIDENCE = ("I could not find this in the maintenance documents I have, so I won't guess. "
               "Please ask your maintenance supervisor or a qualified engineer, and tell them "
               "what you have already observed.")

# Retrievers whose scores are lexical, and so need the query-coverage gate as well.
LEXICAL_RETRIEVERS = {"bm25", "mm_bm25"}

# Every way this module can decline to answer, with the action that follows from it.
# The code is the contract (stable, machine-readable); the text is what a technician
# or a maintainer reads.
REASONS = {
    "no_documents": ("No manuals are loaded, so nothing can be answered. Put .md or .pdf "
                     "manuals in the manuals folder and restart."),
    "no_hits": ("The retriever found no passage containing any word of the question. "
                "Rephrase with the machine or component name as the manual uses it."),
    "below_threshold": ("The best matching passage scored below the abstention threshold, so "
                        "the evidence is too weak to answer from."),
    "low_query_coverage": ("Too few of the question's words appear in the best passages, so "
                           "the match is probably coincidental."),
    "no_answerable_sections": ("Passages scored above the threshold but none of them held a "
                               "cause, a check or a quotable passage, so there is nothing "
                               "source-grounded to show."),
    "answered": "The documents contain evidence for this question.",
    "partial": ("The evidence is thin: the top match is only just above the threshold, so the "
                "answer is a starting point that must be confirmed by a qualified person."),
}


def _evidence(threshold: float, coverage_gate: float, hits: list[tuple[Chunk, float]],
              max_coverage: float | None, gate_applied: bool) -> dict:
    return {
        "threshold": round(float(threshold), 4),
        "coverage_gate": round(float(coverage_gate), 3),
        "gate_applied": gate_applied,
        "top_score": round(float(hits[0][1]), 4) if hits else None,
        "max_coverage": None if max_coverage is None else round(float(max_coverage), 3),
        "n_hits": len(hits),
    }


def _refusal(code: str, evidence: dict) -> dict:
    return {"status": "no_evidence", "reason_code": code, "reason": REASONS[code],
            "lead": LEAD, "summary": NO_EVIDENCE, "causes": [], "checks": [], "passages": [],
            "safety": [], "escalate": [], "sources": [], "evidence": evidence}


def evaluate_evidence(hits: list[tuple[Chunk, float]], retriever_name: str, query: str = "",
                      threshold: float | None = None, coverage_gate: float | None = None,
                      n_documents: int | None = None) -> dict:
    """The abstention decision, on its own.

    Returns {'reason_code': None} when the evidence is good enough to build an answer,
    otherwise the code that says which gate refused. /api/search reports this without
    building a full answer, and build_answer uses the same function, so the two can
    never disagree.
    """
    if threshold is None:
        threshold = config.min_score(retriever_name)
    if coverage_gate is None:
        coverage_gate = config.coverage_gate()
    gate_applied = bool(query) and retriever_name in LEXICAL_RETRIEVERS

    max_cov = max((coverage(query, c.text) for c, _ in hits[:5]), default=None) if gate_applied else None
    evidence = _evidence(threshold, coverage_gate, hits, max_cov, gate_applied)

    code = None
    if n_documents == 0:
        code = "no_documents"
    elif not hits:
        code = "no_hits"
    elif hits[0][1] < threshold:
        code = "below_threshold"
    elif gate_applied and max_cov is not None and max_cov < coverage_gate:
        code = "low_query_coverage"
    evidence["reason_code"] = code
    return evidence


def _src(c: Chunk) -> dict:
    return {"chunk_id": c.chunk_id, "doc_id": c.doc_id, "doc_title": c.doc_title,
            "page": c.page, "section": c.section}


def _split_cause(item: str) -> tuple[str, str]:
    if " — " in item:
        a, b = item.split(" — ", 1)
        return a.strip(), b.strip()
    return item.strip(), ""


def build_answer(hits: list[tuple[Chunk, float]], docs: dict[str, Document], retriever_name: str,
                 query: str = "", threshold: float | None = None,
                 coverage_gate: float | None = None) -> dict:
    """Turn retrieved chunks into a cited answer, or refuse with a reason code.

    threshold:      override the configured cutoff (the evaluation sweeps this)
    coverage_gate:  override the query-coverage gate (None = configured value,
                    0 disables it)
    """
    evidence = evaluate_evidence(hits, retriever_name, query, threshold, coverage_gate,
                                 n_documents=len(docs))
    if evidence["reason_code"]:
        return _refusal(evidence["reason_code"], evidence)

    threshold = evidence["threshold"]
    top = hits[0][1]
    weak = config.weak_match_ratio()
    kept = [(c, s) for c, s in hits if s >= weak * top and c.kind in ("cause", "check")]
    # Untyped passages (e.g. from uploaded PDFs) are shown verbatim, never reinterpreted
    passages = [{"text": c.items[0], "source": _src(c)} for c, s in hits[:5]
                if s >= weak * top and c.kind == "note" and c.section != "incident"]
    causes, checks, used_docs = [], [], []
    for c, s in kept:
        if c.doc_id not in used_docs:
            used_docs.append(c.doc_id)
        if c.kind == "cause":
            for it in c.items:
                title, why = _split_cause(it)
                causes.append({"title": title, "why": why, "source": _src(c), "group": c.section})
        else:
            for it in c.items:
                checks.append({"step": it, "source": _src(c), "group": c.section})

    # Safety and escalation always come from the same documents as the answer
    safety, escalate = [], []
    for d in used_docs:
        for c in docs[d].chunks:
            if c.kind == "safety":
                safety += [{"text": it, "source": _src(c)} for it in c.items]
            elif c.kind == "escalate":
                escalate += [{"text": it, "source": _src(c)} for it in c.items]

    for p_ in passages:
        if p_["source"]["doc_id"] not in used_docs:
            used_docs.append(p_["source"]["doc_id"])
    if not causes and not checks and not passages:
        return _refusal("no_answerable_sections", evidence)

    strong = config.strong_match_factor()
    status = "answered" if (top >= strong * threshold and (causes or checks)) else "partial"
    titles = ", ".join(sorted({docs[d].title for d in used_docs}))
    found = []
    if causes: found.append(f"{len(causes)} possible cause{'s' if len(causes) != 1 else ''}")
    if checks: found.append(f"{len(checks)} recommended check{'s' if len(checks) != 1 else ''}")
    if passages: found.append(f"{len(passages)} relevant passage{'s' if len(passages) != 1 else ''}")
    summary = f"The documents contain {' and '.join(found)}. Source: {titles}."
    if status == "partial":
        summary = ("The match with your description is weak, so treat the points below as a starting "
                   "place only and confirm with a qualified person. " + summary)

    seen, sources = set(), []
    for item in causes + checks + safety + escalate + passages:
        s = item["source"]
        if s["chunk_id"] not in seen:
            seen.add(s["chunk_id"])
            sources.append(s)
    return {"status": status, "reason_code": status, "reason": REASONS[status],
            "lead": LEAD, "summary": summary, "causes": causes, "checks": checks,
            "passages": passages, "safety": safety, "escalate": escalate, "sources": sources,
            "evidence": evidence}
