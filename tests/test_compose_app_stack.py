"""Tests for the build target the Compose stack uses and where `/v1` goes.

`docker compose up` has to serve the application: the frontend image carries the
built bundle and forwards `/v1` to the backend (`scripts/frontend_server.py`),
and the backend answers that prefix. CI builds the stub images with
`BUILD_TARGET=stub` explicitly, so a default that went back to `stub` would still
pass the stub checks; these tests hold the default, the address the bundle
forwards to, and the dev override that would otherwise hide the served bundle.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "docker" / "docker-compose.yml"
BACKEND_DOCKERFILE = ROOT / "docker" / "backend" / "Dockerfile"
DEV_COMPOSE = ROOT / "docker" / "docker-compose.dev.yml"
PROD_COMPOSE = ROOT / "docker" / "docker-compose.prod.yml"


def services(path: Path) -> dict:
    """The services one compose file defines."""

    return yaml.safe_load(path.read_text(encoding="utf-8"))["services"]


def build_target(service: dict) -> str:
    """The target a service's image is built from."""

    return service["build"]["args"]["BUILD_TARGET"]


def test_the_stack_builds_the_frontend_application() -> None:
    assert build_target(services(COMPOSE)["frontend"]) == "${BUILD_TARGET:-app}"


def test_the_stack_builds_the_backend_application() -> None:
    assert build_target(services(COMPOSE)["backend"]) == "${BUILD_TARGET:-app}"


def test_the_placeholder_services_stay_placeholders() -> None:
    # The backend renders and submits in its own process, so the renderer and
    # printing containers are not part of the served application.
    stack = services(COMPOSE)
    for name in ("renderer", "printing"):
        assert build_target(stack[name]) == "${BUILD_TARGET:-stub}"


def test_the_bundle_forwards_the_api_prefix_to_the_backend() -> None:
    frontend = services(COMPOSE)["frontend"]
    assert frontend["environment"]["OLS_API_URL"] == "http://backend:8000"
    assert frontend["ports"] == ["${OLS_FRONTEND_PORT:-5173}:5173"]


def test_the_backend_image_ships_the_modules_it_imports() -> None:
    # `backend/main.py` imports `printing` and `backend/execution.py` imports
    # `renderer` and `printing`. The image copied only `backend/`, so it started
    # and exited with a module it could not find; the stack reported it as an
    # unhealthy dependency.
    text = BACKEND_DOCKERFILE.read_text(encoding="utf-8")
    for directory in ("backend", "renderer", "printing"):
        assert f"COPY {directory}/ /app/{directory}/" in text


def test_the_dev_override_does_not_hide_the_served_bundle() -> None:
    # A bind mount of `frontend/` over `/app/frontend` would replace the built
    # `dist/` with the source tree, and the served page would be a 404.
    assert "volumes" not in services(DEV_COMPOSE)["frontend"]


def test_the_production_override_keeps_the_served_bundle() -> None:
    assert "volumes" not in services(PROD_COMPOSE)["frontend"]
