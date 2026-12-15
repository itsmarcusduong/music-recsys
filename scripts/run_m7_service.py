"""M7 service: the ListenBrainz kNN artifact with titles and Spotify links, and its parity gate.

Protocol: docs/protocols/m7_service.md. Writes results/m7_service.json and
models/knn30d_listenbrainz.npz (a workflow artifact, never committed).

    python scripts/run_m7_service.py [--out results/m7_service.json]
"""

from __future__ import annotations

import argparse
import gc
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

from music_recsys.artifact import build_artifact
from music_recsys.listenbrainz import (
    BASE_URL,
    catalog_metadata,
    drop_exact_duplicates,
    index_links,
    iter_json_lines,
    read_spark_listens,
    spotify_by_msid,
    stream_members,
)
from music_recsys.metrics import mean_ci, ndcg_at_k, recall_at_k
from music_recsys.temporal import DAY, boundaries, build_phase


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m3 = _load("run_m3_baselines")
m5 = _load("run_m5_service")
m7 = _load("run_m7_replication")

M7_RESULTS = Path(__file__).parents[1] / "results" / "m7_listenbrainz.json"
TOLERANCE = 5e-5


def load_with_meta(source: str):
    with m7.open_source(source) as f:
        d = read_spark_listens(f, log=m3.log, collect_meta=True)
    uid, item, ts = d.pop("uid"), d.pop("item"), d.pop("ts")  # d keeps only the metadata
    observed = {
        "files": len(d["files"]),
        "rows": d["rows"],
        "first": m7.iso(ts.min()) if len(ts) else None,
        "last": m7.iso(ts.max()) if len(ts) else None,
    }
    gate = {"expected": m7.GATE, "observed": observed, "passed": observed == m7.GATE}
    uid, item, ts, _ = drop_exact_duplicates(uid, item, ts)
    keep = ts <= m7.T_MAX
    uid, item, ts = uid[keep], item[keep], ts[keep]
    del keep
    m3.log(f"loaded {len(ts):,} positives")
    return (
        uid.astype(np.int64),
        item.astype(np.int64),
        ts,
        d,
        gate,
    )


def parity(uid, item, ts, catalog_size: int) -> dict:
    """Score the serving code on the M7 test day; must equal the M7 test NDCG@10 of K50-30d."""
    bounds = boundaries(m7.T_MAX)["test"]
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


def incremental_links(wanted: set[str], max_seconds: float, report: list) -> dict[str, str]:
    """Spotify ids for ``wanted`` msids from the newest incremental dumps, until the time budget."""
    start = time.time()
    counts: dict = {}
    links: dict[str, str] = {}

    def get(url: str) -> str:
        return urllib.request.urlopen(url, timeout=60).read().decode()

    dirs = sorted(d for d in index_links(get(BASE_URL + "incremental/")) if d.endswith("/"))
    for d in reversed(dirs):
        if time.time() - start > max_seconds:
            break
        url = BASE_URL + "incremental/" + d
        files = [f for f in index_links(get(url)) if "listens-dump" in f and f.endswith(".tar.zst")]
        if not files:
            continue
        entry = {"dump": files[0], "listens": 0}
        report.append(entry)

        def on_member(m, f, entry=entry) -> None:
            if m.name.endswith(".listens"):

                def lines():
                    for x in iter_json_lines(f):
                        entry["listens"] += 1
                        yield x

                links.update(spotify_by_msid(lines(), wanted, counts))

        with urllib.request.urlopen(url + files[0], timeout=120) as r:
            stream_members(r, on_member, zstd=True)
        m3.log(f"{files[0]}: {entry['listens']:,} listens, {len(counts):,} msids linked")
    return links


def coverage(art, uid, item, ts, spotify: list[str]) -> dict:
    has = np.array([bool(s) for s in spotify])
    recent = ts > m7.T_MAX - 30 * DAY
    pos = {int(i): p for p, i in enumerate(art.catalog)}
    counts = np.zeros(len(art.catalog), dtype=np.int64)
    for i, c in zip(*np.unique(item[recent], return_counts=True), strict=True):
        p = pos.get(int(i))
        if p is not None:
            counts[p] = c
    fallback10 = art.fallback[:10]
    return {
        "catalog_items_with_link": int(has.sum()),
        "catalog_share_with_link": round(float(has.mean()), 4),
        "last_30d_catalog_listens_on_linked_items": round(
            float(counts[has].sum() / counts.sum()), 4
        ),
        "fallback_top10_with_link": int(has[fallback10].sum()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=m7.URL)
    ap.add_argument("--out", type=Path, default=Path("results/m7_service.json"))
    ap.add_argument("--model", type=Path, default=Path("models/knn30d_listenbrainz.npz"))
    ap.add_argument("--m7-results", type=Path, default=M7_RESULTS)
    ap.add_argument("--incremental-minutes", type=float, default=25.0)
    ap.add_argument("--no-incremental", action="store_true", help="tests: no network for links")
    args = ap.parse_args(argv)
    t0 = time.time()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    m7_res = json.loads(args.m7_results.read_text(encoding="utf-8"))
    size = m7_res["settings"]["catalog_size"]
    uid, item, ts, d, data_gate = load_with_meta(args.source)
    result = {
        "experiment": "m7_service",
        "protocol": "docs/protocols/m7_service.md",
        "data_gate": data_gate,
    }
    gate = {"passed": False}
    if data_gate["passed"]:
        p = parity(uid, item, ts, size)
        expected = m7_res["test"]["new"]["K50-30d"]["ndcg_at_10"]["value"]
        gate = {
            "expected_m7_test_ndcg_at_10": expected,
            "observed": p["ndcg_at_10"]["value"],
            "tolerance": TOLERANCE,
            "passed": abs(p["ndcg_at_10"]["value"] - expected) <= TOLERANCE,
            "details": p,
        }
        m3.log(f"parity {gate}")
        gc.collect()
    result["parity_gate"] = gate
    result["status"] = "OK" if gate["passed"] else "FAILED"
    if gate["passed"]:
        t = time.time()
        art = build_artifact(
            uid,
            item,
            ts,
            m7.T_MAX,
            catalog_size=size,
            meta={
                "dataset": "ListenBrainz",
                "source": "ListenBrainz spark dump 2789 (CC0), listens 2026-08-31 to 2026-11-15",
                "m7_test_outcome": m7_res["test"]["outcome"],
            },
        )
        build_s = round(time.time() - t, 1)
        meta = catalog_metadata(art.catalog, d)
        del d
        report: list = []
        links = {}
        if not args.no_incremental:
            links = incremental_links(set(meta["msid_pos"]), args.incremental_minutes * 60, report)
        spotify = [""] * len(art.catalog)
        for msid, sid in links.items():
            spotify[meta["msid_pos"][msid]] = spotify[meta["msid_pos"][msid]] or sid
        art.item_title = np.array(meta["title"], dtype=np.str_)
        art.item_artist = np.array(meta["artist"], dtype=np.str_)
        art.item_spotify = np.array(spotify, dtype=np.str_)
        args.model.parent.mkdir(parents=True, exist_ok=True)
        art.save(args.model)
        result["artifact"] = {
            "path": str(args.model),
            "bytes": args.model.stat().st_size,
            "build_seconds": build_s,
            "users": len(art.users),
            "catalog_size": len(art.catalog),
            "items_with_title": int(sum(1 for x in meta["title"] if x)),
            "meta": art.meta,
        }
        result["spotify_links"] = {
            "incremental_dumps": report,
            "msids_with_link": len(links),
            **coverage(art, uid, item, ts, spotify),
        }
        result["latency"] = m5.latency(args.model)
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
