#!/usr/bin/env python3
"""Check the published claim in CONFORMANCE.md, ROADMAP.md and CHECKLIST.md.

The claim is prose, and prose drifts: a profile can leave the claimed table, a
requirement can lose its case, a count can stop matching the report, a roadmap
row can keep calling claimed work pending, and a checklist can restate the
counts it read a release ago. This gate reads the claimed-profile table, the
"not claimed" sentence, the results table and the counts from CONFORMANCE.md,
ROADMAP.md's conformance status row, its milestone claims and its deferred
table, and CHECKLIST.md's Conformance section, and compares them with

- the profiles ConformanceSpec §3 defines,
- `PROFILE_REQUIREMENTS` in tests/conformance/runner.py,
- `NOT_TESTED_REASONS` and `NOT_APPLICABLE_REASONS`,
- the `module.attribute` names `MUTATIONS` in tests/conformance/mutations.py
  patches, which ROADMAP.md's harness row has to list exactly,
- and, when `--report` names one, a report the suite produced.

Usage:
    python3 scripts/check_claim.py
    python3 scripts/check_claim.py --report conformance-report.json
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECIFICATION = ROOT / "specs" / "conformance" / "specification.md"
CLAIM = ROOT / "CONFORMANCE.md"
ROADMAP = ROOT / "ROADMAP.md"
CHECKLIST = ROOT / "CHECKLIST.md"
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
REQUIREMENT_ID = re.compile(r"`([A-Z]{2}-\d{3})`")
STATUS_ROW = re.compile(r"^\|\s*Conformance suite\s*\|\s*(.*?)\s*\|\s*$", re.MULTILINE)
MILESTONE_ITEM = re.compile(r"^- \[([ xX])\]\s+(.*)$")
DEFERRED_ROW = re.compile(
    r"^\|(?!\s*Item\s*\|)(?!\s*-+\s*\|)\s*([^|]+?)\s*\|", re.MULTILINE
)
DEFERRED_HEADING = "## Tech Debt and Follow-Up Work"
HARNESS_ITEM = "Harness patches private renderer attributes"
MUTATIONS = ROOT / "tests" / "conformance" / "mutations.py"
# A backticked dotted name: `composition.object_matrix`, `fonts.Sfnt.subset`.
PATCHED = re.compile(r"`([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)`")
# Files the harness row also names, which are not patched attributes.
NOT_ATTRIBUTES = (".py", ".md", ".json", ".yaml", ".yml")
CHECKLIST_HEADING = "# Conformance"
CHECKLIST_END = "# Definition of Done"
# CHECKLIST.md has no table to read, so each restated claim is anchored by the
# sentence that states it: the profiles the suite runs, the not-tested count and
# its ids, the not-applicable id, the limitation, the families and the open ones.
CHECKLIST_PROFILES = re.compile(r"ConformanceSpec profiles (.+?) covers")
CHECKLIST_COUNTS = re.compile(r"(\w+) requirements of those profiles are reported as not-tested")
# The API bullet names its profiles in one parenthetical, so every id up to its
# close is read: an extra profile added there is a claim of that profile too.
API_CLAIM = re.compile(r"API Conformance \((.{0,160})")
RENDERER_CLAIM = re.compile(
    r"Renderer Conformance \(`(CP-[A-Z]+)`:\s*((?:`[A-Z]{2}-\*`(?:,\s*|\s+and\s+)?)+)"
)
FAMILY = re.compile(r"`([A-Z]{2})-\*`")
NOT_APPLICABLE_CLAIM = re.compile(r"`([A-Z]{2}-\d{3})` not-applicable")
LIMITATION_CLAIM = re.compile(r"`([A-Z]{2}-\d{3})` recorded as a limitation")
OPEN_CLAIM = re.compile(r"`(CP-[A-Z]+)` remains open")
LEFT_CLAIM = re.compile(r"`([A-Z]{2}-\d{3})` left to `(CP-[A-Z]+)`")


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


def roadmap_status(text: str) -> tuple[list[str], list[str], str]:
    """The claimed profiles, the unclaimed ones and the count word ROADMAP states.

    ROADMAP's status table states the profiles the suite claims before it links
    the claim and the ones it does not after it, so the two halves are read
    apart: a profile that moves from the first half to the second is exactly the
    stale "pending" prose this gate exists to catch.
    """

    match = STATUS_ROW.search(text)
    if match is None:
        return [], [], ""
    cell = match.group(1)
    before, _, after = cell.partition("see [CONFORMANCE.md]")
    count = re.match(r"(\w+)\s+profiles?\b", cell)
    word = count.group(1) if count else ""
    return PROFILE_ID.findall(before), PROFILE_ID.findall(after), word


def roadmap_milestones(text: str) -> list[tuple[bool, str]]:
    """Every milestone checkbox as `(checked, its text with wrapped lines joined)`.

    A milestone wraps across lines in the Markdown source, and the profile ids a
    claim states are on the later ones, so the continuation lines are joined
    before the ids are read.
    """

    items: list[tuple[bool, str]] = []
    joining = False
    for line in text.splitlines():
        match = MILESTONE_ITEM.match(line)
        if match:
            items.append((match.group(1).lower() == "x", match.group(2).strip()))
            joining = True
        elif joining and line.strip() and line[:1].isspace():
            checked, body = items[-1]
            items[-1] = (checked, f"{body} {line.strip()}")
        else:
            joining = False
    return items


def roadmap_deferred_items(text: str) -> list[str]:
    """The Item cell of every row in ROADMAP's Tech Debt and Follow-Up Work table."""

    section = _section(text, DEFERRED_HEADING, "## How This Document Changes")
    return [item.strip() for item in DEFERRED_ROW.findall(section)]


def patched_attributes(source: str) -> list[str]:
    """The `module.attribute` names `MUTATIONS` patches, in table order.

    The row that lists them is prose, and prose drifts: `postscript._type42` joined
    the harness in a later mutation while the row still listed the six attributes
    before it. Reading the table the harness actually runs means the row cannot
    outlive the mutations it describes.
    """

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    names: list[str] = []
    for node in tree.body:
        # The table is annotated, so it is an `AnnAssign` rather than an `Assign`.
        if isinstance(node, ast.AnnAssign):
            target = node.target.id if isinstance(node.target, ast.Name) else ""
            value = node.value
        elif isinstance(node, ast.Assign):
            names_assigned = [
                target.id for target in node.targets if isinstance(target, ast.Name)
            ]
            target = names_assigned[0] if names_assigned else ""
            value = node.value
        else:
            continue
        if target != "MUTATIONS" or value is None:
            continue
        for element in getattr(value, "elts", ()):
            if not isinstance(element, ast.Call):
                continue
            keywords = {kw.arg: kw.value for kw in element.keywords if kw.arg}
            module = keywords.get("module")
            attribute = keywords.get("attribute")
            if module is None:
                continue
            if not isinstance(attribute, ast.Constant):
                continue
            if not isinstance(attribute.value, str):
                continue
            names.append(f"{ast.unparse(module)}.{attribute.value}")
        break
    return list(dict.fromkeys(names))


def harness_row(text: str) -> str | None:
    """ROADMAP's deferred row that lists the attributes the harness patches."""

    section = _section(text, DEFERRED_HEADING, "## How This Document Changes")
    for line in section.splitlines():
        if line.startswith("|") and HARNESS_ITEM in line:
            return line
    return None


def check_harness_row(text: str, mutations_source: str) -> list[str]:
    """Every way ROADMAP's harness row disagrees with the mutation table.

    A mutation that patches a new private attribute makes the row's list
    incomplete, and a refactor that renames one makes it name an attribute nothing
    patches. Both leave prose that promises the harness breaks loudly on a rename
    while the row itself has drifted, so the row is compared with the table.
    """

    problems: list[str] = []
    actual = patched_attributes(mutations_source)
    if not actual:
        problems.append("tests/conformance/mutations.py publishes no patched attributes")
        return problems
    row = harness_row(text)
    if row is None:
        problems.append(f"ROADMAP.md defers no {HARNESS_ITEM!r} row")
        return problems
    named = {
        name for name in PATCHED.findall(row) if not name.endswith(NOT_ATTRIBUTES)
    }
    missing = sorted(set(actual) - named)
    stale = sorted(named - set(actual))
    if missing:
        problems.append(
            f"ROADMAP.md's harness row omits {missing}, which mutations.py patches"
        )
    if stale:
        problems.append(
            f"ROADMAP.md's harness row names {stale}, which mutations.py does not patch"
        )
    return problems


def checklist_claims(text: str) -> str:
    """CHECKLIST.md's Conformance section with its wrapped lines joined."""

    return " ".join(_section(text, CHECKLIST_HEADING, CHECKLIST_END).split())


def checklist_profiles(section: str) -> tuple[list[str], str]:
    """The profiles CHECKLIST names as run, then the engine profile it adds.

    The sentence names the profiles `tests/conformance/` executes and then adds
    `CP-CE` for the calibration engine, so the last id is read apart: it is
    claimed by its own mention rather than by the list.
    """

    match = CHECKLIST_PROFILES.search(section)
    if match is None:
        return [], ""
    ids = PROFILE_ID.findall(match.group(1))
    if not ids:
        return [], ""
    return ids[:-1], ids[-1]


def check_checklist(
    text: str,
    defined: list[str],
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
) -> list[str]:
    """Every way CHECKLIST.md's restated claim and counts disagree with the suite.

    CHECKLIST restates the claim without a table to read: the profiles it runs, a
    count of the requirements it reports `not-tested`, the ids behind that count,
    the one `not-applicable` id, the requirement it records as a limitation, the
    renderer families it claims and the profiles it leaves open. Each statement is
    compared with `PROFILE_REQUIREMENTS` and both reason tables, so a profile the
    runner stops claiming or a reason that becomes a pass cannot leave the
    checklist agreeing with a claim the suite no longer makes.
    """

    problems: list[str] = []
    section = checklist_claims(text)
    if not section:
        return ["CHECKLIST.md has no Conformance section"]

    listed = list(profiles)
    document, engine = checklist_profiles(section)
    if not document:
        problems.append("CHECKLIST.md names no ConformanceSpec profiles it runs")
    claimed = [*document, engine] if engine else list(document)
    api = API_CLAIM.search(section)
    renderer = RENDERER_CLAIM.search(section)
    if api is not None:
        claimed += PROFILE_ID.findall(api.group(1))
    if renderer is not None:
        claimed.append(renderer.group(1))
    claimed = list(dict.fromkeys(profile for profile in claimed if profile))

    for profile in listed:
        if profile not in claimed:
            problems.append(
                f"CHECKLIST.md never claims {profile}, which the runner claims"
            )
    for profile in claimed:
        if profile not in listed:
            problems.append(f"CHECKLIST.md claims {profile} and the runner does not")
        elif profile not in defined:
            problems.append(
                f"CHECKLIST.md names {profile}, which section 3 does not define"
            )

    text_profiles = [
        profile for profile in dict.fromkeys([*document, engine]) if profile in profiles
    ]
    expected_not_tested = {
        requirement
        for profile in text_profiles
        for requirement in profiles[profile]
        if requirement in not_tested
    }
    counts = CHECKLIST_COUNTS.search(section)
    if counts is None:
        problems.append("CHECKLIST.md states no count of the requirements it reports not-tested")
    else:
        stated = NUMBER_WORDS.get(counts.group(1).lower())
        if stated != len(expected_not_tested):
            problems.append(
                f"CHECKLIST.md says {counts.group(1)} requirements of {text_profiles} "
                f"are not-tested and the reason tables hold {len(expected_not_tested)}"
            )
        tail = section[counts.start() :]
        end = tail.find(". ")
        named = {
            requirement
            for requirement in REQUIREMENT_ID.findall(tail[: end if end != -1 else len(tail)])
            if requirement in not_tested
        }
        if named != expected_not_tested:
            problems.append(
                f"CHECKLIST.md names {sorted(named)} as not-tested and the reason "
                f"tables hold {sorted(expected_not_tested)} for those profiles"
            )

    for requirement in NOT_APPLICABLE_CLAIM.findall(section):
        if requirement not in not_applicable:
            problems.append(
                f"CHECKLIST.md calls {requirement} not-applicable and the reason "
                "tables do not"
            )
        elif not any(requirement in entries for entries in profiles.values()):
            problems.append(
                f"CHECKLIST.md calls {requirement} not-applicable and no claimed "
                "profile contains it"
            )

    for requirement in LIMITATION_CLAIM.findall(section):
        if requirement not in not_tested:
            problems.append(
                f"CHECKLIST.md records {requirement} as a limitation and the reason "
                "tables record no not-tested reason for it"
            )

    if renderer is not None:
        profile, families = renderer.group(1), renderer.group(2)
        if profile in profiles:
            shared = set.intersection(*(set(entries) for entries in profiles.values()))
            expected = {
                requirement[:2]
                for requirement in profiles[profile]
                if requirement not in shared
            }
            stated_families = set(FAMILY.findall(families))
            if stated_families != expected:
                problems.append(
                    f"CHECKLIST.md's {profile} bullet lists {sorted(stated_families)} "
                    f"and the runner's {profile} holds {sorted(expected)}"
                )

    for profile in OPEN_CLAIM.findall(section):
        if profile in listed:
            problems.append(
                f"CHECKLIST.md says {profile} remains open and the runner claims it"
            )
        elif profile not in defined:
            problems.append(
                f"CHECKLIST.md names {profile}, which section 3 does not define"
            )

    for requirement, profile in LEFT_CLAIM.findall(section):
        if any(requirement in entries for entries in profiles.values()):
            problems.append(
                f"CHECKLIST.md leaves {requirement} to {profile} and a claimed "
                "profile contains it"
            )
    return problems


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


def check_roadmap(
    text: str,
    defined: list[str],
    listed: list[str],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
    mutations_source: str,
) -> list[str]:
    """Every way ROADMAP.md's conformance prose disagrees with the suite.

    ROADMAP restates the claim three times — a status row, the v1.0 milestone and
    the items it defers — and each restatement can outlive the suite, the way the
    "`CP-API` pending" row did. A profile called unclaimed or deferred after the
    runner claimed it, a claimed list that has lost one, a count word that no
    longer matches and a checked milestone for a requirement the suite records as
    unobservable all fail here rather than being left to a reader to notice. The
    deferred table's harness row is compared with the mutations themselves, because
    a list of private attributes is exactly the kind of detail a new mutation
    leaves behind.
    """

    problems: list[str] = []
    claimed, unclaimed, count = roadmap_status(text)
    if not claimed and not unclaimed:
        problems.append("ROADMAP.md's status table has no conformance row")
    elif claimed != listed:
        problems.append(
            f"ROADMAP.md's status row names {claimed} as claimed and the runner claims "
            f"{listed}"
        )
    if count and NUMBER_WORDS.get(count.lower()) != len(listed):
        problems.append(
            f"ROADMAP.md says {count} profiles are claimed and the runner claims {len(listed)}"
        )
    for profile in unclaimed:
        if profile in listed:
            problems.append(f"ROADMAP.md says {profile} is unclaimed and the suite claims it")
        elif profile not in defined:
            problems.append(f"ROADMAP.md names {profile}, which section 3 does not define")

    recorded = {
        **{requirement: "not-tested" for requirement in not_tested},
        **{requirement: "not-applicable" for requirement in not_applicable},
    }
    for checked, line in roadmap_milestones(text):
        named = PROFILE_ID.findall(line)
        if "claimed" in line and set(named) != set(listed):
            problems.append(
                f"ROADMAP.md's milestone says {sorted(named)} are claimed and the runner "
                f"claims {sorted(listed)}"
            )
        if not checked:
            continue
        for profile in named:
            if profile not in listed:
                problems.append(f"ROADMAP.md marks {profile} done and the suite does not claim it")
        for requirement in REQUIREMENT_ID.findall(line):
            if requirement in recorded:
                problems.append(
                    f"ROADMAP.md marks {requirement} done and the suite records it "
                    f"{recorded[requirement]}"
                )

    if DEFERRED_HEADING not in text:
        problems.append("ROADMAP.md has no Tech Debt and Follow-Up Work section")
    for item in roadmap_deferred_items(text):
        for profile in PROFILE_ID.findall(item):
            if profile in listed:
                problems.append(f"ROADMAP.md defers {profile}, which the suite claims")
            elif profile not in defined:
                problems.append(
                    f"ROADMAP.md defers {profile}, which section 3 does not define"
                )
    problems += check_harness_row(text, mutations_source)
    return problems


def check_claim(
    claim_text: str,
    spec_text: str,
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
    *,
    report: dict | None = None,
    roadmap_text: str,
    mutations_text: str | None = None,
    checklist_text: str | None = None,
) -> list[str]:
    """Every way CONFORMANCE.md, ROADMAP.md, CHECKLIST.md and the suite disagree."""

    if mutations_text is None:
        mutations_text = MUTATIONS.read_text(encoding="utf-8")
    if checklist_text is None:
        checklist_text = CHECKLIST.read_text(encoding="utf-8")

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

    problems += check_roadmap(
        roadmap_text, defined, listed, not_tested, not_applicable, mutations_text
    )
    problems += check_checklist(
        checklist_text, defined, profiles, not_tested, not_applicable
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

    roadmap_text = ROADMAP.read_text(encoding="utf-8")
    checklist_text = CHECKLIST.read_text(encoding="utf-8")
    problems = check_claim(
        claim_text,
        spec_text,
        runner.PROFILE_REQUIREMENTS,
        runner.NOT_TESTED_REASONS,
        runner.NOT_APPLICABLE_REASONS,
        report=report,
        roadmap_text=roadmap_text,
        checklist_text=checklist_text,
    )
    if problems:
        for problem in problems:
            print(f"claim: {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s) between the claim and the suite", file=sys.stderr)
        return 1

    source = "the report and the runner" if report is not None else "the runner"
    print(
        f"the claim, the roadmap and the checklist agree with {source}: "
        f"{len(runner.PROFILE_REQUIREMENTS)} profiles"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
