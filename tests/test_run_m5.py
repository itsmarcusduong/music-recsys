import importlib.util
import json
from pathlib import Path

from music_recsys.serving import KnnArtifact

ROOT = Path(__file__).parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


t4 = _load("test_run_m4", ROOT / "tests" / "test_run_m4.py")
run5 = _load("run_m5_service", ROOT / "scripts" / "run_m5_service.py")


def test_m5_end_to_end_parity_and_latency(tmp_path, monkeypatch):
    # run5 imports its own copy of the M3 module: patch both
    monkeypatch.setattr(t4.run3, "load_positives", t4._fake_positives)
    monkeypatch.setattr(run5.m3, "load_positives", t4._fake_positives)
    m3_out, m4_out = tmp_path / "m3.json", tmp_path / "m4.json"
    assert t4.run3.main(["--catalog-size", "3000", "--out", str(m3_out)]) == 0
    assert t4.run4.main(["--m3-results", str(m3_out), "--out", str(m4_out)]) == 0
    assert json.loads(m4_out.read_text())["validation"]["selected"] == "K50-30d"

    out, model = tmp_path / "m5.json", tmp_path / "knn.npz"
    args = ["--m4-results", str(m4_out), "--out", str(out), "--model", str(model)]
    assert run5.main(args) == 0
    r = json.loads(out.read_text())
    assert r["parity_gate"]["passed"], r["parity_gate"]
    assert r["status"] in {"OK", "OVER_BUDGET"}
    assert r["latency"]["known_user_ms"]["n"] == 1000
    assert KnnArtifact.load(model).meta["train_end"] == run5.m3.GATE["t_max"]

    # a different reference number must stop the run before any artifact is built
    bad = json.loads(m4_out.read_text())
    bad["test"]["new"]["K50-30d"]["ndcg_at_10"]["value"] += 0.01
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    args = ["--m4-results", str(tmp_path / "bad.json"), "--out", str(tmp_path / "x.json")]
    assert run5.main(args + ["--model", str(tmp_path / "x.npz")]) == 1
    assert json.loads((tmp_path / "x.json").read_text())["status"] == "FAILED"
    assert not (tmp_path / "x.npz").exists()


def test_demo_artifact(tmp_path):
    demo = _load("make_demo_artifact", ROOT / "scripts" / "make_demo_artifact.py")
    assert demo.main(str(tmp_path / "d.npz")) == 0
    art = KnnArtifact.load(tmp_path / "d.npz")
    assert art.meta["demo"] is True and len(art.recommend_user(1, 5)[0]) == 5
