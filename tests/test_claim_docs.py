"""Tests for scripts/check_claim.py, the gate that keeps the published claim honest.

Each test states the drift the gate must catch, so a future edit that makes the
gate silently agree with a wrong document fails here rather than shipping.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_claim  # noqa: E402
import runner  # noqa: E402

NOT_APPLICABLE_REASONS = runner.NOT_APPLICABLE_REASONS
NOT_TESTED_REASONS = runner.NOT_TESTED_REASONS
PROFILE_REQUIREMENTS = runner.PROFILE_REQUIREMENTS

CLAIM = check_claim.CLAIM.read_text(encoding="utf-8")
SPEC = check_claim.SPECIFICATION.read_text(encoding="utf-8")
ROADMAP = check_claim.ROADMAP.read_text(encoding="utf-8")
MUTATIONS = check_claim.MUTATIONS.read_text(encoding="utf-8")
CHECKLIST_TEXT = check_claim.CHECKLIST.read_text(encoding="utf-8")
HARNESS_ROW = next(
    line for line in ROADMAP.splitlines() if check_claim.HARNESS_ITEM in line
)


def check(
    text: str = CLAIM,
    report: dict | None = None,
    roadmap: str = ROADMAP,
    mutations: str = MUTATIONS,
    checklist: str = CHECKLIST_TEXT,
) -> list[str]:
    return check_claim.check_claim(
        text,
        SPEC,
        PROFILE_REQUIREMENTS,
        NOT_TESTED_REASONS,
        NOT_APPLICABLE_REASONS,
        report=report,
        roadmap_text=roadmap,
        mutations_text=mutations,
        checklist_text=checklist,
    )


def expected_report() -> dict:
    """A report shaped like `runner.build_report`'s, agreeing with the claim."""

    rows = check_claim.result_rows(CLAIM)
    results = [
        {"requirement": requirement, "status": status, "details": "fixture"}
        for requirement, (status, _) in sorted(rows.items())
    ]
    return {
        "profiles": list(PROFILE_REQUIREMENTS),
        "summary": {
            "total": len(results),
            "passed": 0,
            "failed": 0,
            "not_applicable": sum(1 for status, _ in rows.values() if status == "not-applicable"),
            "not_tested": sum(1 for status, _ in rows.values() if status == "not-tested"),
        },
        "results": results,
    }


def test_the_published_claim_agrees_with_the_runner() -> None:
    assert check() == []


def test_the_claim_agrees_with_a_matching_report() -> None:
    assert check(report=expected_report()) == []


def test_a_profile_missing_from_the_claimed_table_is_caught() -> None:
    broken = CLAIM.replace(
        "| `CP-RND` | Renderer output and determinism (`renderer/`), driven by "
        "`tests/conformance/renderer_cases.py` |\n",
        "",
    )
    assert "CP-RND" in " ".join(check(broken))


def test_a_profile_the_runner_does_not_claim_is_caught() -> None:
    broken = CLAIM.replace(
        "| `CP-API` | REST API server",
        "| `CP-CLI` | API client |\n| `CP-API` | REST API server",
    )
    assert "claims" in " ".join(check(broken))


def test_a_count_that_no_longer_matches_the_reason_tables_is_caught() -> None:
    broken = CLAIM.replace("and five are `not-tested`", "and six are `not-tested`")
    assert "six" in " ".join(check(broken)) or "6" in " ".join(check(broken))


def test_a_result_row_that_silently_disappears_is_caught() -> None:
    broken = "\n".join(
        line for line in CLAIM.splitlines() if "| `CS-110` |" not in line
    )
    assert "CS-110" in " ".join(check(broken))


def test_a_result_row_the_runner_does_not_record_is_caught() -> None:
    broken = CLAIM.replace(
        "\n\n## Environments",
        "\n| `RS-111` | not-tested | invented |\n\n## Environments",
    )
    assert "RS-111" in " ".join(check(broken))


def test_a_status_that_contradicts_the_reason_tables_is_caught() -> None:
    broken = CLAIM.replace("| `AP-114` | not-applicable |", "| `AP-114` | not-tested |")
    problems = " ".join(check(broken))
    assert "AP-114" in problems and "not-applicable" in problems


def test_a_result_row_without_a_reason_is_caught() -> None:
    line = next(line for line in CLAIM.splitlines() if line.startswith("| `AP-114` |"))
    broken = CLAIM.replace(line, "| `AP-114` | not-applicable | |")
    assert "without a reason" in " ".join(check(broken))


def test_an_unclaimed_profile_the_sentence_omits_is_caught() -> None:
    broken = CLAIM.replace(" and `CP-PERF`\n(the optional performance profile)", "")
    broken = broken.replace(" `CP-PERF` has no\n`PF-*` measurement harness.", "")
    assert "CP-PERF" in " ".join(check(broken))


def test_a_report_covering_other_profiles_is_caught() -> None:
    report = expected_report()
    report["profiles"] = report["profiles"][:-1]
    assert "report covers" in " ".join(check(report=report))


def test_a_report_with_other_counts_is_caught() -> None:
    report = expected_report()
    report["summary"]["not_tested"] = 0
    assert "report counts" in " ".join(check(report=report))


def test_a_report_whose_non_pass_results_differ_is_caught() -> None:
    report = expected_report()
    report["results"] = report["results"][:-1]
    assert "non-pass results" in " ".join(check(report=report))


def test_a_report_with_a_failure_contradicts_the_claim() -> None:
    report = expected_report()
    report["summary"]["failed"] = 1
    assert "failed requirement" in " ".join(check(report=report))


def test_a_roadmap_that_calls_a_claimed_profile_pending_is_caught() -> None:
    broken = ROADMAP.replace(
        "`CP-PIPE` needs a printer and `CP-CLI` needs a client",
        "`CP-API`, `CP-PIPE` and `CP-CLI` are still pending",
    )
    problems = " ".join(check(roadmap=broken))
    assert "CP-API" in problems and "unclaimed" in problems


def test_a_roadmap_status_row_that_lost_a_profile_is_caught() -> None:
    broken = ROADMAP.replace("`CP-RND` and `CP-API`; see", "`CP-RND`; see")
    assert "status row" in " ".join(check(roadmap=broken))


def test_a_roadmap_profile_count_that_no_longer_matches_is_caught() -> None:
    broken = ROADMAP.replace(
        "Six profiles executed and claimed", "Five profiles executed and claimed"
    )
    assert "Five" in " ".join(check(roadmap=broken))


def test_a_roadmap_milestone_claiming_another_profile_is_caught() -> None:
    broken = ROADMAP.replace(
        "`CP-RND` and `CP-API` claimed in",
        "`CP-RND`, `CP-API` and `CP-CLI` claimed in",
    )
    assert "milestone" in " ".join(check(roadmap=broken))


def test_a_roadmap_milestone_marking_an_unobservable_requirement_done_is_caught() -> None:
    broken = ROADMAP.replace(
        "- [ ] Physical print conformance tests (registration, scaling)",
        "- [x] Rate limiting (`AP-114`)",
    )
    problems = " ".join(check(roadmap=broken))
    assert "AP-114" in problems and "not-applicable" in problems


def test_a_roadmap_deferred_row_naming_a_claimed_profile_is_caught() -> None:
    broken = ROADMAP.replace(
        "| Parallel case runner |",
        "| `CP-API` conformance | It is still pending | never |\n| Parallel case runner |",
    )
    problems = " ".join(check(roadmap=broken))
    assert "CP-API" in problems and "defers" in problems


def test_a_roadmap_without_a_deferred_table_is_caught() -> None:
    broken = ROADMAP.replace("## Tech Debt and Follow-Up Work", "## Follow-Up Work")
    assert "Tech Debt" in " ".join(check(roadmap=broken))


def test_a_harness_row_that_omits_a_patched_attribute_is_caught() -> None:
    broken = ROADMAP.replace(
        HARNESS_ROW, HARNESS_ROW.replace(" and `postscript._type42`", "")
    )
    problems = " ".join(check(roadmap=broken))
    assert "postscript._type42" in problems and "omits" in problems


def test_a_harness_row_that_names_an_unpatched_attribute_is_caught() -> None:
    row = HARNESS_ROW.replace(
        "`postscript._op`", "`postscript._op`, `postscript._ghost`"
    )
    problems = " ".join(check(roadmap=ROADMAP.replace(HARNESS_ROW, row)))
    assert "postscript._ghost" in problems and "does not patch" in problems


def test_a_roadmap_without_the_harness_row_is_caught() -> None:
    broken = ROADMAP.replace(
        HARNESS_ROW, HARNESS_ROW.replace(check_claim.HARNESS_ITEM, "Harness edits")
    )
    assert "Harness patches private renderer attributes" in " ".join(check(roadmap=broken))


def test_the_harness_row_is_read_from_the_mutation_table() -> None:
    renamed = MUTATIONS.replace(
        '        attribute="_type42",', '        attribute="_type42_renamed",'
    )
    problems = " ".join(check(mutations=renamed))
    assert "postscript._type42_renamed" in problems
    assert "does not patch" in problems


def test_a_checklist_that_never_claims_a_runner_profile_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "API Conformance (`CP-API`, with", "API Conformance (with"
    )
    assert "never claims CP-API" in " ".join(check(checklist=broken))


def test_a_checklist_that_claims_an_unclaimed_profile_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "API Conformance (`CP-API`, with", "API Conformance (`CP-API`, `CP-PIPE`, with"
    )
    assert "claims CP-PIPE" in " ".join(check(checklist=broken))


def test_a_checklist_not_tested_count_that_no_longer_matches_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "Four\nrequirements of those profiles", "Five\nrequirements of those profiles"
    )
    assert "Five requirements" in " ".join(check(checklist=broken))


def test_a_checklist_that_drops_a_not_tested_requirement_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "`SS-116`, `SS-117` and `SS-120` need", "`SS-116` and `SS-117` need"
    )
    problems = " ".join(check(checklist=broken))
    assert "SS-120" in problems and "not-tested" in problems


def test_a_checklist_that_misstates_a_not_applicable_requirement_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace("`AP-114` not-applicable", "`AP-115` not-applicable")
    assert "AP-115" in " ".join(check(checklist=broken))


def test_a_checklist_that_widens_the_renderer_families_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "`RO-*` and `DT-*` executed", "`RO-*`, `DT-*` and `PH-*` executed"
    )
    problems = " ".join(check(checklist=broken))
    assert "families for CP-RND" in problems and "'PH'" in problems


def test_a_checklist_that_leaves_a_claimed_requirement_to_a_client_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace("`AP-113` left to", "`AP-101` left to")
    assert "AP-101" in " ".join(check(checklist=broken))


def test_a_checklist_without_a_conformance_section_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace("# Conformance\n", "# Compliance\n")
    assert "no Conformance section" in " ".join(check(checklist=broken))
