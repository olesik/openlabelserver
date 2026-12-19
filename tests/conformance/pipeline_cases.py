"""Conformance checks for the print pipeline and physical output (`CP-PIPE`).

`PL-101` to `PL-103` run in process against `backend/` and `renderer/`. The
physical requirements `PH-101` to `PH-105` need a real printer and a measuring
device, which the suite does not drive itself. They read the measurement record
the published procedure produces (`specs/conformance/ph-measurement.md`) from
the file named by `OPENLABEL_PH_RECORD`; when that variable is unset, no printer
is available to the suite and each PH case raises `NotTested` with the reason
`no printer available`.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import statistics
import sys
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import renderer.clip  # noqa: E402
import renderer.layout  # noqa: E402
import renderer.output  # noqa: E402
import renderer.pdf  # noqa: E402
import renderer.renderspec  # noqa: E402
from backend import execution, jobs, storage  # noqa: E402
from printing import calibration  # noqa: E402

from outcomes import NotTested  # noqa: E402

CONFORMANCE = ROOT / "specs" / "conformance"
RECORD_VARIABLE = "OPENLABEL_PH_RECORD"
NO_PRINTER_REASON = "no printer available"
TOLERANCE = 1e-6
RECORD_SCHEMA = CONFORMANCE / "ph_measurement_schema.json"
REGISTRATION_FIXTURE = CONFORMANCE / "examples" / "registration_fixture.json"
RENDER_FIXTURE = ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
STOCK_FIXTURE = ROOT / "tests" / "conformance" / "fixtures" / "stockspec" / "valid" / "generic_3x7.json"
CALIBRATION_FIXTURE = ROOT / "tests" / "conformance" / "fixtures" / "calibrationspec" / "valid" / "profile.json"
ROUND_STOCK = ROOT / "specs" / "stockspec" / "examples" / "round_2inch.yaml"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def pipeline_order() -> tuple[bool, str]:
    """PL-101: the print pipeline resolves, validates, lays out, calibrates and emits."""

    document = _load_json(RENDER_FIXTURE)
    stock = _load_json(STOCK_FIXTURE)
    profile = _load_json(CALIBRATION_FIXTURE)
    trace: list[str] = []

    def traced(name: str, function: Any) -> Any:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            trace.append(name)
            return function(*args, **kwargs)

        return wrapper

    originals = (
        (jobs, "effective"),
        (renderer.renderspec, "parse"),
        (renderer.layout, "document_frames"),
        (renderer.output, "_transformed"),
        (renderer.pdf, "write"),
    )
    saved = [(module, attribute, getattr(module, attribute)) for module, attribute in originals]
    try:
        setattr(jobs, "effective", traced("resolve", jobs.effective))
        setattr(renderer.renderspec, "parse", traced("validate", renderer.renderspec.parse))
        setattr(
            renderer.layout,
            "document_frames",
            traced("layout", renderer.layout.document_frames),
        )
        setattr(
            renderer.output,
            "_transformed",
            traced("calibration", renderer.output._transformed),
        )
        setattr(renderer.pdf, "write", traced("emit", renderer.pdf.write))
        effective = jobs.effective(document, stock)
        transform = calibration.matrix(profile["transform"])
        artifact = renderer.output.artifact(effective, format="pdf", transform=transform)
    finally:
        for module, attribute, original in saved:
            setattr(module, attribute, original)

    stages = ("resolve", "validate", "layout", "calibration", "emit")
    positions = [trace.index(stage) if stage in trace else -1 for stage in stages]
    if any(position < 0 for position in positions):
        missing = [stage for stage, position in zip(stages, positions) if position < 0]
        return False, f"pipeline stages missing from the trace: {missing}; saw {trace}"
    if positions != sorted(positions):
        return False, f"pipeline stages ran out of order: {trace}"
    if not artifact.startswith(b"%PDF-"):
        return False, "the pipeline emitted no PDF artifact"
    return True, f"stages ran in order {trace} and emitted {len(artifact)} PDF bytes"


def stored_documents_unchanged() -> tuple[bool, str]:
    """PL-102: a print job leaves stored templates, stocks and profiles unchanged."""

    template = _load_json(RENDER_FIXTURE)
    template["id"] = "pl102-template"
    stock = _load_json(STOCK_FIXTURE)
    profile = _load_json(CALIBRATION_FIXTURE)
    profile["metadata"]["id"] = "pl102-calibration"

    database = storage.Database()
    templates = database.store("templates", "template")
    stocks = database.store("stocks", "stock")
    calibrations = database.store("calibrations", "calibration")
    templates.insert(template["id"], template)
    stocks.insert(stock["metadata"]["id"], stock)
    calibrations.insert(profile["metadata"]["id"], profile)
    before = {
        "template": copy.deepcopy(templates.get(template["id"]).document),
        "stock": copy.deepcopy(stocks.get(stock["metadata"]["id"]).document),
        "calibration": copy.deepcopy(calibrations.get(profile["metadata"]["id"]).document),
    }
    print_jobs = database.print_jobs()
    job = print_jobs.insert(
        "prt_pl102",
        {
            "template_id": template["id"],
            "stock_id": stock["metadata"]["id"],
            "printer_id": "conformance-printer",
            "calibration_id": profile["metadata"]["id"],
            "copies": 1,
        },
    )
    queue = execution.PrintQueue(
        print_jobs,
        templates,
        stocks,
        calibrations,
        database.assets(),
        submit=lambda *args, **kwargs: None,
    )
    if not queue.run_once():
        return False, "the print queue did not run the submitted job"
    stored_job = print_jobs.get(job.id)
    if stored_job is None or stored_job.status != "completed":
        return False, f"the print job ended {getattr(stored_job, 'status', None)!r}"
    after = {
        "template": templates.get(template["id"]).document,
        "stock": stocks.get(stock["metadata"]["id"]).document,
        "calibration": calibrations.get(profile["metadata"]["id"]).document,
    }

    changed = [name for name in before if before[name] != after[name]]
    if changed:
        return False, f"the print job modified stored {', '.join(changed)} document(s)"
    return True, "a calibrated print job completed and all three stored documents stayed byte-equal"


def shape_clipping_follows_stock() -> tuple[bool, str]:
    """PL-103: a round label is clipped to its circle, not its bounding box."""

    stock = yaml.safe_load(ROUND_STOCK.read_text(encoding="utf-8"))
    translated = jobs.translate(stock)
    if "shape" in translated["stock"] or "corner_radius" in translated["stock"]:
        return False, "the StockSpec translation carried a shape field into RenderSpec"
    clips = renderer.clip.stock_clips(stock)
    if len(clips) != stock["grid"]["rows"] * stock["grid"]["columns"]:
        return False, f"expected {stock['grid']['rows'] * stock['grid']['columns']} clips, got {len(clips)}"
    for clip in clips:
        box = clip.boundary
        corners = (
            (box.x + 0.5, box.y + 0.5),
            (box.right - 0.5, box.y + 0.5),
            (box.x + 0.5, box.bottom - 0.5),
            (box.right - 0.5, box.bottom - 0.5),
        )
        if any(clip.contains(point) for point in corners):
            return False, f"a corner probe inside the bounding box of {box} was not clipped"
        inside = (
            (box.x + box.width / 2.0, box.y + box.height / 2.0),
            (box.x + box.width / 2.0, box.y + 0.5),
            (box.x + box.width / 2.0, box.bottom - 0.5),
            (box.x + 0.5, box.y + box.height / 2.0),
            (box.right - 0.5, box.y + box.height / 2.0),
        )
        if not all(clip.contains(point) for point in inside):
            return False, f"an inside probe of round label {box} was clipped away"
    return True, f"{len(clips)} round labels clip their four corners and keep their centre and edge midpoints"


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
    sample_set: dict[str, Any], label: str
) -> tuple[dict[str, float], str | None]:
    expected = _medians(sample_set)
    problem = _copied_problem(sample_set["median"], expected, f"{label} median")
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

    medians, problem = _check_medians(record["registration"], "registration")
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

    medians, problem = _check_medians(record["registration"], "registration")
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

    medians, problem = _check_medians(record["registration"], "registration")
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

    before, problem = _check_medians(record["calibration"]["before"], "calibration before")
    if problem:
        return False, problem
    after, problem = _check_medians(record["calibration"]["after"], "calibration after")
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
        return False, f"after calibration median offset ({x:.3f}, {y:.3f}) mm exceeds the 0.5 mm limit"
    return True, (
        f"before ({before['x_offset_mm']:.3f}, {before['y_offset_mm']:.3f}) mm, "
        f"after ({x:.3f}, {y:.3f}) mm within the 0.5 mm limit"
    )


CHECKS = {
    "pipeline_order": pipeline_order,
    "stored_documents_unchanged": stored_documents_unchanged,
    "shape_clipping_follows_stock": shape_clipping_follows_stock,
    "ph_registration": ph_registration,
    "ph_scale": ph_scale,
    "ph_skew": ph_skew,
    "ph_feed_spread": ph_feed_spread,
    "ph_calibration_residual": ph_calibration_residual,
}
