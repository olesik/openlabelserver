"""OpenTelemetry metrics for render and print jobs (Backend — Operations).

FastAPI's built-in telemetry records the HTTP server metrics; these job metrics are
recorded by the backend itself on the same OpenTelemetry meter provider. A render or
print job is counted when it is accepted and when it completes or fails, a histogram
records the seconds from acceptance to that end, and gauges hold the current queue
depth and running job count. API §8 publishes no metrics
operation, so no HTTP route is added: the instruments are exported through the
standard `OTEL_*` configuration the HTTP metrics use.
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from opentelemetry import metrics as otel_metrics

# The instrumentation scope the job instruments are created under.
METER_NAME = "openlabelserver.backend"

# The instrument names and units. Job counters count jobs; the duration histogram is
# in seconds, the OpenTelemetry unit for durations.
ACCEPTED = "openlabelserver.jobs.accepted"
COMPLETED = "openlabelserver.jobs.completed"
FAILED = "openlabelserver.jobs.failed"
DURATION = "openlabelserver.jobs.duration"
QUEUE_DEPTH = "openlabelserver.jobs.queue.depth"
RUNNING = "openlabelserver.jobs.running"

# The attributes every job instrument carries: the job kind and, on the duration
# histogram, the terminal outcome it measured.
JOB_TYPE = "job.type"
JOB_OUTCOME = "job.outcome"

RENDER = "render"
PRINT = "print"

_lock = threading.Lock()
_cache: tuple[Any, tuple[Any, ...]] | None = None


def _instruments() -> tuple[Any, ...]:
    """The accepted, completed, failed and duration instruments and the two gauges.

    The provider is read on use rather than at import because FastAPI installs the
    configured provider when the application is built and tests replace it per test, so
    the instruments are cached beside the provider they came from.
    """

    global _cache
    provider = otel_metrics.get_meter_provider()
    with _lock:
        if _cache is None or _cache[0] is not provider:
            meter = provider.get_meter(METER_NAME)
            _cache = (
                provider,
                (
                    meter.create_counter(
                        ACCEPTED, unit="{job}", description="Jobs the API accepted."
                    ),
                    meter.create_counter(
                        COMPLETED, unit="{job}", description="Jobs that completed."
                    ),
                    meter.create_counter(FAILED, unit="{job}", description="Jobs that failed."),
                    meter.create_histogram(
                        DURATION,
                        unit="s",
                        description="Time from job acceptance to completed or failed.",
                    ),
                    meter.create_gauge(
                        QUEUE_DEPTH,
                        unit="{job}",
                        description="Jobs waiting in the queue.",
                    ),
                    meter.create_gauge(
                        RUNNING,
                        unit="{job}",
                        description="Jobs the queue is executing.",
                    ),
                ),
            )
        return _cache[1]


def job_accepted(kind: str) -> None:
    """Count one job the API accepted, with `job.type` naming render or print."""

    _instruments()[0].add(1, {JOB_TYPE: kind})


def job_finished(kind: str, status: str, created_at: str, completed_at: str) -> None:
    """Count a completed or failed job and record its duration in seconds."""

    instruments = _instruments()
    if status == "completed":
        instruments[1].add(1, {JOB_TYPE: kind})
    elif status == "failed":
        instruments[2].add(1, {JOB_TYPE: kind})
    else:
        return
    instruments[3].record(
        _seconds(created_at, completed_at),
        {JOB_TYPE: kind, JOB_OUTCOME: status},
    )


def job_queue_state(kind: str, queued: int, running: int) -> None:
    """Set the queued (depth) and running job gauges for one job kind."""

    instruments = _instruments()
    attributes = {JOB_TYPE: kind}
    instruments[4].set(queued, attributes)
    instruments[5].set(running, attributes)


def _seconds(start: str, end: str) -> float:
    """The elapsed seconds between two API §7.1 timestamps, never negative."""

    begin = datetime.fromisoformat(start.replace("Z", "+00:00"))
    finish = datetime.fromisoformat(end.replace("Z", "+00:00"))
    return max(0.0, (finish - begin).total_seconds())
