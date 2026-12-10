"""Markdown tables for the M3 report and README, generated from results/m3_baselines.json.

python scripts/report_m3.py            # report tables
python scripts/report_m3.py --readme   # README table
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parents[1] / "results" / "m3_baselines.json"
LABELS = {
    "P-all": "popularity, whole training part",
    "P-7d": "popularity, last 7 days",
    "K50": "item kNN, K = 50",
    "K200": "item kNN, K = 200",
    "A64": "ALS, 64 factors",
    "A128": "ALS, 128 factors",
    "H": "user's own most listened tracks",
}


def ci(d: dict, sign: bool = False) -> str:
    f = "{:+.4f}" if sign else "{:.4f}"
    return f"{f.format(d['value'])} [{f.format(d['ci_low'])}, {f.format(d['ci_high'])}]"


def split_table(r: dict) -> str:
    v, t = r["validation"]["stats"], r["test"]["stats"]
    rows = ["| | Validation | Test |", "|---|---|---|"]
    for key, label in (
        ("train_positive_events", "Positive listens in the training part"),
        ("window_positive_events", "Positive listens in the 1-day window"),
        ("evaluated_users", "Evaluated users"),
        ("targets_new", "Targets (new items)"),
        ("targets_new_in_catalog_share", "Targets inside the 50,000-item catalog"),
        ("catalog_share_of_train_events", "Training listens on catalog items"),
    ):
        fmt = (lambda x: f"{x:.1%}") if "share" in key else (lambda x: f"{x:,}")
        rows.append(f"| {label} | {fmt(v[key])} | {fmt(t[key])} |")
    return "\n".join(rows)


def validation_table(r: dict) -> str:
    v = r["validation"]
    best = v["selection"]["best"]
    rows = [
        "| ID | Model | NDCG@10 | Recall@10 | Recall@100 | Coverage@10 | ΔNDCG@10 vs best |",
        "|---|---|---|---|---|---|---|",
    ]
    for n, d in v["new"].items():
        delta = "best" if n == best else ci(v["selection"]["delta_ndcg_vs_best"][n], sign=True)
        rows.append(
            f"| {n} | {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_10'])} "
            f"| {ci(d['recall_at_100'])} | {d['coverage_at_10']:.1%} | {delta} |"
        )
    rows.append(f"\nSelected by the protocol rule: **{v['selection']['selected']}**.")
    return "\n".join(rows)


def test_table(r: dict, task: str) -> str:
    t = r["test"]
    key = "new" if task == "new" else "all_exploratory"
    deltas = (
        t["new_delta_vs_reference"] if task == "new" else t["all_delta_vs_reference_exploratory"]
    )
    rows = [
        f"| ID | Model | NDCG@10 | Recall@10 | Recall@100 | ΔNDCG@10 vs {t['reference']} |",
        "|---|---|---|---|---|---|",
    ]
    for n, d in t[key].items():
        delta = "reference" if n == t["reference"] else ci(deltas[n]["ndcg_at_10"], sign=True)
        rows.append(
            f"| {n} | {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_10'])} "
            f"| {ci(d['recall_at_100'])} | {delta} |"
        )
    return "\n".join(rows)


def tables(r: dict) -> list[str]:
    return [split_table(r), validation_table(r), test_table(r, "new"), test_table(r, "all")]


def readme_tables(r: dict) -> list[str]:
    t, v = r["test"], r["validation"]
    rows = ["| Model | Split, task | NDCG@10 | Recall@100 |", "|---|---|---|---|"]
    for n in (t["reference"], t["selected"]):
        d = t["new"][n]
        rows.append(
            f"| {LABELS[n]} | test, new items | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_100'])} |"
        )
    a = v["new"]["A128"]
    rows.append(
        f"| {LABELS['A128']} (not selected) | validation, new items | {ci(a['ndcg_at_10'])} "
        f"| {ci(a['recall_at_100'])} |"
    )
    h = t["all_exploratory"]["H"]
    rows.append(
        f"| {LABELS['H']} | test, all items (exploratory) | {ci(h['ndcg_at_10'])} "
        f"| {ci(h['recall_at_100'])} |"
    )
    return ["\n".join(rows)]


def main(argv: list[str]) -> int:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    print("\n\n".join(readme_tables(r) if "--readme" in argv else tables(r)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
