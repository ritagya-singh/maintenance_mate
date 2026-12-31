"""Retrieval metrics for a page-level citation eval.

Everything here is numpy-only on purpose: the eval has to run on a CPU-only
laptop with no scikit-learn, and every metric is short enough to read and check.

Vocabulary used throughout:

  rank      the 1-based position of the first relevant chunk in a ranked list,
            or None when no relevant chunk was retrieved at all.
  score     the retriever's own top-1 score for the question. Higher means the
            retriever is more confident. This is the abstention score: a system
            abstains when score < threshold.
  correct   True when the top-1 chunk is relevant. Used for the risk-coverage
            curve, which measures the quality of the abstention decision rather
            than the quality of the ranking.

Reference for risk-coverage and the area under it: Geifman & El-Yaniv,
"Selective Classification for Deep Neural Networks", NeurIPS 2017.
"""
from __future__ import annotations

import numpy as np

__all__ = [
    "recall_at_k", "mrr", "rank_summary",
    "auroc", "risk_coverage", "aurc", "threshold_at_coverage", "threshold_at_risk",
    "evaluate_ranking", "evaluate_abstention",
]


# ---------------------------------------------------------------- ranking ----

def recall_at_k(ranks: list[int | None], k: int) -> float:
    """Share of questions whose first relevant chunk is within the top k."""
    if not ranks:
        return float("nan")
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks)


def mrr(ranks: list[int | None]) -> float:
    """Mean reciprocal rank. A miss contributes 0."""
    if not ranks:
        return float("nan")
    return sum(1.0 / r for r in ranks if r is not None) / len(ranks)


def rank_summary(ranks: list[int | None], ks: tuple[int, ...] = (1, 3, 5, 10)) -> dict:
    out = {f"recall@{k}": recall_at_k(ranks, k) for k in ks}
    out["mrr"] = mrr(ranks)
    out["misses"] = sum(1 for r in ranks if r is None)
    out["n"] = len(ranks)
    return out


# ------------------------------------------------------------- abstention ----

def _rankdata(x: np.ndarray) -> np.ndarray:
    """Ranks 1..n with ties given their average rank (no scipy needed)."""
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x), dtype=float)
    ranks[order] = np.arange(1, len(x) + 1, dtype=float)
    xs = x[order]
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[i]:
            j += 1
        if j > i:                      # positions i..j share one rank
            ranks[order[i:j + 1]] = (i + j + 2) / 2.0
        i = j + 1
    return ranks


def auroc(scores: list[float], labels: list[bool]) -> float:
    """Area under the ROC curve of `scores` as a detector of `labels`.

    Here labels are `answerable` (True for questions the manuals can answer), so
    0.5 means the abstention score carries no information and 1.0 means a perfect
    separation of answerable from unanswerable questions. Ties count as half.
    """
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=bool)
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = _rankdata(s)
    return float((r[y].sum() - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def risk_coverage(scores: list[float], correct: list[bool]) -> tuple[np.ndarray, np.ndarray]:
    """Risk-coverage curve, sweeping the abstention threshold from high to low.

    Returns (coverage, risk). coverage[i] is the share of questions the system
    answers when it keeps the i+1 most confident ones; risk[i] is the error rate
    on those. Ties in score are kept together, so a point never splits a group of
    equally confident questions.
    """
    s = np.asarray(scores, dtype=float)
    c = np.asarray(correct, dtype=float)
    if len(s) == 0:
        return np.array([]), np.array([])
    order = np.argsort(-s, kind="mergesort")
    s, c = s[order], c[order]
    keep = np.ones(len(s), dtype=bool)
    keep[:-1] = s[:-1] != s[1:]              # last index of each tie group
    cov = (np.arange(1, len(s) + 1) / len(s))[keep]
    errs = np.cumsum(1.0 - c)[keep]
    n = np.arange(1, len(s) + 1)[keep]
    return cov, errs / n


def aurc(scores: list[float], correct: list[bool]) -> float:
    """Area under the risk-coverage curve, averaged over every kept prefix.

    Lower is better. A system whose confidence does not track correctness has an
    AURC close to its overall error rate; a well-ordered one is far below it.
    """
    cov, risk = risk_coverage(scores, correct)
    if len(cov) == 0:
        return float("nan")
    return float(np.mean(risk))


def threshold_at_coverage(scores: list[float], target: float) -> float:
    """Score threshold that keeps about `target` of the questions (by confidence)."""
    s = np.sort(np.asarray(scores, dtype=float))[::-1]
    if len(s) == 0:
        return float("inf")
    k = max(1, min(len(s), int(round(target * len(s)))))
    return float(s[k - 1])


def threshold_at_risk(scores: list[float], correct: list[bool], target_risk: float) -> float:
    """Highest-coverage threshold whose measured risk on this data is <= target_risk.

    Use it on a calibration split, then apply the returned number unchanged to the
    test split. That transfer is the interesting number: a threshold tuned on one
    set of manuals rarely holds on another.
    """
    cov, risk = risk_coverage(scores, correct)
    ok = np.where(risk <= target_risk)[0]
    if len(ok) == 0:
        return float("inf")                  # nothing satisfies the budget: answer nothing
    s = np.sort(np.asarray(scores, dtype=float))[::-1]
    # cov[i] corresponds to keeping i+1 questions; take the largest such prefix
    k = int(round(cov[ok[-1]] * len(s)))
    return float(s[k - 1])


# ------------------------------------------------------------- convenience ---

def evaluate_ranking(ranks: list[int | None], ks: tuple[int, ...] = (1, 3, 5, 10)) -> dict:
    return rank_summary(ranks, ks)


def evaluate_abstention(scores: list[float], answerable: list[bool],
                        top1_correct: list[bool]) -> dict:
    """The abstention half of the eval: can the system tell it has no evidence?"""
    cov, risk = risk_coverage(scores, top1_correct)
    # risk at fixed coverage levels, interpolated from the curve
    def risk_at(c: float) -> float:
        if len(cov) == 0:
            return float("nan")
        i = int(np.searchsorted(cov, c))
        i = min(i, len(cov) - 1)
        return float(risk[i])
    return {
        "auroc": auroc(scores, answerable),
        "aurc": aurc(scores, top1_correct),
        "risk@cov80": risk_at(0.80),
        "risk@cov50": risk_at(0.50),
    }
