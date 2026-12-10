"""Markdown tables for the M4 report and README, generated from results/m4_recency.json.

python scripts/report_m4.py            # report tables
python scripts/report_m4.py --readme   # README table
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parents[1] / "results" / "m4_recency.json"
LABELS = {
    "P-7d": "popularity, last 7 days (M3 choice)",
    "P-1d": "popularity, last day",
    "P-3d": "popularity, last 3 days",
    "A64-log": "ALS 64, log confidence",
    "A64-30d": "ALS 64, last 30 days only",
    "A64-decay": "ALS 64, 7-day half-life decay",
    "K50-30d": "item kNN K = 50, last 30 days only",
}


def ci(d: dict, sign: bool = False) -> str:
    f = "{:+.4f}" if sign else "{:.4f}"
    return f"{f.format(d['value'])} [{f.format(d['ci_low'])}, {f.format(d['ci_high'])}]"


def gate_table(r: dict) -> str:
    g = r["reproduction_gate"]
    rows = ["| M3 number (validation NDCG@10) | M3 | This run |", "|---|---|---|"]
    for n in g["expected"]:
        rows.append(f"| {n} | {g['expected'][n]:.6f} | {g['observed'][n]:.6f} |")
    rows.append(f"\nGate (tolerance {g['tolerance']:g}): {'passed' if g['passed'] else 'FAILED'}.")
    return "\n".join(rows)


def validation_table(r: dict) -> str:
    v = r["validation"]
    rows = [
        "| ID | Model | NDCG@10 | Recall@100 | Coverage@10 | ΔNDCG@10 vs P-7d |",
        "|---|---|---|---|---|---|",
    ]
    for n, d in v["new"].items():
        delta = "reference" if n == "P-7d" else ci(v["delta_vs_reference"][n]["ndcg_at_10"], True)
        rows.append(
            f"| {n} | {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_100'])} "
            f"| {d['coverage_at_10']:.1%} | {delta} |"
        )
    rows.append(f"\nSelected by the protocol rule: **{v['selected']}**.")
    return "\n".join(rows)


def test_table(r: dict) -> str:
    t = r["test"]
    rows = [
        "| ID | Model | NDCG@10 | Recall@10 | Recall@100 | Coverage@10 |",
        "|---|---|---|---|---|---|",
    ]
    for n, d in t["new"].items():
        rows.append(
            f"| {n} | {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_10'])} "
            f"| {ci(d['recall_at_100'])} | {d['coverage_at_10']:.1%} |"
        )
    delta = ci(t["delta_vs_reference"]["ndcg_at_10"], sign=True)
    rows.append(f"\nΔNDCG@10 vs P-7d: {delta}. Adopted: {'yes' if t['adopted'] else 'no'}.")
    return "\n".join(rows)


def tables(r: dict) -> list[str]:
    return [gate_table(r), validation_table(r), test_table(r)]


def readme_tables(r: dict) -> list[str]:
    t = r["test"]
    rows = ["| Model (test day, new tracks) | NDCG@10 | Recall@100 |", "|---|---|---|"]
    for n, d in t["new"].items():
        rows.append(f"| {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_100'])} |")
    rows.append(f"| Δ (kNN - popularity) | {ci(t['delta_vs_reference']['ndcg_at_10'], True)} | |")
    return ["\n".join(rows)]


def main(argv: list[str]) -> int:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    print("\n\n".join(readme_tables(r) if "--readme" in argv else tables(r)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
