"""CUPS printer discovery and job submission over IPP (API §8.9 and §8.8).

API §8.9's printers are the queues a CUPS server reports, so discovery asks the
server `CUPS_SERVER` names for its queues (`CUPS-Get-Printers`, the CUPS extension
that answers with each queue's attributes) and asks one queue for its own
attributes (`Get-Printer-Attributes`), then maps the answer onto the fields the
published `Printer` resource defines. The endpoint is the standard variable the
Compose files already pass, so discovery adds no setting of its own.

The mapping is literal, because the specification leaves no room for a guess:
`printer-name` is the `id`, `printer-info` the `name`, `printer-state` one of
`idle`, `processing`, `stopped` or `unknown`, and `printer-is-accepting-jobs` the
flag. CUPS reports make and model as the single `printer-make-and-model` string,
so it is carried whole: dividing it into the API's `make` and `model` would be a
split no specification authorizes, and the §8.9 route decides what to do with it.
A queue found on a CUPS scheduler is `connection: cups`.

API §8.9's `PrinterCapabilities` is the same answer's other half, and it maps as
literally: `printer-resolution-supported` is `resolutions`, `color-supported` is
`color_supported`, and `sides-supported` says whether any mode is two-sided, which
is what `duplex_supported` publishes. `media-ready` is `media_sizes`, whose
millimetre dimensions a PWG 5101.1 media name states itself (`iso_a4_210x297mm`),
so the size is read from the name instead of a table kept beside it.

API §8.8's print jobs go to one of those queues. `CupsClient.submit_job` sends a
rendered document with the standard `Print-Job` operation, which carries the file in
the message body after the attributes; the answer says whether the scheduler took it,
and it answers the printer's job id too, which `submit_job` returns. That id is the
scheduler's, not a member of §8.8's resource, so it is the caller's to keep beside the
job rather than publish. The media type the protocol requires a client to state is the
caller's to know: reading a document to guess one would be a guess, and nothing here
renders one.

A queue's history is the jobs it has held, read with the standard `Get-Jobs`
operation. `CupsClient.get_jobs` asks one queue for the selection RFC 8011 4.2.6.1.1
defines — `completed` is the finished history, covering `completed`, `canceled` and
`aborted` jobs — and maps each job group onto a `PrinterJob`: its id, name, state and
the moment it ended. API §8.8 publishes no operation that serves a printer's job
list, so the history is read here rather than reported on a resource.

A job the scheduler holds is stopped with the standard `Cancel-Job` operation
(RFC 8011 4.3.3), which names the job by its URI the way `Get-Job-Attributes` reads
it. The answer decides whether anything was left to stop: a job the scheduler no
longer has, and one it will not cancel because it has already finished, are both
`False` rather than failures, since nothing prints after either.

A queue is stopped and started with the standard `Pause-Printer` and `Resume-Printer`
operations (RFC 8011 4.2.7 and 4.2.8). A paused queue keeps the jobs it holds and stops
printing them; resuming lets the scheduler print them again. Nothing here clears a
queue: `Purge-Jobs` is deprecated in RFC 8011 and destroys the history `get_jobs` reads,
and whether new jobs are accepted is the read-only `printer-is-accepting-jobs`
attribute RFC 3380 defines, which only a CUPS extension sets.

A scheduler may require the caller to authenticate. RFC 8011 makes Pause-Printer and
Resume-Printer operator operations (4.2.7, 4.2.8), so CUPS asks for an administrator's
credential before it pauses or resumes a queue. `CupsClient` takes an optional HTTP
Basic username and password (RFC 7617) and sends that credential on every request, and
sends none when it was given neither; a Basic credential travels unencrypted, so it
belongs on a trusted link such as the loopback the tests use.

IPP over HTTP (RFC 8010, RFC 8011) is the protocol, spoken with the standard
library, so there is no CUPS binding and no vendor SDK (AGENTS.md).
"""

from __future__ import annotations

import base64
import http.client
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from printing import ipp

# The CUPS convention for naming the server a client queries, and the endpoint a
# client uses when it is unset.
SERVER_VARIABLE = "CUPS_SERVER"
DEFAULT_SERVER = "localhost:631"
DEFAULT_PORT = 631
DEFAULT_TIMEOUT = 10.0
# A submission carries a whole document rather than an attribute list, so the answer
# takes as long as the scheduler needs to read it; ten seconds is a query's patience,
# not a print job's.
DEFAULT_SUBMISSION_TIMEOUT = 60.0

# IPP over HTTP: one resource, one POST, the message as the body (RFC 8011 4).
IPP_PATH = "/"
IPP_CONTENT_TYPE = "application/ipp"

# The printer attributes §8.9's fields come from, and nothing else: a server
# answers what it is asked for, so an attribute nothing maps never arrives.
REQUESTED_ATTRIBUTES = (
    "printer-name",
    "printer-info",
    "printer-make-and-model",
    "printer-state",
    "printer-is-accepting-jobs",
)

# The attributes §8.9's `PrinterCapabilities` is read from, asked for on their own
# so one request answers the capability set and nothing beside it.
CAPABILITY_ATTRIBUTES = (
    "media-ready",
    "printer-resolution-supported",
    "color-supported",
    "sides-supported",
)

# The job attributes a history record is read from, asked for on their own so one
# answer carries the record and nothing beside it.
JOB_ATTRIBUTES = ("job-id", "job-name", "job-state", "time-at-completed")
# The attributes one scheduler-held job is followed by: its state, and the counts
# RFC 8011 5.3.17.2 defines as a job's total impressions and those completed.
JOB_TRACK_ATTRIBUTES = (
    "job-id",
    "job-state",
    "job-impressions",
    "job-impressions-completed",
    "time-at-completed",
)

# RFC 8011 4.2.6.1.1 names every selection `Get-Jobs` accepts, and this module sends
# no other. `completed` is the scheduler's finished history, which covers `completed`,
# `canceled` and `aborted` jobs rather than `completed` alone.
WHICH_JOBS_COMPLETED = "completed"
WHICH_JOBS = (
    WHICH_JOBS_COMPLETED,
    "aborted",
    "all",
    "canceled",
    "not-completed",
    "pending",
    "pending-held",
    "processing",
    "processing-stopped",
)

# RFC 8011 4.3.7 numbers the states the `job-state` keyword names.
JOB_STATES = {
    3: "pending",
    4: "pending-held",
    5: "processing",
    6: "processing-stopped",
    7: "canceled",
    8: "aborted",
    9: "completed",
}

# §8.9 publishes the state vocabulary; IPP numbers the same three states.
STATES = {3: "idle", 4: "processing", 5: "stopped"}

# The `Printer` schema's pattern for `identifier`.
IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z0-9_.:-]+$")

# §8.9 publishes a media size in millimetres, and a PWG 5101.1 keyword states the
# size it designates in its last field (`iso_a4_210x297mm`, `na_letter_8.5x11in`).
# An inch is 25.4 mm by definition, so an inches figure converts without a choice.
MEDIA_SIZE_PATTERN = re.compile(
    r"^(?P<width>\d+(?:\.\d+)?)x(?P<height>\d+(?:\.\d+)?)(?P<unit>mm|in)$"
)
MILLIMETRES_PER_INCH = 25.4
# RFC 8011 4.1.1 numbers a resolution's units: 3 is dots per inch, 4 dots per cm.
RESOLUTION_UNIT_DPI = 3
# The keyword prefix that tells a two-sided mode from a one-sided one.
DUPLEX_KEYWORD = "two-sided"


class CupsError(Exception):
    """Discovery could not ask the CUPS server, or its answer was not usable."""


class CupsUnsupportedServer(CupsError):
    """The endpoint `CUPS_SERVER` names is one discovery cannot speak to."""


class CupsUnavailable(CupsError):
    """Nothing answered at the endpoint `CUPS_SERVER` names."""


class CupsStatusError(CupsError):
    """The server answered, and its IPP status says the request failed."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DiscoveredPrinter:
    """One queue, in the fields API §8.9 publishes for a `Printer`."""

    identifier: str
    name: str
    connection: str
    state: str
    make_and_model: str | None = None
    is_accepting_jobs: bool | None = None


@dataclass(frozen=True)
class MediaSize:
    """One `media-ready` keyword, and the size its name states when it states one."""

    name: str
    width_mm: float | None = None
    height_mm: float | None = None


@dataclass(frozen=True)
class PrinterCapabilities:
    """One queue's capabilities, in the fields API §8.9 publishes for them."""

    printer_id: str
    media_sizes: tuple[MediaSize, ...] = ()
    resolutions: tuple[int, ...] = ()
    color_supported: bool | None = None
    duplex_supported: bool | None = None


def printer_from_attributes(group: ipp.Group) -> DiscoveredPrinter | None:
    """Map one IPP printer group onto a queue, or `None` when it is not one.

    §8.9 requires `identifier` to match the published pattern, so a queue whose
    name the contract cannot carry is not a printer this API can serve; saying so
    is honest, where renaming it would invent an identifier.
    """

    identifier = group.get("printer-name")
    if not isinstance(identifier, str) or IDENTIFIER_PATTERN.match(identifier) is None:
        return None
    name = group.get("printer-info")
    accepting = group.get("printer-is-accepting-jobs")
    make_and_model = group.get("printer-make-and-model")
    return DiscoveredPrinter(
        identifier=identifier,
        name=name if isinstance(name, str) and name else identifier,
        connection="cups",
        state=STATES.get(group.get("printer-state"), "unknown"),
        make_and_model=make_and_model if isinstance(make_and_model, str) else None,
        is_accepting_jobs=accepting if isinstance(accepting, bool) else None,
    )


def media_size(name: str) -> MediaSize:
    """One `media-ready` keyword: its name, and the size the name states.

    A keyword that states no size is reported by name alone rather than given one
    no specification published, so a printer's media is neither dropped nor
    invented.
    """

    _, _, stated = name.rpartition("_")
    match = MEDIA_SIZE_PATTERN.match(stated)
    if match is None:
        return MediaSize(name=name)
    scale = MILLIMETRES_PER_INCH if match.group("unit") == "in" else 1.0
    return MediaSize(
        name=name,
        width_mm=round(float(match.group("width")) * scale, 2),
        height_mm=round(float(match.group("height")) * scale, 2),
    )


@dataclass(frozen=True)
class PrinterJob:
    """One job a queue reports, in the fields its history or tracking can state."""

    identifier: int
    name: str | None = None
    state: str = "unknown"
    completed_at: datetime | None = None
    # RFC 8011 5.3.17.2: the job's total in impressions and the completed counter.
    # A queue that states neither leaves both empty rather than supplying a guess.
    impressions: int | None = None
    impressions_completed: int | None = None


def capabilities_from_attributes(printer_id: str, group: ipp.Group) -> PrinterCapabilities:
    """Map one IPP printer group onto the capabilities §8.9 publishes.

    Each field is the standard attribute the schema names it after:
    `printer-resolution-supported` is `resolutions`, `color-supported` is
    `color_supported`, and any `two-sided` value of `sides-supported` is
    `duplex_supported`. A value that is not the attribute's type, and an attribute
    the printer omits, leave the field empty rather than decide what was meant;
    one field is not one-to-one, because `media-ready` lists keywords whose names
    carry the dimensions `media_sizes` publishes.
    """

    media = [value for value in group.all("media-ready") if isinstance(value, str)]
    resolutions = [
        value[0]
        for value in group.all("printer-resolution-supported")
        if isinstance(value, tuple)
        and len(value) == 3
        and value[2] == RESOLUTION_UNIT_DPI
        and isinstance(value[0], int)
    ]
    color = group.get("color-supported")
    sides = [value for value in group.all("sides-supported") if isinstance(value, str)]
    duplex: bool | None = None
    if sides:
        duplex = any(side.startswith(DUPLEX_KEYWORD) for side in sides)
    return PrinterCapabilities(
        printer_id=printer_id,
        media_sizes=tuple(media_size(name) for name in media),
        resolutions=tuple(dict.fromkeys(resolutions)),
        color_supported=color if isinstance(color, bool) else None,
        duplex_supported=duplex,
    )


def job_from_attributes(group: ipp.Group) -> PrinterJob | None:
    """Map one IPP job group onto a job record, or `None` when it names no job.

    `job-id` is what a record is referred to by, so a group without a whole-number
    id is not one. The state is RFC 8011 4.3.7's keyword for the number the group
    carries, and a number outside that vocabulary is `unknown` rather than a guess;
    `time-at-completed` becomes the UTC moment it states, and a group that omits it
    reports no time instead of inventing one.
    """

    identifier = group.get("job-id")
    # A bool is an int in Python and never a job id.
    if isinstance(identifier, bool) or not isinstance(identifier, int):
        return None
    name = group.get("job-name")
    return PrinterJob(
        identifier=identifier,
        name=name if isinstance(name, str) and name else None,
        state=JOB_STATES.get(group.get("job-state"), "unknown"),
        completed_at=_completed_at(group.get("time-at-completed")),
        impressions=_count(group.get("job-impressions")),
        impressions_completed=_count(group.get("job-impressions-completed")),
    )


def _count(value: object) -> int | None:
    """The whole non-negative count `value` states, or `None` when it is not one.

    `job-impressions` and `job-impressions-completed` are integer(0:MAX) (RFC 8011
    5.3.17.2 and 5.3.18.1), so a bool, a negative number or another type states no
    count this module can report.
    """

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _completed_at(value: object) -> datetime | None:
    """The UTC moment a `time-at-completed` value states, or `None` for none.

    The attribute is integral seconds since 1970-01-01T00:00:00Z (RFC 8011
    4.3.14.6), so the moment is that timestamp in UTC; an out-of-band value, or one
    no clock can carry, states no time at all.
    """

    if isinstance(value, bool) or not isinstance(value, int):
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _basic_authorization(username: str | None, password: str | None) -> str | None:
    """The `Authorization` value for optional HTTP Basic credentials, or `None`.

    RFC 7617 carries the pair as `user-id:password` in base64, and a user-id cannot
    contain the colon that joins them. A credential is whole or absent: half of one
    would state a secret the caller did not give.
    """

    if username is None and password is None:
        return None
    if username is None or password is None:
        raise ValueError("HTTP Basic credentials need both a username and a password")
    if ":" in username:
        raise ValueError("an HTTP Basic username cannot contain a colon")
    pair = f"{username}:{password}".encode("utf-8")
    return "Basic " + base64.b64encode(pair).decode("ascii")


def _job_identifier(job_id: int) -> int:
    """`job_id` when it is the positive whole number RFC 8011 5.3.1 states.

    The id becomes the `/jobs/{id}` path and the `job-uri`, so a value that is not a
    job number would ask for a resource no scheduler has; the caller named it, so the
    mistake is reported rather than sent.
    """

    if isinstance(job_id, bool) or not isinstance(job_id, int) or job_id <= 0:
        raise ValueError(f"job id {job_id!r} is not one RFC 8011 publishes")
    return job_id


def _identifier(identifier: str) -> str:
    """`identifier` when it is a name a queue can have, else `ValueError`.

    A queue's name is both the request path and the `printer-uri` the request states,
    so a value the published `Printer.identifier` pattern rejects would build a request
    for some other resource. `printer_from_attributes` drops such a queue from a
    listing for the same reason; here the caller named it, so the mistake is reported
    rather than ignored.
    """

    if not isinstance(identifier, str) or IDENTIFIER_PATTERN.match(identifier) is None:
        raise ValueError(
            f"printer identifier {identifier!r} is not one the Printer schema publishes"
        )
    return identifier


class CupsClient:
    """The CUPS server `CUPS_SERVER` names, asked for its queues over IPP.

    A client carries the request id its next message uses, so one client owns its
    conversation with the server; a request id is not shared between threads.
    """

    def __init__(
        self,
        server: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        submission_timeout: float = DEFAULT_SUBMISSION_TIMEOUT,
        username: str | None = None,
        password: str | None = None,
    ) -> None:
        named = server if server is not None else os.environ.get(SERVER_VARIABLE)
        self._server = (named or "").strip() or DEFAULT_SERVER
        self._timeout = timeout
        self._submission_timeout = submission_timeout
        self._authorization = _basic_authorization(username, password)
        self._host, self._port = _endpoint(self._server)
        self._request_id = 0

    @classmethod
    def from_environment(cls) -> CupsClient:
        """The client the deployment's `CUPS_SERVER` configures."""

        return cls()

    @property
    def server(self) -> str:
        """The endpoint this client asks, as `CUPS_SERVER` names it."""

        return self._server

    def get_printers(self) -> tuple[DiscoveredPrinter, ...]:
        """Every queue the server reports, ordered by identifier."""

        message = self._request(ipp.OPERATION_CUPS_GET_PRINTERS, IPP_PATH, ())
        self._expect_ok(message, ipp.OPERATION_CUPS_GET_PRINTERS)
        printers = (
            printer_from_attributes(group) for group in message.groups_of(ipp.GROUP_PRINTER)
        )
        return tuple(
            sorted(
                (printer for printer in printers if printer is not None),
                key=lambda printer: printer.identifier,
            )
        )

    def get_printer(self, identifier: str) -> DiscoveredPrinter | None:
        """The queue named `identifier`, or `None` when the server has none."""

        identifier = _identifier(identifier)
        message = self._request(
            ipp.OPERATION_GET_PRINTER_ATTRIBUTES,
            f"/printers/{identifier}",
            (ipp.Attribute("printer-uri", ipp.VALUE_URI, (self._printer_uri(identifier),)),),
        )
        if message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND:
            return None
        self._expect_ok(message, ipp.OPERATION_GET_PRINTER_ATTRIBUTES)
        group = message.group(ipp.GROUP_PRINTER)
        return None if group is None else printer_from_attributes(group)

    def get_capabilities(self, identifier: str) -> PrinterCapabilities | None:
        """The capabilities of the queue `identifier`, or `None` when there is none."""

        identifier = _identifier(identifier)
        message = self._request(
            ipp.OPERATION_GET_PRINTER_ATTRIBUTES,
            f"/printers/{identifier}",
            (ipp.Attribute("printer-uri", ipp.VALUE_URI, (self._printer_uri(identifier),)),),
            requested=CAPABILITY_ATTRIBUTES,
        )
        if message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND:
            return None
        self._expect_ok(message, ipp.OPERATION_GET_PRINTER_ATTRIBUTES)
        group = message.group(ipp.GROUP_PRINTER)
        return None if group is None else capabilities_from_attributes(identifier, group)

    def get_jobs(
        self, identifier: str, *, which_jobs: str = WHICH_JOBS_COMPLETED
    ) -> tuple[PrinterJob, ...]:
        """The jobs the queue `identifier` reports, newest first.

        `which_jobs` is RFC 8011 4.2.6.1.1's selection: `completed` — the default —
        is the scheduler's finished history, covering `completed`, `canceled` and
        `aborted` jobs, while `all` asks for the queue's whole list. A queue the
        server does not have is the IPP status `CupsStatusError` carries, the same
        refusal a submission to it earns.
        """

        identifier = _identifier(identifier)
        if which_jobs not in WHICH_JOBS:
            raise ValueError(f"which-jobs {which_jobs!r} is not one RFC 8011 defines")
        message = self._request(
            ipp.OPERATION_GET_JOBS,
            f"/printers/{identifier}",
            (
                ipp.Attribute("printer-uri", ipp.VALUE_URI, (self._printer_uri(identifier),)),
                ipp.Attribute("which-jobs", ipp.VALUE_KEYWORD, (which_jobs,)),
            ),
            requested=JOB_ATTRIBUTES,
        )
        self._expect_ok(message, ipp.OPERATION_GET_JOBS)
        jobs = (job_from_attributes(group) for group in message.groups_of(ipp.GROUP_JOB))
        return tuple(
            sorted(
                (job for job in jobs if job is not None),
                key=lambda job: job.identifier,
                reverse=True,
            )
        )

    def pause_printer(self, identifier: str) -> bool:
        """Stop the queue `identifier` printing, `False` when the server has none.

        RFC 8011 4.2.7's `Pause-Printer` holds the jobs the queue already contains:
        they stay queued, and the scheduler prints them once `resume_printer` lets it.
        """

        return self._manage(ipp.OPERATION_PAUSE_PRINTER, identifier)

    def resume_printer(self, identifier: str) -> bool:
        """Start the queue `identifier` again, `False` when the server has none."""

        return self._manage(ipp.OPERATION_RESUME_PRINTER, identifier)

    def _manage(self, operation_id: int, identifier: str) -> bool:
        """Send one queue-management operation, answering whether the queue exists.

        A server that does not have the queue answers RFC 8011's
        `client-error-not-found`, which is the `False` a read of that queue returns
        rather than a failure; every other refusal — an unauthenticated client, for
        one, since a scheduler treats queue management as administrative — is the IPP
        status `CupsStatusError` carries.
        """

        identifier = _identifier(identifier)
        message = self._request(
            operation_id,
            f"/printers/{identifier}",
            (ipp.Attribute("printer-uri", ipp.VALUE_URI, (self._printer_uri(identifier),)),),
            requested=(),
        )
        if message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND:
            return False
        self._expect_ok(message, operation_id)
        return True

    def submit_job(
        self,
        identifier: str,
        document: bytes,
        *,
        document_format: str,
        copies: int | None = None,
    ) -> int | None:
        """Submit `document` to the queue `identifier`, raising when it is refused.

        `document_format` is the media type of the bytes, which RFC 8011 4.2.1
        requires the client to state, and `copies` is sent only when the caller has
        one to state. Success means the scheduler took the job for the queue, and the
        answer's `job-id` (RFC 8011 4.2.1.2 requires it) is returned for the caller to
        follow; a scheduler that somehow names none answers `None`. §8.8's `PrintJob`
        publishes no field for that id, so it is the printing subsystem's to keep
        beside the job. A queue the server no longer has and a document it refuses are
        both the IPP status `CupsStatusError` carries.
        """

        identifier = _identifier(identifier)
        attributes = [
            ipp.Attribute("printer-uri", ipp.VALUE_URI, (self._printer_uri(identifier),)),
            ipp.Attribute("document-format", ipp.VALUE_MIME_MEDIA_TYPE, (document_format,)),
        ]
        if copies is not None:
            attributes.append(ipp.Attribute("copies", ipp.VALUE_INTEGER, (copies,)))
        message = self._request(
            ipp.OPERATION_PRINT_JOB,
            f"/printers/{identifier}",
            tuple(attributes),
            requested=(),
            data=document,
            timeout=self._submission_timeout,
        )
        self._expect_ok(message, ipp.OPERATION_PRINT_JOB)
        group = message.group(ipp.GROUP_JOB)
        job = None if group is None else job_from_attributes(group)
        return None if job is None else job.identifier

    def get_job(self, job_id: int) -> PrinterJob | None:
        """The scheduler-held job `job_id`, or `None` when the scheduler has none.

        RFC 8011 4.3.4's `Get-Job-Attributes` asks the job by its URI. The id is the
        scheduler's, so the URI is built here from the endpoint this client asks
        rather than from anything the published `PrintJob` carries. The answer is the
        same `PrinterJob` a history record is, with the state and, when the scheduler
        states them, the impression counts tracking reports progress from.
        """

        identifier = _job_identifier(job_id)
        message = self._request(
            ipp.OPERATION_GET_JOB_ATTRIBUTES,
            f"/jobs/{identifier}",
            (ipp.Attribute("job-uri", ipp.VALUE_URI, (self._job_uri(identifier),)),),
            requested=JOB_TRACK_ATTRIBUTES,
        )
        if message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND:
            return None
        self._expect_ok(message, ipp.OPERATION_GET_JOB_ATTRIBUTES)
        group = message.group(ipp.GROUP_JOB)
        return None if group is None else job_from_attributes(group)

    def cancel_job(self, job_id: int) -> bool:
        """Ask the scheduler to stop the job `job_id`; `False` when nothing is left.

        RFC 8011 4.3.3's `Cancel-Job` names the job by its URI, the way
        `Get-Job-Attributes` does. A scheduler that no longer has the job answers
        `client-error-not-found`, and one that will not cancel it — because it has
        already finished — answers `client-error-not-possible`; both mean there is
        nothing left to stop, which is the `False` a missing queue answers elsewhere.
        Any other refusal is the IPP status `CupsStatusError` carries.
        """

        identifier = _job_identifier(job_id)
        message = self._request(
            ipp.OPERATION_CANCEL_JOB,
            f"/jobs/{identifier}",
            (ipp.Attribute("job-uri", ipp.VALUE_URI, (self._job_uri(identifier),)),),
            requested=(),
        )
        if message.status_code in (
            ipp.STATUS_CLIENT_ERROR_NOT_FOUND,
            ipp.STATUS_CLIENT_ERROR_NOT_POSSIBLE,
        ):
            return False
        self._expect_ok(message, ipp.OPERATION_CANCEL_JOB)
        return True

    def _printer_uri(self, identifier: str) -> str:
        return f"ipp://{self._host}:{self._port}/printers/{identifier}"

    def _job_uri(self, job_id: int) -> str:
        return f"ipp://{self._host}:{self._port}/jobs/{job_id}"

    def _request(
        self,
        operation_id: int,
        path: str,
        operation_attributes: tuple[ipp.Attribute, ...],
        *,
        requested: tuple[str, ...] = REQUESTED_ATTRIBUTES,
        data: bytes = b"",
        timeout: float | None = None,
    ) -> ipp.Message:
        """Send one operation and decode the answer, whatever its status says.

        `requested` names the attributes the answer should describe; an operation
        that creates something names none, so `()` leaves the attribute out rather
        than asking a job creation for a printer listing. `timeout` overrides the
        client's own for this request, which is how a submission waits on its
        document rather than on an attribute answer.
        """

        attributes = [
            ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
            ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
            *operation_attributes,
        ]
        if requested:
            attributes.append(
                ipp.Attribute("requested-attributes", ipp.VALUE_KEYWORD, requested)
            )
        payload = ipp.encode_request(
            operation_id, attributes, request_id=self._next_request_id(), data=data
        )
        return self._send(path, payload, self._timeout if timeout is None else timeout)

    def _send(self, path: str, payload: bytes, timeout: float) -> ipp.Message:
        """Post one encoded request and decode the answer, whatever its status says."""

        headers = {"Content-Type": IPP_CONTENT_TYPE}
        if self._authorization is not None:
            headers["Authorization"] = self._authorization
        connection = http.client.HTTPConnection(self._host, self._port, timeout=timeout)
        try:
            connection.request("POST", path, body=payload, headers=headers)
            body = connection.getresponse().read()
        except OSError as error:
            raise CupsUnavailable(
                f"no CUPS server answered at {self._server}: {error}"
            ) from error
        except http.client.HTTPException as error:
            raise CupsError(f"{self._server} did not answer an IPP message: {error}") from error
        finally:
            connection.close()
        return ipp.decode_message(body)

    def _next_request_id(self) -> int:
        self._request_id += 1
        return self._request_id

    @staticmethod
    def _expect_ok(message: ipp.Message, operation_id: int) -> None:
        if message.status_code == ipp.STATUS_SUCCESSFUL_OK:
            return
        operation = message.group(ipp.GROUP_OPERATION)
        reason = "" if operation is None else operation.get("status-message", "")
        detail = f": {reason}" if reason else ""
        raise CupsStatusError(
            f"operation {operation_id:#06x} failed with IPP status "
            f"{message.status_code:#06x}{detail}",
            status_code=message.status_code,
        )


def _endpoint(server: str) -> tuple[str, int]:
    """Split `host[:port]` the way a CUPS client reads `CUPS_SERVER`."""

    if server.startswith(("/", "\\")):
        raise CupsUnsupportedServer(
            f"{SERVER_VARIABLE} names {server!r}, a domain socket; discovery speaks IPP "
            "over TCP, so it needs the server as host:port"
        )
    host, _, rest = server.partition(":")
    if not host:
        raise CupsUnsupportedServer(f"{SERVER_VARIABLE} names no host: {server!r}")
    port = rest.split("/", 1)[0]
    if not port:
        return host, DEFAULT_PORT
    try:
        return host, int(port)
    except ValueError:
        raise CupsUnsupportedServer(
            f"{SERVER_VARIABLE} names no port: {server!r}"
        ) from None
