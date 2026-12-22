"""Tests for the backend's OpenTelemetry request and job metrics (Backend — Operations).

API §8 publishes no metrics operation, so the backend adds no HTTP route. It records
the standard OpenTelemetry HTTP server metrics through FastAPI's built-in telemetry,
and accepted, completed, failed and duration metrics for render and print jobs
(`backend/metrics.py`), and a deployment exports them to an OTLP collector by
configuring the standard `OTEL_*` environment variables. These tests install an
in-memory meter provider so the recorded instruments and attributes are observed
without a collector.
"""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from opentelemetry import metrics as otel_metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main, metrics  # noqa: E402
from printing import cups  # noqa: E402

RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
PRINTER_ID = "metrics-printer"


@pytest.fixture()
def metric_reader(monkeypatch: pytest.MonkeyPatch) -> InMemoryMetricReader:
    """Keep one test's request metrics in memory without a global provider or collector."""

    for variable in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT",
        "OTEL_METRICS_EXPORTER",
    ):
        monkeypatch.delenv(variable, raising=False)
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    monkeypatch.setattr(otel_metrics, "get_meter_provider", lambda: provider)
    return reader


def _metric(reader: InMemoryMetricReader, name: str) -> Any:
    """The named metric from the reader's collected data, or a failure naming the set."""

    data = reader.get_metrics_data()
    assert data is not None, "the in-memory reader collected no metrics"
    metrics_by_name = {
        metric.name: metric
        for resource_metrics in data.resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }
    assert name in metrics_by_name, f"missing {name!r}; got {sorted(metrics_by_name)}"
    return metrics_by_name[name]


def _points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """The data points the reader holds for `name`, or an empty list when it has none."""

    data = reader.get_metrics_data()
    if data is None:
        return []
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    return list(metric.data.data_points)
    return []


def _document(template_id: str = "metrics-render") -> dict[str, Any]:
    """A published valid RenderSpec under the identity a test stores."""

    document = json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))
    document["id"] = template_id
    return document


def test_a_request_records_the_http_server_duration_metric(
    metric_reader: InMemoryMetricReader,
) -> None:
    with TestClient(main.create_app()) as client:
        response = client.get("/v1/health")

    assert response.status_code == 200
    duration = _metric(metric_reader, "http.server.request.duration")
    assert duration.unit == "s"
    points = duration.data.data_points
    assert len(points) == 1
    point = points[0]
    assert point.count == 1
    assert point.sum >= 0
    attributes = dict(point.attributes)
    assert attributes["http.request.method"] == "GET"
    assert attributes["url.scheme"] == "http"
    assert attributes["http.route"] == "/v1/health"
    assert attributes["http.response.status_code"] == 200


def test_active_requests_returns_to_zero_after_a_request(
    metric_reader: InMemoryMetricReader,
) -> None:
    with TestClient(main.create_app()) as client:
        assert client.get("/v1/health").status_code == 200

    active = _metric(metric_reader, "http.server.active_requests")
    assert active.unit == "{request}"
    points = active.data.data_points
    assert len(points) == 1
    assert points[0].value == 0
    attributes = dict(points[0].attributes)
    assert attributes["http.request.method"] == "GET"
    assert attributes["url.scheme"] == "http"


def test_a_refused_request_is_measured_with_its_status_and_no_route(
    metric_reader: InMemoryMetricReader,
) -> None:
    with TestClient(main.create_app()) as client:
        response = client.get("/v1/no-such-resource")

    assert response.status_code == 404
    duration = _metric(metric_reader, "http.server.request.duration")
    point = duration.data.data_points[0]
    attributes = dict(point.attributes)
    assert point.count == 1
    assert attributes["http.request.method"] == "GET"
    assert attributes["http.response.status_code"] == 404
    assert "http.route" not in attributes


def test_metrics_add_no_public_http_operation() -> None:
    paths = {route.path for route in main.router.routes}
    assert "/v1/metrics" not in paths
    assert "/metrics" not in paths
    with TestClient(main.create_app()) as client:
        assert client.get("/v1/metrics").status_code == 404
        assert client.get("/metrics").status_code == 404


@contextlib.contextmanager
def _otlp_collector() -> Iterator[tuple[str, list[tuple[str, bytes]]]]:
    """A local OTLP HTTP collector; yields its endpoint and the requests it receives."""

    received: list[tuple[str, bytes]] = []
    exported = threading.Event()

    class Collector(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("content-length", "0"))
            received.append((self.path, self.rfile.read(length)))
            exported.set()
            self.send_response(200)
            self.send_header("content-type", "application/x-protobuf")
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Collector)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", received
    finally:
        server.shutdown()
        server.server_close()


def _otlp_environment(endpoint: str, **extra: str) -> dict[str, str]:
    """The process environment with `OTEL_*` reset to one test collector."""

    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("OTEL_")
    }
    environment.update(
        OTEL_EXPORTER_OTLP_ENDPOINT=endpoint,
        OTEL_SERVICE_NAME="openlabelserver-backend",
    )
    environment.update(extra)
    return environment


def _run_metrics_script(environment: dict[str, str], script: str) -> None:
    """Run `script` in a fresh interpreter with `environment` and require success."""

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr


def _exported_body(received: list[tuple[str, bytes]]) -> bytes:
    """The metrics requests the collector received, joined, after requiring some."""

    assert any(path == "/v1/metrics" for path, _ in received)
    return b"".join(body for path, body in received if path == "/v1/metrics")


JOB_METRICS = (
    metrics.ACCEPTED,
    metrics.COMPLETED,
    metrics.FAILED,
    metrics.DURATION,
    metrics.QUEUE_DEPTH,
    metrics.RUNNING,
)

def _render_job_script(*, pause: bool = False) -> str:
    """A fresh interpreter script that runs one completed and one failed render job."""

    lines = [
        "import json" + (", time" if pause else ""),
        "from pathlib import Path",
        "from fastapi.testclient import TestClient",
        "from backend import main",
        "document = json.loads(Path('tests/conformance/fixtures/renderspec/valid/minimal_valid.json').read_text(encoding='utf-8'))",
        "document['id'] = 'metrics-render'",
        "app = main.create_app()",
        "with TestClient(app) as client:",
        "    app.state.render_queue.stop()",
        "    assert client.get('/v1/health').status_code == 200",
        "    assert client.post('/v1/templates', json=document).status_code == 201",
        "    assert client.post('/v1/render-jobs', json={'template_id': 'metrics-render'}).status_code == 202",
        "    assert client.post('/v1/render-jobs', json={'template_id': 'metrics-missing'}).status_code == 202",
        "    assert app.state.render_queue.run_once() is True",
        "    assert app.state.render_queue.run_once() is True",
    ]
    if pause:
        lines.append("    time.sleep(0.5)")
    return "\n".join(lines) + "\n"


def test_standard_otel_environment_exports_metrics_to_an_otlp_collector() -> None:
    with _otlp_collector() as (endpoint, received):
        _run_metrics_script(
            _otlp_environment(endpoint, OTEL_METRIC_EXPORT_INTERVAL="100"),
            _render_job_script(pause=True),
        )
        exported_body = _exported_body(received)

    assert b"http.server.request.duration" in exported_body
    assert b"openlabelserver-backend" in exported_body
    for name in JOB_METRICS:
        assert name.encode() in exported_body, f"missing {name!r} in the OTLP export"


def test_job_metrics_flush_to_the_collector_when_the_backend_shuts_down() -> None:
    with _otlp_collector() as (endpoint, received):
        # A long export interval keeps the periodic exporter quiet, so only the
        # shutdown flush can deliver the job metrics before the process exits.
        _run_metrics_script(
            _otlp_environment(endpoint, OTEL_METRIC_EXPORT_INTERVAL="600000"),
            _render_job_script(),
        )
        exported_body = _exported_body(received)

    for name in JOB_METRICS:
        assert name.encode() in exported_body, f"missing {name!r} in the shutdown export"


def _gauge(reader: InMemoryMetricReader, name: str, job_type: str) -> Any:
    """The value of the named gauge point for `job_type`."""

    points = [
        point
        for point in _points(reader, name)
        if dict(point.attributes).get(metrics.JOB_TYPE) == job_type
    ]
    assert len(points) == 1, f"expected one {name!r} point for {job_type!r}, got {points!r}"
    return points[0].value


def test_queue_depth_and_running_gauges_follow_render_jobs(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        assert client.post("/v1/templates", json=_document()).status_code == 201
        for _ in range(2):
            assert (
                client.post("/v1/render-jobs", json={"template_id": "metrics-render"})
                .status_code
                == 202
            )
        depth = _metric(metric_reader, metrics.QUEUE_DEPTH)
        assert depth.unit == "{job}"
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER) == 2
        assert _gauge(metric_reader, metrics.RUNNING, metrics.RENDER) == 0
        observed: dict[str, Any] = {}

        def render(document: dict[str, Any], **options: Any) -> bytes:
            observed["depth"] = _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER)
            observed["running"] = _gauge(metric_reader, metrics.RUNNING, metrics.RENDER)
            return b"%PDF-1.4\n"

        app.state.render_queue._render = render
        assert app.state.render_queue.run_once() is True
        assert observed == {"depth": 1, "running": 1}
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER) == 1
        assert _gauge(metric_reader, metrics.RUNNING, metrics.RENDER) == 0
        assert app.state.render_queue.run_once() is True
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER) == 0
        assert _gauge(metric_reader, metrics.RUNNING, metrics.RENDER) == 0


def test_cancelling_a_queued_render_job_lowers_the_depth_gauge(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        assert client.post("/v1/templates", json=_document()).status_code == 201
        job = client.post("/v1/render-jobs", json={"template_id": "metrics-render"}).json()
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER) == 1
        assert client.delete(f"/v1/render-jobs/{job['id']}").status_code == 200
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.RENDER) == 0
        assert _gauge(metric_reader, metrics.RUNNING, metrics.RENDER) == 0


def test_queue_depth_and_running_gauges_follow_print_jobs(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        app.state.print_queue.stop()
        app.state.printers.insert(PRINTER_ID, "Metrics printer", "idle")
        app.state.print_queue._render = lambda document, **options: b"%PDF-1.4\n"
        app.state.print_queue._submit = lambda *args, **options: 42
        app.state.print_queue._track_printer = lambda printer_job_id: cups.PrinterJob(
            identifier=printer_job_id, state="completed"
        )
        response = client.post(
            "/v1/print-jobs",
            json={"document": _document(), "printer_id": PRINTER_ID},
        )
        assert response.status_code == 202
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.PRINT) == 1
        assert _gauge(metric_reader, metrics.RUNNING, metrics.PRINT) == 0
        assert _gauge(metric_reader, metrics.RUNNING, metrics.RENDER) == 0
        assert app.state.print_queue.run_once() is True
        assert _gauge(metric_reader, metrics.QUEUE_DEPTH, metrics.PRINT) == 0
        assert _gauge(metric_reader, metrics.RUNNING, metrics.PRINT) == 1
        # The finished printing job leaves no queued job, so the pass reports no work.
        assert app.state.print_queue.run_once() is False
        assert _gauge(metric_reader, metrics.RUNNING, metrics.PRINT) == 0


def test_a_completed_render_job_records_accepted_completed_and_duration(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        assert client.post("/v1/templates", json=_document()).status_code == 201
        response = client.post("/v1/render-jobs", json={"template_id": "metrics-render"})
        assert response.status_code == 202
        assert app.state.render_queue.run_once() is True

    accepted = _points(metric_reader, metrics.ACCEPTED)
    assert len(accepted) == 1
    assert accepted[0].value == 1
    assert dict(accepted[0].attributes) == {metrics.JOB_TYPE: metrics.RENDER}
    completed = _points(metric_reader, metrics.COMPLETED)
    assert len(completed) == 1
    assert completed[0].value == 1
    assert dict(completed[0].attributes) == {metrics.JOB_TYPE: metrics.RENDER}
    assert _points(metric_reader, metrics.FAILED) == []
    duration = _metric(metric_reader, metrics.DURATION)
    assert duration.unit == "s"
    assert len(duration.data.data_points) == 1
    point = duration.data.data_points[0]
    assert point.count == 1
    assert point.sum >= 0
    assert dict(point.attributes) == {
        metrics.JOB_TYPE: metrics.RENDER,
        metrics.JOB_OUTCOME: "completed",
    }


def test_a_failed_render_job_records_failed_and_duration(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        response = client.post("/v1/render-jobs", json={"template_id": "metrics-missing"})
        assert response.status_code == 202
        assert app.state.render_queue.run_once() is True

    accepted = _points(metric_reader, metrics.ACCEPTED)
    assert len(accepted) == 1
    assert accepted[0].value == 1
    failed = _points(metric_reader, metrics.FAILED)
    assert len(failed) == 1
    assert failed[0].value == 1
    assert dict(failed[0].attributes) == {metrics.JOB_TYPE: metrics.RENDER}
    assert _points(metric_reader, metrics.COMPLETED) == []
    duration = _metric(metric_reader, metrics.DURATION)
    point = duration.data.data_points[0]
    assert point.count == 1
    assert point.sum >= 0
    assert dict(point.attributes) == {
        metrics.JOB_TYPE: metrics.RENDER,
        metrics.JOB_OUTCOME: "failed",
    }


def test_a_completed_print_job_records_accepted_completed_and_duration(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        app.state.print_queue.stop()
        app.state.printers.insert(PRINTER_ID, "Metrics printer", "idle")
        app.state.print_queue._render = lambda document, **options: b"%PDF-1.4\n"
        app.state.print_queue._submit = lambda *args, **options: None
        response = client.post(
            "/v1/print-jobs",
            json={"document": _document(), "printer_id": PRINTER_ID},
        )
        assert response.status_code == 202
        assert app.state.print_queue.run_once() is True

    accepted = _points(metric_reader, metrics.ACCEPTED)
    assert len(accepted) == 1
    assert accepted[0].value == 1
    assert dict(accepted[0].attributes) == {metrics.JOB_TYPE: metrics.PRINT}
    completed = _points(metric_reader, metrics.COMPLETED)
    assert len(completed) == 1
    assert completed[0].value == 1
    assert dict(completed[0].attributes) == {metrics.JOB_TYPE: metrics.PRINT}
    assert _points(metric_reader, metrics.FAILED) == []
    duration = _metric(metric_reader, metrics.DURATION)
    point = duration.data.data_points[0]
    assert point.count == 1
    assert point.sum >= 0
    assert dict(point.attributes) == {
        metrics.JOB_TYPE: metrics.PRINT,
        metrics.JOB_OUTCOME: "completed",
    }


def test_a_failed_print_job_records_failed_and_duration(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        app.state.print_queue.stop()
        app.state.printers.insert(PRINTER_ID, "Metrics printer", "idle")
        response = client.post(
            "/v1/print-jobs",
            json={"template_id": "metrics-missing", "printer_id": PRINTER_ID},
        )
        assert response.status_code == 202
        assert app.state.print_queue.run_once() is True

    accepted = _points(metric_reader, metrics.ACCEPTED)
    assert len(accepted) == 1
    assert accepted[0].value == 1
    failed = _points(metric_reader, metrics.FAILED)
    assert len(failed) == 1
    assert failed[0].value == 1
    assert dict(failed[0].attributes) == {metrics.JOB_TYPE: metrics.PRINT}
    assert _points(metric_reader, metrics.COMPLETED) == []
    duration = _metric(metric_reader, metrics.DURATION)
    point = duration.data.data_points[0]
    assert point.count == 1
    assert point.sum >= 0
    assert dict(point.attributes) == {
        metrics.JOB_TYPE: metrics.PRINT,
        metrics.JOB_OUTCOME: "failed",
    }


def test_a_cancelled_job_is_not_counted_completed_or_failed(
    metric_reader: InMemoryMetricReader,
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        assert client.post("/v1/templates", json=_document("metrics-cancelled")).status_code == 201
        job = client.post("/v1/render-jobs", json={"template_id": "metrics-cancelled"}).json()
        assert client.delete(f"/v1/render-jobs/{job['id']}").status_code == 200

    accepted = _points(metric_reader, metrics.ACCEPTED)
    assert len(accepted) == 1
    assert accepted[0].value == 1
    assert _points(metric_reader, metrics.COMPLETED) == []
    assert _points(metric_reader, metrics.FAILED) == []
    assert _points(metric_reader, metrics.DURATION) == []
