"""M3 feasibility probe: does Yambda-50M fit the GitHub Actions runner?

Measures file sizes, rows, schema, load time and peak memory, the time span and daily event
counts, and records the dataset revision to pin. Trains nothing and computes no quality metric.

    python scripts/probe_yambda.py [--out results/m3_data_probe.json]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import HfApi, hf_hub_download

from music_recsys.yambda import REPO_ID, summarise_events

SUBSET = "flat/50m"
LOAD = ("listens", "likes", "dislikes")


def peak_rss_mb() -> float:
    # ru_maxrss is in kilobytes on Linux
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def git_commit() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("results/m3_data_probe.json"))
    ap.add_argument("--cache", type=Path, default=Path("data/yambda"))
    args = ap.parse_args(argv)
    t0 = time.time()
    api = HfApi()
    info = api.dataset_info(REPO_ID)
    revision = info.sha
    files = {
        f.path: f.size
        for f in api.list_repo_tree(
            REPO_ID, path_in_repo=SUBSET, repo_type="dataset", revision=revision
        )
        if f.path.endswith(".parquet")
    }
    print(json.dumps(files, indent=2), flush=True)
    result = {
        "experiment": "m3_data_probe",
        "dataset": {"repo_id": REPO_ID, "revision": revision, "subset": SUBSET},
        "files_bytes": files,
        "tables": {},
    }
    for name in LOAD:
        path_in_repo = f"{SUBSET}/{name}.parquet"
        t = time.time()
        local = hf_hub_download(
            REPO_ID, path_in_repo, repo_type="dataset", revision=revision, cache_dir=args.cache
        )
        download_s = round(time.time() - t, 1)
        t = time.time()
        table = pq.read_table(local)
        load_s = round(time.time() - t, 1)
        result["tables"][name] = {
            "download_seconds": download_s,
            "load_seconds": load_s,
            "schema": {f.name: str(f.type) for f in table.schema},
            "in_memory_mb": round(table.nbytes / 2**20, 1),
            "peak_rss_mb_after_load": peak_rss_mb(),
            **summarise_events(table),
        }
        print(name, json.dumps(result["tables"][name]), flush=True)
        del table
    du = shutil.disk_usage(".")
    result["environment"] = {
        "git_commit": git_commit(),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "total_memory_mb": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**20),
        "disk_free_gb_after": round(du.free / 2**30, 1),
        "peak_rss_mb": peak_rss_mb(),
        "started_utc": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"),
        "seconds": round(time.time() - t0, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
