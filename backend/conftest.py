"""Test bootstrap for the backend.

Runs before any test module, so it can put `backend/` on sys.path (the tests import
`app.*` and `eval.*`) and point the service at the manuals that ship with the repo.
A clean clone needs no environment variables and no manual setup:

    cd backend && pytest -q

The corpus the tests read is the pinned copy in eval/fixtures/manuals, so adding or
removing real manuals in data/manuals cannot change the result of a test run.

Two paths are redirected so a test run never writes into the repository:

  MM_DB            a temporary SQLite file, set per test in tests/conftest.py
  MM_RETRIEVAL_LOG a temporary JSONL file, set here for the whole session
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

# The suite runs against the pinned sample corpus in eval/fixtures/manuals, not against
# data/manuals: those files are the service's corpus and you are expected to replace the
# samples with real manuals, which must not change what the tests assert.
os.environ.setdefault("MANUALS_DIR", str(BACKEND / "eval" / "fixtures" / "manuals"))
os.environ.setdefault(
    "MM_RETRIEVAL_LOG",
    str(Path(tempfile.mkdtemp(prefix="mm-test-log-")) / "retrieval.jsonl"),
)
# The tests must never reach a real model: no key unless a test sets one itself.
os.environ["GEMINI_API_KEY"] = ""
