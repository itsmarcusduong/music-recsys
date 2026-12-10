"""Build the served kNN artifact from positive events (needs scipy; not used by the API)."""

from __future__ import annotations

import numpy as np

from music_recsys import models
from music_recsys.serving import KnnArtifact
from music_recsys.temporal import build_phase, weighted_train


def build_artifact(
    uid: np.ndarray,
    item: np.ndarray,
    ts: np.ndarray,
    train_end: int,
    catalog_size: int = 50_000,
    recent_days: int = 30,
    k: int = 50,
    meta: dict | None = None,
) -> KnnArtifact:
    """Item kNN on the last ``recent_days`` before ``train_end`` (ADR-0004)."""
    # an empty window: only the training part matters for the artifact
    phase = build_phase(
        uid, item, ts, {"train_end": train_end, "start": train_end, "end": train_end}, catalog_size
    )
    recent = weighted_train(phase, uid, item, ts, train_end, since_days=recent_days)
    idx, sim = models.knn_neighbours(recent, k_max=k)
    pop7 = np.asarray(weighted_train(phase, uid, item, ts, train_end, since_days=7).sum(axis=0))
    fallback = np.argsort(-pop7.ravel(), kind="stable")
    profile = (recent > 0).astype(np.int8).tocsr()
    profile.sort_indices()
    seen = (phase.full_train > 0).astype(np.int8).tocsr()
    seen.sort_indices()
    return KnnArtifact(
        catalog=phase.catalog.astype(np.int64),
        neigh_idx=idx.astype(np.int32),
        neigh_sim=np.maximum(sim, 0).astype(np.float32),
        fallback=fallback.astype(np.int32),
        users=phase.train_users.astype(np.int64),
        profile_ptr=profile.indptr.astype(np.int64),
        profile_cols=profile.indices.astype(np.int32),
        seen_ptr=seen.indptr.astype(np.int64),
        seen_cols=seen.indices.astype(np.int32),
        meta={
            "model": "item kNN, cosine, last 30 days (ADR-0004)",
            "train_end": int(train_end),
            "catalog_size": int(len(phase.catalog)),
            "recent_days": recent_days,
            "k": k,
            **(meta or {}),
        },
    )
