"""M4: recency-aware candidates against 7-day popularity on Yambda-50M.

Protocol: docs/protocols/m4_recency.md. Writes results/m4_recency.json.

    python scripts/run_m4_recency.py [--out results/m4_recency.json]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import resource
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from music_recsys import models
from music_recsys.metrics import mean_ci, paired_mean_diff
from music_recsys.temporal import boundaries, build_phase, weighted_train

_spec = importlib.util.spec_from_file_location(
    "run_m3_baselines", Path(__file__).parent / "run_m3_baselines.py"
)
m3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m3)

M3_RESULTS = Path(__file__).parents[1] / "results" / "m3_baselines.json"
TOLERANCE = 5e-5
REFERENCE = "P-7d"
CANDIDATES = ["P-7d", "P-1d", "P-3d", "A64-log", "A64-30d", "A64-decay", "K50-30d"]
METRICS = m3.METRICS


def candidate(name: str, phase, uid, item, ts, train_end: int) -> models.ScoreFn:
    def matrix(**kw):
        return weighted_train(phase, uid, item, ts, train_end, **kw)

    if name.startswith("P-"):
        days = int(name[2:-1])
        return models.popularity(np.asarray(matrix(since_days=days).sum(axis=0)).ravel())
    if name == "A64":
        return models.als(phase.full_train, phase.eval_rows, factors=64)
    if name == "A64-log":
        m = phase.full_train.copy()
        m.data = np.log1p(m.data)
        return models.als(m, phase.eval_rows, factors=64)
    if name == "A64-30d":
        return models.als(matrix(since_days=30), phase.eval_rows, factors=64)
    if name == "A64-decay":
        return models.als(matrix(half_life_days=7), phase.eval_rows, factors=64)
    if name == "K50-30d":
        recent = matrix(since_days=30)
        idx, sim = models.knn_neighbours(recent, k_max=50)
        return models.knn(recent[phase.eval_rows], idx, sim, k=50)
    raise ValueError(name)


def score(phase, names, uid, item, ts, train_end) -> tuple[dict, dict]:
    per_user, summary = {}, {}
    for name in names:
        t = time.time()
        fn = candidate(name, phase, uid, item, ts, train_end)
        out = models.evaluate(fn, len(phase.users), phase.catalog, phase.targets_new, phase.train)
        per_user[name] = {m: out[m] for m in METRICS}
        summary[name] = {
            **{m: mean_ci(out[m]) for m in METRICS},
            "coverage_at_10": out["coverage_at_10"],
            "seconds": round(time.time() - t, 1),
        }
        m3.log(f"{name}: NDCG@10 {summary[name]['ndcg_at_10']['value']:.6f}")
    return summary, per_user


def deltas(per_user: dict) -> dict:
    return {
        n: {m: paired_mean_diff(per_user[n][m], per_user[REFERENCE][m]) for m in METRICS}
        for n in per_user
        if n != REFERENCE
    }


def select(summary: dict, delta: dict) -> str | None:
    """Eligible: ΔNDCG@10 vs P-7d with CI above 0; selected: the eligible one with best NDCG@10."""
    eligible = [n for n in delta if delta[n]["ndcg_at_10"]["ci_low"] > 0]
    if not eligible:
        return None
    return max(eligible, key=lambda n: summary[n]["ndcg_at_10"]["value"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=Path("data/yambda"))
    ap.add_argument("--out", type=Path, default=Path("results/m4_recency.json"))
    ap.add_argument("--m3-results", type=Path, default=M3_RESULTS)
    args = ap.parse_args(argv)
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    m3_res = json.loads(args.m3_results.read_text(encoding="utf-8"))
    uid, item, ts, data_gate = m3.load_positives(args.cache)
    result = {
        "experiment": "m4_recency",
        "protocol": "docs/protocols/m4_recency.md",
        "data_gate": data_gate,
        "settings": {"catalog_size": m3_res["settings"]["catalog_size"], "candidates": CANDIDATES},
    }
    gate = {"passed": False}
    if data_gate["passed"]:
        bounds = boundaries(m3.GATE["t_max"])
        size = m3_res["settings"]["catalog_size"]
        val = build_phase(uid, item, ts, bounds["validation"], size)
        tr_end = bounds["validation"]["train_end"]
        ref, _ = score(val, ["P-7d", "A64"], uid, item, ts, tr_end)
        expected = {
            n: m3_res["validation"]["new"][n]["ndcg_at_10"]["value"] for n in ("P-7d", "A64")
        }
        observed = {n: ref[n]["ndcg_at_10"]["value"] for n in expected}
        gate = {
            "expected": expected,
            "observed": observed,
            "tolerance": TOLERANCE,
            "passed": all(abs(observed[n] - expected[n]) <= TOLERANCE for n in expected),
        }
        m3.log(f"gate {gate}")
    result["reproduction_gate"] = gate
    result["status"] = "OK" if gate["passed"] else "FAILED"
    if gate["passed"]:
        summary, per_user = score(val, CANDIDATES, uid, item, ts, tr_end)
        delta = deltas(per_user)
        selected = select(summary, delta)
        result["validation"] = {
            "stats": val.stats,
            "new": summary,
            "delta_vs_reference": delta,
            "selected": selected,
        }
        m3.log(f"selected: {selected}")
        del val, per_user
        if selected is not None:
            test = build_phase(uid, item, ts, bounds["test"], size)
            t_end = bounds["test"]["train_end"]
            t_summary, t_users = score(test, [REFERENCE, selected], uid, item, ts, t_end)
            t_delta = deltas(t_users)[selected]
            result["test"] = {
                "stats": test.stats,
                "new": t_summary,
                "delta_vs_reference": t_delta,
                "adopted": t_delta["ndcg_at_10"]["ci_low"] > 0,
                "reference_equals_m3_test": abs(
                    t_summary[REFERENCE]["ndcg_at_10"]["value"]
                    - m3_res["test"]["new"][REFERENCE]["ndcg_at_10"]["value"]
                )
                <= TOLERANCE,
            }
        else:
            result["test"] = "not run: no candidate eligible on validation (protocol)"
    result["environment"] = {
        "git_commit": m3.git_commit(),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "versions": m3.versions(),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        "started_utc": started,
        "seconds": round(time.time() - t0, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
