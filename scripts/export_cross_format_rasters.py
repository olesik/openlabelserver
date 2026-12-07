#!/usr/bin/env python3
"""Export the rasters RO-114 compares, so CI can compare platforms.

`RO-114` rasterizes both artifacts of one mixed document with one interpreter,
which shows the two backends agree on the platform that ran. The suite cannot
see another platform's pixels, so each CI platform exports what it drew here —
the two PNGs, a digest of each one's unfiltered RGB samples, the artifacts'
digests and the interpreter that drew them — and a later job requires the two
directories to agree.

Usage:
    python3 scripts/export_cross_format_rasters.py OUTDIR
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import renderer_cases  # noqa: E402

from renderer import assets, output, renderspec  # noqa: E402
from renderer.plan import Image  # noqa: E402


def sample_digest(width: int, height: int, rows: bytes) -> str:
    """The SHA-256 of one raster's pixels, independent of its PNG encoding."""

    digest = hashlib.sha256(f"{width}x{height}:".encode("ascii"))
    digest.update(rows)
    return digest.hexdigest()


# A picture's resampled edge moves by a pixel or two between interpreter builds,
# so the boxes the cross-platform comparison leaves to the interpreter are
# padded by this many pixels.
PICTURE_PADDING = 2


def picture_boxes(document: dict[str, Any]) -> list[dict]:
    """The picture boxes the interpreter decodes and resamples for itself.

    Byte-identical artifacts rasterized by the Linux and Windows Ghostscript
    builds painted 68,940 differing pixels inside a JPEG and a handful at an
    indexed PNG's edge, while the barcode, QR code and SVG were pixel-identical:
    a picture's decoded and resampled pixels are the interpreter's, not the
    renderer's. The cross-platform comparison compares these boxes by ink and
    every pixel outside them by value.
    """

    scale = renderer_cases.CROSS_FORMAT_DPI / 25.4
    boxes: list[dict] = []
    for page in output.display_pages(document):
        for body in page.bodies:
            for op in body.ops:
                if not isinstance(op, Image):
                    continue
                x, y = op.matrix.apply((0.0, 0.0))
                pixels = {
                    "left": max(0, int(x * scale) - PICTURE_PADDING),
                    "top": max(0, int(y * scale) - PICTURE_PADDING),
                    "right": int((x + op.width) * scale) + PICTURE_PADDING,
                    "bottom": int((y + op.height) * scale) + PICTURE_PADDING,
                }
                boxes.append(
                    {
                        "kind": op.picture.kind,
                        "millimetres": [x, y, x + op.width, y + op.height],
                        "pixels": pixels,
                    }
                )
    return boxes


def ghostscript_version(executable: str) -> str:
    result = subprocess.run(
        [executable, "--version"], capture_output=True, text=True, timeout=60
    )
    version = result.stdout.strip().splitlines()
    return version[0] if result.returncode == 0 and version else "unknown"


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("usage: export_cross_format_rasters.py OUTDIR", file=sys.stderr)
        return 2
    destination = Path(arguments[0])
    destination.mkdir(parents=True, exist_ok=True)

    executable = renderer_cases._ghostscript()
    if executable is None:
        print(
            "no Ghostscript: install it or point OPENLABEL_GS at the executable",
            file=sys.stderr,
        )
        return 1

    accepted = renderspec.parse(renderer_cases._cross_format_document())
    manifest: dict = {
        "requirement": "RO-114",
        "platform": {"os": platform.system(), "arch": platform.machine()},
        "ghostscript": ghostscript_version(executable),
        "pixels": {},
        "artifacts": {},
        "pictures": picture_boxes(accepted),
    }
    for name, extension in (("pdf", "pdf"), ("postscript", "ps")):
        artifact = output.artifact(accepted, format=name)
        picture, problem = renderer_cases._cross_format_raster(
            executable, artifact, extension, destination
        )
        if picture is None:
            print(problem, file=sys.stderr)
            return 1
        rows = assets.samples(picture)
        manifest["pixels"][name] = sample_digest(picture.width, picture.height, rows)
        manifest["artifacts"][name] = {
            "bytes": len(artifact),
            "sha256": hashlib.sha256(artifact).hexdigest(),
        }
        manifest.setdefault("page", {"width": picture.width, "height": picture.height})

    path = destination / "digests.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"{manifest['platform']['os']} {manifest['platform']['arch']} with Ghostscript "
        f"{manifest['ghostscript']}: pdf raster {manifest['pixels']['pdf'][:16]}..., "
        f"postscript raster {manifest['pixels']['postscript'][:16]}..."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
