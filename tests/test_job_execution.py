"""Tests for the render job queue in `backend/execution.py` (API §5.5, §8.7, §9.1).

The queue renders a job the application accepted and stores the artifact the output
download serves, and a job it cannot render becomes `failed` with the §5.5 `error` the
job resource carries. Most tests stop the queue thread and render one job at a time, so
what they assert does not depend on when the thread happened to run.
"""

from __future__ import annotations

import json
import re
import sys
import time
import zlib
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
STOCK = (
    ROOT / "tests" / "conformance" / "fixtures" / "stockspec" / "valid" / "generic_3x7.json"
)
JOB_COLLECTION = "/v1/render-jobs"
TERMINAL = ("completed", "failed", "cancelled")


def _document(
    template_id: str = TEMPLATE, path: Path = RENDER_DOCUMENT
) -> dict[str, Any]:
    """A published valid RenderSpec under the identity this module stores."""

    document = json.loads(path.read_text(encoding="utf-8"))
    document["id"] = template_id
    return document


def _stock(stock_id: str = "execution-stock") -> dict[str, Any]:
    """The published valid StockSpec under the identity these tests store."""

    document = json.loads(STOCK.read_text(encoding="utf-8"))
    document["metadata"]["id"] = stock_id
    return document


def _media_box_mm(pdf: bytes) -> tuple[float, float]:
    """The page size a rendered PDF declares, in millimetres."""

    match = re.search(rb"/MediaBox \[0 0 ([0-9.]+) ([0-9.]+)\]", pdf)
    assert match is not None
    return float(match.group(1)) * 25.4 / 72.0, float(match.group(2)) * 25.4 / 72.0


def _painted_text(pdf: bytes) -> int:
    """How many text objects the first content stream of a rendered PDF paints."""

    start = pdf.index(b"stream\n") + len(b"stream\n")
    end = pdf.index(b"\nendstream", start)
    body = pdf[start:end]
    if b"/FlateDecode" in pdf[:start]:
        body = zlib.decompress(body)
    return body.count(b" Tj")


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


def test_a_stock_page_replaces_the_template_page_before_rendering() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        template, stock = _document(), _stock()
        assert template["page"] != stock["page"]
        assert client.post("/v1/templates", json=template).status_code == 201
        assert client.post("/v1/stocks", json=stock).status_code == 201
        # AJ-101: the template's page differs from the stock's, so the artifact says
        # which one the effective document carried, and the job's data is what paints.
        job = client.post(
            JOB_COLLECTION,
            json={"template_id": TEMPLATE, "stock_id": "execution-stock", "data": [{}, {}]},
        ).json()

        assert app.state.render_queue.run_once() is True

        assert client.get(f"{JOB_COLLECTION}/{job['id']}").json()["status"] == "completed"
        pdf = client.get(f"{JOB_COLLECTION}/{job['id']}/output").content
        width, height = _media_box_mm(pdf)
        assert abs(width - stock["page"]["width"]) <= 0.01
        assert abs(height - stock["page"]["height"]) <= 0.01
        assert _painted_text(pdf) == 2


def test_a_named_stock_discards_the_templates_inline_stock() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        template, stock = _document(), _stock()
        # AJ-102: a 2 x 2 inline grid cannot hold five records on one page, so the
        # artifact reports whether the inline stock or the named one was translated.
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
        assert client.post("/v1/templates", json=template).status_code == 201
        assert client.post("/v1/stocks", json=stock).status_code == 201
        job = client.post(
            JOB_COLLECTION,
            json={
                "template_id": TEMPLATE,
                "stock_id": "execution-stock",
                "data": [{}, {}, {}, {}, {}],
            },
        ).json()

        assert app.state.render_queue.run_once() is True

        assert client.get(f"{JOB_COLLECTION}/{job['id']}").json()["status"] == "completed"
        pdf = client.get(f"{JOB_COLLECTION}/{job['id']}/output").content
        width, height = _media_box_mm(pdf)
        assert abs(width - stock["page"]["width"]) <= 0.01
        assert abs(height - stock["page"]["height"]) <= 0.01
        assert re.search(rb"/Count 1\b", pdf)
        assert _painted_text(pdf) == 5


def test_a_round_named_stock_clips_the_rendered_label_shape() -> None:
    app = main.create_app()
    with TestClient(app) as client:
        app.state.render_queue.stop()
        template = {
            "renderspec": "1.0",
            "id": TEMPLATE,
            "name": "Round Label Bleed",
            "page": {"width": 50.8, "height": 50.8},
            "layers": [
                {
                    "id": "base",
                    "name": "Base",
                    "objects": [
                        {
                            "id": "bleed",
                            "type": "rect",
                            "x": 0.0,
                            "y": 0.0,
                            "width": 50.8,
                            "height": 50.8,
                            "fill_color": "#000000",
                        }
                    ],
                }
            ],
        }
        stock = {
            "stockspec": "1.0",
            "metadata": {"id": "round-stock", "name": "Round Stock"},
            "page": {"width": 70.8, "height": 70.8},
            "label": {"width": 50.8, "height": 50.8, "shape": "round"},
            "grid": {"rows": 1, "columns": 1},
            "margins": {"left": 10.0, "top": 10.0, "right": 10.0, "bottom": 10.0},
            "pitch": {"horizontal": 50.8, "vertical": 50.8},
        }
        assert client.post("/v1/templates", json=template).status_code == 201
        assert client.post("/v1/stocks", json=stock).status_code == 201
        job = client.post(
            JOB_COLLECTION,
            json={"template_id": TEMPLATE, "stock_id": "round-stock", "data": [{}]},
        ).json()

        assert app.state.render_queue.run_once() is True

        assert client.get(f"{JOB_COLLECTION}/{job['id']}").json()["status"] == "completed"
        pdf = client.get(f"{JOB_COLLECTION}/{job['id']}/output").content
        start = pdf.index(b"stream\n") + len(b"stream\n")
        end = pdf.index(b"\nendstream", start)
        content = zlib.decompress(pdf[start:end])
        assert b"re W n" not in content
        assert b" c\n" in content
        assert b"W n" in content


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
