"""Tests for the black-box HTTP conformance runner."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE = ROOT / "tests" / "conformance"
sys.path.insert(0, str(CONFORMANCE))

import http_runner  # noqa: E402
import report  # noqa: E402

AUTH = {
    "principals": [
        {
            "id": "usr_admin",
            "username": "admin",
            "roles": ["admin"],
            "api_key": "ols_admin_key",
            "bearer_token": "admin-token",
            "password": "admin-secret",
        },
        {
            "id": "usr_viewer",
            "username": "viewer",
            "roles": ["viewer"],
            "bearer_token": "viewer-token",
        },
    ]
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"uvicorn exited early with {process.returncode}")
        try:
            with urllib.request.urlopen(url + "/v1/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.1)
    raise AssertionError("uvicorn did not answer /v1/health")


def _total(port: int, collection: str) -> int:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{collection}?page_size=1",
        headers={"X-API-Key": "ols_admin_key"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return int(json.loads(response.read())["pagination"]["total_items"])


def test_the_http_report_covers_both_profiles_and_passes_cr_rules() -> None:
    results: list[tuple[bool | None, str, str]] = []
    seen: set[str] = set()
    for profile in http_runner.PROFILES:
        for requirement in report.PROFILE_REQUIREMENTS[profile]:
            if requirement in seen or requirement in http_runner.NOT_APPLICABLE:
                continue
            seen.add(requirement)
            results.append((None, requirement, http_runner.fallback_reason(requirement)))

    built = report.build_report(
        results,
        profiles=http_runner.PROFILES,
        implementation={"name": "Fixture Server", "version": "9.9"},
        not_tested={},
        not_applicable=http_runner.NOT_APPLICABLE,
    )

    assert report.validate_report(built) == []
    assert report.validate_report_schema(built) == []
    assert built["profiles"] == ["CP-API", "CP-PIPE"]
    assert built["implementation"] == {"name": "Fixture Server", "version": "9.9"}
    by_requirement = {entry["requirement"]: entry for entry in built["results"]}
    assert by_requirement["AP-114"]["status"] == "not-applicable"
    assert by_requirement["AJ-103"]["status"] == "not-tested"
    assert "RenderSpec" in by_requirement["AJ-103"]["reason"] or "StockSpec" in by_requirement[
        "AJ-103"
    ]["reason"]
    assert set(seen) <= set(by_requirement)
    assert built["summary"] == {
        "total": len(built["results"]),
        "passed": 0,
        "failed": 0,
        "not_applicable": 1,
        "not_tested": len(built["results"]) - 1,
    }


def test_the_http_runner_checks_a_live_server_and_writes_a_report(
    tmp_path: Path,
) -> None:
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    environment = {
        **os.environ,
        "OPENLABEL_AUTH": json.dumps(AUTH),
        "OPENLABEL_LOG_LEVEL": "warning",
    }
    log_path = tmp_path / "uvicorn.log"
    with log_path.open("wb") as log_file:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=str(ROOT),
            env=environment,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_for_health(base, process)
            report_path = tmp_path / "report.json"
            code = http_runner.main(
                [
                    "--base-url",
                    base,
                    "--api-key",
                    "ols_admin_key",
                    "--bearer",
                    "admin-token",
                    "--viewer-bearer",
                    "viewer-token",
                    "--timeout",
                    "15",
                    "--run-id",
                    "pytest-http",
                    "--implementation-name",
                    "OpenLabelServer test server",
                    "--implementation-version",
                    "0.1.0",
                    "--report",
                    str(report_path),
                ]
            )
            leftovers = {
                collection: _total(port, collection)
                for collection in (
                    "/v1/templates",
                    "/v1/stocks",
                    "/v1/calibrations",
                    "/v1/assets",
                )
            }
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    assert code in (0, 1), log_path.read_text(encoding="utf-8", errors="replace")
    built = json.loads(report_path.read_text(encoding="utf-8"))
    assert report.validate_report(built) == []
    assert report.validate_report_schema(built) == []
    assert built["profiles"] == ["CP-API", "CP-PIPE"]
    assert built["implementation"] == {
        "name": "OpenLabelServer test server",
        "version": "0.1.0",
    }
    by_requirement = {entry["requirement"]: entry for entry in built["results"]}
    assert by_requirement["CN-101"]["status"] == "pass", by_requirement["CN-101"]
    assert by_requirement["PL-103"]["status"] in {"pass", "not-tested"}, by_requirement[
        "PL-103"
    ]
    for requirement in (
        "CN-103",
        "CN-104",
        "AP-101",
        "AP-102",
        "AP-103",
        "AP-104",
        "AP-105",
        "AP-108",
        "AP-109",
        "AP-110",
        "AP-111",
        "AR-101",
        "AR-104",
        "AR-105",
        "AR-115",
        "AR-116",
        "AJ-101",
        "AJ-107",
        "AQ-101",
        "AQ-102",
        "AQ-104",
    ):
        assert by_requirement[requirement]["status"] == "pass", by_requirement[requirement]
    assert by_requirement["AP-114"]["status"] == "not-applicable"
    assert by_requirement["PL-101"]["status"] == "not-tested"
    assert by_requirement["PH-101"]["status"] in {"not-tested", "pass", "fail"}

    # The runner deletes the resources it created, including the 127 seeded
    # templates, so a later run on the same server is not polluted.
    assert leftovers == {
        "/v1/templates": 0,
        "/v1/stocks": 0,
        "/v1/calibrations": 0,
        "/v1/assets": 0,
    }
