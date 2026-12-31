"""API-level tests: search, ask, refusal, health, and the data endpoints behind them.

These run against the pinned three synthetic manuals in backend/eval/fixtures/manuals,
so they pass on a clean clone with no private data and do not change when real manuals
are added to backend/data/manuals.
"""
import json as _json

import pytest
from fastapi.testclient import TestClient

from app import db, trace


def ask(client, q, **kw):
    r = client.post("/api/ask", json={"question": q, **kw})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ health ----

def test_health_reports_corpus_and_policy(client):
    h = client.get("/api/health").json()
    assert h["ok"] is True
    assert h["retriever"] == "bm25"
    assert h["documents"] == 3
    assert h["chunks"] > 30
    assert h["llm"] == "none (retrieval-only)"
    # the abstention policy is reported, because "why did it refuse" starts here
    assert h["threshold"] == pytest.approx(2.2)
    assert 0 < h["coverage_gate"] < 1
    assert h["manuals_dir"].endswith("manuals")
    assert h["load_warnings"] == []


# ------------------------------------------------------------------ search ----

def test_search_returns_ranked_chunks_with_scores(client):
    r = client.get("/api/search", params={"q": "compressor does not unload"})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"]["status"] == "retrieved"
    assert body["decision"]["reason_code"] == "retrieval_ok"
    assert body["hits"], "expected at least one hit"
    top = body["hits"][0]
    assert top["doc_id"] == "MAN-CMP-01"
    assert top["page"] == 8
    scores = [h["score"] for h in body["hits"]]
    assert scores == sorted(scores, reverse=True), "hits must be best first"
    assert top["chunk_id"].startswith("MAN-CMP-01-p8")
    assert top["text"]


def test_search_reports_the_gate_that_refused(client):
    body = client.get("/api/search", params={"q": "what is the best recipe for chocolate cake"}).json()
    assert body["decision"]["status"] == "no_evidence"
    assert body["decision"]["reason_code"] in ("below_threshold", "low_query_coverage", "no_hits")


def test_search_validates_the_query(client):
    assert client.get("/api/search", params={"q": "ab"}).status_code == 422


def test_search_accepts_a_machine_and_prefers_its_manual(client):
    body = client.get("/api/search", params={"q": "oil sump temperature high", "machine_id": "M-23"}).json()
    assert body["hits"]
    assert body["hits"][0]["doc_id"] == "MAN-GBX-03"


# --------------------------------------------------------------------- ask ----

def test_ask_answers_from_the_shipped_manuals(client):
    a = ask(client, "The compressor discharge air temperature is above 110 degrees")["answer"]
    assert a["status"] in ("answered", "partial")
    assert a["reason_code"] in ("answered", "partial")
    assert a["causes"] and a["checks"]
    # the top cause is the discharge-temperature section of the compressor manual
    assert a["causes"][0]["source"]["doc_id"] == "MAN-CMP-01"
    assert a["causes"][0]["source"]["page"] == 3
    assert any(c["source"]["page"] == 3 for c in a["causes"])
    assert a["safety"] and any("lock" in s["text"].lower() or "isolate" in s["text"].lower()
                               for s in a["safety"])
    assert a["evidence"]["threshold"] == pytest.approx(2.2)


def test_ask_answers_a_pump_question_from_the_pump_manual(client):
    a = ask(client, "Pump sounds like it is pumping gravel and the flow is erratic")["answer"]
    assert a["status"] != "no_evidence"
    assert {c["source"]["doc_id"] for c in a["causes"]} == {"MAN-PMP-02"}
    assert any(c["source"]["page"] == 4 for c in a["causes"])


def test_ask_refuses_a_question_outside_the_manuals(client):
    a = ask(client, "What is the best recipe for chocolate cake")["answer"]
    assert a["status"] == "no_evidence"
    assert a["reason_code"] in ("below_threshold", "low_query_coverage", "no_hits")
    assert a["reason"] and not a["causes"] and not a["checks"] and not a["passages"]
    assert a["sources"] == []


def test_ask_refusal_carries_a_reason_code_and_a_trace_id(client):
    a = ask(client, "why is the gearbox warranty period so long")["answer"]
    assert a["status"] == "no_evidence"
    assert a["reason_code"] == "low_query_coverage"
    assert a["evidence"]["max_coverage"] < a["evidence"]["coverage_gate"]
    assert a["trace_id"] and len(a["trace_id"]) == 12


def test_ask_with_no_matching_words_reports_no_hits(client):
    a = ask(client, "How do I reset the password on the plant wifi router")["answer"]
    assert a["status"] == "no_evidence" and a["reason_code"] == "no_hits"


def test_ask_uses_the_machine_manual_when_one_is_selected(client):
    a = ask(client, "oil is leaking from the output shaft seal", machine_id="M-23")["answer"]
    assert a["status"] != "no_evidence"
    assert any(s["doc_id"] == "MAN-GBX-03" for s in a["sources"])


def test_ask_logs_the_retrieval_decision(client, tmp_path, monkeypatch):
    from app import config
    log = tmp_path / "decisions.jsonl"
    monkeypatch.setenv("MM_RETRIEVAL_LOG", str(log))
    config.reload()
    try:
        ask(client, "why is the gearbox warranty period so long")
        records = trace.read_records(log)
    finally:
        monkeypatch.undo()
        config.reload()
    assert records, "expected one decision record"
    rec = records[-1]
    assert rec["question"] == "why is the gearbox warranty period so long"
    assert rec["decision"] == "no_evidence"
    assert rec["reason_code"] == "low_query_coverage"
    assert rec["threshold"] == pytest.approx(2.2)
    assert rec["hits"] and {"chunk_id", "doc_id", "page", "score"} <= set(rec["hits"][0])
    assert rec["latency_ms"] >= 0
    assert rec["retriever"] == "bm25"


# -------------------------------------------------------- conversations etc. ----

def test_conversation_feedback_and_reports(client):
    r = ask(client, "compressor oil pressure below 2.5 bar")
    assert client.post("/api/feedback", json={"message_id": r["message_id"], "helpful": True}).status_code == 200
    conv = client.get(f"/api/conversations/{r['conversation_id']}").json()
    assert conv[0]["role"] == "user" and conv[1]["role"] == "assistant"
    assert conv[1]["content"]["reason_code"]
    assert client.post("/api/machines/M-21/report", json={"text": "Making a knocking noise"}).status_code == 200
    m = client.get("/api/machines/M-21").json()
    assert m["status"] == "attention" and "knocking" in m["open_issues"][0]
    assert client.post("/api/guides/MAN-CMP-01/report", json={"page": 2, "note": "Torque value looks wrong"}).status_code == 200


def test_guides_pages_and_home(client):
    guides = client.get("/api/guides").json()
    assert {g["id"] for g in guides} == {"MAN-CMP-01", "MAN-PMP-02", "MAN-GBX-03"}
    g = client.get("/api/guides/MAN-GBX-03").json()
    assert g["tools"] and g["sections"]
    kinds = {s["kind"] for s in g["sections"]}
    assert {"cause", "check", "safety"} <= kinds
    p = client.get("/api/docs/MAN-GBX-03/pages/2").json()
    assert p["sections"] and p["total_pages"] == 8
    assert client.get("/api/docs/MAN-GBX-03/pages/99").status_code == 404
    assert client.get("/api/home").status_code == 200
    assert client.get("/api/history").status_code == 200
    assert client.get("/api/machines").status_code == 200


def test_machines_point_at_shipped_manuals(client):
    machines = client.get("/api/machines").json()
    assert len(machines) == 4
    assert all(m["manual_details"] for m in machines)
    assert client.get("/api/machines/nope").status_code == 404


# --------------------------------------------------------------------- pdf ----

def test_pdf_passages_are_surfaced_with_page_numbers(tmp_path):
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    from pathlib import Path
    from app.docs import load_documents
    from app.retrieval import BM25Retriever
    from app.answer import build_answer
    pdf = tmp_path / "gearbox-oil-leak.pdf"
    c = reportlab.Canvas(str(pdf)); c.drawString(72, 760, "Inspect the output shaft seal for oil seepage when the gearbox runs warm."); c.save()
    import shutil
    for f in (Path(__file__).resolve().parent.parent / "data" / "manuals").glob("*.md"):
        shutil.copy(f, tmp_path)
    docs = load_documents(tmp_path)
    r = BM25Retriever([ch for d in docs.values() for ch in d.chunks])
    a = build_answer(r.search("gearbox oil leaking from seal", 5), docs, r.name)
    assert a["status"] in ("answered", "partial")
    assert a["passages"] and a["passages"][0]["source"]["page"] == 1
    assert a["passages"][0]["source"]["doc_id"] == "GEARBOX-OIL-LEAK"


def test_pdf_chunks_are_small():
    from app.docs import _windows
    long = "Alignment matters. " * 400 + "x" * 3000
    ws = _windows(long)
    assert len(ws) > 5 and max(len(w) for w in ws) < 1200


# -------------------------------------------------- question outside the docs ----

def test_question_outside_the_documents_is_refused(tmp_path):
    import shutil
    from pathlib import Path
    from app.docs import load_documents
    from app.retrieval import BM25Retriever
    from app.answer import build_answer
    shutil.copy(Path(__file__).resolve().parent.parent / "eval" / "fixtures" / "manuals" / "MAN-CMP-01.md", tmp_path)
    docs = load_documents(tmp_path)
    r = BM25Retriever([c for d in docs.values() for c in d.chunks])
    q = "How do I replace the turbocharger on a diesel truck"
    assert build_answer(r.search(q, 10), docs, r.name, q)["status"] == "no_evidence"
    q2 = "compressor discharge temperature is high"
    assert build_answer(r.search(q2, 10), docs, r.name, q2)["status"] != "no_evidence"


# ---------- LLM layer (model is mocked; no network) ----------
from app import llm

PASSAGES = [
    {"text": "The maximum allowed eccentricity for a complete shaft turn should not exceed 0.03 mm when alignment is made with dial gauges.",
     "source": {"chunk_id": "a", "doc_id": "WEG", "doc_title": "Weg Motors", "page": 32, "section": "Page 32"}},
    {"text": "Record readings in four positions: top, bottom, right and left, every 90 degrees.",
     "source": {"chunk_id": "b", "doc_id": "ABB", "doc_title": "Abb Motors", "page": 45, "section": "Page 45"}},
]


def fake(monkeypatch, reply):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "_call", lambda s, u: reply if isinstance(reply, str) else _json.dumps(reply))


def test_llm_good_answer(monkeypatch):
    fake(monkeypatch, {"answerable": True, "summary": "Align the shafts with dial gauges.",
                       "steps": [{"text": "Keep eccentricity under 0.03 mm per turn.", "passages": [1]},
                                 {"text": "Record readings at 90 degree positions.", "passages": [2]}]})
    r = llm.summarize("how to align", PASSAGES)
    assert r["answerable"] and len(r["steps"]) == 2 and r["steps"][0]["sources"][0]["page"] == 32


def test_llm_rejects_invented_number(monkeypatch):
    fake(monkeypatch, {"answerable": True, "summary": "ok",
                       "steps": [{"text": "Keep eccentricity under 0.05 mm.", "passages": [1]}]})
    with pytest.raises(llm.LLMError):
        llm.summarize("how to align", PASSAGES)


def test_llm_rejects_bad_citation(monkeypatch):
    fake(monkeypatch, {"answerable": True, "summary": "ok", "steps": [{"text": "Do a thing.", "passages": [9]}]})
    with pytest.raises(llm.LLMError):
        llm.summarize("q", PASSAGES)
    fake(monkeypatch, {"answerable": True, "summary": "ok", "steps": [{"text": "Do a thing.", "passages": []}]})
    with pytest.raises(llm.LLMError):
        llm.summarize("q", PASSAGES)


def test_llm_not_answerable_and_garbage(monkeypatch):
    fake(monkeypatch, {"answerable": False, "summary": "The passages do not say."})
    assert llm.summarize("q", PASSAGES)["answerable"] is False
    fake(monkeypatch, "not json at all")
    with pytest.raises(llm.LLMError):
        llm.summarize("q", PASSAGES)


def test_enrich_never_raises_and_skips_when_off(monkeypatch):
    base = {"status": "partial", "passages": PASSAGES}
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert "ai" not in llm.enrich(dict(base), "q") and "ai_error" not in llm.enrich(dict(base), "q")
    def boom(s, u): raise llm.LLMError("Gemini returned HTTP 429 (rate limit reached, try again in a minute).")
    monkeypatch.setenv("GEMINI_API_KEY", "test"); monkeypatch.setattr(llm, "_call", boom)
    out = llm.enrich(dict(base), "q")
    assert "ai" not in out and "429" in out["ai_error"]
    assert "ai" not in llm.enrich({"status": "no_evidence", "passages": PASSAGES}, "q")
