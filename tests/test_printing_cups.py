"""CUPS queue discovery and submission against the peer, and what their answers mean.

`printing.cups` asks the server `CUPS_SERVER` names for its queues, maps each onto
API §8.9's `Printer` fields, asks one queue for the capabilities
`PrinterCapabilities` publishes, and submits a document to it with the standard
`Print-Job` operation (`submit_job`). The **Specification Tests** job runs that server:
it starts `cupsd` with one driverless queue named `ols-test` and sets
`OPENLABEL_CUPS_REQUIRED=1`, so these tests ask CUPS itself rather than a responder
written beside them. A development host with no CUPS skips them and names why, the
way [test_printing_peer.py](test_printing_peer.py) does.

The mapping and request tests need no server: they feed the group a server sends to
`printer_from_attributes` or `capabilities_from_attributes`, and `print_job_request`
builds the bytes a submission sends, so what §8.9's fields mean and what a `Print-Job`
carries are pinned on any machine. The peer is what says a job is accepted and named.
"""

from __future__ import annotations

import os
from typing import NoReturn

import pytest

from printing import cups, ipp

# The caller's statement that the peer must exist; CI sets it, a development
# host that has no CUPS leaves it unset.
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"
# The queue the specification-test job creates.
QUEUE = "ols-test"
# The peer printer's make and model; `lpadmin -m everywhere` builds a driverless
# queue from it and CUPS appends the driver it picked, so the queue reports more.
MAKE_AND_MODEL = "OLS Test Printer"
# What a submission sends: a media type the queue converts from, and a document
# small enough to be one without being a page the peer printer has to render.
DOCUMENT_FORMAT = "application/pdf"
DOCUMENT = (
    b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF\n"
)


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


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


def test_a_print_job_request_carries_the_document_after_the_end_tag() -> None:
    payload = cups.print_job_request(
        "ipp://localhost:631/printers/ols-test",
        DOCUMENT,
        document_format=DOCUMENT_FORMAT,
        job_name="Label 42",
        copies=2,
        request_id=9,
    )

    message = ipp.decode_message(payload)

    # RFC 8011 4.2.1: the media type is the client's to state, and the document
    # follows the end-of-attributes tag rather than arriving as a second body.
    assert message.code == ipp.OPERATION_PRINT_JOB
    assert message.request_id == 9
    group = message.group(ipp.GROUP_OPERATION)
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "printer-uri",
        "job-name",
        "document-format",
        "copies",
    )
    assert group.get("printer-uri") == "ipp://localhost:631/printers/ols-test"
    assert group.get("job-name") == "Label 42"
    assert group.get("document-format") == DOCUMENT_FORMAT
    assert group.get("copies") == 2
    assert message.data == DOCUMENT


def test_a_submission_states_a_name_and_copies_only_when_it_has_them() -> None:
    payload = cups.print_job_request(
        "ipp://localhost:631/printers/ols-test", DOCUMENT, document_format=DOCUMENT_FORMAT
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_OPERATION)

    # A job the caller named nothing and asked for one copy of is the printer's
    # default, so neither attribute is invented on the wire.
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "printer-uri",
        "document-format",
    )


def test_a_successful_answer_is_read_as_the_job_it_created() -> None:
    message = ipp.decode_message(
        ipp.encode_request(
            ipp.STATUS_SUCCESSFUL_OK,
            [
                ipp.Attribute("job-id", ipp.VALUE_INTEGER, (7,)),
                ipp.Attribute("job-uri", ipp.VALUE_URI, ("ipp://localhost:631/jobs/7",)),
            ],
            request_id=1,
            group=ipp.GROUP_JOB,
        )
    )

    assert cups.submitted_job(message) == cups.SubmittedJob(
        job_id=7, uri="ipp://localhost:631/jobs/7"
    )


def test_an_answer_that_names_no_job_is_not_a_submission() -> None:
    message = ipp.decode_message(ipp.encode_request(ipp.STATUS_SUCCESSFUL_OK, [], request_id=1))

    # Nothing can be recorded or asked about, so a success without a job id is
    # reported rather than read as a job that exists.
    with pytest.raises(cups.CupsError, match="without naming the job"):
        cups.submitted_job(message)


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


def test_the_peer_queue_accepts_a_document_and_names_the_job(
    client: cups.CupsClient,
) -> None:
    submitted = client.submit_job(
        QUEUE, DOCUMENT, document_format=DOCUMENT_FORMAT, job_name="OLS submission"
    )

    # The scheduler creates the job and answers it, so the document reached the
    # queue the peer printer is behind; the id is what a job record would keep.
    assert submitted is not None
    assert submitted.job_id > 0
    assert submitted.uri is None or submitted.uri.startswith("ipp://"), submitted.uri


def test_a_queue_the_server_does_not_have_accepts_no_document(
    client: cups.CupsClient,
) -> None:
    # The same "no such printer" answer `get_printer` gives, rather than a
    # submission that looks accepted.
    assert client.submit_job("no-such-queue", DOCUMENT, document_format=DOCUMENT_FORMAT) is None
