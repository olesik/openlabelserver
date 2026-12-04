"""Tests for `printing/discovery.py`: one listing and one capabilities question each.

API §8.9's printers are the queues a CUPS server reports together with the
capabilities each publishes, and discovery is the pass that asks both halves so a
caller can record a printer whole. A stub client pins the questions and what becomes
of a queue that vanished between the two answers; the peer test runs the same pass
against the CUPS server the **Specification Tests** job starts, because a stub cannot
say whether a scheduler's real answer goes through the pass.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import NoReturn

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from printing import cups, discovery  # noqa: E402

# The queue the specification-test job creates, and the caller's statement that the
# peer must exist; CI sets the second, a development host without CUPS leaves it unset.
QUEUE = "ols-test"
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"


class StubCups:
    """A CUPS client that reports the queues a test names and what each answers.

    Discovery asks a client two questions, so a server is these two methods; the real
    `CupsClient` answers them over IPP.
    """

    def __init__(
        self, *answers: tuple[cups.DiscoveredPrinter, cups.PrinterCapabilities | None]
    ) -> None:
        self._answers = {
            printer.identifier: (printer, capabilities) for printer, capabilities in answers
        }
        self.questions: list[str] = []

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        return tuple(printer for printer, _ in self._answers.values())

    def get_capabilities(self, identifier: str) -> cups.PrinterCapabilities | None:
        self.questions.append(identifier)
        answered = self._answers.get(identifier)
        return None if answered is None else answered[1]


def _printer(identifier: str) -> cups.DiscoveredPrinter:
    return cups.DiscoveredPrinter(
        identifier=identifier,
        name=identifier.title(),
        connection="cups",
        state="idle",
    )


def _capabilities(identifier: str) -> cups.PrinterCapabilities:
    return cups.PrinterCapabilities(
        printer_id=identifier,
        media_sizes=(cups.media_size("iso_a4_210x297mm"),),
        resolutions=(600,),
        color_supported=True,
        duplex_supported=False,
    )


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


def test_every_reported_queue_is_asked_for_its_capabilities() -> None:
    client = StubCups(
        (_printer("first"), _capabilities("first")),
        (_printer("second"), _capabilities("second")),
    )

    queues = discovery.discover(client)

    assert [queue.printer.identifier for queue in queues] == ["first", "second"]
    assert [queue.capabilities.printer_id for queue in queues] == ["first", "second"]
    # The capabilities go with the queue they answer for, in the listing's order.
    assert client.questions == ["first", "second"]


def test_a_queue_that_answers_as_absent_is_left_out() -> None:
    client = StubCups(
        (_printer("gone"), None),
        (_printer("here"), _capabilities("here")),
    )

    queues = discovery.discover(client)

    assert [queue.printer.identifier for queue in queues] == ["here"]


def test_a_server_that_cannot_be_asked_reports_its_error() -> None:
    class Unavailable:
        def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
            raise cups.CupsUnavailable("no CUPS server answered at localhost:631: refused")

    with pytest.raises(cups.CupsUnavailable, match="no CUPS server answered"):
        discovery.discover(Unavailable())


def test_the_peer_queue_is_discovered_with_its_capabilities() -> None:
    server = os.environ.get(cups.SERVER_VARIABLE, "").strip() or cups.DEFAULT_SERVER
    client = cups.CupsClient(server, timeout=10.0)
    try:
        client.get_printers()
    except cups.CupsUnavailable as error:
        _skip_or_fail(f"no CUPS server answered at {server}: {error}")

    queues = discovery.discover(client)

    found = {queue.printer.identifier: queue for queue in queues}
    assert QUEUE in found, sorted(found)
    assert found[QUEUE].capabilities.printer_id == QUEUE
    assert found[QUEUE].capabilities.media_sizes
