import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "run_m2_legacy", Path(__file__).parents[1] / "scripts" / "run_m2_legacy.py"
)
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)


def test_fetch_refuses_files_with_another_hash(tmp_path):
    for name in run.FILES:
        (tmp_path / name).write_text("not the protocol file")
    with pytest.raises(SystemExit, match="FAILED"):
        run.fetch_data(tmp_path)


def test_protocol_constants():
    assert run.SOURCE_COMMIT in run.SOURCE_URL
    assert run.PUBLISHED == {
        "precision_at_10": 0.9966,
        "recall_at_10": 0.0131,
        "rmse": 0.9474,
        "mae": 0.5132,
    }
    assert run.TOLERANCE == 5e-5
    assert set(run.VARIANTS) == {"V0", "V1", "V2", "V3"}
