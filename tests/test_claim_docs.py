"""Tests for scripts/check_claim.py, the gate that keeps CONFORMANCE.md honest.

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


def check(text: str = CLAIM, report: dict | None = None) -> list[str]:
    return check_claim.check_claim(
        text, SPEC, PROFILE_REQUIREMENTS, NOT_TESTED_REASONS, NOT_APPLICABLE_REASONS, report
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
