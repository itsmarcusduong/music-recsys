"""M7: replicate the M4 comparison (K50-30d vs P-7d) on ListenBrainz.

Protocol: docs/protocols/m7_listenbrainz.md. Writes results/m7_listenbrainz.json.

    python scripts/run_m7_replication.py [--out results/m7_listenbrainz.json] [--source URL|PATH]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import resource
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from music_recsys import models
from music_recsys.listenbrainz import BASE_URL, drop_exact_duplicates, read_spark_listens
from music_recsys.metrics import mean_ci, paired_mean_diff
from music_recsys.temporal import boundaries, build_phase


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m3 = _load("run_m3_baselines")
m4 = _load("run_m4_recency")

DUMP = "listenbrainz-dump-2789-20261115-000003-full"
URL = f"{BASE_URL}fullexport/{DUMP}/listenbrainz-spark-dump-2789-20261115-000003-full.tar"
OFFSET = 254_376_861_184  # results/m7_data_probe.json: first member header of the last 8 GiB
GATE = {
    "files": 49,
    "rows": 105_658_444,
    "first": "2026-08-31T17:37:43+00:00",
    "last": "2026-11-15T00:00:00+00:00",
}
T_MAX = 1_794_700_800  # 2026-11-15T00:00:00Z
CATALOG = 50_000
REFERENCE = "P-7d"
CONFIRMATORY = "K50-30d"
EXPLORATORY = ["P-all", "P-1d", "K50", "A64-30d"]
METRICS = m3.METRICS
UA = {"User-Agent": "music-recsys-m7 (github.com/itsmarcusduong/music-recsys)"}


def iso(t: int) -> str:
    return datetime.fromtimestamp(int(t), timezone.utc).isoformat()


def open_source(source: str):
    """HTTP: a range request from the pinned offset; a local path: the file as is (tests)."""
    if source.startswith("http"):
        req = urllib.request.Request(source, headers={**UA, "Range": f"bytes={OFFSET}-"})
        r = urllib.request.urlopen(req, timeout=120)
        if r.status != 206:
            raise RuntimeError(f"range request refused: status {r.status}")
        return r
    return open(source, "rb")


def load(source: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    with open_source(source) as f:
        d = read_spark_listens(f, log=m3.log)
    uid, item, ts = d["uid"], d["item"], d["ts"]
    observed = {
        "files": len(d["files"]),
        "rows": d["rows"],
        "first": iso(ts.min()) if len(ts) else None,
        "last": iso(ts.max()) if len(ts) else None,
    }
    gate = {"expected": GATE, "observed": observed, "passed": observed == GATE}
    uid, item, ts, removed = drop_exact_duplicates(uid, item, ts)
    keep = ts <= T_MAX
    data = {
        "source": source,
        "byte_offset": OFFSET,
        "first_file": d["files"][0] if d["files"] else None,
        "last_file": d["files"][-1] if d["files"] else None,
        "users": d["users"],
        "items": d["items"],
        "share_with_recording_mbid": d["share_with_recording_mbid"],
        "exact_duplicates_removed": removed,
        "positives": int(keep.sum()),
    }
    return (
        uid[keep].astype(np.int64),
        item[keep].astype(np.int64),
        ts[keep].astype(np.int64),
        {"gate": gate, "data": data},
    )


def factory(phase, uid, item, ts, train_end):
    m3_factory = m3.Factory(phase)

    def make(name: str) -> models.ScoreFn:
        if name in ("P-all", "K50"):
            return m3_factory(name)
        return m4.candidate(name, phase, uid, item, ts, train_end)

    return make


def score(phase, names, make) -> tuple[dict, dict]:
    per_user, summary = {}, {}
    for name in names:
        t = time.time()
        out = models.evaluate(
            make(name), len(phase.users), phase.catalog, phase.targets_new, phase.train
        )
        per_user[name] = {m: out[m] for m in METRICS}
        summary[name] = {
            **{m: mean_ci(out[m]) for m in METRICS},
            "coverage_at_10": out["coverage_at_10"],
            "seconds": round(time.time() - t, 1),
        }
        m3.log(f"{name}: NDCG@10 {summary[name]['ndcg_at_10']['value']:.6f}")
    return summary, per_user


def vs_reference(per_user: dict) -> dict:
    return {
        n: {m: paired_mean_diff(per_user[n][m], per_user[REFERENCE][m]) for m in METRICS}
        for n in per_user
        if n != REFERENCE
    }


def outcome(delta: dict) -> str:
    """Protocol: replicated if the CI is above 0, reversed if below, else not replicated."""
    ci = delta["ndcg_at_10"]
    if ci["ci_low"] > 0:
        return "replicated"
    if ci["ci_high"] < 0:
        return "reversed"
    return "not replicated"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=URL)
    ap.add_argument("--out", type=Path, default=Path("results/m7_listenbrainz.json"))
    ap.add_argument("--catalog", type=int, default=CATALOG)
    args = ap.parse_args(argv)
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    uid, item, ts, info = load(args.source)
    result = {
        "experiment": "m7_listenbrainz",
        "protocol": "docs/protocols/m7_listenbrainz.md",
        "data_gate": info["gate"],
        "data": info["data"],
        "settings": {
            "t_max": T_MAX,
            "catalog_size": args.catalog,
            "reference": REFERENCE,
            "confirmatory": CONFIRMATORY,
            "exploratory_validation_only": EXPLORATORY,
        },
    }
    m3.log(f"data gate {info['gate']}")
    result["status"] = "OK" if info["gate"]["passed"] else "FAILED"
    if info["gate"]["passed"]:
        bounds = boundaries(T_MAX)
        names = [REFERENCE, CONFIRMATORY, *EXPLORATORY]
        val = build_phase(uid, item, ts, bounds["validation"], args.catalog)
        tr_end = bounds["validation"]["train_end"]
        summary, per_user = score(val, names, factory(val, uid, item, ts, tr_end))
        result["validation"] = {
            "stats": val.stats,
            "new": summary,
            "delta_vs_reference": vs_reference(per_user),
        }
        del val, per_user
        test = build_phase(uid, item, ts, bounds["test"], args.catalog)
        te_end = bounds["test"]["train_end"]
        t_summary, t_users = score(
            test, [REFERENCE, CONFIRMATORY], factory(test, uid, item, ts, te_end)
        )
        t_delta = vs_reference(t_users)[CONFIRMATORY]
        result["test"] = {
            "stats": test.stats,
            "new": t_summary,
            "delta_vs_reference": t_delta,
            "outcome": outcome(t_delta),
        }
        m3.log(f"test outcome: {result['test']['outcome']}")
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
    return 0 if info["gate"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
