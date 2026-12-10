"""Report and README tables must be exactly what the report script prints from the results file."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
_spec = importlib.util.spec_from_file_location("report_m2", ROOT / "scripts" / "report_m2.py")
report_m2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report_m2)


def _load():
    return json.loads((ROOT / "results" / "m2_legacy_audit.json").read_text(encoding="utf-8"))


def test_m2_report_and_readme_tables_match_results():
    r = _load()
    report = (ROOT / "docs" / "reports" / "v0.2.0.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for table in report_m2.tables(r):
        assert table in report
    for table in report_m2.readme_tables(r):
        assert table in readme


def test_m2_tables_change_when_results_change():
    r = _load()
    report = (ROOT / "docs" / "reports" / "v0.2.0.md").read_text(encoding="utf-8")
    r["ranking"]["variants"]["V2"]["fuzzy"]["precision_at_10"]["value"] += 0.01
    assert any(table not in report for table in report_m2.tables(r))


def test_m2_results_passed_the_gate_and_came_from_actions():
    r = _load()
    assert r["status"] == "OK" and r["reproduction_gate"]["passed"]
    assert r["environment"]["run_id"] != "local"


_spec3 = importlib.util.spec_from_file_location("report_m3", ROOT / "scripts" / "report_m3.py")
report_m3 = importlib.util.module_from_spec(_spec3)
_spec3.loader.exec_module(report_m3)


def _m3():
    return json.loads((ROOT / "results" / "m3_baselines.json").read_text(encoding="utf-8"))


def test_m3_report_and_readme_tables_match_results():
    r = _m3()
    report = (ROOT / "docs" / "reports" / "v0.3.0.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for table in report_m3.tables(r):
        assert table in report
    for table in report_m3.readme_tables(r):
        assert table in readme


def test_m3_tables_change_when_results_change():
    r = _m3()
    report = (ROOT / "docs" / "reports" / "v0.3.0.md").read_text(encoding="utf-8")
    r["test"]["new"]["P-7d"]["ndcg_at_10"]["value"] += 0.001
    assert any(table not in report for table in report_m3.tables(r))


def test_m3_results_passed_the_gate_and_came_from_actions():
    r = _m3()
    assert r["status"] == "OK" and r["reproduction_gate"]["passed"]
    assert r["environment"]["run_id"] != "local"


_spec4 = importlib.util.spec_from_file_location("report_m4", ROOT / "scripts" / "report_m4.py")
report_m4 = importlib.util.module_from_spec(_spec4)
_spec4.loader.exec_module(report_m4)


def _m4():
    return json.loads((ROOT / "results" / "m4_recency.json").read_text(encoding="utf-8"))


def test_m4_report_and_readme_tables_match_results():
    r = _m4()
    report = (ROOT / "docs" / "reports" / "v0.4.0.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for table in report_m4.tables(r):
        assert table in report
    for table in report_m4.readme_tables(r):
        assert table in readme


def test_m4_tables_change_when_results_change():
    r = _m4()
    report = (ROOT / "docs" / "reports" / "v0.4.0.md").read_text(encoding="utf-8")
    r["test"]["new"]["K50-30d"]["ndcg_at_10"]["value"] += 0.001
    assert any(table not in report for table in report_m4.tables(r))


def test_m4_results_passed_the_gate_and_came_from_actions():
    r = _m4()
    assert r["status"] == "OK" and r["reproduction_gate"]["passed"]
    assert r["test"]["reference_equals_m3_test"] and r["environment"]["run_id"] != "local"
