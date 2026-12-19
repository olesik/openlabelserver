"""Small stdlib HTTP client for the black-box conformance runner.

The runner must not import the backend, FastAPI's TestClient or a renderer. This
client speaks HTTP to a base URL with urllib and keeps redirects from being
followed, so an unversioned route that redirects cannot look like a `/v1`
success.
"""

from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

_UNSET = object()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Treat every 3xx answer as the response instead of following it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


@dataclass
class HttpResponse:
    """One HTTP response, including a transport failure with status 0."""

    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""
    error: str = ""

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "")

    def json(self) -> dict[str, Any]:
        try:
            value = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def text(self, limit: int = 300) -> str:
        if self.error:
            return self.error
        try:
            rendered = self.body.decode("utf-8")
        except UnicodeDecodeError:
            rendered = repr(self.body[:limit])
        return rendered[:limit]


class HttpClient:
    """A JSON/multipart HTTP client bound to one server base URL."""

    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = _UNSET,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        if path.startswith(("http://", "https://")):
            url = path
        else:
            url = self.base_url + (path if path.startswith("/") else "/" + path)
        merged = dict(headers or {})
        data = body
        if json_body is not _UNSET:
            data = json.dumps(json_body).encode("utf-8")
            merged.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(url, data=data, method=method.upper(), headers=merged)
        try:
            response = self._opener.open(request, timeout=timeout or self.timeout)
            with response:
                payload = response.read()
                return HttpResponse(
                    status=response.status,
                    headers={key.lower(): value for key, value in response.headers.items()},
                    body=payload,
                )
        except urllib.error.HTTPError as error:
            try:
                payload = error.read()
            except OSError:
                payload = b""
            return HttpResponse(
                status=error.code,
                headers={key.lower(): value for key, value in error.headers.items()},
                body=payload,
            )
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            return HttpResponse(status=0, error=str(error))


def multipart_file(
    filename: str, content: bytes, content_type: str, *, field_name: str = "file"
) -> tuple[bytes, str]:
    """Encode one ``multipart/form-data`` file field.

    Returns the request body and the ``Content-Type`` header value carrying the
    boundary.
    """

    boundary = "----openlabel-conformance-" + secrets.token_hex(12)
    lines = [
        f"--{boundary}".encode("ascii"),
        (
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"'
        ).encode(),
        f"Content-Type: {content_type}".encode("ascii"),
        b"",
        content,
        f"--{boundary}--".encode("ascii"),
        b"",
    ]
    return b"\r\n".join(lines), f"multipart/form-data; boundary={boundary}"
