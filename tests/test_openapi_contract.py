"""The service checked against the published OpenAPI contract (API §13, B1 — API).

`specs/api/openapi.yaml` is the authoritative machine-readable contract, so the
service is held to it in three ways: an operation the service serves must be one the
contract publishes, an operation the contract publishes must be served or named as
deferred to the subsystem that will serve it, and every answer a served operation
gives must be one the operation documents — the status, the media type and a body
that validates against the published schema.

Response validation runs against the OpenAPI document itself (with the domain
schemas it references loaded from `specs/`), so the contract is the only description
of the expected bodies and this suite has none of its own to drift from.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.request import url2pathname

import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main  # noqa: E402
from printing import cups  # noqa: E402

# API §3.1 and §8: every path is served under the mandatory `/v1` prefix, while the
# OpenAPI document's operation paths are relative to its `/v1` server.
PREFIX = "/v1"
OPENAPI_PATH = ROOT / "specs" / "api" / "openapi.yaml"
OPENAPI_URI = OPENAPI_PATH.as_uri()
METHODS = ("get", "post", "put", "patch", "delete")
VERSION_HEADER = "X-API-Version"

# The operations the contract publishes that this service does not serve yet, each
# with the reason it is not served. A newly published operation fails the surface test
# until it is served or named here, so the gap cannot grow silently; §8.9's printers
# were the last set named and are served, so nothing is deferred now.
DEFERRED: dict[tuple[str, str], str] = {}

# API §8.6: a PNG signature and header, so the upload path moves bytes nothing has to
# interpret. The contract only says the content is binary.
PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16

TEMPLATE_ID = "contract_template"
STOCK_ID = "contract_stock"
CALIBRATION_ID = "contract_calibration"
PRINTER_ID = "contract_printer"
DISCOVERED_PRINTER_ID = "contract_discovered"


def _load(path: Path) -> Any:
    if path.suffix == ".yaml":
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    return json.loads(path.read_text(encoding="utf-8"))


SPEC = _load(OPENAPI_PATH)


def _retrieve(uri: str) -> Resource:
    """Load a schema reference from disk, e.g. `../renderspec/schema.json`."""

    path = Path(url2pathname(urlparse(uri).path))
    return Resource.from_contents(
        _load(path), default_specification=DRAFT202012
    )


REGISTRY = Registry(retrieve=_retrieve).with_resource(
    OPENAPI_URI, Resource.from_contents(SPEC, default_specification=DRAFT202012)
)


def _example(kind: str, name: str) -> dict[str, Any]:
    return _load(ROOT / "specs" / kind / "examples" / name)


class _FixedCups:
    """A CUPS client whose answer is fixed, so the walk needs no server (API §8.9)."""

    def __init__(self, printer: cups.DiscoveredPrinter, capabilities: cups.PrinterCapabilities):
        self._printer = printer
        self._capabilities = capabilities

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        return (self._printer,)

    def get_capabilities(self, identifier: str) -> cups.PrinterCapabilities | None:
        return self._capabilities if identifier == self._printer.identifier else None


class _UnavailableCups:
    """A CUPS server nothing answers at, which discovery reports as the §8.9 `503`."""

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        raise cups.CupsUnavailable("no CUPS server answered at localhost:631: refused")


def _contract_cups() -> _FixedCups:
    """The queue a fixed CUPS answer reports, with the capabilities it publishes."""

    printer = cups.DiscoveredPrinter(
        identifier=DISCOVERED_PRINTER_ID,
        name="Contract discovered printer",
        connection="cups",
        state="idle",
        make_and_model="Contract Printer",
        is_accepting_jobs=True,
    )
    capabilities = cups.PrinterCapabilities(
        printer_id=DISCOVERED_PRINTER_ID,
        media_sizes=(cups.media_size("na_letter_8.5x11in"),),
        resolutions=(600,),
        color_supported=False,
        duplex_supported=True,
    )
    return _FixedCups(printer, capabilities)


def _published() -> set[tuple[str, str]]:
    """Every operation the contract publishes, as (method, path without the prefix)."""

    return {
        (method.upper(), path)
        for path, item in SPEC["paths"].items()
        for method in item
        if method in METHODS
    }


def _served() -> set[tuple[str, str]]:
    """Every operation the service routes, in the contract's own spelling."""

    return {
        (method.upper(), route.path[len(PREFIX) :])
        for route in main.router.routes
        if route.path.startswith(PREFIX)
        for method in route.methods
        if method.lower() in METHODS
    }


def _published_path(path: str) -> str:
    """The published path a concrete one names, e.g. /templates/abc → /templates/{template_id}."""

    segments = path.split("?")[0].split("/")
    for candidate in SPEC["paths"]:
        parts = candidate.split("/")
        if len(parts) != len(segments):
            continue
        if all(part.startswith("{") or part == segment for part, segment in zip(parts, segments)):
            return candidate
    raise AssertionError(f"{path} is not a path the contract publishes")


def _operation(method: str, path: str) -> dict[str, Any]:
    return SPEC["paths"][_published_path(path)][method.lower()]


def _response_document(operation: dict[str, Any], status: int) -> dict[str, Any]:
    """The response object the operation documents for `status`."""

    documented = operation["responses"]
    key = str(status)
    assert key in documented or "default" in documented, (
        f"the operation documents {sorted(documented)} but answered {key}"
    )
    document = documented.get(key, documented.get("default"))
    if "$ref" in document:
        resolved = REGISTRY.resolver(base_uri=OPENAPI_URI).lookup(document["$ref"])
        return resolved.contents
    return document


def _validator(schema: dict[str, Any]) -> Draft202012Validator:
    """A validator for a schema taken from the published document.

    A `$ref` is made absolute against the OpenAPI document first, so both a reference
    to one of its components and one to a domain schema beside it resolve through the
    registry rather than against the fragment's own empty base.
    """

    if "$ref" in schema:
        return Draft202012Validator(
            {"$ref": urljoin(OPENAPI_URI, schema["$ref"])}, registry=REGISTRY
        )
    return Draft202012Validator(schema, registry=REGISTRY)


def _check(client: TestClient, method: str, path: str, **kwargs: Any) -> Any:
    """Call one operation and hold its answer to the contract; return the response."""

    response = client.request(method, path, **kwargs)
    operation = _operation(method, path[len(PREFIX) :])
    where = f"{method} {path} answered {response.status_code}"

    # API §3.2: the version header is on every response.
    assert response.headers.get(VERSION_HEADER) == main.API_VERSION, (
        f"{where} without {VERSION_HEADER}: {main.API_VERSION}"
    )

    document = _response_document(operation, response.status_code)
    media = response.headers.get("content-type", "").split(";")[0]
    if not response.content:
        assert not document.get("content"), (
            f"{where} with no body, but the contract documents "
            f"{sorted(document.get('content', {}))}"
        )
        return response

    documented = document.get("content", {})
    assert media in documented, (
        f"{where} as {media!r}, but the contract documents {sorted(documented)}"
    )
    schema = documented[media].get("schema")
    if schema is None or not media.endswith("json"):
        return response

    errors = sorted(_validator(schema).iter_errors(response.json()), key=str)
    assert not errors, (
        f"{where} with a body the published {media} schema rejects: "
        f"{errors[0].message} at {list(errors[0].path)}"
    )
    return response


def test_every_operation_the_service_serves_is_published() -> None:
    unpublished = _served() - _published()

    assert not unpublished, (
        "the service routes operations the contract does not publish: "
        f"{sorted(unpublished)}"
    )


def test_every_served_operation_declares_its_published_identity() -> None:
    """API §8: each route carries the contract's `operationId` and `summary`.

    The request log reports the operation a route declares, so a route whose identity
    drifted from the contract would log an operation the contract does not publish.
    """

    mismatched = []
    for route in main.router.routes:
        if not route.path.startswith(PREFIX):
            continue
        for method in route.methods:
            if method.lower() not in METHODS:
                continue
            operation = _operation(method.upper(), route.path[len(PREFIX) :])
            if (route.operation_id, route.summary) != (
                operation["operationId"],
                operation["summary"],
            ):
                mismatched.append(
                    f"{method} {route.path} declares "
                    f"{(route.operation_id, route.summary)!r}"
                )

    assert not mismatched, "routes without their published identity: " + "; ".join(mismatched)


def test_every_published_operation_is_served_or_declared_deferred() -> None:
    unaccounted = _published() - (_served() | set(DEFERRED))

    assert not unaccounted, (
        "the contract publishes operations the service neither serves nor defers: "
        f"{sorted(unaccounted)}"
    )


def test_no_operation_is_both_served_and_declared_deferred() -> None:
    stale = _served() & set(DEFERRED)

    assert not stale, f"the service serves operations it still declares deferred: {sorted(stale)}"


def _parameters(operation: dict[str, Any], path: str) -> list[dict[str, Any]]:
    """The operation's parameters, with the path item's own and every `$ref` resolved."""

    declared = list(SPEC["paths"][path].get("parameters", [])) + list(
        operation.get("parameters", [])
    )
    resolved = []
    for parameter in declared:
        if "$ref" in parameter:
            reference = urljoin(OPENAPI_URI, parameter["$ref"])
            parameter = REGISTRY.resolver().lookup(reference).contents
        resolved.append(parameter)
    return resolved


def test_operations_that_take_input_document_a_bad_request() -> None:
    """API §5.2: a malformed body or query parameter is a documented `400`."""

    missing = []
    for method, path in sorted(_served()):
        operation = _operation(method, path)
        takes_query = any(
            parameter.get("in") == "query" for parameter in _parameters(operation, path)
        )
        takes_json = "application/json" in operation.get("requestBody", {}).get("content", {})
        if (takes_query or takes_json) and "400" not in operation["responses"]:
            missing.append(f"{method} {path}")

    assert not missing, (
        "these operations validate input but do not publish the §5.2 400: "
        f"{', '.join(missing)}"
    )


def test_every_served_operation_answers_as_published() -> None:
    """Walk each served operation once, validating every answer it gives."""

    client = TestClient(main.create_app())
    covered: set[tuple[str, str]] = set()

    def call(method: str, path: str, **kwargs: Any) -> Any:
        covered.add((method.upper(), _published_path(path[len(PREFIX) :])))
        return _check(client, method, path, **kwargs)

    template = _example("renderspec", "simple_label.json")
    template["id"] = TEMPLATE_ID
    stock = _example("stockspec", "shipping_4x6.yaml")
    stock["metadata"]["id"] = STOCK_ID
    calibration = _example("calibrationspec", "thermal_roll_offset.yaml")
    calibration["metadata"]["id"] = CALIBRATION_ID

    call("GET", "/v1/health")
    call("GET", "/v1/info")
    # API §8.2: with no principal configured, which is §4.1's development mode, each
    # operation answers the `401` it publishes rather than inventing an identity.
    call("POST", "/v1/auth/token", json={"grant_type": "password"})
    call("GET", "/v1/auth/me")
    call("GET", "/v1/auth/api-keys")
    call("POST", "/v1/auth/api-keys", json={"name": "contract-key"})
    call("DELETE", "/v1/auth/api-keys/key_absent")

    call("GET", "/v1/templates")
    call("POST", "/v1/templates", json=template)
    call("GET", f"/v1/templates/{TEMPLATE_ID}")
    call("PUT", f"/v1/templates/{TEMPLATE_ID}", json=template)
    call("PATCH", f"/v1/templates/{TEMPLATE_ID}", json={"name": "Contract label"})
    call("POST", f"/v1/templates/{TEMPLATE_ID}/validate", json=template)

    call("GET", "/v1/stocks")
    call("POST", "/v1/stocks", json=stock)
    call("GET", f"/v1/stocks/{STOCK_ID}")
    call("PUT", f"/v1/stocks/{STOCK_ID}", json=stock)
    call("PATCH", f"/v1/stocks/{STOCK_ID}", json={"name": "Contract stock"})

    call("GET", "/v1/calibrations")
    call("POST", "/v1/calibrations", json=calibration)
    call("GET", f"/v1/calibrations/{CALIBRATION_ID}")
    call("PUT", f"/v1/calibrations/{CALIBRATION_ID}", json=calibration)
    call("PATCH", f"/v1/calibrations/{CALIBRATION_ID}", json={"name": "Contract profile"})

    upload = call(
        "POST",
        "/v1/assets",
        files={"file": ("contract.png", PNG_BYTES, "image/png")},
    )
    asset_id = upload.json()["id"]
    call("GET", "/v1/assets")
    call("GET", f"/v1/assets/{asset_id}")
    call("GET", f"/v1/assets/{asset_id}/content")

    call("GET", "/v1/render-jobs")
    job = call(
        "POST",
        "/v1/render-jobs",
        json={"template_id": TEMPLATE_ID, "output": {"format": "pdf"}},
    )
    job_id = job.json()["id"]
    call("GET", f"/v1/render-jobs/{job_id}")
    call("DELETE", f"/v1/render-jobs/{job_id}")
    # AR-111: a repeated cancellation is not a server error; the contract publishes 409.
    call("DELETE", f"/v1/render-jobs/{job_id}")
    # API §8.7: a job with no rendered file answers the 409 the output operation
    # publishes, and one that completed serves its file under the format's media type.
    call("GET", f"/v1/render-jobs/{job_id}/output")
    rendered = call(
        "POST",
        "/v1/render-jobs",
        json={"template_id": TEMPLATE_ID, "output": {"format": "postscript"}},
    )
    rendered_id = rendered.json()["id"]
    client.app.state.jobs.transition(rendered_id, "processing")
    client.app.state.jobs.transition(rendered_id, "completed", output=b"%!PS-Adobe-3.0\n")
    call("GET", f"/v1/render-jobs/{rendered_id}/output")

    # API §8.9: a print job's `printer_id` names a printer discovery reported, which
    # supplies this service's `printers` table until discovery does.
    client.app.state.printers.insert(PRINTER_ID, "Contract printer", "idle")
    call("GET", "/v1/print-jobs")
    print_job = call(
        "POST",
        "/v1/print-jobs",
        json={"template_id": TEMPLATE_ID, "printer_id": PRINTER_ID},
    )
    print_job_id = print_job.json()["id"]
    call("GET", f"/v1/print-jobs/{print_job_id}")
    call("DELETE", f"/v1/print-jobs/{print_job_id}")
    # AR-111: a repeated cancellation is not a server error; the contract publishes 409.
    call("DELETE", f"/v1/print-jobs/{print_job_id}")

    # API §8.9: discovery reconciles the queues a CUPS server reports. A server is not
    # guaranteed where the contract runs, so this walk answers with a fixed client; the
    # printing tests ask the peer through the same operations.
    call("GET", "/v1/printers")
    client.app.state.cups = _contract_cups()
    discovered = call("POST", "/v1/printers/discover")
    assert discovered.json()["discovered"] == 1
    call("GET", f"/v1/printers/{DISCOVERED_PRINTER_ID}")
    call("GET", f"/v1/printers/{DISCOVERED_PRINTER_ID}/capabilities")
    # A CUPS server that cannot be asked is the 503 the operation publishes.
    client.app.state.cups = _UnavailableCups()
    call("POST", "/v1/printers/discover")

    # The documented failures answer with the problem document the contract publishes.
    call("GET", "/v1/templates/contract_missing")
    call("POST", "/v1/templates", json={})
    call("POST", "/v1/templates", json=template)
    call("GET", "/v1/templates?page=0")
    call("GET", "/v1/stocks?page=0")
    call("GET", "/v1/calibrations?page=0")
    call("GET", "/v1/assets?page=0")
    call("GET", "/v1/render-jobs?status=bogus")
    call("POST", "/v1/stocks", content=b"{", headers={"content-type": "application/json"})
    call("GET", "/v1/render-jobs/rnd_missing")
    call("GET", "/v1/render-jobs/rnd_missing/output")
    call("POST", "/v1/render-jobs", json={})
    call("GET", "/v1/print-jobs?status=bogus")
    call("GET", "/v1/print-jobs/prt_missing")
    call("POST", "/v1/print-jobs", json={"template_id": TEMPLATE_ID, "printer_id": "missing"})
    call("GET", "/v1/printers?page=0")
    call("GET", "/v1/printers/contract_missing")
    call("GET", "/v1/printers/contract_missing/capabilities")

    call("DELETE", f"/v1/assets/{asset_id}")
    call("DELETE", f"/v1/calibrations/{CALIBRATION_ID}")
    call("DELETE", f"/v1/stocks/{STOCK_ID}")
    call("DELETE", f"/v1/templates/{TEMPLATE_ID}")

    assert covered == _served(), (
        "the contract check did not exercise every served operation: "
        f"{sorted(_served() - covered)}"
    )
