"""Markdown tables for the M7 report and README, generated from results/m7_listenbrainz.json.

python scripts/report_m7.py            # report tables
python scripts/report_m7.py --readme   # README table
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parents[1] / "results" / "m7_listenbrainz.json"
SERVICE = Path(__file__).parents[1] / "results" / "m7_service.json"
LABELS = {
    "P-7d": "popularity, last 7 days",
    "K50-30d": "item kNN K = 50, last 30 days only",
    "P-all": "popularity, whole training part",
    "P-1d": "popularity, last day",
    "K50": "item kNN K = 50, whole training part",
    "A64-30d": "ALS 64, last 30 days only",
}


def ci(d: dict, sign: bool = False, digits: int = 4) -> str:
    f = f"{{:+.{digits}f}}" if sign else f"{{:.{digits}f}}"
    return f"{f.format(d['value'])} [{f.format(d['ci_low'])}, {f.format(d['ci_high'])}]"


def data_table(r: dict) -> str:
    d, g = r["data"], r["data_gate"]["observed"]
    s = r["test"]["stats"]
    return "\n".join(
        [
            "| Measure | Value |",
            "|---|---|",
            f"| Slice | {g['files']} Parquet files, {g['rows']:,} listens, {g['first'][:10]} to "
            f"{g['last'][:10]} |",
            f"| Users / items (MBID else MSID) | {d['users']:,} / {d['items']:,} |",
            f"| Listens with a recording MBID | {d['share_with_recording_mbid']:.1%} |",
            f"| Exact duplicates removed | {d['exact_duplicates_removed']:,} |",
            f"| Catalog | {r['settings']['catalog_size']:,} items (protocol fallback) |",
            f"| Catalog share of training listens (test) "
            f"| {s['catalog_share_of_train_events']:.1%} |",
            f"| Test: evaluated users, new targets in catalog | {s['evaluated_users']:,}, "
            f"{s['targets_new_in_catalog_share']:.1%} of {s['targets_new']:,} |",
        ]
    )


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
    rows.append(f"\nΔNDCG@10 (K50-30d - P-7d): {delta}. Outcome: **{t['outcome']}**.")
    return "\n".join(rows)


def tables(r: dict) -> list[str]:
    return [data_table(r), validation_table(r), test_table(r)]


def readme_tables(r: dict) -> list[str]:
    t = r["test"]
    rows = ["| Model (ListenBrainz test day, new tracks) | NDCG@10 | Recall@100 |", "|---|---|---|"]
    for n, d in t["new"].items():
        rows.append(f"| {LABELS[n]} | {ci(d['ndcg_at_10'])} | {ci(d['recall_at_100'])} |")
    rows.append(f"| Δ (kNN - popularity) | {ci(t['delta_vs_reference']['ndcg_at_10'], True)} | |")
    rows.append(f"\nOutcome under the protocol: **{t['outcome']}**.")
    return ["\n".join(rows)]


def service_table(r: dict) -> str:
    """ListenBrainz artifact for the web player, from results/m7_service.json."""
    g, a, s, lat = r["parity_gate"], r["artifact"], r["spotify_links"], r["latency"]
    u = lat["known_user_ms"]
    dumps = s["incremental_dumps"]
    return "\n".join(
        [
            "| Measure | Value |",
            "|---|---|",
            f"| Parity: M7 test NDCG@10 / serving code | {g['expected_m7_test_ndcg_at_10']:.9f} / "
            f"{g['observed']:.9f} ({'passed' if g['passed'] else 'FAILED'}) |",
            f"| Model file | {a['bytes'] / 2**20:.1f} MiB, {a['users']:,} users, "
            f"{a['catalog_size']:,} tracks, {a['items_with_title']:,} with a title |",
            f"| Spotify links read | {len(dumps)} incremental dumps, "
            f"{sum(x['listens'] for x in dumps):,} JSON listens |",
            f"| Catalog tracks with a Spotify link | {s['catalog_items_with_link']:,} "
            f"({s['catalog_share_with_link']:.1%}) |",
            f"| Last-30-day catalog listens on linked tracks | "
            f"{s['last_30d_catalog_listens_on_linked_items']:.1%} |",
            f"| Known user, k = 10 (n = {u['n']}) | p50 {u['p50']:.1f} ms, p95 {u['p95']:.1f} ms |",
            f"| Known users answered by a fallback | {lat['known_user_fallback_share']:.1%} |",
        ]
    )


def main(argv: list[str]) -> int:
    r = json.loads(RESULTS.read_text(encoding="utf-8"))
    out = readme_tables(r) if "--readme" in argv else tables(r)
    if SERVICE.exists():
        out.append(service_table(json.loads(SERVICE.read_text(encoding="utf-8"))))
    print("\n\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
