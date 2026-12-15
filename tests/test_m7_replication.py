import importlib.util
import io
import json
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

spec = importlib.util.spec_from_file_location(
    "run_m7_replication", Path(__file__).parents[1] / "scripts" / "run_m7_replication.py"
)
m7 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m7)


def _synthetic_tar(path: Path, t_max: int) -> dict:
    rng = np.random.default_rng(0)
    n = 30_000
    users = rng.integers(1, 301, n)
    # each user prefers a block of items, so kNN has signal
    items = (users * 7 + rng.integers(0, 40, n)) % 600
    ts = np.sort(t_max - rng.integers(0, 40 * 86_400, n))
    ts[-1] = t_max
    mbid = np.where(items % 5 == 0, None, np.char.add("m", items.astype(str))).tolist()
    msid = [f"{i:08x}-0000-0000-0000-000000000000" for i in items.tolist()]
    tables = []
    for part in np.array_split(np.arange(n), 3):
        tables.append(
            pa.table(
                {
                    "listened_at": pa.array(ts[part] * 1_000_000_000, type=pa.timestamp("ns")),
                    "user_id": users[part],
                    "recording_mbid": [mbid[i] for i in part],
                    "recording_msid": [msid[i] for i in part],
                    "recording_name": [f"Track {items[i]}" for i in part],
                    "artist_name": [f"Artist {items[i] % 13}" for i in part],
                }
            )
        )
    with tarfile.open(path, "w") as tar:
        for k, t in enumerate(tables):
            sink = io.BytesIO()
            pq.write_table(t, sink)
            info = tarfile.TarInfo(f"d/{k}.parquet")
            info.size = sink.tell()
            sink.seek(0)
            tar.addfile(info, sink)
    iso = lambda x: datetime.fromtimestamp(int(x), timezone.utc).isoformat()  # noqa: E731
    return {"files": 3, "rows": n, "first": iso(ts.min()), "last": iso(ts.max())}


def test_end_to_end_on_synthetic_dump(tmp_path, monkeypatch):
    t_max = 1_794_700_800
    gate = _synthetic_tar(tmp_path / "s.tar", t_max)
    monkeypatch.setattr(m7, "GATE", gate)
    out = tmp_path / "r.json"
    assert (
        m7.main(["--source", str(tmp_path / "s.tar"), "--out", str(out), "--catalog", "500"]) == 0
    )
    r = json.loads(out.read_text())
    assert r["status"] == "OK" and r["data_gate"]["passed"]
    assert set(r["validation"]["new"]) == {"P-7d", "K50-30d", "P-all", "P-1d", "K50", "A64-30d"}
    assert set(r["test"]["new"]) == {"P-7d", "K50-30d"}  # only the confirmatory pair on test
    assert r["test"]["outcome"] in {"replicated", "not replicated", "reversed"}
    assert r["data"]["exact_duplicates_removed"] >= 0


def test_gate_failure_fits_nothing(tmp_path):
    _synthetic_tar(tmp_path / "s.tar", 1_794_700_800)
    out = tmp_path / "r.json"
    assert (
        m7.main(["--source", str(tmp_path / "s.tar"), "--out", str(out), "--catalog", "500"]) == 1
    )
    r = json.loads(out.read_text())
    assert r["status"] == "FAILED" and "validation" not in r and "test" not in r


def test_outcome_rule():
    ci = lambda lo, hi: {"ndcg_at_10": {"value": (lo + hi) / 2, "ci_low": lo, "ci_high": hi}}  # noqa: E731
    assert m7.outcome(ci(0.001, 0.01)) == "replicated"
    assert m7.outcome(ci(-0.001, 0.01)) == "not replicated"
    assert m7.outcome(ci(-0.01, -0.001)) == "reversed"


def test_service_parity_and_titled_artifact(tmp_path, monkeypatch):
    spec2 = importlib.util.spec_from_file_location(
        "run_m7_service", Path(__file__).parents[1] / "scripts" / "run_m7_service.py"
    )
    svc = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(svc)
    gate = _synthetic_tar(tmp_path / "s.tar", 1_794_700_800)
    monkeypatch.setattr(m7, "GATE", gate)
    monkeypatch.setattr(svc.m7, "GATE", gate)
    res = tmp_path / "m7.json"
    assert (
        m7.main(["--source", str(tmp_path / "s.tar"), "--out", str(res), "--catalog", "500"]) == 0
    )
    out = tmp_path / "svc.json"
    model = tmp_path / "lb.npz"
    args = ["--source", str(tmp_path / "s.tar"), "--out", str(out), "--model", str(model)]
    assert svc.main([*args, "--m7-results", str(res), "--no-incremental"]) == 0
    r = json.loads(out.read_text())
    assert r["status"] == "OK" and r["parity_gate"]["passed"]
    assert r["artifact"]["items_with_title"] == r["artifact"]["catalog_size"]
    assert r["spotify_links"]["catalog_items_with_link"] == 0

    from music_recsys.serving import KnnArtifact

    art = KnnArtifact.load(model)
    first = int(art.catalog[0])
    info = art.item_info(first)
    assert info["title"].startswith("Track ") and info["artist"].startswith("Artist ")
    # the title follows the item: every listen of an item carries the same synthetic name
    assert len({art.item_info(int(i))["title"] for i in art.catalog}) == len(art.catalog)
    assert art.meta["dataset"] == "ListenBrainz"
