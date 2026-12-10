import numpy as np
import pytest

from music_recsys.analysis import first_seen, target_age
from music_recsys.temporal import DAY


def test_first_seen_hand_values():
    items, first = first_seen(np.array([5, 3, 5, 3]), np.array([9, 4, 2, 7]))
    assert items.tolist() == [3, 5] and first.tolist() == [4, 2]


def test_target_age_hand_values():
    b = {"train_end": 40 * DAY, "start": 41 * DAY, "end": 42 * DAY}
    w = 41 * DAY + 10
    rows = [
        # train: item 1 first at day 0, item 2 first at day 35 (6 days before the window start)
        (1, 1, 0), (2, 2, 35 * DAY),
        # window: user 1 repeats item 1 twice; new targets: (1, 2) age 6 d, (2, 1) age 41 d,
        # (2, 9) unseen in train
        (1, 1, w), (1, 1, w + 5), (1, 2, w), (2, 1, w), (2, 9, w),
    ]  # fmt: skip
    u, i, t = (np.array(c) for c in zip(*rows, strict=True))
    s = target_age(u, i, t, b)
    assert s["window_pairs"] == 4 and s["window_pairs_repeat_share"] == pytest.approx(1 / 4)
    assert s["window_events_on_repeat_pairs_share"] == pytest.approx(2 / 5)
    assert s["new_targets"] == 3
    assert s["new_targets_unseen_in_train_share"] == pytest.approx(1 / 3)
    assert s["new_targets_first_seen_within_days_share"] == {
        "1": 0.0,
        "7": pytest.approx(1 / 3),
        "30": pytest.approx(1 / 3),
    }
    assert s["new_targets_age_days_quantiles_seen_only"]["0.5"] == pytest.approx((6 + 41) / 2)
