"""Tests for the CP-PIPE pipeline and physical-output conformance cases."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import pipeline_cases  # noqa: E402
import runner  # noqa: E402
from outcomes import NotTested  # noqa: E402

RECORD = ROOT / "specs" / "conformance" / "examples" / "ph_measurement_record.json"


def test_the_pipeline_cases_pass() -> None:
    for check in (
        pipeline_cases.pipeline_order,
        pipeline_cases.stored_documents_unchanged,
        pipeline_cases.shape_clipping_follows_stock,
    ):
        ok, detail = check()
        assert ok, detail


def test_ph_cases_report_not_tested_without_a_printer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(pipeline_cases.RECORD_VARIABLE, raising=False)

    for check in (
        pipeline_cases.ph_registration,
        pipeline_cases.ph_scale,
        pipeline_cases.ph_skew,
        pipeline_cases.ph_feed_spread,
        pipeline_cases.ph_calibration_residual,
    ):
        with pytest.raises(NotTested) as caught:
            check()
        assert caught.value.reason == "no printer available"


def test_the_runner_reports_ph_cases_as_not_tested_with_a_reason(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv(pipeline_cases.RECORD_VARIABLE, raising=False)

    assert runner.main(["--filter", "PH"]) == 0

    output = capsys.readouterr().out
    assert output.count("NOT-TESTED") == 5
    assert "no printer available" in output


def test_a_dynamic_not_tested_result_keeps_its_reason_in_the_report() -> None:
    report = runner.build_report([(None, "PH-101", "no printer available")])
    entry = next(item for item in report["results"] if item["requirement"] == "PH-101")

    assert entry == {
        "requirement": "PH-101",
        "status": "not-tested",
        "reason": "no printer available",
    }
    assert runner.validate_report(report) == []
    assert runner.validate_report_schema(report) == []


def test_ph_cases_pass_against_the_published_example_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(pipeline_cases.RECORD_VARIABLE, str(RECORD))

    for check in (
        pipeline_cases.ph_registration,
        pipeline_cases.ph_scale,
        pipeline_cases.ph_skew,
        pipeline_cases.ph_feed_spread,
        pipeline_cases.ph_calibration_residual,
    ):
        ok, detail = check()
        assert ok, detail


def test_a_record_outside_the_limit_fails_its_ph_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    for sample in record["registration"]["samples"]:
        sample["x_offset_mm"] = 1.0
    record["registration"]["median"]["x_offset_mm"] = 1.0
    record["results"]["PH-101"]["measured"]["x_offset_mm"] = 1.0
    record["results"]["PH-101"]["status"] = "fail"
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv(pipeline_cases.RECORD_VARIABLE, str(path))

    ok, detail = pipeline_cases.ph_registration()

    assert not ok
    assert "exceeds the 0.5 mm limit" in detail


def test_a_record_whose_result_does_not_copy_its_samples_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    record["results"]["PH-101"]["measured"]["x_offset_mm"] = 0.25
    record["results"]["PH-105"]["measured"]["after"]["x_offset_mm"] = 0.2
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv(pipeline_cases.RECORD_VARIABLE, str(path))

    ok, detail = pipeline_cases.ph_registration()
    assert not ok
    assert "PH-101 measured x_offset_mm" in detail

    ok, detail = pipeline_cases.ph_calibration_residual()
    assert not ok
    assert "PH-105 measured after x_offset_mm" in detail
