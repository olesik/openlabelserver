"""Tests for release metadata, checksums and the tagged Release workflow."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import release_checksums  # noqa: E402
import release_metadata  # noqa: E402

WORKFLOW_PATH = ROOT / ".github" / "workflows" / "release.yml"
OPENAPI_PATH = ROOT / "specs" / "api" / "openapi.yaml"
SERVICES = ("backend", "frontend", "renderer", "printing")
DIGESTS = {
    "backend": "sha256:" + "1" * 64,
    "frontend": "sha256:" + "2" * 64,
    "renderer": "sha256:" + "3" * 64,
    "printing": "sha256:" + "4" * 64,
}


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


def release_inputs(tmp_path: Path) -> tuple[Path, Path]:
    images = tmp_path / "digests"
    images.mkdir()
    for service, digest in DIGESTS.items():
        (images / f"image-{service}.digest").write_text(
            f"{service} {digest}\n", encoding="utf-8"
        )
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "openapi.yaml").write_text("openapi: 3.1.0\n", encoding="utf-8")
    (assets / "openlabelserver-1.2.3.tar.gz").write_bytes(b"source archive bytes")
    return images, assets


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
    openapi_minor = ".".join(str(contract["info"]["version"]).split(".")[:2])

    assert release_metadata.api_version() == openapi_minor == "1.0"


def test_the_release_notes_state_the_api_version_and_changelog() -> None:
    notes = release_metadata.release_notes("1.2.3", "1.0", "### Added\n\n- Feature")

    assert notes.startswith("# OpenLabelServer v1.2.3\n")
    assert "**API version:** `1.0`" in notes
    assert "## Changelog\n\n### Added\n\n- Feature" in notes


def test_the_release_notes_stay_within_the_github_body_limit() -> None:
    changelog = "\n".join(f"- Entry {index}" for index in range(20_000))

    notes = release_metadata.release_notes("1.0.0", "1.0", changelog)

    assert len(notes) <= release_metadata.RELEASE_BODY_LIMIT
    assert notes.startswith("# OpenLabelServer v1.0.0\n")
    assert "- Entry 0\n" in notes
    assert "- Entry 19999" not in notes
    assert notes.endswith(release_metadata.TRUNCATION_NOTE)
    assert "The full changelog is in CHANGELOG.md." in notes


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


def test_the_cli_writes_the_notes_and_github_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    repository(tmp_path, "# Changelog\n\n## [Unreleased]\n\n- Next work\n")
    monkeypatch.setattr(release_metadata, "ROOT", tmp_path)
    notes_file = tmp_path / "release-notes.md"

    status = release_metadata.main(["--tag", "v0.2.0", "--notes-file", str(notes_file)])

    assert status == 1
    assert "no section for 0.2.0" in capsys.readouterr().err
    assert not notes_file.exists()


def test_write_release_checksums_writes_sums_and_manifest(tmp_path: Path) -> None:
    images, assets = release_inputs(tmp_path)
    sums_file = assets / "SHA256SUMS"
    manifest_file = assets / "release-manifest.json"

    manifest = release_checksums.write_release_checksums(
        version="1.2.3",
        tag="v1.2.3",
        revision="abc123",
        api_version="1.0",
        image_namespace="ghcr.io/example/openlabelserver",
        images_dir=images,
        assets_dir=assets,
        sums_file=sums_file,
        manifest_file=manifest_file,
    )

    assert manifest["schema"] == 1
    assert manifest["project"] == "OpenLabelServer"
    assert manifest["version"] == "1.2.3"
    assert manifest["tag"] == "v1.2.3"
    assert manifest["revision"] == "abc123"
    assert manifest["api_version"] == "1.0"
    assert manifest["checksum_algorithm"] == "sha256"
    assert [image["service"] for image in manifest["images"]] == list(SERVICES)
    for image in manifest["images"]:
        assert image["tag"] == f"ghcr.io/example/openlabelserver/{image['service']}:1.2.3"
        assert image["digest"] == DIGESTS[image["service"]]
        assert image["reference"].endswith(f"@{image['digest']}")
    assert [asset["name"] for asset in manifest["assets"]] == [
        "openapi.yaml",
        "openlabelserver-1.2.3.tar.gz",
    ]
    expected_sums = "".join(
        f"{hashlib.sha256((assets / asset['name']).read_bytes()).hexdigest()}  {asset['name']}\n"
        for asset in manifest["assets"]
    )
    assert sums_file.read_text(encoding="utf-8") == expected_sums
    assert json.loads(manifest_file.read_text(encoding="utf-8")) == manifest
    for asset in manifest["assets"]:
        assert asset["bytes"] == (assets / asset["name"]).stat().st_size


def test_checksum_output_is_deterministic_and_excludes_its_own_outputs(tmp_path: Path) -> None:
    images, assets = release_inputs(tmp_path)
    sums_file = assets / "SHA256SUMS"
    manifest_file = assets / "release-manifest.json"
    arguments = {
        "version": "1.2.3",
        "tag": "v1.2.3",
        "revision": "abc123",
        "api_version": "1.0",
        "image_namespace": "ghcr.io/example/openlabelserver",
        "images_dir": images,
        "assets_dir": assets,
        "sums_file": sums_file,
        "manifest_file": manifest_file,
    }

    first = release_checksums.write_release_checksums(**arguments)
    first_text = (sums_file.read_text(encoding="utf-8"), manifest_file.read_text(encoding="utf-8"))
    second = release_checksums.write_release_checksums(**arguments)

    assert second == first
    current_text = (
        sums_file.read_text(encoding="utf-8"),
        manifest_file.read_text(encoding="utf-8"),
    )
    assert current_text == first_text
    assert all(
        asset["name"] not in ("SHA256SUMS", "release-manifest.json")
        for asset in first["assets"]
    )


def test_checksum_inputs_refuse_missing_or_bad_images_and_assets(tmp_path: Path) -> None:
    images, assets = release_inputs(tmp_path)
    arguments: dict[str, Any] = {
        "version": "1.2.3",
        "tag": "v1.2.3",
        "revision": "abc123",
        "api_version": "1.0",
        "image_namespace": "ghcr.io/example/openlabelserver",
        "images_dir": images,
        "assets_dir": assets,
        "sums_file": assets / "SHA256SUMS",
        "manifest_file": assets / "release-manifest.json",
    }

    with pytest.raises(release_checksums.ReleaseChecksumError, match="tag"):
        release_checksums.write_release_checksums(**{**arguments, "tag": "v9.9.9"})

    missing = tmp_path / "missing-digests"
    missing.mkdir()
    for service, digest in DIGESTS.items():
        if service != "printing":
            (missing / f"image-{service}.digest").write_text(
                f"{service} {digest}\n", encoding="utf-8"
            )
    with pytest.raises(release_checksums.ReleaseChecksumError, match="printing"):
        release_checksums.write_release_checksums(**{**arguments, "images_dir": missing})

    bad = tmp_path / "bad-digests"
    bad.mkdir()
    for service, digest in DIGESTS.items():
        bad_digest = "not-a-sha256" if service == "backend" else digest
        (bad / f"image-{service}.digest").write_text(
            f"{service} {bad_digest}\n", encoding="utf-8"
        )
    with pytest.raises(release_checksums.ReleaseChecksumError, match="sha256"):
        release_checksums.write_release_checksums(**{**arguments, "images_dir": bad})

    empty_assets = tmp_path / "empty-assets"
    empty_assets.mkdir()
    with pytest.raises(release_checksums.ReleaseChecksumError, match="No release assets"):
        release_checksums.write_release_checksums(
            **{**arguments, "assets_dir": empty_assets}
        )


def test_the_checksum_cli_writes_the_files_and_refuses_bad_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    images, assets = release_inputs(tmp_path)
    sums_file = assets / "SHA256SUMS"
    manifest_file = assets / "release-manifest.json"
    argv = [
        "--version",
        "1.2.3",
        "--tag",
        "v1.2.3",
        "--revision",
        "abc123",
        "--api-version",
        "1.0",
        "--image-namespace",
        "ghcr.io/example/openlabelserver",
        "--images-dir",
        str(images),
        "--assets-dir",
        str(assets),
        "--sums-file",
        str(sums_file),
        "--manifest-file",
        str(manifest_file),
    ]

    assert release_checksums.main(argv) == 0
    assert "Wrote checksums for 2 asset(s) and 4 image(s)." in capsys.readouterr().out
    assert sums_file.is_file() and manifest_file.is_file()

    assert release_checksums.main([*argv, "--version", "bad"]) == 1
    assert "does not name version" in capsys.readouterr().err


def test_the_release_workflow_runs_only_on_version_tags() -> None:
    data = workflow()

    assert trigger(data) == {"push": {"tags": ["v*.*.*"]}}
    assert data["permissions"]["contents"] == "read"


def test_the_metadata_job_reads_the_tag_changelog_api_version_and_gate() -> None:
    data = workflow()
    metadata = data["jobs"]["metadata"]
    run = "\n".join(step.get("run", "") for step in metadata["steps"])

    assert metadata["outputs"]["version"] == "${{ steps.metadata.outputs.version }}"
    assert metadata["outputs"]["api_version"] == "${{ steps.metadata.outputs.api_version }}"
    assert "scripts/release_metadata.py" in run
    assert "--tag" in run and "GITHUB_REF_NAME" in run
    assert "--notes-file release-notes.md" in run
    assert "--github-output" in run and "GITHUB_OUTPUT" in run
    assert "scripts/check_openapi_compatibility.py" in run
    assert "--base-ref" in run


def test_the_images_job_builds_pushes_and_records_digests_for_every_service_image() -> None:
    data = workflow()
    images = data["jobs"]["images"]
    matrix = images["strategy"]["matrix"]["service"]

    assert images["needs"] == "metadata"
    assert images["permissions"]["packages"] == "write"
    # The backend runs render and print jobs in its own process, so only the
    # backend and frontend images are application targets; the renderer and
    # printing services build the stub target their Dockerfiles and Compose use.
    assert {entry["name"]: entry["target"] for entry in matrix} == {
        "backend": "app",
        "frontend": "app",
        "renderer": "stub",
        "printing": "stub",
    }
    build = next(
        step
        for step in images["steps"]
        if step.get("uses", "").startswith("docker/build-push-action@")
    )
    assert build["id"] == "build"
    build_with = build["with"]
    assert build_with["context"] == "."
    assert build_with["file"] == "docker/${{ matrix.service.name }}/Dockerfile"
    assert "BUILD_TARGET=${{ matrix.service.target }}" in build_with["build-args"]
    assert build_with["push"] is True
    tags = [line.strip() for line in build_with["tags"].splitlines() if line.strip()]
    assert any(
        "needs.metadata.outputs.version" in tag and not tag.endswith(":latest") for tag in tags
    )
    assert any(tag.endswith(":latest") for tag in tags)
    digest_step = next(
        step for step in images["steps"] if "steps.build.outputs.digest" in step.get("run", "")
    )
    assert "image-${{ matrix.service.name }}.digest" in digest_step["run"]
    digest_upload = next(
        step
        for step in images["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
        and "image-digest-" in str(step.get("with", {}).get("name", ""))
    )
    assert digest_upload["with"]["path"] == "image-${{ matrix.service.name }}.digest"
    for service in SERVICES:
        assert (ROOT / "docker" / service / "Dockerfile").is_file()


def test_the_publish_job_checksums_assets_and_creates_the_release() -> None:
    data = workflow()
    publish = data["jobs"]["publish"]
    steps = publish["steps"]
    checksum_run = "\n".join(step.get("run", "") for step in steps)
    release = next(step for step in steps if "gh release create" in step.get("run", ""))
    script = release["run"]

    assert publish["needs"] == ["metadata", "images"]
    assert publish["permissions"]["contents"] == "write"
    assert "scripts/release_checksums.py" in checksum_run
    assert any(
        step.get("uses", "").startswith("actions/download-artifact@")
        and step.get("with", {}).get("pattern") == "image-digest-*"
        and step.get("with", {}).get("path") == "digests"
        for step in steps
    )
    assert "release-assets/SHA256SUMS" in checksum_run
    assert "release-assets/release-manifest.json" in checksum_run
    assert "sha256sum -c SHA256SUMS" in checksum_run
    assert release["env"]["VERSION"] == "${{ needs.metadata.outputs.version }}"
    assert '"v${VERSION}"' in script
    assert "--notes-file release-notes.md" in script
    assert "--verify-tag" in script
    assert "release-assets/*" in script
