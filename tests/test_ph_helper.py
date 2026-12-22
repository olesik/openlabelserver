"""Tests for the PH measurement record helper and profile suggestion."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE = ROOT / "specs" / "conformance"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import ph_helper  # noqa: E402
import rules  # noqa: E402

RECORD = CONFORMANCE / "examples" / "ph_measurement_record.json"
FIXTURE = CONFORMANCE / "examples" / "registration_fixture.json"


def _raw() -> dict[str, Any]:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    return {
        "recorded_at": record["recorded_at"],
        "implementation": copy.deepcopy(record["implementation"]),
        "fixture": copy.deepcopy(record["fixture"]),
        "hardware": copy.deepcopy(record["hardware"]),
        "conditioning": record["conditioning"],
        "registration": {"samples": copy.deepcopy(record["registration"]["samples"])},
        "feed": {"samples": copy.deepcopy(record["feed"]["samples"])},
        "calibration": {
            "profile": copy.deepcopy(record["calibration"]["profile"]),
            "before": {"samples": copy.deepcopy(record["calibration"]["before"]["samples"])},
            "after": {"samples": copy.deepcopy(record["calibration"]["after"]["samples"])},
        },
    }


def test_build_record_computes_medians_spread_and_results_from_raw_samples() -> None:
    record = ph_helper.build_record(_raw())

    assert ph_helper.validate_record(record) is record
    assert record["conformance"] == "1.0"
    assert record["fixture"]["sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    registration = record["registration"]["median"]
    assert registration["x_offset_mm"] == pytest.approx(0.18)
    assert registration["y_offset_mm"] == pytest.approx(-0.1)
    assert registration["horizontal_length_mm"] == pytest.approx(100.04)
    assert registration["vertical_length_mm"] == pytest.approx(99.97)
    assert registration["horizontal_scale_error_pct"] == pytest.approx(0.04)
    assert registration["vertical_scale_error_pct"] == pytest.approx(-0.03)
    assert registration["skew_deg"] == pytest.approx(0.04)
    assert record["feed"]["y_spread_mm"] == pytest.approx(0.09)
    assert record["results"]["PH-101"]["limit"] == {"x_mm": 0.5, "y_mm": 0.5}
    assert record["results"]["PH-101"]["status"] == "pass"
    assert record["results"]["PH-102"]["status"] == "pass"
    assert record["results"]["PH-103"]["status"] == "pass"
    assert record["results"]["PH-104"]["status"] == "pass"
    assert record["results"]["PH-105"]["status"] == "pass"
    assert record["results"]["PH-105"]["measured"]["before"]["x_offset_mm"] == pytest.approx(
        0.18
    )


def test_build_record_defaults_fixture_and_timestamp_and_ignores_derived_fields() -> None:
    raw = _raw()
    raw.pop("fixture")
    raw.pop("recorded_at")
    raw["registration"]["median"] = {"x_offset_mm": 99.0}
    raw["feed"]["y_spread_mm"] = 99.0
    raw["results"] = {"PH-101": {"status": "fail"}}

    record = ph_helper.build_record(raw)

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", record["recorded_at"])
    assert record["fixture"] == {
        "id": "ph_registration_fixture",
        "sha256": hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
    }
    assert record["registration"]["median"]["x_offset_mm"] == pytest.approx(0.18)
    assert record["feed"]["y_spread_mm"] == pytest.approx(0.09)
    assert record["results"]["PH-101"]["status"] == "pass"


def test_build_record_marks_a_limit_failure_and_still_validates() -> None:
    raw = _raw()
    for sample in raw["registration"]["samples"]:
        sample["x_offset_mm"] = 1.0

    record = ph_helper.build_record(raw)

    assert record["results"]["PH-101"]["status"] == "fail"
    assert record["results"]["PH-101"]["measured"]["x_offset_mm"] == pytest.approx(1.0)
    ph_helper.validate_record(record)


def test_build_record_rejects_bad_raw_readings() -> None:
    raw = _raw()
    raw["registration"]["samples"] = raw["registration"]["samples"][:4]
    with pytest.raises(ph_helper.PHHelperError, match="needs 5 samples"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["feed"]["samples"][0]["label"] = 2
    with pytest.raises(ph_helper.PHHelperError, match="expected 1 in print order"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["registration"]["samples"][0]["x_offset_mm"] = float("nan")
    with pytest.raises(ph_helper.PHHelperError, match="finite number"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["hardware"]["accuracy_mm"] = 0.2
    with pytest.raises(ph_helper.PHHelperError, match="invalid"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["fixture"]["sha256"] = "0" * 64
    with pytest.raises(ph_helper.PHHelperError, match="fixture digest"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["extra"] = True
    with pytest.raises(ph_helper.PHHelperError, match="unknown top-level"):
        ph_helper.build_record(raw)

    raw = _raw()
    raw["registration"]["samples"][0]["note"] = "extra"
    with pytest.raises(ph_helper.PHHelperError, match="unknown fields"):
        ph_helper.build_record(raw)


def test_validate_record_rejects_changed_medians_spread_results_and_status() -> None:
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    ph_helper.validate_record(record)

    changed = copy.deepcopy(record)
    changed["registration"]["median"]["x_offset_mm"] += 0.01
    with pytest.raises(ph_helper.PHHelperError, match="registration.median.x_offset_mm"):
        ph_helper.validate_record(changed)

    changed = copy.deepcopy(record)
    changed["feed"]["y_spread_mm"] += 0.01
    with pytest.raises(ph_helper.PHHelperError, match="feed.y_spread_mm"):
        ph_helper.validate_record(changed)

    changed = copy.deepcopy(record)
    changed["results"]["PH-101"]["measured"]["x_offset_mm"] = 0.25
    with pytest.raises(ph_helper.PHHelperError, match="results.PH-101.measured.x_offset_mm"):
        ph_helper.validate_record(changed)

    changed = copy.deepcopy(record)
    changed["results"]["PH-101"]["status"] = "fail"
    with pytest.raises(ph_helper.PHHelperError, match="results.PH-101.status"):
        ph_helper.validate_record(changed)

    changed = copy.deepcopy(record)
    changed["registration"]["samples"][0]["x_offset_mm"] = float("inf")
    with pytest.raises(ph_helper.PHHelperError, match="finite number"):
        ph_helper.validate_record(changed)


def test_suggest_profile_inverts_the_calibration_before_medians() -> None:
    record = ph_helper.build_record(_raw())

    profile = ph_helper.suggest_profile(record)

    assert rules.validate("calibrationspec", profile) == []
    assert profile["calibrationspec"] == "1.0"
    assert profile["metadata"]["id"] == "example_ph_calibration"
    assert profile["metadata"]["calibration_method"] == "measured"
    assert profile["metadata"]["calibrated_by"] == "openlabelserver-ph-helper"
    assert profile["metadata"]["created_at"] == record["recorded_at"]
    assert profile["metadata"]["updated_at"] == record["recorded_at"]
    assert profile["printer"]["identifier"] == "OfficeLaser-Main"
    assert profile["scope"] == "page"
    assert profile["enabled"] is True
    transform = profile["transform"]
    assert transform["offset"]["x"] == pytest.approx(-0.18)
    assert transform["offset"]["y"] == pytest.approx(0.1)
    assert transform["scale"]["x"] == pytest.approx(100.0 / 100.04)
    assert transform["scale"]["y"] == pytest.approx(100.0 / 99.97)
    assert transform["rotation"]["angle"] == pytest.approx(-0.04)


def test_suggest_profile_uses_the_before_set_not_the_baseline_medians() -> None:
    raw = _raw()
    for sample in raw["calibration"]["before"]["samples"]:
        sample["x_offset_mm"] = 0.4

    record = ph_helper.build_record(raw)
    profile = ph_helper.suggest_profile(record)

    assert record["registration"]["median"]["x_offset_mm"] == pytest.approx(0.18)
    assert profile["transform"]["offset"]["x"] == pytest.approx(-0.4)


def test_suggest_profile_supports_overrides_and_rejects_bad_identifiers() -> None:
    record = ph_helper.build_record(_raw())

    profile = ph_helper.suggest_profile(
        record,
        profile_id="custom_profile-1",
        name="Custom Profile",
        printer_identifier="queue:one",
        calibrated_by="operator",
        scope="label",
    )
    assert profile["metadata"]["id"] == "custom_profile-1"
    assert profile["metadata"]["name"] == "Custom Profile"
    assert profile["metadata"]["calibrated_by"] == "operator"
    assert profile["printer"]["identifier"] == "queue:one"
    assert profile["scope"] == "label"
    assert rules.validate("calibrationspec", profile) == []

    with pytest.raises(ph_helper.PHHelperError, match="profile_id"):
        ph_helper.suggest_profile(record, profile_id="bad id")
    with pytest.raises(ph_helper.PHHelperError, match="printer_identifier"):
        ph_helper.suggest_profile(record, printer_identifier="bad/queue")

    raw = _raw()
    del raw["hardware"]["printer_identifier"]
    raw["calibration"]["profile"]["id"] = "example_ph_calibration"
    raw_record = ph_helper.build_record(raw)
    with pytest.raises(ph_helper.PHHelperError, match="printer_identifier"):
        ph_helper.suggest_profile(raw_record)
    fallback = ph_helper.suggest_profile(raw_record, printer_identifier="OfficeLaser-Main")
    assert fallback["printer"]["identifier"] == "OfficeLaser-Main"


def test_the_cli_writes_the_validated_record_and_profile(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw_path = tmp_path / "raw.json"
    record_path = tmp_path / "record.json"
    profile_path = tmp_path / "profile.json"
    raw_path.write_text(json.dumps(_raw()), encoding="utf-8")

    code = ph_helper.main(
        [
            str(raw_path),
            "--record",
            str(record_path),
            "--profile",
            str(profile_path),
            "--profile-id",
            "cli_profile",
            "--scope",
            "page",
        ]
    )

    assert code == 0
    record = json.loads(record_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    ph_helper.validate_record(record)
    assert rules.validate("calibrationspec", profile) == []
    assert profile["metadata"]["id"] == "cli_profile"
    assert capsys.readouterr().out == ""


def test_the_cli_reports_invalid_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = _raw()
    raw["registration"]["samples"] = []
    raw_path = tmp_path / "raw.json"
    raw_path.write_text(json.dumps(raw), encoding="utf-8")

    assert ph_helper.main([str(raw_path)]) == 1
    assert "needs 5 samples" in capsys.readouterr().err

    bad_path = tmp_path / "bad.json"
    bad_path.write_text("{", encoding="utf-8")
    assert ph_helper.main([str(bad_path)]) == 1
    assert "ph helper:" in capsys.readouterr().err
