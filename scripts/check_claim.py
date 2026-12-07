#!/usr/bin/env python3
"""Check the published claim in CONFORMANCE.md against the suite that backs it.

The claim is prose, and prose drifts: a profile can leave the claimed table, a
requirement can lose its case, a count can stop matching the report. This gate
reads the claimed-profile table, the "not claimed" sentence, the results table
and the counts from CONFORMANCE.md and compares them with

- the profiles ConformanceSpec §3 defines,
- `PROFILE_REQUIREMENTS` in tests/conformance/runner.py,
- `NOT_TESTED_REASONS` and `NOT_APPLICABLE_REASONS`,
- and, when `--report` names one, a report the suite produced.

Usage:
    python3 scripts/check_claim.py
    python3 scripts/check_claim.py --report conformance-report.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECIFICATION = ROOT / "specs" / "conformance" / "specification.md"
CLAIM = ROOT / "CONFORMANCE.md"
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import runner  # noqa: E402

NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}

PROFILE_ROW = re.compile(r"^\|\s*`(CP-[A-Z]+)`\s*\|", re.MULTILINE)
RESULT_ROW = re.compile(
    r"^\|\s*`([A-Z]{2}-\d{3})`\s*\|\s*(not-applicable|not-tested)\s*\|\s*(.*?)\s*\|$",
    re.MULTILINE,
)
COUNTS = re.compile(r"(\w+) requirement is `not-applicable` and (\w+) are `not-tested`")
PROFILE_ID = re.compile(r"`(CP-[A-Z]+)`")


def _section(text: str, heading: str, end: str) -> str:
    """The text between two headings, or an empty string when either is absent."""

    if heading not in text or end not in text:
        return ""
    start = text.index(heading) + len(heading)
    return text[start : text.index(end, start)]


def specification_profiles(text: str) -> list[str]:
    """The profile ids ConformanceSpec §3 defines, in table order."""

    return PROFILE_ROW.findall(_section(text, "## 3.", "## 4."))


def claimed_profiles(text: str) -> list[str]:
    """The profile ids CONFORMANCE.md's claimed table lists, in table order."""

    return PROFILE_ROW.findall(_section(text, "## Claimed profiles", "## Report"))


def unclaimed_profiles(text: str) -> list[str]:
    """The profile ids the "not claimed" sentence of CONFORMANCE.md names."""

    for paragraph in text.split("\n\n"):
        if "**not\nclaimed**" in paragraph or "**not claimed**" in paragraph:
            return list(dict.fromkeys(PROFILE_ID.findall(paragraph)))
    return []


def claimed_counts(text: str) -> tuple[int, int] | None:
    """The `(not-applicable, not-tested)` counts the claim states, if stated."""

    match = COUNTS.search(" ".join(text.split()))
    if match is None:
        return None
    first, second = (NUMBER_WORDS.get(word.lower()) for word in match.groups())
    if first is None or second is None:
        return None
    return first, second


def result_rows(text: str) -> dict[str, tuple[str, str]]:
    """The results table as requirement → (status, reason cell)."""

    section = _section(text, "## Results that are not passes", "## ")
    rows: dict[str, tuple[str, str]] = {}
    for requirement, status, reason in RESULT_ROW.findall(section):
        rows[requirement] = (status, reason)
    return rows


def expected_non_passes(
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
) -> dict[str, str]:
    """Requirement → status for every recorded reason inside a claimed profile."""

    claimed = {requirement for requirements in profiles.values() for requirement in requirements}
    expected = {
        requirement: "not-applicable" for requirement in not_applicable if requirement in claimed
    }
    for requirement in not_tested:
        if requirement in claimed:
            expected[requirement] = "not-tested"
    return expected


def check_claim(
    claim_text: str,
    spec_text: str,
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
    report: dict | None = None,
) -> list[str]:
    """Every way CONFORMANCE.md and the suite that backs it disagree."""

    problems: list[str] = []
    defined = specification_profiles(spec_text)
    claimed = claimed_profiles(claim_text)
    stated_unclaimed = unclaimed_profiles(claim_text)

    if not defined:
        problems.append("specs/conformance/specification.md has no section 3 profile table")
    if not claimed:
        problems.append("CONFORMANCE.md has no claimed-profile table")

    listed = list(profiles)
    if claimed != listed:
        problems.append(f"the claimed table lists {claimed} and the runner claims {listed}")
    for profile in claimed:
        if profile not in defined:
            problems.append(f"the claimed table names {profile}, which section 3 does not define")

    missing_from_claim = [profile for profile in defined if profile not in claimed]
    if set(stated_unclaimed) != set(missing_from_claim):
        problems.append(
            f"the unclaimed sentence names {stated_unclaimed} and section 3 leaves "
            f"{missing_from_claim} unclaimed"
        )

    expected = expected_non_passes(profiles, not_tested, not_applicable)
    rows = result_rows(claim_text)
    if set(rows) != set(expected):
        absent = sorted(set(expected) - set(rows))
        extra = sorted(set(rows) - set(expected))
        if absent:
            problems.append(f"the results table omits {absent}")
        if extra:
            problems.append(f"the results table lists {extra}, which records no reason")
    for requirement, (status, reason) in sorted(rows.items()):
        if requirement in expected and status != expected[requirement]:
            problems.append(
                f"{requirement} is {status} in the table and "
                f"{expected[requirement]} in the reason tables"
            )
        if not reason:
            problems.append(f"{requirement} is listed without a reason")

    counts = claimed_counts(claim_text)
    if counts is None:
        problems.append("the claim states no not-applicable/not-tested counts")
    else:
        wanted = (
            sum(1 for status in expected.values() if status == "not-applicable"),
            sum(1 for status in expected.values() if status == "not-tested"),
        )
        if counts != wanted:
            problems.append(
                f"the claim states {counts[0]} not-applicable and {counts[1]} "
                f"not-tested, and the reason tables hold {wanted[0]} and {wanted[1]}"
            )

    if report is not None:
        reported = list(report.get("profiles") or [])
        if reported != claimed:
            problems.append(f"the report covers {reported} and the claim says {claimed}")
        summary = report.get("summary") or {}
        if summary.get("failed"):
            problems.append(
                f"the report has {summary['failed']} failed requirement(s) and the claim "
                "says none fail"
            )
        if counts is not None:
            observed = (summary.get("not_applicable"), summary.get("not_tested"))
            if observed != counts:
                problems.append(
                    f"the report counts {observed[0]} not-applicable and {observed[1]} "
                    f"not-tested, and the claim states {counts[0]} and {counts[1]}"
                )
        from_report = {
            str(entry.get("requirement")): str(entry.get("status"))
            for entry in report.get("results") or []
            if entry.get("status") in ("not-applicable", "not-tested")
        }
        from_claim = {requirement: status for requirement, (status, _) in rows.items()}
        if from_report != from_claim:
            problems.append(
                "the report's non-pass results and the claim's results table differ: "
                f"{from_report}"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the published conformance claim.")
    parser.add_argument(
        "--report",
        metavar="PATH",
        help="a report the suite produced; also checked when given",
    )
    args = parser.parse_args(argv)

    claim_text = CLAIM.read_text(encoding="utf-8")
    spec_text = SPECIFICATION.read_text(encoding="utf-8")
    report = None
    if args.report:
        path = Path(args.report)
        if not path.is_file():
            print(f"claim: {args.report} does not exist", file=sys.stderr)
            return 1
        report = json.loads(path.read_text(encoding="utf-8"))

    problems = check_claim(
        claim_text,
        spec_text,
        runner.PROFILE_REQUIREMENTS,
        runner.NOT_TESTED_REASONS,
        runner.NOT_APPLICABLE_REASONS,
        report,
    )
    if problems:
        for problem in problems:
            print(f"claim: {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s) between the claim and the suite", file=sys.stderr)
        return 1

    source = "the report and the runner" if report is not None else "the runner"
    print(f"the claim agrees with {source}: {len(runner.PROFILE_REQUIREMENTS)} profiles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
