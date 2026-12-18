"""Tests for `runner.audit_requirement_coverage`, the suite's audit of its own claim."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "conformance"))

import runner  # noqa: E402


def _cases() -> dict[str, Any]:
    return json.loads(
        (ROOT / "tests" / "conformance" / "cases.json").read_text(encoding="utf-8")
    )


def _audit(
    cases: dict[str, Any] | None = None,
    *,
    checks: dict | None = None,
    profiles: dict[str, list[str]] | None = None,
    not_tested: dict[str, str] | None = None,
    not_applicable: dict[str, str] | None = None,
    conditional_not_tested: dict[str, str] | None = None,
) -> list[str]:
    return runner.audit_requirement_coverage(
        _cases() if cases is None else cases,
        runner.COMPUTATIONS if checks is None else checks,
        runner.PROFILE_REQUIREMENTS if profiles is None else profiles,
        runner.NOT_TESTED_REASONS if not_tested is None else not_tested,
        runner.NOT_APPLICABLE_REASONS if not_applicable is None else not_applicable,
        runner.PRINTER_NOT_TESTED_REASONS
        if conditional_not_tested is None
        else conditional_not_tested,
    )


def test_the_shipped_cases_and_profiles_are_consistent() -> None:
    assert _audit() == []


def test_a_case_naming_an_unknown_check_is_reported() -> None:
    cases = _cases()
    for case in cases["computations"]:
        if case["requirement"] == "DT-109":
            case["check"] = "renderspec_output_ordering_that_never_existed"

    problems = _audit(cases)

    assert len(problems) == 1
    assert "DT-109" in problems[0]
    assert "renderspec_output_ordering_that_never_existed" in problems[0]


def test_a_claimed_requirement_without_a_case_or_reason_is_reported() -> None:
    cases = _cases()
    cases["computations"] = [
        case for case in cases["computations"] if case["requirement"] != "DT-109"
    ]

    problems = _audit(cases)

    assert len(problems) == 2
    assert any(problem.startswith("CP-RND: DT-109") for problem in problems)
    assert any(problem.startswith("CP-PIPE: DT-109") for problem in problems)


def test_a_recorded_reason_stands_in_for_a_missing_case() -> None:
    cases = _cases()
    cases["computations"] = [
        case for case in cases["computations"] if case["requirement"] != "DT-109"
    ]

    not_tested = dict(
        runner.NOT_TESTED_REASONS, **{"DT-109": "needs an interpreter that is not installed"}
    )

    assert _audit(cases, not_tested=not_tested) == []


def test_a_requirement_with_a_case_and_a_reason_is_reported_as_stale() -> None:
    not_tested = dict(runner.NOT_TESTED_REASONS, **{"DT-109": "no longer true"})

    problems = _audit(not_tested=not_tested)

    assert problems == [
        "DT-109 has a case and a recorded reason; one of the two is stale",
    ]


def test_a_reason_outside_every_claimed_profile_is_reported() -> None:
    not_tested = dict(runner.NOT_TESTED_REASONS, **{"PF-101": "no performance harness"})

    problems = _audit(not_tested=not_tested)

    assert problems == ["PF-101 carries a reason but belongs to no claimed profile"]


def test_a_conditional_reason_without_a_case_is_reported() -> None:
    cases = _cases()
    cases["computations"] = [
        case for case in cases["computations"] if case["requirement"] != "PH-101"
    ]

    problems = _audit(cases)

    assert problems == ["CP-PIPE: PH-101 has a conditional reason and no case"]


def test_a_profile_requirement_with_no_case_at_all_is_reported() -> None:
    profiles = copy.deepcopy(runner.PROFILE_REQUIREMENTS)
    profiles["CP-RS"].append("RS-999")

    problems = _audit(profiles=profiles)

    assert problems == [
        "CP-RS: RS-999 has no case and no recorded reason, so the report would carry "
        "it without a result",
    ]


def test_the_runner_refuses_to_run_when_a_case_names_a_missing_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(runner.COMPUTATIONS, "renderspec_output_is_repeatable")

    assert runner.main(["--filter", "DT-101"]) == 1


def test_the_runner_refuses_to_run_when_a_claimed_requirement_is_unaudited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profiles = copy.deepcopy(runner.PROFILE_REQUIREMENTS)
    profiles["CP-RS"].append("RS-999")
    monkeypatch.setattr(runner, "PROFILE_REQUIREMENTS", profiles)

    assert runner.main(["--filter", "CN-101"]) == 1
