"""ConformanceSpec Section 16 report building and validation.

Both conformance runners use this module: the in-process ``runner.py`` that
exercises this repository's renderer and backend directly, and the black-box
``http_runner.py`` that drives any compatible server over HTTP. Sharing the
profile requirement lists and the CR-1 to CR-7 checks keeps the two reports
comparable and keeps a profile from being spelled differently in one runner.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import zlib
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
REPORT_SCHEMA = ROOT / "specs" / "conformance" / "schema.json"

CONFORMANCE_VERSION = "1.0"
SUITE_NAME = "openlabelserver-conformance"
SUITE_VERSION = "1.0.0"
STATUSES = ("pass", "fail", "not-applicable", "not-tested")


def _ids(prefix: str, first: int, last: int) -> list[str]:
    return [f"{prefix}-{number}" for number in range(first, last + 1)]


COMMON_IDS = _ids("CN", 101, 106)

# Section 3 of ConformanceSpec: the profiles this repository's suite claims.
# CP-PIPE includes CP-RND's requirements and CP-CE's by claim rule 2. CP-CLI is
# not claimed because this repository ships no API client.
CP_RND_REQUIREMENTS = (
    COMMON_IDS
    + _ids("RS", 101, 119)
    + _ids("RT", 101, 118)
    + _ids("RB", 101, 104)
    + _ids("RO", 101, 114)
    + _ids("DT", 101, 109)
)
CP_CE_REQUIREMENTS = COMMON_IDS + _ids("CS", 112, 119)
CP_PIPE_REQUIREMENTS = list(
    dict.fromkeys(
        CP_RND_REQUIREMENTS
        + CP_CE_REQUIREMENTS
        + _ids("PL", 101, 103)
        + _ids("PH", 101, 105)
    )
)
PROFILE_REQUIREMENTS: dict[str, list[str]] = {
    "CP-RS": COMMON_IDS + _ids("RS", 101, 119),
    "CP-ST": COMMON_IDS + _ids("SS", 101, 120),
    "CP-CAL": COMMON_IDS + _ids("CS", 101, 111) + _ids("CS", 120, 122),
    "CP-CE": CP_CE_REQUIREMENTS,
    "CP-RND": CP_RND_REQUIREMENTS,
    "CP-API": COMMON_IDS
    + _ids("AP", 101, 112)
    + ["AP-114", "AP-115"]
    + _ids("AR", 101, 116)
    + _ids("AJ", 101, 108)
    + _ids("AQ", 101, 104),
    "CP-PIPE": CP_PIPE_REQUIREMENTS,
}

DEFAULT_NOT_TESTED_REASON = "not executed by the suite yet"

# A requirement of a claimed profile that the in-process suite does not execute
# is reported with the reason that justifies it: `not-tested` for one this suite
# cannot observe (CR-5), or `not-applicable` where the requirement's own text
# makes it conditional (CR-4).
NOT_TESTED_REASONS = {
    "SS-116": "StockSpec to RenderSpec translation belongs to the API profile",
    "SS-117": "conflicting inline stock needs the API pipeline",
    "SS-120": "catalog uniqueness needs the API server",
    "CS-110": "strict mode rejection is the common rule CN-104; no separate case",
    "AJ-103": (
        "no valid StockSpec translates into an invalid RenderSpec under the v1.0 "
        "mapping, so the requirement is vacuous until that mapping becomes lossy"
    ),
}

# API §10.1 makes AP-114 conditional: it binds a server only when the server
# enforces rate limiting, which this implementation does not.
NOT_APPLICABLE_REASONS = {
    "AP-114": (
        "the implementation enforces no rate limit, so the requirement's condition "
        "('when rate limiting is enforced') is not met"
    ),
}


def _git_revision() -> str | None:
    """The checkout's commit, or `None` when this is not a repository."""

    try:
        done = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    revision = done.stdout.strip()
    if done.returncode != 0 or re.fullmatch(r"[0-9a-f]{40}", revision) is None:
        return None
    return revision


def _suite_commit() -> str:
    """The suite's commit: the CI revision, the checkout's, or `unknown`."""

    return os.environ.get("GITHUB_SHA") or _git_revision() or "unknown"


def _zlib_build() -> str:
    """The zlib that deflates the artifacts, naming the headers when they differ."""

    runtime, headers = zlib.ZLIB_RUNTIME_VERSION, zlib.ZLIB_VERSION
    return runtime if runtime == headers else f"{runtime} (headers {headers})"


def _summarize(entries: list[dict]) -> dict[str, int]:
    counts = Counter(entry.get("status") for entry in entries)
    return {
        "total": len(entries),
        "passed": counts["pass"],
        "failed": counts["fail"],
        "not_applicable": counts["not-applicable"],
        "not_tested": counts["not-tested"],
    }


def build_report(
    results: list[tuple[bool | None, str, str]],
    *,
    profiles: list[str] | None = None,
    implementation: dict[str, str] | None = None,
    not_tested: dict[str, str] | None = None,
    not_applicable: dict[str, str] | None = None,
    generated_at: str | None = None,
) -> dict:
    """Build a ConformanceSpec Section 16 report from case results.

    Requirements in a claimed profile that the suite does not execute are
    reported as `not-tested` with a reason, or as `not-applicable` where the
    requirement's own text is conditional (CR-4), so CR-2 holds for every profile.
    A case result of `None` is a case that reported `not-tested` with its reason.
    """

    claimed = list(PROFILE_REQUIREMENTS) if profiles is None else list(profiles)
    reasons = NOT_TESTED_REASONS if not_tested is None else not_tested
    conditional_reasons = NOT_APPLICABLE_REASONS if not_applicable is None else not_applicable

    by_requirement: dict[str, list[tuple[bool | None, str]]] = {}
    for ok, requirement, detail in results:
        by_requirement.setdefault(requirement, []).append((ok, detail))

    ordered = list(
        dict.fromkeys(
            requirement
            for name in claimed
            for requirement in PROFILE_REQUIREMENTS[name]
        )
    )
    ordered += [requirement for requirement in by_requirement if requirement not in ordered]

    entries: list[dict] = []
    for requirement in ordered:
        cases = by_requirement.get(requirement)
        if cases is None:
            conditional = conditional_reasons.get(requirement)
            if conditional is not None:
                entries.append(
                    {
                        "requirement": requirement,
                        "status": "not-applicable",
                        "reason": conditional,
                    }
                )
                continue
            entries.append(
                {
                    "requirement": requirement,
                    "status": "not-tested",
                    "reason": reasons.get(requirement, DEFAULT_NOT_TESTED_REASON),
                }
            )
            continue
        untested = [detail for ok, detail in cases if ok is None]
        observed = [(ok, detail) for ok, detail in cases if ok is not None]
        if untested and not observed:
            entries.append(
                {
                    "requirement": requirement,
                    "status": "not-tested",
                    "reason": "; ".join(untested),
                }
            )
            continue
        failures = [detail for ok, detail in observed if not ok]
        if failures:
            entries.append(
                {"requirement": requirement, "status": "fail", "details": "; ".join(failures)}
            )
        else:
            entries.append(
                {
                    "requirement": requirement,
                    "status": "pass",
                    "details": f"{len(observed)} case(s) passed",
                }
            )

    return {
        "conformance": CONFORMANCE_VERSION,
        "profiles": claimed,
        "implementation": implementation
        or {"name": "OpenLabelServer published specifications", "version": "1.0"},
        "specifications": {
            "renderspec": "1.0",
            "stockspec": "1.0",
            "calibrationspec": "1.0",
            "api": "1.0",
        },
        "suite": {"name": SUITE_NAME, "version": SUITE_VERSION},
        "environment": {
            "os": platform.system().lower() or "unknown",
            "arch": platform.machine() or "unknown",
            "runtime": f"python {platform.python_version()}",
            "suite_commit": _suite_commit(),
            "zlib": _zlib_build(),
        },
        "results": entries,
        "summary": _summarize(entries),
        "generated_at": generated_at
        or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def validate_report(report: dict) -> list[str]:
    """Check a report against CR-1 to CR-7; return the problems found."""

    problems: list[str] = []

    if report.get("conformance") != CONFORMANCE_VERSION:
        problems.append(f"CR-1: conformance must be {CONFORMANCE_VERSION!r}")

    profiles = report.get("profiles")
    if not isinstance(profiles, list) or not profiles:
        problems.append("CR-2: profiles must be a non-empty list")
        profiles = []
    unknown = [name for name in profiles if name not in PROFILE_REQUIREMENTS]
    if unknown:
        problems.append(f"CR-2: unknown profile(s) {unknown}")

    results = report.get("results")
    if not isinstance(results, list) or not results:
        problems.append("CR-2: results must be a non-empty list")
        results = []

    seen: set[str] = set()
    for entry in results:
        requirement = entry.get("requirement")
        status = entry.get("status")
        if not requirement:
            problems.append("CR-2: an entry has no requirement")
            continue
        if requirement in seen:
            problems.append(f"CR-2: duplicate entry for {requirement}")
        seen.add(requirement)
        if status not in STATUSES:
            problems.append(f"CR-3: {requirement} has status {status!r}")
        if status in {"not-applicable", "not-tested"} and not entry.get("reason"):
            problems.append(f"CR-4/CR-5: {requirement} is {status} without a reason")
        if status == "fail" and not entry.get("details"):
            problems.append(f"CR-7: {requirement} failed without details")

    for profile in profiles:
        for requirement in PROFILE_REQUIREMENTS.get(profile, []):
            if requirement not in seen:
                problems.append(f"CR-2: {profile} requires an entry for {requirement}")

    summary = report.get("summary") or {}
    expected_summary = _summarize(results)
    if summary != expected_summary:
        problems.append(f"CR-6: summary is {summary!r}, expected {expected_summary!r}")

    generated_at = report.get("generated_at")
    try:
        datetime.strptime(str(generated_at), "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        problems.append(f"CR-6: generated_at {generated_at!r} is not an ISO 8601 UTC timestamp")

    return problems


def validate_report_schema(report: dict) -> list[str]:
    """Validate a report against the schema published with ConformanceSpec §16."""

    if not REPORT_SCHEMA.is_file():
        return [f"{REPORT_SCHEMA.relative_to(ROOT)} is missing"]
    schema = json.loads(REPORT_SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.validators.validator_for(schema)(schema)
    problems: list[str] = []
    for error in validator.iter_errors(report):
        location = "/".join(str(part) for part in error.absolute_path) or "document"
        problems.append(f"{location}: {error.message}")
    return problems
