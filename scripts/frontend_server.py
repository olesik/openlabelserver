"""Serve the built Vue bundle and forward the API prefix to the backend.

The `app` target of `docker/frontend/Dockerfile` runs this file. It answers the
two requests a plain static server cannot:

- `/v1/...` goes to the backend named by `OLS_API_URL` (API Spec §2.2), so the
  browser and the API share one origin exactly as they do behind the Vite dev
  server, and the backend needs no change;
- every other path is a file in the bundle, and a path that names no file is
  `index.html`, because the router uses history mode and a reload of `/jobs`
  must not be a 404.

Python's standard library is enough, and `http.client` streams the backend's
answer, so a rendered PDF is passed through rather than rebuilt.
"""

from __future__ import annotations

import argparse
import http.client
import logging
import mimetypes
import os
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import SplitResult, unquote, urlsplit

LOGGER = logging.getLogger("frontend_server")

API_PREFIX = "/v1"
HEALTH_PATH = "/health"
DEFAULT_PORT = 5173
DEFAULT_API = "http://127.0.0.1:8000"
UPSTREAM_TIMEOUT = 300
CHUNK = 64 * 1024

# Headers that apply to one connection only (RFC 9110 §7.6.1), so they are not
# copied in either direction.
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "trailers",
    "transfer-encoding",
    "upgrade",
}

# What a Vite bundle carries beyond the types the standard library knows.
MEDIA_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".ico": "image/x-icon",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".mjs": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}


def media_type(path: Path) -> str:
    """The media type a file in the bundle is served as."""

    known = MEDIA_TYPES.get(path.suffix.lower())
    if known is not None:
        return known
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


class FrontendHandler(BaseHTTPRequestHandler):
    """One request: the bundle, the health answer, or the API passthrough."""

    server_version = "OpenLabelServer"
    # HTTP/1.0 closes the connection after each answer, so a proxied body the
    # backend sent chunked reaches the browser without a length of its own.
    protocol_version = "HTTP/1.0"

    def do_GET(self) -> None:  # noqa: N802 - the name is BaseHTTPRequestHandler's
        self._dispatch()

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch()

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch()

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch()

    def _dispatch(self) -> None:
        path = urlsplit(self.path).path
        try:
            if path == HEALTH_PATH:
                self._plain(200, "ok\n")
            elif path == API_PREFIX or path.startswith(API_PREFIX + "/"):
                self._proxy()
            elif self.command in ("GET", "HEAD"):
                self._static(path)
            else:
                self._plain(405, "Only GET and HEAD are served for a page.\n")
        except (BrokenPipeError, ConnectionResetError):
            LOGGER.info("%s %s: the client went away", self.command, self.path)

    def _plain(self, status: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response_only(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _static(self, path: str) -> None:
        root = self.server.root  # type: ignore[attr-defined]
        index = root / "index.html"
        relative = unquote(path).lstrip("/")
        try:
            candidate = (root / relative).resolve() if relative else index
        except (OSError, ValueError):
            candidate = index
        if not candidate.is_relative_to(root):
            # A path that climbs out of the bundle is not a file in it.
            candidate = index
        elif candidate.is_dir():
            candidate = candidate / "index.html"
        elif not candidate.is_file():
            # History mode: a router path is the application, not a lost file.
            candidate = index
        if not candidate.is_file():
            self._plain(404, "Not found\n")
            return
        body = candidate.read_bytes()
        self.send_response_only(200)
        self.send_header("Content-Type", media_type(candidate))
        self.send_header("Content-Length", str(len(body)))
        if candidate.name == "index.html":
            # A deploy must not leave the previous bundle's entry point cached.
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _proxy(self) -> None:
        api: SplitResult = self.server.api  # type: ignore[attr-defined]
        body = self._request_body()
        target = api.path.rstrip("/") + self.path
        if api.scheme == "https":
            connection = http.client.HTTPSConnection(
                api.hostname, api.port, timeout=UPSTREAM_TIMEOUT
            )
        else:
            connection = http.client.HTTPConnection(
                api.hostname, api.port, timeout=UPSTREAM_TIMEOUT
            )
        headers = {
            name: value
            for name, value in self.headers.items()
            if name.lower() not in HOP_BY_HOP
        }
        headers["Host"] = api.netloc
        headers.setdefault("X-Forwarded-For", self.client_address[0])
        try:
            connection.request(self.command, target, body=body, headers=headers)
            answer = connection.getresponse()
        except OSError as error:
            LOGGER.warning("the backend at %s did not answer: %s", api.netloc, error)
            self._plain(502, "The API did not answer.\n")
            return
        try:
            self.send_response_only(answer.status, answer.reason)
            for name, value in answer.getheaders():
                if name.lower() not in HOP_BY_HOP:
                    self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                shutil.copyfileobj(answer, self.wfile, CHUNK)
        finally:
            connection.close()

    def _request_body(self) -> bytes:
        """The body the browser sent, as the bytes the backend will validate.

        A browser states the length of every JSON body it sends. A body with no
        length is not read here, which keeps an unstated stream from blocking
        the handler.
        """

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return b""
        if length <= 0:
            return b""
        return self.rfile.read(length)


def create_server(
    root: Path, api: str, host: str = "127.0.0.1", port: int = 0
) -> ThreadingHTTPServer:
    """A server for the bundle at `root`, forwarding `/v1` to `api`."""

    api_url = urlsplit(api)
    if api_url.scheme not in ("http", "https") or not api_url.hostname:
        raise SystemExit(f"OLS_API_URL must be an http or https address, not {api!r}")
    bundle = root.resolve()
    if not (bundle / "index.html").is_file():
        raise SystemExit(f"{bundle} holds no index.html; build the frontend first")
    server = ThreadingHTTPServer((host, port), FrontendHandler)
    server.daemon_threads = True
    server.root = bundle  # type: ignore[attr-defined]
    server.api = api_url  # type: ignore[attr-defined]
    return server


def parse_listen(value: str) -> tuple[str, int]:
    """The host and port a `host:port` argument names, or just a port."""

    host, separator, port = value.rpartition(":")
    if not separator:
        return "0.0.0.0", int(value)
    return host or "0.0.0.0", int(port)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve the built frontend.")
    parser.add_argument("--root", default="dist", help="directory of the built bundle")
    parser.add_argument(
        "--listen",
        default=f"0.0.0.0:{DEFAULT_PORT}",
        help="address to answer on, as host:port",
    )
    parser.add_argument(
        "--api",
        default=os.environ.get("OLS_API_URL", DEFAULT_API),
        help="backend the /v1 prefix is forwarded to",
    )
    arguments = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    host, port = parse_listen(arguments.listen)
    server = create_server(Path(arguments.root), arguments.api, host, port)
    LOGGER.info(
        "serving %s on http://%s:%s and forwarding /v1 to %s",
        server.root,  # type: ignore[attr-defined]
        host,
        server.server_address[1],
        arguments.api,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
