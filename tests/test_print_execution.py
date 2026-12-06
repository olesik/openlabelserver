"""Tests for the print job queue in `backend/execution.py` (API §8.8, §9.4, §5.5).

The queue renders an accepted print job with the calibration profile its submission
settled, submits the document to the printer's queue, and finishes the job once the
scheduler has taken it — so it walks §8.8's `rendering` and `printing` on the way. These
tests drive one job at a time with the queue thread stopped, and stand in for the
renderer and the CUPS client so what they assert does not depend on either — except
where a test renders for real to pin the bytes that reach the printer.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import renderer.output  # noqa: E402
from backend import execution, main  # noqa: E402
from printing import cups, ipp  # noqa: E402

RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
# The published valid fixture that renders to PostScript: the minimal one carries an
# opacity, which PostScript cannot draw.
POSTSCRIPT_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "golden_label.json"
)
PRINTER_ID = "warehouse-zebra"
PRINT_JOBS = "/v1/print-jobs"
CALIBRATIONS = "/v1/calibrations"
DOCUMENT = b"%PDF-1.4\n% rendered for printing\n"


def _document(**props: Any) -> dict[str, Any]:
    """The published valid RenderSpec, under the props a test needs."""

    document = json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))
    document.update(props)
    return document


def _profile(
    profile_id: str = "warehouse-zebra-print",
    *,
    scope: str | None = None,
    enabled: bool = True,
    transform: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A CalibrationSpec profile for the printer the print jobs name."""

    profile: dict[str, Any] = {
        "calibrationspec": "1.0",
        "metadata": {"id": profile_id, "name": "Print calibration"},
        "printer": {"identifier": PRINTER_ID},
        "transform": transform or {"offset": {"x": 2.0, "y": 3.0}},
        "enabled": enabled,
    }
    if scope is not None:
        profile["scope"] = scope
    return profile


class _Printed:
    """What the queue asked the printer to take, in order."""

    def __init__(self, printer_job_id: int | None = None) -> None:
        self.printer_job_id = printer_job_id
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self,
        printer_id: str,
        document: bytes,
        *,
        document_format: str,
        copies: int | None = None,
    ) -> int | None:
        self.calls.append(
            {
                "printer_id": printer_id,
                "document": document,
                "document_format": document_format,
                "copies": copies,
            }
        )
        return self.printer_job_id


class _Tracked:
    """What the scheduler reports for a printer job, in order."""

    def __init__(
        self,
        *states: str | None,
        impressions: int | None = None,
        impressions_completed: int | None = None,
    ) -> None:
        self.states = list(states)
        self.impressions = impressions
        self.impressions_completed = impressions_completed
        self.asked: list[int] = []

    def __call__(self, printer_job_id: int) -> cups.PrinterJob | None:
        self.asked.append(printer_job_id)
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if state is None:
            return None
        return cups.PrinterJob(
            identifier=printer_job_id,
            state=state,
            impressions=self.impressions,
            impressions_completed=self.impressions_completed,
        )


class _Cancelled:
    """The printer jobs the queue asked the scheduler to stop, in order."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.asked: list[int] = []

    def __call__(self, printer_job_id: int) -> bool:
        self.asked.append(printer_job_id)
        if self.error is not None:
            raise self.error
        return True


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """A client whose queues are stopped: each test drives the print queue itself."""

    with TestClient(main.create_app()) as test_client:
        test_client.app.state.render_queue.stop()
        test_client.app.state.print_queue.stop()
        test_client.app.state.printers.insert(PRINTER_ID, "Zebra ZT410", "idle")
        yield test_client


def _queue(
    client: TestClient,
    *,
    render: Any = None,
    submit: Any = None,
    track: Any = None,
    cancel: Any = None,
) -> tuple[execution.PrintQueue, list[dict[str, Any]]]:
    """A print queue over the application's stores, with the steps it takes recorded."""

    app = client.app
    calls: list[dict[str, Any]] = []

    def record_render(document: dict[str, Any], **options: Any) -> bytes:
        calls.append({"document": document, **options})
        return DOCUMENT

    queue = execution.PrintQueue(
        app.state.print_jobs,
        app.state.catalogs["templates"],
        app.state.catalogs["stocks"],
        app.state.catalogs["calibrations"],
        app.state.assets,
        render=render or record_render,
        submit=submit or _Printed(),
        track=track,
        cancel=cancel or _Cancelled(),
    )
    return queue, calls


def _submit(client: TestClient, **body: Any) -> dict[str, Any]:
    """Submit a print job for the seeded printer and answer the accepted resource."""

    payload = {"document": _document(), "printer_id": PRINTER_ID, **body}
    response = client.post(PRINT_JOBS, json=payload)
    assert response.status_code == 202, response.text
    return response.json()


def test_a_queued_print_job_is_rendered_and_submitted(client: TestClient) -> None:
    printed = _Printed()
    queue, calls = _queue(client, submit=printed)
    job = _submit(client, copies=2)

    assert queue.run_once() is True

    # The document was rendered (and only then submitted) and the media type of the
    # job's format reached the printer with the copies the submission asked for.
    assert len(calls) == 1
    assert calls[0]["format"] == "pdf"
    assert calls[0]["transform"] is None
    assert printed.calls == [
        {
            "printer_id": PRINTER_ID,
            "document": DOCUMENT,
            "document_format": "application/pdf",
            "copies": 2,
        }
    ]
    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "completed"
    assert stored["progress"] == 100
    assert stored["completed_at"] is not None
    # A job that finished keeps no §5.5 failure, so the resource carries none.
    assert "error" not in stored


def test_the_statuses_name_the_step_the_job_is_in(client: TestClient) -> None:
    seen: dict[str, str] = {}
    app = client.app

    def record_render(document: dict[str, Any], **options: Any) -> bytes:
        seen["render"] = app.state.print_jobs.get(job["id"]).status
        return DOCUMENT

    def record_submit(printer_id: str, document: bytes, **options: Any) -> None:
        seen["submit"] = app.state.print_jobs.get(job["id"]).status

    queue, _ = _queue(client, render=record_render, submit=record_submit)
    job = _submit(client)

    assert queue.run_once() is True

    # §8.8's `rendering` is the step that produces the document and `printing` the one
    # that asks the printer, so each status is observable where it belongs.
    assert seen == {"render": "rendering", "submit": "printing"}
    assert app.state.print_jobs.get(job["id"]).status == "completed"


def test_the_selected_profile_reaches_the_renderer_as_the_section_7_map(
    client: TestClient,
) -> None:
    assert client.post(CALIBRATIONS, json=_profile()).status_code == 201
    queue, calls = _queue(client)
    _submit(client)

    assert queue.run_once() is True

    # Offset 2 mm across and 3 mm down on a page-scope profile: the identity scale and
    # rotation, with the offset as the translation the renderer composes after layout.
    assert calls[0]["transform"] == (1.0, 0.0, 0.0, 1.0, 2.0, 3.0)
    assert calls[0]["per_label"] is False


def test_a_label_scope_profile_is_read_against_each_label(client: TestClient) -> None:
    assert client.post(CALIBRATIONS, json=_profile(scope="label")).status_code == 201
    queue, calls = _queue(client)
    _submit(client)

    assert queue.run_once() is True

    assert calls[0]["transform"] == (1.0, 0.0, 0.0, 1.0, 2.0, 3.0)
    assert calls[0]["per_label"] is True


def test_a_disabled_profile_is_not_applied(client: TestClient) -> None:
    assert client.post(CALIBRATIONS, json=_profile(enabled=False)).status_code == 201
    queue, calls = _queue(client)
    _submit(client, calibration_id="warehouse-zebra-print")

    assert queue.run_once() is True

    # CalibrationSpec Section 9.8: a disabled profile applies nothing, even when the
    # job was accepted naming it.
    assert calls[0]["transform"] is None
    assert calls[0]["per_label"] is False


def test_a_postscript_document_is_submitted_as_postscript(client: TestClient) -> None:
    printed = _Printed()
    queue, _ = _queue(client, submit=printed)
    _submit(client, document=_document(output={"format": "postscript"}))

    assert queue.run_once() is True

    assert printed.calls[0]["document_format"] == "application/postscript"


def test_a_postscript_job_submits_the_rendered_bytes_unchanged(
    client: TestClient,
) -> None:
    printed = _Printed()
    queue, _ = _queue(client, render=renderer.output.artifact, submit=printed)
    document = json.loads(POSTSCRIPT_DOCUMENT.read_text(encoding="utf-8"))
    document["output"] = {**(document.get("output") or {}), "format": "postscript"}
    _submit(client, document=document)

    assert queue.run_once() is True

    # The artifact is the document: nothing converts, wraps or re-encodes the
    # PostScript between the renderer and the queue the printer reads from.
    assert printed.calls[0]["document_format"] == "application/postscript"
    assert printed.calls[0]["document"] == renderer.output.artifact(
        document, format="postscript"
    )
    assert printed.calls[0]["document"].startswith(b"%!PS-Adobe")


def test_a_document_that_cannot_render_fails_with_its_reason(client: TestClient) -> None:
    def refuse(document: dict[str, Any], **options: Any) -> bytes:
        raise ValueError("the document declares no stock frame")

    queue, _ = _queue(client, render=refuse)
    job = _submit(client)

    assert queue.run_once() is True

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "failed"
    assert stored["error"]["type"] == execution.FAILURE_TYPES["validation-error"]
    assert stored["error"]["message"] == "the document declares no stock frame"
    assert client.get(f"{PRINT_JOBS}/{job['id']}/output").status_code == 404


def test_a_printer_that_has_no_queue_fails_the_job_as_not_found(
    client: TestClient,
) -> None:
    def gone(printer_id: str, document: bytes, **options: Any) -> None:
        raise cups.CupsStatusError(
            "operation 0x0002 failed with IPP status 0x0406",
            status_code=ipp.STATUS_CLIENT_ERROR_NOT_FOUND,
        )

    queue, _ = _queue(client, submit=gone)
    job = _submit(client)

    assert queue.run_once() is True

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "failed"
    assert stored["error"]["type"] == execution.FAILURE_TYPES["not-found"]


def test_a_printer_nothing_answers_at_fails_the_job_as_unavailable(
    client: TestClient,
) -> None:
    def unreachable(printer_id: str, document: bytes, **options: Any) -> None:
        raise cups.CupsUnavailable("no CUPS server answered at localhost:631")

    queue, _ = _queue(client, submit=unreachable)
    job = _submit(client)

    assert queue.run_once() is True

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "failed"
    assert stored["error"]["type"] == execution.FAILURE_TYPES["service-unavailable"]
    assert "no CUPS server answered" in stored["error"]["message"]


def test_a_job_saved_with_a_profile_that_is_gone_fails_as_not_found(
    client: TestClient,
) -> None:
    # A stored job can outlive the profile it settled: the catalogue it named is the
    # one the execution reads, so the profile has to exist when the job runs.
    app = client.app
    app.state.print_jobs.insert(
        "prt_orphan",
        {
            "document": _document(),
            "printer_id": PRINTER_ID,
            "copies": 1,
            "calibration_id": "warehouse-zebra-withdrawn",
        },
    )
    queue, _ = _queue(client)

    assert queue.run_once() is True

    stored = app.state.print_jobs.get("prt_orphan")
    assert stored is not None
    assert stored.status == "failed"
    assert stored.error["type"] == execution.FAILURE_TYPES["not-found"]


def test_a_job_cancelled_while_it_renders_keeps_cancelled(client: TestClient) -> None:
    app = client.app
    job = _submit(client)

    def cancel_then_render(document: dict[str, Any], **options: Any) -> bytes:
        app.state.print_jobs.transition(job["id"], "cancelled")
        return DOCUMENT

    queue, _ = _queue(client, render=cancel_then_render)

    assert queue.run_once() is True

    # §8.8 makes a terminal status final: the cancellation that got there first is the
    # answer, whatever the queue was about to finish.
    assert app.state.print_jobs.get(job["id"]).status == "cancelled"


def test_a_job_the_printer_took_is_followed_instead_of_completed(
    client: TestClient,
) -> None:
    printed = _Printed(printer_job_id=41)
    tracked = _Tracked("processing", "completed")
    queue, _ = _queue(client, submit=printed, track=tracked)
    job = _submit(client)

    assert queue.run_once() is True

    # The scheduler took the document, so the job is `printing` there rather than
    # already completed here; the printer's id is kept beside the resource, which
    # publishes no field for it (§8.8).
    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "printing"
    assert "printer_job_id" not in stored
    assert client.app.state.print_jobs.tracked(job["id"]) == 41

    assert queue.run_once() is False
    assert client.get(f"{PRINT_JOBS}/{job['id']}").json()["status"] == "printing"
    assert tracked.asked == [41]

    assert queue.run_once() is False
    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "completed"
    assert stored["progress"] == 100
    assert stored["completed_at"] is not None
    assert tracked.asked == [41, 41]


def test_progress_follows_the_impressions_the_scheduler_states(
    client: TestClient,
) -> None:
    tracked = _Tracked("processing", impressions=4, impressions_completed=1)
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert (stored["status"], stored["progress"]) == ("printing", 25)


def test_progress_is_not_made_up_without_a_stated_total(client: TestClient) -> None:
    tracked = _Tracked("processing", impressions=4, impressions_completed=None)
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    # RFC 8011 5.3.17.2 makes `job-impressions` the total a percentage needs; a
    # scheduler that states only the completed counter states no share.
    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert (stored["status"], stored["progress"]) == ("printing", 0)


def test_a_job_the_printer_aborts_fails_as_unavailable(client: TestClient) -> None:
    tracked = _Tracked("aborted")
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "failed"
    assert stored["error"]["type"] == execution.FAILURE_TYPES["service-unavailable"]
    assert stored["completed_at"] is not None


def test_a_job_the_printer_cancels_keeps_cancelled(client: TestClient) -> None:
    tracked = _Tracked("canceled")
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    assert client.get(f"{PRINT_JOBS}/{job['id']}").json()["status"] == "cancelled"


def test_a_job_the_scheduler_no_longer_reports_fails_as_not_found(
    client: TestClient,
) -> None:
    tracked = _Tracked(None)
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "failed"
    assert stored["error"]["type"] == execution.FAILURE_TYPES["not-found"]
    assert "printer job 41" in stored["error"]["message"]


def test_a_scheduler_that_is_not_answering_leaves_the_job_printing(
    client: TestClient,
) -> None:
    def track(printer_job_id: int) -> cups.PrinterJob | None:
        raise cups.CupsUnavailable("no CUPS server answered")

    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=track)
    job = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    # A scheduler that is briefly unreachable has not finished the job, so the job
    # keeps the status the printer last gave it rather than failing.
    stored = client.get(f"{PRINT_JOBS}/{job['id']}").json()
    assert stored["status"] == "printing"
    assert "error" not in stored


def test_a_second_job_waits_until_the_printer_finishes_the_first(
    client: TestClient,
) -> None:
    tracked = _Tracked("processing", "completed")
    queue, _ = _queue(client, submit=_Printed(printer_job_id=41), track=tracked)
    first = _submit(client)
    second = _submit(client)

    assert queue.run_once() is True
    assert queue.run_once() is False

    # One queue prints in the order it accepted jobs, so the second stays queued
    # while the scheduler still holds the first.
    assert client.get(f"{PRINT_JOBS}/{second['id']}").json()["status"] == "queued"
    assert client.get(f"{PRINT_JOBS}/{first['id']}").json()["status"] == "printing"

    assert queue.run_once() is True
    assert client.get(f"{PRINT_JOBS}/{first['id']}").json()["status"] == "completed"
    assert client.get(f"{PRINT_JOBS}/{second['id']}").json()["status"] == "printing"


def test_the_queue_stops_when_nothing_is_queued(client: TestClient) -> None:
    queue, calls = _queue(client)

    assert queue.run_once() is False
    assert calls == []


def test_cancelling_a_job_the_printer_holds_stops_it_there(client: TestClient) -> None:
    cancelled = _Cancelled()
    queue, _ = _queue(
        client,
        submit=_Printed(printer_job_id=41),
        track=_Tracked("processing"),
        cancel=cancelled,
    )
    job = _submit(client)
    assert queue.run_once() is True
    client.app.state.print_queue = queue

    response = client.delete(f"{PRINT_JOBS}/{job['id']}")

    # API §8.8 cancels the job this service publishes, and the scheduler is asked to
    # stop the copy it holds, named by the id the tracking table recorded.
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert cancelled.asked == [41]


def test_cancelling_a_job_the_printer_does_not_hold_yet_sends_nothing(
    client: TestClient,
) -> None:
    cancelled = _Cancelled()
    queue, _ = _queue(client, cancel=cancelled)
    client.app.state.print_queue = queue
    job = _submit(client)

    response = client.delete(f"{PRINT_JOBS}/{job['id']}")

    # The job never reached the printer, so there is no scheduler-side id to name and
    # no request to make.
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert cancelled.asked == []


def test_a_scheduler_that_refuses_the_cancellation_does_not_change_the_answer(
    client: TestClient,
) -> None:
    cancelled = _Cancelled(cups.CupsUnavailable("no CUPS server answered"))
    queue, _ = _queue(
        client,
        submit=_Printed(printer_job_id=41),
        track=_Tracked("processing"),
        cancel=cancelled,
    )
    job = _submit(client)
    assert queue.run_once() is True
    client.app.state.print_queue = queue

    response = client.delete(f"{PRINT_JOBS}/{job['id']}")

    # §8.8 publishes no answer for a scheduler that will not stop the job, so the
    # cancellation the resource reports stands and the printer keeps what it holds.
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert cancelled.asked == [41]


def test_a_job_cancelled_during_its_submission_stops_the_created_job(
    client: TestClient,
) -> None:
    app = client.app
    cancelled = _Cancelled()
    submitted: list[str] = []

    def submit_while_cancelled(printer_id: str, document: bytes, **options: Any) -> int:
        # The client cancels while the scheduler is taking the document, so the id the
        # answer names arrives after the job stopped and is never recorded.
        app.state.print_jobs.transition(submitted[0], "cancelled")
        return 41

    queue, _ = _queue(client, submit=submit_while_cancelled, cancel=cancelled)
    job = _submit(client)
    submitted.append(job["id"])

    assert queue.run_once() is True

    assert app.state.print_jobs.get(job["id"]).status == "cancelled"
    assert app.state.print_jobs.tracked(job["id"]) is None
    # The id arrived too late to be recorded, so the queue stops the job the scheduler
    # just created rather than leaving it to print.
    assert cancelled.asked == [41]
