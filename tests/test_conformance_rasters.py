"""Tests for the raster comparison the cross-format case rests on (`RO-114`)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import renderer_cases  # noqa: E402

WHITE = b"\xff\xff\xff"
BLACK = b"\x00\x00\x00"


def raster(rows: bytes, width: int = 2, height: int = 1) -> tuple[int, int, bytes]:
    return width, height, rows


def test_identical_rasters_differ_nowhere() -> None:
    rows = WHITE + BLACK
    assert renderer_cases.raster_difference(raster(rows), raster(rows)) == ("", 0)


def test_one_changed_channel_is_reported_at_its_pixel() -> None:
    left = raster(WHITE + BLACK)
    right = raster(WHITE + b"\x01\x00\x00")
    problem, differing = renderer_cases.raster_difference(left, right)
    assert differing == 1
    assert "(1, 0)" in problem
    assert "(0, 0, 0)" in problem and "(1, 0, 0)" in problem


def test_rasters_of_different_sizes_are_reported_rather_than_compared() -> None:
    problem, differing = renderer_cases.raster_difference(
        raster(WHITE * 2), raster(WHITE * 2, width=1, height=2)
    )
    assert differing == 0
    assert "2x1" in problem and "1x2" in problem


def test_every_differing_pixel_is_counted() -> None:
    rows = WHITE + BLACK
    problem, differing = renderer_cases.raster_difference(
        raster(rows), raster(b"\x00\x00\x01" + b"\xff\xff\xfe")
    )
    assert differing == 2
    assert "(0, 0)" in problem
