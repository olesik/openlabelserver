#!/usr/bin/env python3
"""Require two platforms' RO-114 rasters and artifacts to agree.

Each platform's `export_cross_format_rasters.py` writes the two artifacts, the
two rasters, their pixel digests and the boxes of the DCT pictures it drew. This
reads that export back, recomputes each digest and requires it to describe the
file it names, then compares the platforms:

* every pixel outside a DCT picture's box must agree, allowing only the few
  pixels two interpreter builds may round differently (`CHANNEL_TOLERANCE`,
  `PIXEL_BUDGET`);
* each picture's declared box must carry ink on both platforms, within
  `PICTURE_INK_TOLERANCE` of each other. A JPEG's decoded pixels are the
  interpreter's, not the renderer's: byte-identical artifacts rasterized by the
  Linux and Windows builds of the same Ghostscript painted 68,940 differing
  pixels inside the JPEG alone, while the barcode, QR code, indexed PNG and SVG
  were pixel-identical;
* the two artifacts must be byte-identical, which is what the pixel comparison
  rests on: the manifests already publish each artifact's byte count and
  SHA-256, so the platforms must publish the same ones, and the artifact beside
  each manifest must hash to the digest that manifest publishes.

Usage:
    python3 scripts/compare_cross_format_rasters.py RASTERS_A RASTERS_B
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

import export_cross_format_rasters as exporter  # noqa: E402

from renderer import assets  # noqa: E402

CHANNEL_TOLERANCE = 8
PIXEL_BUDGET = 0.0001
PICTURE_INK_TOLERANCE = 0.02

RASTERS = (("pdf", "page-pdf.png"), ("postscript", "page-ps.png"))
ARTIFACTS = (("pdf", "page.pdf"), ("postscript", "page.ps"))
INSIDE = b"\xff\xff\xff"


@dataclass(frozen=True)
class Export:
    """One platform's manifest and the digests recomputed from its files."""

    manifest: dict
    rasters: dict[str, tuple[int, int, bytes]]
    pixels: dict[str, str]
    artifacts: dict[str, dict]


def compare_samples(
    left: tuple[int, int, bytes],
    right: tuple[int, int, bytes],
    channel_tolerance: int = CHANNEL_TOLERANCE,
    pixel_budget: float = PIXEL_BUDGET,
    skip: tuple[tuple[int, int, int, int], ...] = (),
) -> tuple[str, int, int]:
    """`(problem, differing pixels, largest channel difference)` for two rasters.

    The problem is empty when the two agree outside `skip`, a tuple of
    `(left, top, right, bottom)` pixel rectangles whose contents belong to the
    interpreter. A raster is `(width, height, rows)` of packed RGB, the layout
    `assets.samples` returns.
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
        if not any(top <= y < bottom for _, top, _, bottom in skip):
            left_row = left_rows[start:end]
            right_row = right_rows[start:end]
            if left_row == right_row:
                continue
        for x in range(left_width):
            if any(
                left <= x < right and top <= y < bottom
                for left, top, right, bottom in skip
            ):
                continue
            index = start + x * 3
            painted = left_rows[index : index + 3]
            other = right_rows[index : index + 3]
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


def ink_in(
    rows: bytes, width: int, box: tuple[int, int, int, int]
) -> int:
    """How many pixels inside one pixel rectangle are not white."""

    left, top, right, bottom = box
    painted = 0
    for y in range(top, bottom):
        for x in range(left, right):
            index = (y * width + x) * 3
            if rows[index : index + 3] != INSIDE:
                painted += 1
    return painted


def artifact_details(data: bytes) -> dict:
    """One artifact as the export's manifest describes it."""

    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def compare_artifacts(left: dict, right: dict) -> list[str]:
    """The problems with two platforms' artifacts; empty when each pair matches.

    Both sides are `artifact_details` maps keyed by the `ARTIFACTS` names. Equal
    SHA-256 values are the byte identity `DT-102` claims, and the pixel
    comparison below is only meaningful for two artifacts of the same document.
    """

    problems: list[str] = []
    for name, _ in ARTIFACTS:
        ours = left.get(name)
        theirs = right.get(name)
        if ours is None or theirs is None:
            problems.append(f"the platforms do not both export the {name} artifact")
            continue
        same_sha = ours.get("sha256") == theirs.get("sha256")
        same_size = ours.get("bytes") == theirs.get("bytes")
        if same_sha and same_size:
            continue
        problems.append(
            f"the {name} artifacts differ: {ours.get('bytes')} bytes hashing to "
            f"{str(ours.get('sha256'))[:16]}... and {theirs.get('bytes')} bytes hashing to "
            f"{str(theirs.get('sha256'))[:16]}..."
        )
    return problems


def load(directory: Path) -> Export:
    """One platform's manifest, rasters and the digests recomputed from its files."""

    manifest = json.loads((directory / "digests.json").read_text(encoding="utf-8"))
    rasters: dict[str, tuple[int, int, bytes]] = {}
    pixels: dict[str, str] = {}
    for name, filename in RASTERS:
        picture = assets.picture(str(directory / filename))
        rows = assets.samples(picture)
        rasters[name] = (picture.width, picture.height, rows)
        pixels[name] = exporter.sample_digest(picture.width, picture.height, rows)
    artifacts = {
        name: artifact_details((directory / filename).read_bytes())
        for name, filename in ARTIFACTS
    }
    return Export(manifest, rasters, pixels, artifacts)


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 2:
        print("usage: compare_cross_format_rasters.py LEFT RIGHT", file=sys.stderr)
        return 2
    left_directory, right_directory = (Path(argument) for argument in arguments)
    try:
        left = load(left_directory)
        right = load(right_directory)
    except (OSError, KeyError, ValueError, assets.AssetError) as exc:
        print(f"cannot read the export: {exc}", file=sys.stderr)
        return 1

    # Two interpreter builds decode a JPEG's chroma and resample a picture
    # differently, so the comparison is only meaningful between the same build.
    versions = (left.manifest.get("ghostscript"), right.manifest.get("ghostscript"))
    if versions[0] != versions[1]:
        print(
            f"the platforms run different interpreters ({versions[0]} and {versions[1]}); "
            "pin the same Ghostscript build on both before comparing their rasters",
            file=sys.stderr,
        )
        return 1

    pictures = left.manifest.get("pictures") or ()
    if pictures != (right.manifest.get("pictures") or ()):
        print("the platforms exported rasters of different documents", file=sys.stderr)
        return 1

    # The artifacts first: each export must hash to the digest its own manifest
    # publishes, and the two platforms must have written the same bytes, because
    # that is the property the picture allowance leaves as the only difference.
    failures = 0
    for side, export in ((left_directory.name, left), (right_directory.name, right)):
        published = export.manifest.get("artifacts") or {}
        for name, _ in ARTIFACTS:
            expected = str((published.get(name) or {}).get("sha256"))[:16]
            observed = export.artifacts[name]["sha256"][:16]
            if observed != expected:
                print(
                    f"{side} {name} artifact hashes to {observed}... and its manifest "
                    f"publishes {expected}...",
                    file=sys.stderr,
                )
                failures += 1
    for problem in compare_artifacts(left.artifacts, right.artifacts):
        print(problem, file=sys.stderr)
        failures += 1
    if failures:
        return 1

    failures = 0
    skip = tuple(
        (
            picture["pixels"]["left"],
            picture["pixels"]["top"],
            picture["pixels"]["right"],
            picture["pixels"]["bottom"],
        )
        for picture in pictures
    )

    summary: list[str] = []
    for name, _ in RASTERS:
        raster_failures = 0
        for side, export in ((left_directory.name, left), (right_directory.name, right)):
            if export.pixels[name] != export.manifest["pixels"][name]:
                print(
                    f"{side} {name} raster hashes to {export.pixels[name][:16]}... and its "
                    f"manifest publishes {export.manifest['pixels'][name][:16]}...",
                    file=sys.stderr,
                )
                failures += 1
                raster_failures += 1
        width, _, left_rows = left.rasters[name]
        _, _, right_rows = right.rasters[name]
        problem, differing, largest = compare_samples(
            left.rasters[name], right.rasters[name], skip=skip
        )
        if problem:
            print(f"{name} raster: {problem}", file=sys.stderr)
            failures += 1
            continue
        painted: list[str] = []
        for picture in pictures:
            box = (
                picture["pixels"]["left"],
                picture["pixels"]["top"],
                picture["pixels"]["right"],
                picture["pixels"]["bottom"],
            )
            left_ink = ink_in(left_rows, width, box)
            right_ink = ink_in(right_rows, width, box)
            if not left_ink or not right_ink:
                print(
                    f"{name} raster: the picture at {picture['millimetres']} paints "
                    f"{left_ink} and {right_ink} pixels",
                    file=sys.stderr,
                )
                failures += 1
                raster_failures += 1
                continue
            if abs(left_ink - right_ink) > PICTURE_INK_TOLERANCE * max(left_ink, right_ink):
                print(
                    f"{name} raster: the picture at {picture['millimetres']} paints "
                    f"{left_ink} and {right_ink} pixels, more than "
                    f"{PICTURE_INK_TOLERANCE:.0%} apart",
                    file=sys.stderr,
                )
                failures += 1
                raster_failures += 1
                continue
            painted.append(f"{left_ink}/{right_ink} px")
        if not raster_failures:
            extra = (
                f"outside {len(skip)} picture box(es)" if skip else "on the whole page"
            )
            detail = (
                f"{name} raster agrees {extra}"
                if differing == 0
                else f"{name} raster agrees {extra} within {differing} pixel(s)"
            )
            if painted:
                detail += f", pictures painted {', '.join(painted)}"
            summary.append(detail)
    if failures:
        return 1
    print(
        f"{left_directory.name} and {right_directory.name} agree: the pdf and "
        "postscript artifacts are byte-identical, " + ", ".join(summary)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
