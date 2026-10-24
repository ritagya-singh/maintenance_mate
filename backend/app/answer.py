"""Builds a source-grounded answer from retrieved chunks. No LLM involved (llm.py may add a validated summary on top).

Every cause, check and safety item is copied from a retrieved passage and carries its
citation. Nothing here invents technical content. If evidence is weak, say so.
"""
from __future__ import annotations
from .docs import Chunk, Document
from .retrieval import coverage

LEAD = ("I can help you investigate this. If the machine is behaving abnormally, keep a safe "
        "distance and follow your site's shutdown and isolation procedure before inspecting it.")

NO_EVIDENCE = ("I could not find this in the maintenance documents I have, so I won't guess. "
               "Please ask your maintenance supervisor or a qualified engineer, and tell them "
               "what you have already observed.")

MIN_SCORE = {"bm25": 2.2, "embedding": 0.30}


def _src(c: Chunk) -> dict:
    return {"chunk_id": c.chunk_id, "doc_id": c.doc_id, "doc_title": c.doc_title,
            "page": c.page, "section": c.section}


def _split_cause(item: str) -> tuple[str, str]:
    if " — " in item:
        a, b = item.split(" — ", 1)
        return a.strip(), b.strip()
    return item.strip(), ""


def build_answer(hits: list[tuple[Chunk, float]], docs: dict[str, Document], retriever_name: str, query: str = "") -> dict:
    threshold = MIN_SCORE.get(retriever_name, 2.2)
    if not hits or hits[0][1] < threshold:
        return {"status": "no_evidence", "lead": LEAD, "summary": NO_EVIDENCE, "causes": [],
                "checks": [], "passages": [], "safety": [], "escalate": [], "sources": []}

    if query and retriever_name == "bm25" and max(coverage(query, c.text) for c, _ in hits[:5]) < 0.5:
        return {"status": "no_evidence", "lead": LEAD, "summary": NO_EVIDENCE, "causes": [],
                "checks": [], "passages": [], "safety": [], "escalate": [], "sources": []}

    top = hits[0][1]
    kept = [(c, s) for c, s in hits if s >= 0.4 * top and c.kind in ("cause", "check")]
    # Untyped passages (e.g. from uploaded PDFs) are shown verbatim, never reinterpreted
    passages = [{"text": c.items[0], "source": _src(c)} for c, s in hits[:5]
                if s >= 0.4 * top and c.kind == "note" and c.section != "incident"]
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
        return {"status": "no_evidence", "lead": LEAD, "summary": NO_EVIDENCE, "causes": [],
                "checks": [], "passages": [], "safety": [], "escalate": [], "sources": []}

    status = "answered" if (top >= 1.6 * threshold and (causes or checks)) else "partial"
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
    return {"status": status, "lead": LEAD, "summary": summary, "causes": causes, "checks": checks, "passages": passages,
            "safety": safety, "escalate": escalate, "sources": sources}
