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
- `NOT_TESTED_REASONS`, `PRINTER_NOT_TESTED_REASONS` and `NOT_APPLICABLE_REASONS`,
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
# CHECKLIST.md states its claims in prose, so each is anchored by the sentence or
# bullet that states it: the profiles the suite runs, the not-tested count and its
# ids, each reason it records, the renderer families and the profiles left open.
CHECKLIST_RUNS = re.compile(r"ConformanceSpec profiles (.+?) covers")
CHECKLIST_COUNTS = re.compile(
    r"(\w+) requirements of those profiles are reported as not-tested"
)
CHECKLIST_REASON = re.compile(
    r"`([A-Z]{2}-\d{3})` (not-applicable|recorded as a limitation)"
)
# The bullet is read up to its closing "records)", so a profile added beside
# `CP-API` is read as a claim of that profile too.
CHECKLIST_API = re.compile(r"API Conformance \((.*?) records\)")
CHECKLIST_PIPE = re.compile(r"Pipeline Conformance \(`(CP-[A-Z]+)`:")
CHECKLIST_FAMILIES = re.compile(r"Renderer Conformance \(`(CP-[A-Z]+)`: (.+?) executed")
CHECKLIST_FAMILY = re.compile(r"`([A-Z]{2})-\*`")
CHECKLIST_OPEN = re.compile(r"`(CP-[A-Z]+)` remains open")
CHECKLIST_LEFT = re.compile(r"`([A-Z]{2}-\d{3})` left to `(CP-[A-Z]+)`")
# CONFORMANCE.md's Environments section describes what CI runs, so it is read
# against the workflow that runs it: the cases the determinism job filters, the
# platforms both jobs run on, the raster artifacts the two platforms upload and
# the job that needs both. Its Limitations section explains the requirements the
# suite cannot execute, so each one it names has to still be recorded there.
WORKFLOW = ROOT / ".github" / "workflows" / "test.yml"
ENVIRONMENTS_HEADING = "## Environments"
LIMITATIONS_HEADING = "## Limitations"
REPRODUCING_HEADING = "## Reproducing"
SUITE_JOB = "specification-tests"
DETERMINISM_JOB = "determinism-windows"
RASTERS_JOB = "cross-platform-rasters"
JOB_HEADING = re.compile(r"^  ([A-Za-z0-9_-]+):\s*$")
RUNS_ON = re.compile(r"^\s*runs-on:\s*(\S+)\s*$", re.MULTILINE)
NEEDS = re.compile(r"^\s*needs:\s*(.+)$", re.MULTILINE)
CASE_FILTER = re.compile(r"--filter[ =]([A-Za-z0-9-]+)")
ENVIRONMENT_CASES = re.compile(r"that job runs (.+?) case")
ENVIRONMENT_PLATFORMS = re.compile(
    r"The suite runs on `(\S+)` .*?determinism job on `(\S+)`"
)
RASTER_ARTIFACT = re.compile(r"`(conformance-rasters-[a-z0-9-]+)`")
WILDCARD = re.compile(r"`([A-Z]{2})-\*`")
STATUS_WORDS = re.compile(r"\b(not-tested|untested|not-applicable)\b")
OUT_OF_SET = re.compile(r"`([A-Z]{2}-\d{3})` out of the set")
LIMITATION_BULLET = re.compile(r"^- \*\*")
# The bold label of a limitation names what it explains; other ids a bullet cites
# (a case it uses as evidence) are not claims that the requirement is unobservable.
LIMITATION_LABEL = re.compile(r"\*\*(.+?)\*\*")
# ROADMAP's Current Status section is read against the repository it describes:
# the files its governance row calls complete, the specification each published
# row names, the directories its implementation row names, the frontend state
# both that row and the phase line state, and the release pipeline its Docker/CI
# row calls pending. A row the gate does not know fails, so a new status row
# cannot join the table unchecked.
STATUS_END = "## Guiding Priorities"
PHASE_LINE = re.compile(r"^\*\*Phase:\*\*\s*(.+)$", re.MULTILINE)
STATUS_CELLS = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$", re.MULTILINE)
SPEC_VERSION = re.compile(r"\bv?(\d+\.\d+)\b")
RELEASE_TRIGGER = re.compile(r"^\s{0,4}(?:release|tags):", re.MULTILINE)
# The phase line says the print path needs a printer; a claimed `PH-*` requirement
# would contradict that, whether the line reads "need" or "needs" a printer.
PRINTER_CLAIM = re.compile(r"\bneeds? a printer\b")
GOVERNANCE_FILES = (
    "AGENTS.md",
    "CHANGELOG.md",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "LICENSE",
    "README.md",
    "ROADMAP.md",
    "SECURITY.md",
    ".github/CODEOWNERS",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE",
)
PLATFORM_FILES = (
    "docker/docker-compose.yml",
    "docker/docker-compose.dev.yml",
    "docker/docker-compose.prod.yml",
    ".github/workflows/lint.yml",
    ".github/workflows/test.yml",
)
REFERENCE_DIRECTORIES = ("renderer", "backend", "printing")
SPEC_DIRECTORIES = {
    "RenderSpec v1.0": "renderspec",
    "StockSpec v1.0": "stockspec",
    "CalibrationSpec v1.0": "calibrationspec",
    "REST API v1.0": "api",
    "Conformance specification": "conformance",
}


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


def check_checklist(
    text: str,
    defined: list[str],
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
) -> list[str]:
    """Every way CHECKLIST.md's restated claim and counts disagree with the suite.

    CHECKLIST restates the claim without a table: the profiles it runs and claims,
    a count of the requirements it reports `not-tested` with the ids behind it,
    each reason it records, the renderer families it claims and the profiles it
    leaves open or to another profile. Each statement is compared with
    `PROFILE_REQUIREMENTS` and both reason tables, so a reason that gains a case or
    a profile the runner claims cannot leave the checklist agreeing with a claim
    the suite no longer makes.
    """

    problems: list[str] = []
    section = checklist_claims(text)
    if not section:
        return ["CHECKLIST.md has no Conformance section"]

    def complain(problem: str) -> None:
        problems.append(f"CHECKLIST.md {problem}")

    listed = list(profiles)
    runs = CHECKLIST_RUNS.search(section)
    ran = PROFILE_ID.findall(runs.group(1)) if runs else []
    api = CHECKLIST_API.search(section)
    renderer = CHECKLIST_FAMILIES.search(section)
    pipe = CHECKLIST_PIPE.search(section)
    claimed = list(ran)
    if api is not None:
        claimed += PROFILE_ID.findall(api.group(1))
    if renderer is not None:
        claimed.append(renderer.group(1))
    if pipe is not None:
        claimed.append(pipe.group(1))
    claimed = list(dict.fromkeys(claimed))
    opened = CHECKLIST_OPEN.findall(section)
    for profile in dict.fromkeys([*claimed, *opened]):
        if profile not in defined:
            complain(f"names {profile}, which section 3 does not define")
    for profile in listed:
        if profile not in claimed:
            complain(f"never claims {profile}, which the runner claims")
    for profile in claimed:
        if profile not in listed:
            complain(f"claims {profile} and the runner does not")
    for profile in opened:
        if profile in listed:
            complain(f"says {profile} remains open and the runner claims it")

    expected = {
        requirement
        for profile in ran
        if profile in profiles
        for requirement in profiles[profile]
        if requirement in not_tested
    }
    counts = CHECKLIST_COUNTS.search(section)
    if counts is None:
        complain("states no count of the requirements it reports not-tested")
    else:
        if NUMBER_WORDS.get(counts.group(1).lower()) != len(expected):
            complain(
                f"says {counts.group(1)} requirements of {ran} are not-tested and "
                f"the reason tables hold {len(expected)}"
            )
        tail = section[counts.start() :]
        end = tail.find(". ")
        named = {
            requirement
            for requirement in REQUIREMENT_ID.findall(tail[: end if end != -1 else len(tail)])
            if requirement in not_tested
        }
        if named != expected:
            complain(
                f"names {sorted(named)} as not-tested and the reason tables hold "
                f"{sorted(expected)} for those profiles"
            )

    for requirement, phrase in dict.fromkeys(CHECKLIST_REASON.findall(section)):
        if phrase == "not-applicable":
            if requirement not in not_applicable:
                complain(f"calls {requirement} not-applicable and the reason tables do not")
            elif not any(requirement in entries for entries in profiles.values()):
                complain(
                    f"calls {requirement} not-applicable and no claimed profile contains it"
                )
        elif requirement not in not_tested:
            complain(
                f"records {requirement} as a limitation and no not-tested reason covers it"
            )

    if renderer is not None and renderer.group(1) in profiles:
        profile = renderer.group(1)
        shared = set.intersection(*(set(entries) for entries in profiles.values()))
        expected_families = {
            requirement[:2]
            for requirement in profiles[profile]
            if requirement not in shared
        }
        stated = set(CHECKLIST_FAMILY.findall(renderer.group(2)))
        if stated != expected_families:
            complain(
                f"lists {sorted(stated)} families for {profile} and the runner's "
                f"{profile} holds {sorted(expected_families)}"
            )

    for requirement, profile in CHECKLIST_LEFT.findall(section):
        if any(requirement in entries for entries in profiles.values()):
            complain(
                f"leaves {requirement} to {profile} and a claimed profile contains it"
            )
    return problems


def status_rows(text: str) -> dict[str, str]:
    """ROADMAP's Current Status table as area → status cell."""

    rows: dict[str, str] = {}
    for area, status in STATUS_CELLS.findall(_section(text, "## Current Status", STATUS_END)):
        if area == "Area" or set(area) == {"-"}:
            continue
        rows[area] = status
    return rows


def phase_line(text: str) -> str:
    """ROADMAP's bolded phase line, or an empty string when it states none."""

    match = PHASE_LINE.search(text)
    return match.group(1).strip() if match else ""


def frontend_started(root: Path = ROOT) -> bool:
    """Whether `frontend/` holds an application rather than a placeholder.

    The roadmap says the frontend has not started, so the claim needs a fact to
    go stale against: a source tree, or a package manifest that declares a
    dependency or a script. The manifest is empty while the wave has not begun.
    """

    directory = root / "frontend"
    if (directory / "src").is_dir():
        return True
    package = directory / "package.json"
    if not package.is_file():
        return False
    try:
        data = json.loads(package.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return False
    return bool(data.get("dependencies") or data.get("scripts"))


def release_pipeline(root: Path = ROOT) -> bool:
    """Whether a workflow publishes a release: a release or tag trigger or a name."""

    workflows = root / ".github" / "workflows"
    for path in sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else ():
        if "release" in path.name.lower() or "publish" in path.name.lower():
            return True
        text = path.read_text(encoding="utf-8", errors="replace")
        if RELEASE_TRIGGER.search(text):
            return True
    return False


def check_status_rows(
    text: str, listed: list[str], profiles: dict[str, list[str]], root: Path = ROOT
) -> list[str]:
    """Every way ROADMAP's Current Status table disagrees with the repository.

    Each row states a fact about files: governance complete, specifications
    published at a version, the renderer and services in place, the frontend not
    started, platform scaffolding complete and the release pipeline pending. Each
    is read back from the tree, and a row the gate does not recognise fails rather
    than sitting in the table unchecked.
    """

    problems: list[str] = []
    rows = status_rows(text)
    if not rows:
        return ["ROADMAP.md's Current Status section has no Area/Status table"]
    started = frontend_started(root)
    for area, status in rows.items():
        if area == "Conformance suite":
            continue
        if area == "Governance & repository":
            absent = [name for name in GOVERNANCE_FILES if not (root / name).exists()]
            if absent:
                problems.append(
                    f"ROADMAP.md calls governance complete and {absent} do not exist"
                )
        elif area in SPEC_DIRECTORIES:
            if status.startswith("Published"):
                problems += published_spec(area, status, root)
        elif area == "Reference implementation":
            absent = [
                f"{name}/"
                for name in REFERENCE_DIRECTORIES
                if f"`{name}/`" in status and not (root / name).is_dir()
            ]
            if absent:
                problems.append(
                    f"ROADMAP.md names {absent} in its implementation row and they do not exist"
                )
            if "frontend not started" in status and started:
                problems.append(
                    "ROADMAP.md says the frontend is not started and frontend/ holds an "
                    "application"
                )
        elif area == "Docker / CI":
            publishes = release_pipeline(root)
            if "scaffolding complete" in status:
                absent = [name for name in PLATFORM_FILES if not (root / name).exists()]
                if absent:
                    problems.append(
                        f"ROADMAP.md calls platform scaffolding complete and {absent} do "
                        "not exist"
                    )
            if "release pipeline pending" in status and publishes:
                problems.append(
                    "ROADMAP.md says the release pipeline is pending and a workflow "
                    "publishes releases"
                )
            if "release workflow" in status and not publishes:
                problems.append(
                    "ROADMAP.md names a release workflow and no workflow publishes releases"
                )
        else:
            problems.append(
                f"ROADMAP.md's status table lists {area!r}, which scripts/check_claim.py "
                "does not check"
            )
    return problems


def published_spec(area: str, status: str, root: Path = ROOT) -> list[str]:
    """Why a row that calls a specification published is wrong, if it is.

    Published means the specification document exists, its title states the
    version the row claims, and a machine-readable contract sits beside it.
    """

    directory = SPEC_DIRECTORIES[area]
    document = root / "specs" / directory / "specification.md"
    if not document.is_file():
        return [
            f"ROADMAP.md calls {area} published and "
            f"specs/{directory}/specification.md does not exist"
        ]
    problems: list[str] = []
    title = document.read_text(encoding="utf-8", errors="replace").splitlines()[0].strip()
    version = SPEC_VERSION.search(status)
    if version is not None and f"v{version.group(1)}" not in title:
        problems.append(
            f"ROADMAP.md calls {area} published at v{version.group(1)} and the "
            f"specification's title says {title!r}"
        )
    if not any(
        (root / "specs" / directory / name).is_file()
        for name in ("schema.json", "openapi.yaml")
    ):
        problems.append(
            f"ROADMAP.md calls {area} published and specs/{directory}/ holds no schema"
        )
    return problems


def check_phase_line(
    text: str,
    defined: list[str],
    listed: list[str],
    profiles: dict[str, list[str]],
    root: Path = ROOT,
) -> list[str]:
    """Every way ROADMAP's phase line claims work the repository has finished.

    The phase line says which waves are complete, that the frontend has not
    started, and what physical print validation still waits on. The parts that are
    repository facts are read back: a profile it calls work to do must be
    unclaimed, a frontend it calls unstarted must be unstarted, and a print path it
    calls unobserved must have no claimed `PH-*` requirement. The wave range stays
    prose, because which wave is complete is a planning fact.
    """

    line = phase_line(text)
    if not line:
        return ["ROADMAP.md's Current Status section has no phase line"]
    problems: list[str] = []
    for profile in dict.fromkeys(PROFILE_ID.findall(line)):
        if profile in listed:
            problems.append(
                f"ROADMAP.md's phase line names {profile} as work that needs a printer "
                "and the suite claims it"
            )
        elif profile not in defined:
            problems.append(
                f"ROADMAP.md's phase line names {profile}, which section 3 does not define"
            )
    families = {requirement[:2] for entries in profiles.values() for requirement in entries}
    if PRINTER_CLAIM.search(line) and "PH" in families:
        problems.append(
            "ROADMAP.md's phase line says physical print validation needs a printer and "
            "a claimed profile holds a `PH-*` requirement"
        )
    if "Frontend" in line and "has not started" in line and frontend_started(root):
        problems.append(
            "ROADMAP.md's phase line says Wave 6 (Frontend) has not started and "
            "frontend/ holds an application"
        )
    return problems


def workflow_job(text: str, name: str) -> str:
    """The lines of one job in a GitHub Actions workflow, or an empty string."""

    block: list[str] = []
    inside = False
    for line in text.splitlines():
        heading = JOB_HEADING.match(line)
        if heading:
            if inside:
                break
            inside = heading.group(1) == name
        if inside:
            block.append(line)
    return "\n".join(block)


def workflow_filters(job_text: str) -> list[str]:
    """The `--filter` arguments one job passes the runner, in order."""

    return CASE_FILTER.findall(job_text)


def workflow_platform(job_text: str) -> str:
    """The `runs-on` runner of one job, or an empty string when it states none."""

    match = RUNS_ON.search(job_text)
    return match.group(1).strip("\"'") if match else ""


def workflow_needs(job_text: str) -> list[str]:
    """The jobs one job needs, read from its `needs:` line."""

    match = NEEDS.search(job_text)
    if match is None:
        return []
    return [name.strip(" []\"'") for name in match.group(1).split(",") if name.strip()]


def environment_claims(text: str) -> str:
    """CONFORMANCE.md's Environments section with its wrapped lines joined."""

    return " ".join(_section(text, ENVIRONMENTS_HEADING, LIMITATIONS_HEADING).split())


def check_environments(text: str, workflow_text: str) -> list[str]:
    """Every way CONFORMANCE.md's CI description disagrees with the workflow.

    The Environments section promises what CI does: which cases the determinism
    job runs, which runners the suite and that job use, which rasters each
    platform uploads, and that the Cross-Platform Rasters job needs both. Each
    promise is read back from `test.yml`, so a job that stops running a case, a
    runner that changes, or a renamed artifact fails here instead of leaving the
    public claim describing a workflow that no longer exists.
    """

    problems: list[str] = []
    section = environment_claims(text)
    if not section:
        return ["CONFORMANCE.md has no Environments section"]
    determinism = workflow_job(workflow_text, DETERMINISM_JOB)
    if not determinism:
        return [f"test.yml has no {DETERMINISM_JOB} job"]

    runs = ENVIRONMENT_CASES.search(section)
    if runs is None:
        problems.append("CONFORMANCE.md's Environments section names no determinism cases")
    else:
        stated = set(REQUIREMENT_ID.findall(runs.group(1)))
        stated |= set(WILDCARD.findall(runs.group(1)))
        filtered = set(workflow_filters(determinism))
        if not stated:
            problems.append("CONFORMANCE.md's Environments section names no determinism cases")
        missing = sorted(stated - filtered)
        extra = sorted(filtered - stated)
        if missing:
            problems.append(
                f"CONFORMANCE.md says the determinism job runs {missing} and test.yml "
                f"filters {sorted(filtered)}"
            )
        if extra:
            problems.append(
                f"test.yml makes the determinism job filter {extra} and "
                "CONFORMANCE.md does not name it"
            )

    platforms = ENVIRONMENT_PLATFORMS.search(section)
    if platforms is None:
        problems.append("CONFORMANCE.md's Environments section names no platforms")
    else:
        for job_name, stated_platform in (
            (SUITE_JOB, platforms.group(1)),
            (DETERMINISM_JOB, platforms.group(2)),
        ):
            actual = workflow_platform(workflow_job(workflow_text, job_name))
            if actual != stated_platform:
                problems.append(
                    f"CONFORMANCE.md says {job_name} runs on {stated_platform} and "
                    f"test.yml runs it on {actual or 'no stated runner'}"
                )

    artifacts = set(RASTER_ARTIFACT.findall(section))
    if not artifacts:
        problems.append("CONFORMANCE.md's Environments section names no raster artifacts")
    absent = sorted(name for name in artifacts if name not in workflow_text)
    if absent:
        problems.append(
            f"CONFORMANCE.md names {absent} and test.yml uploads no such artifact"
        )
    rasters = workflow_job(workflow_text, RASTERS_JOB)
    if not rasters:
        problems.append(f"test.yml has no {RASTERS_JOB} job")
    else:
        needs = workflow_needs(rasters)
        for job_name in (SUITE_JOB, DETERMINISM_JOB):
            if job_name not in needs:
                problems.append(
                    f"CONFORMANCE.md says {RASTERS_JOB} needs both platforms and "
                    f"test.yml does not need {job_name}"
                )
    return problems


def limitation_bullets(text: str) -> list[str]:
    """Every bullet of CONFORMANCE.md's Limitations section, wrapped lines joined."""

    bullets: list[str] = []
    for line in _section(text, LIMITATIONS_HEADING, REPRODUCING_HEADING).splitlines():
        if LIMITATION_BULLET.match(line):
            bullets.append(line.strip())
        elif bullets and line.strip():
            bullets[-1] = f"{bullets[-1]} {line.strip()}"
    return bullets


def check_limitations(
    text: str,
    defined: list[str],
    listed: list[str],
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
) -> list[str]:
    """Every way CONFORMANCE.md's Limitations section has outlived its reason.

    A limitation exists because a requirement is recorded as unobservable, so a
    bullet that names a requirement the reason tables no longer record, a status
    that contradicts the table, a profile the suite now claims, or a requirement
    family inside a claimed profile has stopped explaining a gap and started
    contradicting the claim. Each bullet is read against the reason tables and
    `PROFILE_REQUIREMENTS`.
    """

    problems: list[str] = []
    bullets = limitation_bullets(text)
    if not bullets:
        return ["CONFORMANCE.md's Limitations section lists no limitation"]
    families = {requirement[:2] for entries in profiles.values() for requirement in entries}
    for bullet in bullets:
        if "not-tested" in bullet and "not-applicable" in bullet:
            problems.append(
                "CONFORMANCE.md's Limitations section calls one requirement both "
                "not-tested and not-applicable"
            )
        label = LIMITATION_LABEL.search(bullet)
        labelled = REQUIREMENT_ID.findall(label.group(1)) if label else []
        for requirement in dict.fromkeys(labelled):
            if requirement not in not_tested and requirement not in not_applicable:
                problems.append(
                    f"CONFORMANCE.md justifies {requirement} as a limitation and the "
                    "reason tables record no reason for it"
                )
                continue
            if "not-tested" in bullet and requirement in not_applicable:
                problems.append(
                    f"CONFORMANCE.md calls {requirement} not-tested and the reason "
                    "tables record it not-applicable"
                )
            if "not-applicable" in bullet and requirement in not_tested:
                problems.append(
                    f"CONFORMANCE.md calls {requirement} not-applicable and the "
                    "reason tables record it not-tested"
                )
        for profile in dict.fromkeys(PROFILE_ID.findall(bullet)):
            if profile in listed:
                problems.append(
                    f"CONFORMANCE.md's Limitations section names {profile}, which the "
                    "suite claims"
                )
            elif profile not in defined:
                problems.append(
                    f"CONFORMANCE.md's Limitations section names {profile}, which "
                    "section 3 does not define"
                )
        for family in dict.fromkeys(WILDCARD.findall(bullet)):
            if family in families:
                problems.append(
                    f"CONFORMANCE.md's Limitations section leaves {family}-* untested "
                    "and a claimed profile holds one"
                )
    return problems


def check_checklist_outside(
    text: str,
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
) -> list[str]:
    """Every way CHECKLIST.md's claims outside its Conformance section are stale.

    The Conformance section is read sentence by sentence; the rest of the file
    restates the same facts in passing — `AJ-103` recorded as untested, `AP-114`
    not-applicable, `AP-113` out of the claimed set — and those asides drift the
    same way. A requirement stated with a status the reason tables do not hold, or
    one put outside the claimed set while a claimed profile contains it, fails.
    """

    problems: list[str] = []
    section = _section(text, CHECKLIST_HEADING, CHECKLIST_END)
    joined = " ".join(text.replace(section, " ").split()) if section else " ".join(text.split())
    claimed = {requirement for entries in profiles.values() for requirement in entries}
    for match in REQUIREMENT_ID.finditer(joined):
        requirement = match.group(1)
        window = joined[match.end() : match.end() + 80].split("`")[0]
        words = set(STATUS_WORDS.findall(window))
        if "not-applicable" in words and requirement not in not_applicable:
            problems.append(
                f"CHECKLIST.md calls {requirement} not-applicable and the reason tables do not"
            )
        if words & {"not-tested", "untested"} and requirement not in not_tested:
            problems.append(
                f"CHECKLIST.md calls {requirement} untested and the reason tables record "
                "no such reason"
            )
    for requirement in dict.fromkeys(OUT_OF_SET.findall(joined)):
        if requirement in claimed:
            problems.append(
                f"CHECKLIST.md puts {requirement} out of the claimed set and a claimed "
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
    profiles: dict[str, list[str]],
    root: Path = ROOT,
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
    problems += check_status_rows(text, listed, profiles, root)
    problems += check_phase_line(text, defined, listed, profiles, root)
    return problems


def check_claim(
    claim_text: str,
    spec_text: str,
    profiles: dict[str, list[str]],
    not_tested: dict[str, str],
    not_applicable: dict[str, str],
    *,
    conditional_not_tested: dict[str, str] | None = None,
    report: dict | None = None,
    roadmap_text: str,
    mutations_text: str | None = None,
    checklist_text: str | None = None,
    workflow_text: str | None = None,
    root: Path | None = None,
) -> list[str]:
    """Every way CONFORMANCE.md, ROADMAP.md, CHECKLIST.md and the suite disagree."""

    if conditional_not_tested is None:
        conditional_not_tested = runner.PRINTER_NOT_TESTED_REASONS
    # A conditional reason is a not-tested reason the claim records for a case
    # that reports it when the hardware is absent, so the tables and counts treat
    # it like any other recorded reason.
    not_tested = {**conditional_not_tested, **not_tested}
    if mutations_text is None:
        mutations_text = MUTATIONS.read_text(encoding="utf-8")
    if checklist_text is None:
        checklist_text = CHECKLIST.read_text(encoding="utf-8")
    if workflow_text is None:
        workflow_text = WORKFLOW.read_text(encoding="utf-8") if WORKFLOW.is_file() else ""
    if root is None:
        root = ROOT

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
        roadmap_text, defined, listed, not_tested, not_applicable, mutations_text, profiles, root
    )
    problems += check_checklist(
        checklist_text, defined, profiles, not_tested, not_applicable
    )
    problems += check_checklist_outside(
        checklist_text, profiles, not_tested, not_applicable
    )
    problems += check_environments(claim_text, workflow_text)
    problems += check_limitations(
        claim_text, defined, listed, profiles, not_tested, not_applicable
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
    workflow_text = WORKFLOW.read_text(encoding="utf-8") if WORKFLOW.is_file() else ""
    problems = check_claim(
        claim_text,
        spec_text,
        runner.PROFILE_REQUIREMENTS,
        runner.NOT_TESTED_REASONS,
        runner.NOT_APPLICABLE_REASONS,
        conditional_not_tested=runner.PRINTER_NOT_TESTED_REASONS,
        report=report,
        roadmap_text=roadmap_text,
        checklist_text=checklist_text,
        workflow_text=workflow_text,
    )
    if problems:
        for problem in problems:
            print(f"claim: {problem}", file=sys.stderr)
        print(f"{len(problems)} problem(s) between the claim and the suite", file=sys.stderr)
        return 1

    source = "the report and the runner" if report is not None else "the runner"
    print(
        f"the claim, the roadmap, the checklist and the workflow agree with {source}: "
        f"{len(runner.PROFILE_REQUIREMENTS)} profiles"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
