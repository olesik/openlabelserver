"""Physical-output checks (`PH-101` to `PH-105`) from a measurement record.

This module is deliberately independent of the backend and renderer so the
black-box HTTP runner can reuse the same record validation and arithmetic as the
in-process CP-PIPE cases. The record format and procedure are published in
``specs/conformance/ph-measurement.md``.
"""

from __future__ import annotations

import hashlib
import json
import os
import statistics
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

import jsonschema
from outcomes import NotTested

ROOT = Path(__file__).resolve().parents[2]
CONFORMANCE = ROOT / "specs" / "conformance"
RECORD_VARIABLE = "OPENLABEL_PH_RECORD"
NO_PRINTER_REASON = "no printer available"
TOLERANCE = 1e-6
RECORD_SCHEMA = CONFORMANCE / "ph_measurement_schema.json"
REGISTRATION_FIXTURE = CONFORMANCE / "examples" / "registration_fixture.json"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


class _RecordError(Exception):
    pass


def _record() -> dict[str, Any]:
    raw = os.environ.get(RECORD_VARIABLE, "").strip()
    if not raw:
        raise NotTested(NO_PRINTER_REASON)
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise _RecordError(f"cannot read {RECORD_VARIABLE}={raw}: {exc}") from exc
    schema = _load_json(RECORD_SCHEMA)
    try:
        jsonschema.Draft7Validator(schema).validate(record)
    except jsonschema.ValidationError as exc:
        raise _RecordError(f"measurement record is invalid: {exc.message}") from exc
    digest = hashlib.sha256(REGISTRATION_FIXTURE.read_bytes()).hexdigest()
    if record["fixture"]["sha256"] != digest:
        raise _RecordError(
            f"measurement record names fixture digest {record['fixture']['sha256']} "
            f"and the published fixture is {digest}"
        )
    return record


def _needs_record(
    check: Callable[[dict[str, Any]], tuple[bool, str]],
) -> Callable[[], tuple[bool, str]]:
    """Run a PH check on the measurement record, or fail on a record error."""

    @wraps(check)
    def run() -> tuple[bool, str]:
        try:
            return check(_record())
        except _RecordError as exc:
            return False, str(exc)

    return run


def _medians(sample_set: dict[str, Any]) -> dict[str, float]:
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
    # The nominal length is 100.0 mm, so the scale error in percent is length - 100.0.
    medians["horizontal_scale_error_pct"] = medians["horizontal_length_mm"] - 100.0
    medians["vertical_scale_error_pct"] = medians["vertical_length_mm"] - 100.0
    return medians


def _copied_problem(
    stored: dict[str, Any], expected: dict[str, float], label: str
) -> str | None:
    """A field that does not copy its calculated value, if one exists."""

    for field, value in expected.items():
        if abs(stored[field] - value) > TOLERANCE:
            return f"{label} {field} is {stored[field]} and its samples give {value}"
    return None


def _check_medians(
    sample_set: dict[str, Any], label: str, fields: tuple[str, ...]
) -> tuple[dict[str, float], str | None]:
    expected = _medians(sample_set)
    problem = _copied_problem(
        sample_set["median"],
        {field: expected[field] for field in fields},
        f"{label} median",
    )
    return expected, problem


def _status_problem(record: dict[str, Any], requirement: str, passed: bool) -> str | None:
    stored = record["results"][requirement]["status"]
    expected = "pass" if passed else "fail"
    if stored != expected:
        return f"record says {stored} for {requirement} and its samples give {expected}"
    return None


@_needs_record
def ph_registration(record: dict[str, Any]) -> tuple[bool, str]:
    """PH-101: median registration offset is within 0.5 mm on each axis."""

    medians, problem = _check_medians(
        record["registration"], "registration", ("x_offset_mm", "y_offset_mm")
    )
    if problem:
        return False, problem
    x, y = medians["x_offset_mm"], medians["y_offset_mm"]
    problem = _copied_problem(
        record["results"]["PH-101"]["measured"],
        {"x_offset_mm": x, "y_offset_mm": y},
        "PH-101 measured",
    )
    if problem:
        return False, problem
    passed = abs(x) <= 0.5 and abs(y) <= 0.5
    problem = _status_problem(record, "PH-101", passed)
    if problem:
        return False, problem
    if not passed:
        return False, f"median offset ({x:.3f}, {y:.3f}) mm exceeds the 0.5 mm limit"
    return True, f"median offset ({x:.3f}, {y:.3f}) mm is within the 0.5 mm limit"


@_needs_record
def ph_scale(record: dict[str, Any]) -> tuple[bool, str]:
    """PH-102: median scale error is within 0.5% over 100 mm on each axis."""

    medians, problem = _check_medians(
        record["registration"],
        "registration",
        ("horizontal_scale_error_pct", "vertical_scale_error_pct"),
    )
    if problem:
        return False, problem
    horizontal = medians["horizontal_scale_error_pct"]
    vertical = medians["vertical_scale_error_pct"]
    problem = _copied_problem(
        record["results"]["PH-102"]["measured"],
        {
            "horizontal_scale_error_pct": horizontal,
            "vertical_scale_error_pct": vertical,
        },
        "PH-102 measured",
    )
    if problem:
        return False, problem
    passed = abs(horizontal) <= 0.5 and abs(vertical) <= 0.5
    problem = _status_problem(record, "PH-102", passed)
    if problem:
        return False, problem
    if not passed:
        return False, (
            f"median scale error ({horizontal:.3f}%, {vertical:.3f}%) exceeds the 0.5% limit"
        )
    return True, f"median scale error ({horizontal:.3f}%, {vertical:.3f}%) is within 0.5%"


@_needs_record
def ph_skew(record: dict[str, Any]) -> tuple[bool, str]:
    """PH-103: median skew is within 0.2 degrees."""

    medians, problem = _check_medians(record["registration"], "registration", ("skew_deg",))
    if problem:
        return False, problem
    skew = medians["skew_deg"]
    problem = _copied_problem(
        record["results"]["PH-103"]["measured"], {"skew_deg": skew}, "PH-103 measured"
    )
    if problem:
        return False, problem
    passed = abs(skew) <= 0.2
    problem = _status_problem(record, "PH-103", passed)
    if problem:
        return False, problem
    if not passed:
        return False, f"median skew {skew:.3f} degrees exceeds the 0.2 degree limit"
    return True, f"median skew {skew:.3f} degrees is within the 0.2 degree limit"


@_needs_record
def ph_feed_spread(record: dict[str, Any]) -> tuple[bool, str]:
    """PH-104: ten labels keep a feed-position spread within 0.3 mm."""

    feed = record["feed"]
    labels = [sample["label"] for sample in feed["samples"]]
    if labels != list(range(1, 11)):
        return False, f"feed samples name labels {labels}, expected 1 to 10"
    positions = [sample["y_position_mm"] for sample in feed["samples"]]
    spread = max(positions) - min(positions)
    problem = _copied_problem(
        {"y_spread_mm": feed["y_spread_mm"]}, {"y_spread_mm": spread}, "feed"
    )
    if problem:
        return False, problem
    problem = _copied_problem(
        record["results"]["PH-104"]["measured"],
        {"y_spread_mm": spread},
        "PH-104 measured",
    )
    if problem:
        return False, problem
    passed = spread <= 0.3
    problem = _status_problem(record, "PH-104", passed)
    if problem:
        return False, problem
    if not passed:
        return False, f"feed spread {spread:.3f} mm exceeds the 0.3 mm limit"
    return True, f"feed spread {spread:.3f} mm is within the 0.3 mm limit"


@_needs_record
def ph_calibration_residual(record: dict[str, Any]) -> tuple[bool, str]:
    """PH-105: after calibration the median offset is within 0.5 mm on each axis."""

    offsets = ("x_offset_mm", "y_offset_mm")
    before, problem = _check_medians(
        record["calibration"]["before"], "calibration before", offsets
    )
    if problem:
        return False, problem
    after, problem = _check_medians(
        record["calibration"]["after"], "calibration after", offsets
    )
    if problem:
        return False, problem
    measured = record["results"]["PH-105"]["measured"]
    for slot, values in (("before", before), ("after", after)):
        problem = _copied_problem(
            measured[slot],
            {"x_offset_mm": values["x_offset_mm"], "y_offset_mm": values["y_offset_mm"]},
            f"PH-105 measured {slot}",
        )
        if problem:
            return False, problem
    x, y = after["x_offset_mm"], after["y_offset_mm"]
    passed = abs(x) <= 0.5 and abs(y) <= 0.5
    problem = _status_problem(record, "PH-105", passed)
    if problem:
        return False, problem
    if not passed:
        return False, (
            f"after calibration median offset ({x:.3f}, {y:.3f}) mm exceeds the 0.5 mm limit"
        )
    return True, (
        f"before ({before['x_offset_mm']:.3f}, {before['y_offset_mm']:.3f}) mm, "
        f"after ({x:.3f}, {y:.3f}) mm within the 0.5 mm limit"
    )
