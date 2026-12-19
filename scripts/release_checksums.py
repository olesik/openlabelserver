#!/usr/bin/env python3
"""Write SHA256SUMS and release-manifest.json for a tagged release.

The Release workflow records the OCI digest of each pushed image and prepares
the source archive and OpenAPI contract as release assets. This script hashes
those assets, checks the image digests, and writes the checksum list and a
machine-readable manifest that names every tagged image and asset.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

SERVICES = ("backend", "frontend", "renderer", "printing")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
OUTPUT_NAMES = ("SHA256SUMS", "release-manifest.json")
CHUNK_SIZE = 1024 * 1024


class ReleaseChecksumError(ValueError):
    """A release checksum input the publish job must refuse."""


def sha256_file(path: Path) -> str:
    """The lowercase SHA-256 hex digest of one file."""

    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
                digest.update(chunk)
    except OSError as exc:
        raise ReleaseChecksumError(f"Cannot read {path}: {exc}") from exc
    return digest.hexdigest()


def read_image_digests(directory: Path) -> dict[str, str]:
    """Read the four service image digests recorded by the image jobs."""

    if not directory.is_dir():
        raise ReleaseChecksumError(f"Image digest directory {directory} does not exist.")
    digests: dict[str, str] = {}
    for path in sorted(directory.glob("*.digest")):
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ReleaseChecksumError(f"Cannot read image digest {path}: {exc}") from exc
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) != 1:
            raise ReleaseChecksumError(f"Image digest file {path.name} must hold one line.")
        parts = lines[0].split()
        if len(parts) == 2:
            service, digest = parts
        elif len(parts) == 1:
            service = path.stem.removeprefix("image-")
            digest = parts[0]
        else:
            raise ReleaseChecksumError(f"Image digest file {path.name} is malformed.")
        if service not in SERVICES:
            raise ReleaseChecksumError(f"Unknown image service {service!r} in {path.name}.")
        if service in digests:
            raise ReleaseChecksumError(f"Duplicate image digest for {service}.")
        if DIGEST.fullmatch(digest) is None:
            raise ReleaseChecksumError(
                f"Image digest for {service} is not sha256:<64 hex characters>: {digest!r}"
            )
        digests[service] = digest
    missing = [service for service in SERVICES if service not in digests]
    if missing:
        raise ReleaseChecksumError(f"Missing image digest(s): {', '.join(missing)}.")
    return digests


def _asset_records(assets_dir: Path, output_paths: set[Path]) -> list[dict[str, Any]]:
    if not assets_dir.is_dir():
        raise ReleaseChecksumError(f"Release asset directory {assets_dir} does not exist.")
    records: list[dict[str, Any]] = []
    for path in sorted(assets_dir.iterdir(), key=lambda item: item.name):
        if not path.is_file() or path.name in OUTPUT_NAMES or path.resolve() in output_paths:
            continue
        records.append(
            {
                "name": path.name,
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
            }
        )
    if not records:
        raise ReleaseChecksumError(f"No release assets found in {assets_dir}.")
    return records


def write_release_checksums(
    *,
    version: str,
    tag: str,
    revision: str,
    api_version: str,
    image_namespace: str,
    images_dir: Path,
    assets_dir: Path,
    sums_file: Path,
    manifest_file: Path,
) -> dict[str, Any]:
    """Write the checksum list and manifest and return the manifest."""

    if not version:
        raise ReleaseChecksumError("Release version is required.")
    if tag != f"v{version}":
        raise ReleaseChecksumError(f"Release tag {tag!r} does not name version {version!r}.")
    if not revision:
        raise ReleaseChecksumError("Release revision is required.")
    if not api_version:
        raise ReleaseChecksumError("API version is required.")
    namespace = image_namespace.rstrip("/")
    if not namespace:
        raise ReleaseChecksumError("Image namespace is required.")
    digests = read_image_digests(images_dir)
    assets = _asset_records(assets_dir, {sums_file.resolve(), manifest_file.resolve()})
    images = [
        {
            "service": service,
            "tag": f"{namespace}/{service}:{version}",
            "digest": digests[service],
            "reference": f"{namespace}/{service}@{digests[service]}",
        }
        for service in SERVICES
    ]
    manifest: dict[str, Any] = {
        "schema": 1,
        "project": "OpenLabelServer",
        "version": version,
        "tag": tag,
        "revision": revision,
        "api_version": api_version,
        "checksum_algorithm": "sha256",
        "images": images,
        "assets": assets,
    }
    sums_file.parent.mkdir(parents=True, exist_ok=True)
    manifest_file.parent.mkdir(parents=True, exist_ok=True)
    sums_file.write_text(
        "".join(f"{asset['sha256']}  {asset['name']}\n" for asset in assets),
        encoding="utf-8",
    )
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="Release version without leading v.")
    parser.add_argument("--tag", required=True, help="Release tag, such as v0.1.0.")
    parser.add_argument("--revision", required=True, help="Git commit SHA of the release tag.")
    parser.add_argument("--api-version", required=True, help="Published API version.")
    parser.add_argument("--image-namespace", required=True, help="Registry image namespace.")
    parser.add_argument(
        "--images-dir", required=True, type=Path, help="Directory of *.digest files."
    )
    parser.add_argument("--assets-dir", required=True, type=Path, help="Release assets to hash.")
    parser.add_argument("--sums-file", required=True, type=Path, help="Path for SHA256SUMS.")
    parser.add_argument(
        "--manifest-file", required=True, type=Path, help="Path for release-manifest.json."
    )
    args = parser.parse_args(argv)
    try:
        manifest = write_release_checksums(
            version=args.version,
            tag=args.tag,
            revision=args.revision,
            api_version=args.api_version,
            image_namespace=args.image_namespace,
            images_dir=args.images_dir,
            assets_dir=args.assets_dir,
            sums_file=args.sums_file,
            manifest_file=args.manifest_file,
        )
    except ReleaseChecksumError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(
        f"Wrote checksums for {len(manifest['assets'])} asset(s) and "
        f"{len(manifest['images'])} image(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
