"""Executing the queued render jobs and print jobs (API §8.7, §8.8, §9.4).

A render job is accepted as `queued` and the render queue is what moves it on. One job
at a time is claimed — `processing`, the status §8.7 gives a job the executor holds —
its effective document is built in the order §9.2.2 states, and it is rendered with
`renderer.output.artifact` in the format the submission was accepted with; the artifact
is stored where the output download serves it. The renderer validates the document
before it draws anything (§9.1), so an effective document that fails the published
schema raises there rather than being rendered anyway.

A print job takes the longer path §8.8 publishes. Its document is built the same way and
rendered in the format it declares, with the CalibrationSpec Section 7 transform of the
profile the submission settled composed into the plan after layout and before emission —
`renderer.output.artifact` applies it where the artifact is written, so the emitted
coordinates are the calibrated ones rather than a second pass over the bytes — and the
document is then submitted to the printer's queue with IPP `Print-Job`
(`printing/cups.py`). Its status follows the section: `rendering` while the document is
produced, `printing` while the scheduler holds it, and `completed`, `failed` or
`cancelled` once the scheduler reports how it ended. The scheduler's job id is kept
beside the job (`print_job_tracking`), because §8.8 publishes no field for it, and
progress follows the share of the impressions the scheduler states rather than a
percentage this service would have to invent.

A job that cannot be rendered or submitted becomes `failed` with the §5.5 `error` the
job resource carries, and a job cancelled while it runs keeps `cancelled`: the lifecycle
refuses the completion, and the cancellation that got there first is the answer. The
cancellation reaches the printer too: `PrintQueue.cancel` stores §8.8's terminal status
and then asks the scheduler to cancel the job `print_job_tracking` names, so a job the
printer had already taken stops there rather than only here. A job that had not reached
the printer yet has no id to name, so nothing is sent; a scheduler that refuses or
cannot be reached leaves the stored cancellation alone, because §8.8 publishes no answer
for it.

The queues belong to the application. `create_app` starts them on startup and stops them
on shutdown, so a served deployment executes what it accepts; nothing here is a route,
because neither section publishes an operation that triggers a job. `run_once` executes
the oldest queued job of its own table without waiting on the thread, which is how the
tests drive it.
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
from backend import metrics, storage
from printing import calibration, cups, ipp

# API §5.5: the error types a failed job carries, drawn from the §5.2 table so a job
# reports a failure in the vocabulary the rest of the API answers with.
FAILURE_TYPES = {
    "not-found": "https://openlabelserver.org/errors/not-found",
    "validation-error": "https://openlabelserver.org/errors/validation-error",
    "internal-error": "https://openlabelserver.org/errors/internal-error",
    "service-unavailable": "https://openlabelserver.org/errors/service-unavailable",
}

# API §8.7 and §8.8: the media type a job's output is served or submitted as. The
# renderer's two formats are the API's two output formats, so one table names both.
OUTPUT_MEDIA_TYPES = {"pdf": "application/pdf", "postscript": "application/postscript"}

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


class EffectiveDocument:
    """What a job renders: the document §9.2.2 builds, with its §9.5 assets resolved.

    The document is a copy: the stored template or the submission's body is what the
    job was accepted with, and the effective document is a second one.
    """

    def __init__(
        self,
        templates: storage.DocumentStore,
        stocks: storage.DocumentStore,
        assets: storage.AssetStore,
    ) -> None:
        self._templates = templates
        self._stocks = stocks
        self._assets = assets

    def build(self, request: dict[str, Any]) -> dict[str, Any]:
        """Build the effective document for one job's stored `request`."""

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

    def label_shape(self, request: dict[str, Any]) -> tuple[str, float] | None:
        """The named stock's label shape and corner radius, when it is not a rectangle.

        API §9.2.1 deliberately does not translate `label.shape` into RenderSpec, so
        the shape stays here as an internal rendering parameter and is not added to
        the effective document or its schema.
        """

        stock_id = request.get("stock_id")
        if stock_id is None:
            return None
        stored = self._stocks.get(stock_id)
        if stored is None:
            return None
        label = stored.document.get("label") or {}
        shape = str(label.get("shape") or "rectangle")
        if shape == "rectangle":
            return None
        return shape, float(label.get("corner_radius") or 0.0)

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


class JobQueue:
    """One job table's queue: its oldest `queued` job at a time, in a background thread."""

    def __init__(
        self,
        jobs: storage.JobStore,
        *,
        name: str,
        kind: str,
        running_statuses: tuple[str, ...],
    ) -> None:
        self._jobs = jobs
        self._name = name
        self._kind = kind
        self._running_statuses = running_statuses
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def report(self) -> None:
        """Publish this queue's waiting and running job counts as gauges."""

        jobs = self._jobs.all()
        queued = sum(1 for job in jobs if job.status == storage.JOB_QUEUED)
        running = sum(1 for job in jobs if job.status in self._running_statuses)
        metrics.job_queue_state(self._kind, queued, running)

    def run_once(self) -> bool:
        """Execute the oldest queued job; `False` when no job is queued."""

        raise NotImplementedError

    def start(self) -> None:
        """Execute accepted jobs in the background, until `stop`."""

        if self._thread is not None:
            return
        self._stopping.clear()
        self.report()
        self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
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
        """Execute whatever is queued, then wait to be woken."""

        while not self._stopping.is_set():
            self._wake.wait(timeout=0.5)
            self._wake.clear()
            while not self._stopping.is_set() and self.run_once():
                pass

    def _claimed(self, job_id: str, status: str) -> storage.StoredJob | None:
        """Move a job to `status`, or `None` when its lifecycle or another claim refused."""

        try:
            return self._jobs.transition(job_id, status)
        except ValueError:
            return None

    def _failed(self, job_id: str, error: Exception) -> None:
        """Store `error` as the §5.5 failure it makes of the job.

        A `JobFailure` already carries the body the resource exposes; the renderer's
        own refusals subclass `ValueError` (§9.1's validation and the output backend's
        limits), and anything else is reported as the internal failure it is.
        """

        if isinstance(error, JobFailure):
            self._finished(job_id, "failed", error=error.error)
        elif isinstance(error, ValueError):
            self._finished(
                job_id,
                "failed",
                error={"type": FAILURE_TYPES["validation-error"], "message": str(error)},
            )
        else:
            self._finished(
                job_id,
                "failed",
                error={
                    "type": FAILURE_TYPES["internal-error"],
                    "message": str(error) or type(error).__name__,
                },
            )

    def _finished(self, job_id: str, status: str, **outcome: Any) -> None:
        """Store a job's terminal status, unless it was cancelled while it ran.

        A completed or failed status is the one that records the job's terminal
        metric, so a job cancelled mid-run — whose transition is refused — is not
        counted as completed or failed.
        """

        try:
            stored = self._jobs.transition(job_id, status, **outcome)
        except ValueError:
            # A terminal status is final (§8.7, §8.8), so a job cancelled mid-run keeps
            # `cancelled` rather than being completed by the queue that lost it.
            return
        if stored is not None and stored.completed_at is not None:
            metrics.job_finished(self._kind, status, stored.created_at, stored.completed_at)


class RenderQueue(JobQueue):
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
        super().__init__(
            jobs, name="render-queue", kind=metrics.RENDER, running_statuses=("processing",)
        )
        self._documents = EffectiveDocument(templates, stocks, assets)
        self._render = render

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
        claimed = self._claimed(job.id, "processing")
        if claimed is None:
            return False
        self.report()
        try:
            document = self._documents.build(claimed.request)
            shape = self._documents.label_shape(claimed.request)
            options = {} if shape is None else {
                "label_shape": shape[0],
                "corner_radius": shape[1],
            }
            artifact = self._render(
                document,
                format=claimed.request["output"]["format"],
                **options,
            )
        except Exception as error:  # noqa: BLE001 — §5.5 reports whatever stopped the job
            self._failed(job.id, error)
        else:
            self._finished(job.id, "completed", output=artifact)
        finally:
            self.report()
        return True


class PrintQueue(JobQueue):
    """The `queued` print jobs: rendered, submitted, then followed on the printer."""

    def __init__(
        self,
        jobs: storage.JobStore,
        templates: storage.DocumentStore,
        stocks: storage.DocumentStore,
        calibrations: storage.DocumentStore,
        assets: storage.AssetStore,
        *,
        render: Callable[..., bytes] = renderer.output.artifact,
        submit: Callable[..., int | None] | None = None,
        track: Callable[[int], cups.PrinterJob | None] | None = None,
        cancel: Callable[[int], bool] | None = None,
    ) -> None:
        super().__init__(
            jobs,
            name="print-queue",
            kind=metrics.PRINT,
            running_statuses=("rendering", "printing"),
        )
        self._documents = EffectiveDocument(templates, stocks, assets)
        self._calibrations = calibrations
        self._render = render
        self._submit = submit or _submit_to_environment
        self._track_printer = track or _track_to_environment
        self._cancel_printer = cancel or _cancel_to_environment

    def run_once(self) -> bool:
        """Advance what the scheduler holds, or start the oldest queued job.

        A job the scheduler has is followed before another is started, so a queue's
        jobs print in the order they were accepted. The job is claimed as `rendering`
        before its document is produced, so a failed render is a fact of that step,
        and `printing` is claimed before the scheduler is asked, so the status says
        which step the job is in while it is in it.
        """

        try:
            jobs = self._jobs.all()
            printing = [job for job in jobs if job.status == "printing"]
            for job in printing:
                self._track(job)
            if printing:
                jobs = self._jobs.all()
                if any(job.status == "printing" for job in jobs):
                    return False
            queued = [job for job in jobs if job.status == "queued"]
            if not queued:
                return False
            job = min(queued, key=lambda stored: (stored.created_at, stored.id))
            claimed = self._claimed(job.id, "rendering")
            if claimed is None:
                return False
            self.report()
            try:
                document, media_type = self._printable(claimed.request)
            except Exception as error:  # noqa: BLE001 — §5.5 reports whatever stopped the job
                self._failed(job.id, error)
            else:
                self._printing(job.id, document, media_type)
            return True
        finally:
            self.report()

    def _printable(self, request: dict[str, Any]) -> tuple[bytes, str]:
        """The calibrated document this job submits, and the media type it is.

        The format is the effective document's own `output`, because §8.8's submission
        publishes no `output` option to name one with — the render queue reads the
        submission's, and this is the one place the two paths differ on purpose.

        The calibration profile is the one the submission settled, applied as
        CalibrationSpec Section 7 states: after layout resolution and before emission,
        with its `scope` deciding whether the transform is read against the page or
        against each label cell. A profile disabled since submission applies nothing
        (Section 9.8), and one that is gone is the failure it is.
        """

        document = self._documents.build(request)
        requested = str((document.get("output") or {}).get("format") or "pdf")
        if requested not in OUTPUT_MEDIA_TYPES:
            raise JobFailure(
                "validation-error", f"output format {requested!r} is not one the API serves"
            )
        profile = self._profile(request.get("calibration_id"))
        transform: tuple[float, ...] | None = None
        per_label = False
        if profile is not None and calibration.is_enabled(profile):
            transform = calibration.matrix(profile.get("transform"))
            per_label = (profile.get("scope") or "page") == "label"
        shape = self._documents.label_shape(request)
        options = {} if shape is None else {
            "label_shape": shape[0],
            "corner_radius": shape[1],
        }
        artifact = self._render(
            document,
            format=requested,
            transform=transform,
            per_label=per_label,
            **options,
        )
        return artifact, OUTPUT_MEDIA_TYPES[requested]

    def _profile(self, calibration_id: str | None) -> dict[str, Any] | None:
        """The stored CalibrationSpec profile a job prints with, or `None` for identity."""

        if calibration_id is None:
            return None
        stored = self._calibrations.get(calibration_id)
        if stored is None:
            raise JobFailure(
                "not-found", f'No calibration profile "{calibration_id}" is stored.'
            )
        return stored.document

    def _printing(self, job_id: str, document: bytes, media_type: str) -> None:
        """Ask the printer to take `document`, and finish the job once it has."""

        claimed = self._claimed(job_id, "printing")
        if claimed is None:
            return
        request = claimed.request
        try:
            printer_job_id = self._submit(
                request["printer_id"],
                document,
                document_format=media_type,
                copies=request.get("copies"),
            )
        except Exception as error:  # noqa: BLE001 — §5.5 reports whatever stopped the job
            self._finished(job_id, "failed", error=_printer_error(error))
        else:
            if printer_job_id is None:
                # A scheduler that names no job leaves nothing to follow, so the
                # submission is the last fact this service has.
                self._finished(job_id, "completed")
            elif self._jobs.identify(job_id, printer_job_id) is None:
                # The job was cancelled while its submission was in flight, so the id
                # arrived after it stopped and was not recorded; the job the scheduler
                # just created is the one that cancellation had no way to name.
                self._stop_printer(printer_job_id)

    def cancel(self, job_id: str) -> storage.StoredJob | None:
        """Cancel a job here and, when the scheduler holds it, there too (§8.8).

        The lifecycle decides first, and the status it stores is the one the route
        publishes; the scheduler is then asked to cancel the job `print_job_tracking`
        names. A job that had not been accepted by the printer has no id to name, so
        nothing is sent, and a scheduler that refuses or cannot be reached leaves the
        stored cancellation because §8.8 publishes no answer for it.
        """

        printer_job_id = self._jobs.tracked(job_id)
        cancelled = self._jobs.transition(job_id, "cancelled")
        if cancelled is None:
            return None
        self.report()
        if printer_job_id is not None:
            self._stop_printer(printer_job_id)
        return cancelled

    def _stop_printer(self, printer_job_id: int) -> None:
        """Ask the scheduler to cancel a job it holds, without failing the caller.

        §8.8 publishes no answer for a scheduler that will not stop the job, so the
        cancellation this service already stored is what the resource reports; the
        printer keeps the job when the scheduler is unreachable or refuses.
        """

        try:
            self._cancel_printer(printer_job_id)
        except (cups.CupsError, ipp.IppError):
            pass

    def _track(self, job: storage.StoredJob) -> None:
        """Follow one `printing` job on the scheduler, and finish it when it ends."""

        printer_job_id = self._jobs.tracked(job.id)
        if printer_job_id is None:
            self._finished(
                job.id,
                "failed",
                error={
                    "type": FAILURE_TYPES["internal-error"],
                    "message": "the print queue holds no printer-side job to follow",
                },
            )
            return
        try:
            tracked = self._track_printer(printer_job_id)
        except cups.CupsUnavailable:
            # The scheduler is not answering for the moment; the job it holds is still
            # printing there, so the next pass asks again.
            return
        except (cups.CupsError, ipp.IppError) as error:
            self._finished(job.id, "failed", error=_printer_error(error))
            return
        if tracked is None:
            self._finished(
                job.id,
                "failed",
                error={
                    "type": FAILURE_TYPES["not-found"],
                    "message": f"the scheduler no longer reports printer job {printer_job_id}",
                },
            )
            return
        progress = _tracked_progress(tracked)
        if progress is not None:
            self._jobs.advance(job.id, progress=progress)
        if tracked.state == "completed":
            self._finished(job.id, "completed")
        elif tracked.state == "canceled":
            self._finished(job.id, "cancelled")
        elif tracked.state == "aborted":
            self._finished(
                job.id,
                "failed",
                error={
                    "type": FAILURE_TYPES["service-unavailable"],
                    "message": "the printer aborted the job",
                },
            )


def _printer_error(error: Exception) -> dict[str, Any]:
    """The §5.5 error a printer that would not take the document earns.

    A queue the scheduler no longer has is the `not-found` a submission naming an
    unknown printer answers; anything else — nothing answering, or a document the
    printer refuses — is the `service-unavailable` a dependency that did not take the
    job earns (§5.2 names CUPS there).
    """

    if (
        isinstance(error, cups.CupsStatusError)
        and error.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND
    ):
        return {"type": FAILURE_TYPES["not-found"], "message": str(error)}
    return {
        "type": FAILURE_TYPES["service-unavailable"],
        "message": str(error) or type(error).__name__,
    }


def _tracked_progress(job: cups.PrinterJob) -> int | None:
    """The percentage the scheduler's counts state, or `None` when it states no total.

    RFC 8011 5.3.17.2 makes `job-impressions` the job's total size and
    `job-impressions-completed` its progress counter; a percentage needs both, and a
    printer need not report the total. A total that is absent or not positive states
    no share, so progress is left where it was rather than manufactured. The counter
    is held below 100 until the job itself reports `completed`.
    """

    total = job.impressions
    completed = job.impressions_completed
    if total is None or completed is None or total <= 0:
        return None
    return max(0, min(99, completed * 100 // total))


def _submit_to_environment(
    printer_id: str,
    document: bytes,
    *,
    document_format: str,
    copies: int | None = None,
) -> int | None:
    """Submit with the client the deployment's `CUPS_SERVER` configures (§8.9).

    A client per job rather than the one the routes ask for discovery: a client owns
    the request id of its next message, and this runs on the queue's own thread.
    """

    return cups.CupsClient.from_environment().submit_job(
        printer_id, document, document_format=document_format, copies=copies
    )


def _track_to_environment(printer_job_id: int) -> cups.PrinterJob | None:
    """Ask the configured scheduler for the job it holds; `None` when it has none."""

    return cups.CupsClient.from_environment().get_job(printer_job_id)


def _cancel_to_environment(printer_job_id: int) -> bool:
    """Ask the configured scheduler to stop a job it holds; `False` when it cannot."""

    return cups.CupsClient.from_environment().cancel_job(printer_job_id)
