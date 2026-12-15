"""A small artifact from synthetic events, for the Docker smoke test only (not a real model).

python scripts/make_demo_artifact.py models/demo.npz [--titles]

--titles adds invented titles and artists ("Demo track 0001", "Demo artist 01") so the web
player's search, charts and onboarding can be shown; no real track or artist is named.
"""

from __future__ import annotations

import sys

import numpy as np

from music_recsys.artifact import build_artifact

DAY = 86_400


def main(path: str, titles: bool = False) -> int:
    rng = np.random.default_rng(0)
    n = 20_000
    uid = rng.integers(0, 200, n)
    item = (uid % 10) * 100 + rng.integers(0, 150, n)
    ts = rng.integers(0, 60 * DAY, n)
    art = build_artifact(uid, item, ts, 60 * DAY, catalog_size=800, meta={"demo": True})
    if titles:
        ids = art.catalog.astype(int)
        art.item_title = np.array([f"Demo track {i:04d}" for i in ids], dtype=np.str_)
        art.item_artist = np.array([f"Demo artist {i // 100 + 1:02d}" for i in ids], dtype=np.str_)
        art.item_spotify = np.array([""] * len(ids), dtype=np.str_)
    art.save(path)
    print(f"demo artifact: {len(art.users)} users, {len(art.catalog)} items -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--titles" in sys.argv[2:]))
