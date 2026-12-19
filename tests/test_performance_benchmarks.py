"""Tests for the CP-PERF benchmark thresholds, judging and report writing."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "performance"))

import benchmark  # noqa: E402

THRESHOLDS = benchmark.load_thresholds()
SPECIFICATION = ROOT / "specs" / "conformance" / "specification.md"


def _entry(
    requirement: str,
    measured: float | int,
    *,
    problems: list[str] | None = None,
) -> dict[str, Any]:
    configs = THRESHOLDS["requirements"]
    measurement: dict[str, Any] = {
        "metric": configs[requirement]["metric"],
        "measured": measured,
        "samples": [],
        "details": "test measurement",
        "problems": problems or [],
    }
    return benchmark.judge(requirement, measurement, configs[requirement])


def test_thresholds_match_the_published_conformance_specification() -> None:
    requirements = THRESHOLDS["requirements"]
    assert THRESHOLDS["profile"] == "CP-PERF"
    assert THRESHOLDS["conformance"] == "1.0"
    assert THRESHOLDS["warmups"] == 1
    assert THRESHOLDS["samples"] == 5
    assert benchmark.REQUIREMENTS == ("PF-101", "PF-102", "PF-103", "PF-104", "PF-105")
    assert requirements["PF-101"] == {"metric": "render_ms", "max": 500.0}
    assert requirements["PF-102"] == {"metric": "preview_ms", "max": 250.0}
    assert requirements["PF-103"] == {"metric": "peak_rss_mb", "max": 512.0}
    assert requirements["PF-104"] == {
        "metric": "max_response_ms",
        "max": 1000.0,
        "clients": 10,
        "requests_per_client": 10,
    }
    assert requirements["PF-105"]["minimum"] == 100
    assert requirements["PF-105"]["jobs"] == 100
    assert requirements["PF-105"]["clients"] == 100

    lines = SPECIFICATION.read_text(encoding="utf-8").splitlines()
    row_101 = next(line for line in lines if line.startswith("| `PF-101` |"))
    row_102 = next(line for line in lines if line.startswith("| `PF-102` |"))
    row_103 = next(line for line in lines if line.startswith("| `PF-103` |"))
    row_104 = next(line for line in lines if line.startswith("| `PF-104` |"))
    row_105 = next(line for line in lines if line.startswith("| `PF-105` |"))
    assert "under `500` ms" in row_101
    assert "under `250` ms" in row_102
    assert "under `512` MB" in row_103
    assert "Ten concurrent" in row_104 and "under `1` s" in row_104
    assert "One hundred concurrent queued jobs" in row_105


def test_load_thresholds_rejects_malformed_files(tmp_path: Path) -> None:
    original = json.loads(benchmark.THRESHOLDS_PATH.read_text(encoding="utf-8"))

    missing = copy.deepcopy(original)
    del missing["requirements"]["PF-105"]
    path = tmp_path / "missing.json"
    path.write_text(json.dumps(missing), encoding="utf-8")
    with pytest.raises(benchmark.BenchmarkError, match="PF-105"):
        benchmark.load_thresholds(path)

    both = copy.deepcopy(original)
    both["requirements"]["PF-101"]["minimum"] = 1
    path.write_text(json.dumps(both), encoding="utf-8")
    with pytest.raises(benchmark.BenchmarkError, match="exactly one"):
        benchmark.load_thresholds(path)

    no_samples = copy.deepcopy(original)
    no_samples["samples"] = 0
    path.write_text(json.dumps(no_samples), encoding="utf-8")
    with pytest.raises(benchmark.BenchmarkError, match="samples"):
        benchmark.load_thresholds(path)

    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{", encoding="utf-8")
    with pytest.raises(benchmark.BenchmarkError, match="cannot read thresholds"):
        benchmark.load_thresholds(invalid_json)


def test_judge_uses_strict_under_limits_and_minimum_completions() -> None:
    assert _entry("PF-101", 499.9)["status"] == "pass"
    assert _entry("PF-101", 500.0)["status"] == "fail"
    assert _entry("PF-101", 500.1)["comparison"] == "<"
    assert _entry("PF-101", 500.1)["threshold"] == 500.0

    assert _entry("PF-102", 249.9)["status"] == "pass"
    assert _entry("PF-102", 250.0)["status"] == "fail"

    assert _entry("PF-103", 511.9)["status"] == "pass"
    assert _entry("PF-103", 512.0)["status"] == "fail"

    assert _entry("PF-104", 999.9)["status"] == "pass"
    assert _entry("PF-104", 1000.0)["status"] == "fail"

    at_limit = _entry("PF-105", 100)
    assert at_limit["status"] == "pass"
    assert at_limit["comparison"] == ">="
    assert at_limit["threshold"] == 100.0
    assert _entry("PF-105", 99)["status"] == "fail"


def test_judge_fails_on_recorded_problems_even_below_the_limit() -> None:
    entry = _entry("PF-104", 10.0, problems=["two reads failed"])

    assert entry["status"] == "fail"
    assert "two reads failed" in entry["details"]


def test_judge_fails_without_a_numeric_measurement() -> None:
    entry = _entry("PF-103", None)  # type: ignore[arg-type]

    assert entry["status"] == "fail"
    assert "no numeric measurement" in entry["details"]


def test_report_summarizes_every_requirement_and_serializes() -> None:
    entries = [_entry(requirement, 1.0) for requirement in benchmark.REQUIREMENTS[:4]]
    entries.append(_entry("PF-105", 100))
    report = benchmark.build_report(
        entries,
        THRESHOLDS,
        generated_at="2026-12-19T00:00:00Z",
        environment_info={"os": "test", "python": "3.12"},
    )

    assert report["suite"] == "openlabelserver-performance"
    assert report["profile"] == "CP-PERF"
    assert report["generated_at"] == "2026-12-19T00:00:00Z"
    assert report["environment"] == {"os": "test", "python": "3.12"}
    assert report["thresholds"] == THRESHOLDS
    assert [entry["requirement"] for entry in report["results"]] == list(
        benchmark.REQUIREMENTS
    )
    assert report["summary"] == {"total": 5, "passed": 5, "failed": 0}
    assert json.loads(json.dumps(report)) == report


def test_the_cli_writes_the_report_and_returns_the_summary_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    passing = [
        _entry("PF-101", 10.0),
        _entry("PF-102", 10.0),
        _entry("PF-103", 10.0),
        _entry("PF-104", 10.0),
        _entry("PF-105", 100),
    ]
    monkeypatch.setattr(benchmark, "run_benchmarks", lambda thresholds: passing)
    report_path = tmp_path / "performance-report.json"

    code = benchmark.main(["--report", str(report_path)])

    assert code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["summary"] == {"total": 5, "passed": 5, "failed": 0}
    assert "5/5 passed" in capsys.readouterr().err

    failing = [*passing[:4], _entry("PF-105", 99)]
    monkeypatch.setattr(benchmark, "run_benchmarks", lambda thresholds: failing)
    code = benchmark.main(["--report", str(report_path)])

    assert code == 1
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["summary"] == {"total": 5, "passed": 4, "failed": 1}
    assert "1 failed" in capsys.readouterr().err


def test_the_cli_writes_json_to_stdout_when_no_report_path_is_given(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    passing = [_entry(requirement, 10.0) for requirement in benchmark.REQUIREMENTS[:4]]
    passing.append(_entry("PF-105", 100))
    monkeypatch.setattr(benchmark, "run_benchmarks", lambda thresholds: passing)

    assert benchmark.main([]) == 0

    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["summary"] == {"total": 5, "passed": 5, "failed": 0}
    assert "5/5 passed" in captured.err


def test_the_cli_rejects_bad_thresholds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")

    assert benchmark.main(["--thresholds", str(broken)]) == 2
    assert "thresholds profile" in capsys.readouterr().err


def test_a_render_measurement_is_a_pdf_and_a_positive_median() -> None:
    document = benchmark._document()
    measurement = benchmark.bench_render(document, warmups=0, samples=1)

    assert measurement["metric"] == "render_ms"
    assert len(measurement["samples"]) == 1
    assert measurement["measured"] == measurement["samples"][0]
    assert measurement["measured"] > 0
    assert measurement["problems"] == []
    entry = benchmark.judge(
        "PF-101", measurement, THRESHOLDS["requirements"]["PF-101"]
    )
    assert entry["metric"] == "render_ms"
    assert entry["threshold"] == 500.0


def test_a_memory_measurement_comes_from_a_fresh_render_process() -> None:
    measurement = benchmark.bench_memory(
        benchmark.DOCUMENT_PATH, warmups=0, samples=1
    )

    assert measurement["metric"] == "peak_rss_mb"
    assert len(measurement["samples"]) == 1
    assert measurement["measured"] == measurement["samples"][0]
    assert 0 < measurement["measured"] < 512
    assert measurement["problems"] == []
