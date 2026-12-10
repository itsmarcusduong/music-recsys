import math

import numpy as np
import pytest

from music_recsys import metrics


def test_rmse_and_mae_hand_values():
    # errors 0, 0, 2 -> MSE 4/3, MAE 2/3
    assert metrics.rmse([1, 2, 3], [1, 2, 5]) == pytest.approx(math.sqrt(4 / 3))
    assert metrics.mae([1, 2, 3], [1, 2, 5]) == pytest.approx(2 / 3)
    assert metrics.rmse([4, 4], [4, 4]) == 0.0


def test_precision_at_k_counts_missing_slots_as_misses():
    assert metrics.precision_at_k([True, False, True], 3) == pytest.approx(2 / 3)
    assert metrics.precision_at_k([True, True], 4) == 0.5
    assert metrics.precision_at_k([True] * 12, 10) == 1.0


def test_bootstrap_constant_has_zero_width():
    out = metrics.mean_ci([0.7] * 50)
    assert out == {
        "value": pytest.approx(0.7),
        "ci_low": pytest.approx(0.7),
        "ci_high": pytest.approx(0.7),
    }


def test_bootstrap_contains_mean_and_is_deterministic():
    x = np.arange(100) % 2
    a, b = metrics.mean_ci(x, seed=3), metrics.mean_ci(x, seed=3)
    assert a == b
    assert a["value"] == 0.5 and a["ci_low"] < 0.5 < a["ci_high"]
    assert a["ci_low"] > 0.35 and a["ci_high"] < 0.65


def test_paired_diff_is_paired():
    a = np.linspace(0, 1, 200)
    # identical up to a shift: paired CI collapses to the shift, unpaired would be wide
    out = metrics.paired_mean_diff(a + 0.1, a)
    assert out["value"] == pytest.approx(0.1)
    assert out["ci_low"] == pytest.approx(0.1) and out["ci_high"] == pytest.approx(0.1)


def test_rmse_diff_hand_value():
    y, p1, p2 = [1, 1, 1, 1], [3, 1, 1, 1], [1, 1, 1, 1]
    out = metrics.paired_rmse_diff(y, p1, p2, n_resamples=200)
    assert out["value"] == pytest.approx(1.0)  # RMSE(p1) = sqrt(4/4) = 1, RMSE(p2) = 0
    assert out["ci_low"] >= 0


def test_bootstrap_rejects_bad_input():
    with pytest.raises(ValueError):
        metrics.mean_ci([])
    with pytest.raises(ValueError):
        metrics.paired_mean_diff([1, 2], [1])


def test_recall_at_k_hand_values():
    assert metrics.recall_at_k([1, 2, 3, 4], {2, 4, 9}, 2) == pytest.approx(1 / 3)
    assert metrics.recall_at_k([1, 2, 3, 4], {2, 4, 9}, 4) == pytest.approx(2 / 3)
    with pytest.raises(ValueError):
        metrics.recall_at_k([1], set(), 1)


def test_ndcg_at_k_hand_values():
    # hit at rank 2 only: DCG = 1/log2(3); two targets -> IDCG = 1 + 1/log2(3)
    expected = (1 / math.log2(3)) / (1 + 1 / math.log2(3))
    assert metrics.ndcg_at_k([7, 5, 8], {5, 6}, 3) == pytest.approx(expected)
    assert metrics.ndcg_at_k([5, 6, 8], {5, 6}, 3) == pytest.approx(1.0)
    assert metrics.ndcg_at_k([1, 2], {9}, 2) == 0.0
    # more targets than k: ideal DCG uses k positions
    assert metrics.ndcg_at_k([1, 2], {1, 2, 3}, 2) == pytest.approx(1.0)
