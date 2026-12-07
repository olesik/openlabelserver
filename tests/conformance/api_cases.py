"""Conformance checks that drive the REST API (`CP-API`).

The suite starts no server of its own: each check builds the FastAPI application
in-process and sends it ASGI requests, so the routes, middleware and error
handlers under test are the ones `backend/main.py` exposes.

`CP-API` is not claimed yet. `AP-101` to `AP-106` are the requirements that are
observable: the `/v1` prefix on the templates collection and the stateless validate
operation, the system endpoints, the validate operation's `422`, which gives
`AP-104` its second error case and `AP-106` the field-level entries it asks for,
and the `type` URI of each error the service emits, which is `AP-105` for the four
statuses the default configuration reaches. `AR-101`, `AR-102`, `AR-103`
and `AR-106` are observable now that the templates resource stores documents: every
template operation is exercised against the SQLite-backed catalog, a replace
through another path id is a `409`, a duplicate create is a `409`, and a document
that fails the schema is rejected with `422` and never stored. `AQ-101` is the
RFC-0001 case the stored resource made observable: validate answers the submitted
document without reading or writing the catalog, so a valid body creates nothing and
a mismatched id is a `409`. `AP-110` is the other requirement the store unlocked: with
127 templates stored, the collection's pagination arithmetic is observable at every
page boundary instead of only over an empty catalog. `AR-104` follows from the same
store holding stocks and calibration profiles: their id is `document.metadata.id`, so
the mismatch and duplicate fixtures the requirement names can answer `409`. `AR-105`
follows from stored assets: an upload answers a server-generated `ast_` id and the
content operation returns the bytes that were sent, so the round trip and the
content-type rejection the requirement names are both observable. `AR-107` to
`AR-110` follow from the render job resource §8.7 publishes: a submission takes exactly
one of `template_id` and `document`, its `output.format` is `pdf` or `postscript`, the
job id is an opaque `rnd_` string, and a queried job holds one of the section's five
statuses. `AJ-105`, `AJ-106` and `AJ-108` follow from the print job resource §8.8
publishes: an ambiguous calibration selection answers `422` with the published context
body and queues nothing, a `stock_id` no catalog holds is `stock-not-found`, and a job
the service accepts reports the profile it will print with. `AJ-101`, `AJ-102` and
`AJ-104` follow from the queue that executes a render job: a job naming a stock renders
the stock's page with the job's `data`, which is §9.2.2's order observed at the
artifact, a template's inline `stock` is replaced rather than merged, and an effective
document the schema rejects is refused before either pipeline executes it. `AR-111` follows from the
same resource: `DELETE` on a pending print job cancels it, and repeating the request
stays out of the `5xx` range. `AR-112` follows from the printers resource §8.9
publishes: a discovery fixture's queue is listed, retrieved by its id and answered
with its capabilities, and the calibration profile stored against the same queue names
the id the listing published. `AR-115` follows once a job holds a rendered file: a
completed job's download is the bytes it holds, under its format's media type, and a job
without one is served no file. `AJ-103` stays open: it
asks for a valid StockSpec that translates into an invalid RenderSpec, and the v1.0
section tables map the two schemas' geometry field for field, so no such fixture
exists — the code is reached by `tests/test_print_jobs.py` from a stock stored before
the resource validated its documents.
`AQ-102` follows
the same store once uploads honour `Idempotency-Key`: a repeated key replays the stored
`201` and a changed body under it is a `409`. `AJ-107` follows from the same store once
templates keep their asset references: an upload named on another host is stored as the
API asset URI the upload published, that URI serves the bytes, and a render job of a
template that draws the upload completes with the picture in its artifact, while the
external URL and base64 forms are stored as sent. `AP-108` and `AP-109` follow once `OPENLABEL_AUTH` configures
principals: the former requires the anonymous `401` with its challenge, the viewer's
read and the `403` its create earns, and the latter the Bearer-first rule.
`AR-113` and `AR-114` follow from the print job resource's own rules: a `printer_id`
discovery never reported is the `422` `printer-not-found` that queues nothing, and two
profiles tied at the same precedence make an unnamed submission the `422`
`ambiguous-calibration-profile` while the same body naming one of them is accepted with
it, so no selection ran beside the explicit id. `AP-107` collects one fixture per §5.4
business code — the two above, `missing-template-or-document` and `stock-not-found` from
the submission rules, and `stock-translation-failed` from a stock the catalog holds from
before its stored documents were validated, because the v1.0 section tables map
StockSpec and RenderSpec field for field and so no valid stock document translates into
invalid geometry (`AJ-103` stays open on exactly that). `AP-112` retrieves a resource of
every kind the §8 routes publish, and the §4.4 key, requiring `id`, `object` and
`created_at` on each and `updated_at` on the ones whose moment is known; `AP-115` asks
for two errors with `Accept: application/json` and requires `application/problem+json`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import zlib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import create_app  # noqa: E402
from printing import cups  # noqa: E402

MISSING_PATH = "/v1/no-such-resource"
VALIDATE_PATH = "/v1/templates/minimal-valid/validate"
COLLECTION_PATH = "/v1/templates"
VALID_RENDERSPEC = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
STOCK_COLLECTION = "/v1/stocks"
CALIBRATION_COLLECTION = "/v1/calibrations"
ASSET_COLLECTION = "/v1/assets"
JOB_COLLECTION = "/v1/render-jobs"
PRINT_JOB_COLLECTION = "/v1/print-jobs"
PRINTER_COLLECTION = "/v1/printers"
# API §8.7: the statuses a render job may hold, as the section publishes them.
JOB_STATUSES = ("queued", "processing", "completed", "failed", "cancelled")
# The published `ambiguous_calibration_error.json` example names this printer with these
# two profiles at precedence 3, so the print job cases reproduce it and compare whole.
PRINT_PRINTER = "warehouse-zebra"
AMBIGUOUS_PROFILES = ("warehouse-zebra-skew", "warehouse-zebra-offset")
AMBIGUOUS_EXAMPLE = ROOT / "specs" / "api" / "examples" / "ambiguous_calibration_error.json"
VALID_STOCKSPEC = (
    ROOT / "tests" / "conformance" / "fixtures" / "stockspec" / "valid" / "generic_3x7.json"
)
VALID_CALIBRATIONSPEC = (
    ROOT / "tests" / "conformance" / "fixtures" / "calibrationspec" / "valid" / "profile.json"
)

# API §4.1 leaves the credential configuration to the server; this is the shape
# `backend/auth.py` documents, so the authentication cases set it as an operator would.
AUTH_ENV = "OPENLABEL_AUTH"
AUTH_PRINCIPALS = {
    "principals": [
        {
            "id": "usr_admin",
            "username": "admin",
            "roles": ["admin"],
            "api_key": "ols_admin_key",
        },
        {
            "id": "usr_viewer",
            "username": "viewer",
            "roles": ["viewer"],
            "bearer_token": "viewer-token",
        },
    ]
}
VIEWER = {"Authorization": "Bearer viewer-token"}
ADMIN = {"X-API-Key": "ols_admin_key"}

# API Spec §5.2, restated rather than imported from `backend/problems.py`: importing
# the table the service builds its answers from would only prove it agrees with itself.
ERROR_TYPE_PREFIX = "https://openlabelserver.org/errors/"


def _template_document(template_id: str = "conformance-template", name: str | None = None) -> dict:
    """The published valid fixture under the identity the resource cases store."""

    document = json.loads(VALID_RENDERSPEC.read_text(encoding="utf-8"))
    document["id"] = template_id
    if name is not None:
        document["name"] = name
    return document


def _stock_document(stock_id: str = "conformance-stock") -> dict:
    """The published valid StockSpec fixture under the identity the resource cases store."""

    document = json.loads(VALID_STOCKSPEC.read_text(encoding="utf-8"))
    document["metadata"]["id"] = stock_id
    return document


def _calibration_document(calibration_id: str = "conformance-profile") -> dict:
    """The published valid CalibrationSpec fixture under the identity the cases store."""

    document = json.loads(VALID_CALIBRATIONSPEC.read_text(encoding="utf-8"))
    document["metadata"]["id"] = calibration_id
    return document


def _json_body(response) -> dict:
    """The parsed body of a JSON response, success or problem document, or `{}`."""

    content_type = response.headers.get("content-type", "")
    if not content_type.startswith(("application/json", "application/problem+json")):
        return {}
    return response.json()


def _error_code(response) -> str:
    """The `errors[0].code` of a problem document, or the empty string."""

    entries = _json_body(response).get("errors") or []
    return str(entries[0].get("code", "")) if entries else ""


def _is_timestamp(value: object) -> bool:
    """Whether `value` is one of the RFC 3339 instants the resources stamp (API §7.1)."""

    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _accepted_render_job(client: TestClient) -> dict:
    """Store the case's template and submit one render job of it, as it was accepted."""

    client.post(COLLECTION_PATH, json=_template_document("conformance-job"))
    return _json_body(client.post(JOB_COLLECTION, json={"template_id": "conformance-job"}))


def _print_client(printer_id: str = PRINT_PRINTER) -> TestClient:
    """An application whose `printers` table holds the printer discovery would report."""

    app = create_app()
    app.state.printers.insert(printer_id, "Zebra ZT410", "idle")
    return TestClient(app)


def _print_profile(profile_id: str) -> dict:
    """The valid profile as a printer-only one, matching at CalibrationSpec §8 level 3."""

    document = _calibration_document(profile_id)
    document["printer"]["identifier"] = PRINT_PRINTER
    document.pop("target", None)
    return document


def _print_job_body(**extra) -> dict:
    """A print job submission of the published valid document to the discovered printer."""

    return {
        "document": _template_document("conformance-print"),
        "printer_id": PRINT_PRINTER,
        **extra,
    }


def _ambiguous_print_setup(client: TestClient) -> None:
    """Store the two profiles that match the printer at the same level, unstamped."""

    for profile_id in AMBIGUOUS_PROFILES:
        client.post(CALIBRATION_COLLECTION, json=_print_profile(profile_id))


def resource_uris_are_versioned() -> tuple[bool, str]:
    """AP-101: every resource URI is under `/v1`.

    The requirement's published verification is this pair of requests: the templates
    collection answers under the prefix, and the same collection without it does not.
    The catalog is empty because nothing stores a template yet, so the case also
    requires the §6.2 list envelope — a `200` from a handler that answered nothing
    would not be the resource the specification names.
    """

    client = TestClient(create_app())
    versioned = client.get("/v1/templates")
    unversioned = client.get("/templates")
    content_type = versioned.headers.get("content-type", "")
    body = versioned.json() if content_type.startswith("application/json") else {}
    checks = {
        "GET /v1/templates answers 200": versioned.status_code == 200,
        "GET /v1/templates answers the list envelope": (
            body.get("object") == "list" and isinstance(body.get("data"), list)
        ),
        "an unversioned GET /templates is not a success response": not (
            200 <= unversioned.status_code < 300
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"/v1/templates answered {versioned.status_code} with a list envelope, and "
        f"/templates answered {unversioned.status_code}"
    )


def api_version_is_reported() -> tuple[bool, str]:
    """AP-102: responses carry `X-API-Version`, and `/v1/info` reports `api_version`."""

    client = TestClient(create_app())
    info = client.get("/v1/info")
    error = client.get(MISSING_PATH)
    body = info.json() if info.status_code == 200 else {}
    # API §3.1 fixes the version string; comparing it against the module constant
    # would only prove the constant agrees with itself.
    checks = {
        "GET /v1/info answers 200": info.status_code == 200,
        "the info resource reports api_version 1.0": body.get("api_version") == "1.0",
        "the success response carries X-API-Version": info.headers.get("x-api-version") == "1.0",
        "the error response carries X-API-Version": error.headers.get("x-api-version") == "1.0",
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"/v1/info reports api_version {body['api_version']}, and X-API-Version is "
        f"1.0 on a 200 and on a {error.status_code} response"
    )


def health_reports_ok() -> tuple[bool, str]:
    """AP-103: `GET /v1/health` answers 200 with a JSON body whose `status` is `ok`."""

    client = TestClient(create_app())
    response = client.get("/v1/health")
    content_type = response.headers.get("content-type", "")
    body = response.json() if content_type.startswith("application/json") else None
    checks = {
        "GET /v1/health answers 200": response.status_code == 200,
        "the body is JSON": isinstance(body, dict),
        "the body reports status ok": isinstance(body, dict) and body.get("status") == "ok",
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, f"/v1/health answered {response.status_code} {json.dumps(body, sort_keys=True)}"


def error_responses_are_problem_documents() -> tuple[bool, str]:
    """AP-104: `404` and `422` errors are `application/problem+json` naming their status."""

    invalid = json.loads(VALID_RENDERSPEC.read_text(encoding="utf-8"))
    # A schema-invalid RenderSpec is what makes the `422` half of AP-104 observable.
    del invalid["page"]

    client = TestClient(create_app())
    responses = {
        404: client.get(MISSING_PATH),
        422: client.post(VALIDATE_PATH, json=invalid),
    }
    checks: dict[str, bool] = {}
    for status, response in responses.items():
        content_type = response.headers.get("content-type", "")
        body = response.json() if content_type.startswith("application/problem+json") else {}
        checks[f"the {status} response answers {status}"] = response.status_code == status
        checks[f"the {status} response uses application/problem+json"] = (
            content_type == "application/problem+json"
        )
        checks[f"the {status} body carries a type"] = bool(body.get("type"))
        checks[f"the {status} body carries a title"] = bool(body.get("title"))
        checks[f"the {status} body repeats the HTTP status"] = body.get("status") == status
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a 404 and a 422 each answered application/problem+json with a type, a title "
        "and a status equal to the HTTP status"
    )


def validation_errors_carry_field_and_message() -> tuple[bool, str]:
    """AP-106: a `422` lists `errors`, and every entry carries `field` and `message`."""

    invalid = json.loads(VALID_RENDERSPEC.read_text(encoding="utf-8"))
    # A schema-invalid RenderSpec is what makes a `422` reachable in the first place.
    del invalid["page"]

    response = TestClient(create_app()).post(VALIDATE_PATH, json=invalid)
    content_type = response.headers.get("content-type", "")
    body = response.json() if content_type.startswith("application/problem+json") else {}
    entries = body.get("errors") if isinstance(body, dict) else None
    entries = entries if isinstance(entries, list) else []
    checks = {
        "the submission answers 422": response.status_code == 422,
        "the body carries a non-empty errors array": bool(entries),
        "every entry carries a field and a message": all(
            isinstance(entry, dict)
            and isinstance(entry.get("field"), str)
            and isinstance(entry.get("message"), str)
            for entry in entries
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    described = ", ".join(f"{entry['field']} ({entry['message']})" for entry in entries)
    return True, f"the 422 carried {len(entries)} error entry: {described}"


def error_types_name_their_condition() -> tuple[bool, str]:
    """AP-105: each error's `type` is the §5.2 URI for the status it answers.

    The requirement names six statuses, so all six are asked. `401` and `403` need
    the §4.2 credential layer, which `_authenticated_app` configures the way
    `AP-108` does: an anonymous read is refused, and a viewer may read but not write.
    """

    valid = json.loads(VALID_RENDERSPEC.read_text(encoding="utf-8"))
    invalid = json.loads(VALID_RENDERSPEC.read_text(encoding="utf-8"))
    del invalid["page"]

    client = TestClient(create_app())
    authenticated = TestClient(_authenticated_app())
    # API §5.2: one fixture per status the requirement names, with the type slug
    # §5.2 publishes for it.
    fixtures = {
        400: (client.post(VALIDATE_PATH, content=b"{"), "bad-request"),
        401: (authenticated.get(COLLECTION_PATH), "unauthorized"),
        403: (authenticated.post(COLLECTION_PATH, json=valid, headers=VIEWER), "forbidden"),
        404: (client.get(MISSING_PATH), "not-found"),
        409: (client.post("/v1/templates/another-template/validate", json=valid), "conflict"),
        422: (client.post(VALIDATE_PATH, json=invalid), "validation-error"),
    }
    checks: dict[str, bool] = {}
    for status, (response, slug) in fixtures.items():
        content_type = response.headers.get("content-type", "")
        body = response.json() if content_type.startswith("application/problem+json") else {}
        checks[f"the {status} fixture answers the §5.2 {slug} type"] = (
            response.status_code == status and body.get("type") == ERROR_TYPE_PREFIX + slug
        )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "400, 401, 403, 404, 409 and 422 each carried the §5.2 type URI for its status"
    )


def template_resource_supports_every_operation() -> tuple[bool, str]:
    """AR-101: list, create, retrieve, replace, patch, delete and validate are exposed."""

    client = TestClient(create_app())
    document = _template_document()
    path = f"{COLLECTION_PATH}/conformance-template"

    created = client.post(COLLECTION_PATH, json=document)
    retrieved = client.get(path)
    replaced = client.put(path, json=_template_document(name="Conformance Template v2"))
    patched = client.patch(path, json={"name": "Conformance Template v3"})
    listed = client.get(COLLECTION_PATH)
    deleted = client.delete(path)
    gone = client.get(path)
    validated = client.post(f"{path}/validate", json=document)

    listed_ids = [item.get("id") for item in _json_body(listed).get("data", [])]
    checks = {
        "POST /v1/templates answers 201": created.status_code == 201,
        "GET /v1/templates/{id} returns the created document": (
            retrieved.status_code == 200
            and _json_body(retrieved).get("document") == document
        ),
        "PUT /v1/templates/{id} returns the replaced document": (
            replaced.status_code == 200
            and _json_body(replaced).get("document", {}).get("name")
            == "Conformance Template v2"
        ),
        "PATCH /v1/templates/{id} returns the patched metadata": (
            patched.status_code == 200
            and _json_body(patched).get("document", {}).get("name")
            == "Conformance Template v3"
        ),
        "GET /v1/templates lists the stored template": listed_ids == ["conformance-template"],
        "DELETE /v1/templates/{id} answers 204": deleted.status_code == 204,
        "GET /v1/templates/{id} after the delete answers 404": gone.status_code == 404,
        "POST /v1/templates/{id}/validate answers 200": validated.status_code == 200,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "create, retrieve, replace, patch, list, delete and validate each answered the "
        "status and body the templates resource publishes"
    )


def replace_rejects_a_document_naming_another_id() -> tuple[bool, str]:
    """AR-102: a stored document cannot be written through another path id."""

    client = TestClient(create_app())
    stored = client.post(COLLECTION_PATH, json=_template_document("stored-template"))
    response = client.put(
        f"{COLLECTION_PATH}/other-template", json=_template_document("stored-template", "Renamed")
    )
    content_type = response.headers.get("content-type", "")
    body = response.json() if content_type.startswith("application/problem+json") else {}
    after = _json_body(client.get(f"{COLLECTION_PATH}/stored-template"))
    checks = {
        "the stored document is created": stored.status_code == 201,
        "the replace answers 409": response.status_code == 409,
        "the body is a problem document": content_type == "application/problem+json",
        "the type names the conflict": body.get("type") == ERROR_TYPE_PREFIX + "conflict",
        "the stored document keeps its own content": (
            after.get("document", {}).get("name") == stored.json()["document"]["name"]
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a document stored as stored-template answered 409 conflict when replaced through "
        "/v1/templates/other-template, and its stored content did not change"
    )


def create_rejects_a_duplicate_id() -> tuple[bool, str]:
    """AR-103: creating a template whose id already exists answers `409 Conflict`."""

    client = TestClient(create_app())
    first = client.post(COLLECTION_PATH, json=_template_document())
    duplicate = client.post(COLLECTION_PATH, json=_template_document(name="Second Name"))
    content_type = duplicate.headers.get("content-type", "")
    body = duplicate.json() if content_type.startswith("application/problem+json") else {}
    checks = {
        "the first create answers 201": first.status_code == 201,
        "the duplicate create answers 409": duplicate.status_code == 409,
        "the body is a problem document": content_type == "application/problem+json",
        "the type names the conflict": body.get("type") == ERROR_TYPE_PREFIX + "conflict",
        "the stored document is the first one": (
            _json_body(client.get(f"{COLLECTION_PATH}/conformance-template"))
            .get("document", {})
            .get("name")
            == first.json()["document"]["name"]
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, "a second create of conformance-template answered 409 conflict and changed nothing"


def invalid_documents_are_not_stored() -> tuple[bool, str]:
    """AR-106: a document that fails the schema answers `422` and is never persisted."""

    client = TestClient(create_app())
    invalid = _template_document()
    del invalid["page"]
    rejected = client.post(COLLECTION_PATH, json=invalid)
    missing = client.get(f"{COLLECTION_PATH}/conformance-template")
    stored = client.post(COLLECTION_PATH, json=_template_document())
    still_invalid = _template_document(name="Not Stored")
    del still_invalid["page"]
    rejected_replace = client.put(
        f"{COLLECTION_PATH}/conformance-template", json=still_invalid
    )
    after = _json_body(client.get(f"{COLLECTION_PATH}/conformance-template"))
    checks = {
        "the invalid create answers 422": rejected.status_code == 422,
        "the invalid document was not stored": missing.status_code == 404,
        "a valid document is stored afterwards": stored.status_code == 201,
        "the invalid replace answers 422": rejected_replace.status_code == 422,
        "the stored document keeps its content": (
            after.get("document", {}).get("name") == stored.json()["document"]["name"]
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a schema-invalid create answered 422 and left no template, and a schema-invalid "
        "replace answered 422 without changing the stored document"
    )


def stateless_validation_persists_nothing() -> tuple[bool, str]:
    """AQ-101: validate checks the submitted document, creates nothing and never 404s."""

    client = TestClient(create_app())
    document = _template_document()
    path = f"{COLLECTION_PATH}/{document['id']}/validate"

    validated = client.post(path, json=document)
    after = client.get(f"{COLLECTION_PATH}/{document['id']}")
    mismatch = client.post(f"{COLLECTION_PATH}/another-template/validate", json=document)
    mismatch_type = mismatch.headers.get("content-type", "")

    # A stored template at the path id must be neither read nor written: an invalid body
    # still fails, and a valid body leaves the stored document as it was.
    stored = client.post(COLLECTION_PATH, json=document)
    invalid = _template_document()
    del invalid["page"]
    rejected = client.post(path, json=invalid)
    client.post(path, json=_template_document(name="Not Stored Either"))
    after_revalidate = _json_body(client.get(f"{COLLECTION_PATH}/{document['id']}"))

    checks = {
        "a valid document answers 200": validated.status_code == 200,
        "the body is the published ValidationSuccess": _json_body(validated) == {"valid": True},
        "the validation created no template": after.status_code == 404,
        "a mismatched id answers 409": mismatch.status_code == 409,
        "the mismatch is a problem document": mismatch_type == "application/problem+json",
        "the mismatch names the conflict": (
            _json_body(mismatch).get("type") == ERROR_TYPE_PREFIX + "conflict"
        ),
        "the stored template is created": stored.status_code == 201,
        "an invalid body still fails against a stored id": rejected.status_code == 422,
        "the stored document is not overwritten": (
            after_revalidate.get("document", {}).get("name")
            == stored.json()["document"]["name"]
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "validate answered 200 for the document's own id and 409 conflict for another, "
        "created no template, and neither read nor overwrote one stored at the path id"
    )


def pagination_arithmetic_over_a_seeded_catalog() -> tuple[bool, str]:
    """AP-110: 127 stored templates page as the §6.2 envelope's arithmetic says.

    The requirement's published verification is the `page=3&page_size=50` request. The
    defaults and every page boundary are checked too, because `total_pages`, `has_next`
    and `has_previous` only say anything at the edges between pages.
    """

    client = TestClient(create_app())
    seeded = [
        client.post(COLLECTION_PATH, json=_template_document(f"seed-template-{number:03d}"))
        for number in range(1, 128)
    ]
    third = _json_body(client.get(f"{COLLECTION_PATH}?page=3&page_size=50"))
    default = _json_body(client.get(COLLECTION_PATH))
    last = _json_body(client.get(f"{COLLECTION_PATH}?page=7&page_size=20"))
    pages = [
        _json_body(client.get(f"{COLLECTION_PATH}?page={page}&page_size=20"))
        for page in range(1, 8)
    ]
    ids = [item["id"] for page in pages for item in page.get("data", [])]
    third_pagination = third.get("pagination", {})
    default_pagination = default.get("pagination", {})
    checks = {
        "seeding 127 templates answers 201 each time": all(
            response.status_code == 201 for response in seeded
        ),
        "page=3&page_size=50 answers the last 27 items": len(third.get("data", [])) == 27,
        "page=3&page_size=50 reports total_items 127": third_pagination.get("total_items") == 127,
        "page=3&page_size=50 reports total_pages 3": third_pagination.get("total_pages") == 3,
        "page=3&page_size=50 has no next page": third_pagination.get("has_next") is False,
        "page=3&page_size=50 has a previous page": third_pagination.get("has_previous") is True,
        "the defaults are page 1 and page_size 20": (
            default_pagination.get("page") == 1 and default_pagination.get("page_size") == 20
        ),
        "the default page holds 20 of 127 items over 7 pages": (
            default_pagination.get("total_items") == 127
            and default_pagination.get("total_pages") == 7
            and len(default.get("data", [])) == 20
        ),
        "the first page has no previous page": (
            default_pagination.get("has_previous") is False
            and default_pagination.get("has_next") is True
        ),
        "the last page holds the remaining 7 items": (
            len(last.get("data", [])) == 7
            and last.get("pagination", {}).get("has_next") is False
            and last.get("pagination", {}).get("has_previous") is True
        ),
        "every page reports its own neighbours": all(
            page["pagination"]["has_next"] == (number < 7)
            and page["pagination"]["has_previous"] == (number > 1)
            for number, page in enumerate(pages, start=1)
        ),
        "walking the pages yields every template exactly once": (
            len(ids) == 127 and len(set(ids)) == 127
        ),
        "a page and a page_size outside the bounds are rejected": (
            client.get(f"{COLLECTION_PATH}?page=0").status_code == 400
            and client.get(f"{COLLECTION_PATH}?page_size=101").status_code == 400
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "127 templates paged as 27 items on page 3 of 3 at page_size 50 and as 20, 20, ..., "
        "7 over seven default pages, every page reporting its neighbours and no id repeated"
    )


def _link_relations(header: str) -> dict[str, str]:
    """The `rel` targets of an RFC 8288 `Link` header, split the way API Â§6.3 shows."""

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


def pagination_links_name_the_first_and_next_pages() -> tuple[bool, str]:
    """AP-111: a paginated response carries RFC 8288 links for `next` and `first`."""

    client = TestClient(create_app())
    seeded = [
        client.post(COLLECTION_PATH, json=_template_document(f"linked-template-{number}"))
        for number in range(1, 6)
    ]
    middle = client.get(f"{COLLECTION_PATH}?page=2&page_size=2")
    links = _link_relations(middle.headers.get("link", ""))
    # A relation the header should carry but does not resolves to a page past the end, so
    # the target checks fail on the page number instead of raising a KeyError here.
    absent = f"{COLLECTION_PATH}?page=999"
    next_page = _json_body(client.get(links.get("next", absent)))
    first_page = _json_body(client.get(links.get("first", absent)))
    next_pagination = next_page.get("pagination", {})
    first_pagination = first_page.get("pagination", {})
    checks = {
        "seeding five templates answers 201 each time": all(
            response.status_code == 201 for response in seeded
        ),
        "the middle page answers 200": middle.status_code == 200,
        "the response carries a next relation": "next" in links,
        "the response carries a first relation": "first" in links,
        "the next relation resolves to page 3": next_pagination.get("page") == 3,
        "the next relation keeps the page size": next_pagination.get("page_size") == 2,
        "the next relation holds the remaining item": len(next_page.get("data", [])) == 1,
        "the first relation resolves to page 1": first_pagination.get("page") == 1,
        "the first relation holds a whole page": len(first_page.get("data", [])) == 2,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "page 2 of 3 linked <page=3>; rel=next and <page=1>; rel=first, and each target "
        "answered the page it named at the same page size"
    )


def stocks_and_calibrations_normalize_their_identity() -> tuple[bool, str]:
    """AR-104: the resource id is `document.metadata.id`, and a disagreement is a `409`.

    The requirement's published verification is the mismatch and duplicate pair, so the
    case runs both against both resources: a second create of a stored identity, and a
    replace whose path names another one.
    """

    client = TestClient(create_app())
    stock = _stock_document()
    profile = _calibration_document()
    created_stock = client.post(STOCK_COLLECTION, json=stock)
    created_profile = client.post(CALIBRATION_COLLECTION, json=profile)
    duplicate_stock = client.post(STOCK_COLLECTION, json=stock)
    duplicate_profile = client.post(CALIBRATION_COLLECTION, json=profile)
    # The path id names an identity the document does not carry.
    stock_mismatch = client.put(f"{STOCK_COLLECTION}/other-stock", json=stock)
    profile_mismatch = client.put(f"{CALIBRATION_COLLECTION}/other-profile", json=profile)
    stored_stock = _json_body(client.get(f"{STOCK_COLLECTION}/conformance-stock"))
    stored_profile = _json_body(client.get(f"{CALIBRATION_COLLECTION}/conformance-profile"))
    checks = {
        "creating a stock answers 201": created_stock.status_code == 201,
        "the stock id is its metadata id": (
            _json_body(created_stock).get("id") == "conformance-stock"
        ),
        "creating a calibration answers 201": created_profile.status_code == 201,
        "the calibration id is its metadata id": (
            _json_body(created_profile).get("id") == "conformance-profile"
        ),
        "a second stock of a stored identity is a 409": duplicate_stock.status_code == 409,
        "a second profile of a stored identity is a 409": (
            duplicate_profile.status_code == 409
        ),
        "a stock document naming another id is a 409": stock_mismatch.status_code == 409,
        "a profile document naming another id is a 409": profile_mismatch.status_code == 409,
        "the conflicts carry the Â§5.2 conflict type": (
            _json_body(duplicate_stock).get("type") == ERROR_TYPE_PREFIX + "conflict"
            and _json_body(stock_mismatch).get("type") == ERROR_TYPE_PREFIX + "conflict"
        ),
        "the stored stock is the one its metadata names": (
            stored_stock.get("document", {}).get("metadata", {}).get("id")
            == "conformance-stock"
        ),
        "the stored profile is the one its metadata names": (
            stored_profile.get("document", {}).get("metadata", {}).get("id")
            == "conformance-profile"
        ),
        "the refused requests left both documents unmodified": (
            stored_stock.get("document") == stock
            and stored_profile.get("document") == profile
        ),
        "an id neither catalog holds is a 404": (
            client.get(f"{STOCK_COLLECTION}/absent-stock").status_code == 404
            and client.get(f"{CALIBRATION_COLLECTION}/absent-profile").status_code == 404
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "both resources took their id from document.metadata.id, answered 409 for a "
        "duplicate create and for a replace naming another id, and left the stored "
        "documents unmodified"
    )


def assets_are_uploaded_and_served_byte_identically() -> tuple[bool, str]:
    """AR-105: a `multipart/form-data` upload with an opaque id and the same bytes back."""

    client = TestClient(create_app())
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16
    created = client.post(
        ASSET_COLLECTION, files={"file": ("conformance.png", png, "image/png")}
    )
    body = _json_body(created)
    # An id the upload did not produce resolves to a path nothing holds, so the byte
    # check fails on the download instead of raising here.
    asset_id = str(body.get("id", "ast_absent"))
    download = client.get(f"{ASSET_COLLECTION}/{asset_id}/content")
    rejected = client.post(
        ASSET_COLLECTION, files={"file": ("notes.gif", b"GIF89a", "image/gif")}
    )
    checks = {
        "uploading a PNG answers 201": created.status_code == 201,
        "the asset id is opaque and prefixed with ast_": re.fullmatch(
            r"ast_[a-zA-Z0-9_-]+", asset_id
        )
        is not None,
        "the asset reports the uploaded content type": (
            body.get("content_type") == "image/png"
        ),
        "the download answers 200": download.status_code == 200,
        "the download is the uploaded file byte for byte": download.content == png,
        "an unsupported content type is rejected": rejected.status_code == 422,
        "the rejection is a problem document": rejected.headers.get(
            "content-type", ""
        ).startswith("application/problem+json"),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a PNG upload answered 201 with a server-generated ast_ id and downloaded byte "
        "for byte, and an image/gif upload was rejected as a problem document"
    )



def idempotency_key_replays_the_original_upload() -> tuple[bool, str]:
    """AQ-102: a repeated key replays the stored `201`; a new body under it is a `409`."""

    client = TestClient(create_app())
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16
    headers = {"Idempotency-Key": "conformance-replay"}
    first = client.post(
        ASSET_COLLECTION, files={"file": ("conformance.png", png, "image/png")}, headers=headers
    )
    repeated = client.post(
        ASSET_COLLECTION, files={"file": ("conformance.png", png, "image/png")}, headers=headers
    )
    changed = client.post(
        ASSET_COLLECTION,
        files={"file": ("conformance.png", png + b"\x00", "image/png")},
        headers=headers,
    )
    listing = _json_body(client.get(ASSET_COLLECTION))
    # Section 18's negative control: without a key the same bytes are a second
    # asset, so replay is key-driven rather than content deduplication.
    unkeyed = client.post(
        ASSET_COLLECTION, files={"file": ("conformance.png", png, "image/png")}
    )
    original, replay = _json_body(first), _json_body(repeated)
    second = _json_body(unkeyed)
    checks = {
        "the first upload answers 201": first.status_code == 201,
        "the repeated key answers 201": repeated.status_code == 201,
        # RFC-0001: the replay is the stored response, not a synthetic one.
        "the replay is the original body": replay == original,
        "the replay names the original asset": replay.get("id") == original.get("id"),
        "the replay carries the original download url": (
            replay.get("url") == original.get("url")
        ),
        "the key stored one asset": listing.get("pagination", {}).get("total_items") == 1,
        "the unkeyed upload answers 201": unkeyed.status_code == 201,
        "the unkeyed upload is a second asset": second.get("id") != original.get("id"),
        "without a key the catalog holds two assets": (
            _json_body(client.get(ASSET_COLLECTION)).get("pagination", {}).get("total_items")
            == 2
        ),
        "another body under the key is a 409": changed.status_code == 409,
        "the conflict is a problem document": changed.headers.get(
            "content-type", ""
        ).startswith("application/problem+json"),
        "the conflict carries the Â§5.2 conflict type": (
            _json_body(changed).get("type") == ERROR_TYPE_PREFIX + "conflict"
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a repeated Idempotency-Key replayed the original 201 with the same ast_ id and "
        "url and left one asset, the same bytes without a key stored a second asset, "
        "and other bytes under that key answered 409 conflict"
    )


def idempotency_key_replays_the_accepted_job() -> tuple[bool, str]:
    """AQ-103: a repeated key replays the stored `202`; a new body under it is a `409`."""

    client = _print_client()
    client.post(COLLECTION_PATH, json=_template_document("conformance-replay"))
    outputs = {
        "render": (
            JOB_COLLECTION,
            "rnd_",
            {"template_id": "conformance-replay"},
            {"template_id": "conformance-replay", "output": {"format": "postscript"}},
        ),
        "print": (
            PRINT_JOB_COLLECTION,
            "prt_",
            {"template_id": "conformance-replay", "printer_id": PRINT_PRINTER},
            {"template_id": "conformance-replay", "printer_id": PRINT_PRINTER, "copies": 2},
        ),
    }
    checks = {}
    for kind, (collection, prefix, body, changed_body) in outputs.items():
        headers = {"Idempotency-Key": f"conformance-{kind}-job-replay"}
        first = client.post(collection, json=body, headers=headers)
        repeated = client.post(collection, json=body, headers=headers)
        keyed = _json_body(client.get(collection)).get("pagination", {}).get("total_items")
        # AQ-104: the same body without a key is a second job, so replay is key-driven.
        unkeyed = client.post(collection, json=body)
        changed = client.post(collection, json=changed_body, headers=headers)
        original, replay = _json_body(first), _json_body(repeated)
        checks[f"the {kind} submission answers 202"] = first.status_code == 202
        checks[f"the repeated {kind} key answers 202"] = repeated.status_code == 202
        checks[f"the {kind} replay is the original body"] = replay == original
        checks[f"the {kind} replay names the original job"] = (
            replay.get("id") == original.get("id")
            and str(replay.get("id")).startswith(prefix)
        )
        checks[f"the {kind} key stored one job"] = keyed == 1
        checks[f"an unkeyed repeat is a second {kind} job"] = (
            unkeyed.status_code == 202 and _json_body(unkeyed).get("id") != original.get("id")
        )
        checks[f"another body under the {kind} key is a 409"] = changed.status_code == 409
        checks[f"the {kind} conflict is a problem document"] = changed.headers.get(
            "content-type", ""
        ).startswith("application/problem+json")
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a repeated render and print key replayed the original 202 with the same id and "
        "left one job each, another body under either key answered 409 conflict, and the "
        "same body without a key stored a second job"
    )


def job_submission_without_a_key_stores_a_second_job() -> tuple[bool, str]:
    """AQ-104: the same submission without an `Idempotency-Key` is a second job.

    RFC-0001's negative control: replay is key-driven rather than deduplication that
    happens to look like it. Both job kinds are asked, because both honour the header.
    """

    client = _print_client()
    client.post(COLLECTION_PATH, json=_template_document("conformance-unkeyed"))
    submissions = {
        "render": (JOB_COLLECTION, {"template_id": "conformance-unkeyed"}),
        "print": (
            PRINT_JOB_COLLECTION,
            {"template_id": "conformance-unkeyed", "printer_id": PRINT_PRINTER},
        ),
    }
    checks = {}
    for kind, (collection, body) in submissions.items():
        first = client.post(collection, json=body)
        second = client.post(collection, json=body)
        listing = _json_body(client.get(collection)) or {}
        checks[f"both {kind} submissions answer 202"] = (
            first.status_code == 202 and second.status_code == 202
        )
        # No key was sent, so nothing may identify the two submissions.
        checks[f"the two {kind} jobs are told apart"] = (
            _json_body(first).get("id") != _json_body(second).get("id")
        )
        checks[f"both {kind} jobs are stored"] = (
            (listing.get("pagination") or {}).get("total_items") == 2
        )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a render and a print submission sent twice without a key stored two jobs "
        "each, with different ids"
    )


def asset_references_in_stored_templates_use_the_published_forms() -> tuple[bool, str]:
    """AJ-107: an uploaded asset is stored as its API URI, and rendering it draws it.

    The requirement has two halves. Storage is the first: all three documented
    reference forms survive a store, and the upload's URI is rewritten to the one this
    host serves. The second is a render of a template naming that URI, which must
    succeed with the picture in its artifact while the URI serves the bytes that were
    uploaded. The upload is the published 2 x 2 indexed PNG the golden raster document
    uses, so an artifact carrying a 2 x 2 image XObject can only have decoded the
    picture the template names.
    """

    client = TestClient(create_app())
    assets = ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "assets"
    png = (assets / "palette.png").read_bytes()
    upload = _json_body(
        client.post(ASSET_COLLECTION, files={"file": ("logo.png", png, "image/png")})
    )
    asset_id = str(upload.get("id", "ast_absent"))
    published = str(upload.get("url", ""))
    document = _template_document("conformance-assets")
    document["assets"] = [
        {
            "id": "uploaded",
            "type": "png",
            "source": f"https://uploads.example/v1/assets/{asset_id}/content",
        },
        {"id": "remote", "type": "svg", "source": "https://cdn.example.com/mark.svg"},
        {"id": "inline", "type": "png", "source": "data:image/png;base64,iVBORw0KGgo="},
    ]
    created = client.post(COLLECTION_PATH, json=document)
    stored = _json_body(client.get(f"{COLLECTION_PATH}/conformance-assets"))
    sources = {
        str(asset.get("id")): asset.get("source")
        for asset in (stored.get("document") or {}).get("assets") or []
    }
    served = client.get(f"{ASSET_COLLECTION}/{asset_id}/content")
    checks = {
        "storing the template answers 201": created.status_code == 201,
        # The published URI is this asset's content route on the serving host.
        "the upload published a content URI": published.endswith(
            f"/v1/assets/{asset_id}/content"
        ),
        # Â§9.5's first form, with the host the client used replaced by the serving one.
        "the uploaded asset is stored as its API asset URI": (
            sources.get("uploaded") == published
        ),
        "the stored URI serves the uploaded bytes": (
            served.status_code == 200 and served.content == png
        ),
        "an external HTTPS URL is stored as sent": (
            sources.get("remote") == "https://cdn.example.com/mark.svg"
        ),
        "a base64 data URI is stored as sent": (
            sources.get("inline") == "data:image/png;base64,iVBORw0KGgo="
        ),
    }

    # The second half: a template that draws the upload. Its one asset is the API URI,
    # so a render that skipped the picture would carry no image XObject at all.
    drawn = _template_document("conformance-drawn-asset")
    drawn["assets"] = [
        {
            "id": "uploaded",
            "type": "png",
            "source": f"https://uploads.example/v1/assets/{asset_id}/content",
        }
    ]
    drawn["layers"][0]["objects"].append(
        {
            "id": "logo",
            "type": "image",
            "x": 40.0,
            "y": 10.0,
            "asset_id": "uploaded",
            "width": 6.0,
            "height": 6.0,
        }
    )
    # Compression off keeps the content stream readable, so the paint operator is
    # evidence rather than something inferred from the XObject's presence.
    drawn["output"] = {"format": "pdf", "compress": False}
    drawn_stored = client.post(COLLECTION_PATH, json=drawn)
    job = _json_body(
        client.post(JOB_COLLECTION, json={"template_id": "conformance-drawn-asset"})
    )
    # §8.7 publishes no operation that starts a job, so the application's queue is
    # driven here rather than left to the thread a served deployment starts.
    client.app.state.render_queue.run_once()
    finished = _json_body(client.get(f"{JOB_COLLECTION}/{job.get('id')}"))
    output = client.get(f"{JOB_COLLECTION}/{job.get('id')}/output")
    artifact = output.content
    checks.update(
        {
            "storing the drawn template answers 201": drawn_stored.status_code == 201,
            "the render job completed": finished.get("status") == "completed",
            "the artifact is a PDF": (
                output.status_code == 200 and artifact.startswith(b"%PDF-")
            ),
            # The uploaded fixture is 2 x 2, so this XObject is the picture the
            # template's API asset URI names, decoded and drawn.
            "the artifact carries the uploaded picture": (
                b"/Width 2 /Height 2" in artifact
            ),
            "the artifact paints it": b" Do" in artifact,
        }
    )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a template stored with an upload named on another host kept the API asset URI "
        "the upload published, that URI served the uploaded bytes, and an external URL "
        "and a data URI were stored as sent; a render job of a template drawing that "
        "upload completed with the 2 x 2 picture embedded and painted in its artifact"
    )


def _authenticated_app():
    """An application configured with the §4.2 credentials above.

    The environment is left as it was found, so a check does not change the
    configuration another case builds its application under.
    """

    previous = os.environ.get(AUTH_ENV)
    os.environ[AUTH_ENV] = json.dumps(AUTH_PRINCIPALS)
    try:
        return create_app()
    finally:
        if previous is None:
            os.environ.pop(AUTH_ENV, None)
        else:
            os.environ[AUTH_ENV] = previous


def credentials_are_required_and_roles_are_enforced() -> tuple[bool, str]:
    """AP-108: missing credentials answer `401` with the §4.7 challenge, a viewer's write `403`."""

    client = TestClient(_authenticated_app())
    anonymous = client.get(COLLECTION_PATH)
    viewer_read = client.get(COLLECTION_PATH, headers=VIEWER)
    viewer_create = client.post(
        COLLECTION_PATH, json=_template_document("viewer-denied"), headers=VIEWER
    )
    stored = _json_body(client.get(COLLECTION_PATH, headers=ADMIN))
    admin_create = client.post(
        COLLECTION_PATH, json=_template_document("admin-allowed"), headers=ADMIN
    )
    anonymous_body = _json_body(anonymous)
    denied_body = _json_body(viewer_create)
    checks = {
        "an anonymous read answers 401": anonymous.status_code == 401,
        "the 401 is a problem document": anonymous.headers.get(
            "content-type", ""
        ).startswith("application/problem+json"),
        # API §4.7 publishes the challenge verbatim.
        "the 401 carries the §4.7 challenge": (
            anonymous.headers.get("www-authenticate") == 'Bearer realm="OpenLabelServer"'
        ),
        "the 401 carries the §5.2 unauthorized type": (
            anonymous_body.get("type") == ERROR_TYPE_PREFIX + "unauthorized"
        ),
        "a viewer may read": viewer_read.status_code == 200,
        "a viewer may not create": viewer_create.status_code == 403,
        "the 403 is a problem document": viewer_create.headers.get(
            "content-type", ""
        ).startswith("application/problem+json"),
        "the 403 carries the §5.2 forbidden type": (
            denied_body.get("type") == ERROR_TYPE_PREFIX + "forbidden"
        ),
        "the denied create stored nothing": (
            stored.get("pagination", {}).get("total_items") == 0
        ),
        "an administrator may create": admin_create.status_code == 201,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "an anonymous read answered 401 with the §4.7 challenge and the §5.2 unauthorized "
        "type, a viewer read the collection but its create answered 403 with the forbidden "
        "type and stored nothing, and the administrator's create answered 201"
    )


def the_bearer_token_is_evaluated_before_the_api_key() -> tuple[bool, str]:
    """AP-109: a Bearer token decides the request, whatever `X-API-Key` carries."""

    client = TestClient(_authenticated_app())
    accepted = client.get(
        COLLECTION_PATH,
        headers={"Authorization": "Bearer viewer-token", "X-API-Key": "ols_absent"},
    )
    rejected = client.get(
        COLLECTION_PATH,
        headers={"Authorization": "Bearer absent-token", "X-API-Key": "ols_admin_key"},
    )
    checks = {
        "a valid Bearer token with an invalid API key succeeds": accepted.status_code == 200,
        "an invalid Bearer token with a valid API key answers 401": (
            rejected.status_code == 401
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a valid Bearer token was accepted beside an invalid API key, and an invalid Bearer "
        "token answered 401 beside the administrator's API key"
    )


def render_job_submission_accepts_exactly_one_input() -> tuple[bool, str]:
    """AR-107: neither or both of `template_id` and `document` is a Â§5.4 `422`."""

    client = TestClient(create_app())
    job = _accepted_render_job(client)
    neither = client.post(JOB_COLLECTION, json={})
    both = client.post(
        JOB_COLLECTION,
        json={
            "template_id": "conformance-job",
            "document": _template_document("conformance-inline"),
        },
    )
    listing = _json_body(client.get(JOB_COLLECTION))
    checks = {
        "a submission naming a template is accepted": bool(job.get("id")),
        "neither input answers 422": neither.status_code == 422,
        "both inputs answer 422": both.status_code == 422,
        "each rejection carries the missing-template-or-document code": (
            _error_code(neither) == "missing-template-or-document"
            and _error_code(both) == "missing-template-or-document"
        ),
        # Â§8.7 accepts exactly one input, so the other spelling is still a submission.
        "a submission naming an inline document is accepted": (
            client.post(
                JOB_COLLECTION, json={"document": _template_document("conformance-inline")}
            ).status_code
            == 202
        ),
        "the refusals created no job": (
            _json_body(client.get(JOB_COLLECTION)).get("pagination", {}).get("total_items")
            == listing.get("pagination", {}).get("total_items", 0) + 1
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a submission with neither input and one with both answered 422 with the "
        "missing-template-or-document code, while either input alone was accepted"
    )


def render_job_output_format_is_pdf_or_postscript() -> tuple[bool, str]:
    """AR-108: `output.format` takes the two published formats and refuses the rest."""

    client = TestClient(create_app())
    _accepted_render_job(client)
    unsupported = client.post(
        JOB_COLLECTION,
        json={"template_id": "conformance-job", "output": {"format": "svg"}},
    )
    postscript = _json_body(
        client.post(
            JOB_COLLECTION,
            json={"template_id": "conformance-job", "output": {"format": "postscript"}},
        )
    )
    entry = (_json_body(unsupported).get("errors") or [{}])[0]
    read = _json_body(client.get(f"{JOB_COLLECTION}/{postscript.get('id', 'rnd_absent')}"))
    checks = {
        "an svg format answers 422": unsupported.status_code == 422,
        "the rejection names the output.format field": entry.get("field") == "output.format",
        "postscript is accepted": postscript.get("output", {}).get("format") == "postscript",
        # The accepted job reports what it was accepted with, not only what it received.
        "the queried job keeps the format it asked for": (
            read.get("output", {}).get("format") == "postscript"
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "an output format of `svg` answered 422 on the output.format field, while "
        "`postscript` was accepted and reported by the queried job"
    )


def render_job_ids_are_opaque_and_prefixed() -> tuple[bool, str]:
    """AR-109: a render job's identifier is `rnd_`-prefixed and opaque."""

    client = TestClient(create_app())
    job = _accepted_render_job(client)
    job_id = str(job.get("id", "rnd_absent"))
    read = client.get(f"{JOB_COLLECTION}/{job_id}")
    unread = client.get(f"{JOB_COLLECTION}/rnd_absent")
    second = _accepted_render_job(client)
    checks = {
        "the id is prefixed with rnd_": job_id.startswith("rnd_"),
        "the id is opaque": re.fullmatch(r"rnd_[a-zA-Z0-9_-]+", job_id) is not None,
        # An id derived from the job's content would name the template it renders.
        "the id does not carry the template it renders": "conformance-job" not in job_id,
        "a second submission takes a different id": second.get("id") != job.get("id"),
        "the path id retrieves the job": (
            read.status_code == 200 and _json_body(read).get("id") == job_id
        ),
        "a job id nothing stored is a 404": unread.status_code == 404,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "two submissions answered distinct opaque rnd_ ids that carry nothing of the "
        "job, and the path id retrieved its own job"
    )


def render_job_status_uses_the_documented_values() -> tuple[bool, str]:
    """AR-110: a render job holds one of the five statuses Â§8.7 publishes for it."""

    client = TestClient(create_app())
    job = _accepted_render_job(client)
    job_id = str(job.get("id", "rnd_absent"))
    read = _json_body(client.get(f"{JOB_COLLECTION}/{job_id}"))
    filters = {
        status: client.get(f"{JOB_COLLECTION}?status={status}").status_code
        for status in JOB_STATUSES
    }
    checks = {
        "a submission is queued": job.get("status") == "queued",
        "the queried status is one the section publishes": read.get("status") in JOB_STATUSES,
        "the queried status is the one submitted": read.get("status") == job.get("status"),
        # The collection accepts every published status as a filter...
        "every documented status filters the collection": all(
            code == 200 for code in filters.values()
        ),
        # ...while a print job's own two statuses are not render job statuses.
        "a print job status is refused": (
            client.get(f"{JOB_COLLECTION}?status=rendering").status_code == 400
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a submitted job held and reported `queued`, every published status was "
        "accepted as a collection filter, and `rendering` was refused"
    )



def print_job_calibration_is_applied_and_ambiguity_rejected() -> tuple[bool, str]:
    """AJ-105: calibration is applied, and an ambiguous selection fails synchronously."""

    client = _print_client()
    _ambiguous_print_setup(client)
    before = _json_body(client.get(PRINT_JOB_COLLECTION)).get("pagination", {}).get(
        "total_items"
    )
    ambiguous = client.post(PRINT_JOB_COLLECTION, json=_print_job_body())
    after = _json_body(client.get(PRINT_JOB_COLLECTION)).get("pagination", {}).get(
        "total_items"
    )
    named = _json_body(
        client.post(
            PRINT_JOB_COLLECTION,
            json=_print_job_body(calibration_id="warehouse-zebra-skew"),
        )
    )
    checks = {
        "an ambiguous selection answers 422": ambiguous.status_code == 422,
        "the rejection carries ambiguous-calibration-profile": (
            _error_code(ambiguous) == "ambiguous-calibration-profile"
        ),
        # The rejection is the submission's answer, so nothing was queued for later.
        "the rejection created no job": after == before,
        "the job it accepts reports the profile it will print with": (
            named.get("calibration_id") == "warehouse-zebra-skew"
        ),
        "the accepted job is queued": named.get("status") == "queued",
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "an ambiguous selection answered 422 with ambiguous-calibration-profile and "
        "created no job, while the job naming one profile was accepted queued with it"
    )


def print_job_stock_must_be_one_the_catalog_holds() -> tuple[bool, str]:
    """AJ-106: a print job's `stock_id` that names no stored stock is a `422`."""

    client = _print_client()
    absent = client.post(PRINT_JOB_COLLECTION, json=_print_job_body(stock_id="absent-stock"))
    entry = (_json_body(absent).get("errors") or [{}])[0]
    client.post(STOCK_COLLECTION, json=_stock_document("conformance-print-stock"))
    accepted = _json_body(
        client.post(
            PRINT_JOB_COLLECTION,
            json=_print_job_body(stock_id="conformance-print-stock"),
        )
    )
    checks = {
        "an unknown stock answers 422": absent.status_code == 422,
        "the rejection names the stock_id field": entry.get("field") == "stock_id",
        "the rejection carries stock-not-found": entry.get("code") == "stock-not-found",
        # The same submission with a stored stock is accepted, so the stock was the rule.
        "the stored stock is accepted": accepted.get("stock_id") == "conformance-print-stock",
        "the accepted job has an id": str(accepted.get("id", "")).startswith("prt_"),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a print job naming an unstored stock answered 422 with stock-not-found on "
        "stock_id, and the same submission with a stored stock was accepted"
    )


def ambiguous_calibration_selection_answers_the_published_context() -> tuple[bool, str]:
    """AJ-108: the tie is answered as the published `ambiguous_calibration_error` body."""

    client = _print_client()
    _ambiguous_print_setup(client)
    response = client.post(PRINT_JOB_COLLECTION, json=_print_job_body())
    body = _json_body(response)
    example = json.loads(AMBIGUOUS_EXAMPLE.read_text(encoding="utf-8"))
    entry = (body.get("errors") or [{}])[0]
    context = entry.get("context") or {}
    profiles = context.get("profiles") or []
    checks = {
        "the selection input is the field named": entry.get("field") == "calibration_id",
        "the code is ambiguous-calibration-profile": (
            entry.get("code") == "ambiguous-calibration-profile"
        ),
        "the profiles are exactly the tied ids sorted": (
            profiles == sorted(AMBIGUOUS_PROFILES)
        ),
        "the profiles hold at least two distinct ids": (
            len(profiles) >= 2 and len(set(profiles)) == len(profiles)
        ),
        # Both profiles match on the printer alone, which is Section 8's level 3.
        "the precedence is the level they share": context.get("precedence") == 3,
        # The published example is the requirement's own verification fixture.
        "the body is the published example": body == example,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "the tie answered calibration_id with ambiguous-calibration-profile, the two "
        "sorted tied ids at precedence 3, and the body equalled the published example"
    )


def job_cancellation_stops_the_job() -> tuple[bool, str]:
    """AR-111: `DELETE` cancels a pending job, and repeating it is not a `5xx`."""

    client = _print_client()
    job = _json_body(client.post(PRINT_JOB_COLLECTION, json=_print_job_body()))
    cancelled = client.delete(f"{PRINT_JOB_COLLECTION}/{job.get('id')}")
    body = _json_body(cancelled)
    read = _json_body(client.get(f"{PRINT_JOB_COLLECTION}/{job.get('id')}"))
    again = client.delete(f"{PRINT_JOB_COLLECTION}/{job.get('id')}")
    # An executor is what finishes a job and none runs, so the store is driven to
    # `completed` here rather than through an operation the API does not publish.
    finished_job = _json_body(client.post(PRINT_JOB_COLLECTION, json=_print_job_body()))
    for status in ("rendering", "printing", "completed"):
        client.app.state.print_jobs.transition(finished_job.get("id"), status)
    finished = client.delete(f"{PRINT_JOB_COLLECTION}/{finished_job.get('id')}")
    # AR-111 names a job rather than one kind of it, so §8.7's render job is asked the
    # same way: a pending one cancels and a repeated request is not a `5xx`.
    render_job = _accepted_render_job(client)
    render_cancelled = client.delete(f"{JOB_COLLECTION}/{render_job.get('id')}")
    render_body = _json_body(render_cancelled)
    render_again = client.delete(f"{JOB_COLLECTION}/{render_job.get('id')}")
    checks = {
        "a pending job answers 200": cancelled.status_code == 200,
        "the job is cancelled": body.get("status") == "cancelled",
        "the read returns the cancelled job": read.get("status") == "cancelled",
        "a pending render job answers 200 as cancelled": (
            render_cancelled.status_code == 200 and render_body.get("status") == "cancelled"
        ),
        # AR-111: neither repeat may be a server error. The implementation is free to
        # choose its `4xx`, and answers the `409` the contract publishes.
        "repeating the request is not a server error": (
            again.status_code < 500 and render_again.status_code < 500
        ),
        "cancelling a completed job is not a server error": finished.status_code < 500,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a pending print job and a pending render job answered 200 as cancelled, the read "
        f"reported the print job, and repeating the requests ({again.status_code}, "
        f"{render_again.status_code}) or cancelling a completed job "
        f"({finished.status_code}) stayed out of the 5xx range"
    )


def render_job_output_is_served_once_the_job_completes() -> tuple[bool, str]:
    """AR-115: a completed job's file downloads; one without a file answers none."""

    client = TestClient(create_app())
    accepted = _accepted_render_job(client)
    pending = client.get(f"{JOB_COLLECTION}/{accepted.get('id')}/output")
    checks = {
        # AR-115 forbids a file here, and the contract publishes the `409` for it.
        "a job with no rendered file answers no file": pending.status_code == 409,
    }
    for output_format, media_type, content in (
        ("pdf", "application/pdf", b"%PDF-1.4\n% the renderer's bytes\n"),
        ("postscript", "application/postscript", b"%!PS-Adobe-3.0\n%%EOF\n"),
    ):
        job = _json_body(
            client.post(
                JOB_COLLECTION,
                json={"template_id": "conformance-job", "output": {"format": output_format}},
            )
        )
        # Nothing in this service executes a job, so the executor's write is the store's
        # transition, as the cancellation case drives the lifecycle for the same reason.
        client.app.state.jobs.transition(job.get("id"), "processing")
        client.app.state.jobs.transition(job.get("id"), "completed", output=content)
        served = client.get(f"{JOB_COLLECTION}/{job.get('id')}/output")
        checks[f"the {output_format} job is its own bytes as {media_type}"] = (
            served.status_code == 200
            and served.headers.get("content-type", "") == media_type
            and served.content == content
        )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"a job with no rendered file answered {pending.status_code} rather than a file, "
        "and completed pdf and postscript jobs answered the bytes they hold under "
        "application/pdf and application/postscript"
    )


def render_jobs_are_executed_and_failures_are_reported() -> tuple[bool, str]:
    """AR-116: the queue renders an accepted job, and a job it cannot render carries §5.5's error."""

    client = TestClient(create_app())
    client.post(COLLECTION_PATH, json=_template_document("conformance-execution"))
    job = _json_body(
        client.post(JOB_COLLECTION, json={"template_id": "conformance-execution"})
    )
    broken = _json_body(client.post(JOB_COLLECTION, json={"document": {"renderspec": "1.0"}}))
    # No route starts a job — §8.7 publishes none — so the application's queue is driven
    # here one job at a time rather than left to the thread it starts when it is served.
    for _ in range(2):
        client.app.state.render_queue.run_once()
    completed = _json_body(client.get(f"{JOB_COLLECTION}/{job.get('id')}"))
    failed = _json_body(client.get(f"{JOB_COLLECTION}/{broken.get('id')}"))
    error = failed.get("error") or {}
    download = client.get(f"{JOB_COLLECTION}/{job.get('id')}/output")
    refused = client.get(f"{JOB_COLLECTION}/{broken.get('id')}/output")
    checks = {
        "the queued job was rendered": completed.get("status") == "completed",
        "the completed job holds 100 percent": completed.get("progress") == 100,
        "its download is the rendered file": (
            download.status_code == 200 and download.content.startswith(b"%PDF-")
        ),
        "a job that cannot be rendered fails": failed.get("status") == "failed",
        # §5.5: the error is a member of the resource, with the `JobError` fields OpenAPI
        # requires, so a client reads a failure where it reads the status.
        "the failure carries a type": bool(error.get("type")),
        "the failure carries a message": bool(error.get("message")),
        "the failed job holds no file": refused.status_code == 409,
    }
    broken_checks = [name for name, passed in checks.items() if not passed]
    if broken_checks:
        return False, "failed: " + ", ".join(broken_checks)
    return True, (
        "a queued job was rendered and its download began with the PDF header, while a "
        "job whose document fails validation ended failed with a type and message on its "
        "resource and no file to serve"
    )


def _pdf_content_stream(pdf: bytes) -> bytes:
    """The first content stream of a rendered PDF, decompressed when it is deflated."""

    start = pdf.index(b"stream\n") + len(b"stream\n")
    end = pdf.index(b"\nendstream", start)
    body = pdf[start:end]
    return zlib.decompress(body) if b"/FlateDecode" in pdf[:start] else body


def _pdf_media_box(pdf: bytes) -> tuple[float, float] | None:
    """The page size a rendered PDF declares, in millimetres, from its `/MediaBox`."""

    match = re.search(rb"/MediaBox \[0 0 ([0-9.]+) ([0-9.]+)\]", pdf)
    if match is None:
        return None
    return float(match.group(1)) * 25.4 / 72.0, float(match.group(2)) * 25.4 / 72.0


def _pdf_page_count(pdf: bytes) -> int | None:
    """The page count a rendered PDF declares, or `None` when it carries none."""

    match = re.search(rb"/Count (\d+)", pdf)
    return None if match is None else int(match.group(1))


def _painted_text(pdf: bytes) -> int:
    """How many text objects the first page's content stream paints."""

    return _pdf_content_stream(pdf).count(b" Tj")


def stock_translation_builds_the_effective_document_before_rendering() -> tuple[bool, str]:
    """AJ-101: §9.2.2's order, observed at the artifact a render job produces.

    The fixture's template page differs from the stock page, so the artifact's page says
    which of the two the effective document carried, and the job's own `data` is what
    the painted records came from.
    """

    client = TestClient(create_app())
    template = _template_document("conformance-stock-page")
    stock = _stock_document("conformance-stock-page-stock")
    stored_template = client.post(COLLECTION_PATH, json=template)
    stored_stock = client.post(STOCK_COLLECTION, json=stock)
    data = [{}, {}, {}]
    accepted = client.post(
        JOB_COLLECTION,
        json={
            "template_id": template["id"],
            "stock_id": stock["metadata"]["id"],
            "data": data,
        },
    )
    job_id = str(_json_body(accepted).get("id", "rnd_absent"))
    # No route starts a job — §8.7 publishes none — so the queue is driven one job at a
    # time, as the execution case does.
    client.app.state.render_queue.run_once()
    stored = _json_body(client.get(f"{JOB_COLLECTION}/{job_id}"))
    download = client.get(f"{JOB_COLLECTION}/{job_id}/output")
    media = _pdf_media_box(download.content)
    template_page = (template["page"]["width"], template["page"]["height"])
    stock_page = (stock["page"]["width"], stock["page"]["height"])
    checks = {
        # Without a difference there is nothing for the artifact's page to report.
        "the template page differs from the stock page": template_page != stock_page,
        "the template and the stock are stored": (
            stored_template.status_code == 201 and stored_stock.status_code == 201
        ),
        "the job is accepted": accepted.status_code == 202,
        "the job renders": stored.get("status") == "completed",
        "the download is a PDF": (
            download.status_code == 200 and download.content.startswith(b"%PDF-")
        ),
        "the artifact page is the stock's page": (
            media is not None
            and abs(media[0] - stock_page[0]) <= 0.01
            and abs(media[1] - stock_page[1]) <= 0.01
        ),
        "the records painted are the job's data": _painted_text(download.content) == len(data),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"a {template_page[0]} x {template_page[1]} mm template rendered as the "
        f"{stock_page[0]} x {stock_page[1]} mm stock page with {len(data)} job records "
        "painted"
    )


def stock_id_discards_the_inline_stock_geometry() -> tuple[bool, str]:
    """AJ-102: a named stock replaces a template's inline `stock` rather than merging.

    The template carries a 2 x 2 inline grid on a 50 x 30 mm page, so five records would
    need two pages with it. The named stock is the 3 x 7 sheet: if it wins, all five
    records paint on one 210 x 297 mm page, and neither the inline page nor the inline
    grid survives the merge.
    """

    client = TestClient(create_app())
    template = _template_document("conformance-inline-stock")
    template["stock"] = {
        "width": 20.0,
        "height": 10.0,
        "rows": 2,
        "columns": 2,
        "margin_left": 5.0,
        "margin_top": 5.0,
        "horizontal_pitch": 20.0,
        "vertical_pitch": 12.0,
    }
    stock = _stock_document("conformance-inline-stock-stock")
    stored_template = client.post(COLLECTION_PATH, json=template)
    stored_stock = client.post(STOCK_COLLECTION, json=stock)
    data = [{}, {}, {}, {}, {}]
    accepted = client.post(
        JOB_COLLECTION,
        json={
            "template_id": template["id"],
            "stock_id": stock["metadata"]["id"],
            "data": data,
        },
    )
    job_id = str(_json_body(accepted).get("id", "rnd_absent"))
    client.app.state.render_queue.run_once()
    stored = _json_body(client.get(f"{JOB_COLLECTION}/{job_id}"))
    download = client.get(f"{JOB_COLLECTION}/{job_id}/output")
    media = _pdf_media_box(download.content)
    stock_page = (stock["page"]["width"], stock["page"]["height"])
    inline_frames = template["stock"]["rows"] * template["stock"]["columns"]
    checks = {
        "the template stores an inline stock": (
            stored_template.status_code == 201 and inline_frames == 4
        ),
        "the named stock is stored": stored_stock.status_code == 201,
        "more records than the inline grid holds": len(data) > inline_frames,
        "the job is accepted": accepted.status_code == 202,
        "the job renders": stored.get("status") == "completed",
        "the artifact page is the named stock's": (
            media is not None
            and abs(media[0] - stock_page[0]) <= 0.01
            and abs(media[1] - stock_page[1]) <= 0.01
        ),
        # The inline 2 x 2 grid could not have put five records on one page.
        "one page holds every record": _pdf_page_count(download.content) == 1,
        "the named stock's frames paint the records": (
            _painted_text(download.content) == len(data)
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a template with a 2 x 2 inline grid and a 50 x 30 mm page rendered the named "
        f"{stock_page[0]} x {stock_page[1]} mm stock's sheet, all {len(data)} records on "
        "one page"
    )


def effective_documents_are_validated_before_execution() -> tuple[bool, str]:
    """AJ-104: both pipelines refuse an effective RenderSpec the schema rejects.

    The print pipeline validates the effective document at submission, so nothing is
    queued; the render pipeline validates it in the renderer, so the job ends `failed`
    with no artifact rather than reaching the page.
    """

    invalid = {"renderspec": "1.0"}
    client = _print_client()
    refused = client.post(PRINT_JOB_COLLECTION, json=_print_job_body(document=invalid))
    entries = _json_body(refused).get("errors") or []
    print_jobs = _json_body(client.get(PRINT_JOB_COLLECTION)).get("pagination", {}).get(
        "total_items"
    )
    accepted = client.post(JOB_COLLECTION, json={"document": invalid})
    job_id = str(_json_body(accepted).get("id", "rnd_absent"))
    client.app.state.render_queue.run_once()
    failed = _json_body(client.get(f"{JOB_COLLECTION}/{job_id}"))
    error = failed.get("error") or {}
    download = client.get(f"{JOB_COLLECTION}/{job_id}/output")
    checks = {
        "the print pipeline answers 422": refused.status_code == 422,
        "the print rejection names a field and a message": bool(entries)
        and all(entry.get("field") and entry.get("message") for entry in entries),
        "the print pipeline stored no job": print_jobs == 0,
        "the render job is accepted": accepted.status_code == 202,
        "the render pipeline refuses the document": failed.get("status") == "failed",
        "the refusal is a validation error": (
            error.get("type") == ERROR_TYPE_PREFIX + "validation-error"
        ),
        "the failed render holds no file": download.status_code == 409,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a schema-invalid effective document answered 422 and queued no print job, and "
        "the render job holding it ended failed with the validation-error type and no file"
    )


class _DiscoveryFixture:
    """The CUPS client a discovery case answers with: its queues and what they publish.

    Discovery asks one listing and one capabilities question per queue, which is the
    two methods `printing.cups.CupsClient` answers over IPP, so a stub standing in for
    the scheduler needs nothing else.
    """

    def __init__(
        self, *queues: tuple[cups.DiscoveredPrinter, cups.PrinterCapabilities]
    ) -> None:
        self._queues = {
            printer.identifier: (printer, capabilities) for printer, capabilities in queues
        }

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        return tuple(printer for printer, _ in self._queues.values())

    def get_capabilities(self, identifier: str) -> cups.PrinterCapabilities | None:
        answered = self._queues.get(identifier)
        return None if answered is None else answered[1]


def _discovery_fixture(identifier: str = PRINT_PRINTER) -> _DiscoveryFixture:
    """The requirement's discovery fixture: one well-known queue and its capabilities."""

    return _DiscoveryFixture(
        (
            cups.DiscoveredPrinter(
                identifier=identifier,
                name="Warehouse Zebra",
                connection="cups",
                state="idle",
                make_and_model="Zebra ZT410",
                is_accepting_jobs=True,
            ),
            cups.PrinterCapabilities(
                printer_id=identifier,
                media_sizes=(
                    cups.media_size("iso_a4_210x297mm"),
                    cups.media_size("na_letter_8.5x11in"),
                ),
                resolutions=(300, 600),
                color_supported=True,
                duplex_supported=False,
            ),
        )
    )


def printers_are_discovered_listed_and_retrievable_with_capabilities() -> tuple[bool, str]:
    """AR-112: printers are listed, discoverable and retrievable, and their ids agree.

    The requirement's published verification is a discovery fixture with the identifier
    equality asserted, so a calibration profile naming the queue is stored before the
    discovery pass runs: the printer the profile speaks about and the printer discovery
    records have to be one identifier, not two spellings of one queue.
    """

    app = create_app()
    app.state.cups = _discovery_fixture()
    client = TestClient(app)
    profile = client.post(CALIBRATION_COLLECTION, json=_print_profile("conformance-printer"))
    discovery = _json_body(client.post(f"{PRINTER_COLLECTION}/discover"))
    listing = _json_body(client.get(PRINTER_COLLECTION))
    detail = client.get(f"{PRINTER_COLLECTION}/{PRINT_PRINTER}")
    capabilities = client.get(f"{PRINTER_COLLECTION}/{PRINT_PRINTER}/capabilities")
    printer = _json_body(detail)
    published = _json_body(capabilities)
    stored = (_json_body(profile).get("document") or {}).get("printer") or {}
    listed = (listing.get("data") or [{}])[0]
    checks = {
        "the calibration profile naming the queue is stored": profile.status_code == 201,
        "discovery answers the queue it found": (
            discovery.get("discovered") == 1
            and [entry.get("id") for entry in discovery.get("added") or []] == [PRINT_PRINTER]
        ),
        "the queue is listed": (
            listing.get("object") == "list"
            and [entry.get("id") for entry in listing.get("data") or []] == [PRINT_PRINTER]
        ),
        "the listed printer is retrievable by its id": (
            detail.status_code == 200 and printer == listed
        ),
        "its capabilities are served for that id": (
            capabilities.status_code == 200 and published.get("printer_id") == PRINT_PRINTER
        ),
        "the capabilities are the ones the queue publishes": (
            [size.get("name") for size in published.get("media_sizes") or []]
            == ["iso_a4_210x297mm", "na_letter_8.5x11in"]
            and published.get("resolutions") == [300, 600]
            and published.get("color_supported") is True
            and published.get("duplex_supported") is False
        ),
        # AR-112's published verification: the profile's printer identifier and the
        # printer the API publishes name one printer once both exist.
        "a calibration printer identifier equals the listed printer id": (
            stored.get("identifier") == printer.get("id") == published.get("printer_id")
        ),
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "discovery recorded the fixture queue, the collection listed it and the id route "
        "returned it, its capabilities answered the media, resolutions, colour and sides "
        "it published, and the stored profile's printer identifier equalled the listed "
        "printer's id and the capability document's printer_id"
    )


def print_job_printer_must_be_one_discovery_reported() -> tuple[bool, str]:
    """AR-113: a `printer_id` discovery never reported is a `422` `printer-not-found`."""

    client = _print_client()
    before = _json_body(client.get(PRINT_JOB_COLLECTION)).get("pagination", {}).get(
        "total_items"
    )
    unknown = client.post(PRINT_JOB_COLLECTION, json=_print_job_body(printer_id="no-such-queue"))
    entry = (_json_body(unknown).get("errors") or [{}])[0]
    after = _json_body(client.get(PRINT_JOB_COLLECTION)).get("pagination", {}).get(
        "total_items"
    )
    accepted = client.post(PRINT_JOB_COLLECTION, json=_print_job_body())
    accepted_body = _json_body(accepted)
    checks = {
        "an unknown printer_id answers 422": unknown.status_code == 422,
        "the rejection names the printer_id field": entry.get("field") == "printer_id",
        "the rejection carries printer-not-found": entry.get("code") == "printer-not-found",
        # The rejection is the submission's answer, so nothing was queued for later.
        "the rejection created no job": after == before,
        "the printer discovery reported is accepted": accepted.status_code == 202,
        "the accepted job names that printer": accepted_body.get("printer_id") == PRINT_PRINTER,
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "an unknown printer_id answered 422 with printer-not-found on printer_id and "
        f"queued nothing, while the discovered {PRINT_PRINTER} was accepted "
        f"{accepted.status_code}"
    )


def explicit_calibration_id_is_used_without_selection() -> tuple[bool, str]:
    """AR-114: a named profile is used as given, and §8's selection is not run beside it."""

    client = _print_client()
    _ambiguous_print_setup(client)
    automatic = client.post(PRINT_JOB_COLLECTION, json=_print_job_body())
    named = AMBIGUOUS_PROFILES[1]
    explicit = client.post(
        PRINT_JOB_COLLECTION, json=_print_job_body(calibration_id=named)
    )
    body = _json_body(explicit)
    checks = {
        # The same submission without a profile is the tie selection cannot order, so
        # the acceptance below is the explicit id deciding it rather than a lucky pick.
        "the tied profiles answer automatic selection with 422": (
            automatic.status_code == 422
            and _error_code(automatic) == "ambiguous-calibration-profile"
        ),
        "naming one of them is accepted": explicit.status_code == 202,
        "the job reports the profile it was given": body.get("calibration_id") == named,
        "the accepted job is queued": body.get("status") == "queued",
    }
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"the {len(AMBIGUOUS_PROFILES)} tied profiles answered 422 "
        "ambiguous-calibration-profile without a profile, and naming "
        f"{named} was accepted queued with it"
    )


def business_rule_failures_use_the_stable_codes() -> tuple[bool, str]:
    """AP-107: §5.4's business codes, one fixture each, every one on a `422`."""

    client = _print_client()
    missing = client.post(JOB_COLLECTION, json={})
    unknown_printer = client.post(
        PRINT_JOB_COLLECTION, json=_print_job_body(printer_id="no-such-queue")
    )
    unknown_stock = client.post(
        PRINT_JOB_COLLECTION, json=_print_job_body(stock_id="no-such-stock")
    )
    # The translation code is reached by a stock the catalog holds from before §9.1's
    # validation ran: the v1.0 section tables map the two schemas field for field, so no
    # valid StockSpec document translates into geometry RenderSpec rejects (AJ-103 stays
    # open on exactly that, and the catalog is written here because no route would take
    # this stock).
    untranslatable = _stock_document("conformance-untranslatable")
    untranslatable["margins"]["left"] = -5
    stored = client.app.state.catalogs["stocks"].insert(
        "conformance-untranslatable", untranslatable
    )
    translated = client.post(
        PRINT_JOB_COLLECTION, json=_print_job_body(stock_id="conformance-untranslatable")
    )
    # A second application, because the tie below would decide the profile of every
    # print submission the first one accepts.
    ambiguous_client = _print_client()
    _ambiguous_print_setup(ambiguous_client)
    ambiguous = ambiguous_client.post(PRINT_JOB_COLLECTION, json=_print_job_body())
    fixtures = {
        "missing-template-or-document": missing,
        "printer-not-found": unknown_printer,
        "stock-not-found": unknown_stock,
        "stock-translation-failed": translated,
        "ambiguous-calibration-profile": ambiguous,
    }
    checks = {"the untranslatable stock was stored": stored is not None}
    checks.update(
        {
            f"{code} answers 422": response.status_code == 422
            for code, response in fixtures.items()
        }
    )
    checks.update(
        {
            f"{code} is the code the response carries": _error_code(response) == code
            for code, response in fixtures.items()
        }
    )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "one fixture per business code answered 422 with it: " + ", ".join(fixtures)
    )


def resource_objects_carry_identity_and_timestamps() -> tuple[bool, str]:
    """AP-112: `id`, `object` and `created_at` on every resource, `updated_at` when known."""

    client = _print_client()
    template_id = "conformance-members"
    client.post(COLLECTION_PATH, json=_template_document(template_id))
    client.post(STOCK_COLLECTION, json=_stock_document("conformance-members-stock"))
    client.post(CALIBRATION_COLLECTION, json=_calibration_document("conformance-members-profile"))
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 16
    upload = _json_body(
        client.post(ASSET_COLLECTION, files={"file": ("conformance.png", png, "image/png")})
    )
    render_job = _accepted_render_job(client)
    print_job = _json_body(client.post(PRINT_JOB_COLLECTION, json=_print_job_body()))
    retrieved = {
        "template": client.get(f"{COLLECTION_PATH}/{template_id}"),
        "stock": client.get(f"{STOCK_COLLECTION}/conformance-members-stock"),
        "calibration": client.get(f"{CALIBRATION_COLLECTION}/conformance-members-profile"),
        "asset": client.get(f"{ASSET_COLLECTION}/{upload.get('id')}"),
        "render job": client.get(f"{JOB_COLLECTION}/{render_job.get('id')}"),
        "print job": client.get(f"{PRINT_JOB_COLLECTION}/{print_job.get('id')}"),
        "printer": client.get(f"{PRINTER_COLLECTION}/{PRINT_PRINTER}"),
    }
    checks: dict[str, bool] = {}
    for name, response in retrieved.items():
        body = _json_body(response)
        checks[f"the {name} was retrieved"] = response.status_code == 200
        checks[f"the {name} carries id"] = bool(body.get("id"))
        checks[f"the {name} names its object"] = bool(body.get("object"))
        checks[f"the {name} carries created_at"] = _is_timestamp(body.get("created_at"))
    # "when known": a document the service has replaced and a job the print queue has
    # claimed both have a moment to report, and both report it.
    client.put(f"{COLLECTION_PATH}/{template_id}", json=_template_document(template_id))
    client.app.state.print_jobs.transition(print_job.get("id"), "rendering")
    replaced = _json_body(client.get(f"{COLLECTION_PATH}/{template_id}"))
    claimed = _json_body(client.get(f"{PRINT_JOB_COLLECTION}/{print_job.get('id')}"))
    checks["a replaced template reports updated_at"] = _is_timestamp(replaced.get("updated_at"))
    checks["a claimed print job reports updated_at"] = _is_timestamp(claimed.get("updated_at"))
    # §4.4's key is a resource too, and the credential cases show how it is configured.
    administrator = TestClient(_authenticated_app())
    created_key = _json_body(
        administrator.post("/v1/auth/api-keys", json={"name": "conformance"}, headers=ADMIN)
    )
    checks["the api_key resource carries id, object and created_at"] = (
        bool(created_key.get("id"))
        and bool(created_key.get("object"))
        and _is_timestamp(created_key.get("created_at"))
    )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        f"{len(retrieved)} retrieved resources and the §4.4 key carried id, object and "
        "created_at, and the replaced template and the claimed print job reported "
        "updated_at"
    )


def errors_are_problem_documents_whatever_the_client_accepts() -> tuple[bool, str]:
    """AP-115: `Accept: application/json` does not change an error's media type."""

    client = _print_client()
    accepts = {"Accept": "application/json"}
    responses = {
        "404": client.get(f"{PRINT_JOB_COLLECTION}/prt_absent", headers=accepts),
        "422": client.post(
            PRINT_JOB_COLLECTION,
            json=_print_job_body(printer_id="no-such-queue"),
            headers=accepts,
        ),
    }
    checks: dict[str, bool] = {}
    for named, response in responses.items():
        body = _json_body(response)
        checks[f"the {named} is application/problem+json"] = response.headers.get(
            "content-type", ""
        ).startswith("application/problem+json")
        checks[f"the {named} carries type, title and its status"] = (
            bool(body.get("type"))
            and bool(body.get("title"))
            and body.get("status") == response.status_code
        )
    broken = [name for name, passed in checks.items() if not passed]
    if broken:
        return False, "failed: " + ", ".join(broken)
    return True, (
        "a 404 and a 422 asked for application/json were answered as "
        "application/problem+json with type, title and their status"
    )


CHECKS = {
    "resource_uris_are_versioned": resource_uris_are_versioned,
    "api_version_is_reported": api_version_is_reported,
    "health_reports_ok": health_reports_ok,
    "error_responses_are_problem_documents": error_responses_are_problem_documents,
    "validation_errors_carry_field_and_message": validation_errors_carry_field_and_message,
    "error_types_name_their_condition": error_types_name_their_condition,
    "credentials_are_required_and_roles_are_enforced": (
        credentials_are_required_and_roles_are_enforced
    ),
    "the_bearer_token_is_evaluated_before_the_api_key": (
        the_bearer_token_is_evaluated_before_the_api_key
    ),
    "template_resource_supports_every_operation": template_resource_supports_every_operation,
    "replace_rejects_a_document_naming_another_id": replace_rejects_a_document_naming_another_id,
    "create_rejects_a_duplicate_id": create_rejects_a_duplicate_id,
    "invalid_documents_are_not_stored": invalid_documents_are_not_stored,
    "stateless_validation_persists_nothing": stateless_validation_persists_nothing,
    "pagination_arithmetic_over_a_seeded_catalog": pagination_arithmetic_over_a_seeded_catalog,
    "pagination_links_name_the_first_and_next_pages": (
        pagination_links_name_the_first_and_next_pages
    ),
    "stocks_and_calibrations_normalize_their_identity": (
        stocks_and_calibrations_normalize_their_identity
    ),
    "assets_are_uploaded_and_served_byte_identically": (
        assets_are_uploaded_and_served_byte_identically
    ),
    "idempotency_key_replays_the_original_upload": (
        idempotency_key_replays_the_original_upload
    ),
    "idempotency_key_replays_the_accepted_job": idempotency_key_replays_the_accepted_job,
    "job_submission_without_a_key_stores_a_second_job": (
        job_submission_without_a_key_stores_a_second_job
    ),
    "asset_references_in_stored_templates_use_the_published_forms": (
        asset_references_in_stored_templates_use_the_published_forms
    ),
    "render_job_submission_accepts_exactly_one_input": (
        render_job_submission_accepts_exactly_one_input
    ),
    "render_job_output_format_is_pdf_or_postscript": (
        render_job_output_format_is_pdf_or_postscript
    ),
    "render_job_ids_are_opaque_and_prefixed": render_job_ids_are_opaque_and_prefixed,
    "render_job_status_uses_the_documented_values": (
        render_job_status_uses_the_documented_values
    ),
    "print_job_calibration_is_applied_and_ambiguity_rejected": (
        print_job_calibration_is_applied_and_ambiguity_rejected
    ),
    "print_job_stock_must_be_one_the_catalog_holds": (
        print_job_stock_must_be_one_the_catalog_holds
    ),
    "ambiguous_calibration_selection_answers_the_published_context": (
        ambiguous_calibration_selection_answers_the_published_context
    ),
    "job_cancellation_stops_the_job": job_cancellation_stops_the_job,
    "render_job_output_is_served_once_the_job_completes": (
        render_job_output_is_served_once_the_job_completes
    ),
    "render_jobs_are_executed_and_failures_are_reported": (
        render_jobs_are_executed_and_failures_are_reported
    ),
    "stock_translation_builds_the_effective_document_before_rendering": (
        stock_translation_builds_the_effective_document_before_rendering
    ),
    "stock_id_discards_the_inline_stock_geometry": stock_id_discards_the_inline_stock_geometry,
    "effective_documents_are_validated_before_execution": (
        effective_documents_are_validated_before_execution
    ),
    "printers_are_discovered_listed_and_retrievable_with_capabilities": (
        printers_are_discovered_listed_and_retrievable_with_capabilities
    ),
    "print_job_printer_must_be_one_discovery_reported": (
        print_job_printer_must_be_one_discovery_reported
    ),
    "explicit_calibration_id_is_used_without_selection": (
        explicit_calibration_id_is_used_without_selection
    ),
    "business_rule_failures_use_the_stable_codes": (
        business_rule_failures_use_the_stable_codes
    ),
    "resource_objects_carry_identity_and_timestamps": (
        resource_objects_carry_identity_and_timestamps
    ),
    "errors_are_problem_documents_whatever_the_client_accepts": (
        errors_are_problem_documents_whatever_the_client_accepts
    ),
}
