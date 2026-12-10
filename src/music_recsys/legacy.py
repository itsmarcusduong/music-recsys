"""Re-implementation of the earlier course project's model and evaluation.

Logic follows the Kaggle notebook ``minhquangdng/music-recommendation-system`` (version 3), cells 3,
6 and 7, so that its printed numbers can be reproduced. Deviations from the notebook are limited to
the options that the M2 protocol varies (content features, relevance rule, leakage-free RMSE) and
are off by default.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

NUMERIC_COLS = [
    "danceability",
    "energy",
    "valence",
    "tempo",
    "acousticness",
    "instrumentalness",
    "popularity",
]


def content_features(
    tracks: pd.DataFrame,
    scaled: pd.DataFrame,
    genre_weight: float = 5.0,
    use_audio: bool = True,
    use_genre: bool = True,
) -> csr_matrix:
    """Scaled audio columns next to TF-IDF(genre) x ``genre_weight`` (notebook cell 3)."""
    if not (use_audio or use_genre):
        raise ValueError("at least one feature group is needed")
    parts = []
    if use_audio:
        parts.append(csr_matrix(scaled[NUMERIC_COLS].values))
    if use_genre:
        tfidf = TfidfVectorizer(stop_words="english")
        parts.append(tfidf.fit_transform(tracks["track_genre"]) * genre_weight)
    return hstack(parts).tocsr()


def fuzzy_match(query_genre: str, rec_genre: str) -> bool:
    """The notebook's relevance rule: either lower-cased genre is a substring of the other."""
    q, r = str(query_genre).lower(), str(rec_genre).lower()
    return q in r or r in q


def exact_match(query_genre: str, rec_genre: str) -> bool:
    """Same genre string (lower-cased)."""
    return str(query_genre).lower() == str(rec_genre).lower()


class LegacyHybrid:
    """Content kNN + item-based CF kNN, combined with a weighted sum (notebook cell 6)."""

    def __init__(self, tracks: pd.DataFrame, features: csr_matrix, interactions: pd.DataFrame):
        self.tracks = tracks.reset_index(drop=True)
        self.features = features
        self.cbr = NearestNeighbors(n_neighbors=20, metric="cosine", algorithm="brute")
        self.cbr.fit(features)
        self.ui = interactions.pivot_table(
            index="track_id", columns="user_id", values="rating"
        ).fillna(0)
        self.cf = NearestNeighbors(n_neighbors=20, metric="cosine", algorithm="brute")
        self.cf.fit(self.ui)
        self.position = {t: i for i, t in enumerate(self.tracks["track_id"])}

    def content_recs(self, track_id: str, k: int = 50) -> pd.DataFrame:
        idx = self.position[track_id]
        dist, ind = self.cbr.kneighbors(self.features.getrow(idx), n_neighbors=k + 1)
        recs = self.tracks.iloc[ind.flatten()[1:]][["track_id"]].copy()
        recs["cbr_score"] = 1 - dist.flatten()[1:]
        return recs

    def cf_recs(self, track_id: str, k: int = 50) -> pd.DataFrame:
        if track_id not in self.ui.index:
            return pd.DataFrame(columns=["track_id", "cf_score"])
        vec = self.ui.loc[track_id].values.reshape(1, -1)
        dist, ind = self.cf.kneighbors(vec, n_neighbors=k + 1)
        ids = [self.ui.index[i] for i in ind.flatten()[1:]]
        return pd.DataFrame({"track_id": ids, "cf_score": 1 - dist.flatten()[1:]})

    def recommend(self, track_id: str, alpha: float = 0.85, k: int = 10) -> pd.DataFrame:
        cbr = self.content_recs(track_id)
        cf = self.cf_recs(track_id)
        hybrid = pd.merge(cbr, cf, on="track_id", how="outer").fillna(0)
        hybrid["final_score"] = alpha * hybrid["cbr_score"] + (1 - alpha) * hybrid["cf_score"]
        hybrid = pd.merge(
            hybrid,
            self.tracks[["track_id", "track_name", "artists", "track_genre"]],
            on="track_id",
            how="left",
        )
        return hybrid.sort_values(by="final_score", ascending=False).head(k)


def query_tracks(tracks: pd.DataFrame, n: int = 1000, seed: int = 42) -> list[str]:
    """The notebook's query songs: ``df.sample(n, random_state=seed)``."""
    return list(tracks.sample(n, random_state=seed)["track_id"].values)


def score_ranking(
    tracks: pd.DataFrame,
    queries: list[str],
    recommend: Callable[[str], list[str]],
    match: Callable[[str, str], bool],
    k: int = 10,
) -> dict[str, list[float]]:
    """Per-query precision@k and the notebook's recall@k (denominator: substring genre count)."""
    genre = dict(
        zip(tracks["track_id"], tracks["track_genre"].astype(str).str.lower(), strict=True)
    )
    lower = tracks["track_genre"].astype(str).str.lower()
    total_cache: dict[str, int] = {}
    precisions, recalls = [], []
    for tid in queries:
        target = genre[tid]
        if target not in total_cache:
            total_cache[target] = max(int(lower.str.contains(target, regex=False).sum()), 1)
        recs = recommend(tid)
        hits = sum(match(target, genre[r]) for r in recs[:k])
        precisions.append(hits / k)
        recalls.append(hits / total_cache[target])
    return {"precision": precisions, "recall": recalls}


def random_recommender(tracks: pd.DataFrame, seed: int = 0, k: int = 10):
    """Uniformly random tracks, query excluded, reproducible per call order."""
    ids = tracks["track_id"].values
    rng = np.random.default_rng(seed)

    def recommend(track_id: str) -> list[str]:
        out: list[str] = []
        while len(out) < k:
            cand = ids[rng.integers(0, len(ids))]
            if cand != track_id and cand not in out:
                out.append(cand)
        return out

    return recommend


def rating_predictions(
    interactions: pd.DataFrame, test_index: pd.Index, leakage_free: bool = False
) -> dict[str, np.ndarray]:
    """Item-based CF rating predictions for the test rows (notebook cell 7, ``eval_prediction``).

    Published version (``leakage_free=False``): the CF model is fitted on all ratings, test rows
    included, and a row without usable neighbours is predicted with its own true rating.
    Leakage-free version: model and neighbour ratings come from the other rows only, and the
    fallback is the training mean.
    Returns true ratings, predictions and a flag for rows predicted by the fallback.
    """
    test = interactions.loc[test_index]
    train = interactions.drop(test_index) if leakage_free else interactions
    ui = train.pivot_table(index="track_id", columns="user_id", values="rating").fillna(0)
    cf = NearestNeighbors(n_neighbors=20, metric="cosine", algorithm="brute").fit(ui)
    fallback_value = float(train["rating"].mean())
    y_true, y_pred, fallback = [], [], []
    for _, row in test.iterrows():
        pred = None
        if row["track_id"] in ui.index:
            vec = ui.loc[row["track_id"]].values.reshape(1, -1)
            _, ind = cf.kneighbors(vec, n_neighbors=6)
            neigh_ids = [ui.index[i] for i in ind.flatten()[1:]]
            rated = train[(train["user_id"] == row["user_id"]) & train["track_id"].isin(neigh_ids)]
            if not rated.empty:
                pred = float(rated["rating"].mean())
        used_fallback = pred is None
        if used_fallback:
            pred = fallback_value if leakage_free else float(row["rating"])
        y_true.append(float(row["rating"]))
        y_pred.append(pred)
        fallback.append(used_fallback)
    return {
        "y_true": np.array(y_true),
        "y_pred": np.array(y_pred),
        "fallback": np.array(fallback),
    }
