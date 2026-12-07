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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import renderer_cases  # noqa: E402

from renderer import assets, output, renderspec  # noqa: E402


def sample_digest(width: int, height: int, rows: bytes) -> str:
    """The SHA-256 of one raster's pixels, independent of its PNG encoding."""

    digest = hashlib.sha256(f"{width}x{height}:".encode("ascii"))
    digest.update(rows)
    return digest.hexdigest()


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
