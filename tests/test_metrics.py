"""Tests for the backend's OpenTelemetry request metrics (Backend — Operations).

API §8 publishes no metrics operation, so the backend adds no HTTP route. It records
the standard OpenTelemetry HTTP server metrics through FastAPI's built-in telemetry,
and a deployment exports them to an OTLP collector by configuring the standard `OTEL_*`
environment variables. These tests install an in-memory meter provider so the recorded
instruments and attributes are observed without a collector.
"""

from __future__ import annotations

import http.server
import os
import subprocess
import sys
import threading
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

from backend import main  # noqa: E402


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


def test_standard_otel_environment_exports_metrics_to_an_otlp_collector() -> None:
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
        port = server.server_address[1]
        environment = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith("OTEL_")
        }
        environment.update(
            OTEL_EXPORTER_OTLP_ENDPOINT=f"http://127.0.0.1:{port}",
            OTEL_SERVICE_NAME="openlabelserver-backend",
            OTEL_METRIC_EXPORT_INTERVAL="100",
        )
        script = (
            "import time\n"
            "from fastapi.testclient import TestClient\n"
            "from backend import main\n"
            "with TestClient(main.create_app()) as client:\n"
            "    assert client.get('/v1/health').status_code == 200\n"
            "    time.sleep(0.5)\n"
        )
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert completed.returncode == 0, completed.stderr
        assert exported.wait(5), "no OTLP export reached the collector"
    finally:
        server.shutdown()
        server.server_close()

    assert any(path == "/v1/metrics" for path, _ in received)
    assert any(b"http.server.request.duration" in body for _, body in received)
    assert any(b"openlabelserver-backend" in body for _, body in received)
