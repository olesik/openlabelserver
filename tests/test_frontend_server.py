"""Tests for `scripts/frontend_server.py`, the server the frontend image runs.

The image answers one origin for the browser: the built bundle, and the API
under `/v1`. These tests hold it to the three things that matter — the bundle is
what a page request gets, a router path is not a 404, and the API prefix reaches
the backend with its body and answer intact — plus the two refusals: a path
outside the bundle is not served, and a backend that is not there is a `502` and
not a blank page.
"""

from __future__ import annotations

import http.client
import socket
import sys
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import frontend_server  # noqa: E402

INDEX = b'<!doctype html><html><body><div id="app"></div></body></html>'
SCRIPT = b'console.log("labels");'
PDF = b"%PDF-1.7\n" + b"label" * 40 + b"\n%%EOF\n"
PROBLEM = b'{"type":"about:blank","title":"Not Found","status":404}'


class Upstream(BaseHTTPRequestHandler):
    """The API the frontend is pointed at, recording what it was asked."""

    server_version = "TestAPI/1.0"

    def do_GET(self) -> None:  # noqa: N802 - the name is BaseHTTPRequestHandler's
        self._answer()

    def do_HEAD(self) -> None:  # noqa: N802
        self._answer()

    def do_POST(self) -> None:  # noqa: N802
        self._answer()

    def do_DELETE(self) -> None:  # noqa: N802
        self._answer()

    def _answer(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.server.requests.append(  # type: ignore[attr-defined]
            {
                "method": self.command,
                "path": self.path,
                "headers": dict(self.headers.items()),
                "body": self.rfile.read(length),
            }
        )
        if self.command == "POST":
            status, media, payload = 202, "application/json", b'{"id":"rnd_1","status":"queued"}'
        elif self.path.endswith("/output"):
            status, media, payload = 200, "application/pdf", PDF
        else:
            status, media, payload = 404, "application/problem+json", PROBLEM
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        return


@dataclass
class Site:
    """The running frontend, the backend behind it, and what reached the backend."""

    port: int
    bundle: Path
    upstream: ThreadingHTTPServer
    api: str
    requests: list[dict[str, object]]


def call(
    port: int, method: str, path: str, body: bytes | None = None
) -> tuple[int, dict[str, str], bytes]:
    """One request to the frontend, as a browser sends it."""

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"} if body is not None else {}
    try:
        connection.request(method, path, body=body, headers=headers)
        answer = connection.getresponse()
        return answer.status, dict(answer.getheaders()), answer.read()
    finally:
        connection.close()


def start(server: ThreadingHTTPServer) -> ThreadingHTTPServer:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    """A built bundle, and an API the frontend was pointed at."""

    bundle = tmp_path / "dist"
    (bundle / "assets").mkdir(parents=True)
    (bundle / "index.html").write_bytes(INDEX)
    (bundle / "assets" / "app.js").write_bytes(SCRIPT)
    (tmp_path / "secret.txt").write_text("SECRET", encoding="utf-8")

    requests: list[dict[str, object]] = []
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    upstream.daemon_threads = True
    upstream.requests = requests  # type: ignore[attr-defined]
    start(upstream)

    api = f"http://127.0.0.1:{upstream.server_address[1]}"
    server = start(frontend_server.create_server(bundle, api, "127.0.0.1", 0))
    try:
        yield Site(
            port=server.server_address[1],
            bundle=bundle,
            upstream=upstream,
            api=api,
            requests=requests,
        )
    finally:
        server.shutdown()
        server.server_close()
        upstream.shutdown()
        upstream.server_close()


def test_the_health_answer_a_healthcheck_probes(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/health")

    assert status == 200
    assert body == b"ok\n"
    assert headers["Content-Type"] == "text/plain; charset=utf-8"


def test_the_root_is_the_built_bundle(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/")

    assert status == 200
    assert body == INDEX
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-cache"


def test_a_router_path_is_the_application_and_not_a_404(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/jobs")

    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert b'id="app"' in body


def test_a_built_asset_is_served_with_its_media_type(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/assets/app.js")

    assert status == 200
    assert body == SCRIPT
    assert headers["Content-Type"] == "text/javascript; charset=utf-8"


def test_a_path_that_climbs_out_of_the_bundle_is_not_served(site: Site) -> None:
    status, _, body = call(site.port, "GET", "/%2e%2e%2fsecret.txt")

    assert status == 200
    assert body == INDEX
    assert b"SECRET" not in body


def test_the_api_prefix_reaches_the_backend_with_its_body(site: Site) -> None:
    submission = b'{"template_id":"simple_address_label","output":{"format":"pdf"}}'

    status, headers, body = call(site.port, "POST", "/v1/render-jobs?page=2", submission)

    sent = site.requests[-1]
    assert status == 202
    assert body == b'{"id":"rnd_1","status":"queued"}'
    assert headers["Content-Type"] == "application/json"
    assert sent["method"] == "POST"
    assert sent["path"] == "/v1/render-jobs?page=2"
    assert sent["body"] == submission
    assert sent["headers"]["Content-Type"] == "application/json"
    assert sent["headers"]["X-Forwarded-For"] == "127.0.0.1"


def test_a_rendered_file_is_passed_through_unchanged(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/v1/render-jobs/rnd_1/output")

    assert status == 200
    assert headers["Content-Type"] == "application/pdf"
    assert headers["Content-Length"] == str(len(PDF))
    assert body == PDF


def test_an_unknown_api_path_is_the_backends_answer_and_not_the_page(site: Site) -> None:
    status, headers, body = call(site.port, "GET", "/v1/no-such-resource")

    assert status == 404
    assert headers["Content-Type"] == "application/problem+json"
    assert body == PROBLEM


def test_a_backend_that_is_not_there_is_a_502(site: Site) -> None:
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    closed_port = holder.getsockname()[1]
    holder.close()
    server = start(
        frontend_server.create_server(
            site.bundle, f"http://127.0.0.1:{closed_port}", "127.0.0.1", 0
        )
    )
    try:
        status, _, body = call(server.server_address[1], "GET", "/v1/health")
    finally:
        server.shutdown()
        server.server_close()

    assert status == 502
    assert b"did not answer" in body


def test_a_page_refuses_a_method_that_would_change_it(site: Site) -> None:
    status, _, _ = call(site.port, "POST", "/editor", b"{}")

    assert status == 405


def test_head_answers_with_the_length_and_no_body(site: Site) -> None:
    status, headers, body = call(site.port, "HEAD", "/editor")

    assert status == 200
    assert headers["Content-Length"] == str(len(INDEX))
    assert body == b""


def test_a_bundle_that_was_not_built_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="index.html"):
        frontend_server.create_server(tmp_path, "http://127.0.0.1:8000")


def test_an_api_address_that_is_not_http_is_refused(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_bytes(INDEX)

    with pytest.raises(SystemExit, match="OLS_API_URL"):
        frontend_server.create_server(tmp_path, "backend:8000")
