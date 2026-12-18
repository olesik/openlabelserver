"""Tests for the PH measurement procedure and record format (ConformanceSpec Section 13.2)."""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE = ROOT / "specs" / "conformance"
SCHEMA = CONFORMANCE / "ph_measurement_schema.json"
RECORD = CONFORMANCE / "examples" / "ph_measurement_record.json"
FIXTURE = CONFORMANCE / "examples" / "registration_fixture.json"
PROCEDURE = CONFORMANCE / "ph-measurement.md"


def _schema() -> dict[str, Any]:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def _record() -> dict[str, Any]:
    return json.loads(RECORD.read_text(encoding="utf-8"))


def _validator() -> jsonschema.Draft7Validator:
    return jsonschema.Draft7Validator(_schema())


def _sample_medians(sample_set: dict[str, Any]) -> dict[str, float]:
    samples = sample_set["samples"]
    medians = {
        field: statistics.median(sample[field] for sample in samples)
        for field in (
            "x_offset_mm",
            "y_offset_mm",
            "horizontal_length_mm",
            "vertical_length_mm",
            "skew_deg",
        )
    }
    medians["horizontal_scale_error_pct"] = (
        medians["horizontal_length_mm"] - 100.0
    ) / 100.0 * 100.0
    medians["vertical_scale_error_pct"] = (
        medians["vertical_length_mm"] - 100.0
    ) / 100.0 * 100.0
    return medians


def test_the_example_record_validates_against_the_published_schema() -> None:
    _validator().validate(_record())


def test_the_example_record_names_the_published_fixture_digest() -> None:
    record = _record()

    assert record["fixture"]["id"] == "ph_registration_fixture"
    assert record["fixture"]["sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()


def test_the_example_record_medians_and_feed_spread_match_its_samples() -> None:
    record = _record()

    for sample_set in (
        record["registration"],
        record["calibration"]["before"],
        record["calibration"]["after"],
    ):
        assert len(sample_set["samples"]) == 5
        expected = _sample_medians(sample_set)
        for field, value in expected.items():
            assert sample_set["median"][field] == pytest.approx(value, abs=1e-9)

    feed = record["feed"]
    assert [sample["label"] for sample in feed["samples"]] == list(range(1, 11))
    positions = [sample["y_position_mm"] for sample in feed["samples"]]
    assert feed["y_spread_mm"] == pytest.approx(max(positions) - min(positions), abs=1e-9)


def test_the_example_record_results_copy_its_medians_and_match_the_limits() -> None:
    record = _record()
    baseline = record["registration"]["median"]
    before = record["calibration"]["before"]["median"]
    after = record["calibration"]["after"]["median"]
    results = record["results"]

    assert results["PH-101"]["limit"] == {"x_mm": 0.5, "y_mm": 0.5}
    assert results["PH-101"]["measured"]["x_offset_mm"] == pytest.approx(baseline["x_offset_mm"])
    assert results["PH-101"]["measured"]["y_offset_mm"] == pytest.approx(baseline["y_offset_mm"])

    assert results["PH-102"]["limit"] == {"percent": 0.5, "nominal_length_mm": 100.0}
    assert results["PH-102"]["measured"]["horizontal_scale_error_pct"] == pytest.approx(
        baseline["horizontal_scale_error_pct"]
    )
    assert results["PH-102"]["measured"]["vertical_scale_error_pct"] == pytest.approx(
        baseline["vertical_scale_error_pct"]
    )

    assert results["PH-103"]["limit"] == {"degrees": 0.2}
    assert results["PH-103"]["measured"]["skew_deg"] == pytest.approx(baseline["skew_deg"])

    assert results["PH-104"]["limit"] == {"spread_mm": 0.3}
    assert results["PH-104"]["measured"]["y_spread_mm"] == pytest.approx(
        record["feed"]["y_spread_mm"]
    )

    assert results["PH-105"]["limit"] == {"x_mm": 0.5, "y_mm": 0.5}
    assert results["PH-105"]["measured"] == {
        "before": {
            "x_offset_mm": before["x_offset_mm"],
            "y_offset_mm": before["y_offset_mm"],
        },
        "after": {
            "x_offset_mm": after["x_offset_mm"],
            "y_offset_mm": after["y_offset_mm"],
        },
    }

    expected_statuses = {
        "PH-101": abs(baseline["x_offset_mm"]) <= 0.5 and abs(baseline["y_offset_mm"]) <= 0.5,
        "PH-102": abs(baseline["horizontal_scale_error_pct"]) <= 0.5
        and abs(baseline["vertical_scale_error_pct"]) <= 0.5,
        "PH-103": abs(baseline["skew_deg"]) <= 0.2,
        "PH-104": record["feed"]["y_spread_mm"] <= 0.3,
        "PH-105": abs(after["x_offset_mm"]) <= 0.5 and abs(after["y_offset_mm"]) <= 0.5,
    }
    for requirement, passed in expected_statuses.items():
        assert results[requirement]["status"] == ("pass" if passed else "fail")


def test_the_schema_requires_five_samples_ten_feed_labels_and_published_limits() -> None:
    validator = _validator()

    too_few = _record()
    too_few["registration"]["samples"] = too_few["registration"]["samples"][:4]
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(too_few)

    too_few_feed = _record()
    too_few_feed["feed"]["samples"] = too_few_feed["feed"]["samples"][:9]
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(too_few_feed)

    changed_limit = _record()
    changed_limit["results"]["PH-101"]["limit"]["x_mm"] = 0.6
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(changed_limit)

    missing_result = _record()
    del missing_result["results"]["PH-105"]
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(missing_result)

    extra_field = _record()
    extra_field["results"]["PH-104"]["note"] = "not in the format"
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(extra_field)


def test_the_schema_limits_match_the_published_limits() -> None:
    properties = _schema()["properties"]["results"]["properties"]
    assert properties["PH-101"]["properties"]["limit"]["properties"]["x_mm"]["const"] == 0.5
    assert properties["PH-101"]["properties"]["limit"]["properties"]["y_mm"]["const"] == 0.5
    assert properties["PH-102"]["properties"]["limit"]["properties"]["percent"]["const"] == 0.5
    assert (
        properties["PH-102"]["properties"]["limit"]["properties"]["nominal_length_mm"]["const"]
        == 100.0
    )
    assert properties["PH-103"]["properties"]["limit"]["properties"]["degrees"]["const"] == 0.2
    assert properties["PH-104"]["properties"]["limit"]["properties"]["spread_mm"]["const"] == 0.3
    assert properties["PH-105"]["properties"]["limit"]["properties"]["x_mm"]["const"] == 0.5
    assert properties["PH-105"]["properties"]["limit"]["properties"]["y_mm"]["const"] == 0.5


def test_the_procedure_and_specification_name_every_requirement_and_record_file() -> None:
    procedure = PROCEDURE.read_text(encoding="utf-8")
    specification = (CONFORMANCE / "specification.md").read_text(encoding="utf-8")

    for requirement in ("PH-101", "PH-102", "PH-103", "PH-104", "PH-105"):
        assert requirement in procedure
        assert requirement in specification
    for name in (
        "registration_fixture.json",
        "ph_measurement_schema.json",
        "ph_measurement_record.json",
    ):
        assert name in procedure
    assert "ph-measurement.md" in specification

