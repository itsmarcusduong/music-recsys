"""M3: popularity, item kNN and ALS on Yambda-50M with a global temporal split.

Protocol: docs/protocols/m3_baselines.md. Writes results/m3_baselines.json.

    python scripts/run_m3_baselines.py [--catalog-size 50000] [--out results/m3_baselines.json]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from music_recsys import models
from music_recsys.metrics import mean_ci, paired_mean_diff
from music_recsys.temporal import boundaries, build_phase
from music_recsys.yambda import REPO_ID

REVISION = "4dcfdd370180347ac75f6ece07d76cac196e3da4"
FILE = "flat/50m/listens.parquet"
GATE = {"rows": 46_467_212, "t_max": 26_000_000}  # results/m3_data_probe.json
POSITIVE_MIN_RATIO = 50
CANDIDATES = ["P-all", "P-7d", "K50", "K200", "A64", "A128"]  # simplest first
METRICS = ["ndcg_at_10", "recall_at_10", "recall_at_100"]


def log(msg: str) -> None:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"[{time.strftime('%H:%M:%S')}] {msg} (peak {rss:.0f} MB)", flush=True)


def load_positives(cache: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(REPO_ID, FILE, repo_type="dataset", revision=REVISION, cache_dir=cache)
    table = pq.read_table(path, columns=["uid", "item_id", "timestamp", "played_ratio_pct"])
    ts = table.column("timestamp").to_numpy()
    gate = {
        "expected": GATE,
        "observed": {"rows": table.num_rows, "t_max": int(ts.max())},
    }
    gate["passed"] = gate["observed"] == GATE
    pos = table.column("played_ratio_pct").to_numpy() >= POSITIVE_MIN_RATIO
    uid = table.column("uid").to_numpy()[pos].astype(np.int64)
    item = table.column("item_id").to_numpy()[pos].astype(np.int64)
    gate["positives"] = int(pos.sum())
    return uid, item, ts[pos].astype(np.int64), gate


class Factory:
    """Builds the score function of a candidate for one phase; kNN neighbours are shared."""

    def __init__(self, phase):
        self.phase = phase
        self._neighbours = None

    def __call__(self, name: str) -> models.ScoreFn:
        p = self.phase
        if name == "P-all":
            return models.popularity(p.pop_all)
        if name == "P-7d":
            return models.popularity(p.pop_recent)
        if name.startswith("K"):
            if self._neighbours is None:
                self._neighbours = models.knn_neighbours(p.full_train, k_max=200)
            return models.knn(p.train, *self._neighbours, k=int(name[1:]))
        if name.startswith("A"):
            return models.als(p.full_train, p.eval_rows, factors=int(name[1:]))
        if name == "H":
            return models.history(p.train)
        raise ValueError(name)


def run(phase, names: list[str], task: str) -> tuple[dict, dict]:
    factory = Factory(phase)
    targets = phase.targets_new if task == "new" else phase.targets_all
    exclude = phase.train if task == "new" else None
    per_user, summary = {}, {}
    for name in names:
        t = time.time()
        out = models.evaluate(factory(name), len(phase.users), phase.catalog, targets, exclude)
        per_user[name] = {m: out[m] for m in METRICS}
        summary[name] = {
            **{m: mean_ci(out[m]) for m in METRICS},
            "coverage_at_10": out["coverage_at_10"],
            "seconds": round(time.time() - t, 1),
        }
        log(f"{task} {name}: NDCG@10 {summary[name]['ndcg_at_10']['value']:.4f}")
    return summary, per_user


def diffs(per_user: dict, against: str) -> dict:
    return {
        name: {m: paired_mean_diff(per_user[name][m], per_user[against][m]) for m in METRICS}
        for name in per_user
        if name != against
    }


def select(per_user: dict) -> dict:
    """Simplest candidate whose paired ΔNDCG@10 against the best has a CI containing 0."""
    means = {n: float(np.mean(per_user[n]["ndcg_at_10"])) for n in CANDIDATES}
    best = max(CANDIDATES, key=lambda n: means[n])
    vs_best = {
        n: paired_mean_diff(per_user[n]["ndcg_at_10"], per_user[best]["ndcg_at_10"])
        for n in CANDIDATES
        if n != best
    }
    tied = [n for n in CANDIDATES if n == best or vs_best[n]["ci_high"] >= 0]
    return {"best": best, "delta_ndcg_vs_best": vs_best, "selected": tied[0]}


def git_commit() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def versions() -> dict:
    import implicit
    import pyarrow
    import scipy

    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "pyarrow": pyarrow.__version__,
        "implicit": implicit.__version__,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog-size", type=int, default=50_000)
    ap.add_argument("--cache", type=Path, default=Path("data/yambda"))
    ap.add_argument("--out", type=Path, default=Path("results/m3_baselines.json"))
    args = ap.parse_args(argv)
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    uid, item, ts, gate = load_positives(args.cache)
    log(f"gate {gate}")
    result = {
        "experiment": "m3_baselines",
        "protocol": "docs/protocols/m3_baselines.md",
        "status": "OK" if gate["passed"] else "FAILED",
        "reproduction_gate": gate,
        "data": {"repo_id": REPO_ID, "revision": REVISION, "file": FILE},
        "settings": {
            "positive": f"played_ratio_pct >= {POSITIVE_MIN_RATIO}",
            "catalog_size": args.catalog_size,
            "candidates": CANDIDATES,
            "bootstrap": {"resamples": 2000, "seed": 0},
        },
    }
    if gate["passed"]:
        bounds = boundaries(GATE["t_max"])
        result["split"] = bounds

        val = build_phase(uid, item, ts, bounds["validation"], args.catalog_size)
        log(f"validation phase {val.stats}")
        val_summary, val_users = run(val, CANDIDATES, "new")
        choice = select(val_users)
        log(f"selection {choice['best']} -> {choice['selected']}")
        result["validation"] = {
            "stats": val.stats,
            "new": val_summary,
            "new_delta_vs_P-7d": diffs(val_users, "P-7d"),
            "selection": choice,
        }
        del val, val_users

        selected = choice["selected"]
        reference = "P-7d" if selected != "P-7d" else "P-all"
        test = build_phase(uid, item, ts, bounds["test"], args.catalog_size)
        log(f"test phase {test.stats}")
        new_summary, new_users = run(test, [reference, selected], "new")
        all_summary, all_users = run(test, [reference, selected, "H"], "all")
        result["test"] = {
            "stats": test.stats,
            "selected": selected,
            "reference": reference,
            "new": new_summary,
            "new_delta_vs_reference": diffs(new_users, reference),
            "all_exploratory": all_summary,
            "all_delta_vs_reference_exploratory": diffs(all_users, reference),
        }
    result["environment"] = {
        "git_commit": git_commit(),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "versions": versions(),
        "cpu_count": os.cpu_count(),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        "started_utc": started,
        "seconds": round(time.time() - t0, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
