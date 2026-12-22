#!/usr/bin/env python3
"""Fixture-driven conformance runner for OpenLabelServer specifications.

Each case in cases.json names a requirement from
specs/conformance/specification.md, a document to check, and the expected
outcome. Failures report the requirement, the fixture and the observed result.

Usage:
    python3 tests/conformance/runner.py              # run every case
    python3 tests/conformance/runner.py --filter CS  # only CS-* requirements
    python3 tests/conformance/runner.py --json       # ConformanceSpec report

The `--json` report follows Section 16 of ConformanceSpec v1.0 and is validated
against rules CR-1 to CR-7 before it is printed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zlib
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import api_cases  # noqa: E402
import engine_cases  # noqa: E402
import pipeline_cases  # noqa: E402
import renderer_cases  # noqa: E402
import rules  # noqa: E402
from outcomes import NotTested  # noqa: E402
from report import (  # noqa: E402
    NOT_APPLICABLE_REASONS,
    NOT_TESTED_REASONS,
    PROFILE_REQUIREMENTS,
    _git_revision,
    _ids,
    build_report,
    validate_report,
    validate_report_schema,
)

# Requirements whose case exists but needs hardware the suite may not have. The
# case reports `not-tested` with this reason when no printer measurement record is
# supplied (`OPENLABEL_PH_RECORD`), and passes or fails when one is.
PRINTER_NOT_TESTED_REASONS = {
    requirement: pipeline_cases.NO_PRINTER_REASON
    for requirement in _ids("PH", 101, 105)
}


def _failed(message: str) -> tuple[bool, str]:
    return False, message


def _listing(diagnostics: list[rules.Diagnostic]) -> str:
    return "none emitted" if not diagnostics else "; ".join(d.render() for d in diagnostics)


def run_document_case(case: dict) -> tuple[bool, str]:
    kind = case["spec"]
    try:
        document = rules.load_document(ROOT / case["document"])
    except (OSError, ValueError) as exc:
        return _failed(f"could not load {case['document']}: {exc}")

    diagnostics = rules.validate(kind, document)
    errors = [d for d in diagnostics if d.severity == "error"]
    warnings = [d for d in diagnostics if d.severity != "error"]
    accepting = case["expect"] == "accept"
    # A reject case is judged on its errors and an accept case on its warnings,
    # so one pair of assertions serves both kinds of case.
    relevant = warnings if accepting else errors

    if accepting and errors:
        return _failed("expected acceptance, got: " + _listing(errors))
    if not accepting and not errors:
        return _failed("expected rejection, document was accepted")

    expected_rule = case.get("expect_rule")
    if expected_rule and not any(d.requirement == expected_rule for d in relevant):
        return _failed(f"no {expected_rule} diagnostic: " + _listing(relevant))

    expected_path = case.get("expect_path")
    if expected_path and not any(d.path == expected_path for d in relevant):
        return _failed(f"no diagnostic path equals {expected_path!r}: " + _listing(relevant))

    if accepting:
        return True, f"accepted ({len(warnings)} warning(s))"
    return True, "rejected as expected"


def audit_requirement_coverage(
    cases: dict,
    checks: dict,
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
    conditional_not_tested: dict[str, str] | None = None,
) -> list[str]:
    """Problems in the claim's bookkeeping, found before any case runs.

    A claim is only as good as the link between each requirement and the case that
    asserts it. A requirement of a claimed profile with neither a case nor a
    recorded reason is one the report passes over without a result, and a case
    naming a check no module registers asserts nothing while looking executed.
    Both are properties of `cases.json`, `PROFILE_REQUIREMENTS` and the reason
    tables, so they are checked here instead of left for a reviewer to notice.
    """

    problems: list[str] = []
    executed: set[str] = set()
    broken: set[str] = set()
    for case in cases.get("documents") or ():
        executed.add(case["requirement"])
    for case in cases.get("computations") or ():
        requirement = case["requirement"]
        if case["check"] not in checks:
            problems.append(
                f"{requirement}: no check named {case['check']!r} is registered"
            )
            broken.add(requirement)
            continue
        executed.add(requirement)

    conditional = conditional_not_tested or {}
    claimed = {
        requirement for requirements in profiles.values() for requirement in requirements
    }
    for profile, requirements in profiles.items():
        for requirement in requirements:
            if requirement in executed or requirement in broken:
                continue
            if requirement in conditional:
                problems.append(
                    f"{profile}: {requirement} has a conditional reason and no case"
                )
                continue
            if requirement in not_tested or requirement in not_applicable:
                continue
            problems.append(
                f"{profile}: {requirement} has no case and no recorded reason, so the "
                "report would carry it without a result"
            )

    for requirement in sorted(executed & (set(not_tested) | set(not_applicable))):
        problems.append(
            f"{requirement} has a case and a recorded reason; one of the two is stale"
        )
    for requirement in sorted(set(conditional) & (set(not_tested) | set(not_applicable))):
        problems.append(
            f"{requirement} carries both a conditional and a recorded reason"
        )
    for requirement in sorted(
        (set(not_tested) | set(not_applicable) | set(conditional)) - claimed
    ):
        problems.append(f"{requirement} carries a reason but belongs to no claimed profile")
    return problems


def _calibration_worked_example() -> tuple[bool, str]:
    """CS-112: the normative worked example in ConformanceSpec Section 9.3."""

    # The worked example lives in the file ConformanceSpec §9.3 embeds, so the
    # asserted result and the documented transform cannot drift apart.
    example = ROOT / "specs" / "conformance" / "examples" / "worked_transform.yaml"
    transform = yaml.safe_load(example.read_text(encoding="utf-8"))["transform"]
    observed = rules.apply_calibration((30.0, 40.0), transform)
    expected = (30.881001, 37.334324)
    ok = abs(observed[0] - expected[0]) <= 1e-4 and abs(observed[1] - expected[1]) <= 1e-4
    detail = (
        f"(30, 40) -> ({observed[0]:.6f}, {observed[1]:.6f}); "
        f"expected ({expected[0]}, {expected[1]}) within 1e-4 mm"
    )

    convention = rules.apply_calibration((10.0, 0.0), {"rotation": {"angle": 90}})
    convention_ok = abs(convention[0]) <= 1e-9 and abs(convention[1] - 10.0) <= 1e-9
    detail += (
        f"; 90 degrees maps (10, 0) to ({convention[0]:.6f}, {convention[1]:.6f}), "
        "expected (0, 10) page-clockwise"
    )
    return ok and convention_ok, detail


def _calibration_identity() -> tuple[bool, str]:
    """CS-118: an identity profile leaves coordinates unchanged."""

    document = rules.load_document(
        HERE / "fixtures" / "calibrationspec" / "valid" / "identity_minimal.yaml"
    )
    transform = document.get("transform")
    samples = [(0.0, 0.0), (10.0, 20.0), (50.5, 30.25)]
    for point in samples:
        observed = rules.apply_calibration(point, transform)
        if abs(observed[0] - point[0]) > 1e-9 or abs(observed[1] - point[1]) > 1e-9:
            return _failed(f"identity profile moved {point} to {observed}")
    return True, f"identity profile leaves {len(samples)} sample points unchanged"


def _calibration_yaml_json_equivalence() -> tuple[bool, str]:
    """CS-120: YAML and JSON forms parse to the same object model."""

    base = HERE / "fixtures" / "calibrationspec" / "valid"
    as_yaml = rules.load_document(base / "profile.yaml")
    as_json = rules.load_document(base / "profile.json")
    if as_yaml != as_json:
        return _failed("YAML and JSON forms produce different object models")

    samples = [(0.0, 0.0), (30.0, 40.0)]
    for point in samples:
        from_yaml = rules.apply_calibration(point, as_yaml.get("transform"))
        from_json = rules.apply_calibration(point, as_json.get("transform"))
        if abs(from_yaml[0] - from_json[0]) > 1e-12 or abs(from_yaml[1] - from_json[1]) > 1e-12:
            return _failed(f"forms disagree for {point}: {from_yaml} vs {from_json}")
    return True, f"YAML and JSON profiles agree on {len(samples)} sampled coordinates"


def _calibration_angle_normalization() -> tuple[bool, str]:
    """CS-106: any finite rotation angle is normalized for evaluation."""

    point = (10.0, 0.0)
    pairs = [(450.0, 90.0), (-395.5, -35.5), (720.0, 0.0)]
    for raw, normalized in pairs:
        observed = rules.apply_calibration(point, {"rotation": {"angle": raw}})
        reference = rules.apply_calibration(point, {"rotation": {"angle": normalized}})
        if abs(observed[0] - reference[0]) > 1e-9 or abs(observed[1] - reference[1]) > 1e-9:
            return _failed(f"angle {raw} gave {observed}, expected the {normalized} result")
    return True, "450, -395.5 and 720 degrees match their normalized equivalents"


def _stockspec_yaml_json_equivalence() -> tuple[bool, str]:
    """SS-101: YAML is canonical and equivalent JSON has the same object model."""

    base = HERE / "fixtures" / "stockspec" / "valid"
    as_yaml = rules.load_document(base / "generic_3x7.yaml")
    as_json = rules.load_document(base / "generic_3x7.json")
    if as_yaml != as_json:
        return _failed("YAML and JSON forms produce different object models")
    diagnostics = rules.validate("stockspec", as_json)
    if diagnostics:
        return _failed("the JSON form is rejected: " + "; ".join(d.render() for d in diagnostics))
    return True, "YAML and JSON forms parse to the same model and both validate"


def _diagnostic_location() -> tuple[bool, str]:
    """CN-106: a rejection names the offending path, not just the document."""

    document = rules.load_document(
        HERE / "fixtures" / "renderspec" / "invalid" / "duplicate_object_id.json"
    )
    errors = [d for d in rules.validate("renderspec", document) if d.severity == "error"]
    if not errors:
        return _failed("expected a rejection, document was accepted")
    missing = [d for d in errors if not d.path]
    if missing:
        return _failed("diagnostics without a path: " + "; ".join(d.render() for d in missing))
    return True, f"{len(errors)} diagnostic(s) name a path, e.g. {errors[0].path}"


def _report_is_well_formed() -> tuple[bool, str]:
    """CR-1 to CR-7: the report the runner emits satisfies the format."""

    sample = [
        (True, "RS-101", "minimal label accepted"),
        (False, "RS-102", "document id with a space was accepted"),
        (True, "SS-105", "pitch smaller than label rejected"),
        (None, "PH-101", "no printer available"),
    ]
    report = build_report(sample)
    problems = validate_report(report) + validate_report_schema(report)
    if problems:
        return _failed("; ".join(problems))

    statuses = {entry["requirement"]: entry["status"] for entry in report["results"]}
    environment = report["environment"]
    commit = environment.get("suite_commit")
    build = environment.get("zlib")
    revision = os.environ.get("GITHUB_SHA") or _git_revision()
    checks = {
        "RS-101 passes": statuses.get("RS-101") == "pass",
        "RS-102 fails": statuses.get("RS-102") == "fail",
        "unexecuted requirements are not-tested": any(
            entry["status"] == "not-tested" for entry in report["results"]
        ),
        "a conditional requirement is not-applicable": (
            statuses.get("AP-114") == "not-applicable"
            and any(
                entry["requirement"] == "AP-114" and entry.get("reason")
                for entry in report["results"]
            )
        ),
        "a skipped case is not-tested with its reason": (
            statuses.get("PH-101") == "not-tested"
            and any(
                entry["requirement"] == "PH-101"
                and entry.get("reason") == "no printer available"
                for entry in report["results"]
            )
        ),
        "the API profile is claimed": "CP-API" in report["profiles"],
        "summary counts the failure": report["summary"]["failed"] == 1,
        "every profile is listed": report["profiles"] == list(PROFILE_REQUIREMENTS),
        # A report whose environment does not say which revision and which zlib
        # built the artifacts cannot explain a digest that differs by platform.
        "environment names the suite commit": commit
        == (revision or "unknown")
        or (revision is None and re.fullmatch(r"[0-9a-f]{40}", str(commit)) is not None),
        "environment names the zlib build": isinstance(build, str)
        and build.startswith(zlib.ZLIB_RUNTIME_VERSION),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return _failed("report checks failed: " + ", ".join(broken))

    summary = report["summary"]
    return True, (
        f"{summary['total']} entries across {len(report['profiles'])} profiles: "
        f"{summary['passed']} pass, {summary['failed']} fail, "
        f"{summary['not_applicable']} not-applicable, {summary['not_tested']} not-tested, "
        f"from commit {str(commit)[:12]} built with zlib {build}"
    )


COMPUTATIONS = {
    **api_cases.CHECKS,
    **engine_cases.CHECKS,
    **pipeline_cases.CHECKS,
    **renderer_cases.CHECKS,
    "calibration_worked_example": _calibration_worked_example,
    "calibration_identity": _calibration_identity,
    "calibration_yaml_json_equivalence": _calibration_yaml_json_equivalence,
    "calibration_angle_normalization": _calibration_angle_normalization,
    "stockspec_yaml_json_equivalence": _stockspec_yaml_json_equivalence,
    "diagnostic_location": _diagnostic_location,
    "report_is_well_formed": _report_is_well_formed,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run OpenLabelServer conformance cases.")
    parser.add_argument(
        "--filter",
        metavar="PREFIX",
        help="only run requirement IDs starting with this prefix (e.g. SS)",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="only print failures")
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit a ConformanceSpec report as JSON instead of the per-case lines",
    )
    args = parser.parse_args(argv)

    if args.json and args.filter:
        parser.error(
            "--json cannot be combined with --filter: a report must cover every "
            "requirement of its claimed profiles (CR-2)"
        )

    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    problems = audit_requirement_coverage(
        cases,
        COMPUTATIONS,
        PROFILE_REQUIREMENTS,
        NOT_TESTED_REASONS,
        NOT_APPLICABLE_REASONS,
        PRINTER_NOT_TESTED_REASONS,
    )
    if problems:
        for problem in problems:
            print(f"audit: {problem}", file=sys.stderr)
        print(
            f"{len(problems)} problem(s) in the suite's own claim bookkeeping; "
            "no case was run.",
            file=sys.stderr,
        )
        return 1

    prefix = (args.filter or "").upper()

    results: list[tuple[bool | None, str, str]] = []
    for case in cases["documents"]:
        requirement = case["requirement"]
        if prefix and not requirement.startswith(prefix):
            continue
        ok, detail = run_document_case(case)
        results.append((ok, requirement, f"{case['description']} — {detail}"))

    for case in cases["computations"]:
        requirement = case["requirement"]
        if prefix and not requirement.startswith(prefix):
            continue
        check = COMPUTATIONS.get(case["check"])
        if check is None:
            results.append((False, requirement, f"unknown computation {case['check']!r}"))
            continue
        try:
            ok, detail = check()
        except NotTested as exc:
            results.append((None, requirement, exc.reason))
            continue
        results.append((ok, requirement, f"{case['description']} — {detail}"))

    failures = [result for result in results if result[0] is False]

    if args.json:
        report = build_report(results)
        problems = validate_report(report) + validate_report_schema(report)
        if problems:
            for problem in problems:
                print(f"report: schema: {problem}", file=sys.stderr)
            return 1
        print(json.dumps(report, indent=2))
        if failures:
            print(f"{len(failures)} case(s) failed.", file=sys.stderr)
            return 1
        return 0

    for ok, requirement, detail in results:
        if ok is True and args.quiet:
            continue
        if ok is None:
            print(f"NOT-TESTED  {requirement:<12} {detail}")
        else:
            print(f"{'PASS' if ok else 'FAIL'}  {requirement:<12} {detail}")

    passed = sum(1 for ok, _, _ in results if ok is True)
    untested = sum(1 for ok, _, _ in results if ok is None)
    print()
    print(f"{passed}/{len(results)} conformance cases passed.")
    if untested:
        print(f"{untested} case(s) not tested.")
    if failures:
        print(f"{len(failures)} case(s) failed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
