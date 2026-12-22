"""Domain document validation for the `/v1` API (API Spec §5.3 and §8.3 to §8.5).

The rules are the published schemas — the same documents the renderer, the printing
engine and the conformance suite validate fixtures against — so the API cannot grow a
second, narrower definition of a RenderSpec, a StockSpec or a CalibrationSpec.
`format` is an annotation here as it is there: neither validator asserts date-time
spellings. StockSpec §6 also adds geometry inequalities a JSON Schema cannot express;
those are checked with the conformance requirement IDs as the §5.3 `code`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

import jsonschema

# The repository root, and `/app` in the image, where the build copies the schemas.
SCHEMAS = Path(__file__).resolve().parents[1] / "specs"


@cache
def _schema(name: str) -> dict[str, Any]:
    """The published `name` schema, read once per process."""

    return json.loads((SCHEMAS / name / "schema.json").read_text(encoding="utf-8"))


@cache
def _validator(name: str) -> jsonschema.protocols.Validator:
    """The published `name` schema's own validator."""

    schema = _schema(name)
    return jsonschema.validators.validator_for(schema)(schema)


def document_name(name: str) -> str:
    """The document name the `name` schema gives itself: `RenderSpec`, `StockSpec`, …

    It comes from the published schema rather than from the caller, so a `422` detail
    cannot name a document the schema does not call that.
    """

    return _schema(name)["title"]


def _field(path: Iterable[Any]) -> str:
    """Render a schema path as the dotted path API §5.3 shows: `layers[0].objects[1].width`."""

    text = ""
    for part in path:
        text += f"[{part}]" if isinstance(part, int) else (f".{part}" if text else str(part))
    return text


def _finite(value: Any) -> float | None:
    """`value` as a finite float, or None for a missing or non-numeric value."""

    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _stock_geometry_errors(document: Any) -> list[dict[str, str]]:
    """The StockSpec §6 geometry rules that the JSON Schema cannot express.

    The codes are the conformance requirement IDs — `SS-105` for pitch at least the
    label size, `SS-106` grid enclosure, `SS-107` outer margin consistency, `SS-109`
    corner radius limit and `SS-110` printable area bounds — so the API and the
    conformance suite name each rule the same way.
    """

    if not isinstance(document, dict):
        return []
    page = document.get("page")
    label = document.get("label")
    grid = document.get("grid")
    margins = document.get("margins")
    pitch = document.get("pitch")
    if not all(isinstance(section, dict) for section in (page, label, grid, margins, pitch)):
        return []
    page_w = _finite(page.get("width"))
    page_h = _finite(page.get("height"))
    label_w = _finite(label.get("width"))
    label_h = _finite(label.get("height"))
    columns = _finite(grid.get("columns"))
    rows = _finite(grid.get("rows"))
    left = _finite(margins.get("left"))
    top = _finite(margins.get("top"))
    pitch_h = _finite(pitch.get("horizontal"))
    pitch_v = _finite(pitch.get("vertical"))
    if any(
        value is None
        for value in (page_w, page_h, label_w, label_h, columns, rows, left, top, pitch_h, pitch_v)
    ):
        return []
    assert page_w is not None and page_h is not None
    assert label_w is not None and label_h is not None
    assert columns is not None and rows is not None and left is not None and top is not None
    assert pitch_h is not None and pitch_v is not None

    errors: list[dict[str, str]] = []

    def add(field: str, code: str, message: str) -> None:
        errors.append({"field": field, "code": code, "message": message})

    # §6.3 (SS-105): adjacent labels do not overlap.
    if pitch_h < label_w:
        add("pitch.horizontal", "SS-105", f"{pitch_h} is smaller than label.width {label_w}")
    if pitch_v < label_h:
        add("pitch.vertical", "SS-105", f"{pitch_v} is smaller than label.height {label_h}")

    # §6.4 (SS-106): every label stays inside the page.
    right_edge = left + (columns - 1) * pitch_h + label_w
    bottom_edge = top + (rows - 1) * pitch_v + label_h
    if right_edge > page_w + 1e-9:
        add("grid.columns", "SS-106", f"grid right edge {right_edge} exceeds page.width {page_w}")
    if bottom_edge > page_h + 1e-9:
        add("grid.rows", "SS-106", f"grid bottom edge {bottom_edge} exceeds page.height {page_h}")

    # §6.5 (SS-107): explicit outer margins match the remaining sheet space
    # within ±0.1 mm.
    remaining_width = page_w - right_edge
    remaining_height = page_h - bottom_edge
    right = _finite(margins.get("right"))
    bottom = _finite(margins.get("bottom"))
    if right is not None and abs(right - remaining_width) > 0.1 + 1e-9:
        add(
            "margins.right",
            "SS-107",
            f"{right} mm does not match the remaining width {remaining_width:.3f} mm",
        )
    if bottom is not None and abs(bottom - remaining_height) > 0.1 + 1e-9:
        add(
            "margins.bottom",
            "SS-107",
            f"{bottom} mm does not match the remaining height {remaining_height:.3f} mm",
        )

    # §6.6 (SS-109): a rounded rectangle's radius does not pass half its smaller side.
    if "corner_radius" in label and label.get("shape") == "rounded-rectangle":
        radius = _finite(label.get("corner_radius"))
        if radius is not None and radius > min(label_w, label_h) / 2.0 + 1e-9:
            add("label.corner_radius", "SS-109", f"{radius} mm exceeds half the smaller label side")

    # §6.7 (SS-110): the printable inset stays inside the label.
    printable = document.get("printable_area")
    if isinstance(printable, dict) and printable:
        inset_left = _finite(printable.get("left", 0.0))
        inset_top = _finite(printable.get("top", 0.0))
        inset_right = _finite(printable.get("right", 0.0))
        inset_bottom = _finite(printable.get("bottom", 0.0))
        if None not in (inset_left, inset_right) and inset_left + inset_right >= label_w:
            add("printable_area", "SS-110", "horizontal inset is not smaller than label.width")
        if None not in (inset_top, inset_bottom) and inset_top + inset_bottom >= label_h:
            add("printable_area", "SS-110", "vertical inset is not smaller than label.height")
    return errors


def _non_finite_errors(value: Any, path: list[Any] | None = None) -> list[dict[str, str]]:
    """CN-101: geometric values must be finite, not NaN or infinity.

    Python's JSON decoder accepts the bare `NaN` and `Infinity` tokens that strict
    JSON forbids, and JSON Schema's numeric comparisons accept NaN, so the finite
    rule is checked before schema validation can report the document as valid.
    """

    path = [] if path is None else path
    if isinstance(value, dict):
        errors: list[dict[str, str]] = []
        for key, item in value.items():
            errors.extend(_non_finite_errors(item, [*path, key]))
        return errors
    if isinstance(value, list):
        errors = []
        for index, item in enumerate(value):
            errors.extend(_non_finite_errors(item, [*path, index]))
        return errors
    if isinstance(value, float) and not math.isfinite(value):
        return [
            {
                "field": _field(path),
                "code": "CN-101",
                "message": "value must be a finite number, not NaN or infinity",
            }
        ]
    return []


def errors_for(document: Any, schema: str = "renderspec") -> list[dict[str, str]]:
    """The `errors` entries API §5.3 requires for a document that fails `schema`."""

    found = _non_finite_errors(document)
    for error in _validator(schema).iter_errors(document):
        path = list(error.absolute_path)
        if error.validator == "required":
            # jsonschema reports one error per missing property and its path names the
            # object that lacks it; API §5.3 names the property instead, as in `page.height`.
            path.append(next(name for name in error.validator_value if name not in error.instance))
        found.append(
            {"field": _field(path), "code": error.validator or "", "message": error.message}
        )
    if not found and schema == "stockspec":
        found = _stock_geometry_errors(document)
    return found
