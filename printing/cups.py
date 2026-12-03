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
the message body after the attributes and answers the job the printer created, so the
job record can name what the queue holds. The media type the protocol requires a
client to state is the caller's to know: reading a document to guess one would be a
guess. Nothing here renders a document, which is why a print job is submitted with
bytes something else produced.

IPP over HTTP (RFC 8010, RFC 8011) is the protocol, spoken with the standard
library, so there is no CUPS binding and no vendor SDK (AGENTS.md).
"""

from __future__ import annotations

import http.client
import os
import re
from dataclasses import dataclass

from printing import ipp

# The CUPS convention for naming the server a client queries, and the endpoint a
# client uses when it is unset.
SERVER_VARIABLE = "CUPS_SERVER"
DEFAULT_SERVER = "localhost:631"
DEFAULT_PORT = 631
DEFAULT_TIMEOUT = 10.0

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


@dataclass(frozen=True)
class SubmittedJob:
    """The job a printer accepted, as its `Print-Job` answer names it."""

    job_id: int
    uri: str | None = None


def print_job_request(
    printer_uri: str,
    document: bytes,
    *,
    document_format: str,
    job_name: str | None = None,
    copies: int | None = None,
    request_id: int = 1,
) -> bytes:
    """One `Print-Job` request: the operation's attributes, then the document.

    RFC 8011 4.2.1 requires the client to name the media type of the bytes it
    sends, so `document_format` is required here rather than guessed from the
    document; `job-name` and `copies` are sent only when the caller has one to
    state. The document travels after the end-of-attributes tag, which is what
    makes one message a request together with its file.
    """

    attributes = [
        ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
        ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
        ipp.Attribute("printer-uri", ipp.VALUE_URI, (printer_uri,)),
    ]
    if job_name is not None:
        attributes.append(ipp.Attribute("job-name", ipp.VALUE_NAME, (job_name,)))
    attributes.append(
        ipp.Attribute("document-format", ipp.VALUE_MIME_MEDIA_TYPE, (document_format,))
    )
    if copies is not None:
        attributes.append(ipp.Attribute("copies", ipp.VALUE_INTEGER, (copies,)))
    return ipp.encode_request(
        ipp.OPERATION_PRINT_JOB, attributes, request_id=request_id, data=document
    )


def submitted_job(message: ipp.Message) -> SubmittedJob:
    """The job a successful `Print-Job` answer names.

    A printer that answers success without naming the job has accepted something
    this client cannot refer to again, so that is reported rather than treated as
    a submission that worked; the URI is optional because the id is what a record
    keeps.
    """

    group = message.group(ipp.GROUP_JOB)
    job_id = None if group is None else group.get("job-id")
    if not isinstance(job_id, int):
        raise CupsError("the printer accepted the document without naming the job")
    uri = group.get("job-uri") if group is not None else None
    return SubmittedJob(job_id=job_id, uri=uri if isinstance(uri, str) else None)


class CupsClient:
    """The CUPS server `CUPS_SERVER` names, asked for its queues over IPP.

    A client carries the request id its next message uses, so one client owns its
    conversation with the server; a request id is not shared between threads.
    """

    def __init__(self, server: str | None = None, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        named = server if server is not None else os.environ.get(SERVER_VARIABLE)
        self._server = (named or "").strip() or DEFAULT_SERVER
        self._timeout = timeout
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

    def submit_job(
        self,
        identifier: str,
        document: bytes,
        *,
        document_format: str,
        job_name: str | None = None,
        copies: int | None = None,
    ) -> SubmittedJob | None:
        """Print `document` on the queue `identifier`, or `None` when there is none.

        The answer is the job the printer created, so the caller can record what
        the queue holds and ask about it later. `document_format` is the media type
        of the bytes, which RFC 8011 4.2.1 requires the client to state; a printer
        that has the queue and refuses the format answers an IPP status this method
        reports, because that is a failed submission rather than an absent printer.
        """

        payload = print_job_request(
            self._printer_uri(identifier),
            document,
            document_format=document_format,
            job_name=job_name,
            copies=copies,
            request_id=self._next_request_id(),
        )
        message = self._send(f"/printers/{identifier}", payload)
        if message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND:
            return None
        self._expect_ok(message, ipp.OPERATION_PRINT_JOB)
        return submitted_job(message)

    def _printer_uri(self, identifier: str) -> str:
        return f"ipp://{self._host}:{self._port}/printers/{identifier}"

    def _request(
        self,
        operation_id: int,
        path: str,
        operation_attributes: tuple[ipp.Attribute, ...],
        *,
        requested: tuple[str, ...] = REQUESTED_ATTRIBUTES,
    ) -> ipp.Message:
        """Send one operation and decode the answer, whatever its status says."""

        attributes = (
            ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
            ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
            *operation_attributes,
            ipp.Attribute("requested-attributes", ipp.VALUE_KEYWORD, requested),
        )
        payload = ipp.encode_request(
            operation_id, attributes, request_id=self._next_request_id()
        )
        return self._send(path, payload)

    def _send(self, path: str, payload: bytes) -> ipp.Message:
        """Post one encoded request and decode the answer, whatever its status says."""

        connection = http.client.HTTPConnection(self._host, self._port, timeout=self._timeout)
        try:
            connection.request(
                "POST", path, body=payload, headers={"Content-Type": IPP_CONTENT_TYPE}
            )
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
