import os
import pytest
from fastapi.testclient import TestClient
from app import db


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db.DB_PATH = tmp_path_factory.mktemp("d") / "t.db"
    from app.main import app
    with TestClient(app) as c:
        yield c


def ask(client, q, **kw):
    r = client.post("/api/ask", json={"question": q, **kw})
    assert r.status_code == 200
    return r.json()


def test_overheating_vibrating(client):
    a = ask(client, "The motor is overheating and vibrating")["answer"]
    assert a["status"] in ("answered", "partial")
    titles = " ".join(c["title"].lower() for c in a["causes"])
    assert "bearing" in titles and "airflow" in titles
    assert a["checks"] and a["safety"]
    assert all(i["source"]["page"] >= 1 and i["source"]["doc_id"] for i in a["causes"] + a["checks"])
    assert any("lockout" in s["text"].lower() for s in a["safety"])


def test_conveyor_stopping(client):
    a = ask(client, "The conveyor belt keeps stopping")["answer"]
    assert a["status"] != "no_evidence"
    assert {c["source"]["doc_id"] for c in a["causes"]} == {"MAN-CNV-02"}


def test_hydraulic(client):
    a = ask(client, "Hydraulic pressure is lower than normal")["answer"]
    assert a["status"] != "no_evidence"
    assert {c["source"]["doc_id"] for c in a["checks"]} == {"MAN-HYD-03"}


def test_unrelated_is_refused(client):
    a = ask(client, "What is the best recipe for chocolate cake")["answer"]
    assert a["status"] == "no_evidence" and not a["causes"] and not a["checks"]


def test_conversation_feedback_report(client):
    r = ask(client, "motor overheating")
    assert client.post("/api/feedback", json={"message_id": r["message_id"], "helpful": True}).status_code == 200
    conv = client.get(f"/api/conversations/{r['conversation_id']}").json()
    assert conv[0]["role"] == "user" and conv[1]["role"] == "assistant"
    assert client.post("/api/machines/M-02/report", json={"text": "Making a grinding noise"}).status_code == 200
    m = client.get("/api/machines/M-02").json()
    assert m["status"] == "attention" and "grinding" in m["open_issues"][0]
    assert client.post("/api/guides/MAN-MOT-01/report", json={"page": 2, "note": "Torque value looks wrong"}).status_code == 200


def test_pages_and_guides(client):
    g = client.get("/api/guides/MAN-HYD-03").json()
    assert g["tools"] and g["sections"]
    p = client.get("/api/docs/MAN-HYD-03/pages/2").json()
    assert p["sections"]
    assert client.get("/api/docs/MAN-HYD-03/pages/99").status_code == 404
    assert client.get("/api/home").status_code == 200
    assert client.get("/api/history").status_code == 200


def test_pdf_passages_are_surfaced(tmp_path):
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
    assert a["status"] == "partial" and a["passages"] and a["passages"][0]["source"]["page"] == 1


# ---------- LLM layer (model is mocked; no network) ----------
import json as _json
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


def test_pdf_chunks_are_small(tmp_path):
    from app.docs import _windows
    long = "Alignment matters. " * 400 + "x" * 3000
    ws = _windows(long)
    assert len(ws) > 5 and max(len(w) for w in ws) < 1200


def test_question_outside_the_documents_is_refused(tmp_path):
    import shutil
    from pathlib import Path
    from app.docs import load_documents
    from app.retrieval import BM25Retriever
    from app.answer import build_answer
    shutil.copy(Path(__file__).resolve().parent.parent / "data" / "manuals" / "motor-overheating-vibration.md", tmp_path)
    docs = load_documents(tmp_path)
    r = BM25Retriever([c for d in docs.values() for c in d.chunks])
    q = "Belt is running off to one side"
    assert build_answer(r.search(q, 10), docs, r.name, q)["status"] == "no_evidence"
    q2 = "my motor is heating what to do"
    assert build_answer(r.search(q2, 10), docs, r.name, q2)["status"] != "no_evidence"
