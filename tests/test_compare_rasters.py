"""Tests for scripts/compare_cross_format_rasters.py, the cross-platform gate."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compare_cross_format_rasters as comparator  # noqa: E402

WHITE = b"\xff\xff\xff"
BLACK = b"\x00\x00\x00"


def raster(rows: bytes, width: int = 2, height: int = 1) -> tuple[int, int, bytes]:
    return width, height, rows


def test_identical_rasters_agree() -> None:
    rows = WHITE + BLACK
    assert comparator.compare_samples(raster(rows), raster(rows)) == ("", 0, 0)


def test_a_difference_inside_the_budget_agrees() -> None:
    problem, differing, largest = comparator.compare_samples(
        raster(WHITE + WHITE), raster(WHITE + b"\xfe\xff\xff")
    )
    assert problem == ""
    assert differing == 1 and largest == 1


def test_a_channel_over_the_tolerance_is_reported() -> None:
    problem, differing, largest = comparator.compare_samples(
        raster(WHITE + BLACK), raster(WHITE + b"\x00\x00\x20")
    )
    assert "pixel (1, 0)" in problem
    assert differing == 1 and largest == 32


def test_more_pixels_than_the_budget_is_reported() -> None:
    problem, differing, _ = comparator.compare_samples(
        raster(WHITE + BLACK),
        raster(b"\xff\xfd\xff" + b"\x00\x02\x00"),
        pixel_budget=0,
    )
    assert "(0, 0)" in problem
    assert differing == 2


def test_a_skipped_picture_box_is_not_compared() -> None:
    left = raster(WHITE + WHITE + WHITE + WHITE, width=4)
    right = raster(WHITE + BLACK + BLACK + WHITE, width=4)
    problem, differing, _ = comparator.compare_samples(left, right, skip=((1, 0, 3, 1),))
    assert problem == "" and differing == 0


def test_a_difference_outside_the_skipped_box_is_still_reported() -> None:
    left = raster(WHITE + WHITE + WHITE + WHITE, width=4)
    right = raster(BLACK + WHITE + WHITE + WHITE, width=4)
    problem, differing, largest = comparator.compare_samples(
        left, right, skip=((1, 0, 3, 1),)
    )
    assert "pixel (0, 0)" in problem
    assert differing == 1 and largest == 255


def test_rasters_of_different_sizes_are_reported() -> None:
    problem, differing, largest = comparator.compare_samples(
        raster(WHITE * 2), raster(WHITE * 2, width=1, height=2)
    )
    assert "2x1" in problem and "1x2" in problem
    assert differing == 0 and largest == 0


def details(data: bytes) -> dict:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def test_artifact_details_are_what_the_export_publishes() -> None:
    assert comparator.artifact_details(b"%PDF-1.0") == {
        "bytes": 8,
        "sha256": hashlib.sha256(b"%PDF-1.0").hexdigest(),
    }


def test_identical_artifacts_agree() -> None:
    manifest = {"pdf": details(b"pdf"), "postscript": details(b"postscript")}
    assert comparator.compare_artifacts(dict(manifest), dict(manifest)) == []


def test_a_different_artifact_digest_is_reported() -> None:
    left = {"pdf": details(b"pdf"), "postscript": details(b"postscript")}
    right = {"pdf": details(b"other"), "postscript": details(b"postscript")}

    problems = comparator.compare_artifacts(left, right)

    assert len(problems) == 1
    assert "the pdf artifacts differ" in problems[0]
    assert "3 bytes hashing to" in problems[0]


def test_a_different_artifact_size_is_reported() -> None:
    left = {"pdf": {"bytes": 3, "sha256": "aa"}, "postscript": details(b"postscript")}
    right = {"pdf": {"bytes": 9, "sha256": "aa"}, "postscript": details(b"postscript")}

    problems = comparator.compare_artifacts(left, right)

    assert len(problems) == 1
    assert "3 bytes hashing to" in problems[0] and "9 bytes hashing to" in problems[0]


def test_an_artifact_one_platform_lacks_is_reported() -> None:
    left = {"pdf": details(b"pdf")}
    right = {"pdf": details(b"pdf"), "postscript": details(b"postscript")}

    assert comparator.compare_artifacts(left, right) == [
        "the platforms do not both export the postscript artifact"
    ]
