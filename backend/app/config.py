"""Every tunable number in one place.

The abstention threshold used to be a literal dict inside app/answer.py, which made
it impossible to change without editing code and impossible for the evaluation to
sweep. It now comes from here, and so do the query-coverage gate, the retrieval
depth, the manuals folder and the retrieval-decision log.

Resolution order, highest wins:

  1. environment variables (MANUALS_DIR, RETRIEVER, MIN_SCORE_BM25, ...)
  2. backend/config.json
  3. the defaults in this file

Print the effective values with:

    python -c "from app import config; print(config.describe())"

which is the quickest answer to "why did it refuse that question".
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent


def config_path() -> Path:
    """Where config.json lives. Read per call so MM_CONFIG works in tests and deploys."""
    return Path(os.getenv("MM_CONFIG", str(BACKEND_DIR / "config.json")))

DEFAULTS: dict[str, Any] = {
    "manuals_dir": "data/manuals",
    "retrieval": {
        "retriever": "bm25",
        "top_k": 10,
        "coverage_gate": 0.5,
        # One absolute cutoff per retriever name. BM25-style scores and cosine
        # similarities are on different scales, so a single number cannot serve both.
        # The bm25 value is the one tuned on the shipped synthetic manuals; see
        # README section 6 for how to re-tune it with a risk-coverage curve.
        "min_score": {
            "bm25": 2.2,
            "mm_bm25": 2.2,
            "embedding": 0.30,
            "dense": 0.30,
            "hybrid": 0.02,
        },
    },
    "answer": {
        "weak_match_ratio": 0.4,     # keep hits scoring at least this share of the top hit
        "strong_match_factor": 1.6,  # top hit this far above the threshold means "answered"
    },
    "logging": {
        "enabled": True,
        "path": "logs/retrieval.jsonl",
    },
}

# dotted config path -> environment variable that overrides it
ENV_KEYS = {
    "manuals_dir": "MANUALS_DIR",
    "retrieval.retriever": "RETRIEVER",
    "retrieval.top_k": "MM_TOP_K",
    "retrieval.coverage_gate": "MM_COVERAGE_GATE",
    "logging.path": "MM_RETRIEVAL_LOG",
}

_cache: dict | None = None


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _coerce(default: Any, raw: str) -> Any:
    """Turn an environment string into the type of the value it replaces."""
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int) and not isinstance(default, bool):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    return raw


def _set(cfg: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = cfg
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def _get(cfg: dict, dotted: str, default: Any = None) -> Any:
    node: Any = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    return node


def _file_config() -> dict:
    path = config_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:      # a broken config must not stop the service
        raise RuntimeError(f"{path} is not valid JSON: {exc}") from None


def _apply_env(cfg: dict) -> dict:
    for dotted, env in ENV_KEYS.items():
        raw = os.getenv(env)
        if raw is None or raw == "":
            continue
        _set(cfg, dotted, _coerce(_get(cfg, dotted), raw))
    for name in _get(cfg, "retrieval.min_score", {}):
        env = f"MIN_SCORE_{name.upper()}"
        raw = os.getenv(env)
        if raw is not None and raw != "":
            _set(cfg, f"retrieval.min_score.{name}", float(raw))
    disabled = os.getenv("MM_LOG_DISABLED", "")
    if disabled.strip().lower() in ("1", "true", "yes", "on"):
        _set(cfg, "logging.enabled", False)
    return cfg


def load() -> dict:
    """The effective config. Read once per process; call reload() after changing it."""
    global _cache
    if _cache is None:
        _cache = _apply_env(_deep_merge(DEFAULTS, _file_config()))
    return _cache


def reload() -> dict:
    global _cache
    _cache = None
    return load()


def get(dotted: str, default: Any = None) -> Any:
    return _get(load(), dotted, default)


def min_score(retriever_name: str) -> float:
    """The abstention threshold for one retriever, by name."""
    scores = get("retrieval.min_score", {}) or {}
    if retriever_name in scores:
        return float(scores[retriever_name])
    # Unknown retriever name: fall back to the lexical cutoff rather than silently
    # answering everything, which is the failure that matters here.
    return float(scores.get("bm25", 2.2))


def top_k() -> int:
    return int(get("retrieval.top_k", 10))


def coverage_gate() -> float:
    return float(get("retrieval.coverage_gate", 0.5))


def weak_match_ratio() -> float:
    return float(get("answer.weak_match_ratio", 0.4))


def strong_match_factor() -> float:
    return float(get("answer.strong_match_factor", 1.6))


def retriever_name() -> str:
    return str(get("retrieval.retriever", "bm25"))


def manuals_dir() -> Path:
    raw = Path(str(get("manuals_dir", "data/manuals"))).expanduser()
    return raw if raw.is_absolute() else (BACKEND_DIR / raw)


def log_path() -> Path:
    raw = Path(str(get("logging.path", "logs/retrieval.jsonl"))).expanduser()
    return raw if raw.is_absolute() else (BACKEND_DIR / raw)


def logging_enabled() -> bool:
    return bool(get("logging.enabled", True))


def describe() -> str:
    cfg = load()
    path = config_path()
    lines = [f"config file: {path} ({'found' if path.exists() else 'missing, defaults used'})",
             f"manuals_dir: {manuals_dir()}",
             f"retriever:   {retriever_name()}  top_k: {top_k()}  coverage_gate: {coverage_gate()}",
             f"thresholds:  {cfg['retrieval']['min_score']}",
             f"answer:      weak_match_ratio {weak_match_ratio()}  strong_match_factor {strong_match_factor()}",
             f"log:         {log_path()} (enabled: {logging_enabled()})"]
    return "\n".join(lines)
