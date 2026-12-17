"""The API the browser smoke test talks to.

The smoke test loads the built bundle, so the screens call the API through the
server that serves `dist/` and forwards `/v1` (`scripts/frontend_server.py`).
This stub answers the requests a mounted screen makes — the health probe, the
render job list, the template list, the stock list, the calibration list, the asset
list, the print job list and the printer list — with the shapes API Spec §6.2,
§8.3, §8.4, §8.5, §8.6, §8.7, §8.8 and §8.9 publish, so a screen asks for data and
receives it rather than a connection error.

It stores nothing and serves no other operation: it exists so the smoke test can
say what the jobs screen shows for an empty catalog, not to stand in for the
backend. Any other `/v1` path is the §5.2 `404` problem document, which names the
stub rather than pretending an operation is there.

Python's standard library is enough, so the frontend gains no dependency for it.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# API Spec §6.2: the pagination envelope every collection answers, with the §6.1
# defaults and an empty catalog.
def empty_list() -> dict:
    return {
        "object": "list",
        "data": [],
        "pagination": {
            "page": 1,
            "page_size": 20,
            "total_items": 0,
            "total_pages": 0,
            "has_next": False,
            "has_previous": False,
        },
    }


class StubHandler(BaseHTTPRequestHandler):
    """One request: health, a collection list, or the `404` for anything else."""

    # HTTP/1.0 closes each connection, which keeps the answers length-delimited
    # and the browser's fetch free of a keep-alive the stub did not implement.
    protocol_version = "HTTP/1.0"

    def do_GET(self) -> None:  # noqa: N802 - the name is BaseHTTPRequestHandler's
        path = self.path.split("?", 1)[0]
        if path == "/v1/health":
            self.send_json(200, {"status": "ok"})
        elif path in (
            "/v1/render-jobs",
            "/v1/templates",
            "/v1/stocks",
            "/v1/calibrations",
            "/v1/assets",
            "/v1/print-jobs",
            "/v1/printers",
        ):
            self.send_json(200, empty_list())
        else:
            self.send_json(
                404,
                {
                    "type": "https://openlabelserver.org/errors/not-found",
                    "title": "Not Found",
                    "status": 404,
                    "detail": f"The smoke-test stub serves no operation for {path}.",
                },
                media_type="application/problem+json",
            )

    def send_json(self, status: int, payload: dict, media_type: str = "application/json") -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response_only(status)
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output to the test's own lines."""


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the browser smoke test's stub API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    arguments = parser.parse_args()
    server = ThreadingHTTPServer((arguments.host, arguments.port), StubHandler)
    print(
        f"smoke-test stub API on http://{arguments.host}:{arguments.port}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
