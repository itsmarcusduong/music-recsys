"""Reading ListenBrainz dumps (M7, issue #33): listens, Spotify links, streamed archives.

Dumps: https://data.metabrainz.org/pub/musicbrainz/listenbrainz/ . A listen is one JSON document
(listens dump) or one Parquet row (spark dump). Nothing here downloads; callers pass file objects.
"""

from __future__ import annotations

import io
import re
import tarfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from html.parser import HTMLParser
from typing import IO, Any

BASE_URL = "https://data.metabrainz.org/pub/musicbrainz/listenbrainz/"
_SPOTIFY_TRACK = re.compile(
    r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?track/|spotify:track:)([A-Za-z0-9]{22})"
)


def spotify_track_id(value: Any) -> str | None:
    """The 22-character Spotify track id in a URL or URI, else None."""
    if not isinstance(value, str):
        return None
    m = _SPOTIFY_TRACK.search(value)
    return m.group(1) if m else None


def listen_spotify_id(listen: dict) -> str | None:
    """Spotify track id of a listen, from ``spotify_id`` or a Spotify ``origin_url``."""
    info = (listen.get("track_metadata") or {}).get("additional_info") or {}
    return spotify_track_id(info.get("spotify_id")) or spotify_track_id(info.get("origin_url"))


def listen_recording_mbid(listen: dict) -> str | None:
    meta = listen.get("track_metadata") or {}
    mapping = meta.get("mbid_mapping") or {}
    info = meta.get("additional_info") or {}
    return mapping.get("recording_mbid") or info.get("recording_mbid") or None


def to_unix(value: Any) -> int | None:
    """Unix seconds from an int/float or an ISO 8601 string; None otherwise."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        from datetime import datetime, timezone

        try:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    return None


def json_shape(value: Any, depth: int = 4) -> Any:
    """Keys and value types of a JSON document, values removed (to record a format, not data)."""
    if isinstance(value, dict):
        if depth == 0:
            return "object"
        return {k: json_shape(v, depth - 1) for k, v in value.items()}
    if isinstance(value, list):
        return [json_shape(value[0], depth - 1)] if value else []
    return type(value).__name__


def msid_key(msid: Any) -> int:
    """64-bit integer key of a ``recording_msid`` (a UUID): its first 16 hex digits.

    Keeps millions of msids as an int64 array instead of Python strings; a collision needs two
    UUIDs sharing 64 bits, which is negligible at this scale.
    """
    if not isinstance(msid, str):
        return 0
    h = msid.replace("-", "")[:16]
    try:
        v = int(h, 16)
    except ValueError:
        return 0
    return v - (1 << 64) if v >= 1 << 63 else v


def listen_user(listen: dict) -> Any:
    return listen.get("user_id", listen.get("user_name"))


class ListenStats:
    """Streaming summary of listens: counts, users, time span, identifiers, duplicates."""

    def __init__(self, top: int = 10) -> None:
        self.top = top
        self.n = 0
        self.users: set = set()
        self.t_min: int | None = None
        self.t_max: int | None = None
        self.with_mbid = 0
        self.with_spotify = 0
        self.with_name = 0
        self.spotify_tracks: set[str] = set()
        self.services: Counter = Counter()
        self.clients: Counter = Counter()
        self.keys: set = set()
        self.duplicates = 0
        self.bad = 0

    def add(self, listen: dict) -> None:
        meta = listen.get("track_metadata")
        t = to_unix(listen.get("listened_at", listen.get("timestamp")))
        if not isinstance(meta, dict) or t is None:
            self.bad += 1
            return
        t = int(t)
        self.n += 1
        user = listen_user(listen)
        self.users.add(user)
        self.t_min = t if self.t_min is None else min(self.t_min, t)
        self.t_max = t if self.t_max is None else max(self.t_max, t)
        if meta.get("track_name") and meta.get("artist_name"):
            self.with_name += 1
        if listen_recording_mbid(listen):
            self.with_mbid += 1
        sid = listen_spotify_id(listen)
        if sid:
            self.with_spotify += 1
            self.spotify_tracks.add(sid)
        info = meta.get("additional_info") or {}
        self.services[str(info.get("music_service") or "(none)")] += 1
        self.clients[str(info.get("submission_client") or "(none)")] += 1
        key = hash((user, t, meta.get("track_name"), meta.get("artist_name")))
        if key in self.keys:
            self.duplicates += 1
        else:
            self.keys.add(key)

    def summary(self) -> dict:
        share = (lambda k: round(k / self.n, 4)) if self.n else (lambda k: 0.0)
        return {
            "listens": self.n,
            "malformed": self.bad,
            "users": len(self.users),
            "first_listen": self.t_min,
            "last_listen": self.t_max,
            "span_days": round((self.t_max - self.t_min) / 86400, 1) if self.n else 0.0,
            "share_with_track_and_artist_name": share(self.with_name),
            "share_with_recording_mbid": share(self.with_mbid),
            "share_with_spotify_track": share(self.with_spotify),
            "distinct_spotify_tracks": len(self.spotify_tracks),
            "exact_duplicates": self.duplicates,
            "top_music_service": dict(self.services.most_common(self.top)),
            "top_submission_client": dict(self.clients.most_common(self.top)),
        }


def parquet_file_stats(path: str) -> dict:
    """Rows, schema, non-null share, users and time span of one Parquet file.

    Uses the file metadata (row-group statistics) and reads only the user column, so a file larger
    than memory can be summarised.
    """
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    md = pf.metadata
    names = pf.schema_arrow.names
    nulls = dict.fromkeys(names, 0)
    lo: dict[str, Any] = {}
    hi: dict[str, Any] = {}
    for g in range(md.num_row_groups):
        rg = md.row_group(g)
        for j in range(rg.num_columns):
            col = rg.column(j)
            name = col.path_in_schema.split(".")[0]
            st = col.statistics
            if st is None or name not in nulls:
                continue
            nulls[name] += st.null_count or 0
            if st.has_min_max:
                lo[name] = st.min if name not in lo else min(lo[name], st.min)
                hi[name] = st.max if name not in hi else max(hi[name], st.max)
    rows = md.num_rows
    out: dict[str, Any] = {
        "rows": rows,
        "row_groups": md.num_row_groups,
        "schema": {f.name: str(f.type) for f in pf.schema_arrow},
        "non_null_share": {c: round(1 - nulls[c] / rows, 4) if rows else 0.0 for c in names},
    }
    user_col = next((c for c in ("user_id", "user_name") if c in names), None)
    if user_col:
        out["users"] = len(pc.unique(pq.read_table(path, columns=[user_col])[user_col]))
    time_col = next((c for c in names if "listened_at" in c), None)
    if time_col and time_col in lo:
        out["time_column"] = time_col
        out["first"] = str(lo[time_col])
        out["last"] = str(hi[time_col])
    return out


def listen_time_profile(path: str, ref: int, windows: tuple[int, ...] = (30, 60, 365)) -> dict:
    """Time profile of a spark-dump Parquet file relative to ``ref`` (unix seconds).

    Listens per calendar month, listens and users in the last ``d`` days before ``ref``, the
    range of user ids and the distinct recording MBIDs. Reads three columns only.
    """
    import numpy as np
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    t = pq.read_table(path, columns=["listened_at", "user_id", "recording_mbid"])
    secs = t["listened_at"].cast("int64").to_numpy() // 1_000_000_000
    users = t["user_id"].to_numpy()
    months = pc.value_counts(pc.strftime(t["listened_at"], format="%Y-%m")).to_pylist()
    out: dict[str, Any] = {
        "rows": len(secs),
        "first": int(secs.min()) if len(secs) else None,
        "last": int(secs.max()) if len(secs) else None,
        "user_id_min": int(users.min()) if len(users) else None,
        "user_id_max": int(users.max()) if len(users) else None,
        "by_month": {m["values"]: m["counts"] for m in months},
        "recording_mbids": set(pc.unique(t["recording_mbid"].drop_null()).to_pylist()),
    }
    for d in windows:
        keep = secs > ref - d * 86400
        out[f"listens_last_{d}d"] = int(keep.sum())
        out[f"users_last_{d}d"] = set(np.unique(users[keep]).tolist())
    return out


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href and not href.startswith(("?", "/", "../", "http")):
                self.links.append(href)


def index_links(html: str) -> list[str]:
    """Entries of an Apache/nginx directory index, in page order."""
    p = _Links()
    p.feed(html)
    return p.links


def tar_header_offset(buf: bytes) -> int | None:
    """Offset of the first valid ustar header in ``buf`` (scanned at 512-byte steps)."""
    for off in range(0, len(buf) - 511, 512):
        block = buf[off : off + 512]
        if block[257:262] != b"ustar":
            continue
        try:
            stored = int(block[148:156].split(b"\0")[0].strip() or b"-1", 8)
        except ValueError:
            continue
        if stored == sum(block[:148]) + 8 * 32 + sum(block[156:]):
            return off
    return None


class Chain(io.RawIOBase):
    """A read-only stream: ``head`` bytes, then the rest of ``tail``."""

    def __init__(self, head: bytes, tail: IO[bytes]) -> None:
        self.head = io.BytesIO(head)
        self.tail = tail

    def readable(self) -> bool:
        return True

    def readinto(self, b) -> int:
        n = self.head.readinto(b)
        if n:
            return n
        data = self.tail.read(len(b))
        b[: len(data)] = data
        return len(data)


def stream_members(
    fileobj: IO[bytes],
    on_member: Callable[[tarfile.TarInfo, IO[bytes]], None],
    max_bytes: int | None = None,
    max_seconds: float | None = None,
    zstd: bool = False,
) -> dict:
    """Read a tar (optionally zstd-compressed) sequentially and call ``on_member`` per file.

    Stops before a member whose start would exceed ``max_bytes`` of archive content, or once
    ``max_seconds`` have passed; the rest of the stream is never read. Returns what was read.
    """
    if zstd:
        import zstandard

        fileobj = zstandard.ZstdDecompressor().stream_reader(fileobj, read_across_frames=True)
    start = time.monotonic()
    seen = 0
    files = 0
    stopped = None
    with tarfile.open(fileobj=fileobj, mode="r|") as tar:
        for m in tar:
            if max_seconds is not None and time.monotonic() - start > max_seconds:
                stopped = "time"
                break
            if max_bytes is not None and seen + m.size > max_bytes and files > 0:
                stopped = "bytes"
                break
            if m.isfile():
                f = tar.extractfile(m)
                if f is not None:
                    on_member(m, f)
                files += 1
            seen += m.size
    return {"members_read": files, "bytes_read": seen, "stopped_by": stopped}


def iter_json_lines(f: IO[bytes]) -> Iterator[dict]:
    import json

    for line in f:
        line = line.strip()
        if line:
            try:
                yield json.loads(line)
            except ValueError:
                yield {}


def head_text(f: IO[bytes], limit: int = 2000) -> str:
    return f.read(limit).decode("utf-8", errors="replace")


def add_all(stats: ListenStats, listens: Iterable[dict]) -> None:
    for x in listens:
        stats.add(x)


def read_spark_listens(
    fileobj: IO[bytes], log: Callable[[str], None] = lambda _: None, collect_meta: bool = False
) -> dict:
    """Listens of a spark-dump tar stream as integer arrays (protocol m7_listenbrainz.md).

    Item key: ``recording_mbid`` when present, else ``recording_msid``. Users and items are mapped
    to dense ints in order of first appearance; ``listened_at`` becomes unix seconds. Each Parquet
    member is read (four columns) from a temporary file and deleted.

    With ``collect_meta``, also returns the key strings (index = item id) and compact arrays to look
    up, per item, its first seen title and artist and its ``recording_msid`` values (to attach
    links found in JSON listens); see ``catalog_metadata``.
    """
    import os
    import tempfile

    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    users: dict[int, int] = {}
    items: dict[str, int] = {}
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    files: list[str] = []
    mbid_rows = 0
    meta_items: list = []
    meta_titles: list = []
    meta_artists: list = []
    msid_items: list = []
    msids: list = []
    tmp = tempfile.mkdtemp(prefix="lb-m7-")
    path = os.path.join(tmp, "part.parquet")

    def on_member(m: tarfile.TarInfo, f: IO[bytes]) -> None:
        nonlocal mbid_rows
        if not m.name.endswith(".parquet"):
            return
        with open(path, "wb") as out:
            while chunk := f.read(8 << 20):
                out.write(chunk)
        cols = ["listened_at", "user_id", "recording_mbid", "recording_msid"]
        if collect_meta:
            cols += ["recording_name", "artist_name"]
        t = pq.read_table(path, columns=cols)
        os.remove(path)
        mbid = t["recording_mbid"].cast(pa.string())
        mbid_rows += len(mbid) - mbid.null_count
        key = pc.coalesce(mbid, t["recording_msid"].cast(pa.string())).combine_chunks()
        enc = pc.dictionary_encode(key)
        local = np.fromiter(
            (items.setdefault(s, len(items)) for s in enc.dictionary.to_pylist()), dtype=np.int64
        )
        item = local[enc.indices.to_numpy(zero_copy_only=False)]
        raw_users = t["user_id"].to_numpy()
        uniq, inv = np.unique(raw_users, return_inverse=True)
        umap = np.fromiter((users.setdefault(int(u), len(users)) for u in uniq), dtype=np.int64)
        uid = umap[inv]
        ts = t["listened_at"].cast(pa.timestamp("s")).cast(pa.int64()).to_numpy()
        parts.append((uid.astype(np.int32), item.astype(np.int32), ts.astype(np.int64)))
        if collect_meta:
            _, first = np.unique(item, return_index=True)
            idx = pa.array(first)
            meta_items.append(item[first].astype(np.int32))
            meta_titles.append(t["recording_name"].take(idx).combine_chunks())
            meta_artists.append(t["artist_name"].take(idx).combine_chunks())
            ms = pc.dictionary_encode(t["recording_msid"].cast(pa.string()).combine_chunks())
            _, mfirst = np.unique(ms.indices.to_numpy(zero_copy_only=False), return_index=True)
            msid_items.append(item[mfirst].astype(np.int32))
            msids.append(
                np.fromiter((msid_key(x) for x in ms.dictionary.to_pylist()), dtype=np.int64)
            )
        files.append(m.name)
        log(f"{m.name}: {len(ts):,} rows, {len(items):,} items so far")

    read = stream_members(fileobj, on_member)
    os.rmdir(tmp)
    uid = np.concatenate([p[0] for p in parts]) if parts else np.empty(0, np.int32)
    item = np.concatenate([p[1] for p in parts]) if parts else np.empty(0, np.int32)
    ts = np.concatenate([p[2] for p in parts]) if parts else np.empty(0, np.int64)
    return {
        "uid": uid,
        "item": item,
        "ts": ts,
        "files": files,
        "rows": len(ts),
        "users": len(users),
        "items": len(items),
        "share_with_recording_mbid": round(mbid_rows / len(ts), 4) if len(ts) else 0.0,
        "bytes_read": read["bytes_read"],
        **(
            {
                "keys": list(items),
                "meta_items": np.concatenate(meta_items) if meta_items else np.empty(0, np.int32),
                "meta_titles": pa.concat_arrays(meta_titles)
                if meta_titles
                else pa.array([], pa.string()),
                "meta_artists": pa.concat_arrays(meta_artists)
                if meta_artists
                else pa.array([], pa.string()),
                "msid_items": np.concatenate(msid_items) if msid_items else np.empty(0, np.int32),
                "msids": np.concatenate(msids) if msids else np.empty(0, np.int64),
            }
            if collect_meta
            else {}
        ),
    }


def drop_exact_duplicates(uid, item, ts) -> tuple:
    """Keep one of each (user, item, timestamp).

    Returns the arrays sorted by time, then user, then item, and the number of rows removed.
    """
    import numpy as np

    order = np.lexsort((item, uid, ts))
    u, i, t = uid[order], item[order], ts[order]
    keep = np.ones(len(t), dtype=bool)
    keep[1:] = (u[1:] != u[:-1]) | (i[1:] != i[:-1]) | (t[1:] != t[:-1])
    return u[keep], i[keep], t[keep], int((~keep).sum())


def spotify_by_msid(
    listens: Iterable[dict], wanted: set[str] | None = None, counts: dict | None = None
) -> dict[str, str]:
    """``msid_key(recording_msid) -> Spotify track id`` from JSON listens; most frequent wins.

    Only msids in ``wanted`` are kept when it is given (to bound memory). Pass the same
    ``counts`` dict over several calls to accumulate across dumps.
    """
    counts = {} if counts is None else counts
    for x in listens:
        raw = x.get("recording_msid")
        if not raw:
            continue
        msid = msid_key(raw)
        if wanted is not None and msid not in wanted:
            continue
        sid = listen_spotify_id(x)
        if sid:
            counts.setdefault(msid, Counter())[sid] += 1
    return {m: c.most_common(1)[0][0] for m, c in counts.items()}


def catalog_metadata(catalog: Any, d: dict) -> dict:
    """Titles, artists and msids of catalog items (from ``read_spark_listens(collect_meta=True)``).

    Returns ``title`` and ``artist`` lists aligned with ``catalog`` (first seen values) and a map
    ``msid_key(recording_msid) -> catalog position`` restricted to the catalog.
    """
    import numpy as np

    pos = np.full(int(max(int(np.max(catalog)), int(d["meta_items"].max(initial=0)), 0)) + 1, -1)
    pos[np.asarray(catalog)] = np.arange(len(catalog))
    titles = [""] * len(catalog)
    artists = [""] * len(catalog)
    items = d["meta_items"]
    _, first = np.unique(items, return_index=True)
    first = first[pos[items[first]] >= 0]
    for row, t, a in zip(
        first.tolist(),
        d["meta_titles"].take(first).to_pylist(),
        d["meta_artists"].take(first).to_pylist(),
        strict=True,
    ):
        p = int(pos[items[row]])
        titles[p], artists[p] = t or "", a or ""
    mi = d["msid_items"]
    keep = np.flatnonzero(pos[mi] >= 0)
    msid_pos = {int(d["msids"][r]): int(pos[mi[r]]) for r in keep.tolist()}
    return {"title": titles, "artist": artists, "msid_pos": msid_pos}
