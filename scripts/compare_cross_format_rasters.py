#!/usr/bin/env python3
"""Require two platforms' RO-114 rasters to agree.

Each platform's `export_cross_format_rasters.py` writes the two rasters and
`digests.json`. This reads the rasters back, recomputes their pixel digests and
requires each to describe the file it names, then compares the platforms: the
digests must match, and when they do not, the pixels themselves must differ in no
more than `PIXEL_BUDGET` of the page and no channel by more than
`CHANNEL_TOLERANCE`. The digest is a claim about the PNG the same job uploaded,
so it is checked rather than trusted; the budget exists because the two CI
platforms run different Ghostscript builds, while a backend that moved a bar, a
module or a picture row differs in thousands of pixels, not tens.

Usage:
    python3 scripts/compare_cross_format_rasters.py RASTERS_A RASTERS_B
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import export_cross_format_rasters as exporter  # noqa: E402

from renderer import assets  # noqa: E402

CHANNEL_TOLERANCE = 8
PIXEL_BUDGET = 0.0001

RASTERS = (("pdf", "page-pdf.png"), ("postscript", "page-ps.png"))


def compare_samples(
    left: tuple[int, int, bytes],
    right: tuple[int, int, bytes],
    channel_tolerance: int = CHANNEL_TOLERANCE,
    pixel_budget: float = PIXEL_BUDGET,
) -> tuple[str, int, int]:
    """`(problem, differing pixels, largest channel difference)` for two rasters.

    The problem is empty when the two agree: identical pixels, or differences
    inside the budget. A raster is `(width, height, rows)` of packed RGB, the
    layout `assets.samples` returns.
    """

    left_width, left_height, left_rows = left
    right_width, right_height, right_rows = right
    if (left_width, left_height) != (right_width, right_height):
        return (
            f"the rasters are {left_width}x{left_height} and {right_width}x{right_height}"
        ), 0, 0
    stride = left_width * 3
    differing = 0
    largest = 0
    first = ""
    for y in range(left_height):
        start, end = y * stride, (y + 1) * stride
        left_row = left_rows[start:end]
        right_row = right_rows[start:end]
        if left_row == right_row:
            continue
        for x in range(left_width):
            index = x * 3
            painted = left_row[index : index + 3]
            other = right_row[index : index + 3]
            if painted == other:
                continue
            channel = max(abs(a - b) for a, b in zip(painted, other, strict=True))
            differing += 1
            largest = max(largest, channel)
            if not first:
                first = (
                    f"pixel ({x}, {y}) is {tuple(painted)} on one platform and "
                    f"{tuple(other)} on the other"
                )
    if differing == 0:
        return "", 0, 0
    allowed = max(1, int(left_width * left_height * pixel_budget))
    if differing > allowed or largest > channel_tolerance:
        return (
            f"{differing} pixel(s) differ, more than the {allowed} allowed, or a channel "
            f"differs by {largest}, more than the {channel_tolerance} allowed: {first}"
        ), differing, largest
    return "", differing, largest


def load(directory: Path) -> tuple[dict, dict[str, tuple[int, int, bytes]], dict[str, str]]:
    """One platform's manifest, rasters and the digests recomputed from them."""

    manifest = json.loads((directory / "digests.json").read_text(encoding="utf-8"))
    rasters: dict[str, tuple[int, int, bytes]] = {}
    digests: dict[str, str] = {}
    for name, filename in RASTERS:
        picture = assets.picture(str(directory / filename))
        rows = assets.samples(picture)
        rasters[name] = (picture.width, picture.height, rows)
        digests[name] = exporter.sample_digest(picture.width, picture.height, rows)
    return manifest, rasters, digests


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 2:
        print("usage: compare_cross_format_rasters.py LEFT RIGHT", file=sys.stderr)
        return 2
    left_directory, right_directory = (Path(argument) for argument in arguments)
    try:
        left_manifest, left_rasters, left_digests = load(left_directory)
        right_manifest, right_rasters, right_digests = load(right_directory)
    except (OSError, KeyError, ValueError, assets.AssetError) as exc:
        print(f"cannot read the rasters: {exc}", file=sys.stderr)
        return 1

    # Two interpreter builds decode a JPEG's chroma and resample a picture
    # differently, so the comparison is only meaningful between the same build.
    versions = (left_manifest.get("ghostscript"), right_manifest.get("ghostscript"))
    if versions[0] != versions[1]:
        print(
            f"the platforms run different interpreters ({versions[0]} and {versions[1]}); "
            "pin the same Ghostscript build on both before comparing their rasters",
            file=sys.stderr,
        )
        return 1

    failures = 0
    summary: list[str] = []
    for name, _ in RASTERS:
        for side, manifest, digests in (
            (left_directory.name, left_manifest, left_digests),
            (right_directory.name, right_manifest, right_digests),
        ):
            if digests[name] != manifest["pixels"][name]:
                print(
                    f"{side} {name} raster hashes to {digests[name][:16]}... and its "
                    f"manifest publishes {manifest['pixels'][name][:16]}...",
                    file=sys.stderr,
                )
                failures += 1
        if left_digests[name] == right_digests[name]:
            summary.append(f"{name} raster {left_digests[name][:16]}... on both platforms")
            continue
        problem, differing, largest = compare_samples(
            left_rasters[name], right_rasters[name]
        )
        if problem:
            print(f"{name} raster: {problem}", file=sys.stderr)
            failures += 1
        else:
            summary.append(
                f"{name} raster differs in {differing} pixel(s) within the {largest}-channel "
                "tolerance of two interpreter builds"
            )
    if failures:
        return 1
    print(f"{left_directory.name} and {right_directory.name} agree: " + ", ".join(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
