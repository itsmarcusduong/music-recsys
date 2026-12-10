import numpy as np
import pyarrow as pa
import pytest

from music_recsys.yambda import SECONDS_PER_DAY, day_index, summarise_events


def test_day_index_hand_values():
    assert SECONDS_PER_DAY == 86400
    np.testing.assert_array_equal(day_index([0, 86395, 86400, 3 * 86400 + 5]), [0, 0, 1, 3])


def test_summarise_events_hand_values():
    d = SECONDS_PER_DAY
    table = pa.table(
        {
            "uid": pa.array([1, 1, 2, 3, 3, 3], pa.uint32()),
            "item_id": pa.array([10, 11, 10, 12, 12, 13], pa.uint32()),
            "timestamp": pa.array([0, 5, d, 2 * d, 2 * d + 5, 2 * d + 12], pa.uint32()),
            "played_ratio_pct": pa.array([100, 40, 60, 50, 10, 90], pa.uint16()),
            "is_organic": pa.array([1, 0, 0, 1, 1, 0], pa.uint8()),
        }
    )
    s = summarise_events(table, last_days=2)
    assert (s["rows"], s["users"], s["items"]) == (6, 3, 4)
    assert s["span_days"] == pytest.approx(2.0, abs=0.01)
    assert s["share_timestamps_multiple_of_5"] == pytest.approx(5 / 6)
    assert s["events_per_day"] == {
        "median": 2.0,
        "min": 1,
        "max": 3,
    }  # days 0, 1, 2: 2, 1, 3 events
    assert s["last_days"] == [
        {"day": 1, "events": 1, "users": 1},
        {"day": 2, "events": 3, "users": 1},
    ]
    assert s["share_played_ratio_ge_50"] == pytest.approx(4 / 6)
    assert s["share_organic"] == pytest.approx(3 / 6)
