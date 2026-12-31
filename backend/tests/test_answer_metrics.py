"""Answer-level metrics: citation support, page correctness, overlap, aggregation."""
import sys
from pathlib import Path

import pytest

from app.docs import Chunk

EVAL = Path(__file__).resolve().parent.parent / "eval"
if str(EVAL) not in sys.path:
    sys.path.insert(0, str(EVAL))

import answer_metrics  # noqa: E402


CAUSE = Chunk("MAN-CMP-01-p3-0", "MAN-CMP-01", "Reciprocating Air Compressor", 3,
              "Possible causes: high discharge air temperature", "cause",
              ["Fouled intercooler — dust on the fins stops heat transfer"], "x")
CHECK = Chunk("MAN-CMP-01-p3-1", "MAN-CMP-01", "Reciprocating Air Compressor", 3,
              "Inspection steps: high discharge air temperature", "check",
              ["Clean the intercooler and aftercooler fins with low-pressure air"], "y")
CHUNKS = {c.chunk_id: c for c in (CAUSE, CHECK)}


def _source(chunk):
    return {"chunk_id": chunk.chunk_id, "doc_id": chunk.doc_id, "doc_title": chunk.doc_title,
            "page": chunk.page, "section": chunk.section}


def _answer(causes=None, checks=None, passages=None):
    return {"status": "answered", "reason_code": "answered",
            "causes": causes if causes is not None else [
                {"title": "Fouled intercooler", "why": "dust on the fins stops heat transfer", "source": _source(CAUSE)}],
            "checks": checks if checks is not None else [
                {"step": "Clean the intercooler and aftercooler fins with low-pressure air", "source": _source(CHECK)}],
            "passages": passages or [], "safety": [], "escalate": []}


def test_every_item_traces_to_its_chunk():
    support = answer_metrics.citation_support(_answer(), CHUNKS)
    assert support["total"] == 2 and support["supported"] == 2
    assert support["unsupported"] == []


def test_cross_document_items_are_counted():
    other = Chunk("MAN-GBX-03-p3-0", "MAN-GBX-03", "Helical Gearbox", 3,
                  "Possible causes: high oil sump temperature", "cause",
                  ["Overfilled sump — excess oil heats up"], "z")
    answer = _answer()
    answer["causes"] = answer["causes"] + [
        {"title": "Overfilled sump", "why": "excess oil heats up", "source": _source(other)}]
    chunks = dict(CHUNKS, **{other.chunk_id: other})
    row = answer_metrics.evaluate_answer_row(answer, {"expect": "answer", "doc": "MAN-CMP-01", "_pages": {3}},
                                             chunks, "Fouled intercooler. Dust on the fins stops heat transfer.")
    assert row["cross_document_items"] == 1
    assert row["answer_correct"] is True      # traceable, so not a citation failure


def test_a_fabricated_claim_is_caught():
    bad = _answer(causes=[{"title": "Fouled intercooler", "why": "replace the whole compressor head",
                           "source": _source(CAUSE)}])
    support = answer_metrics.citation_support(bad, CHUNKS)
    assert support["supported"] == 1
    assert len(support["unsupported"]) == 1
    assert "not found in cited chunk" in support["unsupported"][0]["reason"]


def test_a_wrong_chunk_id_is_caught():
    wrong = _answer(checks=[{"step": "Clean the intercooler and aftercooler fins with low-pressure air",
                             "source": {"chunk_id": "NOPE-p9-9", "doc_id": "NOPE", "doc_title": "Nope", "page": 9}}])
    support = answer_metrics.citation_support(wrong, CHUNKS)
    assert "not in the corpus" in support["unsupported"][0]["reason"]


def test_page_correct_needs_the_right_page():
    assert answer_metrics.page_correct(_answer(), "MAN-CMP-01", {3}) is True
    assert answer_metrics.page_correct(_answer(), "MAN-CMP-01", {4}) is False
    assert answer_metrics.page_correct(_answer(), "MAN-PMP-02", {3}) is False


def test_evidence_recall_counts_the_gold_page_words():
    gold = "Fouled intercooler. Dust and oil film on the fins stop heat transfer."
    assert answer_metrics.evidence_recall(_answer(), gold) > 0.5
    assert answer_metrics.evidence_recall(_answer(), "cavitation suction strainer npsh margin") < 0.2


def test_answer_row_and_summary():
    rows = [
        answer_metrics.evaluate_answer_row(_answer(), {"expect": "answer", "doc": "MAN-CMP-01", "_pages": {3}},
                                           CHUNKS, "Fouled intercooler. Dust on the fins stops heat transfer."),
        answer_metrics.evaluate_answer_row({"status": "no_evidence", "reason_code": "below_threshold",
                                            "causes": [], "checks": [], "passages": [], "safety": [], "escalate": []},
                                           {"expect": "refuse"}, CHUNKS, ""),
    ]
    summary = answer_metrics.summarise(rows)
    assert summary["answer_accuracy"] == pytest.approx(1.0)
    assert summary["citation_support"] == pytest.approx(1.0)
    assert summary["unsupported_claims"] == 0
    assert summary["refusal_rate"] == pytest.approx(1.0)
    assert summary["overclaim_rate"] == pytest.approx(0.0)


def test_overclaim_is_counted():
    answered = _answer()
    row = answer_metrics.evaluate_answer_row(answered, {"expect": "refuse"}, CHUNKS, "")
    assert row["overclaim"] is True
    assert answer_metrics.summarise([row])["overclaim_rate"] == pytest.approx(1.0)
