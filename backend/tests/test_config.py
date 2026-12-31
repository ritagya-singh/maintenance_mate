"""Settings: defaults, file overrides, environment overrides, and what they feed."""
import json

import pytest


def test_defaults_are_usable(temp_config):
    assert temp_config.min_score("bm25") == pytest.approx(2.2)
    assert temp_config.top_k() == 10
    assert 0 < temp_config.coverage_gate() < 1
    assert temp_config.retriever_name() == "bm25"
    assert temp_config.manuals_dir().name == "manuals"


def test_environment_overrides_the_threshold(temp_config, monkeypatch):
    monkeypatch.setenv("MIN_SCORE_BM25", "4.5")
    temp_config.reload()
    assert temp_config.min_score("bm25") == pytest.approx(4.5)
    assert temp_config.min_score("embedding") == pytest.approx(0.30)


def test_environment_overrides_the_retriever_and_depth(temp_config, monkeypatch):
    monkeypatch.setenv("RETRIEVER", "embedding")
    monkeypatch.setenv("MM_TOP_K", "4")
    temp_config.reload()
    assert temp_config.retriever_name() == "embedding"
    assert temp_config.top_k() == 4


def test_manuals_dir_env_is_respected(temp_config, monkeypatch, tmp_path):
    monkeypatch.setenv("MANUALS_DIR", str(tmp_path))
    temp_config.reload()
    assert temp_config.manuals_dir() == tmp_path


def test_a_json_file_overrides_the_defaults(temp_config, monkeypatch, tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"retrieval": {"min_score": {"bm25": 1.1}}}), encoding="utf-8")
    monkeypatch.setenv("MM_CONFIG", str(cfg))
    monkeypatch.delenv("MIN_SCORE_BM25", raising=False)
    temp_config.reload()
    assert temp_config.min_score("bm25") == pytest.approx(1.1)
    # unspecified keys still come from the defaults
    assert temp_config.top_k() == 10


def test_describe_lists_the_effective_values(temp_config):
    text = temp_config.describe()
    assert "manuals_dir" in text and "thresholds" in text and "log" in text


def test_the_retriever_builder_follows_the_config(temp_config, monkeypatch):
    from app.docs import Chunk
    from app.retrieval import build_retriever

    monkeypatch.setenv("RETRIEVER", "bm25")
    temp_config.reload()
    chunk = Chunk("x-p1-0", "X", "Title", 1, "Safety", "safety", ["a"], "Safety. a")
    assert build_retriever([chunk]).name == "bm25"
