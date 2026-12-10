import numpy as np
import pytest

from music_recsys.temporal import DAY, GAP, boundaries, build_phase


def test_boundaries_hand_values():
    b = boundaries(10 * DAY)
    assert b["test"] == {"train_end": 9 * DAY - GAP, "start": 9 * DAY, "end": 10 * DAY}
    assert b["validation"] == {
        "train_end": 8 * DAY - 2 * GAP,
        "start": 8 * DAY - GAP,
        "end": 9 * DAY - GAP,
    }
    # windows and train parts never overlap; the gaps are left out
    assert b["validation"]["end"] == b["test"]["train_end"] < b["test"]["start"]


def _events():
    rows = [
        # user, item, ts
        (1, 10, 10), (1, 10, 20), (1, 11, 30), (1, 10, 210), (1, 12, 220),
        (2, 11, 40), (2, 11, 230),
        (3, 12, 240),
        (4, 13, 50), (4, 14, 150), (4, 14, 250),
    ]  # fmt: skip
    a = np.array(rows, dtype=np.int64)
    return a[:, 0], a[:, 1], a[:, 2]


def test_build_phase_hand_values():
    u, i, t = _events()
    p = build_phase(u, i, t, {"train_end": 100, "start": 200, "end": 300}, catalog_size=2)
    # train counts: 10 -> 2, 11 -> 2, 13 -> 1; catalog keeps the top 2, ties by id
    assert p.catalog.tolist() == [10, 11]
    assert p.pop_all.tolist() == [2, 2]
    # user 2 has no new item, user 3 is cold, user 4's gap event (t = 150) is ignored
    assert p.users.tolist() == [1, 4]
    assert p.targets_new == [{12}, {14}]
    assert p.targets_all == [{10, 12}, {14}]
    assert p.train.toarray().tolist() == [[2, 1], [0, 0]]
    assert p.full_train.shape == (3, 2)  # users 1, 2, 4 have training positives
    s = p.stats
    assert (s["window_users"], s["window_users_cold"], s["evaluated_users"]) == (4, 1, 2)
    assert s["targets_new"] == 2 and s["targets_new_in_catalog_share"] == 0.0
    assert s["catalog_share_of_train_events"] == pytest.approx(4 / 5)


def test_build_phase_never_uses_window_events_for_training():
    u, i, t = _events()
    bounds = {"train_end": 100, "start": 200, "end": 300}
    base = build_phase(u, i, t, bounds, catalog_size=3)
    # add many window events of a new item: catalog, counts and train matrix must not change
    u2 = np.append(u, [2] * 50)
    i2 = np.append(i, [99] * 50)
    t2 = np.append(t, [260] * 50)
    other = build_phase(u2, i2, t2, bounds, catalog_size=3)
    assert other.catalog.tolist() == base.catalog.tolist()
    assert (other.full_train != base.full_train).nnz == 0
    assert other.pop_all.tolist() == base.pop_all.tolist()


def test_weighted_train_matches_counts_and_hand_decay():
    from music_recsys.temporal import weighted_train

    u, i, t = _events()
    bounds = {"train_end": 100, "start": 200, "end": 300}
    p = build_phase(u, i, t, bounds, catalog_size=2)
    plain = weighted_train(p, u, i, t, bounds["train_end"])
    assert (plain != p.full_train).nnz == 0  # same as the phase's count matrix
    # half-life of 1 day with ages in seconds: weights are 0.5 ** (age / 86400), close to 1
    decayed = weighted_train(p, u, i, t, bounds["train_end"], half_life_days=1.0)
    row = int(np.searchsorted(p.train_users, 1))
    expected = 0.5 ** ((100 - 10) / DAY) + 0.5 ** ((100 - 20) / DAY)  # user 1, item 10
    assert decayed[row, 0] == pytest.approx(expected, rel=1e-6)
    # only the last 70 seconds before train_end (events at t > 30): user 1 keeps no item-10 event
    recent = weighted_train(p, u, i, t, bounds["train_end"], since_days=70 / DAY)
    assert (
        recent[row, 0] == 0 and recent.sum() == 1
    )  # only (2, 11, 40); item 13 is not in the catalog


def test_build_phase_with_an_empty_window():
    u, i, t = _events()
    p = build_phase(u, i, t, {"train_end": 100, "start": 100, "end": 100}, catalog_size=2)
    assert p.users.size == 0 and p.targets_new == [] and p.stats["targets_new"] == 0
    assert p.full_train.shape == (3, 2)
