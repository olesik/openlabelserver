"""Tests for release metadata and the tagged Release workflow.

The Release workflow runs only on a pushed tag, so these tests pin the tag and
changelog rules, the API version it reads and the workflow steps that build the
images and publish the release.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import release_metadata  # noqa: E402

WORKFLOW_PATH = ROOT / ".github" / "workflows" / "release.yml"
OPENAPI_PATH = ROOT / "specs" / "api" / "openapi.yaml"
SERVICES = ("backend", "frontend", "renderer", "printing")


def workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def trigger(data: dict[str, Any]) -> dict[str, Any]:
    # PyYAML reads the YAML 1.1 key `on` as the boolean True.
    return data["on"] if "on" in data else data[True]


def repository(tmp_path: Path, changelog: str, api: str = "1.0") -> Path:
    (tmp_path / "backend").mkdir(exist_ok=True)
    (tmp_path / "backend" / "main.py").write_text(
        f'"""Test service."""\n\nAPI_VERSION = "{api}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("tag", "version"),
    [("v0.1.0", "0.1.0"), ("v1.2.3", "1.2.3"), ("v10.20.30", "10.20.30")],
)
def test_a_semver_tag_names_the_release_version(tag: str, version: str) -> None:
    assert release_metadata.version_from_tag(tag) == version


@pytest.mark.parametrize(
    "tag",
    ["0.1.0", "v1.2", "v1.2.3.4", "v01.2.3", "v1.2.3-rc.1", "release-1.2.3", "v"],
)
def test_a_tag_outside_vmajor_minor_patch_is_refused(tag: str) -> None:
    with pytest.raises(release_metadata.ReleaseError, match="vMAJOR.MINOR.PATCH"):
        release_metadata.version_from_tag(tag)


def test_the_changelog_entry_is_only_the_named_version() -> None:
    changelog = (
        "# Changelog\n\n"
        "## [Unreleased]\n\n### Added\n\n- Next work\n\n"
        "## [1.2.3] - 2026-12-17\n\n### Added\n\n- Release feature\n\n"
        "## [1.2.2] - 2026-12-01\n\n- Older work\n"
    )

    assert release_metadata.changelog_entry(changelog, "1.2.3") == (
        "### Added\n\n- Release feature"
    )


def test_a_changelog_heading_without_a_date_is_accepted() -> None:
    changelog = "# Changelog\n\n## [0.1.0]\n\n- First release\n"

    assert release_metadata.changelog_entry(changelog, "0.1.0") == "- First release"


def test_a_missing_changelog_section_is_refused() -> None:
    changelog = "# Changelog\n\n## [Unreleased]\n\n- Next work\n"

    with pytest.raises(release_metadata.ReleaseError, match="no section for 1.2.3"):
        release_metadata.changelog_entry(changelog, "1.2.3")


def test_an_empty_changelog_section_is_refused() -> None:
    changelog = "# Changelog\n\n## [1.2.3] - 2026-12-17\n\n## [1.2.2]\n\n- Older work\n"

    with pytest.raises(release_metadata.ReleaseError, match="section for 1.2.3 is empty"):
        release_metadata.changelog_entry(changelog, "1.2.3")


def test_the_api_version_is_read_from_backend_main(tmp_path: Path) -> None:
    repository(tmp_path, "# Changelog\n", api="2.3")

    assert release_metadata.api_version(tmp_path) == "2.3"


def test_a_missing_api_version_is_refused(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "main.py").write_text('SERVER = "test"\n', encoding="utf-8")

    with pytest.raises(release_metadata.ReleaseError, match="API_VERSION"):
        release_metadata.api_version(tmp_path)


def test_the_api_version_matches_the_openapi_contract() -> None:
    contract = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    openapi_minor = ".".join(contract["info"]["version"].split(".")[:2])

    assert release_metadata.api_version() == openapi_minor == "1.0"


def test_the_release_notes_state_the_api_version_and_changelog() -> None:
    notes = release_metadata.release_notes("1.2.3", "1.0", "### Added\n\n- Feature")

    assert notes.startswith("# OpenLabelServer v1.2.3\n")
    assert "**API version:** `1.0`" in notes
    assert "## Changelog\n\n### Added\n\n- Feature" in notes


def test_prepare_release_answers_the_version_api_version_and_notes(tmp_path: Path) -> None:
    repository(
        tmp_path,
        "# Changelog\n\n## [1.2.3] - 2026-12-17\n\n### Added\n\n- Feature\n",
        api="1.0",
    )

    version, api, notes = release_metadata.prepare_release("v1.2.3", tmp_path)

    assert version == "1.2.3"
    assert api == "1.0"
    assert "**API version:** `1.0`" in notes
    assert "- Feature" in notes


def test_the_cli_writes_the_notes_and_github_output(tmp_path: Path, monkeypatch: Any) -> None:
    repository(
        tmp_path,
        "# Changelog\n\n## [0.2.0] - 2026-12-17\n\n### Added\n\n- Work\n",
    )
    monkeypatch.setattr(release_metadata, "ROOT", tmp_path)
    notes_file = tmp_path / "release-notes.md"
    output_file = tmp_path / "github-output"

    status = release_metadata.main(
        [
            "--tag",
            "v0.2.0",
            "--notes-file",
            str(notes_file),
            "--github-output",
            str(output_file),
        ]
    )

    assert status == 0
    assert "# OpenLabelServer v0.2.0" in notes_file.read_text(encoding="utf-8")
    assert "**API version:** `1.0`" in notes_file.read_text(encoding="utf-8")
    assert output_file.read_text(encoding="utf-8") == "version=0.2.0\napi_version=1.0\n"


def test_the_cli_refuses_a_tag_without_a_changelog_entry(
    tmp_path: Path, monkeypatch: Any, capsys: Any
) -> None:
    repository(tmp_path, "# Changelog\n\n## [Unreleased]\n\n- Next work\n")
    monkeypatch.setattr(release_metadata, "ROOT", tmp_path)
    notes_file = tmp_path / "release-notes.md"

    status = release_metadata.main(["--tag", "v0.2.0", "--notes-file", str(notes_file)])

    assert status == 1
    assert "no section for 0.2.0" in capsys.readouterr().err
    assert not notes_file.exists()


def test_the_release_workflow_runs_only_on_version_tags() -> None:
    data = workflow()

    assert trigger(data) == {"push": {"tags": ["v*.*.*"]}}
    assert data["permissions"]["contents"] == "read"


def test_the_metadata_job_reads_the_tag_changelog_and_api_version() -> None:
    data = workflow()
    metadata = data["jobs"]["metadata"]
    run = "\n".join(step.get("run", "") for step in metadata["steps"])

    assert metadata["outputs"]["version"] == "${{ steps.metadata.outputs.version }}"
    assert metadata["outputs"]["api_version"] == "${{ steps.metadata.outputs.api_version }}"
    assert "scripts/release_metadata.py" in run
    assert "--tag" in run and "GITHUB_REF_NAME" in run
    assert "--notes-file release-notes.md" in run
    assert "--github-output" in run and "GITHUB_OUTPUT" in run


def test_the_images_job_builds_and_pushes_every_app_image() -> None:
    data = workflow()
    images = data["jobs"]["images"]
    matrix = images["strategy"]["matrix"]["service"]

    assert images["needs"] == "metadata"
    assert images["permissions"]["packages"] == "write"
    assert matrix == list(SERVICES)
    build = next(
        step
        for step in images["steps"]
        if step.get("uses", "").startswith("docker/build-push-action@")
    )
    build_with = build["with"]
    assert build_with["context"] == "."
    assert build_with["file"] == "docker/${{ matrix.service }}/Dockerfile"
    assert "BUILD_TARGET=app" in build_with["build-args"]
    assert build_with["push"] is True
    tags = [line.strip() for line in build_with["tags"].splitlines() if line.strip()]
    assert any(
        "needs.metadata.outputs.version" in tag and not tag.endswith(":latest") for tag in tags
    )
    assert any(tag.endswith(":latest") for tag in tags)
    for service in SERVICES:
        assert (ROOT / "docker" / service / "Dockerfile").is_file()


def test_the_publish_job_waits_for_the_images_and_creates_the_release() -> None:
    data = workflow()
    publish = data["jobs"]["publish"]
    release = next(
        step for step in publish["steps"] if "gh release create" in step.get("run", "")
    )
    script = release["run"]

    assert publish["needs"] == ["metadata", "images"]
    assert publish["permissions"]["contents"] == "write"
    assert release["env"]["VERSION"] == "${{ needs.metadata.outputs.version }}"
    assert '"v${VERSION}"' in script
    assert "--notes-file release-notes.md" in script
    assert "--verify-tag" in script
