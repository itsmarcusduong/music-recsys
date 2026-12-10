"""Global temporal split and per-phase data for M3 (docs/protocols/m3_baselines.md)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

DAY = 86_400
GAP = 1_800


def boundaries(t_max: int, window: int = DAY, gap: int = GAP) -> dict[str, dict[str, int]]:
    """Train end and window (start, end] for validation and test; all bounds in seconds.

    test window: (T - window, T]; train for test: t <= T - window - gap;
    validation window: the window just before that train end, with its own gap.
    """
    test_start = t_max - window
    test_train_end = test_start - gap
    val_start = test_train_end - window
    val_train_end = val_start - gap
    return {
        "validation": {"train_end": val_train_end, "start": val_start, "end": test_train_end},
        "test": {"train_end": test_train_end, "start": test_start, "end": t_max},
    }


@dataclass
class Phase:
    """Everything a model needs for one phase (validation or test)."""

    catalog: np.ndarray  # item ids, most popular first (count desc, id asc)
    users: np.ndarray  # evaluated user ids
    train: sp.csr_matrix  # evaluated users x catalog, positive listen counts in the train part
    pop_all: np.ndarray  # per catalog item: positives in the whole train part
    pop_recent: np.ndarray  # per catalog item: positives in the last days of the train part
    targets_new: list[set]  # per user: window items never listened in the train part
    targets_all: list[set]  # per user: all window items
    full_train: sp.csr_matrix  # all train users x catalog (models are fitted on every user)
    eval_rows: np.ndarray  # row of each evaluated user in full_train
    train_users: np.ndarray  # user id of each row of full_train
    stats: dict


def _keys(uid: np.ndarray, item: np.ndarray) -> np.ndarray:
    return (uid.astype(np.uint64) << np.uint64(32)) | item.astype(np.uint64)


def _split_keys(keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return (keys >> np.uint64(32)).astype(np.int64), (keys & np.uint64(0xFFFFFFFF)).astype(np.int64)


def build_phase(
    uid: np.ndarray,
    item: np.ndarray,
    ts: np.ndarray,
    bounds: dict[str, int],
    catalog_size: int,
    recent_days: int = 7,
) -> Phase:
    """Train part, catalog and targets of one phase from positive events (uid, item, ts)."""
    in_train = ts <= bounds["train_end"]
    in_window = (ts > bounds["start"]) & (ts <= bounds["end"])
    tu, ti = uid[in_train], item[in_train]

    # catalog: most positives in the train part, ties by item id
    items, item_counts = np.unique(ti, return_counts=True)
    order = np.lexsort((items, -item_counts))[:catalog_size]
    catalog = items[order].astype(np.int64)
    col_of = np.full(int(item.max()) + 1, -1, dtype=np.int64)
    col_of[catalog] = np.arange(len(catalog))

    train_keys, pair_counts = np.unique(_keys(tu, ti), return_counts=True)
    pu, pi = _split_keys(train_keys)
    train_users = np.unique(pu)
    rows = np.searchsorted(train_users, pu)
    cols = col_of[pi]
    keep = cols >= 0
    full = sp.csr_matrix(
        (pair_counts[keep].astype(np.float32), (rows[keep], cols[keep])),
        shape=(len(train_users), len(catalog)),
    )

    pop_all = item_counts[order].astype(np.float64)
    recent = in_train & (ts > bounds["train_end"] - recent_days * DAY)
    rc = col_of[item[recent].astype(np.int64)]
    pop_recent = np.bincount(rc[rc >= 0], minlength=len(catalog)).astype(np.float64)

    # window pairs; "new" = never listened positively by that user in the train part
    window_keys = np.unique(_keys(uid[in_window], item[in_window]))
    is_new = ~np.isin(window_keys, train_keys, assume_unique=True)
    wu, wi = _split_keys(window_keys)
    warm = np.isin(wu, train_users, assume_unique=False)
    eval_users = np.unique(wu[warm & is_new])

    sel = np.isin(wu, eval_users)
    su, si, sn = wu[sel], wi[sel], is_new[sel]
    starts = np.searchsorted(su, eval_users)  # keys are sorted by user, then item
    ends = np.append(starts[1:], len(su)) if len(starts) else starts
    t_all = [set(si[s:e].tolist()) for s, e in zip(starts, ends, strict=True)]
    t_new = [set(si[s:e][sn[s:e]].tolist()) for s, e in zip(starts, ends, strict=True)]
    eval_rows = np.searchsorted(train_users, eval_users)
    in_catalog = col_of[wi[sel & is_new]] >= 0
    window_users = np.unique(wu)
    stats = {
        "train_positive_events": int(in_train.sum()),
        "window_positive_events": int(in_window.sum()),
        "train_users": len(train_users),
        "train_items": len(items),
        "catalog_size": len(catalog),
        "catalog_share_of_train_events": float(pop_all.sum() / in_train.sum()),
        "window_users": len(window_users),
        "window_users_cold": int((~np.isin(window_users, train_users)).sum()),
        "evaluated_users": len(eval_users),
        "targets_new": int(in_catalog.size),
        "targets_new_in_catalog_share": float(in_catalog.mean()) if in_catalog.size else 0.0,
        "targets_all": int(sel.sum()),
    }
    return Phase(
        catalog=catalog,
        users=eval_users,
        train=full[eval_rows],
        pop_all=pop_all,
        pop_recent=pop_recent,
        targets_new=t_new,
        targets_all=t_all,
        full_train=full,
        eval_rows=eval_rows,
        train_users=train_users,
        stats=stats,
    )


def weighted_train(
    phase: Phase,
    uid: np.ndarray,
    item: np.ndarray,
    ts: np.ndarray,
    train_end: int,
    since_days: float | None = None,
    half_life_days: float | None = None,
) -> sp.csr_matrix:
    """Train users x catalog matrix (rows and columns as in ``phase.full_train``).

    Each positive event in the training part adds a weight: 1, or ``0.5 ** (age / half_life)``
    with age in days before ``train_end``. ``since_days`` keeps only events of the last days.
    """
    mask = ts <= train_end
    if since_days is not None:
        mask &= ts > train_end - since_days * DAY
    u, i, t = uid[mask], item[mask], ts[mask]
    col_of = np.full(int(max(item.max(), phase.catalog.max())) + 1, -1, dtype=np.int64)
    col_of[phase.catalog] = np.arange(len(phase.catalog))
    cols = col_of[i]
    rows = np.searchsorted(phase.train_users, u)
    keep = cols >= 0
    if half_life_days is None:
        w = np.ones(int(keep.sum()), dtype=np.float32)
    else:
        age = (train_end - t[keep]) / DAY
        w = (0.5 ** (age / half_life_days)).astype(np.float32)
    m = sp.coo_matrix(
        (w, (rows[keep], cols[keep])), shape=(len(phase.train_users), len(phase.catalog))
    ).tocsr()
    m.sum_duplicates()
    return m
