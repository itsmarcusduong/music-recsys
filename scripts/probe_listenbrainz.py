"""M7 feasibility probe (issue #33): what do ListenBrainz dumps contain, and what fits the runner?

Reads from https://data.metabrainz.org/pub/musicbrainz/listenbrainz/ : the member list of the
latest sample dump; the newest non-empty incremental listens dump (about one day); the head of the
latest full spark dump (Parquet; time profile per file); and the head of the latest full listens
dump (JSON; Spotify links, services, clients). Heads are streamed up to a byte and time budget
and never stored whole. Records fields, users, time span, the share of listens with a
MusicBrainz id or a Spotify link, duplicates, licence files, peak memory and disk. Trains nothing
and computes no quality metric.

    python scripts/probe_listenbrainz.py [--out results/m7_data_probe.json]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from music_recsys.listenbrainz import (
    BASE_URL,
    Chain,
    ListenStats,
    head_text,
    index_links,
    iter_json_lines,
    json_shape,
    listen_time_profile,
    parquet_file_stats,
    stream_members,
    tar_header_offset,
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


def read_listens_archive(
    url: str, max_bytes: int | None = None, max_seconds: float | None = None
) -> dict:
    """Stream a .tar.zst of JSON-lines listen files, to the end or up to a budget."""
    stats = ListenStats()
    members: list[dict] = []
    texts: dict[str, str] = {}
    shapes: list = []

    def on_member(m, f) -> None:
        members.append({"name": m.name, "bytes": m.size})
        base = Path(m.name).name
        if m.name.endswith(".listens"):
            docs = iter_json_lines(f)
            for doc in docs:
                if len(shapes) < 3:
                    shape = json_shape(doc)
                    if shape not in shapes:
                        shapes.append(shape)
                stats.add(doc)
        elif any(h in base.upper() for h in TEXT_HINTS) and m.size < 200_000:
            texts[m.name] = head_text(f)

    t0 = time.monotonic()
    with open_stream(url) as r:
        read = stream_members(r, on_member, max_bytes=max_bytes, max_seconds=max_seconds, zstd=True)
    out = {"url": url, **read, "seconds": round(time.monotonic() - t0, 1)}
    if len(members) <= 100:
        out["members"] = members
    s = stats.summary()
    s["first_listen"], s["last_listen"] = iso(s["first_listen"]), iso(s["last_listen"])
    out.update(
        stats=s,
        files=len(members),
        largest_files=sorted(members, key=lambda x: -x["bytes"])[:10],
        texts=texts,
        json_shapes=shapes,
    )
    return out


def dump_time(url: str) -> int:
    m = re.search(r"-(\d{8})-(\d{6})-full", url)
    if not m:
        raise RuntimeError(f"no dump date in {url}")
    return int(
        datetime.strptime("".join(m.groups()), "%Y%m%d%H%M%S")
        .replace(tzinfo=timezone.utc)
        .timestamp()
    )


def open_tail(url: str, max_bytes: int) -> tuple:
    """Open the last ``max_bytes`` of a tar over HTTP, starting at the first member header."""
    head = urllib.request.Request(url, headers=UA, method="HEAD")
    with urllib.request.urlopen(head, timeout=60) as r:
        size = int(r.headers["Content-Length"])
        ranges = r.headers.get("Accept-Ranges")
    start = max(0, (size - max_bytes) // 512 * 512)
    req = urllib.request.Request(url, headers={**UA, "Range": f"bytes={start}-"})
    r = urllib.request.urlopen(req, timeout=120)
    if r.status != 206:
        r.close()
        raise RuntimeError(f"server ignored the Range request (status {r.status}, {ranges})")
    skipped = 0
    while True:  # a member can be gigabytes long: scan 32 MiB windows until a header
        chunk = r.read(32 << 20)
        if not chunk:
            r.close()
            raise RuntimeError("no tar header in the tail")
        off = tar_header_offset(chunk)
        if off is not None:
            break
        skipped += len(chunk)
    info = {
        "archive_bytes": size,
        "accept_ranges": ranges,
        "tail_start": start + skipped + off,
        "bytes_skipped_to_first_header": skipped + off,
    }
    return Chain(chunk[off:], r), r, info


def read_spark_head(url: str, max_bytes: int, max_seconds: float, tail: bool = False) -> dict:
    """Stream the first (or, with ``tail``, the last) Parquet files of a spark dump.

    Each file is summarised then deleted. The spark dump is ordered by month, oldest first, so
    the tail holds the most recent listens.
    """
    ref = dump_time(url)
    tmp = Path(tempfile.mkdtemp(prefix="lb-spark-"))
    files: list[dict] = []
    texts: dict[str, str] = {}
    months: Counter = Counter()
    users: set = set()
    mbids: set = set()
    windows = {d: {"listens": 0, "users": set()} for d in (30, 60, 365)}
    span = {"first": None, "last": None}

    def on_member(m, f) -> None:
        if m.name.endswith(".parquet"):
            path = tmp / "part.parquet"
            with open(path, "wb") as out:
                shutil.copyfileobj(f, out, length=8 << 20)
            free = shutil.disk_usage(tmp).free
            stats = parquet_file_stats(str(path))
            prof = listen_time_profile(str(path), ref)
            path.unlink()
            months.update(prof["by_month"])
            mbids.update(prof["recording_mbids"])
            users.update(prof["users_last_365d"])
            for d, w in windows.items():
                w["listens"] += prof[f"listens_last_{d}d"]
                w["users"] |= prof[f"users_last_{d}d"]
            for k, pick in (("first", min), ("last", max)):
                if prof[k] is not None:
                    span[k] = prof[k] if span[k] is None else pick(span[k], prof[k])
            files.append(
                {
                    "name": m.name,
                    "bytes": m.size,
                    "rows": stats["rows"],
                    "users": stats.get("users"),
                    "user_id_min": prof["user_id_min"],
                    "user_id_max": prof["user_id_max"],
                    "first": iso(prof["first"]),
                    "last": iso(prof["last"]),
                    "disk_free_gb": round(free / 2**30, 1),
                }
            )
            if len(files) == 1:
                schema.update(stats["schema"])
            for c, v in stats["non_null_share"].items():
                non_null.setdefault(c, []).append((stats["rows"], v))
            log(f"spark {m.name}: {m.size / 2**20:.0f} MiB, {stats['rows']:,} rows")
        elif m.size < 200_000:
            texts[m.name] = head_text(f)

    schema: dict = {}
    non_null: dict = {}
    t0 = time.monotonic()
    where: dict = {}
    if tail:
        stream, resp, where = open_tail(url, max_bytes)
        with resp:
            read = stream_members(stream, on_member, max_seconds=max_seconds)
    else:
        with open_stream(url) as r:
            read = stream_members(r, on_member, max_bytes=max_bytes, max_seconds=max_seconds)
    secs = time.monotonic() - t0
    shutil.rmtree(tmp, ignore_errors=True)
    rows = sum(f["rows"] for f in files)
    return {
        "url": url,
        "dump_time": iso(ref),
        "part": "tail" if tail else "head",
        **where,
        **read,
        "seconds": round(secs, 1),
        "mb_per_second": round(read["bytes_read"] / 2**20 / secs, 1) if secs else None,
        "totals": {
            "parquet_files": len(files),
            "listens": rows,
            "users_with_listens_in_last_365d": len(users),
            "distinct_recording_mbids": len(mbids),
            "first_listen": iso(span["first"]),
            "last_listen": iso(span["last"]),
            **{f"listens_last_{d}d": w["listens"] for d, w in windows.items()},
            **{f"users_last_{d}d": len(w["users"]) for d, w in windows.items()},
            "non_null_share": {
                c: round(sum(n * v for n, v in xs) / rows, 4) if rows else 0.0
                for c, xs in non_null.items()
            },
        },
        "listens_by_month": dict(sorted(months.items())),
        "schema": schema,
        "parquet_files": files,
        "texts": texts,
    }


def newest_incremental_with_listens(max_dirs: int = 6) -> dict:
    """Try the newest incremental directories until one listens dump holds listens."""
    dirs = sorted(d for d in index_links(get_text(BASE_URL + "incremental/")) if d.endswith("/"))
    tried = []
    last = None
    for d in reversed(dirs[-max_dirs:]):
        url = BASE_URL + "incremental/" + d
        files = index_links(get_text(url))
        tried.append({"dir": d, "files": files})
        listens = [f for f in files if "listens-dump" in f and f.endswith(".tar.zst")]
        if not listens:
            continue
        out = read_listens_archive(url + listens[0])
        if out["stats"]["listens"] > 0:
            out["tried"] = tried
            return out
        last = out
    return {"tried": tried, "stats": None, "last_read": last}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/m7_data_probe.json")
    ap.add_argument("--spark-gb", type=float, default=8.0, help="size of the tail to read")
    ap.add_argument("--spark-minutes", type=float, default=30.0)
    args = ap.parse_args(argv)

    started = datetime.now(timezone.utc)
    result: dict = {
        "milestone": "M7",
        "earlier_runs": {
            "49389323884": "sample dump is metadata only; spark head = oldest months (2002-2007)",
            "49393096937": "listens JSON not parsed (field format); spark dump ordered by month",
            "49395209779": "JSON time field is 'timestamp'; tail member longer than 32 MiB",
        },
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
    full = latest_dir(BASE_URL + "fullexport/", "full")
    steps = {
        "incremental": newest_incremental_with_listens,
        "spark_tail": lambda: read_spark_head(
            pick_file(full, "spark-dump", ".tar"),
            int(args.spark_gb * 2**30),
            args.spark_minutes * 60,
            tail=True,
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
