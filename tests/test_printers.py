"""Tests for the §8.9 printer resource in `backend/main.py` (API §8.9, §5.4, §6).

The four operations read and fill the `printers` table discovery reconciles, so these
tests answer with a stub CUPS client: the queue a server reports is the input, and the
`Printer` and `PrinterCapabilities` bodies the API publishes are the output. The peer
test at the end runs the same pass against the CUPS server the **Specification Tests**
job starts, because a stub cannot say whether a scheduler's answer reconciles.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NoReturn

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend import main  # noqa: E402
from printing import cups  # noqa: E402

PRINTERS = "/v1/printers"
PROBLEM = "application/problem+json"
QUEUE = "warehouse-zebra"
RENDER_DOCUMENT = (
    ROOT / "tests" / "conformance" / "fixtures" / "renderspec" / "valid" / "minimal_valid.json"
)

# The queue the specification-test job creates, and the caller's statement that the
# peer must exist; CI sets the second, a development host without CUPS leaves it unset.
PEER_QUEUE = "ols-test"
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"


class StubCups:
    """A CUPS client whose answer is the queues a test names.

    Discovery asks one listing and one capabilities question per queue, so a server is
    these two methods; `printing.cups.CupsClient` answers them over IPP.
    """

    def __init__(
        self, *queues: tuple[cups.DiscoveredPrinter, cups.PrinterCapabilities]
    ) -> None:
        self._queues = {
            printer.identifier: (printer, capabilities) for printer, capabilities in queues
        }
        self.questions: list[str] = []

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        return tuple(printer for printer, _ in self._queues.values())

    def get_capabilities(self, identifier: str) -> cups.PrinterCapabilities | None:
        self.questions.append(identifier)
        answered = self._queues.get(identifier)
        return None if answered is None else answered[1]


class UnavailableCups:
    """A server nothing answers at, which discovery reports rather than hides."""

    def get_printers(self) -> tuple[cups.DiscoveredPrinter, ...]:
        raise cups.CupsUnavailable("no CUPS server answered at localhost:631: refused")


def _printer(
    identifier: str = QUEUE,
    *,
    name: str = "Warehouse Zebra",
    state: str = "idle",
    make_and_model: str | None = "Zebra ZT410",
    accepting: bool | None = True,
) -> cups.DiscoveredPrinter:
    return cups.DiscoveredPrinter(
        identifier=identifier,
        name=name,
        connection="cups",
        state=state,
        make_and_model=make_and_model,
        is_accepting_jobs=accepting,
    )


def _capabilities(
    identifier: str = QUEUE,
    *,
    media: tuple[str, ...] = ("iso_a4_210x297mm", "na_letter_8.5x11in"),
    resolutions: tuple[int, ...] = (300, 600),
    color: bool | None = True,
    duplex: bool | None = False,
) -> cups.PrinterCapabilities:
    return cups.PrinterCapabilities(
        printer_id=identifier,
        media_sizes=tuple(cups.media_size(name) for name in media),
        resolutions=resolutions,
        color_supported=color,
        duplex_supported=duplex,
    )


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(main.create_app()) as test_client:
        # Submission only: a print job this file submits must hold `queued` and not be
        # executed against the stub client discovery uses.
        test_client.app.state.print_queue.stop()
        test_client.app.state.cups = StubCups((_printer(), _capabilities()))
        yield test_client


def _discover(client: TestClient) -> dict[str, Any]:
    response = client.post(f"{PRINTERS}/discover")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_collection_is_empty_before_discovery(client: TestClient) -> None:
    response = client.get(PRINTERS)

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "list"
    assert body["data"] == []
    assert body["pagination"]["total_items"] == 0


def test_discovery_records_the_queues_the_server_reports(client: TestClient) -> None:
    result = _discover(client)

    assert result["discovered"] == 1
    assert result["removed"] == []
    assert [printer["identifier"] for printer in result["added"]] == [QUEUE]
    added = result["added"][0]
    assert added["object"] == "printer"
    assert added["id"] == QUEUE
    assert added["identifier"] == QUEUE
    assert added["name"] == "Warehouse Zebra"
    assert added["state"] == "idle"
    assert added["connection"] == "cups"
    assert added["is_accepting_jobs"] is True
    # CUPS reports make and model as one string, so the string is the model: the
    # schema's `make` stays absent rather than carrying a split nobody defined.
    assert added["model"] == "Zebra ZT410"
    assert "make" not in added
    assert "updated_at" not in added


def test_a_discovered_printer_is_listed_and_retrieved(client: TestClient) -> None:
    _discover(client)

    listing = client.get(PRINTERS).json()
    assert listing["pagination"]["total_items"] == 1
    assert [printer["identifier"] for printer in listing["data"]] == [QUEUE]
    detail = client.get(f"{PRINTERS}/{QUEUE}")

    assert detail.status_code == 200
    assert detail.json() == listing["data"][0]


def test_capabilities_are_the_ones_discovery_stored(client: TestClient) -> None:
    _discover(client)

    response = client.get(f"{PRINTERS}/{QUEUE}/capabilities")

    assert response.status_code == 200
    body = response.json()
    assert body["printer_id"] == QUEUE
    assert [size["name"] for size in body["media_sizes"]] == [
        "iso_a4_210x297mm",
        "na_letter_8.5x11in",
    ]
    assert [(size["width_mm"], size["height_mm"]) for size in body["media_sizes"]] == [
        (210.0, 297.0),
        (215.9, 279.4),
    ]
    assert body["resolutions"] == [300, 600]
    assert body["color_supported"] is True
    assert body["duplex_supported"] is False


def test_a_capability_the_printer_never_reported_is_left_out(client: TestClient) -> None:
    client.app.state.cups = StubCups(
        (_printer(), _capabilities(media=("oe_letter",), resolutions=(), color=None, duplex=None))
    )
    _discover(client)

    body = client.get(f"{PRINTERS}/{QUEUE}/capabilities").json()

    assert body["media_sizes"] == [{"name": "oe_letter"}]
    assert body["resolutions"] == []
    # Neither flag was reported, so neither is answered: `false` would claim something
    # the printer never denied.
    assert "color_supported" not in body
    assert "duplex_supported" not in body


def test_an_unknown_printer_is_not_found(client: TestClient) -> None:
    for path in (f"{PRINTERS}/missing", f"{PRINTERS}/missing/capabilities"):
        response = client.get(path)

        assert response.status_code == 404, path
        assert response.headers["content-type"] == PROBLEM
        assert response.json()["type"].endswith("/not-found")


def test_a_queue_the_server_stopped_reporting_is_removed(client: TestClient) -> None:
    retired = _printer("retired-printer", name="Retired")
    client.app.state.cups = StubCups(
        (_printer(), _capabilities()),
        (retired, _capabilities(retired.identifier)),
    )
    _discover(client)
    client.app.state.cups = StubCups((_printer(), _capabilities()))

    result = _discover(client)

    assert result["removed"] == ["retired-printer"]
    assert result["added"] == []
    assert [printer["identifier"] for printer in client.get(PRINTERS).json()["data"]] == [QUEUE]


def test_discovery_does_not_restamp_an_unchanged_printer(client: TestClient) -> None:
    _discover(client)
    first = client.get(f"{PRINTERS}/{QUEUE}").json()

    assert _discover(client) == {"discovered": 1, "added": [], "removed": []}
    assert client.get(f"{PRINTERS}/{QUEUE}").json() == first
    assert "updated_at" not in first


def test_a_changed_queue_is_updated_and_stamped(client: TestClient) -> None:
    _discover(client)
    client.app.state.cups = StubCups(
        (_printer(name="Warehouse Zebra II", state="stopped"), _capabilities())
    )

    result = _discover(client)

    assert result["added"] == []
    printer = client.get(f"{PRINTERS}/{QUEUE}").json()
    assert printer["name"] == "Warehouse Zebra II"
    assert printer["state"] == "stopped"
    assert printer["updated_at"]


def test_a_server_that_cannot_be_asked_is_service_unavailable(client: TestClient) -> None:
    client.app.state.cups = UnavailableCups()

    response = client.post(f"{PRINTERS}/discover")

    assert response.status_code == 503
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"].endswith("/service-unavailable")
    assert "CUPS" in body["detail"]
    # The table is unchanged: an unanswered question is not an empty printer list.
    assert client.get(PRINTERS).json()["data"] == []


def test_the_collection_pages_with_the_section_6_2_envelope(client: TestClient) -> None:
    client.app.state.cups = StubCups(
        *[
            (
                _printer(f"printer-{index}", name=f"Printer {index}"),
                _capabilities(f"printer-{index}"),
            )
            for index in range(3)
        ]
    )
    _discover(client)

    page = client.get(PRINTERS, params={"page_size": 2})

    assert page.json()["pagination"] == {
        "page": 1,
        "page_size": 2,
        "total_items": 3,
        "total_pages": 2,
        "has_next": True,
        "has_previous": False,
    }
    assert [printer["identifier"] for printer in page.json()["data"]] == [
        "printer-0",
        "printer-1",
    ]
    assert 'rel="next"' in page.headers["link"]
    second = client.get(PRINTERS, params={"page": 2, "page_size": 2}).json()
    assert [printer["identifier"] for printer in second["data"]] == ["printer-2"]


def test_a_print_job_names_a_printer_discovery_recorded(client: TestClient) -> None:
    _discover(client)
    document = json.loads(RENDER_DOCUMENT.read_text(encoding="utf-8"))

    response = client.post("/v1/print-jobs", json={"document": document, "printer_id": QUEUE})

    # §5.4's `printer-not-found` is answered from the reconciled table, so the queue
    # discovery just recorded is one a submission can name.
    assert response.status_code == 202, response.text
    assert response.json()["printer_id"] == QUEUE


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


def test_the_peer_queue_is_reconciled_and_served(client: TestClient) -> None:
    server = os.environ.get(cups.SERVER_VARIABLE, "").strip() or cups.DEFAULT_SERVER
    live = cups.CupsClient(server, timeout=10.0)
    try:
        live.get_printers()
    except cups.CupsUnavailable as error:
        _skip_or_fail(f"no CUPS server answered at {server}: {error}")

    client.app.state.cups = live
    result = _discover(client)

    assert result["discovered"] >= 1
    added = [printer["identifier"] for printer in result["added"]]
    assert PEER_QUEUE in added, added
    detail = client.get(f"{PRINTERS}/{PEER_QUEUE}")
    assert detail.status_code == 200
    assert detail.json()["connection"] == "cups"
    capabilities = client.get(f"{PRINTERS}/{PEER_QUEUE}/capabilities").json()
    assert capabilities["printer_id"] == PEER_QUEUE
    assert capabilities["media_sizes"]
