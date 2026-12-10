"""Metrics and bootstrap confidence intervals.

Every function here has a test against values computed by hand (tests/test_metrics.py).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np


def rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Root mean squared error."""
    t, p = np.asarray(y_true, dtype=float), np.asarray(y_pred, dtype=float)
    return float(np.sqrt(np.mean((t - p) ** 2)))


def mae(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Mean absolute error."""
    t, p = np.asarray(y_true, dtype=float), np.asarray(y_pred, dtype=float)
    return float(np.mean(np.abs(t - p)))


def precision_at_k(relevant: Sequence[bool], k: int) -> float:
    """Share of relevant items among the first k recommendations; missing slots count as misses."""
    return float(sum(bool(r) for r in list(relevant)[:k]) / k)


def bootstrap(
    stat: Callable[..., float],
    *arrays: Sequence[float],
    n_resamples: int = 2000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict[str, float]:
    """Point value and percentile CI of ``stat(*arrays)``, resampling rows jointly (paired)."""
    cols = [np.asarray(a, dtype=float) for a in arrays]
    n = len(cols[0])
    if n == 0 or any(len(c) != n for c in cols):
        raise ValueError("arrays must be non-empty and of equal length")
    rng = np.random.default_rng(seed)
    values = np.empty(n_resamples)
    for i in range(n_resamples):
        idx = rng.integers(0, n, n)
        values[i] = stat(*(c[idx] for c in cols))
    lo, hi = np.quantile(values, [alpha / 2, 1 - alpha / 2])
    return {"value": float(stat(*cols)), "ci_low": float(lo), "ci_high": float(hi)}


def mean_ci(values: Sequence[float], **kw) -> dict[str, float]:
    """Mean with a bootstrap CI."""
    return bootstrap(lambda x: float(np.mean(x)), values, **kw)


def paired_mean_diff(a: Sequence[float], b: Sequence[float], **kw) -> dict[str, float]:
    """Mean of ``a - b`` per row, with a paired bootstrap CI."""
    return bootstrap(lambda x, y: float(np.mean(x - y)), a, b, **kw)


def rmse_ci(y_true: Sequence[float], y_pred: Sequence[float], **kw) -> dict[str, float]:
    """RMSE with a bootstrap CI over rows."""
    return bootstrap(rmse, y_true, y_pred, **kw)


def paired_rmse_diff(
    y_true: Sequence[float], pred_a: Sequence[float], pred_b: Sequence[float], **kw
) -> dict[str, float]:
    """RMSE(a) - RMSE(b) on the same rows, with a paired bootstrap CI."""
    return bootstrap(lambda t, a, b: rmse(t, a) - rmse(t, b), y_true, pred_a, pred_b, **kw)


def recall_at_k(ranked: Sequence, targets: set, k: int) -> float:
    """Hits in the first k recommendations divided by the number of targets."""
    if not targets:
        raise ValueError("a user without targets is not evaluated")
    return sum(1 for r in list(ranked)[:k] if r in targets) / len(targets)


def ndcg_at_k(ranked: Sequence, targets: set, k: int) -> float:
    """Binary-relevance NDCG@k; the ideal ranking puts min(|targets|, k) hits first."""
    if not targets:
        raise ValueError("a user without targets is not evaluated")
    dcg = sum(1 / np.log2(i + 2) for i, r in enumerate(list(ranked)[:k]) if r in targets)
    idcg = sum(1 / np.log2(i + 2) for i in range(min(len(targets), k)))
    return float(dcg / idcg)
