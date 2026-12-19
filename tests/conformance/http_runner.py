#!/usr/bin/env python3
"""Black-box HTTP conformance runner for OpenLabelServer-compatible servers.

The runner needs only a base URL and credentials. It does not import the
backend, renderer or FastAPI's TestClient: every check drives the server over
HTTP and writes a ConformanceSpec Section 16 report for profiles `CP-API` and
`CP-PIPE`.

Usage:
    python tests/conformance/http_runner.py --base-url http://127.0.0.1:8000 \
        --api-key ols_admin_key --viewer-bearer viewer-token --report report.json

Credentials can also come from environment variables: OPENLABEL_BASE_URL,
OPENLABEL_API_KEY, OPENLABEL_BEARER, OPENLABEL_USERNAME/OPENLABEL_PASSWORD,
OPENLABEL_VIEWER_API_KEY, OPENLABEL_VIEWER_BEARER and
OPENLABEL_VIEWER_USERNAME/OPENLABEL_VIEWER_PASSWORD.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from http_checks_jobs import JobChecks  # noqa: E402
from http_checks_pipe import PipelineChecks  # noqa: E402
from http_checks_protocol import ProtocolChecks  # noqa: E402
from http_checks_resources import ResourceChecks  # noqa: E402
from http_support import (  # noqa: E402
    CheckFailure,
    Credentials,
    ReportCredentials,
    RunnerConfigError,
)
from outcomes import NotTested  # noqa: E402
from report import (  # noqa: E402
    PROFILE_REQUIREMENTS,
    build_report,
    validate_report,
    validate_report_schema,
)

PROFILES = ["CP-API", "CP-PIPE"]

CHECKS: dict[str, str] = {
    "CN-101": "cn_101",
    "CN-103": "cn_103",
    "CN-104": "cn_104",
    "CN-105": "cn_105",
    "CN-106": "cn_106",
    "AP-101": "ap_101",
    "AP-102": "ap_102",
    "AP-103": "ap_103",
    "AP-104": "ap_104",
    "AP-105": "ap_105",
    "AP-106": "ap_106",
    "AP-107": "ap_107",
    "AP-108": "ap_108",
    "AP-109": "ap_109",
    "AP-110": "ap_110",
    "AP-111": "ap_111",
    "AP-112": "ap_112",
    "AP-115": "ap_115",
    "AR-101": "ar_101",
    "AR-102": "ar_102",
    "AR-103": "ar_103",
    "AR-104": "ar_104",
    "AR-105": "ar_105",
    "AR-106": "ar_106",
    "AR-107": "ar_107",
    "AR-108": "ar_108",
    "AR-109": "ar_109",
    "AR-110": "ar_110",
    "AR-111": "ar_111",
    "AR-112": "ar_112",
    "AR-113": "ar_113",
    "AR-114": "ar_114",
    "AR-115": "ar_115",
    "AR-116": "ar_116",
    "AJ-101": "aj_101",
    "AJ-102": "aj_102",
    "AJ-104": "aj_104",
    "AJ-105": "aj_105",
    "AJ-106": "aj_106",
    "AJ-107": "aj_107",
    "AJ-108": "aj_108",
    "AQ-101": "aq_101",
    "AQ-102": "aq_102",
    "AQ-103": "aq_103",
    "AQ-104": "aq_104",
    "PL-102": "pl_102",
    "PL-103": "pl_103",
    "PH-101": "ph_101",
    "PH-102": "ph_102",
    "PH-103": "ph_103",
    "PH-104": "ph_104",
    "PH-105": "ph_105",
}

NOT_APPLICABLE = {
    "AP-114": (
        "API §10.1 makes AP-114 conditional on rate limiting; the runner does not "
        "configure a rate limit and observed no 429 response"
    )
}


def fallback_reason(requirement: str) -> str:
    if requirement == "AJ-103":
        return (
            "no valid StockSpec translates into an invalid RenderSpec under the v1.0 "
            "mapping, so no valid public request reaches stock-translation-failed"
        )
    if requirement == "PL-101":
        return (
            "pipeline stage order cannot be instrumented through HTTP: no trace endpoint "
            "is published and the runner does not inspect server internals"
        )
    if requirement == "CN-102":
        return (
            "the coordinate convention is renderer-internal or artifact-geometry evidence "
            "that this HTTP runner does not execute"
        )
    if requirement.startswith(("RS-", "RT-", "RB-", "RO-", "DT-")):
        return (
            "renderer validation, layout, raster and golden-artifact verification is not "
            "observable through the published HTTP responses alone"
        )
    if requirement.startswith("CS-"):
        return (
            "calibration-engine arithmetic is not exposed by an HTTP response; its "
            "verification needs calibration artifacts or physical measurements"
        )
    return "not executed by the HTTP conformance runner"


class HttpConformanceRunner(ProtocolChecks, ResourceChecks, JobChecks, PipelineChecks):
    """All HTTP checks, composed from the protocol, resource, job and pipe mixins."""


def run_checks(runner: HttpConformanceRunner) -> list[tuple[bool | None, str, str]]:
    results: list[tuple[bool | None, str, str]] = []
    for requirement, method_name in CHECKS.items():
        try:
            ok, detail = getattr(runner, method_name)()
        except NotTested as exc:
            ok, detail = None, exc.reason
        except CheckFailure as exc:
            ok, detail = False, str(exc)
        except RunnerConfigError:
            raise
        except Exception as exc:  # keep one broken check from losing the whole report
            ok, detail = False, f"runner error: {type(exc).__name__}: {exc}"
        results.append((ok, requirement, detail))
    executed = set(CHECKS)
    seen: set[str] = set()
    for profile in PROFILES:
        for requirement in PROFILE_REQUIREMENTS[profile]:
            if requirement in executed or requirement in NOT_APPLICABLE or requirement in seen:
                continue
            seen.add(requirement)
            results.append((None, requirement, fallback_reason(requirement)))
    return results


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run black-box HTTP conformance checks against an OpenLabelServer server."
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OPENLABEL_BASE_URL"),
        help="server base URL (default: OPENLABEL_BASE_URL)",
    )
    parser.add_argument("--api-key", default=os.environ.get("OPENLABEL_API_KEY"))
    parser.add_argument("--bearer", default=os.environ.get("OPENLABEL_BEARER"))
    parser.add_argument("--username", default=os.environ.get("OPENLABEL_USERNAME"))
    parser.add_argument("--password", default=os.environ.get("OPENLABEL_PASSWORD"))
    parser.add_argument(
        "--viewer-api-key", default=os.environ.get("OPENLABEL_VIEWER_API_KEY")
    )
    parser.add_argument(
        "--viewer-bearer", default=os.environ.get("OPENLABEL_VIEWER_BEARER")
    )
    parser.add_argument(
        "--viewer-username", default=os.environ.get("OPENLABEL_VIEWER_USERNAME")
    )
    parser.add_argument(
        "--viewer-password", default=os.environ.get("OPENLABEL_VIEWER_PASSWORD")
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(os.environ.get("OPENLABEL_HTTP_TIMEOUT", "30")),
        help="per-request and job-wait timeout in seconds (default: 30)",
    )
    parser.add_argument(
        "--run-id",
        default=os.environ.get("OPENLABEL_RUN_ID"),
        help="unique id used in created resource names (default: random hex)",
    )
    parser.add_argument("--implementation-name", default=None)
    parser.add_argument("--implementation-version", default=None)
    parser.add_argument(
        "--report",
        metavar="PATH",
        default=None,
        help="write the JSON report to PATH instead of stdout; '-' means stdout",
    )
    args = parser.parse_args(argv)
    if not args.base_url:
        parser.error("--base-url or OPENLABEL_BASE_URL is required")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    credentials = ReportCredentials(
        primary=Credentials(
            api_key=args.api_key,
            bearer=args.bearer,
            username=args.username,
            password=args.password,
        ),
        viewer=Credentials(
            api_key=args.viewer_api_key,
            bearer=args.viewer_bearer,
            username=args.viewer_username,
            password=args.viewer_password,
        ),
    )
    runner = HttpConformanceRunner(
        args.base_url,
        credentials,
        timeout=args.timeout,
        run_id=args.run_id,
    )
    try:
        runner.setup()
    except RunnerConfigError as exc:
        print(f"http conformance runner: {exc}", file=sys.stderr)
        return 2

    try:
        results = run_checks(runner)
    finally:
        cleanup_failures = runner.cleanup()
        for failure in cleanup_failures:
            print(f"cleanup: {failure}", file=sys.stderr)

    implementation = {
        "name": args.implementation_name
        or str(runner.info.get("name") or "OpenLabelServer-compatible server"),
        "version": args.implementation_version
        or str(runner.info.get("server_version") or "unknown"),
    }
    report = build_report(
        results,
        profiles=PROFILES,
        implementation=implementation,
        not_tested={},
        not_applicable=NOT_APPLICABLE,
    )
    problems = validate_report(report) + validate_report_schema(report)
    if problems:
        for problem in problems:
            print(f"report: schema: {problem}", file=sys.stderr)
        return 1

    rendered = json.dumps(report, indent=2) + "\n"
    if args.report and args.report != "-":
        target = Path(args.report)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
        summary = report["summary"]
        print(
            f"report written to {target}: {summary['total']} entries, "
            f"{summary['passed']} passed, {summary['failed']} failed, "
            f"{summary['not_tested']} not-tested, {summary['not_applicable']} not-applicable"
        )
    else:
        print(rendered, end="")
    return 1 if report["summary"]["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
