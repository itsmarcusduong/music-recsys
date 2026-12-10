"""M4 data check: age of the validation window's new targets and share of repeats.

Uses the training part and the validation window of the M3 split only; the test window is not
read. Writes results/m4_data_check.json.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

from music_recsys.analysis import target_age
from music_recsys.temporal import boundaries

_spec = importlib.util.spec_from_file_location(
    "run_m3_baselines", Path(__file__).parent / "run_m3_baselines.py"
)
m3 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m3)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=Path, default=Path("data/yambda"))
    ap.add_argument("--out", type=Path, default=Path("results/m4_data_check.json"))
    args = ap.parse_args(argv)
    uid, item, ts, gate = m3.load_positives(args.cache)
    result = {"experiment": "m4_data_check", "reproduction_gate": gate}
    if gate["passed"]:
        bounds = boundaries(m3.GATE["t_max"])["validation"]
        result["validation_bounds"] = bounds
        result["validation"] = target_age(uid, item, ts, bounds)
    result["environment"] = {
        "git_commit": m3.git_commit(),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
