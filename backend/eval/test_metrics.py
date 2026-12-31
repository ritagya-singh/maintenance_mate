"""Self-checks for eval/metrics.py. No pytest needed:

    python eval/test_metrics.py

These are hand-computed values, not a property test. They exist so a wrong sign or
an off-by-one in the abstention metrics is caught before a number reaches a README.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import metrics  # noqa: E402

FAILS = []


def close(a: float, b: float, tol: float = 1e-9) -> bool:
    if a == b:                 # also catches inf == inf and -inf == -inf
        return True
    return abs(a - b) <= tol


def expect(label: str, got, want, tol: float = 1e-9) -> None:
    ok = close(got, want, tol) if isinstance(want, float) else got == want
    print(f"{'ok  ' if ok else 'FAIL'} {label}: got {got!r}, want {want!r}")
    if not ok:
        FAILS.append(label)


def main() -> int:
    # ranking
    expect("recall@3 of [1,2,None,4]", metrics.recall_at_k([1, 2, None, 4], 3), 0.5)
    expect("recall@5 of [1,2,None,4]", metrics.recall_at_k([1, 2, None, 4], 5), 0.75)
    expect("recall@1 of all misses", metrics.recall_at_k([None, None], 1), 0.0)
    expect("mrr of [1,2]", metrics.mrr([1, 2]), 0.75)
    expect("mrr of [1,None]", metrics.mrr([1, None]), 0.5)

    # AUROC: perfect, reversed, and all ties
    expect("auroc perfect", metrics.auroc([0.9, 0.8, 0.1, 0.2], [True, True, False, False]), 1.0)
    expect("auroc reversed", metrics.auroc([0.1, 0.2, 0.9, 0.8], [True, True, False, False]), 0.0)
    expect("auroc all tied", metrics.auroc([0.5, 0.5, 0.5, 0.5], [True, True, False, False]), 0.5)
    expect("auroc one positive between two negatives",
           metrics.auroc([0.9, 0.5, 0.1], [False, True, False]), 0.5)
    expect("auroc two positives below one negative",
           metrics.auroc([0.9, 0.5, 0.4], [False, True, True]), 0.0)

    # risk-coverage: the top two are right, the bottom two are wrong
    scores = [3.0, 2.0, 1.0, 0.0]
    correct = [True, True, False, False]
    cov, risk = metrics.risk_coverage(scores, correct)
    expect("risk_coverage coverage", [round(x, 4) for x in cov], [0.25, 0.5, 0.75, 1.0])
    expect("risk_coverage risk", [round(x, 4) for x in risk], [0.0, 0.0, 0.3333, 0.5])
    expect("aurc", metrics.aurc(scores, correct), (0 + 0 + 1 / 3 + 0.5) / 4)

    # thresholds
    expect("threshold_at_coverage 0.5", metrics.threshold_at_coverage(scores, 0.5), 2.0)
    expect("threshold_at_risk 0.0", metrics.threshold_at_risk(scores, correct, 0.0), 2.0)
    expect("threshold_at_risk unreachable", metrics.threshold_at_risk(scores, correct, -1.0), float("inf"))

    # ties are kept together, so a coverage point never splits equal scores
    cov2, risk2 = metrics.risk_coverage([1.0, 1.0, 0.0], [True, False, False])
    expect("tied scores give two points", len(cov2), 2)
    expect("tied pair risk", round(float(risk2[0]), 4), 0.5)

    print()
    if FAILS:
        print(f"{len(FAILS)} check(s) failed: {', '.join(FAILS)}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
