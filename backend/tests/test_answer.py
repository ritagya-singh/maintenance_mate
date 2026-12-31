"""The abstention policy: every way it can refuse, and the code it refuses with."""
import pytest

from app import config
from app.answer import REASONS, build_answer, evaluate_evidence
from app.docs import load_documents
from app.retrieval import BM25Retriever


@pytest.fixture(scope="module")
def corpus(corpus_dir):
    docs = load_documents(corpus_dir)
    retriever = BM25Retriever([c for d in docs.values() for c in d.chunks])
    return docs, retriever


def test_no_documents_is_its_own_reason(corpus):
    docs, retriever = corpus
    a = build_answer([], {}, "bm25", "anything at all")
    assert a["status"] == "no_evidence" and a["reason_code"] == "no_documents"
    assert a["reason"] == REASONS["no_documents"]


def test_no_hits_is_its_own_reason(corpus):
    docs, _ = corpus
    a = build_answer([], docs, "bm25", "anything at all")
    assert a["reason_code"] == "no_hits"


def test_below_threshold_is_its_own_reason(corpus):
    docs, retriever = corpus
    hits = retriever.search("compressor will not unload", k=5)
    a = build_answer(hits, docs, "bm25", "compressor will not unload", threshold=999.0)
    assert a["status"] == "no_evidence" and a["reason_code"] == "below_threshold"
    assert a["evidence"]["top_score"] < 999.0


def test_low_query_coverage_is_its_own_reason(corpus):
    docs, retriever = corpus
    hits = retriever.search("compressor discharge temperature high", k=5)
    a = build_answer(hits, docs, "bm25", "chocolate cake recipe with buttercream")
    assert a["status"] == "no_evidence" and a["reason_code"] == "low_query_coverage"
    assert a["evidence"]["gate_applied"] is True
    assert a["evidence"]["max_coverage"] < config.coverage_gate()


def test_the_coverage_gate_can_be_switched_off(corpus):
    docs, retriever = corpus
    hits = retriever.search("compressor discharge temperature high", k=5)
    a = build_answer(hits, docs, "bm25", "chocolate cake recipe with buttercream", coverage_gate=0)
    assert a["reason_code"] != "low_query_coverage"


def test_no_answerable_sections_is_its_own_reason(corpus):
    docs, _ = corpus
    safety = next(c for c in docs["MAN-CMP-01"].chunks if c.kind == "safety")
    a = build_answer([(safety, 50.0)], docs, "bm25", "compressor safety")
    assert a["status"] == "no_evidence" and a["reason_code"] == "no_answerable_sections"


def test_answered_answer_is_fully_cited(corpus):
    docs, retriever = corpus
    q = "compressor will not unload when the receiver is full"
    a = build_answer(retriever.search(q, k=10), docs, "bm25", q)
    assert a["status"] == "answered" and a["reason_code"] == "answered"
    assert a["causes"] and a["checks"] and a["safety"]
    chunk_ids = {c.chunk_id for d in docs.values() for c in d.chunks}
    for item in a["causes"] + a["checks"] + a["safety"] + a["passages"]:
        assert item["source"]["chunk_id"] in chunk_ids
        assert item["source"]["page"] >= 1


def test_evaluate_evidence_matches_build_answer(corpus):
    docs, retriever = corpus
    q = "what is the best recipe for chocolate cake"
    hits = retriever.search(q, k=5)
    ev = evaluate_evidence(hits, "bm25", q, n_documents=len(docs))
    a = build_answer(hits, docs, "bm25", q)
    assert ev["reason_code"] == a["reason_code"]


def test_threshold_comes_from_config(corpus):
    assert config.min_score("bm25") == pytest.approx(2.2)
    assert config.min_score("embedding") == pytest.approx(0.30)
    # an unknown retriever falls back to the lexical cutoff instead of answering everything
    assert config.min_score("mystery") == pytest.approx(2.2)
    docs, retriever = corpus
    hits = retriever.search("gearbox whining", k=5)
    a = build_answer(hits, docs, "bm25", "gearbox whining")
    assert a["evidence"]["threshold"] == pytest.approx(config.min_score("bm25"))


def test_partial_status_when_evidence_is_thin(corpus):
    docs, retriever = corpus
    q = "gearbox oil leaking from seal"
    hits = retriever.search(q, k=5)
    top = hits[0][1]
    # set the threshold just under the top score: above it, but not 1.6x above it
    a = build_answer(hits, docs, "bm25", q, threshold=top * 0.9)
    assert a["status"] == "partial" and a["reason_code"] == "partial"
    assert "weak" in a["summary"].lower()
