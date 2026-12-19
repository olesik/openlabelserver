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
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import measurement_cases  # noqa: E402

import renderer.clip  # noqa: E402
import renderer.layout  # noqa: E402
import renderer.output  # noqa: E402
import renderer.pdf  # noqa: E402
import renderer.renderspec  # noqa: E402
from backend import execution, jobs, storage  # noqa: E402
from printing import calibration  # noqa: E402

CONFORMANCE = measurement_cases.CONFORMANCE
NO_PRINTER_REASON = measurement_cases.NO_PRINTER_REASON
RECORD_SCHEMA = measurement_cases.RECORD_SCHEMA
RECORD_VARIABLE = measurement_cases.RECORD_VARIABLE
REGISTRATION_FIXTURE = measurement_cases.REGISTRATION_FIXTURE
TOLERANCE = measurement_cases.TOLERANCE
FIXTURES = ROOT / "tests" / "conformance" / "fixtures"
RENDER_FIXTURE = FIXTURES / "renderspec" / "valid" / "minimal_valid.json"
STOCK_FIXTURE = FIXTURES / "stockspec" / "valid" / "generic_3x7.json"
CALIBRATION_FIXTURE = FIXTURES / "calibrationspec" / "valid" / "profile.json"
ROUND_STOCK = ROOT / "specs" / "stockspec" / "examples" / "round_2inch.yaml"

ph_calibration_residual = measurement_cases.ph_calibration_residual
ph_feed_spread = measurement_cases.ph_feed_spread
ph_registration = measurement_cases.ph_registration
ph_scale = measurement_cases.ph_scale
ph_skew = measurement_cases.ph_skew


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
        jobs.effective = traced("resolve", jobs.effective)
        renderer.renderspec.parse = traced("validate", renderer.renderspec.parse)
        renderer.layout.document_frames = traced("layout", renderer.layout.document_frames)
        renderer.output._transformed = traced("calibration", renderer.output._transformed)
        renderer.pdf.write = traced("emit", renderer.pdf.write)
        effective = jobs.effective(document, stock)
        transform = calibration.matrix(profile["transform"])
        artifact = renderer.output.artifact(effective, format="pdf", transform=transform)
    finally:
        for module, attribute, original in saved:
            setattr(module, attribute, original)

    stages = ("resolve", "validate", "layout", "calibration", "emit")
    positions = [trace.index(stage) if stage in trace else -1 for stage in stages]
    if any(position < 0 for position in positions):
        missing = [
            stage
            for stage, position in zip(stages, positions, strict=True)
            if position < 0
        ]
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
        expected = stock["grid"]["rows"] * stock["grid"]["columns"]
        return False, f"expected {expected} clips, got {len(clips)}"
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
    return True, (
        f"{len(clips)} round labels clip their four corners and keep their centre and "
        "edge midpoints"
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
