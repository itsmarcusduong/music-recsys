"""M7 feasibility probe (issue #33): what do ListenBrainz dumps contain, and what fits the runner?

Reads three things from https://data.metabrainz.org/pub/musicbrainz/listenbrainz/ :
the latest sample dump (whole), the latest incremental listens dump (whole, about one day), and the
head of the latest full spark dump (streamed up to a byte and time budget, never stored whole).
Records fields, users, time span, the share of listens with a MusicBrainz id or a Spotify link,
duplicates, licence files, peak memory and disk. Trains nothing and computes no quality metric.

    python scripts/probe_listenbrainz.py [--out results/m7_data_probe.json] [--spark-gb 6]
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
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from music_recsys.listenbrainz import (
    BASE_URL,
    ListenStats,
    add_all,
    head_text,
    index_links,
    iter_json_lines,
    parquet_file_stats,
    stream_members,
)

UA = {"User-Agent": "music-recsys-probe (github.com/itsmarcusduong/music-recsys)"}
TEXT_HINTS = ("COPYING", "LICENSE", "README", "TIMESTAMP", "SCHEMA", "DUMP_ID", "SEQUENCE")


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def peak_rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def git_commit() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def get_text(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


def open_stream(url: str):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120)


def latest_dir(url: str, contains: str) -> str:
    dirs = sorted(d for d in index_links(get_text(url)) if d.endswith("/") and contains in d)
    if not dirs:
        raise RuntimeError(f"no directory with '{contains}' at {url}")
    return url + dirs[-1]


def pick_file(dir_url: str, contains: str, suffix: str) -> str:
    files = [f for f in index_links(get_text(dir_url)) if contains in f and f.endswith(suffix)]
    if not files:
        raise RuntimeError(f"no file with '{contains}' and '{suffix}' at {dir_url}")
    return dir_url + files[0]


def iso(t: int | None) -> str | None:
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t is not None else None


def read_listens_archive(url: str) -> dict:
    """Stream a .tar.zst of JSON-lines listen files to the end."""
    stats = ListenStats()
    members: list[dict] = []
    texts: dict[str, str] = {}

    def on_member(m, f) -> None:
        members.append({"name": m.name, "bytes": m.size})
        base = Path(m.name).name
        if m.name.endswith(".listens"):
            add_all(stats, iter_json_lines(f))
        elif any(h in base.upper() for h in TEXT_HINTS) and m.size < 200_000:
            texts[m.name] = head_text(f)

    t0 = time.monotonic()
    with open_stream(url) as r:
        read = stream_members(r, on_member, zstd=True)
    out = {"url": url, **read, "seconds": round(time.monotonic() - t0, 1)}
    s = stats.summary()
    s["first_listen"], s["last_listen"] = iso(s["first_listen"]), iso(s["last_listen"])
    out.update(
        stats=s,
        files=len(members),
        largest_files=sorted(members, key=lambda x: -x["bytes"])[:10],
        texts=texts,
    )
    return out


def read_spark_head(url: str, max_bytes: int, max_seconds: float) -> dict:
    """Stream the first Parquet files of a spark dump; each is summarised then deleted."""
    tmp = Path(tempfile.mkdtemp(prefix="lb-spark-"))
    files: list[dict] = []
    texts: dict[str, str] = {}

    def on_member(m, f) -> None:
        if m.name.endswith(".parquet"):
            path = tmp / "part.parquet"
            with open(path, "wb") as out:
                shutil.copyfileobj(f, out, length=8 << 20)
            free = shutil.disk_usage(tmp).free
            stats = parquet_file_stats(str(path))
            path.unlink()
            files.append(
                {"name": m.name, "bytes": m.size, "disk_free_gb": round(free / 2**30, 1), **stats}
            )
            log(f"spark {m.name}: {m.size / 2**30:.2f} GiB, {stats['rows']:,} rows")
        elif m.size < 200_000:
            texts[m.name] = head_text(f)

    t0 = time.monotonic()
    with open_stream(url) as r:
        read = stream_members(r, on_member, max_bytes=max_bytes, max_seconds=max_seconds)
    secs = time.monotonic() - t0
    shutil.rmtree(tmp, ignore_errors=True)
    return {
        "url": url,
        **read,
        "seconds": round(secs, 1),
        "mb_per_second": round(read["bytes_read"] / 2**20 / secs, 1) if secs else None,
        "parquet_files": files,
        "texts": texts,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/m7_data_probe.json")
    ap.add_argument("--spark-gb", type=float, default=6.0)
    ap.add_argument("--spark-minutes", type=float, default=20.0)
    args = ap.parse_args(argv)

    started = datetime.now(timezone.utc)
    result: dict = {
        "milestone": "M7",
        "issue": 33,
        "purpose": "feasibility probe, no model and no quality metric",
        "accessed": started.isoformat(),
        "base_url": BASE_URL,
        "git_commit": git_commit(),
        "env": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "cpus": os.cpu_count(),
        },
        "errors": {},
    }
    steps = {
        "sample": lambda: read_listens_archive(
            pick_file(latest_dir(BASE_URL + "sample/", "sample"), "sample-dump", ".tar.zst")
        ),
        "incremental": lambda: read_listens_archive(
            pick_file(
                latest_dir(BASE_URL + "incremental/", "incremental"), "listens-dump", ".tar.zst"
            )
        ),
        "spark_head": lambda: read_spark_head(
            pick_file(latest_dir(BASE_URL + "fullexport/", "full"), "spark-dump", ".tar"),
            int(args.spark_gb * 2**30),
            args.spark_minutes * 60,
        ),
    }
    for name, step in steps.items():
        log(f"{name}: start")
        try:
            result[name] = step()
            log(f"{name}: done")
        except Exception as e:  # recorded, the other parts still run
            result["errors"][name] = f"{type(e).__name__}: {e}"
            log(f"{name}: FAILED {e}")
    result["runner"] = {
        "peak_rss_mb": peak_rss_mb(),
        "disk_free_gb_at_end": round(shutil.disk_usage(".").free / 2**30, 1),
        "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
    }
    result["status"] = "OK" if not result["errors"] else "PARTIAL"
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    log(f"wrote {args.out} ({result['status']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
