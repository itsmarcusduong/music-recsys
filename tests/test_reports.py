"""Report and README tables must be exactly what the report script prints from the results file."""

import importlib.util
import json
from pathlib import Path

import pytest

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


_spec5 = importlib.util.spec_from_file_location("report_m5", ROOT / "scripts" / "report_m5.py")
report_m5 = importlib.util.module_from_spec(_spec5)
_spec5.loader.exec_module(report_m5)


def _m5():
    return json.loads((ROOT / "results" / "m5_service.json").read_text(encoding="utf-8"))


def test_m5_tables_in_report_model_card_and_readme():
    r = _m5()
    parity, service = report_m5.tables(r)
    for name in ("docs/reports/v1.0.0.md", "docs/MODEL_CARD.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert parity in text and service in text, name
    assert service in (ROOT / "README.md").read_text(encoding="utf-8")


def test_m5_parity_and_budget():
    r = _m5()
    assert r["status"] == "OK" and r["parity_gate"]["passed"] and r["latency"]["within_budget"]
    m4 = _m4()["test"]["new"]["K50-30d"]
    assert r["parity_gate"]["expected_m4_test_ndcg_at_10"] == m4["ndcg_at_10"]["value"]
    assert r["parity_gate"]["details"]["recall_at_100"]["value"] == pytest.approx(
        m4["recall_at_100"]["value"], abs=5e-5
    )


def test_model_card_numbers_come_from_results():
    card = (ROOT / "docs" / "MODEL_CARD.md").read_text(encoding="utf-8")
    m4 = _m4()["test"]
    assert f"{m4['new']['K50-30d']['ndcg_at_10']['value']:.4f}" in card
    assert f"{m4['delta_vs_reference']['ndcg_at_10']['value']:+.4f}" in card


_spec7 = importlib.util.spec_from_file_location("report_m7", ROOT / "scripts" / "report_m7.py")
report_m7 = importlib.util.module_from_spec(_spec7)
_spec7.loader.exec_module(report_m7)


def _m7():
    return json.loads((ROOT / "results" / "m7_listenbrainz.json").read_text(encoding="utf-8"))


def test_m7_readme_table_matches_results():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for table in report_m7.readme_tables(_m7()):
        assert table in readme


def test_m7_results_came_from_actions_and_passed_the_gate():
    r = _m7()
    assert r["status"] == "OK" and r["data_gate"]["passed"]
    assert r["environment"]["run_id"] != "local"
    assert r["test"]["outcome"] == "replicated"
    assert set(r["test"]["new"]) == {"P-7d", "K50-30d"}


def test_m7_service_table_in_readme_and_parity_passed():
    r = json.loads((ROOT / "results" / "m7_service.json").read_text(encoding="utf-8"))
    assert r["status"] == "OK" and r["parity_gate"]["passed"]
    assert r["environment"]["run_id"] != "local"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert report_m7.service_table(r) in readme


def test_v110_report_tables_match_results():
    report = (ROOT / "docs" / "reports" / "v1.1.0.md").read_text(encoding="utf-8")
    for table in report_m7.tables(_m7()):
        assert table in report
    svc = json.loads((ROOT / "results" / "m7_service.json").read_text(encoding="utf-8"))
    assert report_m7.service_table(svc) in report


_spec8 = importlib.util.spec_from_file_location("report_m8", ROOT / "scripts" / "report_m8.py")
report_m8 = importlib.util.module_from_spec(_spec8)
_spec8.loader.exec_module(report_m8)


def test_v120_report_tables_match_the_code():
    report = (ROOT / "docs" / "reports" / "v1.2.0.md").read_text(encoding="utf-8")
    for table in report_m8.tables():
        assert table in report
