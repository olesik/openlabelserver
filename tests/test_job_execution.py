"""Tests for the render job queue in `backend/execution.py` (API §5.5, §8.7, §9.1).

The queue renders a job the application accepted and stores the artifact the output
download serves, and a job it cannot render becomes `failed` with the §5.5 `error` the
job resource carries. Most tests stop the queue thread and render one job at a time, so
what they assert does not depend on when the thread happened to run.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main  # noqa: E402

RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)
# The valid fixture `minimal_valid` carries opacity, which PostScript cannot, so the
# PostScript case uses a document the backend can carry.
POSTSCRIPT_DOCUMENT = ROOT / "specs" / "renderspec" / "examples" / "simple_label.json"
TEMPLATE = "execution-template"
POSTSCRIPT_TEMPLATE = "execution-postscript"
JOB_COLLECTION = "/v1/render-jobs"
TERMINAL = ("completed", "failed", "cancelled")


def _document(
    template_id: str = TEMPLATE, path: Path = RENDER_DOCUMENT
) -> dict[str, Any]:
    """A published valid RenderSpec under the identity this module stores."""

    document = json.loads(path.read_text(encoding="utf-8"))
    document["id"] = template_id
    return document


def test_the_queue_renders_a_queued_job_into_the_file_it_serves() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        client.post("/v1/templates", json=_document())
        job = client.post(JOB_COLLECTION, json={"template_id": TEMPLATE}).json()

        assert app.state.render_queue.run_once() is True

        stored = client.get(f"{JOB_COLLECTION}/{job['id']}").json()
        download = client.get(f"{JOB_COLLECTION}/{job['id']}/output")
        assert stored["status"] == "completed"
        assert stored["progress"] == 100
        assert download.status_code == 200
        assert download.headers["content-type"] == "application/pdf"
        assert download.content.startswith(b"%PDF-")


def test_the_queue_renders_the_format_the_submission_asked_for() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        client.post(
            "/v1/templates", json=_document(POSTSCRIPT_TEMPLATE, POSTSCRIPT_DOCUMENT)
        )
        job = client.post(
            JOB_COLLECTION,
            json={"template_id": POSTSCRIPT_TEMPLATE, "output": {"format": "postscript"}},
        ).json()

        assert app.state.render_queue.run_once() is True

        download = client.get(f"{JOB_COLLECTION}/{job['id']}/output")
        assert download.headers["content-type"] == "application/postscript"
        assert download.content.startswith(b"%!PS")


def test_a_format_the_renderer_cannot_carry_fails_with_its_reason() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        client.post("/v1/templates", json=_document())
        # `minimal_valid` carries opacity, and PostScript has no transparency.
        job = client.post(
            JOB_COLLECTION,
            json={"template_id": TEMPLATE, "output": {"format": "postscript"}},
        ).json()

        assert app.state.render_queue.run_once() is True

        failed = client.get(f"{JOB_COLLECTION}/{job['id']}").json()
        assert failed["status"] == "failed"
        assert failed["error"]["type"] == (
            "https://openlabelserver.org/errors/validation-error"
        )
        assert "transparency" in failed["error"]["message"]


def test_two_jobs_of_one_document_hold_the_same_bytes() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        client.post("/v1/templates", json=_document())
        jobs = [
            client.post(JOB_COLLECTION, json={"template_id": TEMPLATE}).json()
            for _ in range(2)
        ]

        for _ in jobs:
            assert app.state.render_queue.run_once() is True

        downloads = [
            client.get(f"{JOB_COLLECTION}/{job['id']}/output").content for job in jobs
        ]
        # §9.1 and RS-119: the same effective document renders the same artifact.
        assert downloads[0] == downloads[1]


def test_a_job_that_cannot_render_carries_the_error_the_resource_exposes() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        # A submission is stored as sent, so §9.1's validation is the renderer's.
        job = client.post(JOB_COLLECTION, json={"document": {"renderspec": "1.0"}}).json()

        assert app.state.render_queue.run_once() is True

        failed = client.get(f"{JOB_COLLECTION}/{job['id']}").json()
        assert failed["status"] == "failed"
        assert failed["error"]["type"] == "https://openlabelserver.org/errors/validation-error"
        assert failed["error"]["message"]
        # A failed job holds no file, so the download answers the §8.7 `409`.
        assert client.get(f"{JOB_COLLECTION}/{job['id']}/output").status_code == 409


def test_a_job_naming_a_template_nothing_stored_fails_as_not_found() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        job = client.post(JOB_COLLECTION, json={"template_id": "absent-template"}).json()

        assert app.state.render_queue.run_once() is True

        failed = client.get(f"{JOB_COLLECTION}/{job['id']}").json()
        assert failed["status"] == "failed"
        assert failed["error"]["type"] == "https://openlabelserver.org/errors/not-found"
        assert "absent-template" in failed["error"]["message"]


def test_the_started_queue_renders_an_accepted_job() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        client.post("/v1/templates", json=_document())
        job = client.post(JOB_COLLECTION, json={"template_id": TEMPLATE}).json()

        deadline = time.monotonic() + 10
        status = "queued"
        while status not in TERMINAL and time.monotonic() < deadline:
            status = client.get(f"{JOB_COLLECTION}/{job['id']}").json()["status"]
            time.sleep(0.02)
        assert status == "completed"
