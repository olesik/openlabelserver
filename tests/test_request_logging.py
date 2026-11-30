"""Tests for the structured request log (`backend/logging.py`, Backend — Operations).

Every request writes one JSON line carrying the §8 operation the router matched and
the outcome it answered. The tests capture the records the logger emits before the
handler that writes them to stderr sees them, so each assertion is about the line a
deployment would ship rather than about a second formatting of it.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import logging as request_logging  # noqa: E402
from backend import main  # noqa: E402

RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)


class _Captured(logging.Handler):
    """Keeps each structured record as the level, the fields and the formatted line."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[tuple[int, dict[str, Any], str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(
            (record.levelno, dict(getattr(record, "fields", {})), self.format(record))
        )


@pytest.fixture()
def logged() -> Any:
    """Capture the request lines, and leave the logger at its default threshold."""

    handler = _Captured()
    handler.setFormatter(request_logging.JsonFormatter())
    logger = logging.getLogger(request_logging.LOGGER_NAME)
    logger.addHandler(handler)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        request_logging.configure(request_logging.DEFAULT_LOG_LEVEL)


def test_a_request_logs_the_operation_and_the_outcome_it_answered(logged: Any) -> None:
    client = TestClient(main.create_app())

    response = client.get("/v1/health")

    assert response.status_code == 200
    level, fields, line = logged.lines[-1]
    assert level == logging.INFO
    assert fields["operation"] == "getHealth"
    assert fields["summary"] == "Liveness probe"
    assert fields["method"] == "GET"
    assert fields["path"] == "/v1/health"
    assert fields["status"] == 200
    assert fields["duration_ms"] >= 0
    # One line, one object: a collector can read it without splitting the stream.
    assert "\n" not in line
    body = json.loads(line)
    assert (body["level"], body["message"]) == ("info", "request completed")
    assert (body["operation"], body["summary"]) == ("getHealth", "Liveness probe")
    assert body["time"].endswith("Z")


def test_a_stored_resource_logs_the_published_operation_of_its_route(logged: Any) -> None:
    client = TestClient(main.create_app())
    document = json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))
    document["id"] = "logging-template"
    assert client.post("/v1/templates", json=document).status_code == 201
    logged.lines.clear()

    assert client.get("/v1/templates/logging-template").status_code == 200

    _, fields, _ = logged.lines[-1]
    # The identity is the contract's, not the path a client happened to call.
    assert (fields["operation"], fields["summary"]) == ("getTemplate", "Retrieve template")
    assert fields["path"] == "/v1/templates/logging-template"
    assert fields["status"] == 200


def test_a_refusal_is_logged_at_warning_without_an_operation(logged: Any) -> None:
    client = TestClient(main.create_app())
    logged.lines.clear()

    response = client.get("/v1/no-such-resource")

    assert response.status_code == 404
    level, fields, _ = logged.lines[-1]
    assert level == logging.WARNING
    assert (fields["operation"], fields["summary"]) == (None, None)
    assert (fields["path"], fields["status"]) == ("/v1/no-such-resource", 404)


def test_the_threshold_is_the_existing_log_level_configuration(
    logged: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(request_logging.LOG_LEVEL_ENV, "warning")
    client = TestClient(main.create_app())
    logged.lines.clear()

    # A success sits below the configured threshold, so a deployment that asks for
    # warnings keeps none of them...
    assert client.get("/v1/health").status_code == 200
    assert logged.lines == []
    # ...while a refusal does reach the log.
    assert client.get("/v1/no-such-resource").status_code == 404
    assert [fields["status"] for _, fields, _ in logged.lines] == [404]


def test_the_formatter_writes_the_record_fields_as_sorted_json() -> None:
    record = logging.LogRecord(
        request_logging.LOGGER_NAME,
        logging.INFO,
        __file__,
        1,
        request_logging.MESSAGE,
        None,
        None,
    )
    record.fields = {"operation": "getHealth", "duration_ms": 1.5}

    line = request_logging.JsonFormatter().format(record)

    assert "\n" not in line
    body = json.loads(line)
    assert body["level"] == "info"
    assert body["logger"] == request_logging.LOGGER_NAME
    assert body["message"] == request_logging.MESSAGE
    assert body["operation"] == "getHealth"
    assert body["duration_ms"] == 1.5
    assert body["time"].endswith("Z")
