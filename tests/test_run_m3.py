import importlib.util
import json
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "run_m3_baselines", Path(__file__).parents[1] / "scripts" / "run_m3_baselines.py"
)
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)


def _fake_positives(cache):
    rng = np.random.default_rng(0)
    n = 30_000
    uid = rng.integers(0, 150, n)
    # each user prefers a block of items, so kNN and ALS have something to learn
    item = (uid % 10) * 30 + rng.integers(0, 40, n)
    ts = np.sort(rng.integers(run.GATE["t_max"] - 600_000, run.GATE["t_max"] + 1, n))
    ts[-1] = run.GATE["t_max"]
    gate = {"expected": run.GATE, "observed": run.GATE, "passed": True, "positives": n}
    return uid, item, ts, gate


def test_end_to_end_on_synthetic_events(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "load_positives", _fake_positives)
    out = tmp_path / "m3.json"
    assert run.main(["--catalog-size", "250", "--out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["status"] == "OK"
    assert set(r["validation"]["new"]) == set(run.CANDIDATES)
    sel = r["validation"]["selection"]
    assert sel["selected"] in run.CANDIDATES
    # the selected candidate is never ahead of the best, and the rule prefers simpler ones
    assert run.CANDIDATES.index(sel["selected"]) <= run.CANDIDATES.index(sel["best"])
    t = r["test"]
    assert set(t["new"]) == {t["reference"], t["selected"]}
    assert set(t["all_exploratory"]) == {t["reference"], t["selected"], "H"}
    for m in run.METRICS:
        v = r["validation"]["new"]["P-all"][m]
        assert 0 <= v["ci_low"] <= v["value"] <= v["ci_high"] <= 1
    # learned models beat popularity on this structured toy data
    assert (
        r["validation"]["new"][sel["best"]]["ndcg_at_10"]["value"]
        > r["validation"]["new"]["P-all"]["ndcg_at_10"]["value"]
    )


def test_select_prefers_the_simplest_tied_candidate():
    rng = np.random.default_rng(1)
    base = rng.random(500)
    per_user = {n: {"ndcg_at_10": base.copy()} for n in run.CANDIDATES}
    per_user["A128"]["ndcg_at_10"] = base + 0.2  # clearly best
    noise = rng.normal(0, 0.05, 500)
    per_user["K200"]["ndcg_at_10"] = base + 0.2 + noise - noise.mean()  # same mean: a tie
    per_user["K50"]["ndcg_at_10"] = base + 0.19  # consistently lower: not a tie
    sel = run.select(per_user)
    assert sel["best"] == "A128" and sel["selected"] == "K200"
