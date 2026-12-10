"""M2: reproduce the earlier project's numbers, then measure each audit finding.

Protocol: docs/protocols/m2_legacy_audit.md. Writes results/m2_legacy_audit.json.
Data are read from the old repository at a pinned commit and checked against SHA-256 hashes.

    python scripts/run_m2_legacy.py [--data-dir DIR] [--out results/m2_legacy_audit.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from music_recsys import legacy
from music_recsys.metrics import mae, mean_ci, paired_mean_diff, paired_rmse_diff, rmse, rmse_ci

SOURCE_COMMIT = "fb0a5f8dd8b75f97e5d65aea2431c4bf831f408d"
SOURCE_URL = (
    "https://raw.githubusercontent.com/itsmarcusduong/Music_Recommendation_System/"
    f"{SOURCE_COMMIT}/data/"
)
FILES = {
    "spotify_tracks_final.csv": "d9e91e68b1e9311ee31592487f8fac78459248470402958419ad1179cf91a8d3",
    "spotify_features_normalized.csv": (
        "70dbff1a97908d95a025ef2cb2ae2bb5bea0249535804ff8ebddf7990c6a3c38"
    ),
    "user_interactions.csv": "5e1bb83b8b929eef43576ae3d6bbf70f38107e8142ea33832e472954b20f1c15",
}
# Values printed by the notebook (version 3, cell 7).
PUBLISHED = {"precision_at_10": 0.9966, "recall_at_10": 0.0131, "rmse": 0.9474, "mae": 0.5132}
TOLERANCE = 5e-5
VARIANTS = {
    "V0": {"genre_weight": 5.0},
    "V1": {"genre_weight": 1.0},
    "V2": {"use_genre": False},
    "V3": {"use_audio": False, "genre_weight": 1.0},
}
VARIANT_LABELS = {
    "V0": "audio + genre x 5 (published)",
    "V1": "audio + genre x 1",
    "V2": "audio only (genre removed)",
    "V3": "genre only",
    "R": "random tracks",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_data(data_dir: Path) -> dict[str, Path]:
    """Download missing files and refuse any file whose hash differs from the protocol."""
    data_dir.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, digest in FILES.items():
        path = data_dir / name
        if not path.exists():
            urllib.request.urlretrieve(SOURCE_URL + name, path)
        actual = sha256(path)
        if actual != digest:
            raise SystemExit(f"FAILED: {name} has SHA-256 {actual}, protocol expects {digest}")
        paths[name] = path
    return paths


def git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def versions() -> dict[str, str]:
    import scipy
    import sklearn

    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scipy": scipy.__version__,
        "scikit-learn": sklearn.__version__,
    }


def summarise(per_query: dict[str, list[float]]) -> dict:
    return {
        "precision_at_10": mean_ci(per_query["precision"]),
        "recall_at_10": mean_ci(per_query["recall"]),
    }


def ranking_section(tracks, scaled, interactions, queries) -> tuple[dict, dict]:
    per_query: dict[str, dict[str, dict[str, list[float]]]] = {}
    for vid, kwargs in VARIANTS.items():
        features = legacy.content_features(tracks, scaled, **kwargs)
        model = legacy.LegacyHybrid(tracks, features, interactions)
        cache = {q: list(model.recommend(q, alpha=0.85, k=10)["track_id"]) for q in queries}
        per_query[vid] = {
            rule: legacy.score_ranking(tracks, queries, cache.__getitem__, match)
            for rule, match in (("fuzzy", legacy.fuzzy_match), ("exact", legacy.exact_match))
        }
        print(f"{vid}: fuzzy P@10 {np.mean(per_query[vid]['fuzzy']['precision']):.4f}", flush=True)
    rand = legacy.random_recommender(tracks, seed=0)
    cache = {q: rand(q) for q in queries}
    per_query["R"] = {
        rule: legacy.score_ranking(tracks, queries, cache.__getitem__, match)
        for rule, match in (("fuzzy", legacy.fuzzy_match), ("exact", legacy.exact_match))
    }
    section = {
        "n_queries": len(queries),
        "alpha": 0.85,
        "variants": {
            v: {"label": VARIANT_LABELS[v], **{r: summarise(per_query[v][r]) for r in per_query[v]}}
            for v in per_query
        },
        "paired_precision_diff_vs_V0": {
            v: {
                r: paired_mean_diff(per_query[v][r]["precision"], per_query["V0"][r]["precision"])
                for r in ("fuzzy", "exact")
            }
            for v in per_query
            if v != "V0"
        },
    }
    return section, per_query


def substring_section(tracks, per_query) -> dict:
    genres = sorted(tracks["track_genre"].astype(str).str.lower().unique())
    pairs = [(a, b) for a, b in combinations(genres, 2) if a in b or b in a]
    v0 = per_query["V0"]
    return {
        "fuzzy_minus_exact_V0": paired_mean_diff(
            v0["fuzzy"]["precision"], v0["exact"]["precision"]
        ),
        "n_genres": len(genres),
        "substring_pairs": [list(p) for p in pairs],
    }


def rmse_section(interactions) -> dict:
    test_index = interactions.sample(frac=0.2, random_state=42).index
    train = interactions.drop(test_index)
    published = legacy.rating_predictions(interactions, test_index, leakage_free=False)
    clean = legacy.rating_predictions(interactions, test_index, leakage_free=True)
    y = published["y_true"]
    test = interactions.loc[test_index]
    global_mean = float(train["rating"].mean())
    user_mean = train.groupby("user_id")["rating"].mean()
    b1 = np.full(len(y), global_mean)
    b2 = test["user_id"].map(user_mean).fillna(global_mean).to_numpy(dtype=float)
    fb = published["fallback"]
    ui_all = interactions.pivot_table(index="track_id", columns="user_id", values="rating")
    in_matrix = [
        ui_all.at[t, u] == r
        for t, u, r in zip(test["track_id"], test["user_id"], test["rating"], strict=True)
    ]

    def block(pred):
        return {"rmse": rmse_ci(y, pred), "mae": float(mae(y, pred))}

    return {
        "n_test": len(y),
        "n_train": len(train),
        "share_test_ratings_in_fitted_matrix": float(np.mean(in_matrix)),
        "C0_published": {
            **block(published["y_pred"]),
            "n_prediction_is_truth": int(fb.sum()),
            "rmse_without_truth_rows": float(rmse(y[~fb], published["y_pred"][~fb])),
        },
        "C1_leakage_free": {
            **block(clean["y_pred"]),
            "coverage_by_neighbours": float(1 - clean["fallback"].mean()),
        },
        "B1_global_mean": {**block(b1), "value": global_mean},
        "B2_user_mean": block(b2),
        "paired_rmse_diff": {
            "C0_minus_B1": paired_rmse_diff(y, published["y_pred"], b1),
            "C1_minus_B1": paired_rmse_diff(y, clean["y_pred"], b1),
            "C1_minus_B2": paired_rmse_diff(y, clean["y_pred"], b2),
        },
    }


def simulation_section(tracks, interactions) -> dict:
    m = interactions.merge(tracks[["track_id", "track_genre"]], on="track_id", how="left")
    shares, low, genres_hi = [], [], []
    for _, g in m.groupby("user_id"):
        hi = g[g["rating"] >= 4]
        top3 = hi["track_genre"].value_counts().head(3).sum()
        shares.append(top3 / len(hi))
        low.append(int((g["rating"] <= 2).sum()))
        genres_hi.append(hi["track_genre"].nunique())
    per_user = interactions.groupby("user_id").size()
    return {
        "n_users": int(interactions["user_id"].nunique()),
        "n_ratings": len(interactions),
        "n_rated_tracks": int(interactions["track_id"].nunique()),
        "rating_counts": {str(k): int(v) for k, v in interactions["rating"].value_counts().items()},
        "ratings_per_user": {"min": int(per_user.min()), "max": int(per_user.max())},
        "low_ratings_per_user": {"min": min(low), "max": max(low)},
        "genres_rated_high_per_user": {"min": min(genres_hi), "max": max(genres_hi)},
        "share_high_ratings_in_top3_genres": {"min": min(shares), "mean": float(np.mean(shares))},
        "has_timestamps": "timestamp" in interactions.columns,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=Path("data/legacy"))
    ap.add_argument("--out", type=Path, default=Path("results/m2_legacy_audit.json"))
    args = ap.parse_args(argv)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    t0 = time.time()
    paths = fetch_data(args.data_dir)
    tracks = pd.read_csv(paths["spotify_tracks_final.csv"])
    scaled = pd.read_csv(paths["spotify_features_normalized.csv"])
    interactions = pd.read_csv(paths["user_interactions.csv"])
    queries = legacy.query_tracks(tracks)

    ranking, per_query = ranking_section(tracks, scaled, interactions, queries)
    rmse_part = rmse_section(interactions)
    observed = {
        "precision_at_10": float(np.mean(per_query["V0"]["fuzzy"]["precision"])),
        "recall_at_10": float(np.mean(per_query["V0"]["fuzzy"]["recall"])),
        "rmse": rmse_part["C0_published"]["rmse"]["value"],
        "mae": rmse_part["C0_published"]["mae"],
    }
    gate = {
        "published": PUBLISHED,
        "observed": observed,
        "tolerance": TOLERANCE,
        "passed": all(abs(observed[k] - v) <= TOLERANCE for k, v in PUBLISHED.items()),
    }
    print(json.dumps(gate, indent=2), flush=True)
    result = {
        "experiment": "m2_legacy_audit",
        "protocol": "docs/protocols/m2_legacy_audit.md",
        "status": "OK" if gate["passed"] else "FAILED",
        "reproduction_gate": gate,
        "data": {"source_commit": SOURCE_COMMIT, "sha256": FILES},
        "environment": {
            "git_commit": git_commit(),
            "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
            "runner": os.environ.get("RUNNER_OS", platform.system()),
            "versions": versions(),
            "started_utc": started,
            "seconds": round(time.time() - t0, 1),
        },
        "not_reproducible": {
            "precision_at_10_before_index_fix": (
                "about 4.2% in the course report; no code or output"
            ),
            "rmse_0.9415": "CV and course report; notebook version 3 prints 0.9474",
        },
    }
    if gate["passed"]:
        result.update(
            ranking=ranking,
            substring=substring_section(tracks, per_query),
            rmse=rmse_part,
            simulation=simulation_section(tracks, interactions),
        )
    result["environment"]["seconds"] = round(time.time() - t0, 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
