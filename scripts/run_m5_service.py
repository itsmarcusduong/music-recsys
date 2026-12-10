"""M5: parity gate, production artifact and latency of the service.

Protocol: docs/protocols/m5_service.md. Writes results/m5_service.json and models/knn30d.npz.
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

from music_recsys.artifact import build_artifact
from music_recsys.metrics import mean_ci, ndcg_at_k, recall_at_k
from music_recsys.serving import KnnArtifact
from music_recsys.temporal import boundaries, build_phase

_spec = importlib.util.spec_from_file_location(
    "run_m3_baselines", Path(__file__).parent / "run_m3_baselines.py"
)
m3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m3)

M4_RESULTS = Path(__file__).parents[1] / "results" / "m4_recency.json"
TOLERANCE = 5e-5
BUDGET_P95_MS = 100.0


def parity(uid, item, ts, catalog_size: int) -> dict:
    """Score the serving code on the M3 test day; must equal the M4 test NDCG@10 of K50-30d."""
    bounds = boundaries(m3.GATE["t_max"])["test"]
    phase = build_phase(uid, item, ts, bounds, catalog_size)
    art = build_artifact(uid, item, ts, bounds["train_end"], catalog_size=catalog_size)
    ndcg, r100, fallback = [], [], 0
    for u, targets in zip(phase.users.tolist(), phase.targets_new, strict=True):
        items, fb = art.recommend_user(u, k=100)
        ranked = [i for i, _ in items]
        ndcg.append(ndcg_at_k(ranked, targets, 10))
        r100.append(recall_at_k(ranked, targets, 100))
        fallback += fb
    return {
        "users": len(ndcg),
        "users_with_fallback": fallback,
        "ndcg_at_10": mean_ci(ndcg),
        "recall_at_100": mean_ci(r100),
    }


def percentiles(ms: list[float]) -> dict:
    a = np.array(ms)
    return {f"p{q}": round(float(np.percentile(a, q)), 3) for q in (50, 95, 99)} | {"n": len(a)}


def latency(path: Path) -> dict:
    from fastapi.testclient import TestClient

    from music_recsys import api

    t = time.time()
    art = KnnArtifact.load(path)
    load_s = round(time.time() - t, 2)
    api.state["model"] = art
    rng = np.random.default_rng(0)
    out = {"load_seconds": load_s}
    with TestClient(api.app) as client:
        for u in art.users[:50]:
            client.get(f"/users/{int(u)}/recommendations")
        users, sessions = [], []
        fallbacks = 0
        for u in rng.choice(art.users, 1000):
            t = time.perf_counter()
            r = client.get(f"/users/{int(u)}/recommendations", params={"k": 10})
            users.append((time.perf_counter() - t) * 1000)
            fallbacks += r.json()["fallback"]
        for _ in range(200):
            recent = rng.choice(art.catalog, 20, replace=False).tolist()
            t = time.perf_counter()
            client.post("/recommendations", json={"recent_items": recent, "k": 10})
            sessions.append((time.perf_counter() - t) * 1000)
    out["known_user_ms"] = percentiles(users)
    out["known_user_fallback_share"] = fallbacks / 1000
    out["session_20_items_ms"] = percentiles(sessions)
    out["budget_p95_ms"] = BUDGET_P95_MS
    out["within_budget"] = (
        out["known_user_ms"]["p95"] <= BUDGET_P95_MS
        and out["session_20_items_ms"]["p95"] <= BUDGET_P95_MS
    )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=Path("data/yambda"))
    ap.add_argument("--out", type=Path, default=Path("results/m5_service.json"))
    ap.add_argument("--model", type=Path, default=Path("models/knn30d.npz"))
    ap.add_argument("--m4-results", type=Path, default=M4_RESULTS)
    args = ap.parse_args(argv)
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    m4 = json.loads(args.m4_results.read_text(encoding="utf-8"))
    size = m4["settings"]["catalog_size"]
    uid, item, ts, data_gate = m3.load_positives(args.cache)
    result = {"experiment": "m5_service", "protocol": "docs/protocols/m5_service.md"}
    result["data_gate"] = data_gate
    gate = {"passed": False}
    if data_gate["passed"]:
        p = parity(uid, item, ts, size)
        expected = m4["test"]["new"]["K50-30d"]["ndcg_at_10"]["value"]
        observed = p["ndcg_at_10"]["value"]
        gate = {
            "expected_m4_test_ndcg_at_10": expected,
            "observed": observed,
            "tolerance": TOLERANCE,
            "passed": abs(observed - expected) <= TOLERANCE,
            "details": p,
        }
        m3.log(f"parity {gate}")
    result["parity_gate"] = gate
    result["status"] = "OK" if gate["passed"] else "FAILED"
    if gate["passed"]:
        t = time.time()
        art = build_artifact(uid, item, ts, m3.GATE["t_max"], catalog_size=size)
        build_s = round(time.time() - t, 1)
        del uid, item, ts
        args.model.parent.mkdir(parents=True, exist_ok=True)
        art.meta["data_revision"] = m3.REVISION
        art.save(args.model)
        result["artifact"] = {
            "path": str(args.model),
            "bytes": args.model.stat().st_size,
            "build_seconds": build_s,
            "users": len(art.users),
            "meta": art.meta,
        }
        m3.log(f"artifact {result['artifact']}")
        result["latency"] = latency(args.model)
        m3.log(f"latency {result['latency']}")
        result["status"] = "OK" if result["latency"]["within_budget"] else "OVER_BUDGET"
    result["environment"] = {
        "git_commit": m3.git_commit(),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "versions": m3.versions(),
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
