"""Rendering the queued render jobs (API §8.7, §9.1, §9.2.2 and §5.5).

A render job is accepted as `queued` and this queue is what moves it on. One job at a
time is claimed — `processing`, the status §8.7 gives a job the executor holds — its
effective document is built in the order §9.2.2 states, and it is rendered with
`renderer.output.artifact` in the format the submission was accepted with; the artifact
is stored where the output download serves it. The renderer validates the document
before it draws anything (§9.1), so an effective document that fails the published
schema raises there rather than being rendered anyway.

A job that cannot be rendered becomes `failed` with the §5.5 `error` the job resource
carries, and a job cancelled while it renders keeps `cancelled`: the lifecycle refuses
the completion, and the cancellation that got there first is the answer.

The queue belongs to the application. `create_app` starts it on startup and stops it on
shutdown, so a served deployment executes what it accepts; nothing here is a route,
because §8.7 publishes no operation that triggers a job. `run_once` renders one job
without waiting on the thread, which is how the tests drive it.

Print jobs are not executed here: §8.8's `printing` step is the Printing subsystem's
transport, so a print job stays `queued` until that exists.
"""

from __future__ import annotations

import base64
import copy
import re
import threading
from collections.abc import Callable
from typing import Any

import renderer.output
from backend import jobs as construction
from backend import storage

# API §5.5: the error types a failed job carries, drawn from the §5.2 table so a job
# reports a failure in the vocabulary the rest of the API answers with.
FAILURE_TYPES = {
    "not-found": "https://openlabelserver.org/errors/not-found",
    "validation-error": "https://openlabelserver.org/errors/validation-error",
    "internal-error": "https://openlabelserver.org/errors/internal-error",
}

# API §9.5: the asset URI a stored template names an uploaded asset by — the path this
# API serves it from, on whatever host the client uploaded through.
_ASSET_URI = re.compile(r"^(?:https?://[^/]+)?/v1/assets/(ast_[A-Za-z0-9_-]+)/content$")


class JobFailure(Exception):
    """A job that cannot be rendered, as the §5.5 `error` the job resource exposes."""

    def __init__(self, kind: str, message: str, detail: str | None = None) -> None:
        super().__init__(message)
        self.error: dict[str, Any] = {"type": FAILURE_TYPES[kind], "message": message}
        if detail is not None:
            self.error["detail"] = detail


class RenderQueue:
    """The `queued` render jobs, rendered in the order they were accepted."""

    def __init__(
        self,
        jobs: storage.JobStore,
        templates: storage.DocumentStore,
        stocks: storage.DocumentStore,
        assets: storage.AssetStore,
        *,
        render: Callable[..., bytes] = renderer.output.artifact,
    ) -> None:
        self._jobs = jobs
        self._templates = templates
        self._stocks = stocks
        self._assets = assets
        self._render = render
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> bool:
        """Render the oldest queued job; `False` when no job is queued.

        The job is claimed before it is rendered, so a job another caller claimed is
        left alone, and its terminal status is stored only if it was not cancelled
        meanwhile.
        """

        queued = [job for job in self._jobs.all() if job.status == "queued"]
        if not queued:
            return False
        job = min(queued, key=lambda stored: (stored.created_at, stored.id))
        try:
            claimed = self._jobs.transition(job.id, "processing")
        except ValueError:
            return False
        if claimed is None:
            return False
        try:
            artifact = self._render(
                self._effective(claimed), format=claimed.request["output"]["format"]
            )
        except JobFailure as failure:
            self._finished(job.id, "failed", error=failure.error)
        except ValueError as refused:
            # The renderer's own refusals — a document the schema rejects, an asset or a
            # font it cannot read, an output the backend cannot carry — all subclass it.
            self._finished(
                job.id,
                "failed",
                error={
                    "type": FAILURE_TYPES["validation-error"],
                    "message": str(refused),
                },
            )
        except Exception as error:  # noqa: BLE001 — §5.5 reports whatever stopped the job
            self._finished(
                job.id,
                "failed",
                error={
                    "type": FAILURE_TYPES["internal-error"],
                    "message": str(error) or type(error).__name__,
                },
            )
        else:
            self._finished(job.id, "completed", output=artifact)
        return True

    def start(self) -> None:
        """Render accepted jobs in the background, until `stop`."""

        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(target=self._loop, name="render-queue", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the thread after the job it holds, if any."""

        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def wake(self) -> None:
        """Ask the thread to look for work now: a job was just accepted."""

        self._wake.set()

    def _loop(self) -> None:
        """Render whatever is queued, then wait to be woken."""

        while not self._stopping.is_set():
            self._wake.wait(timeout=0.5)
            self._wake.clear()
            while not self._stopping.is_set() and self.run_once():
                pass

    def _effective(self, job: storage.StoredJob) -> dict[str, Any]:
        """The document §9.2.2 builds for `job`, with its §9.5 assets resolved.

        The document is a copy: the stored template or the submission's body is what
        the job was accepted with, and the effective document is a second one.
        """

        request = job.request
        template_id = request.get("template_id")
        if template_id is None:
            document = copy.deepcopy(request["document"])
        else:
            stored = self._templates.get(template_id)
            if stored is None:
                raise JobFailure("not-found", f'No template "{template_id}" is stored.')
            document = copy.deepcopy(stored.document)
        stock_id = request.get("stock_id")
        if stock_id is not None:
            stock = self._stocks.get(stock_id)
            if stock is None:
                raise JobFailure("not-found", f'No stock "{stock_id}" is stored.')
            document = construction.effective(document, stock.document)
        if "data" in request:
            document["data"] = copy.deepcopy(request["data"])
        return self._resolved(document)

    def _resolved(self, document: dict[str, Any]) -> dict[str, Any]:
        """Name this API's stored assets as the bytes the renderer reads (§9.5).

        The renderer reads a data URI or a path and never the network, so the artifact
        cannot depend on a fetch; an asset URI this API serves is resolved here, in
        process, into the data URI that carries the stored bytes.
        """

        for asset in document.get("assets") or []:
            asset["source"] = self._data_uri(asset["source"])
        for font in document.get("fonts") or []:
            for variant in font.get("variants") or []:
                variant["source"] = self._data_uri(variant["source"])
        return document

    def _data_uri(self, source: str) -> str:
        """`source` as a data URI when it names a stored asset, and otherwise as sent."""

        matched = _ASSET_URI.match(source.strip())
        if matched is None:
            return source
        asset_id = matched.group(1)
        stored = self._assets.get(asset_id)
        if stored is None:
            raise JobFailure("not-found", f'No asset "{asset_id}" is stored.')
        encoded = base64.b64encode(stored.content).decode("ascii")
        return f"data:{stored.content_type};base64,{encoded}"

    def _finished(self, job_id: str, status: str, **outcome: Any) -> None:
        """Store a job's terminal status, unless it was cancelled while it rendered."""

        try:
            self._jobs.transition(job_id, status, **outcome)
        except ValueError:
            # §8.7 makes a terminal status final, so a job cancelled mid-render keeps
            # `cancelled` rather than being completed by the executor that lost it.
            pass
