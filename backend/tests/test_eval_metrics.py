"""The evaluation metrics, checked against hand-computed values.

These mirror eval/test_metrics.py (which runs without pytest) so a wrong sign or an
off-by-one is caught by `pytest -q` as well as by the standalone script.
"""
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parent.parent / "eval"
if str(EVAL) not in sys.path:
    sys.path.insert(0, str(EVAL))

import metrics  # noqa: E402


def test_recall_and_mrr():
    assert metrics.recall_at_k([1, 2, None, 4], 3) == pytest.approx(0.5)
    assert metrics.recall_at_k([1, 2, None, 4], 5) == pytest.approx(0.75)
    assert metrics.recall_at_k([None, None], 1) == 0.0
    assert metrics.mrr([1, 2]) == pytest.approx(0.75)
    assert metrics.mrr([1, None]) == pytest.approx(0.5)


def test_auroc_hand_computed():
    assert metrics.auroc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]) == pytest.approx(1.0)
    assert metrics.auroc([0.1, 0.2, 0.9, 0.8], [True, True, False, False]) == pytest.approx(0.0)
    assert metrics.auroc([0.5, 0.5, 0.5, 0.5], [True, True, False, False]) == pytest.approx(0.5)
    assert metrics.auroc([0.9, 0.5, 0.1], [False, True, False]) == pytest.approx(0.5)


def test_risk_coverage_and_aurc():
    cov, risk = metrics.risk_coverage([3.0, 2.0, 1.0, 0.0], [True, True, False, False])
    assert [round(float(x), 4) for x in cov] == [0.25, 0.5, 0.75, 1.0]
    assert [round(float(x), 4) for x in risk] == [0.0, 0.0, 0.3333, 0.5]
    assert metrics.aurc([3.0, 2.0, 1.0, 0.0], [True, True, False, False]) == pytest.approx((0 + 0 + 1 / 3 + 0.5) / 4)


def test_thresholds():
    scores, correct = [3.0, 2.0, 1.0, 0.0], [True, True, False, False]
    assert metrics.threshold_at_coverage(scores, 0.5) == pytest.approx(2.0)
    assert metrics.threshold_at_risk(scores, correct, 0.0) == pytest.approx(2.0)
    assert metrics.threshold_at_risk(scores, correct, -1.0) == float("inf")


def test_ties_are_kept_together():
    cov, risk = metrics.risk_coverage([1.0, 1.0, 0.0], [True, False, False])
    assert len(cov) == 2
    assert round(float(risk[0]), 4) == 0.5


def test_standalone_metric_script_passes():
    """eval/test_metrics.py is also runnable on its own; it must exit 0."""
    import subprocess
    out = subprocess.run([sys.executable, str(EVAL / "test_metrics.py")],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all checks passed" in out.stdout
