"""M3 baselines: popularity, item kNN and implicit ALS, plus ranking and scoring.

Catalog columns are ordered by training popularity (most popular first). Ranking uses a stable sort,
so tied scores are broken by popularity, then by item id: the same rule for every model.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import numpy as np
import scipy.sparse as sp

from music_recsys.metrics import ndcg_at_k, recall_at_k

ScoreFn = Callable[[np.ndarray], np.ndarray]  # indices of evaluated users -> dense scores


def rank(scores: np.ndarray, exclude: sp.csr_matrix | None = None, k: int = 100) -> np.ndarray:
    """Top-k catalog columns per row; excluded entries never appear; ties keep column order."""
    s = np.array(scores, dtype=np.float64, copy=True)
    if exclude is not None:
        r, c = exclude.nonzero()
        s[r, c] = -np.inf
    return np.argsort(-s, axis=1, kind="stable")[:, :k]


def popularity(counts: np.ndarray) -> ScoreFn:
    def score(rows: np.ndarray) -> np.ndarray:
        return np.broadcast_to(counts, (len(rows), len(counts)))

    return score


def history(train: sp.csr_matrix) -> ScoreFn:
    """H: each user's own training counts (used only for the "all" task)."""

    def score(rows: np.ndarray) -> np.ndarray:
        return train[rows].toarray()

    return score


def knn_neighbours(train: sp.csr_matrix, k_max: int, block: int = 1000) -> tuple[np.ndarray, ...]:
    """Top-k_max cosine neighbours per item on the binary user x item matrix (self excluded)."""
    b = (train > 0).astype(np.float32).tocsc()
    norms = np.sqrt(np.asarray(b.sum(axis=0)).ravel())
    norms[norms == 0] = 1.0
    dense = b.toarray()
    n_items = dense.shape[1]
    k_max = min(k_max, n_items - 1)
    idx = np.empty((n_items, k_max), dtype=np.int64)
    sim = np.empty((n_items, k_max), dtype=np.float32)
    for start in range(0, n_items, block):
        stop = min(start + block, n_items)
        s = dense[:, start:stop].T @ dense  # co-occurrence counts
        s /= norms[start:stop, None]
        s /= norms[None, :]
        s[np.arange(stop - start), np.arange(start, stop)] = -np.inf
        top = np.argpartition(-s, k_max - 1, axis=1)[:, :k_max]
        vals = np.take_along_axis(s, top, axis=1)
        order = np.argsort(-vals, axis=1, kind="stable")
        idx[start:stop] = np.take_along_axis(top, order, axis=1)
        sim[start:stop] = np.take_along_axis(vals, order, axis=1)
    return idx, sim


def knn(train: sp.csr_matrix, idx: np.ndarray, sim: np.ndarray, k: int) -> ScoreFn:
    """Score of item j for a user: sum of sim(i, j) over the user's items i that keep j in top-k.

    ``train`` holds the evaluated users (rows) over the catalog; neighbours come from all users.
    """
    n = idx.shape[0]
    rows = np.repeat(np.arange(n), k)
    w = sp.csr_matrix((np.maximum(sim[:, :k], 0).ravel(), (rows, idx[:, :k].ravel())), shape=(n, n))
    binary = (train > 0).astype(np.float32)

    def score(r: np.ndarray) -> np.ndarray:
        return (binary[r] @ w).toarray()

    return score


def als(train: sp.csr_matrix, eval_rows: np.ndarray, factors: int, seed: int = 0) -> ScoreFn:
    """implicit ALS fitted on all training users; scores the evaluated users (``eval_rows``).

    Confidence = positive listen counts, regularization 0.01, 15 iterations.
    """
    from implicit.cpu.als import AlternatingLeastSquares

    model = AlternatingLeastSquares(
        factors=factors,
        regularization=0.01,
        iterations=15,
        random_state=seed,
        num_threads=1,  # single thread: identical factors on every run
        calculate_training_loss=False,
    )
    model.fit(train.astype(np.float32).tocsr(), show_progress=False)
    users = np.asarray(model.user_factors)[eval_rows]
    items = np.asarray(model.item_factors)

    def score(rows: np.ndarray) -> np.ndarray:
        return users[rows] @ items.T

    return score


def batches(n: int, size: int) -> Iterator[np.ndarray]:
    for start in range(0, n, size):
        yield np.arange(start, min(start + size, n))


def evaluate(
    score: ScoreFn,
    n_users: int,
    catalog: np.ndarray,
    targets: list[set],
    exclude: sp.csr_matrix | None,
    batch: int = 500,
) -> dict[str, np.ndarray | float]:
    """Per-user NDCG@10, Recall@10, Recall@100 and catalog coverage of the top-10 lists."""
    ndcg, r10, r100 = [], [], []
    shown: set[int] = set()
    for b in batches(n_users, batch):
        top = rank(score(b), exclude[b] if exclude is not None else None, k=100)
        shown.update(np.unique(top[:, :10]).tolist())
        items = catalog[top]
        for j, u in enumerate(b):
            ranked = items[j].tolist()
            ndcg.append(ndcg_at_k(ranked, targets[u], 10))
            r10.append(recall_at_k(ranked, targets[u], 10))
            r100.append(recall_at_k(ranked, targets[u], 100))
    return {
        "ndcg_at_10": np.array(ndcg),
        "recall_at_10": np.array(r10),
        "recall_at_100": np.array(r100),
        "coverage_at_10": len(shown) / len(catalog),
    }
