import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


run4 = _load("run_m4_recency")
run3 = run4.m3  # the module M4 itself uses


def _fake_positives(cache):
    import numpy as np

    rng = np.random.default_rng(0)
    n = 60_000
    uid = rng.integers(0, 300, n)
    # wide taste blocks: users meet many tracks for the first time, so there are new targets
    item = (uid % 10) * 300 + rng.integers(0, 400, n)
    ts = np.sort(rng.integers(run3.GATE["t_max"] - 3_000_000, run3.GATE["t_max"] + 1, n))
    ts[-1] = run3.GATE["t_max"]
    gate = {"expected": run3.GATE, "observed": run3.GATE, "passed": True, "positives": n}
    return uid, item, ts, gate


def test_m4_end_to_end_and_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(run3, "load_positives", _fake_positives)
    m3_out = tmp_path / "m3.json"
    assert run3.main(["--catalog-size", "3000", "--out", str(m3_out)]) == 0
    out = tmp_path / "m4.json"
    assert run4.main(["--m3-results", str(m3_out), "--out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["status"] == "OK" and r["reproduction_gate"]["passed"]
    assert set(r["validation"]["new"]) == set(run4.CANDIDATES)
    sel = r["validation"]["selected"]
    # on this structured toy data a learned model must beat popularity: the test branch runs
    assert sel is not None and not sel.startswith("P-")
    assert r["validation"]["delta_vs_reference"][sel]["ndcg_at_10"]["ci_low"] > 0
    assert set(r["test"]["new"]) == {"P-7d", sel}
    assert r["test"]["reference_equals_m3_test"] is True

    # a changed reference number must stop the run
    bad = json.loads(m3_out.read_text())
    bad["validation"]["new"]["P-7d"]["ndcg_at_10"]["value"] += 0.01
    bad_path = tmp_path / "m3_bad.json"
    bad_path.write_text(json.dumps(bad))
    assert run4.main(["--m3-results", str(bad_path), "--out", str(tmp_path / "x.json")]) == 1
    assert json.loads((tmp_path / "x.json").read_text())["status"] == "FAILED"


def test_select_rule():
    summary = {n: {"ndcg_at_10": {"value": v}} for n, v in (("P-1d", 0.02), ("A64-log", 0.03))}
    delta = {
        "P-1d": {"ndcg_at_10": {"ci_low": 0.001}},
        "A64-log": {"ndcg_at_10": {"ci_low": -0.001}},  # higher mean but not eligible
    }
    assert run4.select(summary, delta) == "P-1d"
    delta["P-1d"]["ndcg_at_10"]["ci_low"] = 0.0
    assert run4.select(summary, delta) is None
