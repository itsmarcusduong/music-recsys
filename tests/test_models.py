import math

import numpy as np
import pytest
import scipy.sparse as sp

from music_recsys import models


def test_rank_excludes_and_breaks_ties_by_column_order():
    s = np.array([[1.0, 3.0, 3.0, 0.0], [0.0, 0.0, 0.0, 0.0]])
    excl = sp.csr_matrix(np.array([[0, 1, 0, 0], [0, 0, 0, 0]]))
    np.testing.assert_array_equal(models.rank(s, excl, k=3), [[2, 0, 3], [0, 1, 2]])


def test_knn_neighbours_hand_values():
    train = sp.csr_matrix(np.array([[1, 1, 0], [1, 1, 0], [0, 1, 1]], dtype=np.float32))
    idx, sim = models.knn_neighbours(train, k_max=2, block=2)
    # cos(0, 1) = 2 / (sqrt 2 * sqrt 3); cos(1, 2) = 1 / sqrt 3; cos(0, 2) = 0
    assert idx[0].tolist() == [1, 2]
    assert sim[0] == pytest.approx([2 / math.sqrt(6), 0.0])
    assert idx[2].tolist() == [1, 0]
    assert sim[2][0] == pytest.approx(1 / math.sqrt(3))
    score = models.knn(sp.csr_matrix(np.array([[1, 0, 0]], dtype=np.float32)), idx, sim, k=1)
    assert score(np.array([0]))[0] == pytest.approx([0, 2 / math.sqrt(6), 0])


def test_evaluate_hand_values_with_and_without_exclusion():
    catalog = np.array([100, 101, 102])
    score = models.popularity(np.array([3.0, 2.0, 1.0]))
    seen = sp.csr_matrix(np.array([[1, 0, 0]]))
    new = models.evaluate(score, 1, catalog, [{101}], exclude=seen)
    assert new["ndcg_at_10"].tolist() == [1.0] and new["recall_at_10"].tolist() == [1.0]
    allt = models.evaluate(score, 1, catalog, [{101}], exclude=None)
    assert allt["ndcg_at_10"][0] == pytest.approx(1 / math.log2(3))
    assert allt["coverage_at_10"] == 1.0


def test_als_is_deterministic():
    rng = np.random.default_rng(0)
    train = sp.csr_matrix((rng.random((40, 30)) < 0.2).astype(np.float32))
    rows = np.arange(5)
    a = models.als(train, rows, factors=4)(np.arange(5))
    b = models.als(train, rows, factors=4)(np.arange(5))
    np.testing.assert_array_equal(a, b)
    assert a.shape == (5, 30)


def test_history_scores_are_own_counts():
    train = sp.csr_matrix(np.array([[0, 5, 1]], dtype=np.float32))
    top = models.rank(models.history(train)(np.array([0])), k=3)
    assert top.tolist() == [[1, 2, 0]]
