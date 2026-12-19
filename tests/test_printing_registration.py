"""Tests for the published PH registration fixture (ConformanceSpec Section 13.2)."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import validation  # noqa: E402
from renderer import output, renderspec  # noqa: E402
from renderer.plan import Stroke  # noqa: E402

FIXTURE = ROOT / "specs" / "conformance" / "examples" / "registration_fixture.json"


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _objects(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        obj["id"]: obj
        for layer in document["layers"]
        for obj in layer["objects"]
    }


def test_the_registration_fixture_validates_as_a_renderspec() -> None:
    document = _fixture()

    assert validation.errors_for(document, "renderspec") == []
    assert renderspec.parse(document) == document


def test_the_registration_fixture_has_a_100_mm_crosshair_and_full_label_border() -> None:
    document = _fixture()
    page = document["page"]
    objects = _objects(document)

    border = objects["label_border"]
    assert border["type"] == "rect"
    assert border["fill_color"] == "none"
    assert border["stroke_color"] == "#000000"
    assert border["stroke_width"] == 0.2
    inset = border["stroke_width"] / 2.0
    assert (border["x"], border["y"]) == (inset, inset)
    assert border["width"] == page["width"] - border["stroke_width"]
    assert border["height"] == page["height"] - border["stroke_width"]
    assert (border["x"] - inset, border["y"] - inset) == (0.0, 0.0)
    assert border["x"] + border["width"] + inset == pytest.approx(page["width"])
    assert border["y"] + border["height"] + inset == pytest.approx(page["height"])

    centre = (page["width"] / 2.0, page["height"] / 2.0)
    horizontal = objects["crosshair_horizontal"]
    vertical = objects["crosshair_vertical"]
    for line in (horizontal, vertical):
        assert line["type"] == "line"
        assert line["stroke_color"] == "#000000"
        assert line["stroke_width"] == 0.2
        assert math.hypot(line["x2"], line["y2"]) == pytest.approx(100.0)

    assert (horizontal["x"], horizontal["y"]) == (0.0, centre[1])
    assert (horizontal["x"] + horizontal["x2"], horizontal["y"] + horizontal["y2"]) == (
        page["width"],
        centre[1],
    )
    assert (vertical["x"], vertical["y"]) == (centre[0], centre[1] - 50.0)
    assert (vertical["x"] + vertical["x2"], vertical["y"] + vertical["y2"]) == (
        centre[0],
        centre[1] + 50.0,
    )


def test_the_registration_fixture_renders_to_pdf_and_postscript() -> None:
    document = renderspec.load(FIXTURE)

    (page,) = output.display_pages(document)
    (body,) = page.bodies
    strokes = [op for op in body.ops if isinstance(op, Stroke)]
    assert len(strokes) == 3
    assert [op.width for op in strokes] == [0.2, 0.2, 0.2]
    assert all(op.colour.space == "grayscale" for op in strokes)

    pdf = output.artifact(document, format="pdf")
    assert pdf.startswith(b"%PDF-1.4")
    media = re.search(rb"/MediaBox \[0 0 ([0-9.]+) ([0-9.]+)\]", pdf)
    assert media is not None
    width = float(media.group(1)) * 25.4 / 72.0
    height = float(media.group(2)) * 25.4 / 72.0
    assert width == pytest.approx(100.0, abs=0.01)
    assert height == pytest.approx(150.0, abs=0.01)

    program = output.artifact(document, format="postscript")
    assert program.startswith(b"%!PS-Adobe-3.0")
    bounding = re.search(rb"%%BoundingBox: 0 0 (\d+) (\d+)", program)
    assert bounding is not None
    assert (int(bounding.group(1)), int(bounding.group(2))) == (
        math.ceil(100.0 * 72.0 / 25.4),
        math.ceil(150.0 * 72.0 / 25.4),
    )

    assert output.artifact(document, format="pdf") == pdf
    assert output.artifact(document, format="postscript") == program
