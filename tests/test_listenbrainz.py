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
