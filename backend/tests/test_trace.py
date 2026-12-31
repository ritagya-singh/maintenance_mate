"""The retrieval-decision log: one structured line per answer, and what is in it."""
import json

import pytest

from app import config, trace
from app.docs import Chunk


def _hits():
    return [
        (Chunk("MAN-CMP-01-p3-0", "MAN-CMP-01", "Reciprocating Air Compressor", 3,
               "Possible causes: high discharge air temperature", "cause", ["Fouled intercooler"], "x"), 6.5),
        (Chunk("MAN-CMP-01-p3-1", "MAN-CMP-01", "Reciprocating Air Compressor", 3,
               "Inspection steps: high discharge air temperature", "check", ["Clean the fins"], "y"), 4.0),
    ]


def test_build_record_has_the_fields_needed_to_debug_an_answer():
    decision = {"status": "answered", "reason_code": "answered",
                "causes": [1], "checks": [2], "passages": [], "safety": [3]}
    rec = trace.build_record(request_id="abc123", question="why is it hot",
                             retriever="bm25", hits=_hits(), threshold=2.2,
                             coverage_gate=0.5, decision=decision, latency_ms=12.34,
                             machine_id="M-21")
    assert rec["request_id"] == "abc123"
    assert rec["question"] == "why is it hot"
    assert rec["threshold"] == pytest.approx(2.2)
    assert rec["top_score"] == pytest.approx(6.5)
    assert rec["decision"] == "answered" and rec["reason_code"] == "answered"
    assert rec["hits"][0] == {"chunk_id": "MAN-CMP-01-p3-0", "doc_id": "MAN-CMP-01",
                              "page": 3, "kind": "cause", "score": 6.5}
    assert rec["answer_items"] == {"causes": 1, "checks": 1, "passages": 0, "safety": 1}
    assert rec["machine_id"] == "M-21"
    assert rec["latency_ms"] == pytest.approx(12.3)


def test_records_are_written_as_json_lines(tmp_path, monkeypatch):
    log = tmp_path / "logs" / "retrieval.jsonl"
    monkeypatch.setenv("MM_RETRIEVAL_LOG", str(log))
    config.reload()
    try:
        rec = trace.build_record(request_id="r1", question="q", retriever="bm25", hits=_hits(),
                                 threshold=2.2, coverage_gate=0.5,
                                 decision={"status": "answered", "reason_code": "answered"},
                                 latency_ms=1.0)
        assert trace.log_decision(rec) == log
        lines = log.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        assert json.loads(lines[0])["request_id"] == "r1"
        assert trace.read_records(log)[0]["question"] == "q"
    finally:
        monkeypatch.undo()
        config.reload()


def test_logging_can_be_switched_off(tmp_path, monkeypatch):
    log = tmp_path / "off.jsonl"
    monkeypatch.setenv("MM_RETRIEVAL_LOG", str(log))
    monkeypatch.setenv("MM_LOG_DISABLED", "1")
    config.reload()
    try:
        rec = trace.build_record(request_id="r2", question="q", retriever="bm25", hits=[],
                                 threshold=2.2, coverage_gate=0.5,
                                 decision={"status": "no_evidence", "reason_code": "no_hits"},
                                 latency_ms=0.1)
        assert trace.log_decision(rec) is None
        assert not log.exists()
    finally:
        monkeypatch.undo()
        config.reload()


def test_read_records_on_a_missing_file_is_empty(tmp_path):
    assert trace.read_records(tmp_path / "absent.jsonl") == []


def test_a_broken_line_does_not_break_reading(tmp_path):
    log = tmp_path / "partial.jsonl"
    log.write_text('{"request_id": "ok"}\n{"request_id": \n', encoding="utf-8")
    records = trace.read_records(log)
    assert [r["request_id"] for r in records] == ["ok"]
