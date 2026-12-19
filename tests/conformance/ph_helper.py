#!/usr/bin/env python3
"""Build a PH measurement record and suggest a CalibrationSpec profile.

The input readings follow the record format published in
``specs/conformance/ph-measurement.md``: they carry the metadata and raw
samples, while the medians, scale errors, feed spread and requirement results
are computed here. The completed record is validated against the published
record schema and against its own samples. The suggested profile is derived
from the calibration-before medians and validated against the CalibrationSpec
schema.

Usage:
    python3 tests/conformance/ph_helper.py raw.json --record record.json --profile profile.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import statistics
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
CONFORMANCE = ROOT / "specs" / "conformance"
RECORD_SCHEMA = CONFORMANCE / "ph_measurement_schema.json"
REGISTRATION_FIXTURE = CONFORMANCE / "examples" / "registration_fixture.json"
CALIBRATION_SCHEMA = ROOT / "specs" / "calibrationspec" / "schema.json"
TOLERANCE = 1e-6
NOMINAL_LENGTH_MM = 100.0
PROFILE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
PRINTER_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_.:-]+$")
SAMPLE_FIELDS = (
    "x_offset_mm",
    "y_offset_mm",
    "horizontal_length_mm",
    "vertical_length_mm",
    "skew_deg",
)
TOP_LEVEL_KEYS = {
    "conformance",
    "recorded_at",
    "implementation",
    "fixture",
    "hardware",
    "conditioning",
    "registration",
    "feed",
    "calibration",
    "results",
}


class PHHelperError(ValueError):
    """The raw readings, record or suggested profile are not valid."""


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _check_finite(value: Any, path: str = "document") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise PHHelperError(f"{path} must be a finite number, not {value!r}")
    if isinstance(value, dict):
        for key, item in value.items():
            _check_finite(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_finite(item, f"{path}[{index}]")


def _schema_validator(path: Path) -> jsonschema.Draft7Validator:
    return jsonschema.Draft7Validator(_load_json(path))


def _five_samples(value: Any, label: str) -> list[dict[str, float]]:
    raw = value.get("samples") if isinstance(value, dict) else value
    if not isinstance(raw, list):
        raise PHHelperError(f"{label}.samples must be an array")
    if len(raw) != 5:
        raise PHHelperError(f"{label} needs 5 samples, got {len(raw)}")
    samples: list[dict[str, float]] = []
    for index, sample in enumerate(raw):
        if not isinstance(sample, dict):
            raise PHHelperError(f"{label}.samples[{index}] must be an object")
        missing = [field for field in SAMPLE_FIELDS if field not in sample]
        if missing:
            raise PHHelperError(
                f"{label}.samples[{index}] is missing {', '.join(missing)}"
            )
        extra = sorted(set(sample) - set(SAMPLE_FIELDS))
        if extra:
            raise PHHelperError(
                f"{label}.samples[{index}] has unknown fields: {', '.join(extra)}"
            )
        for field in SAMPLE_FIELDS:
            if not _is_number(sample[field]):
                raise PHHelperError(
                    f"{label}.samples[{index}].{field} must be a finite number"
                )
        if sample["horizontal_length_mm"] <= 0:
            raise PHHelperError(
                f"{label}.samples[{index}].horizontal_length_mm must be greater than 0"
            )
        if sample["vertical_length_mm"] <= 0:
            raise PHHelperError(
                f"{label}.samples[{index}].vertical_length_mm must be greater than 0"
            )
        samples.append({field: float(sample[field]) for field in SAMPLE_FIELDS})
    return samples


def _feed_samples(value: Any) -> list[dict[str, Any]]:
    raw = value.get("samples") if isinstance(value, dict) else value
    if not isinstance(raw, list):
        raise PHHelperError("feed.samples must be an array")
    if len(raw) != 10:
        raise PHHelperError(f"feed needs 10 labels, got {len(raw)}")
    samples: list[dict[str, Any]] = []
    for index, sample in enumerate(raw):
        if not isinstance(sample, dict):
            raise PHHelperError(f"feed.samples[{index}] must be an object")
        missing = [field for field in ("label", "y_position_mm") if field not in sample]
        if missing:
            raise PHHelperError(
                f"feed.samples[{index}] is missing {', '.join(missing)}"
            )
        extra = sorted(set(sample) - {"label", "y_position_mm"})
        if extra:
            raise PHHelperError(
                f"feed.samples[{index}] has unknown fields: {', '.join(extra)}"
            )
        label = sample["label"]
        if isinstance(label, bool) or not isinstance(label, int):
            raise PHHelperError(f"feed.samples[{index}].label must be an integer")
        expected = index + 1
        if label != expected:
            raise PHHelperError(
                f"feed.samples[{index}].label is {label}, expected {expected} in print order"
            )
        if not _is_number(sample["y_position_mm"]):
            raise PHHelperError(
                f"feed.samples[{index}].y_position_mm must be a finite number"
            )
        samples.append({"label": label, "y_position_mm": float(sample["y_position_mm"])})
    return samples


def _median_set(samples: list[dict[str, float]]) -> dict[str, float]:
    median = {
        field: float(statistics.median(sample[field] for sample in samples))
        for field in SAMPLE_FIELDS
    }
    return {
        "x_offset_mm": median["x_offset_mm"],
        "y_offset_mm": median["y_offset_mm"],
        "horizontal_length_mm": median["horizontal_length_mm"],
        "vertical_length_mm": median["vertical_length_mm"],
        "horizontal_scale_error_pct": (
            (median["horizontal_length_mm"] - NOMINAL_LENGTH_MM)
            / NOMINAL_LENGTH_MM
            * 100.0
        ),
        "vertical_scale_error_pct": (
            (median["vertical_length_mm"] - NOMINAL_LENGTH_MM)
            / NOMINAL_LENGTH_MM
            * 100.0
        ),
        "skew_deg": median["skew_deg"],
    }


def _feed_spread(samples: list[dict[str, Any]]) -> float:
    positions = [float(sample["y_position_mm"]) for sample in samples]
    return max(positions) - min(positions)


def _results(
    registration: dict[str, float],
    spread: float,
    before: dict[str, float],
    after: dict[str, float],
) -> dict[str, Any]:
    x, y = registration["x_offset_mm"], registration["y_offset_mm"]
    horizontal = registration["horizontal_scale_error_pct"]
    vertical = registration["vertical_scale_error_pct"]
    skew = registration["skew_deg"]
    after_x, after_y = after["x_offset_mm"], after["y_offset_mm"]
    return {
        "PH-101": {
            "status": "pass" if abs(x) <= 0.5 and abs(y) <= 0.5 else "fail",
            "limit": {"x_mm": 0.5, "y_mm": 0.5},
            "measured": {"x_offset_mm": x, "y_offset_mm": y},
        },
        "PH-102": {
            "status": "pass"
            if abs(horizontal) <= 0.5 and abs(vertical) <= 0.5
            else "fail",
            "limit": {"percent": 0.5, "nominal_length_mm": 100.0},
            "measured": {
                "horizontal_scale_error_pct": horizontal,
                "vertical_scale_error_pct": vertical,
            },
        },
        "PH-103": {
            "status": "pass" if abs(skew) <= 0.2 else "fail",
            "limit": {"degrees": 0.2},
            "measured": {"skew_deg": skew},
        },
        "PH-104": {
            "status": "pass" if spread <= 0.3 else "fail",
            "limit": {"spread_mm": 0.3},
            "measured": {"y_spread_mm": spread},
        },
        "PH-105": {
            "status": "pass" if abs(after_x) <= 0.5 and abs(after_y) <= 0.5 else "fail",
            "limit": {"x_mm": 0.5, "y_mm": 0.5},
            "measured": {
                "before": {
                    "x_offset_mm": before["x_offset_mm"],
                    "y_offset_mm": before["y_offset_mm"],
                },
                "after": {
                    "x_offset_mm": after_x,
                    "y_offset_mm": after_y,
                },
            },
        },
    }


def _fixture_digest() -> str:
    return hashlib.sha256(REGISTRATION_FIXTURE.read_bytes()).hexdigest()


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_record(readings: Mapping[str, Any]) -> dict[str, Any]:
    """Compute and validate a PH measurement record from raw readings.

    `readings` carries the published record metadata and sample arrays. Any
    `registration.median`, `feed.y_spread_mm`, `calibration.*.median` or
    `results` values in the input are recomputed. `fixture` defaults to the
    published registration fixture and digest; `recorded_at` defaults to the
    current UTC time.
    """

    if not isinstance(readings, Mapping):
        raise PHHelperError("readings must be a JSON object")
    unknown = sorted(set(readings) - TOP_LEVEL_KEYS)
    if unknown:
        raise PHHelperError(f"readings has unknown top-level fields: {', '.join(unknown)}")
    for required in (
        "implementation",
        "hardware",
        "conditioning",
        "registration",
        "feed",
        "calibration",
    ):
        if required not in readings:
            raise PHHelperError(f"readings is missing {required}")

    recorded_at = readings.get("recorded_at", _utc_now())
    fixture = readings.get("fixture")
    if fixture is None:
        fixture = {"id": "ph_registration_fixture", "sha256": _fixture_digest()}
    if not isinstance(fixture, Mapping):
        raise PHHelperError("fixture must be an object")

    calibration = readings["calibration"]
    if not isinstance(calibration, Mapping):
        raise PHHelperError("calibration must be an object")
    if "profile" not in calibration:
        raise PHHelperError("calibration is missing profile")
    if "before" not in calibration or "after" not in calibration:
        raise PHHelperError("calibration needs before and after sample sets")

    registration_samples = _five_samples(readings["registration"], "registration")
    before_samples = _five_samples(calibration["before"], "calibration.before")
    after_samples = _five_samples(calibration["after"], "calibration.after")
    feed_samples = _feed_samples(readings["feed"])

    registration_median = _median_set(registration_samples)
    before_median = _median_set(before_samples)
    after_median = _median_set(after_samples)
    spread = _feed_spread(feed_samples)

    record = {
        "conformance": "1.0",
        "recorded_at": recorded_at,
        "implementation": copy.deepcopy(readings["implementation"]),
        "fixture": copy.deepcopy(dict(fixture)),
        "hardware": copy.deepcopy(readings["hardware"]),
        "conditioning": readings["conditioning"],
        "registration": {"samples": registration_samples, "median": registration_median},
        "feed": {"samples": feed_samples, "y_spread_mm": spread},
        "calibration": {
            "profile": copy.deepcopy(calibration["profile"]),
            "before": {"samples": before_samples, "median": before_median},
            "after": {"samples": after_samples, "median": after_median},
        },
        "results": _results(
            registration_median, spread, before_median, after_median
        ),
    }
    return validate_record(record)


def _validate_median_set(sample_set: Any, label: str) -> dict[str, float]:
    if not isinstance(sample_set, dict):
        raise PHHelperError(f"{label} must be an object")
    samples = _five_samples(sample_set, label)
    expected = _median_set(samples)
    for field, value in expected.items():
        stored = sample_set["median"][field]
        if not _is_number(stored) or abs(float(stored) - value) > TOLERANCE:
            raise PHHelperError(
                f"{label}.median.{field} is {stored}; its samples give {value}"
            )
    return expected


def _check_result(
    record: Mapping[str, Any],
    requirement: str,
    measured: dict[str, float],
    passed: bool,
) -> None:
    entry = record["results"][requirement]
    for field, value in measured.items():
        stored = entry["measured"][field]
        if not _is_number(stored) or abs(float(stored) - value) > TOLERANCE:
            raise PHHelperError(
                f"results.{requirement}.measured.{field} is {stored}; "
                f"its samples give {value}"
            )
    expected_status = "pass" if passed else "fail"
    if entry["status"] != expected_status:
        raise PHHelperError(
            f"results.{requirement}.status is {entry['status']}; "
            f"the measured values give {expected_status}"
        )


def validate_record(record: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a PH record against its schema, fixture digest and samples."""

    if not isinstance(record, dict):
        raise PHHelperError("PH measurement record must be a JSON object")
    _check_finite(record, "record")
    try:
        _schema_validator(RECORD_SCHEMA).validate(record)
    except jsonschema.ValidationError as exc:
        raise PHHelperError(f"PH measurement record is invalid: {exc.message}") from exc

    if record["fixture"]["sha256"] != _fixture_digest():
        raise PHHelperError(
            f"fixture.sha256 is {record['fixture']['sha256']}; the published "
            f"registration fixture digest is {_fixture_digest()}"
        )
    registration = _validate_median_set(record["registration"], "registration")
    before = _validate_median_set(record["calibration"]["before"], "calibration.before")
    after = _validate_median_set(record["calibration"]["after"], "calibration.after")
    feed_samples = _feed_samples(record["feed"])
    spread = _feed_spread(feed_samples)
    stored_spread = record["feed"]["y_spread_mm"]
    if not _is_number(stored_spread) or abs(float(stored_spread) - spread) > TOLERANCE:
        raise PHHelperError(
            f"feed.y_spread_mm is {stored_spread}; its samples give {spread}"
        )

    _check_result(
        record,
        "PH-101",
        {
            "x_offset_mm": registration["x_offset_mm"],
            "y_offset_mm": registration["y_offset_mm"],
        },
        abs(registration["x_offset_mm"]) <= 0.5
        and abs(registration["y_offset_mm"]) <= 0.5,
    )
    _check_result(
        record,
        "PH-102",
        {
            "horizontal_scale_error_pct": registration["horizontal_scale_error_pct"],
            "vertical_scale_error_pct": registration["vertical_scale_error_pct"],
        },
        abs(registration["horizontal_scale_error_pct"]) <= 0.5
        and abs(registration["vertical_scale_error_pct"]) <= 0.5,
    )
    _check_result(
        record,
        "PH-103",
        {"skew_deg": registration["skew_deg"]},
        abs(registration["skew_deg"]) <= 0.2,
    )
    _check_result(
        record,
        "PH-104",
        {"y_spread_mm": spread},
        spread <= 0.3,
    )
    ph105 = record["results"]["PH-105"]["measured"]
    for slot, values in (("before", before), ("after", after)):
        for field in ("x_offset_mm", "y_offset_mm"):
            stored = ph105[slot][field]
            if not _is_number(stored) or abs(float(stored) - values[field]) > TOLERANCE:
                raise PHHelperError(
                    f"results.PH-105.measured.{slot}.{field} is {stored}; "
                    f"its samples give {values[field]}"
                )
    passed = abs(after["x_offset_mm"]) <= 0.5 and abs(after["y_offset_mm"]) <= 0.5
    expected_status = "pass" if passed else "fail"
    if record["results"]["PH-105"]["status"] != expected_status:
        raise PHHelperError(
            f"results.PH-105.status is {record['results']['PH-105']['status']}; "
            f"the measured values give {expected_status}"
        )
    return record


def _validate_profile(profile: dict[str, Any]) -> dict[str, Any]:
    _check_finite(profile, "profile")
    try:
        _schema_validator(CALIBRATION_SCHEMA).validate(profile)
    except jsonschema.ValidationError as exc:
        raise PHHelperError(
            f"suggested CalibrationSpec profile is invalid: {exc.message}"
        ) from exc
    return profile


def suggest_profile(
    record: Mapping[str, Any],
    *,
    profile_id: str | None = None,
    name: str | None = None,
    printer_identifier: str | None = None,
    calibrated_by: str | None = None,
    scope: str = "page",
) -> dict[str, Any]:
    """Suggest a valid CalibrationSpec profile from a record's before medians.

    The correction is the inverse of the measured calibration-before error:
    offsets negate the measured offsets, scale factors invert the measured
    length ratios, and the rotation angle negates the measured skew.
    """

    validate_record(record)
    before = record["calibration"]["before"]["median"]
    printer_id = (
        printer_identifier
        or record["hardware"].get("printer_identifier")
        or record["hardware"].get("printer")
    )
    if not isinstance(printer_id, str) or not PRINTER_ID_PATTERN.fullmatch(printer_id):
        raise PHHelperError(
            "record hardware needs a valid printer_identifier "
            "(letters, digits, '_', '.', ':', '-'); pass printer_identifier explicitly"
        )
    identifier = profile_id or record["calibration"]["profile"].get("id") or ""
    if not isinstance(identifier, str) or not PROFILE_ID_PATTERN.fullmatch(identifier):
        raise PHHelperError(
            "profile_id must match ^[a-zA-Z0-9_-]+$; pass profile_id explicitly"
        )
    resolved_name = name or f"{printer_id} PH calibration"
    profile = {
        "calibrationspec": "1.0",
        "metadata": {
            "id": identifier,
            "name": resolved_name,
            "description": (
                "Suggested from the PH calibration-before medians; "
                "verify with PH-105 after applying."
            ),
            "tags": ["ph-measurement"],
            "created_at": record["recorded_at"],
            "updated_at": record["recorded_at"],
            "calibrated_by": calibrated_by or "openlabelserver-ph-helper",
            "calibration_method": "measured",
        },
        "printer": {"identifier": printer_id},
        "transform": {
            "offset": {
                "x": -before["x_offset_mm"],
                "y": -before["y_offset_mm"],
            },
            "scale": {
                "x": NOMINAL_LENGTH_MM / before["horizontal_length_mm"],
                "y": NOMINAL_LENGTH_MM / before["vertical_length_mm"],
            },
            "rotation": {"angle": -before["skew_deg"]},
        },
        "scope": scope,
        "enabled": True,
    }
    return _validate_profile(profile)


def _load_readings(path: str) -> Any:
    if path == "-":
        return json.loads(sys.stdin.read())
    return _load_json(Path(path))


def _write_json(path: str, document: Any) -> None:
    text = json.dumps(document, indent=2) + "\n"
    if path == "-":
        sys.stdout.write(text)
    else:
        Path(path).write_text(text, encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a validated PH measurement record and suggest a CalibrationSpec profile."
    )
    parser.add_argument("readings", help="JSON file with raw readings, or '-' for stdin")
    parser.add_argument(
        "--record",
        default="-",
        metavar="PATH",
        help="write the validated record JSON to PATH (default: stdout)",
    )
    parser.add_argument(
        "--profile",
        default=None,
        metavar="PATH",
        help="write the suggested CalibrationSpec profile JSON to PATH",
    )
    parser.add_argument("--profile-id", default=None)
    parser.add_argument("--profile-name", default=None)
    parser.add_argument("--printer-identifier", default=None)
    parser.add_argument("--calibrated-by", default=None)
    parser.add_argument("--scope", choices=("page", "label"), default="page")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        readings = _load_readings(args.readings)
        record = build_record(readings)
        profile = suggest_profile(
            record,
            profile_id=args.profile_id,
            name=args.profile_name,
            printer_identifier=args.printer_identifier,
            calibrated_by=args.calibrated_by,
            scope=args.scope,
        )
        if args.profile:
            _write_json(args.profile, profile)
        _write_json(args.record, record)
    except (OSError, json.JSONDecodeError, PHHelperError) as exc:
        print(f"ph helper: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
