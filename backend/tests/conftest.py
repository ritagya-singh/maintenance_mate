"""Shared fixtures: a test client on a throwaway database, and the shipped corpus."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def corpus_dir() -> Path:
    """The pinned sample corpus, so the suite does not depend on data/manuals."""
    return BACKEND / "eval" / "fixtures" / "manuals"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A TestClient with its own SQLite file, so tests cannot see each other's rows."""
    from app import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def temp_config(monkeypatch):
    """Reload config around a test that changes environment variables."""
    from app import config

    config.reload()
    yield config
    monkeypatch.undo()
    config.reload()
