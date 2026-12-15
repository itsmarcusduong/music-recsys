"""Charts, search and artists over the served catalog (ADR-0007, decisions 5-7).

Everything here reads the artifact's own orders: catalog order (popularity over the training
window) and the fallback list (7-day popularity). No listen counts are stored, so none are shown.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from music_recsys.serving import KnnArtifact

WEEKLY_TOP = 200  # artists chart: tracks counted in the weekly top this long
SEED_TRACKS = 3  # onboarding: tracks per picked artist


def fold(text: str) -> str:
    """Lower case without accents, so "son tung" finds "Sơn Tùng"."""
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold().strip()


@dataclass
class Browser:
    art: KnnArtifact
    _titles: list[str] = field(default_factory=list, init=False)
    _artists: list[str] = field(default_factory=list, init=False)
    _artists_f: list[str] = field(default_factory=list, init=False)
    _by_artist: dict[str, list[int]] = field(default_factory=dict, init=False)  # catalog positions

    def __post_init__(self):
        if self.art.item_title is None:
            return
        self._titles = [fold(str(t)) for t in self.art.item_title]
        self._artists = [str(a) for a in self.art.item_artist]
        self._artists_f = [fold(a) for a in self._artists]
        for c, a in enumerate(self._artists):  # catalog order: most popular first
            if a:
                self._by_artist.setdefault(a, []).append(c)

    @property
    def has_metadata(self) -> bool:
        return bool(self._titles)

    def top_week(self, k: int) -> list[int]:
        return [int(self.art.catalog[c]) for c in self.art.fallback[:k]]

    def top_period(self, k: int) -> list[int]:
        return [int(i) for i in self.art.catalog[:k]]

    def top_artists(self, k: int) -> list[dict]:
        """Artists by number of tracks in the weekly top ``WEEKLY_TOP``, ties by best rank."""
        if not self.has_metadata:
            return []
        stats: dict[str, list] = {}
        for rank, c in enumerate(self.art.fallback[:WEEKLY_TOP].tolist(), start=1):
            a = self._artists[c]
            if not a:
                continue
            s = stats.setdefault(a, [0, rank, int(self.art.catalog[c])])
            s[0] += 1
        order = sorted(stats.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[:k]
        return [
            {"artist": a, "tracks_in_top": n, "best_rank": r, "top_item": i}
            for a, (n, r, i) in order
        ]

    def popular_artists(self, k: int) -> list[dict]:
        """Artists in order of their most popular catalog track (onboarding choices)."""
        if not self.has_metadata:
            return []
        out = sorted(self._by_artist.items(), key=lambda kv: kv[1][0])[:k]
        return [
            {"artist": a, "tracks": len(cs), "top_item": int(self.art.catalog[cs[0]])}
            for a, cs in out
        ]

    def artist_tracks(self, artist: str, k: int = 50) -> list[int]:
        return [int(self.art.catalog[c]) for c in self._by_artist.get(artist, [])[:k]]

    def seed_tracks(self, artists: list[str]) -> list[int]:
        out: list[int] = []
        for a in artists:
            out += self.artist_tracks(a, SEED_TRACKS)
        return out

    def search(self, query: str, k: int = 20) -> dict:
        """Tracks whose title or artist contains every word of the query; artists likewise.

        Results keep catalog (popularity) order. Titles matching come before artist-only matches.
        """
        words = fold(query).split()
        if not words or not self.has_metadata:
            return {"tracks": [], "artists": []}
        title_hit, artist_hit = [], []
        for c, t in enumerate(self._titles):
            text = f"{t} {self._artists_f[c]}"
            if all(w in text for w in words):
                (title_hit if any(w in t for w in words) else artist_hit).append(c)
                if len(title_hit) >= k:
                    break
        tracks = (title_hit + artist_hit)[:k]
        artists = [
            {"artist": a, "tracks": len(cs), "top_item": int(self.art.catalog[cs[0]])}
            for a, cs in sorted(self._by_artist.items(), key=lambda kv: kv[1][0])
            if all(w in fold(a) for w in words)
        ][:8]
        return {"tracks": [int(self.art.catalog[c]) for c in tracks], "artists": artists}
