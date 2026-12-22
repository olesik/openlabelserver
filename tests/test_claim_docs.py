"""Tests for scripts/check_claim.py, the gate that keeps the published claim honest.

Each test states the drift the gate must catch, so a future edit that makes the
gate silently agree with a wrong document fails here rather than shipping.
"""

from __future__ import annotations

import json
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
WORKFLOW = check_claim.WORKFLOW.read_text(encoding="utf-8")
HARNESS_ROW = next(
    line for line in ROADMAP.splitlines() if check_claim.HARNESS_ITEM in line
)


def check(
    text: str = CLAIM,
    report: dict | None = None,
    roadmap: str = ROADMAP,
    mutations: str = MUTATIONS,
    checklist: str = CHECKLIST_TEXT,
    workflow: str = WORKFLOW,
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
        workflow_text=workflow,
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
    broken = CLAIM.replace("and ten are `not-tested`", "and nine are `not-tested`")
    assert "nine" in " ".join(check(broken)) or "9" in " ".join(check(broken))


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
    broken = CLAIM.replace(" and `CP-PERF` (the optional performance profile)", "")
    broken = broken.replace(" `CP-PERF` has no `PF-*` measurement harness.", "")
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
        "`CP-CLI` needs a client",
        "`CP-API`, `CP-PIPE` and `CP-CLI` are still pending",
    )
    problems = " ".join(check(roadmap=broken))
    assert "CP-API" in problems and "unclaimed" in problems


def test_a_roadmap_status_row_that_lost_a_profile_is_caught() -> None:
    broken = ROADMAP.replace("`CP-RND`, `CP-API` and `CP-PIPE`; see", "`CP-RND`; see")
    assert "status row" in " ".join(check(roadmap=broken))


def test_a_roadmap_profile_count_that_no_longer_matches_is_caught() -> None:
    broken = ROADMAP.replace(
        "Seven profiles executed and claimed", "Six profiles executed and claimed"
    )
    assert "Six" in " ".join(check(roadmap=broken))


def test_a_roadmap_milestone_claiming_another_profile_is_caught() -> None:
    broken = ROADMAP.replace(
        "`CP-RND`, `CP-API` and `CP-PIPE` claimed in",
        "`CP-RND`, `CP-API`, `CP-PIPE` and `CP-CLI` claimed in",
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
        "API Conformance (`CP-API`, with", "API Conformance (`CP-API`, `CP-CLI`, with"
    )
    assert "claims CP-CLI" in " ".join(check(checklist=broken))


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


def test_a_determinism_case_the_workflow_does_not_run_is_caught() -> None:
    broken = CLAIM.replace("`RO-114` and every `DT-*` case", "and every `DT-*` case")
    problems = " ".join(check(broken))
    assert "RO-114" in problems and "filter" in problems


def test_a_workflow_filter_the_environments_section_omits_is_caught() -> None:
    broken = WORKFLOW.replace(
        "          python tests/conformance/runner.py --filter RO-114 | tee -a "
        "conformance-determinism-windows.txt\n",
        "",
    )
    problems = " ".join(check(workflow=broken))
    assert "RO-114" in problems and "test.yml filters" in problems


def test_a_workflow_runner_the_environments_section_misstates_is_caught() -> None:
    broken = WORKFLOW.replace("    runs-on: windows-latest", "    runs-on: windows-2022")
    problems = " ".join(check(workflow=broken))
    assert "determinism-windows" in problems and "windows-2022" in problems


def test_a_renamed_raster_artifact_is_caught() -> None:
    broken = WORKFLOW.replace(
        "name: conformance-rasters-windows", "name: conformance-rasters-win"
    )
    problems = " ".join(check(workflow=broken))
    assert "conformance-rasters-windows" in problems and "no such artifact" in problems


def test_a_cross_platform_job_that_stops_needing_windows_is_caught() -> None:
    broken = WORKFLOW.replace(
        "    needs: [specification-tests, determinism-windows]",
        "    needs: [specification-tests]",
    )
    problems = " ".join(check(workflow=broken))
    assert "does not need determinism-windows" in problems


def test_a_workflow_without_the_determinism_job_is_caught() -> None:
    assert "no determinism-windows job" in " ".join(check(workflow="jobs: {}"))


def test_a_limitation_that_contradicts_the_recorded_status_is_caught() -> None:
    broken = CLAIM.replace(
        "The requirement is reported\n  `not-tested`", "The requirement is reported\n  `not-applicable`"
    )
    problems = " ".join(check(broken))
    assert "AJ-103" in problems and "not-applicable" in problems


def test_a_limitation_whose_requirement_gained_a_case_is_caught() -> None:
    broken = CLAIM.replace("- **`AJ-103`.**", "- **`RO-111`.**")
    problems = " ".join(check(broken))
    assert "RO-111" in problems and "record no reason" in problems


def test_a_limitation_naming_a_claimed_profile_is_caught() -> None:
    broken = CLAIM.replace(
        "The suite does not drive a printer itself.",
        "`CP-API` is not claimed; the suite does not drive a printer itself.",
    )
    problems = " ".join(check(broken))
    assert "CP-API" in problems and "which the suite claims" in problems


def test_a_limitation_leaving_a_claimed_family_untested_is_caught() -> None:
    broken = CLAIM.replace(
        "The geometry peer measures",
        "`RO-*` is not tested; the geometry peer measures",
    )
    problems = " ".join(check(broken))
    assert "RO-*" in problems and "a claimed profile holds one" in problems


def test_a_checklist_status_outside_the_conformance_section_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "`AJ-103` reported not-tested and `AP-114` not-applicable",
        "`AJ-103` reported not-tested and `AP-114` not-tested",
    )
    problems = " ".join(check(checklist=broken))
    assert "AP-114" in problems and "record no such reason" in problems


def test_a_checklist_aside_that_untests_a_passing_requirement_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace(
        "`AJ-103` stays open and is recorded as untested",
        "`RO-111` stays open and is recorded as untested",
    )
    problems = " ".join(check(checklist=broken))
    assert "RO-111" in problems and "untested" in problems


def test_a_checklist_requirement_put_outside_the_claimed_set_is_caught() -> None:
    broken = CHECKLIST_TEXT.replace("`AP-113` out of the set", "`AP-101` out of the set")
    problems = " ".join(check(checklist=broken))
    assert "AP-101" in problems and "out of the claimed set" in problems


def test_an_unknown_status_row_is_caught() -> None:
    broken = ROADMAP.replace(
        "| Docker / CI | Platform scaffolding complete",
        "| Frontend | In progress |\n| Docker / CI | Platform scaffolding complete",
    )
    problems = " ".join(check(roadmap=broken))
    assert "Frontend" in problems and "does not check" in problems


def test_a_status_table_that_disappears_is_caught() -> None:
    broken = ROADMAP.replace("## Current Status", "## Status")
    assert "no Area/Status table" in " ".join(check(roadmap=broken))


def test_a_phase_line_that_disappears_is_caught() -> None:
    line = next(line for line in ROADMAP.splitlines() if line.startswith("**Phase:**"))
    assert "no phase line" in " ".join(check(roadmap=ROADMAP.replace(line + "\n", "")))


def test_a_published_spec_whose_title_states_another_version_is_caught(
    tmp_path: Path,
) -> None:
    document = tmp_path / "specs" / "renderspec" / "specification.md"
    document.parent.mkdir(parents=True)
    document.write_text("# RenderSpec Specification v1.1\n", encoding="utf-8")
    (document.parent / "schema.json").write_text("{}", encoding="utf-8")
    problems = " ".join(check_claim.published_spec("RenderSpec v1.0", "Published (v1.0 draft)", tmp_path))
    assert "v1.0" in problems and "v1.1" in problems


def test_a_published_spec_without_a_schema_is_caught(tmp_path: Path) -> None:
    document = tmp_path / "specs" / "api" / "specification.md"
    document.parent.mkdir(parents=True)
    document.write_text("# OpenLabelServer REST API Specification v1.0\n", encoding="utf-8")
    problems = " ".join(check_claim.published_spec("REST API v1.0", "Published (v1.0 draft)", tmp_path))
    assert "REST API" in problems and "no schema" in problems


def test_a_governance_row_that_lost_a_file_is_caught(tmp_path: Path) -> None:
    for name in check_claim.GOVERNANCE_FILES:
        if name == "SECURITY.md":
            continue
        path = tmp_path / name
        if name.endswith("ISSUE_TEMPLATE"):
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x", encoding="utf-8")
    problems = " ".join(check_claim.check_status_rows(ROADMAP, list(PROFILE_REQUIREMENTS), PROFILE_REQUIREMENTS, tmp_path))
    assert "SECURITY.md" in problems and "governance complete" in problems


def test_platform_scaffolding_that_lost_a_compose_file_is_caught(tmp_path: Path) -> None:
    for name in check_claim.PLATFORM_FILES:
        if name.endswith("docker-compose.prod.yml"):
            continue
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    problems = " ".join(check_claim.check_status_rows(ROADMAP, list(PROFILE_REQUIREMENTS), PROFILE_REQUIREMENTS, tmp_path))
    assert "docker-compose.prod.yml" in problems and "scaffolding complete" in problems


def test_a_release_workflow_the_row_calls_pending_is_caught(tmp_path: Path) -> None:
    workflow = tmp_path / ".github" / "workflows" / "release.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: Release\non:\n  push:\n    tags:\n      - 'v*'\n", encoding="utf-8")
    assert check_claim.release_pipeline(tmp_path) is True
    stale = ROADMAP.replace(
        "release workflow publishes tagged container images and GitHub releases",
        "release pipeline pending",
    )
    problems = " ".join(
        check_claim.check_status_rows(
            stale, list(PROFILE_REQUIREMENTS), PROFILE_REQUIREMENTS, tmp_path
        )
    )
    assert "release pipeline is pending" in problems


def test_a_tag_trigger_the_row_calls_pending_is_caught(tmp_path: Path) -> None:
    workflow = tmp_path / ".github" / "workflows" / "test.yml"
    workflow.parent.mkdir(parents=True)
    workflow.write_text("name: Test\non:\n  push:\n    tags: ['v*']\n", encoding="utf-8")
    assert check_claim.release_pipeline(tmp_path) is True


def test_the_repository_publishes_a_release_workflow() -> None:
    assert check_claim.release_pipeline() is True
    # The shell in `frontend/` is the start the roadmap now states.
    assert check_claim.frontend_started() is True


def test_a_release_workflow_row_without_a_workflow_is_caught(tmp_path: Path) -> None:
    assert check_claim.release_pipeline(tmp_path) is False
    problems = " ".join(
        check_claim.check_status_rows(
            ROADMAP, list(PROFILE_REQUIREMENTS), PROFILE_REQUIREMENTS, tmp_path
        )
    )
    assert "names a release workflow and no workflow publishes releases" in problems


def test_a_frontend_that_started_is_caught_in_the_row_and_the_phase_line(
    tmp_path: Path,
) -> None:
    (tmp_path / "frontend" / "src").mkdir(parents=True)
    stale = ROADMAP.replace("frontend shell in place", "frontend not started").replace(
        "Wave 6 (Frontend) is complete with the Vue 3 application shell",
        "Wave 6 (Frontend) has not started",
    )
    problems = " ".join(check_claim.check_status_rows(stale, list(PROFILE_REQUIREMENTS), PROFILE_REQUIREMENTS, tmp_path))
    assert "frontend is not started" in problems
    problems = " ".join(
        check_claim.check_phase_line(
            stale,
            check_claim.specification_profiles(SPEC),
            list(PROFILE_REQUIREMENTS),
            PROFILE_REQUIREMENTS,
            tmp_path,
        )
    )
    assert "Wave 6 (Frontend) has not started" in problems


def test_a_frontend_manifest_with_a_dependency_is_caught(tmp_path: Path) -> None:
    manifest = tmp_path / "frontend" / "package.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"dependencies": {"vue": "^3.4.0"}}), encoding="utf-8")
    assert check_claim.frontend_started(tmp_path) is True


def test_a_phase_line_naming_a_claimed_profile_is_caught() -> None:
    broken = ROADMAP.replace(
        "the physical print checks",
        "the `CP-API` profile",
    )
    problems = " ".join(check(roadmap=broken))
    assert "CP-API" in problems and "phase line" in problems


def test_a_phase_line_naming_an_undefined_profile_is_caught() -> None:
    broken = ROADMAP.replace("the physical print checks", "the `CP-FOO` profile")
    problems = " ".join(check(roadmap=broken))
    assert "CP-FOO" in problems and "does not define" in problems


def test_a_phase_line_promising_a_printer_while_ph_is_claimed_is_caught() -> None:
    problems = " ".join(
        check_claim.check_phase_line(
            "**Phase:** physical print validation needs a printer",
            check_claim.specification_profiles(SPEC),
            ["CP-RS"],
            {"CP-RS": ["PH-101"]},
        )
    )
    assert "PH-*" in problems and "needs a printer" in problems
