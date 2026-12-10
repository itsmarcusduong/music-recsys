"""Data checks on the training part and one window (never the test window in M4 design)."""

from __future__ import annotations

import numpy as np

from music_recsys.temporal import DAY


def first_seen(item: np.ndarray, ts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Items and the timestamp of their first event."""
    order = np.lexsort((ts, item))
    si, st = item[order], ts[order]
    starts = np.r_[0, np.flatnonzero(np.diff(si)) + 1]
    return si[starts], st[starts]


def target_age(uid: np.ndarray, item: np.ndarray, ts: np.ndarray, bounds: dict[str, int]) -> dict:
    """How old the window's tracks are, for "new" targets, and how much of the window is repeats.

    Age of a target = window start minus the first positive of its track in the training part;
    tracks with no training positive are "unseen".
    """
    in_train = ts <= bounds["train_end"]
    in_window = (ts > bounds["start"]) & (ts <= bounds["end"])
    items, first = first_seen(item[in_train], ts[in_train])

    key = lambda u, i: (u.astype(np.uint64) << np.uint64(32)) | i.astype(np.uint64)  # noqa: E731
    train_keys = np.unique(key(uid[in_train], item[in_train]))
    window_keys, window_counts = np.unique(key(uid[in_window], item[in_window]), return_counts=True)
    repeat = np.isin(window_keys, train_keys, assume_unique=True)
    new_items = (window_keys[~repeat] & np.uint64(0xFFFFFFFF)).astype(np.int64)

    pos = np.searchsorted(items, new_items)
    pos_c = np.minimum(pos, len(items) - 1)
    seen = (pos < len(items)) & (items[pos_c] == new_items)
    age_days = (bounds["start"] - first[pos_c[seen]]) / DAY
    n = len(new_items)
    return {
        "window_pairs": len(window_keys),
        "window_pairs_repeat_share": float(repeat.mean()),
        "window_events_on_repeat_pairs_share": float(
            window_counts[repeat].sum() / window_counts.sum()
        ),
        "new_targets": n,
        "new_targets_unseen_in_train_share": float((~seen).sum() / n),
        "new_targets_first_seen_within_days_share": {
            str(d): float((age_days <= d).sum() / n) for d in (1, 7, 30)
        },
        "new_targets_age_days_quantiles_seen_only": {
            str(q): float(np.quantile(age_days, q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)
        },
    }
