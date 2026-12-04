"""CUPS printer and queue discovery over IPP (API §8.9).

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
    "printer-uri-supported",
)

# §8.9 publishes the state vocabulary; IPP numbers the same three states.
STATES = {3: "idle", 4: "processing", 5: "stopped"}

# The `Printer` schema's pattern for `identifier`.
IDENTIFIER_PATTERN = re.compile(r"^[a-zA-Z0-9_.:-]+$")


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

    def _printer_uri(self, identifier: str) -> str:
        return f"ipp://{self._host}:{self._port}/printers/{identifier}"

    def _request(
        self, operation_id: int, path: str, operation_attributes: tuple[ipp.Attribute, ...]
    ) -> ipp.Message:
        """Send one operation and decode the answer, whatever its status says."""

        attributes = (
            ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
            ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
            *operation_attributes,
            ipp.Attribute("requested-attributes", ipp.VALUE_KEYWORD, REQUESTED_ATTRIBUTES),
        )
        payload = ipp.encode_request(
            operation_id, attributes, request_id=self._next_request_id()
        )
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
