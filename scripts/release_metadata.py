#!/usr/bin/env python3
"""Validate a release tag and prepare its version, API version and notes.

The Release workflow calls this script on a `vMAJOR.MINOR.PATCH` tag. It checks
the tag, reads `API_VERSION` from `backend/main.py` (API §8.1), takes the
version's section from `CHANGELOG.md`, and writes the release notes and the
GitHub Actions step outputs.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(
    r"^v(?P<version>(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))$"
)


class ReleaseError(ValueError):
    """A release input the workflow must refuse before it builds or publishes."""


def version_from_tag(tag: str) -> str:
    """The semantic version a release tag names, without its leading `v`."""

    match = TAG.fullmatch(tag)
    if match is None:
        raise ReleaseError(f"Release tag {tag!r} is not vMAJOR.MINOR.PATCH.")
    return match.group("version")


def api_version(root: Path | None = None) -> str:
    """The API version `backend/main.py` publishes as `API_VERSION` (API §8.1)."""

    base = ROOT if root is None else root
    path = base / "backend" / "main.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReleaseError("Cannot read backend/main.py.") from exc
    values: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Name)
                and target.id == "API_VERSION"
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                values.append(node.value.value)
    if len(values) != 1 or not values[0].strip():
        raise ReleaseError("backend/main.py must set one string API_VERSION.")
    return values[0]


def changelog_entry(changelog: str, version: str) -> str:
    """The non-empty `CHANGELOG.md` section for `version`, without its heading."""

    heading = re.compile(rf"^## \[{re.escape(version)}\](?:\s+-\s+.*)?\s*$")
    lines = changelog.splitlines()
    start = next((index for index, line in enumerate(lines) if heading.match(line)), None)
    if start is None:
        raise ReleaseError(f"CHANGELOG.md has no section for {version}.")
    end = next(
        (index for index in range(start + 1, len(lines)) if lines[index].startswith("## ")),
        len(lines),
    )
    body = "\n".join(lines[start + 1 : end]).strip()
    if not body:
        raise ReleaseError(f"CHANGELOG.md section for {version} is empty.")
    return body


# GitHub refuses a release body longer than 125,000 characters. A release whose
# changelog section is longer keeps its opening entries and points at the file
# for the rest, so the publish job never fails on a long release.
RELEASE_BODY_LIMIT = 120_000
TRUNCATION_NOTE = "\n\n…\n\nThe full changelog is in CHANGELOG.md.\n"


def release_notes(version: str, api: str, changelog: str) -> str:
    """The GitHub release body, stating the API version and the changelog."""

    prefix = (
        f"# OpenLabelServer v{version}\n\n"
        f"**API version:** `{api}`\n\n"
        "## Changelog\n\n"
    )
    notes = f"{prefix}{changelog}\n"
    if len(notes) <= RELEASE_BODY_LIMIT:
        return notes
    budget = RELEASE_BODY_LIMIT - len(prefix) - len(TRUNCATION_NOTE)
    excerpt = changelog[:budget]
    newline = excerpt.rfind("\n")
    if newline > 0:
        excerpt = excerpt[:newline]
    return f"{prefix}{excerpt}{TRUNCATION_NOTE}"


def prepare_release(tag: str, root: Path | None = None) -> tuple[str, str, str]:
    """Validate `tag` and answer `(version, api_version, notes body)`."""

    base = ROOT if root is None else root
    version = version_from_tag(tag)
    api = api_version(base)
    path = base / "CHANGELOG.md"
    try:
        changelog = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseError("Cannot read CHANGELOG.md.") from exc
    entry = changelog_entry(changelog, version)
    return version, api, release_notes(version, api, entry)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="Release tag, such as v0.1.0.")
    parser.add_argument("--notes-file", required=True, help="Path for the release notes.")
    parser.add_argument("--github-output", help="File to append GitHub Actions outputs to.")
    args = parser.parse_args(argv)
    try:
        version, api, notes = prepare_release(args.tag)
    except ReleaseError as exc:
        print(exc, file=sys.stderr)
        return 1
    Path(args.notes_file).write_text(notes, encoding="utf-8")
    if args.github_output:
        with Path(args.github_output).open("a", encoding="utf-8") as output:
            output.write(f"version={version}\napi_version={api}\n")
    print(f"Prepared release v{version} with API version {api}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
