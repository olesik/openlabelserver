"""Tests for print job submission in `backend/main.py` (API §8.8, §5.4, §9.4).

The submission is accepted only once the printer it names is one discovery reported and
the calibration profile it will print with is settled — the one the submission named or
the one CalibrationSpec Section 8 selects — so these tests seed the `printers` table the
way discovery will and assert each §5.4 code the section states.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main  # noqa: E402
from scripts import validate_examples  # noqa: E402

OPENAPI = ROOT / "specs" / "api" / "openapi.yaml"
AMBIGUOUS_EXAMPLE = ROOT / "specs" / "api" / "examples" / "ambiguous_calibration_error.json"
RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
STOCK_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "stockspec" / "valid" / "generic_3x7.json"
)
CALIBRATION_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "calibrationspec" / "valid" / "profile.json"
)
PROBLEM = "application/problem+json"
PRINT_JOBS = "/v1/print-jobs"
CALIBRATIONS = "/v1/calibrations"

# The published `ambiguous_calibration_error.json` example is this printer with these two
# profiles, so the fixture reproduces it and the answer is compared with it whole.
PRINTER_ID = "warehouse-zebra"
AMBIGUOUS_PROFILES = ("warehouse-zebra-skew", "warehouse-zebra-offset")


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(main.create_app()) as test_client:
        # These tests are about submission: the print queue is stopped so a job holds
        # the status the submission left it in.
        test_client.app.state.print_queue.stop()
        test_client.app.state.printers.insert(PRINTER_ID, "Zebra ZT410", "idle")
        yield test_client


def _validator(schema_name: str) -> Any:
    """An OpenAPI component validator, resolved the way the example validator resolves it."""

    spec = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    return validate_examples.validator_for(schema_name, validate_examples.openapi_registry(spec))


def _document() -> dict[str, Any]:
    return json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))


def _stock(stock_id: str = "generic-3x7") -> dict[str, Any]:
    document = json.loads(STOCK_DOCUMENT.read_text(encoding="utf-8"))
    document["metadata"]["id"] = stock_id
    return document


def _profile(
    profile_id: str,
    printer_id: str = PRINTER_ID,
    *,
    target: dict[str, Any] | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """The published valid profile widened from its stock target to a printer-only one."""

    document = json.loads(CALIBRATION_DOCUMENT.read_text(encoding="utf-8"))
    document["metadata"]["id"] = profile_id
    document["printer"]["identifier"] = printer_id
    document.pop("target", None)
    if target is not None:
        document["target"] = target
    if updated_at is not None:
        document["metadata"]["updated_at"] = updated_at
    return document


def _submit(client: TestClient, **body: Any) -> Any:
    return client.post(PRINT_JOBS, json={"document": _document(), "printer_id": PRINTER_ID, **body})


def test_a_submitted_print_job_is_accepted_as_queued(client: TestClient) -> None:
    response = _submit(client)

    assert response.status_code == 202
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    # AR-109's rule for a print job: a server-generated opaque `prt_` identifier.
    assert re.fullmatch(r"prt_[a-zA-Z0-9_-]+", body["id"])
    assert (body["object"], body["status"]) == ("print_job", "queued")
    assert body["printer_id"] == PRINTER_ID
    # The published `copies` default is part of what the job was accepted with.
    assert body["copies"] == 1
    assert body["progress"] == 0
    assert body["created_at"].endswith("Z")
    assert "completed_at" not in body and "error" not in body
    # No profile matched, so §9.4 selects the identity transform and records no profile.
    assert "calibration_id" not in body
    _validator("PrintJob").validate(body)

    read = client.get(f"{PRINT_JOBS}/{body['id']}")
    assert read.status_code == 200
    assert read.json() == body
    listing = client.get(PRINT_JOBS).json()
    assert listing["pagination"]["total_items"] == 1
    assert [job["id"] for job in listing["data"]] == [body["id"]]
    _validator("PrintJobList").validate(listing)


def test_a_print_job_naming_an_undiscovered_printer_is_rejected() -> None:
    # Nothing ran discovery, so the `printers` table is empty.
    with TestClient(main.create_app()) as client:
        response = _submit(client)

        # §5.4: the printer has to be one discovery reported, and the code says so.
        assert response.status_code == 422
        assert response.headers["content-type"] == PROBLEM
        entry = response.json()["errors"][0]
        assert (entry["field"], entry["code"]) == ("printer_id", "printer-not-found")
        # The refusal stored no job.
        assert client.get(PRINT_JOBS).json()["pagination"]["total_items"] == 0


def test_ambiguous_calibration_selection_answers_the_published_example(
    client: TestClient,
) -> None:
    # Both profiles match the printer at the same level and carry no `updated_at`, so
    # Section 8 cannot order them and §5.4 requires the rejection rather than a choice.
    for profile_id in AMBIGUOUS_PROFILES:
        assert client.post(CALIBRATIONS, json=_profile(profile_id)).status_code == 201

    response = _submit(client)

    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    # AJ-108: the body is the published `ambiguous_calibration_error.json` example.
    assert response.json() == json.loads(AMBIGUOUS_EXAMPLE.read_text(encoding="utf-8"))
    assert client.get(PRINT_JOBS).json()["pagination"]["total_items"] == 0


def test_a_named_calibration_id_is_used_exclusively(client: TestClient) -> None:
    for profile_id in AMBIGUOUS_PROFILES:
        assert client.post(CALIBRATIONS, json=_profile(profile_id)).status_code == 201

    chosen = client.post(
        PRINT_JOBS,
        json={
            "document": _document(),
            "printer_id": PRINTER_ID,
            "calibration_id": "warehouse-zebra-skew",
            "copies": 2,
        },
    )

    # §9.4: a named profile is the one the job runs with, so the tie is never consulted.
    assert chosen.status_code == 202
    body = chosen.json()
    assert body["calibration_id"] == "warehouse-zebra-skew"
    assert body["copies"] == 2
    _validator("PrintJob").validate(body)

    # Exclusively: a profile another printer owns is still the one the submission named.
    assert client.post(
        CALIBRATIONS, json=_profile("other-printer-profile", "other-printer")
    ).status_code == 201
    named = _submit(client, calibration_id="other-printer-profile")
    assert named.status_code == 202
    assert named.json()["calibration_id"] == "other-printer-profile"


def test_a_named_calibration_id_nothing_stored_is_rejected_without_a_code(
    client: TestClient,
) -> None:
    response = _submit(client, calibration_id="absent-profile")

    # §5.4 names no business code for this case, so the entry carries none.
    assert response.status_code == 422
    entry = response.json()["errors"][0]
    assert entry["field"] == "calibration_id"
    assert "code" not in entry


def test_a_selected_calibration_profile_is_recorded_on_the_job(client: TestClient) -> None:
    assert client.post(CALIBRATIONS, json=_profile("single-profile")).status_code == 201

    response = _submit(client)

    # §9.4: the job keeps the profile Section 8 selected, not only the one it was given.
    assert response.status_code == 202
    assert response.json()["calibration_id"] == "single-profile"
    _validator("PrintJob").validate(response.json())


def test_a_stock_that_translates_into_invalid_geometry_reports_the_code(
    client: TestClient,
) -> None:
    stock = _stock("broken-stock")
    stock["margins"]["left"] = -5
    # A stock stored before §9.1's validation ran can hold geometry RenderSpec rejects;
    # the catalog is written directly because the API would refuse this document.
    assert client.app.state.catalogs["stocks"].insert("broken-stock", stock) is not None

    response = _submit(client, stock_id="broken-stock")

    # §5.4: the geometry the StockSpec translated into is what failed, not the document.
    assert response.status_code == 422
    entry = response.json()["errors"][0]
    assert (entry["field"], entry["code"]) == ("stock.margin_left", "stock-translation-failed")
    assert entry["message"], entry


def test_an_effective_document_the_schema_rejects_is_refused_before_a_job_is_stored(
    client: TestClient,
) -> None:
    response = client.post(PRINT_JOBS, json={"document": {"renderspec": "1.0"}, "printer_id": PRINTER_ID})

    # AJ-104: the print pipeline validates the effective document at submission, so
    # the rejection is the answer and no job is queued for a later step to find.
    assert response.status_code == 422
    assert response.headers["content-type"] == PROBLEM
    entries = response.json()["errors"]
    assert entries and all(entry["field"] and entry["message"] for entry in entries)
    assert client.get(PRINT_JOBS).json()["pagination"]["total_items"] == 0


def test_a_print_job_takes_exactly_one_input_and_a_stored_stock(client: TestClient) -> None:
    neither = client.post(PRINT_JOBS, json={"printer_id": PRINTER_ID})
    both = client.post(
        PRINT_JOBS,
        json={
            "template_id": "minimal-valid",
            "document": _document(),
            "printer_id": PRINTER_ID,
        },
    )

    for response in (neither, both):
        assert response.status_code == 422
        entry = response.json()["errors"][0]
        assert (entry["field"], entry["code"]) == ("template_id", "missing-template-or-document")

    absent = _submit(client, stock_id="absent-stock")
    assert absent.status_code == 422
    assert (absent.json()["errors"][0]["field"], absent.json()["errors"][0]["code"]) == (
        "stock_id",
        "stock-not-found",
    )

    assert client.post("/v1/stocks", json=_stock()).status_code == 201
    accepted = _submit(client, stock_id="generic-3x7")
    assert accepted.status_code == 202
    assert accepted.json()["stock_id"] == "generic-3x7"


def test_print_job_copies_must_be_a_positive_integer(client: TestClient) -> None:
    for copies in (0, -1, "2"):
        response = _submit(client, copies=copies)
        assert response.status_code == 422, copies
        assert response.json()["errors"][0]["field"] == "copies", copies
    assert _submit(client, copies=3).json()["copies"] == 3


def test_print_jobs_are_listed_newest_first_and_filtered_by_status() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        # The statuses this test builds are its own: the queue would otherwise reach
        # `printing` first and answer the transitions it is about to make.
        app.state.print_queue.stop()
        app.state.printers.insert(PRINTER_ID, "Zebra ZT410", "idle")
        first = _submit(client).json()
        second = _submit(client).json()
        app.state.print_jobs.transition(first["id"], "rendering")
        app.state.print_jobs.transition(first["id"], "printing")

        listing = client.get(PRINT_JOBS).json()
        assert [job["id"] for job in listing["data"]] == [second["id"], first["id"]]
        printing = client.get(f"{PRINT_JOBS}?status=printing").json()
        assert [job["id"] for job in printing["data"]] == [first["id"]]
        assert printing["pagination"]["total_items"] == 1
        # §8.8 names six statuses for a print job; `processing` is a render job's.
        assert client.get(f"{PRINT_JOBS}?status=processing").status_code == 400
        _validator("PrintJobList").validate(listing)


def test_reading_an_unknown_print_job_is_a_not_found(client: TestClient) -> None:
    response = client.get(f"{PRINT_JOBS}/prt_absent")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["instance"] == f"{PRINT_JOBS}/prt_absent"


def _advance(client: TestClient, job_id: str, *statuses: str) -> None:
    """Drive the store's lifecycle the way the executor will, one status at a time."""

    for status in statuses:
        client.app.state.print_jobs.transition(job_id, status)


def test_a_pending_print_job_is_cancelled(client: TestClient) -> None:
    job = _submit(client).json()

    response = client.delete(f"{PRINT_JOBS}/{job['id']}")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    # API §8.8: cancellation answers the job, holding the section's terminal status.
    assert (body["id"], body["status"]) == (job["id"], "cancelled")
    assert body["completed_at"].endswith("Z")
    # The submission is still what the job was accepted with.
    assert (body["printer_id"], body["progress"]) == (PRINTER_ID, job["progress"])
    _validator("PrintJob").validate(body)

    assert client.get(f"{PRINT_JOBS}/{job['id']}").json() == body
    listing = client.get(f"{PRINT_JOBS}?status=cancelled").json()
    assert [stored["id"] for stored in listing["data"]] == [job["id"]]
    _validator("PrintJobList").validate(listing)


def test_a_print_job_is_cancelled_from_every_status_before_a_result(
    client: TestClient,
) -> None:
    # §8.8's lifecycle reaches `cancelled` from `queued`, `rendering` and `printing`.
    for reached in ((), ("rendering",), ("rendering", "printing")):
        job = _submit(client).json()
        _advance(client, job["id"], *reached)

        response = client.delete(f"{PRINT_JOBS}/{job['id']}")

        assert response.status_code == 200, reached
        assert response.json()["status"] == "cancelled", reached


def test_cancelling_a_finished_print_job_is_a_conflict(client: TestClient) -> None:
    # AR-111 leaves the answer for an already-cancelled or completed job to the
    # implementation as long as it is not a `5xx`; OpenAPI publishes the `409`.
    paths = {
        "completed": ("rendering", "printing", "completed"),
        "failed": ("rendering", "failed"),
        "cancelled": ("cancelled",),
    }
    for finished, reached in paths.items():
        job = _submit(client).json()
        _advance(client, job["id"], *reached)

        response = client.delete(f"{PRINT_JOBS}/{job['id']}")

        assert response.status_code == 409, finished
        assert response.headers["content-type"] == PROBLEM, finished
        assert response.json()["type"] == "https://openlabelserver.org/errors/conflict"
        # The refusal leaves the job in the status it finished in.
        assert client.get(f"{PRINT_JOBS}/{job['id']}").json()["status"] == finished


def test_cancelling_an_unknown_print_job_is_a_not_found(client: TestClient) -> None:
    response = client.delete(f"{PRINT_JOBS}/prt_absent")

    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["instance"] == f"{PRINT_JOBS}/prt_absent"


def test_a_repeated_print_job_submission_answers_the_job_it_accepted(
    client: TestClient,
) -> None:
    headers = {"Idempotency-Key": "print-replay"}
    body = {"document": _document(), "printer_id": PRINTER_ID}
    first = client.post(PRINT_JOBS, json=body, headers=headers)
    repeated = client.post(PRINT_JOBS, json=body, headers=headers)
    changed = client.post(PRINT_JOBS, json={**body, "copies": 2}, headers=headers)
    listing = client.get(PRINT_JOBS).json()

    # API §10: the same key answers the same `prt_` job, and a changed body is a 409.
    assert first.status_code == 202
    assert repeated.status_code == 202
    assert repeated.json() == first.json()
    assert changed.status_code == 409
    assert changed.headers["content-type"] == PROBLEM
    assert listing["pagination"]["total_items"] == 1
