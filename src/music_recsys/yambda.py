"""Helpers for the Yambda dataset (https://huggingface.co/datasets/yandex/yambda).

Timestamps are delta times in 5-second units from the first event of the dataset.
"""

from __future__ import annotations

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

REPO_ID = "yandex/yambda"
UNITS_PER_DAY = 86400 // 5  # 17,280 five-second units


def day_index(timestamp: np.ndarray | pa.Array) -> np.ndarray:
    """Day number (0-based) of each 5-second timestamp."""
    ts = np.asarray(timestamp, dtype=np.int64)
    return ts // UNITS_PER_DAY


def summarise_events(table: pa.Table, last_days: int = 3) -> dict:
    """Counts, time span and the event count of the last days of an event table."""
    ts = table.column("timestamp")
    t_min, t_max = pc.min(ts).as_py(), pc.max(ts).as_py()
    days = day_index(ts.to_numpy())
    last = int(days.max())
    per_day = np.bincount(days - days.min())
    out = {
        "rows": table.num_rows,
        "users": pc.count_distinct(table.column("uid")).as_py(),
        "items": pc.count_distinct(table.column("item_id")).as_py(),
        "timestamp_min": t_min,
        "timestamp_max": t_max,
        "span_days": round((t_max - t_min) / UNITS_PER_DAY, 2),
        "events_per_day": {
            "median": float(np.median(per_day)),
            "min": int(per_day.min()),
            "max": int(per_day.max()),
        },
        "last_days": [],
    }
    for d in range(last - last_days + 1, last + 1):
        mask = days == d
        out["last_days"].append(
            {
                "day": d,
                "events": int(mask.sum()),
                "users": int(np.unique(table.column("uid").to_numpy()[mask]).size),
            }
        )
    if "played_ratio_pct" in table.column_names:
        ratio = table.column("played_ratio_pct").to_numpy()
        out["played_ratio_pct_quantiles"] = {
            str(q): float(np.quantile(ratio, q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)
        }
        out["share_played_ratio_ge_50"] = float(np.mean(ratio >= 50))
    if "is_organic" in table.column_names:
        out["share_organic"] = float(np.mean(table.column("is_organic").to_numpy()))
    return out
