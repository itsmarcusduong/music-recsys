import io
import json
import tarfile

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import zstandard

from music_recsys.listenbrainz import (
    ListenStats,
    add_all,
    index_links,
    iter_json_lines,
    listen_spotify_id,
    parquet_file_stats,
    spotify_track_id,
    stream_members,
)

SID = "5fEjp2F0Sqr9fMuLSaDqz0"
U1, U2, U3 = (f"{n:08x}-1111-2222-3333-444455556666" for n in (1, 2, 3))


def listen(user, t, track="a", artist="x", **info):
    return {
        "user_id": user,
        "listened_at": t,
        "track_metadata": {"track_name": track, "artist_name": artist, "additional_info": info},
    }


def test_spotify_track_id_forms():
    assert spotify_track_id(f"https://open.spotify.com/track/{SID}") == SID
    assert spotify_track_id(f"https://open.spotify.com/intl-fr/track/{SID}?si=x") == SID
    assert spotify_track_id(f"spotify:track:{SID}") == SID
    assert spotify_track_id(f"https://open.spotify.com/album/{SID}") is None
    assert spotify_track_id("https://www.youtube.com/watch?v=JKFBiaoFHoY") is None
    assert spotify_track_id(None) is None
    assert (
        listen_spotify_id(listen(1, 1, origin_url=f"https://open.spotify.com/track/{SID}")) == SID
    )


def test_listen_stats_hand_values():
    s = ListenStats()
    add_all(
        s,
        [
            listen(
                1,
                100,
                spotify_id=f"https://open.spotify.com/track/{SID}",
                music_service="spotify.com",
            ),
            listen(
                1,
                100,
                spotify_id=f"https://open.spotify.com/track/{SID}",
                music_service="spotify.com",
            ),
            listen(2, 400, recording_mbid="m-1", submission_client="Pano Scrobbler"),
            listen(3, 86500, track="", artist="y"),
            {"listened_at": 5},  # no track_metadata
        ],
    )
    out = s.summary()
    assert out["listens"] == 4 and out["malformed"] == 1
    assert out["users"] == 3
    assert out["first_listen"] == 100 and out["last_listen"] == 86500
    assert out["span_days"] == round(86400 / 86400, 1)
    assert out["share_with_spotify_track"] == 0.5
    assert out["distinct_spotify_tracks"] == 1
    assert out["share_with_recording_mbid"] == 0.25
    assert out["share_with_track_and_artist_name"] == 0.75
    assert out["exact_duplicates"] == 1
    assert out["top_music_service"]["spotify.com"] == 2


def test_mbid_mapping_counts():
    x = listen(1, 1)
    x["track_metadata"]["mbid_mapping"] = {"recording_mbid": "m"}
    s = ListenStats()
    s.add(x)
    assert s.summary()["share_with_recording_mbid"] == 1.0


def test_index_links():
    html = (
        '<a href="../">../</a><a href="?C=N">sort</a>'
        '<a href="listenbrainz-dump-1-full/">d</a><a href="x.tar.zst">x</a>'
        '<a href="https://example.org">e</a>'
    )
    assert index_links(html) == ["listenbrainz-dump-1-full/", "x.tar.zst"]


def _tar(files: dict[str, bytes], zstd: bool) -> io.BytesIO:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    raw = buf.getvalue()
    if zstd:
        raw = zstandard.ZstdCompressor().compress(raw)
    return io.BytesIO(raw)


@pytest.mark.parametrize("zstd", [False, True])
def test_stream_members_reads_all_and_stops_on_budget(zstd):
    lines = b"\n".join(json.dumps(listen(i, i)).encode() for i in range(3))
    files = {"d/COPYING": b"CC0", "d/0.listens": lines, "d/1.listens": lines, "d/2.listens": lines}
    seen = []
    read = stream_members(
        _tar(files, zstd), lambda m, f: seen.append((m.name, f.read())), zstd=zstd
    )
    assert read == {
        "members_read": 4,
        "bytes_read": sum(map(len, files.values())),
        "stopped_by": None,
    }
    assert [
        len(list(iter_json_lines(io.BytesIO(d)))) for n, d in seen if n.endswith("listens")
    ] == [3, 3, 3]

    seen.clear()
    budget = len(b"CC0") + len(lines)
    read = stream_members(
        _tar(files, zstd), lambda m, f: seen.append(m.name), max_bytes=budget, zstd=zstd
    )
    assert read["stopped_by"] == "bytes" and seen == ["d/COPYING", "d/0.listens"]


def test_parquet_file_stats(tmp_path):
    t = pa.table(
        {
            "user_id": [1, 1, 2, 3],
            "listened_at": pa.array([10, 20, 5, 40], type=pa.int64()),
            "recording_mbid": ["a", None, None, "b"],
        }
    )
    path = tmp_path / "x.parquet"
    pq.write_table(t, path, row_group_size=2, compression="zstd")
    out = parquet_file_stats(str(path))
    assert out["rows"] == 4 and out["row_groups"] == 2 and out["users"] == 3
    assert out["non_null_share"]["recording_mbid"] == 0.5
    assert (out["first"], out["last"]) == ("5", "40")


def test_listen_time_profile(tmp_path):
    from datetime import datetime, timezone

    from music_recsys.listenbrainz import listen_time_profile

    day = 86400
    ref = int(datetime(2026, 11, 15, tzinfo=timezone.utc).timestamp())
    secs = [ref - 1 * day, ref - 40 * day, ref - 400 * day, ref - 2 * day]
    t = pa.table(
        {
            "listened_at": pa.array([s * 1_000_000_000 for s in secs], type=pa.timestamp("ns")),
            "user_id": [7, 7, 9, 11],
            "recording_mbid": ["a", "a", None, "b"],
        }
    )
    path = tmp_path / "t.parquet"
    pq.write_table(t, path)
    out = listen_time_profile(str(path), ref)
    assert out["rows"] == 4 and (out["user_id_min"], out["user_id_max"]) == (7, 11)
    assert out["first"] == ref - 400 * day and out["last"] == ref - day
    assert out["listens_last_30d"] == 2 and out["users_last_30d"] == {7, 11}
    assert out["listens_last_60d"] == 3 and out["users_last_365d"] == {7, 11}
    assert out["by_month"] == {"2026-11": 2, "2026-10": 1, "2025-10": 1}
    assert out["recording_mbids"] == {"a", "b"}


def test_to_unix_and_shape():
    from music_recsys.listenbrainz import json_shape, to_unix

    assert to_unix(1443521965) == 1443521965
    assert to_unix("2015-09-29T10:19:25Z") == 1443521965
    assert to_unix("2015-09-29T10:19:25") == 1443521965
    assert to_unix("not a date") is None and to_unix(True) is None
    s = ListenStats()
    s.add(
        {
            "user_id": 1,
            "listened_at": "2015-09-29T10:19:25+00:00",
            "track_metadata": {"track_name": "a"},
        }
    )
    assert s.summary()["listens"] == 1
    assert json_shape({"a": 1, "b": {"c": "x"}, "d": [{"e": 1.0}], "f": None}) == {
        "a": "int",
        "b": {"c": "str"},
        "d": [{"e": "float"}],
        "f": "NoneType",
    }


def test_tar_tail_from_the_middle():
    from music_recsys.listenbrainz import Chain, tar_header_offset

    files = {f"x/{i}.parquet": bytes([i]) * (700 + i) for i in range(5)}
    raw = _tar(files, zstd=False).getvalue()
    start = (len(raw) // 2) // 512 * 512  # an arbitrary aligned point inside the archive
    chunk = raw[start : start + 4096]
    off = tar_header_offset(chunk)
    assert off is not None
    names = []
    stream_members(
        Chain(chunk[off:], io.BytesIO(raw[start + len(chunk) :])), lambda m, f: names.append(m.name)
    )
    assert names and names == [f"x/{i}.parquet" for i in range(5 - len(names), 5)]
    assert tar_header_offset(b"\0" * 2048) is None


def test_dump_timestamp_field():
    s = ListenStats()
    s.add(
        {
            "user_id": 1,
            "timestamp": 1443521965,
            "track_metadata": {"track_name": "a", "artist_name": "b"},
        }
    )
    assert s.summary()["listens"] == 1 and s.summary()["first_listen"] == 1443521965


def _spark_tar(tables: list) -> io.BytesIO:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for n, t in enumerate(tables):
            sink = io.BytesIO()
            pq.write_table(t, sink, compression="zstd")
            data = sink.getvalue()
            info = tarfile.TarInfo(f"d/{n}.parquet")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        info = tarfile.TarInfo("d/COPYING")
        info.size = 3
        tar.addfile(info, io.BytesIO(b"CC0"))
    buf.seek(0)
    return buf


def test_read_spark_listens_keys_and_dedup():
    import numpy as np

    from music_recsys.listenbrainz import drop_exact_duplicates, read_spark_listens

    ts = lambda xs: pa.array([x * 1_000_000_000 for x in xs], type=pa.timestamp("ns"))  # noqa: E731
    t1 = pa.table(
        {
            "listened_at": ts([10, 10, 20]),
            "user_id": [500, 500, 7],
            "recording_mbid": ["m1", "m1", None],
            "recording_msid": ["s1", "s1", "s2"],
            "recording_name": ["a", "a", "b"],
        }
    )
    t2 = pa.table(
        {
            "listened_at": ts([30, 40]),
            "user_id": [7, 900],
            "recording_mbid": [None, "m1"],
            "recording_msid": ["s2", "s9"],
            "recording_name": ["b", "a"],
        }
    )
    out = read_spark_listens(_spark_tar([t1, t2]))
    assert out["rows"] == 5 and out["files"] == ["d/0.parquet", "d/1.parquet"]
    assert out["users"] == 3 and out["items"] == 2  # m1 (mbid) and s2 (msid fallback)
    assert out["share_with_recording_mbid"] == 0.6
    assert out["item"].tolist() == [0, 0, 1, 1, 0]  # s9 is ignored because its mbid is m1
    assert out["uid"].tolist() == [1, 1, 0, 0, 2]  # dense ids by sorted raw id within a file
    assert out["ts"].tolist() == [10, 10, 20, 30, 40]
    u, i, t, removed = drop_exact_duplicates(out["uid"], out["item"], out["ts"])
    assert removed == 1 and t.tolist() == [10, 20, 30, 40]
    assert np.all(np.diff(t) >= 0)


def test_read_spark_listens_meta():
    from music_recsys.listenbrainz import read_spark_listens

    t = pa.table(
        {
            "listened_at": pa.array([1, 2, 3], type=pa.timestamp("s")),
            "user_id": [1, 2, 1],
            "recording_mbid": ["m1", None, "m1"],
            "recording_msid": [U1, U2, U3],
            "recording_name": ["Song", "Other", "Song (live)"],
            "artist_name": ["A", "B", "A"],
        }
    )
    out = read_spark_listens(_spark_tar([t, t]), collect_meta=True)
    assert out["keys"] == ["m1", U2]
    from music_recsys.listenbrainz import catalog_metadata, msid_key

    meta = catalog_metadata([1, 0], out)  # catalog order: item 1 first
    assert meta["title"] == ["Other", "Song"] and meta["artist"] == ["B", "A"]
    assert meta["msid_pos"] == {msid_key(U1): 1, msid_key(U2): 0, msid_key(U3): 1}
    only = catalog_metadata([1], out)
    assert only["title"] == ["Other"] and only["msid_pos"] == {msid_key(U2): 0}


def test_spotify_by_msid():
    from music_recsys.listenbrainz import msid_key, spotify_by_msid

    a, b = "A" * 22, "B" * 22
    url = lambda s: f"https://open.spotify.com/track/{s}"  # noqa: E731
    xs = [
        {"recording_msid": U1, "track_metadata": {"additional_info": {"spotify_id": url(a)}}},
        {"recording_msid": U1, "track_metadata": {"additional_info": {"spotify_id": url(b)}}},
        {"recording_msid": U1, "track_metadata": {"additional_info": {"origin_url": url(b)}}},
        {"recording_msid": U2, "track_metadata": {"additional_info": {}}},
        {"recording_msid": U3, "track_metadata": {"additional_info": {"spotify_id": url(a)}}},
    ]
    assert spotify_by_msid(xs) == {msid_key(U1): b, msid_key(U3): a}
    assert spotify_by_msid(xs, wanted={msid_key(U3)}) == {msid_key(U3): a}
    assert msid_key(U1) != msid_key(U2) and msid_key("not-a-uuid") == 0
    assert msid_key("ffffffff-ffff-ffff-0000-000000000000") == -1
