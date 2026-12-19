"""Tests for `backend/main.py`: the system endpoints, the templates resource, the `/v1`
prefix, the version header and problem documents.

Responses are checked against the published OpenAPI components and the tables of
the API specification, so the service and the contract cannot drift apart.
"""

from __future__ import annotations

import hashlib
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main, problems, storage  # noqa: E402
from scripts import validate_examples  # noqa: E402

OPENAPI = ROOT / "specs" / "api" / "openapi.yaml"
SPECIFICATION = ROOT / "specs" / "api" / "specification.md"
PROBLEM = "application/problem+json"

# API §8.3: the validate operation takes any path id and stores nothing to look up.
VALIDATE = "/v1/templates/minimal-valid/validate"
RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
STOCK_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "stockspec" / "valid" / "generic_3x7.json"
)
CALIBRATION_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "calibrationspec" / "valid" / "profile.json"
)

# API Spec §3.3: the domain document versions the specification publishes.
SPECIFICATIONS = {"renderspec": "1.0", "stockspec": "1.0", "calibrationspec": "1.0"}

# API §8.3 to §8.5: the patch schema each PATCH publishes, and the schema the document
# a patch merges into has to satisfy.
PATCH_SCHEMAS = {
    "templates": "TemplatePatch",
    "stocks": "StockPatch",
    "calibrations": "CalibrationPatch",
}
DOMAIN_SCHEMAS = {
    "templates": ROOT / "specs" / "renderspec" / "schema.json",
    "stocks": ROOT / "specs" / "stockspec" / "schema.json",
    "calibrations": ROOT / "specs" / "calibrationspec" / "schema.json",
}


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(main.create_app()) as test_client:
        # The queue renders jobs in its own thread; a test that asserts the status a
        # submission left drives the store itself, so the queue is stopped here.
        test_client.app.state.render_queue.stop()
        yield test_client


def _validator(schema_name: str) -> Any:
    """An OpenAPI component validator, resolved the way the example validator resolves it."""

    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    return validate_examples.validator_for(schema_name, validate_examples.openapi_registry(spec))


def _render_document() -> dict[str, Any]:
    return json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))


def _free_port() -> int:
    """A port the kernel just released, for the server under test to claim."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _get_when_ready(
    process: subprocess.Popen[str], url: str, timeout: float = 30.0
) -> tuple[int, Any, Any]:
    """Poll `url` until the server answers, or fail with what the process said."""

    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"the server exited with {process.returncode}: {process.stderr.read()}")
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                return response.status, response.headers, json.loads(response.read())
        except urllib.error.URLError as exc:  # not listening yet
            last_error = exc
            time.sleep(0.2)
    pytest.fail(f"{url} did not answer within {timeout:.0f}s: {last_error}")


def test_info_reports_the_published_versions(client: TestClient) -> None:
    response = client.get("/v1/info")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["api_version"] == "1.0"
    assert body["specifications"] == SPECIFICATIONS
    assert isinstance(body["server_version"], str) and body["server_version"]
    # Both output formats render and the print queue submits to a printer, so both
    # capabilities are claimed; authentication is claimed only when it is configured.
    assert body["capabilities"] == {
        "rendering": ["pdf", "postscript"],
        "printing": True,
        "authentication": False,
    }
    _validator("InfoResponse").validate(body)


def test_health_reports_ok(client: TestClient) -> None:
    response = client.get("/v1/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"status": "ok"}
    assert response.headers["X-API-Version"] == "1.0"
    _validator("HealthResponse").validate(response.json())


def test_templates_are_listed_as_an_empty_paginated_collection(client: TestClient) -> None:
    response = client.get("/v1/templates")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["X-API-Version"] == "1.0"
    body = response.json()
    # API §8.3: no operation stores a template, so the catalog is genuinely empty.
    assert body["object"] == "list"
    assert body["data"] == []
    # API §6.2: the envelope, with the §6.1 defaults.
    assert body["pagination"] == {
        "page": 1,
        "page_size": 20,
        "total_items": 0,
        "total_pages": 0,
        "has_next": False,
        "has_previous": False,
    }
    _validator("TemplateList").validate(body)


def test_templates_honor_the_pagination_parameters(client: TestClient) -> None:
    response = client.get("/v1/templates?page=3&page_size=50")

    assert response.status_code == 200
    body = response.json()
    # The requested page is echoed even past the last one, and total_pages is
    # ceil(total_items / page_size) over the same empty catalog.
    assert body["pagination"] == {
        "page": 3,
        "page_size": 50,
        "total_items": 0,
        "total_pages": 0,
        "has_next": False,
        "has_previous": True,
    }
    _validator("TemplateList").validate(body)


def test_templates_reject_a_page_parameter_outside_the_specification(
    client: TestClient,
) -> None:
    # API §6.1 bounds both parameters; §5.2 makes an invalid query parameter a 400.
    for query in ("page=0", "page=-1", "page=two", "page_size=0", "page_size=101"):
        response = client.get(f"/v1/templates?{query}")

        assert response.status_code == 400, query
        assert response.headers["content-type"] == PROBLEM, query
        body = response.json()
        assert body["type"] == "https://openlabelserver.org/errors/bad-request", query
        assert body["status"] == 400, query
        assert body["instance"] == "/v1/templates", query
    # The documented boundaries themselves are valid.
    for query in ("page=1", "page_size=1", "page_size=100"):
        assert client.get(f"/v1/templates?{query}").status_code == 200, query


def _document(template_id: str = "minimal-valid", name: str | None = None) -> dict[str, Any]:
    """The published valid fixture under another identity, for the storing endpoints."""

    document = _render_document()
    document["id"] = template_id
    if name is not None:
        document["name"] = name
    return document


def _stock_document(stock_id: str = "generic-3x7", name: str | None = None) -> dict[str, Any]:
    """The published valid StockSpec fixture under another identity."""

    document = json.loads(STOCK_DOCUMENT.read_text(encoding="utf-8"))
    document["metadata"]["id"] = stock_id
    if name is not None:
        document["metadata"]["name"] = name
    return document


def _calibration_document(
    calibration_id: str = "laser-sheet", name: str | None = None
) -> dict[str, Any]:
    """The published valid CalibrationSpec fixture under another identity."""

    document = json.loads(CALIBRATION_DOCUMENT.read_text(encoding="utf-8"))
    document["metadata"]["id"] = calibration_id
    if name is not None:
        document["metadata"]["name"] = name
    return document


def test_create_stores_the_template_and_returns_the_resource(client: TestClient) -> None:
    document = _document()
    response = client.post("/v1/templates", json=document)

    assert response.status_code == 201
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    # API §7.1 and §9.3: the resource id is the document's own id.
    assert (body["id"], body["object"]) == (document["id"], "template")
    assert body["document"] == document
    assert body["created_at"].endswith("Z")
    # `updated_at` is OPTIONAL (§7.1), and nothing has updated the document yet.
    assert "updated_at" not in body
    _validator("Template").validate(body)
    # The collection that was empty lists it, with the §6.2 arithmetic.
    listing = client.get("/v1/templates").json()
    assert listing["pagination"]["total_items"] == 1
    assert [item["id"] for item in listing["data"]] == [document["id"]]


def test_create_rejects_a_duplicate_id(client: TestClient) -> None:
    assert client.post("/v1/templates", json=_document()).status_code == 201
    duplicate = _document(name="Second Name")
    response = client.post("/v1/templates", json=duplicate)

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/conflict"
    assert body["status"] == 409
    # AR-103 rejects the create; the stored document keeps its own content.
    stored = client.get("/v1/templates/minimal-valid").json()
    assert stored["document"]["name"] != "Second Name"


def test_create_rejects_an_invalid_document_and_stores_nothing(client: TestClient) -> None:
    document = _document()
    del document["page"]
    response = client.post("/v1/templates", json=document)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    entry = response.json()["errors"][0]
    assert (entry["field"], entry["code"]) == ("page", "required")
    # AR-106: a document that fails the schema is never persisted.
    assert client.get("/v1/templates/minimal-valid").status_code == 404


def test_retrieving_an_unknown_template_is_a_not_found(client: TestClient) -> None:
    response = client.get("/v1/templates/absent-template")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/not-found"
    assert body["instance"] == "/v1/templates/absent-template"


def test_replace_updates_the_stored_document(client: TestClient) -> None:
    created = client.post("/v1/templates", json=_document()).json()
    replacement = _document(name="Replaced Name")
    replacement["page"]["width"] = 60.0
    response = client.put("/v1/templates/minimal-valid", json=replacement)

    assert response.status_code == 200
    body = response.json()
    assert body["document"] == replacement
    # §7.1: the creation time is the resource's, and the replace stamps the change.
    assert body["created_at"] == created["created_at"]
    assert body["updated_at"].endswith("Z")
    assert client.get("/v1/templates/minimal-valid").json() == body
    _validator("Template").validate(body)


def test_replace_rejects_a_document_naming_another_id(client: TestClient) -> None:
    created = client.post("/v1/templates", json=_document()).json()
    response = client.put("/v1/templates/other-template", json=_document())

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"] == "https://openlabelserver.org/errors/conflict"
    # AR-102: the stored document is untouched.
    assert client.get("/v1/templates/minimal-valid").json() == created


def test_replace_of_an_unknown_template_is_a_not_found(client: TestClient) -> None:
    # The document names the path id, so the identity rule passes and existence decides.
    response = client.put("/v1/templates/absent-template", json=_document("absent-template"))

    assert response.status_code == 404
    assert response.json()["type"] == "https://openlabelserver.org/errors/not-found"


def test_patch_updates_the_document_metadata(client: TestClient) -> None:
    created = client.post("/v1/templates", json=_document()).json()
    response = client.patch(
        "/v1/templates/minimal-valid", json={"name": "Patched Name", "description": "A note."}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["document"]["name"] == "Patched Name"
    assert body["document"]["description"] == "A note."
    # The patch edits metadata only: the identity and the layout are the document's.
    assert body["document"]["id"] == created["document"]["id"]
    assert body["document"]["layers"] == created["document"]["layers"]
    assert body["updated_at"].endswith("Z")
    assert client.get("/v1/templates/minimal-valid").json() == body


def test_patch_rejects_metadata_that_breaks_the_document(client: TestClient) -> None:
    created = client.post("/v1/templates", json=_document()).json()
    response = client.patch("/v1/templates/minimal-valid", json={"name": 12})

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["errors"][0]["field"] == "name"
    # The patched document is validated as a whole, and a failure stores nothing.
    assert client.get("/v1/templates/minimal-valid").json() == created


def test_patch_with_nothing_to_change_returns_the_template(client: TestClient) -> None:
    created = client.post("/v1/templates", json=_document()).json()
    response = client.patch(
        "/v1/templates/minimal-valid", json={"name": created["document"]["name"]}
    )

    assert response.status_code == 200
    # §7.1: `updated_at` records a modification, so an unchanged document keeps none.
    assert response.json() == created


def test_delete_removes_the_template(client: TestClient) -> None:
    client.post("/v1/templates", json=_document())

    response = client.delete("/v1/templates/minimal-valid")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get("/v1/templates/minimal-valid").status_code == 404
    # A second delete has nothing left to remove.
    assert client.delete("/v1/templates/minimal-valid").status_code == 404


def test_the_collection_pages_over_stored_templates(client: TestClient) -> None:
    for number in (1, 2, 3):
        document = _document(f"template-{number}", f"Template {number}")
        assert client.post("/v1/templates", json=document).status_code == 201

    page = client.get("/v1/templates?page=2&page_size=2").json()

    assert page["pagination"] == {
        "page": 2,
        "page_size": 2,
        "total_items": 3,
        "total_pages": 2,
        "has_next": False,
        "has_previous": True,
    }
    assert len(page["data"]) == 1
    _validator("TemplateList").validate(page)


def test_the_collection_sorts_and_filters(client: TestClient) -> None:
    # API §6.1 makes sort and filter collection parameters, so a stored catalog has to
    # honour them instead of returning every row whatever the request asked for.
    for template_id, name in (("zebra", "Zebra"), ("apple", "apple"), ("pie", "Apple pie")):
        assert client.post("/v1/templates", json=_document(template_id, name)).status_code == 201

    def names(query: str) -> list[str]:
        body = client.get(f"/v1/templates?{query}").json()
        return [item["document"]["name"] for item in body["data"]]

    assert names("sort=name") == ["Apple pie", "Zebra", "apple"]
    assert names("sort=-name") == ["apple", "Zebra", "Apple pie"]
    # The filter is a case-insensitive substring of the document name.
    assert names("filter=apple") == ["Apple pie", "apple"]
    assert names("filter=APPLE") == ["Apple pie", "apple"]
    # An undocumented sort field is an invalid query parameter, not a silent default.
    assert client.get("/v1/templates?sort=document").status_code == 400


def test_templates_survive_a_new_application_instance(tmp_path: Path) -> None:
    database = tmp_path / "templates.db"
    with TestClient(main.create_app(database)) as first:
        assert first.post("/v1/templates", json=_document()).status_code == 201

    # A second application on the same database is what a restart leaves the API with.
    with TestClient(main.create_app(database)) as second:
        response = second.get("/v1/templates/minimal-valid")

    assert response.status_code == 200
    assert response.json()["document"] == _document()


def test_paginated_response_links_the_first_and_next_pages(client: TestClient) -> None:
    for number in range(1, 6):
        document = _document(f"template-{number}")
        assert client.post("/v1/templates", json=document).status_code == 201

    page = client.get("/v1/templates?page=2&page_size=2")

    # API §6.3 publishes the relations in this order and this form.
    assert page.headers["link"] == (
        '</v1/templates?page=3&page_size=2>; rel="next", '
        '</v1/templates?page=1&page_size=2>; rel="first"'
    )
    following = client.get("/v1/templates?page=3&page_size=2").json()
    assert following["pagination"]["page"] == 3
    assert len(following["data"]) == 1


def test_pagination_links_keep_the_collection_query(client: TestClient) -> None:
    for number in range(1, 4):
        document = _document(f"template-{number}", f"Template {number}")
        assert client.post("/v1/templates", json=document).status_code == 201

    page = client.get("/v1/templates?page=1&page_size=2&filter=template&sort=name")

    # A next link that dropped the filter or the sort would leave the collection.
    assert page.headers["link"] == (
        '</v1/templates?page=2&page_size=2&filter=template&sort=name>; rel="next"'
    )


def test_the_page_links_keep_every_collection_filter(client: TestClient) -> None:
    """API §6.3: a target keeps whichever filter parameter its collection publishes."""

    for number in (1, 2):
        template = _document(f"template-{number}", f"Template {number}")
        stock = _stock_document(f"stock-{number}", f"Stock {number}")
        assert client.post("/v1/templates", json=template).status_code == 201
        assert client.post("/v1/stocks", json=stock).status_code == 201
        _upload(
            client,
            content=f"<svg id='{number}'/>".encode(),
            filename=f"{number}.svg",
            media_type="image/svg+xml",
        )
    for identifier in ("printer-b-one", "printer-b-two"):
        document = _calibration_document(identifier)
        document["printer"]["identifier"] = "printer-b"
        assert client.post("/v1/calibrations", json=document).status_code == 201

    # Each collection names its filter parameter in a different word, and every one of
    # them has to survive into the target a link names.
    collections = {
        "/v1/templates?page=1&page_size=1&filter=template": "filter=template",
        "/v1/stocks?page=1&page_size=1&filter=stock": "filter=stock",
        "/v1/calibrations?page=1&page_size=1&printer_id=printer-b": "printer_id=printer-b",
        "/v1/assets?page=1&page_size=1&content_type=image%2Fsvg%2Bxml": (
            "content_type=image%2Fsvg%2Bxml"
        ),
    }
    for path, filter_query in collections.items():
        collection = path.split("?")[0]
        link = client.get(path).headers["link"]
        assert f"<{collection}?page=2&page_size=1&{filter_query}>" in link, path

    # The link the calibration collection publishes answers the page it names, and that
    # page is the filtered one rather than a page of the whole catalog.
    following = client.get("/v1/calibrations?page=2&page_size=1&printer_id=printer-b").json()
    assert following["pagination"]["total_items"] == 2
    assert len(following["data"]) == 1


def test_a_single_page_collection_carries_no_link_header(client: TestClient) -> None:
    assert client.post("/v1/templates", json=_document()).status_code == 201

    # §6.3's relations name other pages, and a collection with one page has none.
    assert "link" not in client.get("/v1/templates").headers


def test_create_stores_the_stock_and_returns_the_resource(client: TestClient) -> None:
    document = _stock_document()
    response = client.post("/v1/stocks", json=document)

    assert response.status_code == 201
    body = response.json()
    # API §9.3: a stock's identity is `document.metadata.id`.
    assert (body["id"], body["object"]) == (document["metadata"]["id"], "stock")
    assert body["document"] == document
    assert body["created_at"].endswith("Z")
    assert "updated_at" not in body
    _validator("Stock").validate(body)
    listing = client.get("/v1/stocks").json()

    assert listing["pagination"]["total_items"] == 1
    assert [item["id"] for item in listing["data"]] == [document["metadata"]["id"]]


def test_create_rejects_a_duplicate_stock(client: TestClient) -> None:
    assert client.post("/v1/stocks", json=_stock_document()).status_code == 201
    response = client.post("/v1/stocks", json=_stock_document(name="Second Name"))

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"] == "https://openlabelserver.org/errors/conflict"
    # AR-104 enforces catalog uniqueness; the stored metadata is still the first one.
    stored = client.get("/v1/stocks/generic-3x7").json()
    assert stored["document"]["metadata"]["name"] != "Second Name"


def test_create_rejects_an_invalid_stock_and_stores_nothing(client: TestClient) -> None:
    document = _stock_document()
    del document["pitch"]
    response = client.post("/v1/stocks", json=document)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    # §5.3's detail names the domain document that failed, not always a RenderSpec.
    assert response.json()["detail"] == "StockSpec document failed schema validation."
    assert response.json()["errors"][0]["field"] == "pitch"
    assert client.get("/v1/stocks/generic-3x7").status_code == 404


@pytest.mark.parametrize(
    ("change", "field", "code"),
    [
        (lambda d: d["pitch"].update(horizontal=60.0), "pitch.horizontal", "SS-105"),
        (lambda d: d["pitch"].update(vertical=30.0), "pitch.vertical", "SS-105"),
        (lambda d: d["grid"].update(columns=4), "grid.columns", "SS-106"),
        (lambda d: d["grid"].update(rows=8), "grid.rows", "SS-106"),
        (lambda d: d["margins"].update(right=8.7), "margins.right", "SS-107"),
        (lambda d: d["margins"].update(bottom=9.0), "margins.bottom", "SS-107"),
        (lambda d: d["label"].update(corner_radius=19.2), "label.corner_radius", "SS-109"),
        (
            lambda d: d["printable_area"].update(left=30.0, right=33.5),
            "printable_area",
            "SS-110",
        ),
        (
            lambda d: d["printable_area"].update(top=19.0, bottom=19.1),
            "printable_area",
            "SS-110",
        ),
    ],
)
def test_create_rejects_a_stock_that_breaks_stock_geometry(
    client: TestClient, change: Any, field: str, code: str
) -> None:
    document = _stock_document()
    change(document)
    response = client.post("/v1/stocks", json=document)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/validation-error"
    # API §5.3: the field names the value and the code names the rule §6 states.
    assert any(error["field"] == field and error["code"] == code for error in body["errors"])
    assert client.get("/v1/stocks/generic-3x7").status_code == 404


def test_create_accepts_a_stock_at_the_stock_geometry_bounds(client: TestClient) -> None:
    document = _stock_document("bounds-stock")
    document["page"] = {"width": 10.0, "height": 10.0}
    document["label"] = {
        "width": 10.0,
        "height": 10.0,
        "shape": "rounded-rectangle",
        "corner_radius": 5.0,
    }
    document["grid"] = {"rows": 1, "columns": 1}
    document["margins"] = {"left": 0.0, "top": 0.0, "right": 0.0, "bottom": 0.0}
    document["pitch"] = {"horizontal": 10.0, "vertical": 10.0}
    document.pop("printable_area")

    assert client.post("/v1/stocks", json=document).status_code == 201

    # §6.5 allows ±0.1 mm, so a 0.05 mm difference is valid.
    tolerant = _stock_document("tolerance-stock")
    tolerant["margins"].update(right=8.55, bottom=8.75)
    assert client.post("/v1/stocks", json=tolerant).status_code == 201


def test_replace_rejects_a_stock_that_breaks_stock_geometry(client: TestClient) -> None:
    created = client.post("/v1/stocks", json=_stock_document()).json()
    replacement = _stock_document()
    replacement["pitch"]["horizontal"] = 60.0

    response = client.put("/v1/stocks/generic-3x7", json=replacement)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    assert any(
        error["field"] == "pitch.horizontal" and error["code"] == "SS-105"
        for error in response.json()["errors"]
    )
    assert client.get("/v1/stocks/generic-3x7").json() == created


def test_replace_requires_the_stock_metadata_id_to_match_the_path(client: TestClient) -> None:
    created = client.post("/v1/stocks", json=_stock_document()).json()
    response = client.put("/v1/stocks/other-stock", json=_stock_document())

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"] == "https://openlabelserver.org/errors/conflict"
    # AR-104: the stored document is untouched.
    assert client.get("/v1/stocks/generic-3x7").json() == created


def test_replace_updates_the_stored_stock(client: TestClient) -> None:
    created = client.post("/v1/stocks", json=_stock_document()).json()
    replacement = _stock_document()
    replacement["grid"]["rows"] = 6
    # §6.5: the new bottom row leaves more sheet below it, so the stored bottom
    # margin would no longer match; the replacement leaves that optional margin out.
    del replacement["margins"]["bottom"]
    response = client.put("/v1/stocks/generic-3x7", json=replacement)

    assert response.status_code == 200
    body = response.json()
    assert body["document"] == replacement
    assert body["created_at"] == created["created_at"]
    assert body["updated_at"].endswith("Z")
    _validator("Stock").validate(body)


def test_an_unknown_stock_is_a_not_found(client: TestClient) -> None:
    # The document names the path id, so the identity rule passes and existence decides.
    unknown = _stock_document("absent-stock")

    assert client.get("/v1/stocks/absent-stock").status_code == 404
    assert client.put("/v1/stocks/absent-stock", json=unknown).status_code == 404
    assert client.delete("/v1/stocks/absent-stock").status_code == 404


def test_patch_updates_the_stock_metadata(client: TestClient) -> None:
    created = client.post("/v1/stocks", json=_stock_document()).json()
    response = client.patch(
        "/v1/stocks/generic-3x7",
        json={"name": "Patched", "description": "A4 sheet.", "tags": ["a4"]},
    )

    assert response.status_code == 200
    body = response.json()
    # `name`, `description` and `tags` are the fields `StockPatch` publishes, and all
    # three live in StockSpec `metadata`.
    assert body["document"]["metadata"]["name"] == "Patched"
    assert body["document"]["metadata"]["description"] == "A4 sheet."
    assert body["document"]["metadata"]["tags"] == ["a4"]
    # The patch edits metadata only: the identity and the geometry are the document's.
    assert body["document"]["metadata"]["id"] == "generic-3x7"
    assert body["document"]["grid"] == created["document"]["grid"]
    _validator("Stock").validate(body)
    # The merge is stored, not only answered: a patch that shared the stored metadata
    # dictionary would report the change while writing nothing.
    assert client.get("/v1/stocks/generic-3x7").json() == body


def test_the_stock_collection_sorts_and_filters(client: TestClient) -> None:
    for stock_id, name in (("zebra-stock", "Zebra Stock"), ("apple-stock", "apple stock")):
        assert client.post("/v1/stocks", json=_stock_document(stock_id, name)).status_code == 201

    def names(query: str) -> list[str]:
        body = client.get(f"/v1/stocks?{query}").json()
        return [item["document"]["metadata"]["name"] for item in body["data"]]

    assert names("sort=name") == ["Zebra Stock", "apple stock"]
    assert names("sort=-name") == ["apple stock", "Zebra Stock"]
    # The filter is a case-insensitive substring of `metadata.name`.
    assert names("filter=STOCK&sort=name") == ["Zebra Stock", "apple stock"]
    assert client.get("/v1/stocks?sort=document").status_code == 400


def test_create_stores_the_calibration_profile(client: TestClient) -> None:
    document = _calibration_document()
    response = client.post("/v1/calibrations", json=document)

    assert response.status_code == 201
    body = response.json()
    # API §9.3: a calibration's identity is `document.metadata.id` too.
    assert (body["id"], body["object"]) == (document["metadata"]["id"], "calibration")
    assert body["document"] == document
    _validator("Calibration").validate(body)


def test_calibration_conflicts_and_not_found_follow_the_stock_rules(client: TestClient) -> None:
    assert client.post("/v1/calibrations", json=_calibration_document()).status_code == 201
    duplicate = client.post("/v1/calibrations", json=_calibration_document())
    mismatch = client.put("/v1/calibrations/other-profile", json=_calibration_document())
    unknown = _calibration_document("absent-profile")

    # AR-104: catalog uniqueness and the §9.3 identity rule, then existence.
    assert duplicate.status_code == 409
    assert mismatch.status_code == 409
    assert mismatch.json()["type"] == "https://openlabelserver.org/errors/conflict"
    assert client.get("/v1/calibrations/absent-profile").status_code == 404
    assert client.put("/v1/calibrations/absent-profile", json=unknown).status_code == 404
    assert client.delete("/v1/calibrations/absent-profile").status_code == 404


def test_patch_toggles_the_calibration_and_the_collection_filters_by_printer(
    client: TestClient,
) -> None:
    assert client.post("/v1/calibrations", json=_calibration_document()).status_code == 201
    other = _calibration_document("other-profile")
    other["printer"]["identifier"] = "printer-b"
    assert client.post("/v1/calibrations", json=other).status_code == 201

    patched = client.patch(
        "/v1/calibrations/laser-sheet",
        json={"name": "Patched Profile", "description": "Laser offset.", "enabled": False},
    )

    assert patched.status_code == 200
    # `enabled` is a CalibrationSpec root property, and the other two `CalibrationPatch`
    # fields are metadata.
    assert patched.json()["document"]["enabled"] is False
    assert patched.json()["document"]["metadata"]["name"] == "Patched Profile"
    assert patched.json()["document"]["metadata"]["description"] == "Laser offset."
    _validator("Calibration").validate(patched.json())
    assert client.get("/v1/calibrations/laser-sheet").json() == patched.json()
    # `printer_id` is the collection filter OpenAPI publishes for this resource.
    filtered = client.get("/v1/calibrations?printer_id=printer-b").json()
    assert [item["id"] for item in filtered["data"]] == ["other-profile"]


def test_stocks_survive_a_new_application_instance(tmp_path: Path) -> None:
    database = tmp_path / "catalogs.db"
    with TestClient(main.create_app(database)) as first:
        assert first.post("/v1/stocks", json=_stock_document()).status_code == 201
        assert first.post("/v1/calibrations", json=_calibration_document()).status_code == 201

    with TestClient(main.create_app(database)) as second:
        stock = second.get("/v1/stocks/generic-3x7")
        calibration = second.get("/v1/calibrations/laser-sheet")

    assert stock.status_code == 200
    assert calibration.status_code == 200
    assert stock.json()["document"] == _stock_document()


def test_a_duplicate_create_leaves_the_database_writable(tmp_path: Path) -> None:
    database = tmp_path / "templates.db"
    with TestClient(main.create_app(database)) as first:
        assert first.post("/v1/templates", json=_document()).status_code == 201
        assert first.post("/v1/templates", json=_document()).status_code == 409
        # The rejected insert must not keep a write transaction open: a second
        # connection writes at once instead of waiting on the lock it never released.
        with TestClient(main.create_app(database)) as second:
            response = second.post("/v1/templates", json=_document("other-template"))

    assert response.status_code == 201


def test_create_reports_a_body_that_is_not_utf8_as_a_bad_request(client: TestClient) -> None:
    # API §5.2: a body that is not JSON is a `400`, and undecodable bytes never reach
    # the schema validator as a server error.
    response = client.post(
        "/v1/templates", content=b'{"id": "\xff"}', headers={"content-type": "application/json"}
    )

    assert response.status_code == 400
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"] == "https://openlabelserver.org/errors/bad-request"


def test_validate_accepts_a_document_that_matches_the_path_id(client: TestClient) -> None:
    # Nothing stores `minimal-valid`, so a 200 also shows the operation loads no template.
    response = client.post(VALIDATE, json=_render_document())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"valid": True}
    assert response.headers["X-API-Version"] == "1.0"
    _validator("ValidationSuccess").validate(response.json())


def test_validate_reports_schema_failures_as_validation_errors(client: TestClient) -> None:
    missing_page = _render_document()
    del missing_page["page"]
    zero_width = _render_document()
    zero_width["page"]["width"] = 0

    for document, (field, code) in (
        (missing_page, ("page", "required")),
        (zero_width, ("page.width", "exclusiveMinimum")),
    ):
        response = client.post(VALIDATE, json=document)

        assert response.status_code == 422
        assert response.headers["content-type"] == PROBLEM
        body = response.json()
        assert body["type"] == "https://openlabelserver.org/errors/validation-error"
        # API §5.3 publishes this title and a dotted path per failing field.
        assert body["title"] == "Validation Error"
        assert body["status"] == 422
        assert body["instance"] == VALIDATE
        entry = body["errors"][0]
        assert (entry["field"], entry["code"]) == (field, code)
        # API §5.3 makes `message` required; its type is the FieldError schema's business.
        assert entry["message"]
        _validator("ProblemDetails").validate(body)


def test_validate_rejects_non_finite_geometry_as_a_validation_error(
    client: TestClient,
) -> None:
    nested = _render_document()
    nested["layers"][0]["objects"][1]["width"] = float("inf")
    for document, field in (
        ({**_render_document(), "page": {"width": float("nan"), "height": 30.0}}, "page.width"),
        (nested, "layers[0].objects[1].width"),
    ):
        response = client.post(
            VALIDATE,
            content=json.dumps(document, allow_nan=True),
            headers={"content-type": "application/json"},
        )

        assert response.status_code == 422
        body = response.json()
        assert body["type"] == "https://openlabelserver.org/errors/validation-error"
        assert any(
            entry["field"] == field and entry["code"] == "CN-101"
            for entry in body["errors"]
        )
        _validator("ProblemDetails").validate(body)


def test_validate_rejects_a_document_whose_id_differs_from_the_path(client: TestClient) -> None:
    # RFC-0001: the path id is the identity the document is validated against.
    document = _render_document()
    document["id"] = "other-template"
    response = client.post(VALIDATE, json=document)

    assert response.status_code == 409
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/conflict"
    assert body["status"] == 409
    assert "other-template" in body["detail"] and "minimal-valid" in body["detail"]
    assert "errors" not in body
    _validator("ProblemDetails").validate(body)


def test_validate_reports_malformed_json_as_a_bad_request(client: TestClient) -> None:
    # API §5.2: malformed JSON is a `400`, distinct from a well-formed invalid document.
    response = client.post(
        VALIDATE, content=b"{not json", headers={"content-type": "application/json"}
    )

    assert response.status_code == 400
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/bad-request"
    assert body["status"] == 400


def test_an_unversioned_path_never_succeeds(client: TestClient) -> None:
    # AP-101: the version prefix is mandatory, so no unversioned path may answer.
    # `/health` is among them: the application serves the versioned route only, which
    # is why the app image's healthcheck probes `/v1/health`.
    for method in ("get", "post"):
        for path in ("/health", "/info", "/templates"):
            response = getattr(client, method)(path)
            assert response.status_code >= 400, f"{method.upper()} {path}"


def test_every_response_carries_the_api_version(client: TestClient) -> None:
    for method, path, expected in (
        ("GET", "/v1/info", 200),
        ("GET", "/v1/missing", 404),
        ("PUT", "/v1/info", 405),
    ):
        response = client.request(method, path)
        assert response.status_code == expected, f"{method} {path}"
        assert response.headers["X-API-Version"] == "1.0", f"{method} {path}"


def test_an_unknown_path_is_a_problem_document(client: TestClient) -> None:
    response = client.get("/v1/missing")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    # API §5.2 fixes the type for 404; §5.1 requires the status to repeat the HTTP status.
    assert body["type"] == "https://openlabelserver.org/errors/not-found"
    assert body["status"] == 404
    assert isinstance(body["title"], str) and body["title"]
    assert body["instance"] == "/v1/missing"
    _validator("ProblemDetails").validate(body)


def test_an_error_ignores_accept_json(client: TestClient) -> None:
    # AP-115: errors are `problem+json` even when the client accepts `application/json`.
    response = client.get("/v1/missing", headers={"Accept": "application/json"})

    assert response.headers["content-type"] == PROBLEM


def test_an_unsupported_method_keeps_its_status(client: TestClient) -> None:
    response = client.put("/v1/info")

    assert response.status_code == 405
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    # API §5.2 names no type for 405, so RFC 9457's `about:blank` applies.
    assert body["type"] == "about:blank"
    assert body["status"] == 405


def test_an_unexpected_failure_is_a_problem_document() -> None:
    app = main.create_app()

    @app.get("/v1/_failure")
    def fail() -> None:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/v1/_failure")

    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM
    assert response.headers["X-API-Version"] == "1.0"
    body = response.json()
    assert body["type"] == "https://openlabelserver.org/errors/internal-error"
    assert body["status"] == 500


# API §8.6: a PNG signature and header, so the upload path moves bytes nothing has to
# decode — the asset operations store and serve a file, they do not read it.
PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16


def _upload(
    client: TestClient,
    content: bytes = PNG_BYTES,
    filename: str = "artwork.png",
    media_type: str = "image/png",
    headers: dict[str, str] | None = None,
    **fields: str,
) -> Any:
    """POST one file part to the assets collection, with any optional fields and headers."""

    return client.post(
        "/v1/assets",
        files={"file": (filename, content, media_type)},
        data=fields,
        headers=headers,
    )


def test_upload_stores_the_file_and_answers_the_asset(client: TestClient) -> None:
    response = _upload(client, name="Label artwork")

    assert response.status_code == 201
    body = response.json()
    # API §8.6: the id is server-generated, opaque and prefixed with `ast_`.
    assert re.fullmatch(r"ast_[a-zA-Z0-9_-]+", body["id"])
    assert body["name"] == "Label artwork"
    assert body["content_type"] == "image/png"
    assert body["size_bytes"] == len(PNG_BYTES)
    assert body["sha256"] == hashlib.sha256(PNG_BYTES).hexdigest()
    # API §9.5's URI form, built from the route that serves the bytes and the host.
    assert body["url"] == f"http://testserver/v1/assets/{body['id']}/content"
    assert body["created_at"].endswith("Z")
    _validator("Asset").validate(body)


def test_download_serves_the_uploaded_bytes_unchanged(client: TestClient) -> None:
    created = _upload(client).json()

    content = client.get(f"/v1/assets/{created['id']}/content")

    # AR-105: the download is the file that was uploaded, byte for byte.
    assert content.status_code == 200
    assert content.content == PNG_BYTES
    assert content.headers["content-type"] == "image/png"
    # The display name defaults to the uploaded filename when the field is omitted.
    assert created["name"] == "artwork.png"
    assert client.get(f"/v1/assets/{created['id']}").json() == created


def test_the_content_type_field_overrides_the_file_part(client: TestClient) -> None:
    created = _upload(client, content_type="application/octet-stream").json()

    # API §8.6 publishes `content_type` as the hint, so it decides what is served.
    assert created["content_type"] == "application/octet-stream"
    content = client.get(f"/v1/assets/{created['id']}/content")
    assert content.headers["content-type"] == "application/octet-stream"
    assert content.content == PNG_BYTES


def test_upload_rejects_a_content_type_the_specification_does_not_allow(
    client: TestClient,
) -> None:
    # The file part's own media type is what the §8.6 allowlist refuses here.
    part = _upload(client, filename="notes.gif", media_type="image/gif")
    # An unallowed hint is not rescued by the part declaring an allowed type.
    hint = _upload(client, content_type="image/webp")

    assert (part.status_code, hint.status_code) == (422, 422)
    assert part.headers["content-type"] == PROBLEM
    assert part.json()["type"] == "https://openlabelserver.org/errors/validation-error"
    # §5.3's entry names the value that was refused, on the field that carried it.
    assert part.json()["errors"][0]["field"] == "file"
    assert '"image/gif"' in part.json()["detail"]
    assert hint.json()["errors"][0]["field"] == "content_type"
    assert '"image/webp"' in hint.json()["detail"]


def test_upload_requires_the_file_field(client: TestClient) -> None:
    response = client.post("/v1/assets", data={"name": "No file"})

    # API §8.6 makes `file` the REQUIRED request field, and §5.3 makes the answer one
    # problem document with a field-level entry rather than the parser's own body.
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    assert response.headers["X-API-Version"] == "1.0"
    assert response.json()["errors"][0]["field"] == "file"


def test_an_unknown_asset_is_not_found(client: TestClient) -> None:
    metadata = client.get("/v1/assets/ast_absent")
    content = client.get("/v1/assets/ast_absent/content")

    assert (metadata.status_code, content.status_code) == (404, 404)
    assert metadata.headers["content-type"] == PROBLEM
    assert content.json()["type"] == "https://openlabelserver.org/errors/not-found"


def test_each_upload_gets_its_own_opaque_id(client: TestClient) -> None:
    first = _upload(client).json()
    second = _upload(client).json()

    # The id names the upload, not the bytes: identical files are separate assets, and
    # neither id says anything about what it holds.
    assert first["id"] != second["id"]
    assert first["sha256"] == second["sha256"]


def test_the_collection_lists_assets_newest_first(client: TestClient) -> None:
    created = [
        _upload(client, content=f"asset-{number}".encode(), filename=f"{number}.png").json()
        for number in range(1, 4)
    ]

    response = client.get("/v1/assets")

    assert response.status_code == 200
    body = response.json()
    _validator("AssetList").validate(body)
    assert body["object"] == "list"
    assert body["pagination"] == {
        "page": 1,
        "page_size": 20,
        "total_items": 3,
        "total_pages": 1,
        "has_next": False,
        "has_previous": False,
    }
    # §6.1: a collection answers newest first, and the id breaks a created_at tie.
    listed = sorted(created, key=lambda asset: (asset["created_at"], asset["id"]), reverse=True)
    assert [asset["id"] for asset in body["data"]] == [asset["id"] for asset in listed]
    assert body["data"][0]["url"] == f"http://testserver/v1/assets/{listed[0]['id']}/content"


def test_the_collection_filters_by_content_type(client: TestClient) -> None:
    png = _upload(client, filename="artwork.png").json()
    svg = _upload(
        client, content=b"<svg/>", filename="logo.svg", media_type="image/svg+xml"
    ).json()
    _upload(client, content=b"blob", filename="data.bin", media_type="application/octet-stream")

    matched = client.get("/v1/assets?content_type=image/svg+xml").json()
    encoded = client.get("/v1/assets?content_type=image/svg%2Bxml").json()
    folded = client.get("/v1/assets?content_type=IMAGE/PNG").json()
    absent = client.get("/v1/assets?content_type=image/gif").json()

    assert [asset["id"] for asset in matched["data"]] == [svg["id"]]
    # `+` is a literal plus in the media type, whether or not the query encoded it.
    assert [asset["id"] for asset in encoded["data"]] == [svg["id"]]
    # A media type is case-insensitive, so the filter is compared folded.
    assert [asset["id"] for asset in folded["data"]] == [png["id"]]
    # A type nothing was uploaded as is an empty page, not an error.
    assert (absent["data"], absent["pagination"]["total_items"]) == ([], 0)


def test_the_collection_paginates_assets(client: TestClient) -> None:
    created = [
        _upload(client, content=f"page-{number}".encode()).json() for number in range(1, 4)
    ]

    first = client.get("/v1/assets?page=1&page_size=2")
    second = client.get("/v1/assets?page=2&page_size=2")

    first_body, second_body = first.json(), second.json()
    assert (len(first_body["data"]), len(second_body["data"])) == (2, 1)
    assert first_body["pagination"]["has_next"] is True
    assert second_body["pagination"]["has_previous"] is True
    # §6.3: the page links, as on the other collections.
    assert "link" in first.headers
    walked = [asset["id"] for asset in first_body["data"] + second_body["data"]]
    assert sorted(walked) == sorted(asset["id"] for asset in created)
    # §6.1's bounds are the §5.2 `400`, as on every other collection.
    assert client.get("/v1/assets?page=0").status_code == 400
    assert client.get("/v1/assets?page_size=101").status_code == 400


def test_the_page_links_keep_the_content_type_filter(client: TestClient) -> None:
    for number in range(1, 4):
        _upload(
            client,
            content=f"<svg id='{number}'/>".encode(),
            filename=f"{number}.svg",
            media_type="image/svg+xml",
        )
    _upload(client, filename="artwork.png")

    page = client.get("/v1/assets?page=1&page_size=2&content_type=image/svg%2Bxml")

    # §6.3: a link that dropped the filter would leave the collection it came from.
    assert "content_type=image%2Fsvg%2Bxml" in page.headers["link"]
    following = client.get("/v1/assets?page=2&page_size=2&content_type=image/svg%2Bxml")
    assert [asset["content_type"] for asset in following.json()["data"]] == ["image/svg+xml"]


def test_delete_removes_the_asset_and_its_content(client: TestClient) -> None:
    created = _upload(client).json()

    response = client.delete(f"/v1/assets/{created['id']}")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/v1/assets/{created['id']}").status_code == 404
    assert client.get(f"/v1/assets/{created['id']}/content").status_code == 404
    assert client.get("/v1/assets").json()["pagination"]["total_items"] == 0


def test_deleting_an_unknown_asset_is_not_found(client: TestClient) -> None:
    response = client.delete("/v1/assets/ast_absent")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"] == "https://openlabelserver.org/errors/not-found"


def test_a_repeated_key_replays_the_original_upload(client: TestClient) -> None:
    headers = {"Idempotency-Key": "retry-once"}

    first = _upload(client, headers=headers)
    repeated = _upload(client, headers=headers)

    # API §10 and RFC-0001: the same key and body replay the stored 201 and its resource.
    assert (first.status_code, repeated.status_code) == (201, 201)
    assert repeated.json() == first.json()
    assert client.get("/v1/assets").json()["pagination"]["total_items"] == 1


def test_a_key_reused_with_another_body_is_a_conflict(client: TestClient) -> None:
    headers = {"Idempotency-Key": "retry-changed"}
    assert _upload(client, headers=headers).status_code == 201

    # Other bytes, and the same bytes under another display name: both are a different
    # request body, which §10 refuses instead of storing a second asset.
    changed = _upload(client, content=PNG_BYTES + b"\x00", headers=headers)
    renamed = _upload(client, name="Another name", headers=headers)

    assert (changed.status_code, renamed.status_code) == (409, 409)
    assert changed.headers["content-type"] == PROBLEM
    assert changed.json()["type"] == "https://openlabelserver.org/errors/conflict"
    assert client.get("/v1/assets").json()["pagination"]["total_items"] == 1


def test_a_claim_lost_to_another_request_answers_that_request(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = {"Idempotency-Key": "raced"}
    first = _upload(client, headers=headers).json()

    # Hiding the record from the lookup leaves the claim after this upload to find it,
    # which is what a request that claimed the key mid-upload does.
    monkeypatch.setattr(storage.IdempotencyStore, "find", lambda self, key: None)
    raced = _upload(client, headers=headers)
    monkeypatch.undo()

    # The claim's record is the original, and the row this upload added was dropped.
    assert raced.status_code == 201
    assert raced.json() == first
    assert client.get("/v1/assets").json()["pagination"]["total_items"] == 1


def test_an_idempotency_key_expires_after_a_day(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = {"Idempotency-Key": "day-old"}
    monkeypatch.setattr(storage, "_now", lambda: "2020-01-01T00:00:00.000000Z")
    first = _upload(client, headers=headers)
    monkeypatch.undo()

    second = _upload(client, headers=headers)

    # §10 lets the key go after 24 hours, so this retry is a new upload, not a replay.
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["id"] != second.json()["id"]
    assert client.get("/v1/assets").json()["pagination"]["total_items"] == 2


def test_a_key_whose_asset_was_deleted_uploads_again(client: TestClient) -> None:
    headers = {"Idempotency-Key": "deleted"}
    first = _upload(client, headers=headers).json()
    assert client.delete(f"/v1/assets/{first['id']}").status_code == 204

    second = _upload(client, headers=headers)

    # The key named an asset that no longer exists, so it is released and re-uploaded
    # rather than replaying a download URL that answers 404.
    assert second.status_code == 201
    assert second.json()["id"] != first["id"]


def test_assets_survive_a_new_application_instance(tmp_path: Path) -> None:
    database = tmp_path / "assets.db"
    with TestClient(main.create_app(database)) as first:
        asset_id = _upload(first).json()["id"]

    with TestClient(main.create_app(database)) as second:
        content = second.get(f"/v1/assets/{asset_id}/content")

    assert content.status_code == 200
    assert content.content == PNG_BYTES


def test_uvicorn_serves_the_entrypoint_route() -> None:
    """Smoke: `uvicorn backend.main:app`, the command the container runs, answers /v1/info.

    The in-process client never imports the application as a module path or runs it
    under an ASGI server, so this starts the real entrypoint on a loopback port.
    """

    port = _free_port()
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--log-level",
        "warning",
    ]
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        status, headers, body = _get_when_ready(process, f"http://127.0.0.1:{port}/v1/info")
    finally:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)

    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert headers["X-API-Version"] == "1.0"
    assert body["api_version"] == "1.0"


def test_a_stored_template_names_an_uploaded_asset_by_its_api_uri(
    client: TestClient,
) -> None:
    logo = _upload(client).json()
    document = _document("portable-logo")
    document["assets"] = [
        {
            "id": "logo",
            "type": "png",
            "source": f"http://elsewhere.example:9999/v1/assets/{logo['id']}/content",
        }
    ]

    created = client.post("/v1/templates", json=document)
    stored = client.get("/v1/templates/portable-logo").json()["document"]["assets"][0]
    served = client.get(urlsplit(stored["source"]).path)

    # API §9.5: the stored template names the asset by the URI this host serves, not the
    # host the client uploaded through, and that URI answers the bytes that were uploaded.
    assert created.status_code == 201
    assert stored["source"] == logo["url"]
    assert (served.status_code, served.content) == (200, PNG_BYTES)


def test_the_other_spellings_of_an_uploaded_asset_name_the_same_uri(
    client: TestClient,
) -> None:
    image = _upload(client).json()
    font = _upload(
        client, content=b"\x00\x01\x00\x00", filename="acme.ttf", media_type="font/ttf"
    ).json()
    document = _document("portable-spellings")
    document["assets"] = [
        {"id": "path", "type": "png", "source": f"/v1/assets/{image['id']}/content"},
        {"id": "opaque", "type": "png", "source": image["id"]},
    ]
    document["fonts"] = [
        {
            "family": "Acme",
            "variants": [{"style": "normal", "weight": "normal", "source": font["id"]}],
        }
    ]

    assert client.post("/v1/templates", json=document).status_code == 201
    stored = client.get("/v1/templates/portable-spellings").json()["document"]

    # §9.5 fixes the stored form, not the spelling a client used to hand an upload back;
    # a font variant's `source` is the same reference in the same registry.
    assert [asset["source"] for asset in stored["assets"]] == [image["url"]] * 2
    assert stored["fonts"][0]["variants"][0]["source"] == font["url"]


def test_sources_that_name_no_upload_are_stored_as_sent(client: TestClient) -> None:
    document = _document("portable-others")
    document["assets"] = [
        {"id": "remote", "type": "svg", "source": "https://cdn.example.com/logo.svg"},
        {"id": "inline", "type": "png", "source": "data:image/png;base64,iVBORw0KGgo="},
        {"id": "local", "type": "png", "source": "assets/logo.png"},
        {"id": "gone", "type": "png", "source": "ast_never-uploaded"},
    ]

    assert client.post("/v1/templates", json=document).status_code == 201
    stored = client.get("/v1/templates/portable-others").json()["document"]

    # The other two §9.5 forms, a local path and an id nothing stored are the document's
    # own content: rewriting them would either change a reference the server does not own
    # or point at a URI that answers `404`.
    assert [asset["source"] for asset in stored["assets"]] == [
        asset["source"] for asset in document["assets"]
    ]


def test_replace_rewrites_too_and_a_stored_document_round_trips(
    client: TestClient,
) -> None:
    logo = _upload(client).json()
    document = _document("portable-replace")
    document["assets"] = [{"id": "logo", "type": "png", "source": logo["id"]}]
    assert client.post("/v1/templates", json=document).status_code == 201
    stored = client.get("/v1/templates/portable-replace").json()["document"]

    replaced = client.put("/v1/templates/portable-replace", json=stored)

    # A replace stores what a create stores, and a document read back and written again
    # is already in the published form, so its source does not move between writes.
    assert replaced.status_code == 200
    assert replaced.json()["document"]["assets"][0]["source"] == logo["url"]


def _declares(schema: dict[str, Any], location: str) -> bool:
    """Whether a domain schema declares `location`, dotted through nested objects."""

    for part in location.split("."):
        properties = schema.get("properties", {})
        if part not in properties:
            return False
        schema = properties[part]
    return True


def test_patch_fields_are_the_published_ones() -> None:
    """API §8.3 to §8.5: a PATCH merges its schema's fields where its document keeps them."""

    components = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))["components"]["schemas"]
    for table, fields in main.PATCH_FIELDS.items():
        published = components[PATCH_SCHEMAS[table]]["properties"]

        assert set(fields) == set(published), table
        domain = json.loads(DOMAIN_SCHEMAS[table].read_text(encoding="utf-8"))
        for location in fields.values():
            assert _declares(domain, location), (table, location)


def test_problem_types_are_the_published_ones() -> None:
    """API §5.2: the type the service returns is the one the specification names."""

    section = SPECIFICATION.read_text(encoding="utf-8").split("### 5.2 Standard Error Types")[1]
    published = {
        int(status): uri
        for status, uri in re.findall(r"^\| (\d{3}) \| `([^`]+)` \|", section, re.MULTILINE)
    }

    assert published, "the §5.2 table did not parse"
    assert problems.TYPE_URIS == published


def test_a_submitted_render_job_is_accepted_as_queued(client: TestClient) -> None:
    assert client.post("/v1/templates", json=_document()).status_code == 201

    response = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"})

    assert response.status_code == 202
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    # AR-109: the id is server-generated, opaque and prefixed with `rnd_`.
    assert re.fullmatch(r"rnd_[a-zA-Z0-9_-]+", body["id"])
    assert (body["object"], body["status"]) == ("render_job", "queued")
    assert body["template_id"] == "minimal-valid"
    # The published defaults are what the job was accepted with.
    assert body["output"] == {"format": "pdf", "dpi": 300}
    assert body["progress"] == 0
    assert body["created_at"].endswith("Z")
    # A job that has not run has no completion time and no failure to report.
    assert "completed_at" not in body and "error" not in body
    _validator("RenderJob").validate(body)

    # API §8.7: the status read answers the same job, and the collection counts it.
    read = client.get(f"/v1/render-jobs/{body['id']}")
    assert read.status_code == 200
    assert read.json() == body
    listing = client.get("/v1/render-jobs").json()
    assert listing["pagination"]["total_items"] == 1
    assert [job["id"] for job in listing["data"]] == [body["id"]]
    _validator("RenderJobList").validate(listing)


def test_a_render_job_takes_exactly_one_of_template_and_document(
    client: TestClient,
) -> None:
    neither = client.post("/v1/render-jobs", json={})
    both = client.post(
        "/v1/render-jobs", json={"template_id": "minimal-valid", "document": _document()}
    )

    # AR-107 and §5.4: the rule is a stable business code, not only a schema failure.
    for response in (neither, both):
        assert response.status_code == 422
        assert response.headers["content-type"] == PROBLEM
        entry = response.json()["errors"][0]
        assert (entry["field"], entry["code"]) == ("template_id", "missing-template-or-document")
    # Either input alone is accepted, and the refusals stored nothing.
    assert client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).status_code == 202
    assert client.post("/v1/render-jobs", json={"document": _document()}).status_code == 202
    assert client.get("/v1/render-jobs").json()["pagination"]["total_items"] == 2


def test_a_render_job_rejects_output_options_the_schema_does_not_publish(
    client: TestClient,
) -> None:
    unsupported = client.post(
        "/v1/render-jobs", json={"template_id": "minimal-valid", "output": {"format": "svg"}}
    )

    # AR-108: `OutputOptions` publishes `pdf` and `postscript` and nothing else.
    assert unsupported.status_code == 422
    assert unsupported.headers["content-type"] == PROBLEM
    assert unsupported.json()["errors"][0]["field"] == "output.format"
    # The same schema bounds the resolution.
    for dpi in (71, 2401, "300"):
        response = client.post(
            "/v1/render-jobs", json={"template_id": "minimal-valid", "output": {"dpi": dpi}}
        )
        assert response.status_code == 422, dpi
        assert response.json()["errors"][0]["field"] == "output.dpi", dpi
    postscript = client.post(
        "/v1/render-jobs",
        json={"template_id": "minimal-valid", "output": {"format": "postscript", "dpi": 1200}},
    )
    assert postscript.status_code == 202
    assert postscript.json()["output"] == {"format": "postscript", "dpi": 1200}


def test_a_render_job_naming_an_unstored_stock_is_rejected(client: TestClient) -> None:
    absent = client.post(
        "/v1/render-jobs", json={"template_id": "minimal-valid", "stock_id": "absent-stock"}
    )

    # §5.4: a job's stock has to be one the catalog holds, and the code says so.
    assert absent.status_code == 422
    entry = absent.json()["errors"][0]
    assert (entry["field"], entry["code"]) == ("stock_id", "stock-not-found")
    assert client.post("/v1/stocks", json=_stock_document()).status_code == 201
    accepted = client.post(
        "/v1/render-jobs", json={"template_id": "minimal-valid", "stock_id": "generic-3x7"}
    )
    assert accepted.status_code == 202
    assert accepted.json()["stock_id"] == "generic-3x7"


def test_reading_an_unknown_render_job_is_a_not_found(client: TestClient) -> None:
    response = client.get("/v1/render-jobs/rnd_absent")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["instance"] == "/v1/render-jobs/rnd_absent"


def test_a_repeated_render_job_submission_answers_the_job_it_accepted(
    client: TestClient,
) -> None:
    headers = {"Idempotency-Key": "render-replay"}
    body = {"template_id": "minimal-valid"}
    first = client.post("/v1/render-jobs", json=body, headers=headers)
    repeated = client.post("/v1/render-jobs", json=body, headers=headers)
    changed = client.post(
        "/v1/render-jobs", json={"template_id": "another-template"}, headers=headers
    )
    unkeyed = client.post("/v1/render-jobs", json=body)
    listing = client.get("/v1/render-jobs").json()

    # API §10: the key answers the job it already accepted, and a changed body is 409.
    assert first.status_code == 202
    assert repeated.status_code == 202
    assert repeated.json() == first.json()
    assert changed.status_code == 409
    assert changed.headers["content-type"] == PROBLEM
    # AQ-104: without the key the same body is a second job, so replay is key-driven.
    assert unkeyed.status_code == 202
    assert unkeyed.json()["id"] != first.json()["id"]
    assert listing["pagination"]["total_items"] == 2


def test_a_render_job_moves_only_along_the_statuses_the_section_publishes() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        job = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).json()
        jobs = app.state.jobs

        # AR-110 and §8.7: a queued job reaches `processing` before it can finish, and a
        # terminal status is where the lifecycle stops.
        with pytest.raises(ValueError):
            jobs.transition(job["id"], "completed")
        processing = jobs.transition(job["id"], "processing", progress=40)
        assert processing is not None
        assert (processing.status, processing.progress) == ("processing", 40)
        completed = jobs.transition(job["id"], "completed")
        assert completed is not None
        assert (completed.status, completed.progress) == ("completed", 100)
        assert completed.completed_at is not None
        with pytest.raises(ValueError):
            jobs.transition(job["id"], "processing")
        # A transition of a job nothing stored is no transition at all.
        assert jobs.transition("rnd_absent", "processing") is None

        read = client.get(f"/v1/render-jobs/{job['id']}").json()
        assert (read["status"], read["progress"]) == ("completed", 100)
        assert read["completed_at"] == completed.completed_at
        assert read["updated_at"] == completed.updated_at
        _validator("RenderJob").validate(read)


def test_a_failed_render_job_exposes_the_error_the_resource_carries() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        job = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).json()
        # A `JobError` is the executor's report; nothing in this service writes one yet.
        failure = {
            "type": "about:blank",
            "message": "The effective RenderSpec could not be rendered.",
            "detail": 'the object "recipient" leaves its label',
        }
        app.state.jobs.transition(job["id"], "processing")
        failed = app.state.jobs.transition(job["id"], "failed", error=failure)
        assert failed is not None and failed.error == failure

        read = client.get(f"/v1/render-jobs/{job['id']}").json()
        # API §5.5: the failure is on the resource, not only in a log line.
        assert read["status"] == "failed"
        assert read["error"] == failure
        assert read["completed_at"].endswith("Z")
        _validator("RenderJob").validate(read)


def test_render_jobs_are_listed_newest_first_and_filtered_by_status() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        first = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).json()
        second = client.post("/v1/render-jobs", json={"document": _document()}).json()
        app.state.jobs.transition(first["id"], "cancelled")

        listing = client.get("/v1/render-jobs").json()
        assert [job["id"] for job in listing["data"]] == [second["id"], first["id"]]
        queued = client.get("/v1/render-jobs?status=queued").json()
        assert [job["id"] for job in queued["data"]] == [second["id"]]
        cancelled = client.get("/v1/render-jobs?status=cancelled").json()
        assert [job["id"] for job in cancelled["data"]] == [first["id"]]
        assert cancelled["pagination"]["total_items"] == 1
        # §8.7 names five statuses for a render job; `rendering` is a print job's.
        assert client.get("/v1/render-jobs?status=rendering").status_code == 400
        _validator("RenderJobList").validate(listing)


def test_a_pending_render_job_is_cancelled(client: TestClient) -> None:
    job = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).json()

    response = client.delete(f"/v1/render-jobs/{job['id']}")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    # API §8.7: cancellation answers the job, holding the section's terminal status.
    assert (body["id"], body["status"]) == (job["id"], "cancelled")
    assert body["completed_at"].endswith("Z")
    # The submission is still what the job was accepted with.
    assert (body["template_id"], body["progress"]) == ("minimal-valid", job["progress"])
    _validator("RenderJob").validate(body)

    assert client.get(f"/v1/render-jobs/{job['id']}").json() == body


def test_a_render_job_is_cancelled_from_every_status_before_a_result() -> None:
    # §8.7's lifecycle reaches `cancelled` from `queued` and `processing`.
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        for reached in ((), ("processing",)):
            job = client.post(
                "/v1/render-jobs", json={"template_id": "minimal-valid"}
            ).json()
            for status in reached:
                app.state.jobs.transition(job["id"], status)

            response = client.delete(f"/v1/render-jobs/{job['id']}")

            assert response.status_code == 200, reached
            assert response.json()["status"] == "cancelled", reached


def test_cancelling_a_finished_render_job_is_a_conflict() -> None:
    # AR-111 leaves the answer for an already-cancelled or completed job to the
    # implementation as long as it is not a `5xx`; OpenAPI publishes the `409`.
    paths = {
        "completed": ("processing", "completed"),
        "failed": ("processing", "failed"),
        "cancelled": ("cancelled",),
    }
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        for finished, reached in paths.items():
            job = client.post(
                "/v1/render-jobs", json={"template_id": "minimal-valid"}
            ).json()
            for status in reached:
                app.state.jobs.transition(job["id"], status)

            response = client.delete(f"/v1/render-jobs/{job['id']}")

            assert response.status_code == 409, finished
            assert response.headers["content-type"] == PROBLEM, finished
            assert response.json()["type"] == "https://openlabelserver.org/errors/conflict"
            # The refusal leaves the job in the status it finished in.
            assert client.get(f"/v1/render-jobs/{job['id']}").json()["status"] == finished


def test_cancelling_an_unknown_render_job_is_a_not_found(client: TestClient) -> None:
    response = client.delete("/v1/render-jobs/rnd_absent")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["instance"] == "/v1/render-jobs/rnd_absent"


@pytest.mark.parametrize(
    ("output_format", "media_type", "rendered"),
    [
        ("pdf", "application/pdf", b"%PDF-1.4\n% the renderer's bytes\n"),
        ("postscript", "application/postscript", b"%!PS-Adobe-3.0\n%%EOF\n"),
    ],
)
def test_a_completed_render_job_serves_the_file_it_rendered(
    output_format: str, media_type: str, rendered: bytes
) -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        job = client.post(
            "/v1/render-jobs",
            json={"template_id": "minimal-valid", "output": {"format": output_format}},
        ).json()
        # Nothing renders a job yet, so the executor's write is the store's transition.
        app.state.jobs.transition(job["id"], "processing")
        app.state.jobs.transition(job["id"], "completed", output=rendered)

        response = client.get(f"/v1/render-jobs/{job['id']}/output")

        # API §8.7: the download is the job's own file, as its format's media type.
        assert response.status_code == 200
        assert response.headers["content-type"] == media_type
        assert response.content == rendered


def test_a_job_without_a_rendered_file_has_nothing_to_download() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # This test drives the lifecycle itself, so the queue does not render the job.
        app.state.render_queue.stop()
        job = client.post("/v1/render-jobs", json={"template_id": "minimal-valid"}).json()
        url = f"/v1/render-jobs/{job['id']}/output"

        queued = client.get(url)
        app.state.jobs.transition(job["id"], "processing")
        app.state.jobs.transition(job["id"], "completed")
        unrendered = client.get(url)

        # OpenAPI publishes the `409` for a job with no file, which is a job that has
        # not completed and also one that completed without storing its output.
        for status, response in (("queued", queued), ("completed", unrendered)):
            assert response.status_code == 409, status
            assert response.headers["content-type"] == PROBLEM, status
            assert response.json()["instance"] == url, status


def test_downloading_an_unknown_render_jobs_output_is_a_not_found(
    client: TestClient,
) -> None:
    response = client.get("/v1/render-jobs/rnd_absent/output")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["instance"] == "/v1/render-jobs/rnd_absent/output"


# API §4.6: a write needs the `admin` role, so every write operation can answer `403`.
WRITE_METHODS = ("post", "put", "patch", "delete")


def test_write_operations_publish_the_forbidden_response() -> None:
    """API §4.6: the contract publishes `403` wherever a write can be denied."""

    paths = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))["paths"]
    undocumented = []
    for path, item in paths.items():
        if path.startswith("/auth"):
            # API §8.2 states the key-management operations' own admin requirement.
            continue
        for method in WRITE_METHODS:
            operation = item.get(method)
            if operation is None:
                continue
            forbidden = operation.get("responses", {}).get("403", {})
            if forbidden.get("$ref") != "#/components/responses/Forbidden":
                undocumented.append(operation["operationId"])

    assert undocumented == []
