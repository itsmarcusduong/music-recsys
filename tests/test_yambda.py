import numpy as np
import pyarrow as pa
import pytest

from music_recsys.yambda import UNITS_PER_DAY, day_index, summarise_events


def test_day_index_hand_values():
    assert UNITS_PER_DAY == 17280
    np.testing.assert_array_equal(day_index([0, 17279, 17280, 3 * 17280 + 5]), [0, 0, 1, 3])


def test_summarise_events_hand_values():
    d = UNITS_PER_DAY
    table = pa.table(
        {
            "uid": pa.array([1, 1, 2, 3, 3, 3], pa.uint32()),
            "item_id": pa.array([10, 11, 10, 12, 12, 13], pa.uint32()),
            "timestamp": pa.array([0, 5, d, 2 * d, 2 * d + 1, 2 * d + 2], pa.uint32()),
            "played_ratio_pct": pa.array([100, 40, 60, 50, 10, 90], pa.uint16()),
            "is_organic": pa.array([1, 0, 0, 1, 1, 0], pa.uint8()),
        }
    )
    s = summarise_events(table, last_days=2)
    assert (s["rows"], s["users"], s["items"]) == (6, 3, 4)
    assert s["span_days"] == pytest.approx(2.0, abs=0.01)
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
