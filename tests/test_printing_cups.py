"""CUPS queue discovery and submission against the peer, and what their answers mean.

`printing.cups` asks the server `CUPS_SERVER` names for its queues, maps each onto
API §8.9's `Printer` fields, asks one queue for the capabilities
`PrinterCapabilities` publishes, and submits a document to it with the standard
`Print-Job` operation (`submit_job`). The **Specification Tests** job runs that server:
it starts `cupsd` with one driverless queue named `ols-test` and sets
`OPENLABEL_CUPS_REQUIRED=1`, so these tests ask CUPS itself rather than a responder
written beside them. A development host with no CUPS skips them and names why, the
way [test_printing_peer.py](test_printing_peer.py) does.

The mapping and submission tests need no server: they feed the group a server sends to
`printer_from_attributes` or `capabilities_from_attributes`, and a submission runs
through a client whose transport records the bytes instead of posting them, so what
§8.9's fields mean and what a `Print-Job` carries are pinned on any machine. The peer
is what says a scheduler accepts the job.

Queue management is pinned the same way, and the peer says it for real: the job creates
an administrator the scheduler accepts a Basic credential for, pauses `ols-test`,
submits a document, requires the job to stay unprinted, and resumes the queue until
the scheduler reports the job completed.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import NoReturn

import pytest

from printing import cups, ipp

# The caller's statement that the peer must exist; CI sets it, a development
# host that has no CUPS leaves it unset.
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"
# The queue the specification-test job creates.
QUEUE = "ols-test"
# The administrator the specification-test job creates in the scheduler's SystemGroup;
# queue management is an operator operation (RFC 8011 4.2.7), so the peer asks for it.
USERNAME_VARIABLE = "OPENLABEL_CUPS_USERNAME"
PASSWORD_VARIABLE = "OPENLABEL_CUPS_PASSWORD"
# The peer printer's make and model; `lpadmin -m everywhere` builds a driverless
# queue from it and CUPS appends the driver it picked, so the queue reports more.
MAKE_AND_MODEL = "OLS Test Printer"
# What a submission sends: a media type a driverless queue converts from, and a
# document the queue's filters can rasterize, which printing a job requires.
DOCUMENT_FORMAT = "application/pdf"


def _pdf() -> bytes:
    """A minimal one-page PDF, with the cross-reference table a filter reads.

    A driverless queue rasterizes the document before it can send it to the device,
    so a job that is to print needs a document the filters accept; a PDF that only
    starts and ends like one is accepted by the scheduler and then goes nowhere.
    """

    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
    )
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


DOCUMENT = _pdf()


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


@pytest.fixture
def administrator() -> cups.CupsClient:
    """A client carrying the administrator credential the peer was given."""

    server = os.environ.get(cups.SERVER_VARIABLE, "").strip() or cups.DEFAULT_SERVER
    username = os.environ.get(USERNAME_VARIABLE, "")
    password = os.environ.get(PASSWORD_VARIABLE, "")
    if not username or not password:
        _skip_or_fail(
            f"the peer's administrator is not configured ({USERNAME_VARIABLE}, "
            f"{PASSWORD_VARIABLE})"
        )
    instance = cups.CupsClient(server, timeout=10.0, username=username, password=password)
    try:
        instance.get_printers()
    except cups.CupsUnavailable as error:
        _skip_or_fail(f"no CUPS server answered at {server}: {error}")
    return instance


@pytest.fixture
def client() -> cups.CupsClient:
    server = os.environ.get(cups.SERVER_VARIABLE, "").strip() or cups.DEFAULT_SERVER
    instance = cups.CupsClient(server, timeout=10.0)
    try:
        instance.get_printers()
    except cups.CupsUnavailable as error:
        _skip_or_fail(f"no CUPS server answered at {server}: {error}")
    return instance


def _group(**values: object) -> ipp.Group:
    """A printer group as a server sends it, with §8.9's attributes named."""

    return ipp.Group(
        ipp.GROUP_PRINTER,
        tuple(
            ipp.Attribute(name.replace("_", "-"), ipp.VALUE_KEYWORD, (value,))
            for name, value in values.items()
        ),
    )


# The value tags the capability attributes carry; a `1setOf` attribute is given
# its values as a tuple, a single-valued one as the value itself.
_CAPABILITY_TAGS = {
    "media_ready": ipp.VALUE_KEYWORD,
    "printer_resolution_supported": ipp.VALUE_RESOLUTION,
    "color_supported": ipp.VALUE_BOOLEAN,
    "sides_supported": ipp.VALUE_KEYWORD,
}


def _capability_group(**values: object) -> ipp.Group:
    """A printer group carrying the attributes capability detection reads."""

    return ipp.Group(
        ipp.GROUP_PRINTER,
        tuple(
            ipp.Attribute(
                name.replace("_", "-"),
                _CAPABILITY_TAGS[name],
                value if isinstance(value, tuple) else (value,),
            )
            for name, value in values.items()
        ),
    )


# The value tags a job group's history attributes carry.
_JOB_TAGS = {
    "job_id": ipp.VALUE_INTEGER,
    "job_name": ipp.VALUE_NAME,
    "job_state": ipp.VALUE_ENUM,
    "time_at_completed": ipp.VALUE_INTEGER,
    "job_impressions": ipp.VALUE_INTEGER,
    "job_impressions_completed": ipp.VALUE_INTEGER,
}


def _job_group(**values: object) -> ipp.Group:
    """A job group as a server sends it, with the history attributes named."""

    return ipp.Group(
        ipp.GROUP_JOB,
        tuple(
            ipp.Attribute(name.replace("_", "-"), _JOB_TAGS[name], (value,))
            for name, value in values.items()
        ),
    )


def test_a_queue_maps_onto_the_published_printer_fields() -> None:
    printer = cups.printer_from_attributes(
        _group(
            printer_name=QUEUE,
            printer_info="OLS Test Printer",
            printer_make_and_model=MAKE_AND_MODEL,
            printer_state=3,
            printer_is_accepting_jobs=True,
        )
    )

    assert printer == cups.DiscoveredPrinter(
        identifier=QUEUE,
        name="OLS Test Printer",
        connection="cups",
        state="idle",
        make_and_model=MAKE_AND_MODEL,
        is_accepting_jobs=True,
    )


def test_a_queue_without_printer_info_is_named_by_its_identifier() -> None:
    printer = cups.printer_from_attributes(_group(printer_name=QUEUE, printer_state=4))

    assert printer is not None
    assert printer.name == QUEUE
    assert printer.state == "processing"


def test_a_state_the_vocabulary_does_not_publish_is_unknown() -> None:
    # 5 is stopped, 6 is outside IPP's vocabulary; an absent attribute is the
    # same "nothing said" answer.
    stopped = cups.printer_from_attributes(_group(printer_name=QUEUE, printer_state=5))
    beyond = cups.printer_from_attributes(_group(printer_name=QUEUE, printer_state=6))
    absent = cups.printer_from_attributes(_group(printer_name=QUEUE))

    assert stopped is not None and stopped.state == "stopped"
    assert beyond is not None and beyond.state == "unknown"
    assert absent is not None and absent.state == "unknown"
    assert absent.is_accepting_jobs is None
    assert absent.make_and_model is None


def test_every_published_capability_maps_from_its_attribute() -> None:
    capabilities = cups.capabilities_from_attributes(
        QUEUE,
        _capability_group(
            media_ready=("iso_a4_210x297mm", "na_letter_8.5x11in"),
            printer_resolution_supported=((300, 300, 3), (600, 600, 3)),
            color_supported=True,
            sides_supported=("one-sided", "two-sided-long-edge"),
        ),
    )

    assert capabilities == cups.PrinterCapabilities(
        printer_id=QUEUE,
        media_sizes=(
            cups.MediaSize("iso_a4_210x297mm", 210.0, 297.0),
            # 8.5 x 11 inches, in the millimetres the schema publishes.
            cups.MediaSize("na_letter_8.5x11in", 215.9, 279.4),
        ),
        resolutions=(300, 600),
        color_supported=True,
        duplex_supported=True,
    )


def test_a_media_name_without_a_size_is_reported_by_name_alone() -> None:
    # The schema's dimensions are optional, and a keyword that states none has no
    # size to publish; naming it is what the printer itself said.
    capabilities = cups.capabilities_from_attributes(
        QUEUE, _capability_group(media_ready=("iso_a4_210x297mm", "iso_designated_long"))
    )

    assert capabilities.media_sizes == (
        cups.MediaSize("iso_a4_210x297mm", 210.0, 297.0),
        cups.MediaSize("iso_designated_long"),
    )


def test_a_resolution_the_schema_cannot_carry_as_dpi_is_left_out() -> None:
    # Units 4 is dots per centimetre, which is not a dots-per-inch figure and whose
    # conversion is not a whole number; the field is an integer dpi. A resolution
    # two entries agree on is one resolution.
    capabilities = cups.capabilities_from_attributes(
        QUEUE,
        _capability_group(
            printer_resolution_supported=((300, 300, 3), (118, 118, 4), (300, 300, 3))
        ),
    )

    assert capabilities.resolutions == (300,)


def test_one_sided_only_is_not_duplex_and_silence_decides_nothing() -> None:
    one_sided = cups.capabilities_from_attributes(
        QUEUE, _capability_group(sides_supported=("one-sided",), color_supported=False)
    )
    silent = cups.capabilities_from_attributes(QUEUE, _capability_group())

    assert one_sided.duplex_supported is False
    assert one_sided.color_supported is False
    assert silent.media_sizes == ()
    assert silent.resolutions == ()
    assert silent.color_supported is None
    assert silent.duplex_supported is None


def test_a_queue_name_the_identifier_pattern_rejects_is_not_a_printer() -> None:
    assert cups.printer_from_attributes(_group(printer_name="my printer")) is None
    assert cups.printer_from_attributes(_group(printer_info="unnamed")) is None


class _Recorder(cups.CupsClient):
    """A client whose transport records the request and answers with a status."""

    def __init__(
        self,
        status: int = ipp.STATUS_SUCCESSFUL_OK,
        *,
        timeout: float = cups.DEFAULT_TIMEOUT,
        submission_timeout: float = cups.DEFAULT_SUBMISSION_TIMEOUT,
        groups: tuple[ipp.Group, ...] = (),
    ) -> None:
        super().__init__(
            "printer.example:631",
            timeout=timeout,
            submission_timeout=submission_timeout,
        )
        self._status = status
        self._groups = groups
        self.sent: list[tuple[str, bytes]] = []
        self.timeouts: list[float] = []

    def _send(self, path: str, payload: bytes, timeout: float) -> ipp.Message:
        self.sent.append((path, payload))
        self.timeouts.append(timeout)
        return ipp.Message((2, 0), self._status, 1, self._groups)


def _sent(client: _Recorder) -> tuple[str, ipp.Message]:
    """The one request the client sent, decoded beside the path it was posted to."""

    path, payload = client.sent[0]
    return path, ipp.decode_message(payload)


def test_a_submission_sends_the_document_after_the_end_tag() -> None:
    client = _Recorder()

    client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT, copies=2)

    path, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # RFC 8011 4.2.1: the media type is the client's to state, and the document
    # follows the end-of-attributes tag rather than arriving as a second body.
    assert path == f"/printers/{QUEUE}"
    assert message.code == ipp.OPERATION_PRINT_JOB
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "printer-uri",
        "document-format",
        "copies",
    )
    assert group.get("printer-uri") == f"ipp://printer.example:631/printers/{QUEUE}"
    assert group.get("document-format") == DOCUMENT_FORMAT
    assert group.get("copies") == 2
    assert message.data == DOCUMENT


def test_a_submission_states_copies_only_when_it_has_them() -> None:
    client = _Recorder()

    client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)

    _, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # An unspecified copy count is the printer's default rather than a value invented
    # here, and a request that creates a job asks for no attributes back.
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "printer-uri",
        "document-format",
    )


def test_a_submission_answers_the_scheduler_job_id() -> None:
    client = _Recorder(groups=(_job_group(job_id=12, job_state=3),))

    job_id = client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)

    # RFC 8011 4.2.1.2: the Print-Job answer names the job the scheduler created, and
    # that id is what the queue follows while the printer holds it.
    assert job_id == 12


def test_a_submission_a_scheduler_does_not_name_is_not_tracked() -> None:
    assert _Recorder().submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT) is None


def test_a_scheduler_that_refuses_the_document_is_an_error() -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_NOT_FOUND)

    # A queue the server no longer has is one refusal among the failures this
    # transport reports, never a submission that looks accepted.
    with pytest.raises(cups.CupsStatusError) as raised:
        client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND


@pytest.mark.parametrize(
    ("method", "operation"),
    [
        ("pause_printer", ipp.OPERATION_PAUSE_PRINTER),
        ("resume_printer", ipp.OPERATION_RESUME_PRINTER),
    ],
)
def test_a_queue_is_stopped_and_started_by_the_standard_operation(
    method: str, operation: int
) -> None:
    client = _Recorder()

    assert getattr(client, method)(QUEUE) is True

    path, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # RFC 8011 4.2.7 and 4.2.8: the queue is named the way every other request
    # names it, the operation asks for no attributes back, and it carries no
    # document.
    assert path == f"/printers/{QUEUE}"
    assert message.code == operation
    assert message.data == b""
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "printer-uri",
    )
    assert group.get("printer-uri") == f"ipp://printer.example:631/printers/{QUEUE}"


@pytest.mark.parametrize("method", ["pause_printer", "resume_printer"])
def test_managing_a_queue_the_server_does_not_have_is_not_a_failure(method: str) -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_NOT_FOUND)

    # A queue that is not there has nothing to stop or start; reading it answers None
    # for the same reason.
    assert getattr(client, method)(QUEUE) is False


@pytest.mark.parametrize("method", ["pause_printer", "resume_printer"])
def test_a_scheduler_that_will_not_be_managed_is_an_error(method: str) -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_FORBIDDEN)

    # Managing a queue is an administrative request, so a client with no credential
    # for the scheduler is refused rather than told the queue is absent.
    with pytest.raises(cups.CupsStatusError) as raised:
        getattr(client, method)(QUEUE)

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_FORBIDDEN


def test_a_submission_waits_on_the_document_for_its_own_timeout() -> None:
    # A query answers an attribute list; a submission carries the document, so the
    # scheduler is allowed the longer wait and a read is not made to share it.
    client = _Recorder(timeout=5.0, submission_timeout=90.0)

    client.get_printers()
    client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)

    assert client.timeouts == [5.0, 90.0]


# Names the published `Printer.identifier` pattern rejects, and one that is not a
# string at all: every one of them would otherwise be interpolated into the request.
_REFUSED_IDENTIFIERS: tuple[object, ...] = ("my printer", "a/b", "", "../queues", 7)

_QUEUE_CALLS: list[Callable[[cups.CupsClient, str], object]] = [
    lambda client, identifier: client.get_printer(identifier),
    lambda client, identifier: client.get_capabilities(identifier),
    lambda client, identifier: client.get_jobs(identifier),
    lambda client, identifier: client.pause_printer(identifier),
    lambda client, identifier: client.resume_printer(identifier),
    lambda client, identifier: client.submit_job(
        identifier, DOCUMENT, document_format=DOCUMENT_FORMAT
    ),
]


@pytest.mark.parametrize(
    "call",
    _QUEUE_CALLS,
    ids=["get_printer", "get_capabilities", "get_jobs", "pause", "resume", "submit"],
)
@pytest.mark.parametrize("identifier", _REFUSED_IDENTIFIERS)
def test_a_queue_identifier_the_schema_rejects_is_refused_before_a_request(
    call: Callable[[cups.CupsClient, str], object], identifier: object
) -> None:
    client = _Recorder()

    # The name becomes the request path and the printer-uri, so a value the published
    # pattern rejects would ask about another resource; naming the caller's mistake
    # beats sending it.
    with pytest.raises(ValueError, match="identifier"):
        call(client, identifier)

    assert client.sent == []


def test_an_endpoint_with_no_server_is_reported_as_unavailable() -> None:
    # A closed loopback port: nothing answers, which is what discovery must say
    # rather than reporting an empty printer list.
    with pytest.raises(cups.CupsUnavailable):
        cups.CupsClient("127.0.0.1:1", timeout=2.0).get_printers()


def test_a_domain_socket_is_refused_and_says_it_needs_tcp() -> None:
    with pytest.raises(cups.CupsUnsupportedServer, match="TCP"):
        cups.CupsClient("/run/cups/cups.sock")


def test_an_endpoint_without_a_port_says_so() -> None:
    with pytest.raises(cups.CupsUnsupportedServer, match="port"):
        cups.CupsClient("localhost:six-thirty-one")


def test_the_client_names_the_endpoint_the_variable_holds() -> None:
    assert cups.CupsClient("printer.example:631").server == "printer.example:631"


class _FakeResponse:
    """The successful, empty answer a server would send to a listing request."""

    def read(self) -> bytes:
        return b"\x02\x00\x00\x00\x00\x00\x00\x01\x03"


class _FakeConnection:
    """A connection that records the headers that would go on the wire."""

    instance: _FakeConnection | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.headers: dict[str, str] = {}
        _FakeConnection.instance = self

    def request(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.headers = dict(headers or {})

    def getresponse(self) -> _FakeResponse:
        return _FakeResponse()

    def close(self) -> None:
        pass


def test_a_client_sends_the_basic_credential_it_was_given(monkeypatch) -> None:
    monkeypatch.setattr(cups.http.client, "HTTPConnection", _FakeConnection)
    client = cups.CupsClient("printer.example:631", username="admin", password="secret")

    client.get_printers()

    connection = _FakeConnection.instance
    assert connection is not None
    # RFC 7617: the user-id and password travel as one base64 pair on every request.
    assert connection.headers["Authorization"] == "Basic YWRtaW46c2VjcmV0"
    assert connection.headers["Content-Type"] == cups.IPP_CONTENT_TYPE


def test_a_client_without_credentials_sends_no_credential(monkeypatch) -> None:
    monkeypatch.setattr(cups.http.client, "HTTPConnection", _FakeConnection)
    client = cups.CupsClient("printer.example:631")

    client.get_printers()

    connection = _FakeConnection.instance
    assert connection is not None
    # Without a credential of its own the client states none, rather than inventing
    # an anonymous one the caller never gave it.
    assert "Authorization" not in connection.headers


def test_a_credential_must_be_a_whole_pair() -> None:
    with pytest.raises(ValueError, match="both"):
        cups.CupsClient("printer.example:631", username="admin")
    with pytest.raises(ValueError, match="both"):
        cups.CupsClient("printer.example:631", password="secret")


def test_a_username_cannot_carry_the_pair_separator() -> None:
    # RFC 7617 joins the two with a colon, so a user-id containing one would state a
    # different credential than the caller gave.
    with pytest.raises(ValueError, match="colon"):
        cups.CupsClient("printer.example:631", username="ad:min", password="secret")


def test_discovery_lists_the_peer_queue(client: cups.CupsClient) -> None:
    identifiers = [printer.identifier for printer in client.get_printers()]

    assert QUEUE in identifiers, identifiers


def test_the_peer_queue_maps_onto_the_published_fields(client: cups.CupsClient) -> None:
    printer = client.get_printer(QUEUE)

    assert printer is not None
    assert printer.identifier == QUEUE
    assert printer.name
    assert printer.connection == "cups"
    assert printer.state in {"idle", "processing", "stopped", "unknown"}
    assert printer.is_accepting_jobs is True
    assert printer.make_and_model is not None
    # CUPS reports one combined string and owns what follows the peer's name.
    assert printer.make_and_model.startswith(MAKE_AND_MODEL), printer.make_and_model


def test_listing_is_ordered_and_agrees_with_asking_for_one_queue(
    client: cups.CupsClient,
) -> None:
    printers = client.get_printers()

    assert [printer.identifier for printer in printers] == sorted(
        printer.identifier for printer in printers
    )
    for listed in printers:
        assert client.get_printer(listed.identifier) == listed


def test_a_queue_the_server_does_not_have_is_not_a_printer(client: cups.CupsClient) -> None:
    assert client.get_printer("no-such-queue") is None


def test_the_peer_queue_reports_the_capabilities_it_publishes(
    client: cups.CupsClient,
) -> None:
    capabilities = client.get_capabilities(QUEUE)

    # The peer's media, resolution, colour and sides are its own defaults, so the
    # test asks what the attributes say rather than which values a device reports.
    # The scheduler reports the media it holds as `media-ready`, and every name it
    # reports states its own size, so the dimensions are a check on the parse.
    assert capabilities is not None
    assert capabilities.printer_id == QUEUE
    assert capabilities.media_sizes
    for media in capabilities.media_sizes:
        assert media.name
        stated = cups.MEDIA_SIZE_PATTERN.match(media.name.rpartition("_")[2])
        if stated is None:
            assert media.width_mm is None and media.height_mm is None
        else:
            assert media.width_mm is not None and media.height_mm is not None
    assert all(isinstance(dpi, int) and dpi > 0 for dpi in capabilities.resolutions)
    assert isinstance(capabilities.color_supported, bool)
    assert isinstance(capabilities.duplex_supported, bool)


def test_a_queue_the_server_does_not_have_has_no_capabilities(
    client: cups.CupsClient,
) -> None:
    assert client.get_capabilities("no-such-queue") is None


def test_the_peer_queue_accepts_a_document(client: cups.CupsClient) -> None:
    # The scheduler creates the job and the call returns; `copies` is the value the API
    # defaults a print job to, so the attribute a consumer will send is exercised here.
    client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT, copies=1)


def test_a_queue_the_server_does_not_have_refuses_the_document(
    client: cups.CupsClient,
) -> None:
    # CUPS answers a Print-Job for an unknown destination with client-error-not-found,
    # the status `get_printer` reads as "no such printer".
    with pytest.raises(cups.CupsStatusError) as raised:
        client.submit_job("no-such-queue", DOCUMENT, document_format=DOCUMENT_FORMAT)

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND


def test_a_finished_job_maps_onto_the_record_its_history_states() -> None:
    job = cups.job_from_attributes(
        _job_group(job_id=7, job_name="Label", job_state=9, time_at_completed=1_700_000_000)
    )

    # `job-state` 9 is RFC 8011 4.3.7's `completed`, and the time it states is the
    # UTC moment of the integral seconds the attribute carries.
    assert job == cups.PrinterJob(
        identifier=7,
        name="Label",
        state="completed",
        completed_at=datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc),
    )


def test_a_job_group_without_a_whole_number_id_is_not_a_record() -> None:
    # A record is referred to by its id, so a group that names none, or names one
    # that is not a whole number, is not a job a history can report.
    assert cups.job_from_attributes(_job_group(job_state=9)) is None
    assert cups.job_from_attributes(_job_group(job_id=True, job_state=9)) is None


def test_a_state_and_a_time_outside_the_vocabulary_decide_nothing() -> None:
    known = cups.job_from_attributes(_job_group(job_id=3, job_state=7))
    beyond = cups.job_from_attributes(_job_group(job_id=4, job_state=10))
    absent = cups.job_from_attributes(_job_group(job_id=5))

    assert known is not None and known.state == "canceled"
    # 10 is outside RFC 8011 4.3.7's vocabulary, and an absent attribute is the same
    # "nothing said" answer rather than a state invented here.
    assert beyond is not None and beyond.state == "unknown"
    assert absent is not None
    assert absent.state == "unknown"
    assert absent.name is None
    assert absent.completed_at is None


def test_an_out_of_band_completion_time_is_no_time() -> None:
    job = cups.job_from_attributes(
        ipp.Group(
            ipp.GROUP_JOB,
            (
                ipp.Attribute("job-id", ipp.VALUE_INTEGER, (4,)),
                # RFC 8011 4.1.5: an out-of-band value carries no bytes and says the
                # printer cannot supply one, which is not a moment.
                ipp.Attribute("time-at-completed", 0x13, (None,)),
            ),
        )
    )

    assert job is not None
    assert job.completed_at is None


class _History(cups.CupsClient):
    """A client whose transport answers with the job groups it was given."""

    def __init__(self, groups: tuple[ipp.Group, ...]) -> None:
        super().__init__("printer.example:631")
        self._groups = groups

    def _send(self, path: str, payload: bytes, timeout: float) -> ipp.Message:
        return ipp.Message((2, 0), ipp.STATUS_SUCCESSFUL_OK, 1, self._groups)


def test_a_history_query_asks_for_the_queue_and_its_finished_jobs() -> None:
    client = _Recorder()

    client.get_jobs(QUEUE)

    path, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # RFC 8011 4.2.6: Get-Jobs names the queue, the selection and the attributes the
    # answer should describe; `completed` is the finished history, not every job.
    assert path == f"/printers/{QUEUE}"
    assert message.code == ipp.OPERATION_GET_JOBS
    assert group is not None
    assert group.get("printer-uri") == f"ipp://printer.example:631/printers/{QUEUE}"
    assert group.get("which-jobs") == cups.WHICH_JOBS_COMPLETED
    assert group.all("requested-attributes") == cups.JOB_ATTRIBUTES


def test_a_history_query_can_ask_for_every_job_the_queue_holds() -> None:
    client = _Recorder()

    client.get_jobs(QUEUE, which_jobs="all")

    _, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    assert group is not None
    assert group.get("which-jobs") == "all"


def test_a_job_selection_the_rfc_does_not_name_is_refused() -> None:
    with pytest.raises(ValueError, match="which-jobs"):
        cups.CupsClient("printer.example:631").get_jobs(QUEUE, which_jobs="everything")


def test_a_history_is_newest_first_and_leaves_out_what_is_not_a_job() -> None:
    client = _History(
        (
            _job_group(job_id=4),
            # An operation group is not a job, however it arrives.
            ipp.Group(
                ipp.GROUP_OPERATION,
                (ipp.Attribute("status-message", ipp.VALUE_TEXT, ("ok",)),),
            ),
            _job_group(job_id=9),
            _job_group(job_id=1),
        )
    )

    jobs = client.get_jobs(QUEUE)

    # A history reads the way a queue fills: the newest job first.
    assert [job.identifier for job in jobs] == [9, 4, 1]


def test_a_tracked_job_is_asked_for_by_its_uri() -> None:
    client = _Recorder(groups=(_job_group(job_id=7, job_state=5),))

    job = client.get_job(7)

    path, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # RFC 8011 4.3.4: Get-Job-Attributes names the job by its own URI, and asks for
    # the state and the impression counts the queue reports progress from.
    assert job is not None and job.identifier == 7 and job.state == "processing"
    assert path == "/jobs/7"
    assert message.code == ipp.OPERATION_GET_JOB_ATTRIBUTES
    assert group is not None
    assert group.get("job-uri") == "ipp://printer.example:631/jobs/7"
    assert group.all("requested-attributes") == cups.JOB_TRACK_ATTRIBUTES


def test_a_job_the_scheduler_does_not_have_is_not_a_record() -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_NOT_FOUND)

    assert client.get_job(7) is None


@pytest.mark.parametrize("job_id", [0, -1, True, "7"])
def test_a_job_id_that_is_not_a_job_number_is_refused(job_id: object) -> None:
    client = _Recorder()

    with pytest.raises(ValueError, match="job id"):
        client.get_job(job_id)

    assert client.sent == []


def test_a_cancellation_names_the_job_by_its_uri() -> None:
    client = _Recorder()

    assert client.cancel_job(7) is True

    path, message = _sent(client)
    group = message.group(ipp.GROUP_OPERATION)

    # RFC 8011 4.3.3: Cancel-Job names the job the way a read of it does and asks for
    # no attributes back, because its answer is the status and nothing else.
    assert path == "/jobs/7"
    assert message.code == ipp.OPERATION_CANCEL_JOB
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "job-uri",
    )
    assert group.get("job-uri") == "ipp://printer.example:631/jobs/7"


@pytest.mark.parametrize(
    "status",
    [ipp.STATUS_CLIENT_ERROR_NOT_FOUND, ipp.STATUS_CLIENT_ERROR_NOT_POSSIBLE],
)
def test_a_job_with_nothing_left_to_stop_is_not_a_failure(status: int) -> None:
    client = _Recorder(status)

    # RFC 8011 4.3.3: a job the scheduler no longer has, and one it will not cancel
    # because it already finished, both mean nothing will print after this.
    assert client.cancel_job(7) is False


def test_a_scheduler_that_forbids_the_cancellation_is_an_error() -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_FORBIDDEN)

    with pytest.raises(cups.CupsStatusError) as raised:
        client.cancel_job(7)

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_FORBIDDEN


@pytest.mark.parametrize("job_id", [0, -1, True, "7"])
def test_a_cancellation_of_something_that_is_not_a_job_is_refused(
    job_id: object,
) -> None:
    client = _Recorder()

    with pytest.raises(ValueError, match="job id"):
        client.cancel_job(job_id)

    assert client.sent == []


def test_a_tracked_job_carries_the_counts_progress_is_read_from() -> None:
    job = cups.job_from_attributes(
        _job_group(job_id=7, job_state=5, job_impressions=4, job_impressions_completed=1)
    )

    assert job is not None
    assert (job.impressions, job.impressions_completed) == (4, 1)


def test_an_impression_count_that_is_not_a_count_states_none() -> None:
    job = cups.job_from_attributes(
        ipp.Group(
            ipp.GROUP_JOB,
            (
                ipp.Attribute("job-id", ipp.VALUE_INTEGER, (7,)),
                ipp.Attribute("job-impressions", ipp.VALUE_INTEGER, (-1,)),
                ipp.Attribute("job-impressions-completed", ipp.VALUE_BOOLEAN, (True,)),
            ),
        )
    )

    assert job is not None
    assert job.impressions is None
    assert job.impressions_completed is None


def test_a_history_query_for_a_queue_the_server_does_not_have_is_an_error() -> None:
    client = _Recorder(ipp.STATUS_CLIENT_ERROR_NOT_FOUND)

    with pytest.raises(cups.CupsStatusError) as raised:
        client.get_jobs(QUEUE)

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND


def test_the_peer_queue_answers_a_job_history_query(client: cups.CupsClient) -> None:
    jobs = client.get_jobs(QUEUE)

    # `completed` is the scheduler's finished history, so every record it answers is
    # a job that ended and carries an id the scheduler assigned.
    assert isinstance(jobs, tuple)
    for job in jobs:
        assert isinstance(job.identifier, int)
        assert job.state in {"completed", "canceled", "aborted"}, job
        if job.completed_at is not None:
            assert job.completed_at.tzinfo is not None


def test_a_submitted_job_appears_in_the_peer_queue_history(
    client: cups.CupsClient,
) -> None:
    before = client.get_jobs(QUEUE, which_jobs="all")

    client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)

    after = client.get_jobs(QUEUE, which_jobs="all")
    known = {job.identifier for job in before}

    # The history is the scheduler's own list, so the job this submission created is
    # in it, whatever state the device has reached by the time it is asked.
    assert any(job.identifier not in known for job in after), after


def test_a_queue_the_server_does_not_have_has_no_history(
    client: cups.CupsClient,
) -> None:
    with pytest.raises(cups.CupsStatusError) as raised:
        client.get_jobs("no-such-queue")

    assert raised.value.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND


def _wait_for_printer_job(
    client: cups.CupsClient, identifier: int, states: set[str], *, timeout: float
) -> cups.PrinterJob | None:
    """The scheduler-held job `identifier` once it reports one of `states`."""

    deadline = time.monotonic() + timeout
    while True:
        job = client.get_job(identifier)
        if job is not None and job.state in states:
            return job
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.5)


def test_the_peer_reports_a_submitted_job_until_it_completes(
    client: cups.CupsClient,
) -> None:
    printer_job_id = client.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)
    assert printer_job_id is not None, "the scheduler named no job for the submission"

    tracked = _wait_for_printer_job(client, printer_job_id, {"completed"}, timeout=60.0)
    if tracked is None:
        last = client.get_job(printer_job_id)
        pytest.fail(f"the scheduler did not finish printer job {printer_job_id}: {last}")
    assert tracked.identifier == printer_job_id


def test_the_peer_stops_a_job_it_has_not_printed(administrator: cups.CupsClient) -> None:
    # A paused queue holds the job where it is, so the cancellation names a job that
    # has not reached the device; RFC 8011 4.3.3 then stops it for good.
    assert administrator.pause_printer(QUEUE) is True
    try:
        known = {
            job.identifier for job in administrator.get_jobs(QUEUE, which_jobs="all")
        }
        printer_job_id = administrator.submit_job(
            QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT
        )
        assert printer_job_id is not None, "the scheduler named no job for the submission"
        held = _wait_for_new_job(administrator, known)
        assert held is not None and held.identifier == printer_job_id, held
        assert administrator.cancel_job(printer_job_id) is True
        stopped = _wait_for_job_state(
            administrator, printer_job_id, {"canceled"}, timeout=30.0
        )
    finally:
        assert administrator.resume_printer(QUEUE) is True

    if stopped is None:
        remaining = next(
            (
                job
                for job in administrator.get_jobs(QUEUE, which_jobs="all")
                if job.identifier == printer_job_id
            ),
            None,
        )
        pytest.fail(f"the scheduler did not cancel printer job {printer_job_id}: {remaining}")
    assert stopped.identifier == printer_job_id


def _wait_for_new_job(
    client: cups.CupsClient, known: set[int], *, timeout: float = 30.0
) -> cups.PrinterJob | None:
    """The newest job the queue reports beyond `known`, or `None` before `timeout`."""

    deadline = time.monotonic() + timeout
    while True:
        jobs = client.get_jobs(QUEUE, which_jobs="all")
        fresh = [job for job in jobs if job.identifier not in known]
        if fresh:
            return fresh[0]
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.5)


def _wait_for_job_state(
    client: cups.CupsClient, identifier: int, states: set[str], *, timeout: float
) -> cups.PrinterJob | None:
    """The job `identifier` once it reports one of `states`, or `None` in time."""

    deadline = time.monotonic() + timeout
    while True:
        jobs = client.get_jobs(QUEUE, which_jobs="all")
        job = next((job for job in jobs if job.identifier == identifier), None)
        if job is not None and job.state in states:
            return job
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.5)


def test_a_paused_queue_holds_a_job_until_it_resumes(
    administrator: cups.CupsClient,
) -> None:
    # RFC 8011 4.2.7: a paused printer still accepts new jobs but must keep them out
    # of `processing`; 4.2.8 lets them print once the queue resumes. The job is
    # identified by the id the scheduler assigned, since no name is sent with it.
    assert administrator.pause_printer(QUEUE) is True
    try:
        paused = administrator.get_printer(QUEUE)
        assert paused is not None and paused.state == "stopped", paused
        known = {job.identifier for job in administrator.get_jobs(QUEUE, which_jobs="all")}
        administrator.submit_job(QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT)
        held = _wait_for_new_job(administrator, known)
        assert held is not None, "the paused queue did not take the job"
        assert held.state in {"pending", "pending-held"}, held
        # A scheduler that had not really stopped would start it within a moment;
        # a second read says the job stayed where the pause left it.
        time.sleep(1.0)
        still = next(
            (
                job
                for job in administrator.get_jobs(QUEUE, which_jobs="all")
                if job.identifier == held.identifier
            ),
            None,
        )
        assert still is not None, "the job left the paused queue's history"
        assert still.state in {"pending", "pending-held"}, still
    finally:
        assert administrator.resume_printer(QUEUE) is True

    printed = _wait_for_job_state(administrator, held.identifier, {"completed"}, timeout=60.0)
    if printed is None:
        remaining = next(
            (
                job
                for job in administrator.get_jobs(QUEUE, which_jobs="all")
                if job.identifier == held.identifier
            ),
            None,
        )
        pytest.fail(f"the resumed queue did not print the job: {remaining}")
