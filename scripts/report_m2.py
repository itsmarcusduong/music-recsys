"""Markdown tables for the M2 report and README, generated from results/m2_legacy_audit.json.

    python scripts/report_m2.py            # print report tables
    python scripts/report_m2.py --readme   # print README tables

tests/test_reports.py checks that the report and README contain exactly these tables.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parents[1] / "results" / "m2_legacy_audit.json"


def ci(d: dict, digits: int = 4, sign: bool = False) -> str:
    f = f"{{:{'+' if sign else ''}.{digits}f}}"
    return f"{f.format(d['value'])} [{f.format(d['ci_low'])}, {f.format(d['ci_high'])}]"


def gate_table(r: dict) -> str:
    g = r["reproduction_gate"]
    rows = ["| Metric | Notebook (printed) | This run |", "|---|---|---|"]
    for k, label in (
        ("precision_at_10", "Precision@10"),
        ("recall_at_10", "Recall@10"),
        ("rmse", "RMSE"),
        ("mae", "MAE"),
    ):
        rows.append(f"| {label} | {g['published'][k]:.4f} | {g['observed'][k]:.4f} |")
    rows.append(f"\nGate (tolerance {g['tolerance']:g}): {'passed' if g['passed'] else 'FAILED'}.")
    return "\n".join(rows)


def ranking_table(r: dict) -> str:
    rk = r["ranking"]
    diff = rk["paired_precision_diff_vs_V0"]
    rows = [
        "| ID | Content features | P@10 substring rule | P@10 exact genre | Δ exact vs V0 |",
        "|---|---|---|---|---|",
    ]
    for v, d in rk["variants"].items():
        delta = "reference" if v == "V0" else ci(diff[v]["exact"], sign=True)
        rows.append(
            f"| {v} | {d['label']} | {ci(d['fuzzy']['precision_at_10'])} "
            f"| {ci(d['exact']['precision_at_10'])} | {delta} |"
        )
    return "\n".join(rows)


def rmse_table(r: dict) -> str:
    m = r["rmse"]
    rows = ["| System | RMSE | MAE | Note |", "|---|---|---|---|"]
    c0, c1 = m["C0_published"], m["C1_leakage_free"]
    rows.append(
        f"| C0 published | {ci(c0['rmse'])} | {c0['mae']:.4f} | "
        f"test ratings in fitted matrix: {m['share_test_ratings_in_fitted_matrix']:.0%}; "
        f"{c0['n_prediction_is_truth']} rows predicted with the true rating |"
    )
    rows.append(
        f"| C1 leakage-free | {ci(c1['rmse'])} | {c1['mae']:.4f} | "
        f"predicted from neighbours: {c1['coverage_by_neighbours']:.2%} of rows |"
    )
    b1 = m["B1_global_mean"]
    rows.append(
        f"| B1 training mean | {ci(b1['rmse'])} | {b1['mae']:.4f} | constant {b1['value']:.3f} |"
    )
    b2 = m["B2_user_mean"]
    rows.append(f"| B2 user mean | {ci(b2['rmse'])} | {b2['mae']:.4f} | |")
    return "\n".join(rows)


def rmse_diff_table(r: dict) -> str:
    d = r["rmse"]["paired_rmse_diff"]
    rows = ["| Comparison | ΔRMSE [95% CI] |", "|---|---|"]
    for k, label in (
        ("C0_minus_B1", "C0 published - B1 training mean"),
        ("C1_minus_B1", "C1 leakage-free - B1 training mean"),
        ("C1_minus_B2", "C1 leakage-free - B2 user mean"),
    ):
        rows.append(f"| {label} | {ci(d[k], sign=True)} |")
    return "\n".join(rows)


def tables(r: dict) -> list[str]:
    return [gate_table(r), ranking_table(r), rmse_table(r), rmse_diff_table(r)]


def readme_tables(r: dict) -> list[str]:
    rk = r["ranking"]["variants"]
    m = r["rmse"]
    rows = ["| Check | Result |", "|---|---|"]
    rows.append(
        f"| Precision@10 as published (V0, substring genre rule) | "
        f"{ci(rk['V0']['fuzzy']['precision_at_10'])} |"
    )
    rows.append(
        f"| Same, genre removed from the input features (V2) | "
        f"{ci(rk['V2']['fuzzy']['precision_at_10'])} |"
    )
    rows.append(f"| Same, 10 random tracks (R) | {ci(rk['R']['fuzzy']['precision_at_10'])} |")
    rows.append(f"| RMSE as published (C0) | {ci(m['C0_published']['rmse'])} |")
    rows.append(
        f"| RMSE of predicting the training mean (B1) | {ci(m['B1_global_mean']['rmse'])} |"
    )
    delta = ci(m["paired_rmse_diff"]["C0_minus_B1"], sign=True)
    rows.append(f"| ΔRMSE published - training mean | {delta} |")
    return ["\n".join(rows)]


def main(argv: list[str]) -> int:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    out = readme_tables(r) if "--readme" in argv else tables(r)
    print("\n\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
