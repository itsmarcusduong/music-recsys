"""Markdown tables for the M5 report, model card and README, from results/m5_service.json.

python scripts/report_m5.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parents[1] / "results" / "m5_service.json"


def parity_table(r: dict) -> str:
    g = r["parity_gate"]
    d = g["details"]
    return "\n".join(
        [
            "| Check | Value |",
            "|---|---|",
            f"| M4 test NDCG@10 of K50-30d | {g['expected_m4_test_ndcg_at_10']:.9f} |",
            f"| Same day scored through the serving code | {g['observed']:.9f} |",
            f"| Users scored (with fallback) | {d['users']:,} ({d['users_with_fallback']}) |",
            f"| Gate (tolerance {g['tolerance']:g}) | {'passed' if g['passed'] else 'FAILED'} |",
        ]
    )


def service_table(r: dict) -> str:
    a, lat = r["artifact"], r["latency"]
    u, s = lat["known_user_ms"], lat["session_20_items_ms"]
    return "\n".join(
        [
            "| Measure | Value |",
            "|---|---|",
            f"| Model file | {a['bytes'] / 2**20:.1f} MiB, {a['users']:,} users, "
            f"{a['meta']['catalog_size']:,} tracks |",
            f"| Build time / load time | {a['build_seconds']:.0f} s "
            f"/ {lat['load_seconds']:.2f} s |",
            f"| Known user, k = 10 (n = {u['n']}) | p50 {u['p50']:.1f} ms, p95 {u['p95']:.1f} ms, "
            f"p99 {u['p99']:.1f} ms |",
            f"| Session with 20 tracks (n = {s['n']}) | p50 {s['p50']:.1f} ms, "
            f"p95 {s['p95']:.1f} ms, p99 {s['p99']:.1f} ms |",
            f"| Known users answered by a fallback | {lat['known_user_fallback_share']:.1%} |",
            f"| Budget p95 <= {lat['budget_p95_ms']:.0f} ms | "
            f"{'met' if lat['within_budget'] else 'NOT met'} |",
        ]
    )


def tables(r: dict) -> list[str]:
    return [parity_table(r), service_table(r)]


def main(argv: list[str]) -> int:
    print("\n\n".join(tables(json.loads(RESULTS.read_text(encoding="utf-8")))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
