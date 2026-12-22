"""Shared setup, fixtures and artifact helpers for the HTTP conformance runner."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from http_client import HttpClient, HttpResponse, multipart_file
from outcomes import NotTested

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
VALID_RENDERSPEC = FIXTURES / "renderspec" / "valid" / "minimal_valid.json"
VALID_STOCKSPEC = FIXTURES / "stockspec" / "valid" / "generic_3x7.json"
VALID_CALIBRATIONSPEC = FIXTURES / "calibrationspec" / "valid" / "profile.json"
PALETTE_PNG = FIXTURES / "renderspec" / "assets" / "palette.png"
ROUND_STOCK = ROOT / "specs" / "stockspec" / "examples" / "round_2inch.yaml"

COLLECTION_PATH = "/v1/templates"
STOCK_COLLECTION = "/v1/stocks"
CALIBRATION_COLLECTION = "/v1/calibrations"
ASSET_COLLECTION = "/v1/assets"
JOB_COLLECTION = "/v1/render-jobs"
PRINT_JOB_COLLECTION = "/v1/print-jobs"
PRINTER_COLLECTION = "/v1/printers"
MISSING_PATH = "/v1/no-such-resource"
ERROR_TYPE_PREFIX = "https://openlabelserver.org/errors/"
JOB_STATUSES = ("queued", "processing", "completed", "failed", "cancelled")
PRINT_JOB_STATUSES = ("queued", "rendering", "printing", "completed", "failed", "cancelled")
RENDER_TERMINAL = ("completed", "failed", "cancelled")
PRINT_TERMINAL = ("completed", "failed", "cancelled")


class RunnerConfigError(Exception):
    """The runner cannot start: bad URL, missing or rejected credentials."""


class CheckFailure(Exception):
    """A requirement check observed a conformance failure."""


def judge(checks: dict[str, bool], detail: str) -> tuple[bool, str]:
    """Return pass when every named check passed, else list the failures."""

    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken) + f"; observed: {detail}"
    return True, detail


@dataclass
class Credentials:
    api_key: str | None = None
    bearer: str | None = None
    username: str | None = None
    password: str | None = None

    def headers(self) -> dict[str, str]:
        if self.bearer:
            return {"Authorization": f"Bearer {self.bearer}"}
        if self.api_key:
            return {"X-API-Key": self.api_key}
        return {}


@dataclass
class ReportCredentials:
    primary: Credentials = field(default_factory=Credentials)
    viewer: Credentials = field(default_factory=Credentials)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def template_document(identifier: str, name: str | None = None) -> dict[str, Any]:
    document = load_json(VALID_RENDERSPEC)
    document["id"] = identifier
    if name is not None:
        document["name"] = name
    return document


def stock_document(identifier: str) -> dict[str, Any]:
    document = load_json(VALID_STOCKSPEC)
    document["metadata"]["id"] = identifier
    return document


def calibration_document(identifier: str) -> dict[str, Any]:
    document = load_json(VALID_CALIBRATIONSPEC)
    document["metadata"]["id"] = identifier
    return document


def print_profile_document(identifier: str, printer_id: str) -> dict[str, Any]:
    document = calibration_document(identifier)
    document["printer"]["identifier"] = printer_id
    document.pop("target", None)
    return document


def is_problem(response: HttpResponse) -> bool:
    return response.content_type.split(";", 1)[0].strip() == "application/problem+json"


def error_entries(response: HttpResponse) -> list[dict[str, Any]]:
    entries = response.json().get("errors")
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, dict)]


def first_error(response: HttpResponse) -> dict[str, Any]:
    entries = error_entries(response)
    return entries[0] if entries else {}


def error_code(response: HttpResponse) -> str:
    return str(first_error(response).get("code", ""))


def is_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def link_relations(header: str) -> dict[str, str]:
    relations: dict[str, str] = {}
    for link in header.split(","):
        target, _, parameters = link.partition(";")
        target = target.strip()
        if not (target.startswith("<") and target.endswith(">")):
            continue
        for parameter in parameters.split(";"):
            name, _, value = parameter.partition("=")
            if name.strip().lower() == "rel":
                relations[value.strip().strip('"')] = target[1:-1]
    return relations


def pdf_content_stream(pdf: bytes) -> bytes:
    start = pdf.index(b"stream\n") + len(b"stream\n")
    end = pdf.index(b"\nendstream", start)
    body = pdf[start:end]
    return zlib.decompress(body) if b"/FlateDecode" in pdf[:start] else body


def pdf_media_box(pdf: bytes) -> tuple[float, float] | None:
    match = re.search(rb"/MediaBox \[0 0 ([0-9.]+) ([0-9.]+)\]", pdf)
    if match is None:
        return None
    return float(match.group(1)) * 25.4 / 72.0, float(match.group(2)) * 25.4 / 72.0


def pdf_page_count(pdf: bytes) -> int | None:
    match = re.search(rb"/Count (\d+)", pdf)
    return None if match is None else int(match.group(1))


def painted_text(pdf: bytes) -> int:
    return pdf_content_stream(pdf).count(b" Tj")


def ghostscript() -> str | None:
    for candidate in (os.environ.get("OPENLABEL_GS"), "gs", "gswin64c", "gswin32c"):
        if candidate and shutil.which(candidate):
            return candidate
    return None


def _ppm_token(data: bytes, index: int) -> tuple[bytes, int]:
    length = len(data)
    while index < length:
        if data[index : index + 1].isspace():
            index += 1
        elif data[index : index + 1] == b"#":
            while index < length and data[index : index + 1] not in (b"\r", b"\n"):
                index += 1
        else:
            break
    start = index
    while index < length and not data[index : index + 1].isspace():
        index += 1
    return data[start:index], index


def read_ppm(data: bytes) -> tuple[int, int, int, bytes]:
    """Parse a binary PPM (P6) into width, height, maxval and sample bytes."""

    magic, index = _ppm_token(data, 0)
    if magic != b"P6":
        raise CheckFailure(f"Ghostscript wrote {magic!r}, expected a P6 PPM")
    width, index = _ppm_token(data, index)
    height, index = _ppm_token(data, index)
    maxval, index = _ppm_token(data, index)
    index += 1  # one whitespace byte after maxval
    return int(width), int(height), int(maxval), data[index:]


def rasterize_pdf(pdf: bytes, dpi: int = 300) -> tuple[int, int, int, bytes]:
    executable = ghostscript()
    if executable is None:
        raise NotTested(
            "Ghostscript is required to rasterize the artifact and was not found; "
            "install it or point OPENLABEL_GS at the executable"
        )
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "artifact.pdf"
        raster = Path(directory) / "artifact.ppm"
        source.write_bytes(pdf)
        result = subprocess.run(
            [
                executable,
                "-q",
                "-dNOPAUSE",
                "-dBATCH",
                "-dSAFER",
                "-sDEVICE=ppmraw",
                f"-r{dpi}",
                f"-sOutputFile={raster}",
                str(source),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0 or not raster.is_file():
            raise CheckFailure(f"Ghostscript could not rasterize the PDF: {result.stderr.strip()}")
        return read_ppm(raster.read_bytes())


def pixel_at(
    ppm: tuple[int, int, int, bytes], x_mm: float, y_mm: float, dpi: int = 300
) -> tuple[int, int, int]:
    width, height, maxval, samples = ppm
    x = max(0, min(width - 1, int(x_mm / 25.4 * dpi)))
    y = max(0, min(height - 1, int(y_mm / 25.4 * dpi)))
    offset = (y * width + x) * 3
    raw = samples[offset : offset + 3]
    return tuple(round(channel * 255 / maxval) for channel in raw)  # type: ignore[return-value]


class RunnerBase:
    """Transport, credential handling, fixtures, polling and cleanup."""

    def __init__(
        self,
        base_url: str,
        credentials: ReportCredentials,
        *,
        timeout: float = 30.0,
        run_id: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.run_id = run_id or os.urandom(4).hex()
        self.prefix = f"http-{self.run_id}"
        self.client = HttpClient(self.base_url, timeout=timeout)
        self.credentials = credentials
        self.info: dict[str, Any] = {}
        self.auth_enabled = False
        self.primary_headers: dict[str, str] = {}
        self.viewer_headers: dict[str, str] = {}
        self.primary_bearer: str | None = credentials.primary.bearer
        self.primary_api_key: str | None = credentials.primary.api_key
        self.created: dict[str, list[str]] = {
            "templates": [],
            "stocks": [],
            "calibrations": [],
            "assets": [],
            "api_keys": [],
        }
        self.jobs: list[tuple[str, str]] = []
        self._printer_id: str | None = None
        self._printer_not_tested: str | None = None

    def identifier(self, suffix: str) -> str:
        return f"{self.prefix}-{suffix}"

    def call(
        self,
        method: str,
        path: str,
        *,
        auth: str = "primary",
        json_body: Any = ...,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        merged = dict(headers or {})
        if auth == "primary":
            base = self.primary_headers
        elif auth == "viewer":
            if not self.viewer_headers:
                raise NotTested(
                    "no viewer credential is available; supply --viewer-bearer, "
                    "--viewer-api-key or --viewer-username/--viewer-password"
                )
            base = self.viewer_headers
        else:
            base = {}
        for name, value in base.items():
            merged.setdefault(name, value)
        if json_body is ...:
            return self.client.request(method, path, body=body, headers=merged)
        return self.client.request(method, path, json_body=json_body, headers=merged)

    def get(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.call("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.call("POST", path, **kwargs)

    def put(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.call("PUT", path, **kwargs)

    def patch(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.call("PATCH", path, **kwargs)

    def delete(self, path: str, **kwargs: Any) -> HttpResponse:
        return self.call("DELETE", path, **kwargs)

    def _token_from_password(self, username: str, password: str) -> str:
        response = self.client.request(
            "POST",
            "/v1/auth/token",
            json_body={"grant_type": "password", "username": username, "password": password},
        )
        body = response.json()
        token = body.get("access_token")
        if response.status != 200 or not isinstance(token, str):
            raise RunnerConfigError(
                f"password grant for {username!r} answered {response.status}: {response.text()}"
            )
        return token

    def setup(self) -> None:
        health = self.client.request("GET", "/v1/health")
        if health.status == 0:
            raise RunnerConfigError(f"cannot connect to {self.base_url}: {health.error}")
        info = self.client.request("GET", "/v1/info")
        if info.status == 200:
            self.info = info.json()
        capabilities = self.info.get("capabilities")
        if isinstance(capabilities, dict) and isinstance(capabilities.get("authentication"), bool):
            self.auth_enabled = capabilities["authentication"]
        else:
            probe = self.client.request("GET", COLLECTION_PATH)
            self.auth_enabled = probe.status == 401

        primary = self.credentials.primary
        if self.auth_enabled and not primary.headers() and primary.username and primary.password:
            self.primary_bearer = self._token_from_password(primary.username, primary.password)
        if self.primary_bearer:
            self.primary_headers = {"Authorization": f"Bearer {self.primary_bearer}"}
        elif self.primary_api_key:
            self.primary_headers = {"X-API-Key": self.primary_api_key}
        if self.auth_enabled and not self.primary_headers:
            raise RunnerConfigError(
                "the server requires authentication; supply --api-key, --bearer or "
                "--username/--password"
            )
        if self.auth_enabled and self.primary_headers:
            probe = self.call("GET", COLLECTION_PATH)
            if probe.status in (401, 403):
                raise RunnerConfigError(
                    f"the supplied primary credentials were rejected with {probe.status}"
                )

        viewer = self.credentials.viewer
        if self.auth_enabled and not viewer.headers() and viewer.username and viewer.password:
            viewer = Credentials(
                bearer=self._token_from_password(viewer.username, viewer.password),
            )
        if viewer.bearer:
            self.viewer_headers = {"Authorization": f"Bearer {viewer.bearer}"}
        elif viewer.api_key:
            self.viewer_headers = {"X-API-Key": viewer.api_key}
        if self.auth_enabled and self.viewer_headers:
            probe = self.call("GET", COLLECTION_PATH, auth="viewer")
            if probe.status in (401, 403):
                raise RunnerConfigError(
                    f"the supplied viewer credentials were rejected with {probe.status}"
                )

    def list_total(self, collection: str, *, auth: str = "primary") -> int | None:
        response = self.get(collection, auth=auth)
        if response.status != 200:
            return None
        pagination = response.json().get("pagination")
        if not isinstance(pagination, dict):
            return None
        total = pagination.get("total_items")
        return total if isinstance(total, int) else None

    def track(self, kind: str, resource_id: str) -> None:
        if resource_id and resource_id not in self.created[kind]:
            self.created[kind].append(resource_id)

    def untrack(self, kind: str, resource_id: str) -> None:
        if resource_id in self.created[kind]:
            self.created[kind].remove(resource_id)

    def track_job(self, collection: str, job_id: str) -> None:
        pair = (collection, job_id)
        if pair not in self.jobs:
            self.jobs.append(pair)

    def create_template(
        self, suffix: str, name: str | None = None
    ) -> tuple[HttpResponse, dict[str, Any]]:
        document = template_document(self.identifier(suffix), name)
        response = self.post(COLLECTION_PATH, json_body=document)
        if response.status == 201:
            self.track("templates", str(response.json().get("id", document["id"])))
        return response, document

    def create_stock(self, suffix: str) -> tuple[HttpResponse, dict[str, Any]]:
        document = stock_document(self.identifier(suffix))
        response = self.post(STOCK_COLLECTION, json_body=document)
        if response.status == 201:
            self.track("stocks", str(response.json().get("id", document["metadata"]["id"])))
        return response, document

    def create_calibration(
        self, suffix: str, document: dict[str, Any] | None = None
    ) -> tuple[HttpResponse, dict[str, Any]]:
        body = document if document is not None else calibration_document(self.identifier(suffix))
        response = self.post(CALIBRATION_COLLECTION, json_body=body)
        if response.status == 201:
            self.track(
                "calibrations",
                str(response.json().get("id", body["metadata"]["id"])),
            )
        return response, body

    def create_printer_profile(
        self, suffix: str, printer_id: str
    ) -> tuple[HttpResponse, dict[str, Any]]:
        document = print_profile_document(self.identifier(suffix), printer_id)
        return self.create_calibration(suffix, document)

    def remove_calibration(self, calibration_id: str) -> None:
        self.delete(f"{CALIBRATION_COLLECTION}/{calibration_id}")
        self.untrack("calibrations", calibration_id)

    def upload_asset(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        *,
        extra_headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        body, header = multipart_file(filename, content, content_type)
        headers = {"Content-Type": header, **(extra_headers or {})}
        response = self.post(ASSET_COLLECTION, body=body, headers=headers)
        if response.status == 201:
            asset_id = response.json().get("id")
            if isinstance(asset_id, str):
                self.track("assets", asset_id)
        return response

    def submit_render_job(
        self, body: dict[str, Any], *, headers: dict[str, str] | None = None
    ) -> HttpResponse:
        response = self.post(JOB_COLLECTION, json_body=body, headers=headers)
        if response.status == 202:
            job_id = response.json().get("id")
            if isinstance(job_id, str):
                self.track_job(JOB_COLLECTION, job_id)
        return response

    def submit_print_job(
        self, body: dict[str, Any], *, headers: dict[str, str] | None = None
    ) -> HttpResponse:
        response = self.post(PRINT_JOB_COLLECTION, json_body=body, headers=headers)
        if response.status == 202:
            job_id = response.json().get("id")
            if isinstance(job_id, str):
                self.track_job(PRINT_JOB_COLLECTION, job_id)
        return response

    def wait_job(
        self, collection: str, job_id: str, *, timeout: float | None = None
    ) -> dict[str, Any]:
        terminal = PRINT_TERMINAL if collection == PRINT_JOB_COLLECTION else RENDER_TERMINAL
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        last: dict[str, Any] = {}
        while True:
            response = self.get(f"{collection}/{job_id}")
            if response.status == 200:
                last = response.json()
                if last.get("status") in terminal:
                    return last
            if time.monotonic() >= deadline:
                raise CheckFailure(
                    f"job {job_id} did not reach a terminal status within the timeout; "
                    f"last status {last.get('status')!r}"
                )
            time.sleep(0.1)

    def listed_printer(self) -> str | None:
        """Return the first listed printer id without triggering discovery."""

        listing = self.get(PRINTER_COLLECTION)
        if listing.status != 200:
            return None
        data = listing.json().get("data")
        if not isinstance(data, list) or not data:
            return None
        identifier = data[0].get("id") if isinstance(data[0], dict) else None
        return str(identifier) if identifier else None

    def ensure_printer(self) -> str:
        if self._printer_id:
            return self._printer_id
        if self._printer_not_tested:
            raise NotTested(self._printer_not_tested)
        printer = self.listed_printer()
        if printer:
            self._printer_id = printer
            return printer
        discovery = self.post(f"{PRINTER_COLLECTION}/discover")
        if discovery.status == 503:
            self._printer_not_tested = (
                "server printer discovery is unavailable (503): no CUPS printer is configured"
            )
            raise NotTested(self._printer_not_tested)
        if discovery.status != 200:
            raise CheckFailure(
                f"printer discovery answered {discovery.status}: {discovery.text()}"
            )
        printer = self.listed_printer()
        if printer:
            self._printer_id = printer
            return printer
        self._printer_not_tested = (
            "printer discovery found no CUPS queues for printer-dependent checks"
        )
        raise NotTested(self._printer_not_tested)

    @contextmanager
    def tied_profiles(
        self, suffix: str, printer_id: str
    ) -> Iterator[tuple[list[HttpResponse], list[str]]]:
        """Create two profiles tied for one printer and remove both afterwards."""

        suffixes = [f"{suffix}-tie-a", f"{suffix}-tie-b"]
        profile_ids = [self.identifier(part) for part in suffixes]
        responses: list[HttpResponse] = []
        try:
            for part in suffixes:
                response, _ = self.create_printer_profile(part, printer_id)
                responses.append(response)
            yield responses, profile_ids
        finally:
            for profile_id in profile_ids:
                self.remove_calibration(profile_id)

    def ensure_primary_pair(self) -> tuple[str, str]:
        """Return a working Bearer token and API key for the AP-109 fixtures."""

        bearer = self.primary_bearer
        key = self.primary_api_key
        if bearer is None and key:
            response = self.client.request(
                "POST",
                "/v1/auth/token",
                json_body={"grant_type": "api_key", "api_key": key},
            )
            token = response.json().get("access_token")
            if response.status == 200 and isinstance(token, str):
                bearer = token
        if key is None and bearer:
            response = self.call(
                "POST",
                "/v1/auth/api-keys",
                json_body={"name": f"conformance-{self.run_id}"},
            )
            body = response.json()
            if response.status == 201:
                secret = body.get("secret") or body.get("api_key") or body.get("key")
                if isinstance(secret, str) and body.get("id"):
                    key = secret
                    self.track("api_keys", str(body["id"]))
            elif response.status in (401, 403):
                raise NotTested(
                    "the primary credential cannot create an API key (requires admin), "
                    "so the Bearer-before-key fixture cannot be built"
                )
            else:
                raise CheckFailure(
                    f"creating an API key for AP-109 answered {response.status}: "
                    f"{response.text()}"
                )
        if not bearer or not key:
            raise NotTested(
                "AP-109 needs both a valid Bearer token and a valid API key; supply "
                "--bearer/--username and --api-key or an administrator credential"
            )
        return bearer, key

    def cleanup(self) -> list[str]:
        failures: list[str] = []
        for collection, job_id in reversed(self.jobs):
            response = self.delete(f"{collection}/{job_id}")
            if response.status >= 500:
                failures.append(f"DELETE {collection}/{job_id} answered {response.status}")
        for key_id in reversed(self.created["api_keys"]):
            response = self.delete(f"/v1/auth/api-keys/{key_id}")
            if response.status >= 500:
                failures.append(f"DELETE api key {key_id} answered {response.status}")
        for kind, path in (
            ("assets", ASSET_COLLECTION),
            ("calibrations", CALIBRATION_COLLECTION),
            ("stocks", STOCK_COLLECTION),
            ("templates", COLLECTION_PATH),
        ):
            for resource_id in reversed(self.created[kind]):
                response = self.delete(f"{path}/{resource_id}")
                if response.status >= 500:
                    failures.append(f"DELETE {path}/{resource_id} answered {response.status}")
        return failures
