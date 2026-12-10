"""Every workflow file must be valid YAML with at least one job (GitHub runs none otherwise)."""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = sorted((Path(__file__).parents[1] / ".github" / "workflows").glob("*.yml"))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_workflow_parses(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data.get("jobs"), f"{path.name} has no jobs"
