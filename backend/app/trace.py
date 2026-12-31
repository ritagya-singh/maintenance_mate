"""One structured line per retrieval decision, so a bad answer can be explained later.

Every /api/ask writes one JSON object to the log: the question, the retrieved chunks
with their ids and scores, the threshold in force, the decision, the reason code and
the outcome. That is enough to answer the three questions that come up when a
technician says the answer was wrong:

  * did retrieval find the right page at all (look at the chunk ids and scores),
  * did the threshold cut it (compare top_score with threshold),
  * or did the answer builder drop it (look at reason_code and the item counts).

Format: one JSON object per line (JSON Lines). Append-only, safe to tail:

    tail -f backend/logs/retrieval.jsonl | python -m json.tool --json-lines

The path and the on/off switch are in config (logging.path, logging.enabled), so a
deployment can point the log at a mounted volume and a test run can turn it off.

Logging never raises: a full disk must not turn a refusal into a 500.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import config

_LOCK = threading.Lock()


def new_request_id() -> str:
    return uuid.uuid4().hex[:12]


def build_record(
    *,
    request_id: str,
    question: str,
    retriever: str,
    hits: list[tuple],
    threshold: float,
    coverage_gate: float,
    decision: dict,
    latency_ms: float,
    machine_id: str | None = None,
    source: str = "ask",
    extra: dict | None = None,
) -> dict:
    """Assemble the log record. `hits` is [(Chunk, score)], `decision` a build_answer result."""
    now = datetime.now(timezone.utc)
    record = {
        "ts": now.isoformat(timespec="milliseconds"),
        "request_id": request_id,
        "source": source,
        "question": question,
        "machine_id": machine_id,
        "retriever": retriever,
        "threshold": round(float(threshold), 4),
        "coverage_gate": round(float(coverage_gate), 3),
        "top_score": round(float(hits[0][1]), 4) if hits else None,
        "n_hits": len(hits),
        "hits": [
            {
                "chunk_id": c.chunk_id,
                "doc_id": c.doc_id,
                "page": c.page,
                "kind": c.kind,
                "score": round(float(s), 4),
            }
            for c, s in hits
        ],
        "decision": decision.get("status"),
        "reason_code": decision.get("reason_code"),
        "answer_items": {
            "causes": len(decision.get("causes") or []),
            "checks": len(decision.get("checks") or []),
            "passages": len(decision.get("passages") or []),
            "safety": len(decision.get("safety") or []),
        },
        "latency_ms": round(float(latency_ms), 1),
    }
    if extra:
        record.update(extra)
    return record


def log_path() -> Path:
    return config.log_path()


def log_decision(record: dict) -> Path | None:
    """Append one record. Returns the path written, or None when logging is off."""
    if not config.logging_enabled():
        return None
    path = log_path()
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
        return path
    except OSError:      # never break the request because the log could not be written
        return None


def read_records(path: Path | None = None, limit: int = 100) -> list[dict]:
    """Read the most recent records, oldest first. Missing file means no records."""
    path = Path(path) if path is not None else log_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue        # a half-written last line is not worth crashing over
    return out


def timed() -> float:
    """Start a monotonic timer for latency_ms."""
    return time.perf_counter()
