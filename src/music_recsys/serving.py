"""The served model: item kNN on recent listening (ADR-0004), using numpy only.

An artifact holds the catalog (most popular first), the top-K neighbours of every catalog item, each
known user's recent profile and seen tracks, and the 7-day popularity list used as fallback.
Rankings follow the offline evaluation exactly: scores are summed neighbour similarities, seen
tracks are excluded, and ties keep catalog order (whole-period popularity).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class KnnArtifact:
    catalog: np.ndarray  # item ids, most popular first
    neigh_idx: np.ndarray  # (n_items, K) catalog positions of neighbours
    neigh_sim: np.ndarray  # (n_items, K) cosine similarities, >= 0
    fallback: np.ndarray  # catalog positions of the fallback list (7-day popularity order)
    users: np.ndarray  # sorted user ids
    profile_ptr: np.ndarray  # CSR pointers into profile_cols, one row per user
    profile_cols: np.ndarray  # catalog positions listened to in the recent window
    seen_ptr: np.ndarray
    seen_cols: np.ndarray  # catalog positions ever listened to positively (excluded)
    meta: dict
    # optional, aligned with ``catalog`` (ListenBrainz, ADR-0006); empty string = unknown
    item_title: np.ndarray | None = None
    item_artist: np.ndarray | None = None
    item_spotify: np.ndarray | None = None

    def save(self, path: str | Path) -> None:
        arrays = {
            k: v
            for k, v in self.__dict__.items()
            if k != "meta" and not k.startswith("_") and v is not None
        }
        np.savez_compressed(path, meta=np.array(json.dumps(self.meta)), **arrays)

    @classmethod
    def load(cls, path: str | Path) -> KnnArtifact:
        with np.load(path, allow_pickle=False) as z:
            fields = {k: z[k] for k in z.files if k != "meta"}
            meta = json.loads(str(z["meta"]))
        return cls(meta=meta, **fields)

    def _position(self) -> dict[int, int]:
        if not hasattr(self, "_pos"):
            self._pos = {int(i): p for p, i in enumerate(self.catalog)}
        return self._pos

    def user_row(self, user_id: int) -> int | None:
        r = int(np.searchsorted(self.users, user_id))
        return r if r < len(self.users) and self.users[r] == user_id else None

    def scores(self, profile: np.ndarray) -> np.ndarray:
        """Sum of similarities from the profile's items to their neighbours."""
        s = np.zeros(len(self.catalog), dtype=np.float64)
        if len(profile):
            np.add.at(s, self.neigh_idx[profile].ravel(), self.neigh_sim[profile].ravel())
        return s

    def _rank(self, s: np.ndarray, exclude: np.ndarray, k: int) -> np.ndarray:
        s = s.copy()
        s[exclude] = -np.inf
        order = np.argsort(-s, kind="stable")[:k]
        return order[np.isfinite(s[order])]

    def recommend_user(self, user_id: int, k: int = 10) -> tuple[list[tuple[int, float]], bool]:
        """Top-k (item id, score) and whether a fallback was used.

        Unknown user: 7-day popularity. Known user without recent listens: whole-period popularity
        without their seen tracks, which is what the evaluated model does with an empty profile.
        """
        row = self.user_row(user_id)
        if row is None:
            return self._fallback(np.empty(0, dtype=np.int64), k), True
        profile = self.profile_cols[self.profile_ptr[row] : self.profile_ptr[row + 1]]
        seen = self.seen_cols[self.seen_ptr[row] : self.seen_ptr[row + 1]]
        s = self.scores(profile)  # all zero for an empty profile: catalog (popularity) order
        if len(profile) == 0:
            top = self._rank(s, seen, k)
            return [(int(self.catalog[c]), 0.0) for c in top], True
        top = self._rank(s, seen, k)
        return [(int(self.catalog[c]), float(s[c])) for c in top], False

    def recommend_items(
        self, recent_items: list[int], k: int = 10, exclude: list[int] | set[int] = ()
    ) -> tuple[list, bool]:
        """Top-k for a profile of recent tracks (they are excluded, as are ``exclude``)."""
        pos = self._position()
        profile = np.array(sorted({pos[i] for i in recent_items if i in pos}), dtype=np.int64)
        extra = np.array(sorted({pos[i] for i in exclude if i in pos}), dtype=np.int64)
        if len(profile) == 0:
            return self._fallback(extra, k), True
        s = self.scores(profile)
        top = self._rank(s, np.union1d(profile, extra), k)
        return [(int(self.catalog[c]), float(s[c])) for c in top], False

    def profile_of(self, user_id: int) -> list[int]:
        """Item ids in a dataset user's recent profile (empty for an unknown user)."""
        row = self.user_row(user_id)
        if row is None:
            return []
        cols = self.profile_cols[self.profile_ptr[row] : self.profile_ptr[row + 1]]
        return [int(self.catalog[c]) for c in cols]

    def explain(self, profile_items: list[int], items: list[int]) -> dict[int, int]:
        """For each recommended item, the profile item with the largest term in its score.

        The kNN score of item c is the sum over profile items p of ``neigh_sim[p, j]`` where
        ``neigh_idx[p, j] == c``; this returns the p of the largest term (ties: the more popular p,
        i.e. smaller catalog position). Items with a zero score are left out.
        """
        pos = self._position()
        prof = np.array(sorted({pos[i] for i in profile_items if i in pos}), dtype=np.int64)
        if len(prof) == 0:
            return {}
        idx, sim = self.neigh_idx[prof], self.neigh_sim[prof]
        out = {}
        for item in items:
            c = pos.get(int(item))
            if c is None:
                continue
            terms = np.where(idx == c, sim, 0.0).max(axis=1)
            if terms.max() <= 0:
                continue
            out[int(item)] = int(self.catalog[prof[int(np.argmax(terms))]])
        return out

    def item_info(self, item_id: int) -> dict:
        """Title, artist and Spotify track id of a catalog track; empty when not stored."""
        if self.item_title is None:
            return {}
        pos = self.__dict__.get("_pos")
        if pos is None:
            pos = self.__dict__["_pos"] = {int(i): p for p, i in enumerate(self.catalog)}
        p = pos.get(int(item_id))
        if p is None:
            return {}
        out = {"title": str(self.item_title[p]), "artist": str(self.item_artist[p])}
        sid = str(self.item_spotify[p]) if self.item_spotify is not None else ""
        if sid:
            out["spotify_id"] = sid
        return out

    def popular(self, k: int = 10) -> list[tuple[int, float]]:
        """The fallback list (7-day popularity), for browsing."""
        return self._fallback(np.empty(0, dtype=np.int64), k)

    def recent_items(self, user_id: int) -> list[int] | None:
        """Catalog tracks the user listened to in the recent window, most popular first.

        ``None`` for an unknown user. The order is catalog order, not listening time: the artifact
        keeps the set of recent tracks, not their timestamps.
        """
        row = self.user_row(user_id)
        if row is None:
            return None
        cols = self.profile_cols[self.profile_ptr[row] : self.profile_ptr[row + 1]]
        return [int(self.catalog[c]) for c in np.sort(cols)]

    def sample_users(self, n: int = 8) -> list[tuple[int, int]]:
        """``n`` known users with recent listens, spread from heavy to light listeners.

        Deterministic: users are sorted by the size of their recent profile and picked at evenly
        spaced ranks. Returns (user id, number of recent tracks).
        """
        sizes = np.diff(self.profile_ptr)
        rows = np.flatnonzero(sizes > 0)
        if len(rows) == 0 or n <= 0:
            return []
        rows = rows[np.argsort(-sizes[rows], kind="stable")]
        picks = np.unique(np.linspace(0, len(rows) - 1, min(n, len(rows))).round().astype(int))
        return [(int(self.users[rows[p]]), int(sizes[rows[p]])) for p in picks]

    def _fallback(self, exclude: np.ndarray, k: int) -> list[tuple[int, float]]:
        keep = self.fallback[~np.isin(self.fallback, exclude)][:k]
        return [(int(self.catalog[c]), 0.0) for c in keep]
