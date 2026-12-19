#!/usr/bin/env python3
"""Repeatable CP-PERF benchmarks for OpenLabelServer.

Implements the five optional performance requirements of ConformanceSpec
Section 14 (`PF-101` to `PF-105`) against the published example documents. The
published limits and workload sizes live in `thresholds.json`; this module reads
them rather than defining a second set.

PF-101 and PF-103 run in this process and in a fresh child process. PF-102,
PF-104 and PF-105 start one real uvicorn server with a temporary SQLite database
over HTTP, so the preview, concurrent readers and concurrent queue benchmarks
measure the same service a client uses.

Usage:
    python3 tests/performance/benchmark.py --report perf-report.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

THRESHOLDS_PATH = Path(__file__).resolve().with_name("thresholds.json")
DOCUMENT_PATH = ROOT / "specs" / "renderspec" / "examples" / "simple_label.json"
REQUIREMENTS = ("PF-101", "PF-102", "PF-103", "PF-104", "PF-105")
TERMINAL_JOB_STATUSES = ("completed", "failed", "cancelled")
MIB = 1024.0 * 1024.0


class BenchmarkError(RuntimeError):
    """The benchmark could not collect a valid measurement."""


def _positive_number(value: Any) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and value > 0
    )


def load_thresholds(path: Path | str | None = None) -> dict[str, Any]:
    """Load and check the benchmark thresholds against the PF requirement set."""

    thresholds_path = Path(path) if path is not None else THRESHOLDS_PATH
    try:
        data = json.loads(thresholds_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BenchmarkError(f"cannot read thresholds {thresholds_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BenchmarkError("thresholds must be a JSON object")
    if data.get("profile") != "CP-PERF":
        raise BenchmarkError("thresholds profile must be CP-PERF")
    if data.get("conformance") != "1.0":
        raise BenchmarkError("thresholds conformance must be 1.0")
    for key in ("warmups", "samples"):
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise BenchmarkError(f"thresholds {key} must be a non-negative integer")
    if data["samples"] < 1:
        raise BenchmarkError("thresholds samples must be at least 1")
    if not _positive_number(data.get("timeout_seconds")):
        raise BenchmarkError("thresholds timeout_seconds must be a positive number")
    requirements = data.get("requirements")
    if not isinstance(requirements, dict) or set(requirements) != set(REQUIREMENTS):
        raise BenchmarkError(
            "thresholds requirements must define exactly " + ", ".join(REQUIREMENTS)
        )
    for requirement, config in requirements.items():
        if not isinstance(config, dict) or not isinstance(config.get("metric"), str):
            raise BenchmarkError(f"{requirement} needs a metric name")
        has_max = "max" in config
        has_min = "minimum" in config
        if has_max == has_min:
            raise BenchmarkError(f"{requirement} needs exactly one of max or minimum")
        if has_max and not _positive_number(config["max"]):
            raise BenchmarkError(f"{requirement} max must be a positive number")
        if has_min:
            value = config["minimum"]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise BenchmarkError(f"{requirement} minimum must be a positive integer")
        if requirement == "PF-104":
            for key in ("clients", "requests_per_client"):
                value = config.get(key)
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise BenchmarkError(f"{requirement} {key} must be a positive integer")
        if requirement == "PF-105":
            for key in ("jobs", "clients"):
                value = config.get(key)
                if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                    raise BenchmarkError(f"{requirement} {key} must be a positive integer")
    return data


def _content_type(headers: dict[str, str]) -> str:
    for name, value in headers.items():
        if name.lower() == "content-type":
            return value.split(";", 1)[0].strip().lower()
    return ""


def _document(path: Path = DOCUMENT_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _render_artifact(document: Any) -> bytes:
    import renderer.output  # imported lazily so child-process RSS covers it

    return renderer.output.artifact(document, format="pdf")


def _peak_rss_bytes() -> int:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(ProcessMemoryCounters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        process = kernel32.GetCurrentProcess()
        if not psapi.GetProcessMemoryInfo(
            process, ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(counters.PeakWorkingSetSize)

    import resource

    raw = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return raw if sys.platform == "darwin" else raw * 1024


def _memory_child(path: Path) -> int:
    try:
        document = _document(path)
        artifact = _render_artifact(document)
        if not artifact.startswith(b"%PDF-"):
            raise BenchmarkError("render output is not a PDF")
        print(json.dumps({"peak_rss_bytes": _peak_rss_bytes()}))
    except Exception as exc:  # noqa: BLE001 - child reports the failure to its parent
        print(f"memory child: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def bench_render(
    document: Any, *, warmups: int, samples: int
) -> dict[str, Any]:
    """PF-101: render the published single-label document to PDF."""

    for _ in range(warmups):
        _render_artifact(document)
    timings: list[float] = []
    problems: list[str] = []
    for _ in range(samples):
        started = time.perf_counter()
        artifact = _render_artifact(document)
        timings.append((time.perf_counter() - started) * 1000.0)
        if not artifact.startswith(b"%PDF-"):
            problems.append("the render output does not start with %PDF-")
    return {
        "metric": "render_ms",
        "measured": statistics.median(timings),
        "samples": timings,
        "fixture": str(DOCUMENT_PATH.relative_to(ROOT)),
        "details": (
            f"median of {samples} single-label PDF render(s) after {warmups} "
            "warm-up render(s)"
        ),
        "problems": problems,
    }


def bench_memory(
    document_path: Path = DOCUMENT_PATH, *, warmups: int, samples: int
) -> dict[str, Any]:
    """PF-103: peak resident memory of a process that renders to PDF."""

    peaks_mb: list[float] = []
    total_runs = warmups + samples
    for index in range(total_runs):
        result = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--memory-child",
                str(document_path),
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if result.returncode != 0:
            raise BenchmarkError(
                f"memory child exited {result.returncode}: {result.stderr.strip()}"
            )
        try:
            payload = json.loads(result.stdout.strip().splitlines()[-1])
            peak_bytes = int(payload["peak_rss_bytes"])
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise BenchmarkError(f"memory child printed invalid output: {exc}") from exc
        if peak_bytes <= 0:
            raise BenchmarkError("memory child reported a non-positive peak RSS")
        if index >= warmups:
            peaks_mb.append(peak_bytes / MIB)
    return {
        "metric": "peak_rss_mb",
        "measured": statistics.median(peaks_mb),
        "samples": peaks_mb,
        "fixture": str(document_path.relative_to(ROOT))
        if document_path.is_relative_to(ROOT)
        else str(document_path),
        "details": (
            f"median peak RSS of {samples} fresh PDF render process(es) after "
            f"{warmups} warm-up process(es)"
        ),
        "problems": [],
    }


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class PerfServer:
    """A temporary uvicorn server with a temporary SQLite database."""

    def __init__(self, *, startup_timeout: float = 30.0) -> None:
        self.startup_timeout = startup_timeout
        self.port = 0
        self.base_url = ""
        self._tempdir: tempfile.TemporaryDirectory[str] | None = None
        self._log_path: Path | None = None
        self._log: Any = None
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self._tempdir = tempfile.TemporaryDirectory(
            prefix="ols-perf-", ignore_cleanup_errors=True
        )
        temp_path = Path(self._tempdir.name)
        database = temp_path / "database.sqlite"
        self._log_path = temp_path / "server.log"
        self._log = self._log_path.open("wb")
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        environment = dict(os.environ)
        environment.pop("OPENLABEL_AUTH", None)
        environment["OPENLABEL_DATABASE"] = str(database)
        environment["OLS_LOG_LEVEL"] = "warning"
        self._process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.main:create_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
            ],
            cwd=str(ROOT),
            env=environment,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise BenchmarkError(
                    f"the benchmark server exited {self._process.returncode}: "
                    f"{self._log_tail()}"
                )
            try:
                with urllib.request.urlopen(f"{self.base_url}/v1/health", timeout=1) as response:
                    if response.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.05)
        raise BenchmarkError(
            f"the benchmark server did not answer within {self.startup_timeout}s: "
            f"{self._log_tail()}"
        )

    def stop(self) -> None:
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=5)
            self._process = None
        if self._log is not None:
            self._log.close()
            self._log = None
        if self._tempdir is not None:
            self._tempdir.cleanup()
            self._tempdir = None

    def _log_tail(self) -> str:
        if self._log_path is None or not self._log_path.is_file():
            return "no server log"
        text = self._log_path.read_bytes()[-2000:].decode("utf-8", errors="replace")
        return text.strip() or "empty server log"

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        timeout: float = 30.0,
    ) -> tuple[int, dict[str, str], bytes]:
        data = None
        headers: dict[str, str] = {}
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return int(response.status), dict(response.headers.items()), response.read()
        except urllib.error.HTTPError as exc:
            return int(exc.code), dict(exc.headers.items()), exc.read()

    def __enter__(self) -> PerfServer:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()


def _job_status(server: PerfServer, job_id: str, timeout: float = 30.0) -> str:
    status, _headers, body = server.request(
        "GET", f"/v1/render-jobs/{job_id}", timeout=timeout
    )
    if status != 200:
        raise BenchmarkError(f"GET render job {job_id} answered {status}")
    try:
        payload = json.loads(body)
    except ValueError as exc:
        raise BenchmarkError(f"render job {job_id} answered invalid JSON") from exc
    return str(payload.get("status", ""))


def _preview_once(server: PerfServer, template_id: str, timeout: float) -> float:
    started = time.perf_counter()
    status, _headers, body = server.request(
        "POST",
        "/v1/render-jobs",
        json_body={"template_id": template_id, "output": {"format": "pdf"}},
        timeout=timeout,
    )
    if status != 202:
        raise BenchmarkError(f"POST /v1/render-jobs answered {status}: {body[:200]!r}")
    try:
        job_id = str(json.loads(body).get("id", ""))
    except ValueError as exc:
        raise BenchmarkError("render job submission answered invalid JSON") from exc
    if not job_id.startswith("rnd_"):
        raise BenchmarkError(f"render job submission named no rnd_ id: {job_id!r}")
    deadline = time.monotonic() + timeout
    while True:
        current = _job_status(server, job_id, timeout=timeout)
        if current in TERMINAL_JOB_STATUSES:
            break
        if time.monotonic() >= deadline:
            raise BenchmarkError(f"preview job {job_id} did not finish within {timeout}s")
        time.sleep(0.005)
    if current != "completed":
        raise BenchmarkError(f"preview job {job_id} ended {current!r}")
    output_status, output_headers, output = server.request(
        "GET", f"/v1/render-jobs/{job_id}/output", timeout=timeout
    )
    if output_status != 200:
        raise BenchmarkError(f"preview output answered {output_status}")
    if _content_type(output_headers) != "application/pdf":
        raise BenchmarkError(
            f"preview output media type is {_content_type(output_headers)!r}"
        )
    if not output.startswith(b"%PDF-"):
        raise BenchmarkError("preview output does not start with %PDF-")
    return (time.perf_counter() - started) * 1000.0


def bench_preview(
    server: PerfServer,
    template_id: str,
    *,
    warmups: int,
    samples: int,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """PF-102: submit the preview render job, wait for it and download its PDF."""

    for _ in range(warmups):
        _preview_once(server, template_id, timeout)
    timings = [_preview_once(server, template_id, timeout) for _ in range(samples)]
    return {
        "metric": "preview_ms",
        "measured": statistics.median(timings),
        "samples": timings,
        "fixture": f"{DOCUMENT_PATH.relative_to(ROOT)} ({template_id})",
        "details": (
            f"median of {samples} preview render job(s) from submission through "
            f"completion and PDF download after {warmups} warm-up job(s)"
        ),
        "problems": [],
    }


def bench_concurrent_users(
    server: PerfServer,
    template_id: str,
    *,
    clients: int,
    requests_per_client: int,
) -> dict[str, Any]:
    """PF-104: ten concurrent clients reading one stored template resource."""

    barrier = threading.Barrier(clients)
    path = f"/v1/templates/{template_id}"

    def read_client() -> tuple[list[float], list[str]]:
        latencies: list[float] = []
        failures: list[str] = []
        try:
            barrier.wait(timeout=30)
        except threading.BrokenBarrierError as exc:
            return latencies, [f"barrier: {exc}"]
        for _ in range(requests_per_client):
            started = time.perf_counter()
            try:
                status, _headers, body = server.request("GET", path, timeout=10)
            except Exception as exc:  # noqa: BLE001 - each failed read is reported
                failures.append(f"request error: {exc}")
                continue
            latencies.append((time.perf_counter() - started) * 1000.0)
            if status != 200:
                failures.append(f"status {status}")
                continue
            try:
                payload = json.loads(body)
            except ValueError:
                failures.append("invalid JSON")
                continue
            if payload.get("id") != template_id:
                failures.append(f"answered id {payload.get('id')!r}")
        return latencies, failures

    with ThreadPoolExecutor(max_workers=clients) as pool:
        outcomes = list(pool.map(lambda _: read_client(), range(clients)))

    latencies = [value for client in outcomes for value in client[0]]
    failures = [problem for client in outcomes for problem in client[1]]
    expected = clients * requests_per_client
    if len(latencies) != expected:
        failures.append(f"{len(latencies)} of {expected} reads completed")
    measured = max(latencies) if latencies else None
    return {
        "metric": "max_response_ms",
        "measured": measured,
        "samples": latencies,
        "fixture": f"{template_id} on GET {path}",
        "details": (
            f"{clients} concurrent clients made {requests_per_client} read(s) each; "
            f"{len(latencies)} answered 200, max {measured:.3f} ms"
            if measured is not None
            else f"{clients} concurrent clients made no completed reads"
        ),
        "problems": failures,
        "measurements": {
            "clients": clients,
            "requests_per_client": requests_per_client,
            "completed_reads": len(latencies),
            "failed_reads": len(failures),
            "median_response_ms": statistics.median(latencies) if latencies else None,
        },
    }


def _all_jobs(
    server: PerfServer, *, timeout: float = 30.0
) -> tuple[dict[str, dict[str, Any]], int]:
    jobs: dict[str, dict[str, Any]] = {}
    page = 1
    total = 0
    while True:
        status, _headers, body = server.request(
            "GET", f"/v1/render-jobs?page={page}&page_size=100", timeout=timeout
        )
        if status != 200:
            raise BenchmarkError(f"GET /v1/render-jobs page {page} answered {status}")
        try:
            payload = json.loads(body)
            rows = payload["data"]
            pagination = payload["pagination"]
            total = int(pagination["total_items"])
        except (KeyError, TypeError, ValueError) as exc:
            raise BenchmarkError("GET /v1/render-jobs answered an invalid list") from exc
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                jobs[row["id"]] = row
        if not pagination.get("has_next"):
            break
        page += 1
    return jobs, total


def bench_concurrent_jobs(
    server: PerfServer,
    template_id: str,
    *,
    jobs: int,
    clients: int,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """PF-105: accept and complete one hundred concurrently queued jobs."""

    _before, baseline_total = _all_jobs(server, timeout=min(timeout, 30.0))
    barrier = threading.Barrier(clients)
    submission_body = {"template_id": template_id, "output": {"format": "pdf"}}

    def submit_one(_index: int) -> tuple[str | None, str | None]:
        try:
            barrier.wait(timeout=30)
        except threading.BrokenBarrierError as exc:
            return None, f"barrier: {exc}"
        try:
            status, _headers, body = server.request(
                "POST", "/v1/render-jobs", json_body=submission_body, timeout=30
            )
        except Exception as exc:  # noqa: BLE001 - each failed submission is reported
            return None, f"request error: {exc}"
        if status != 202:
            return None, f"status {status}: {body[:200]!r}"
        try:
            payload = json.loads(body)
        except ValueError:
            return None, "invalid JSON"
        job_id = payload.get("id")
        if not isinstance(job_id, str) or not job_id.startswith("rnd_"):
            return None, f"invalid job id {job_id!r}"
        return job_id, None

    with ThreadPoolExecutor(max_workers=clients) as pool:
        submitted = list(pool.map(submit_one, range(jobs)))

    accepted_ids = [job_id for job_id, _error in submitted if job_id]
    problems = [f"submit: {error}" for _job_id, error in submitted if error]
    unique_ids = len(set(accepted_ids))
    if len(accepted_ids) != jobs:
        problems.append(f"{len(accepted_ids)} of {jobs} submissions were accepted")
    if unique_ids != jobs:
        problems.append(f"{unique_ids} unique job ids were returned for {jobs} jobs")

    target = set(accepted_ids)
    deadline = time.monotonic() + timeout
    all_jobs: dict[str, dict[str, Any]] = {}
    final_total = baseline_total
    statuses: dict[str, str | None] = {job_id: None for job_id in target}
    while target:
        all_jobs, final_total = _all_jobs(server, timeout=min(timeout, 30.0))
        statuses = {
            job_id: str(all_jobs.get(job_id, {}).get("status") or "") or None
            for job_id in target
        }
        if all(
            status in TERMINAL_JOB_STATUSES for status in statuses.values()
        ):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(0.1)

    completed = sum(1 for status in statuses.values() if status == "completed")
    not_completed = [
        f"{job_id}={status!r}"
        for job_id, status in sorted(statuses.items())
        if status != "completed"
    ]
    if not_completed:
        problems.append(
            f"{len(not_completed)} of {len(target)} jobs did not complete: "
            + ", ".join(not_completed[:5])
            + (" ..." if len(not_completed) > 5 else "")
        )

    artifact_count = 0
    artifact_failures: list[str] = []
    for job_id in sorted(target):
        status, headers, body = server.request(
            "GET", f"/v1/render-jobs/{job_id}/output", timeout=min(timeout, 30.0)
        )
        if (
            status == 200
            and _content_type(headers) == "application/pdf"
            and body.startswith(b"%PDF-")
        ):
            artifact_count += 1
        else:
            artifact_failures.append(
                f"{job_id}: status {status}, type {_content_type(headers)!r}"
            )
    if artifact_count != jobs:
        problems.append(
            f"{artifact_count} of {jobs} job outputs are PDF artifacts: "
            + ", ".join(artifact_failures[:5])
            + (" ..." if len(artifact_failures) > 5 else "")
        )
    new_jobs = final_total - baseline_total
    if new_jobs != jobs:
        problems.append(
            f"the job collection grew by {new_jobs}, expected {jobs} "
            f"(before {baseline_total}, after {final_total})"
        )

    return {
        "metric": "completed_jobs",
        "measured": completed,
        "samples": [],
        "fixture": f"{template_id} on POST /v1/render-jobs",
        "details": (
            f"{len(accepted_ids)}/{jobs} jobs accepted, {completed}/{jobs} completed, "
            f"{unique_ids} unique ids, {artifact_count}/{jobs} PDF artifacts, "
            f"collection grew by {new_jobs}"
        ),
        "problems": problems,
        "measurements": {
            "jobs": jobs,
            "clients": clients,
            "accepted_jobs": len(accepted_ids),
            "unique_job_ids": unique_ids,
            "completed_jobs": completed,
            "pdf_artifacts": artifact_count,
            "baseline_jobs": baseline_total,
            "final_jobs": final_total,
            "new_jobs": new_jobs,
            "job_ids": sorted(target),
        },
    }


def _comparison(config: dict[str, Any]) -> tuple[str, float]:
    if "max" in config:
        return "<", float(config["max"])
    return ">=", float(config["minimum"])


def judge(
    requirement: str,
    measurement: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Decide one requirement from a measurement and its published threshold."""

    metric = str(config["metric"])
    comparison, threshold = _comparison(config)
    measured = measurement.get("measured")
    problems = list(measurement.get("problems") or [])
    met_threshold = False
    if isinstance(measured, int | float) and not isinstance(measured, bool):
        met_threshold = (
            measured < threshold if comparison == "<" else measured >= threshold
        )
    else:
        problems.append("no numeric measurement was recorded")
    if not met_threshold:
        problems.append(
            f"{metric} {measured} does not satisfy {comparison} {threshold:g}"
        )
    passed = met_threshold and not problems
    details = str(measurement.get("details", ""))
    if problems:
        details = "; ".join(part for part in (details, *problems) if part)
    entry: dict[str, Any] = {
        "requirement": requirement,
        "status": "pass" if passed else "fail",
        "metric": metric,
        "measured": measured,
        "comparison": comparison,
        "threshold": threshold,
        "fixture": measurement.get("fixture", ""),
        "samples": measurement.get("samples", []),
        "details": details,
    }
    if "measurements" in measurement:
        entry["measurements"] = measurement["measurements"]
    return entry


def _failure_entry(
    requirement: str, config: dict[str, Any], error: str
) -> dict[str, Any]:
    comparison, threshold = _comparison(config)
    return {
        "requirement": requirement,
        "status": "fail",
        "metric": config["metric"],
        "measured": None,
        "comparison": comparison,
        "threshold": threshold,
        "fixture": str(DOCUMENT_PATH.relative_to(ROOT)),
        "samples": [],
        "details": f"error: {error}",
    }


def environment() -> dict[str, Any]:
    return {
        "os": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count(),
    }


def run_benchmarks(thresholds: dict[str, Any]) -> list[dict[str, Any]]:
    """Run PF-101 to PF-105 and return their report entries."""

    configs = thresholds["requirements"]
    warmups = int(thresholds["warmups"])
    samples = int(thresholds["samples"])
    timeout = float(thresholds["timeout_seconds"])
    document = _document()
    measurements: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}

    def attempt(requirement: str, function: Any) -> None:
        try:
            measurements[requirement] = function()
        except Exception as exc:  # noqa: BLE001 - one failed benchmark keeps the rest running
            errors[requirement] = f"{type(exc).__name__}: {exc}"

    attempt(
        "PF-101",
        lambda: bench_render(document, warmups=warmups, samples=samples),
    )
    attempt(
        "PF-103",
        lambda: bench_memory(DOCUMENT_PATH, warmups=warmups, samples=samples),
    )

    server = PerfServer()
    try:
        server.start()
        template_id = str(document["id"])
        status, _headers, body = server.request(
            "POST", "/v1/templates", json_body=document, timeout=timeout
        )
        if status != 201:
            raise BenchmarkError(
                f"POST /v1/templates answered {status}: {body[:200]!r}"
            )
        attempt(
            "PF-102",
            lambda: bench_preview(
                server,
                template_id,
                warmups=warmups,
                samples=samples,
                timeout=timeout,
            ),
        )
        attempt(
            "PF-104",
            lambda: bench_concurrent_users(
                server,
                template_id,
                clients=int(configs["PF-104"]["clients"]),
                requests_per_client=int(configs["PF-104"]["requests_per_client"]),
            ),
        )
        attempt(
            "PF-105",
            lambda: bench_concurrent_jobs(
                server,
                template_id,
                jobs=int(configs["PF-105"]["jobs"]),
                clients=int(configs["PF-105"]["clients"]),
                timeout=timeout,
            ),
        )
    except Exception as exc:  # noqa: BLE001 - server setup errors become failures
        for requirement in ("PF-102", "PF-104", "PF-105"):
            errors.setdefault(requirement, f"{type(exc).__name__}: {exc}")
    finally:
        server.stop()

    entries: list[dict[str, Any]] = []
    for requirement in REQUIREMENTS:
        config = configs[requirement]
        if requirement in errors:
            entries.append(_failure_entry(requirement, config, errors[requirement]))
        elif requirement in measurements:
            entries.append(judge(requirement, measurements[requirement], config))
        else:
            entries.append(
                _failure_entry(requirement, config, "the benchmark produced no result")
            )
    return entries


def build_report(
    results: list[dict[str, Any]],
    thresholds: dict[str, Any],
    *,
    generated_at: str | None = None,
    environment_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    passed = sum(1 for entry in results if entry["status"] == "pass")
    failed = sum(1 for entry in results if entry["status"] == "fail")
    return {
        "suite": "openlabelserver-performance",
        "conformance": thresholds["conformance"],
        "profile": thresholds["profile"],
        "generated_at": generated_at
        or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environment": environment_info or environment(),
        "thresholds": thresholds,
        "results": results,
        "summary": {
            "total": len(results),
            "passed": passed,
            "failed": failed,
        },
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the repeatable CP-PERF performance benchmarks."
    )
    parser.add_argument(
        "--report",
        default="-",
        metavar="PATH",
        help="write the benchmark report JSON to PATH (default: stdout)",
    )
    parser.add_argument(
        "--thresholds",
        default=str(THRESHOLDS_PATH),
        metavar="PATH",
        help="read thresholds from PATH (default: tests/performance/thresholds.json)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) == 2 and arguments[0] == "--memory-child":
        return _memory_child(Path(arguments[1]))
    args = parse_args(arguments)
    try:
        thresholds = load_thresholds(args.thresholds)
    except BenchmarkError as exc:
        print(f"performance benchmark: {exc}", file=sys.stderr)
        return 2
    results = run_benchmarks(thresholds)
    report = build_report(results, thresholds)
    try:
        text = json.dumps(report, indent=2) + "\n"
        if args.report == "-":
            sys.stdout.write(text)
        else:
            Path(args.report).write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"performance benchmark: cannot write {args.report}: {exc}", file=sys.stderr)
        return 2
    for entry in results:
        print(
            f"{entry['status'].upper():4} {entry['requirement']} "
            f"{entry['metric']}={entry['measured']} {entry['comparison']} "
            f"{entry['threshold']:g}",
            file=sys.stderr,
        )
    failed = report["summary"]["failed"]
    print(
        f"performance benchmark: {report['summary']['passed']}/"
        f"{report['summary']['total']} passed, {failed} failed",
        file=sys.stderr,
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
