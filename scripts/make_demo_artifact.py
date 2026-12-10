"""A small artifact from synthetic events, for the Docker smoke test only (not a real model).

python scripts/make_demo_artifact.py models/demo.npz
"""

from __future__ import annotations

import sys

import numpy as np

from music_recsys.artifact import build_artifact

DAY = 86_400


def main(path: str) -> int:
    rng = np.random.default_rng(0)
    n = 20_000
    uid = rng.integers(0, 200, n)
    item = (uid % 10) * 100 + rng.integers(0, 150, n)
    ts = rng.integers(0, 60 * DAY, n)
    art = build_artifact(uid, item, ts, 60 * DAY, catalog_size=800, meta={"demo": True})
    art.save(path)
    print(f"demo artifact: {len(art.users)} users, {len(art.catalog)} items -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
