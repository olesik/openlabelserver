"""Structured request logging (Backend — Operations).

One line per HTTP request, as a JSON object: the §8 operation the request named — its
published `operationId` and `summary` — and the outcome it answered, with the method,
path, status and duration. The line goes to stderr through the `openlabelserver.http`
logger, whose threshold is `OLS_LOG_LEVEL`, the variable the Compose files already
pass: `debug`, `info`, `warning`, `error` or `critical`.

The outcome's status class selects the record's severity, so the configured threshold
decides which requests a deployment keeps: `info` for a `2xx` or `3xx`, `warning` for
a `4xx` and `error` for a `5xx`. A request the router never matched carries no
operation, because §8 publishes none for it; the path and outcome are still logged.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

# The variable the Compose files already pass to the service, and the values uvicorn
# accepts for its own level, so a deployment has one spelling for the threshold.
LOG_LEVEL_ENV = "OLS_LOG_LEVEL"
DEFAULT_LOG_LEVEL = "info"
LEVELS = ("debug", "info", "warning", "error", "critical")

LOGGER_NAME = "openlabelserver.http"
MESSAGE = "request completed"


class JsonFormatter(logging.Formatter):
    """One JSON object per record: the standard fields and the record's own fields."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        line.update(getattr(record, "fields", {}))
        return json.dumps(line, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def resolve_level(value: str | None) -> str:
    """The configured threshold, lower-cased, or a message naming `OLS_LOG_LEVEL`.

    An unset variable and an empty one are the default, the way every other setting in
    `backend/config.py` reads Compose's empty string; anything else must be a level
    logging knows, because a threshold nobody applies is configuration an operator
    cannot check.
    """

    level = (value or DEFAULT_LOG_LEVEL).strip().lower()
    if level not in LEVELS:
        raise ValueError(f'{LOG_LEVEL_ENV} must be one of: {", ".join(LEVELS)}; got {value!r}.')
    return level


def configure(level: str) -> logging.Logger:
    """Set the request logger's threshold and give it exactly one JSON handler.

    The application is built more than once in a process — every test builds one — so
    the handler is added only when the logger does not already carry it, and
    `propagate` stays off: one request is one line, not a line this handler wrote and
    another the root logger formatted.
    """

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level.upper())
    logger.propagate = False
    if not any(getattr(handler, "openlabelserver", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        handler.openlabelserver = True
        logger.addHandler(handler)
    return logger


def outcome_level(status: int) -> int:
    """The severity a status class earns: a server failure is an error, a refusal a warning."""

    if status >= 500:
        return logging.ERROR
    if status >= 400:
        return logging.WARNING
    return logging.INFO


def log_request(
    logger: logging.Logger,
    *,
    operation: str | None,
    summary: str | None,
    method: str,
    path: str,
    status: int,
    duration_ms: float,
) -> None:
    """Write one structured line for a finished request."""

    logger.log(
        outcome_level(status),
        MESSAGE,
        extra={
            "fields": {
                "operation": operation,
                "summary": summary,
                "method": method,
                "path": path,
                "status": status,
                "duration_ms": round(duration_ms, 3),
            }
        },
    )


class RequestLogMiddleware:
    """Log the operation the router matched and the outcome every HTTP request answered.

    It is installed outside the other middleware, so the `401` and `403` the credential
    layer answers without reaching a route are logged too; those carry no operation,
    because no route was selected. A request that leaves the application with an
    unhandled error never starts a response here, and is logged as the `500` the
    server's outermost error handler answers with.
    """

    def __init__(self, app: Any, *, logger: logging.Logger) -> None:
        self.app = app
        self.logger = logger

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = 500

        async def capture_start(message: Any) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, capture_start)
        finally:
            route = scope.get("route")
            log_request(
                self.logger,
                operation=getattr(route, "operation_id", None),
                summary=getattr(route, "summary", None),
                method=str(scope.get("method", "")).upper(),
                path=str(scope.get("path", "")),
                status=status,
                duration_ms=(time.perf_counter() - started) * 1000,
            )
