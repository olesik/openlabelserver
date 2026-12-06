"""The IPP codec, pinned at the bytes it writes and the values it reads.

The wire format is RFC 8010's: a version, an operation or status code and a
request id, then attribute groups and the end-of-attributes tag. A request the
codec writes has to be the bytes a CUPS server parses, so the encoding is checked
against the header and tags the RFC numbers; responses are decoded from bytes put
together by a small writer below that shares no code with `printing.ipp`, so a
decode test is not the codec agreeing with itself.
"""

from __future__ import annotations

import pytest

from printing import ipp

# Print-Job: the standard operation that creates a job from the document it carries.
PRINT_JOB = 0x0002
# Get-Printer-Attributes: the standard operation a single-printer request names.
# Its number is pinned, because 0x0009 is Get-Job-Attributes and a server answers
# that with "printer-uri but no job-id" instead of failing to route the operation.
GET_PRINTER_ATTRIBUTES = 0x000B
# Get-Jobs: the standard operation that lists the jobs a queue holds.
GET_JOBS = 0x000A
# Cancel-Job: the standard operation that stops a job the scheduler holds.
CANCEL_JOB = 0x0008


def test_get_job_attributes_is_the_operation_for_one_job() -> None:
    # RFC 8011 4.3.4: 0x0009 asks for one job the scheduler holds; 0x000B is the
    # printer's own attributes, and a server answers it with no job group.
    assert ipp.OPERATION_GET_JOB_ATTRIBUTES == 0x0009


def test_cancel_job_is_numbered_eighth_and_names_the_job_by_uri() -> None:
    payload = ipp.encode_request(
        ipp.OPERATION_CANCEL_JOB,
        [ipp.Attribute("job-uri", ipp.VALUE_URI, ("ipp://printer.example:631/jobs/7",))],
        request_id=10,
    )

    # RFC 8011 4.3.3 numbers Cancel-Job 0x0008, one below Get-Job-Attributes, and it
    # names the job the way a read of it does, since the scheduler has no other handle.
    assert ipp.OPERATION_CANCEL_JOB == CANCEL_JOB
    assert payload[2:4] == b"\x00\x08"
    group = ipp.decode_message(payload).group(ipp.GROUP_OPERATION)
    assert group is not None
    assert group.get("job-uri") == "ipp://printer.example:631/jobs/7"


def _u16(value: int) -> bytes:
    return value.to_bytes(2, "big")


def _u32(value: int) -> bytes:
    return value.to_bytes(4, "big")


def _attribute(tag: int, name: str, value: bytes) -> bytes:
    encoded = name.encode("utf-8")
    return bytes([tag]) + _u16(len(encoded)) + encoded + _u16(len(value)) + value


def _response(*, status: int = ipp.STATUS_SUCCESSFUL_OK) -> bytes:
    """A response body written byte by byte, in the order RFC 8010 requires."""

    return b"".join(
        [
            b"\x02\x00",
            _u16(status),
            _u32(11),
            bytes([ipp.GROUP_OPERATION]),
            _attribute(ipp.VALUE_CHARSET, "attributes-charset", b"utf-8"),
            _attribute(ipp.VALUE_NATURAL_LANGUAGE, "attributes-natural-language", b"en"),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_NAME, "printer-name", b"ols-test"),
            _attribute(ipp.VALUE_TEXT, "printer-info", b"OLS Test Printer"),
            _attribute(ipp.VALUE_ENUM, "printer-state", _u32(3)),
            _attribute(ipp.VALUE_BOOLEAN, "printer-is-accepting-jobs", b"\x01"),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )


def test_a_request_starts_with_its_version_operation_and_request_id() -> None:
    payload = ipp.encode_request(
        GET_PRINTER_ATTRIBUTES,
        [ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",))],
        request_id=7,
    )

    # IPP/1.1, Get-Printer-Attributes, request id 7 (RFC 8010 3.1).
    assert payload[:2] == b"\x01\x01"
    assert payload[2:4] == b"\x00\x0b"
    assert payload[4:8] == b"\x00\x00\x00\x07"
    assert payload[8] == ipp.GROUP_OPERATION
    assert payload[-1] == ipp.END_OF_ATTRIBUTES
    assert ipp.OPERATION_GET_PRINTER_ATTRIBUTES == GET_PRINTER_ATTRIBUTES


def test_print_job_is_numbered_first_and_carries_the_document_after_the_end_tag() -> None:
    payload = ipp.encode_request(
        ipp.OPERATION_PRINT_JOB,
        [ipp.Attribute("document-format", ipp.VALUE_MIME_MEDIA_TYPE, ("application/pdf",))],
        request_id=5,
        data=b"%PDF-1.4",
    )

    # RFC 8011 4.2.1 numbers Print-Job 0x0002 and puts the file after the
    # end-of-attributes tag, so one message is a request together with its document.
    assert ipp.OPERATION_PRINT_JOB == PRINT_JOB
    assert payload[2:4] == b"\x00\x02"
    message = ipp.decode_message(payload)
    assert message.status_code == PRINT_JOB
    assert message.data == b"%PDF-1.4"
    group = message.group(ipp.GROUP_OPERATION)
    assert group is not None
    assert group.get("document-format") == "application/pdf"


def test_operation_attributes_round_trip_through_the_message() -> None:
    attributes = [
        ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
        ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
        ipp.Attribute(
            "requested-attributes", ipp.VALUE_KEYWORD, ("printer-name", "printer-info")
        ),
    ]

    message = ipp.decode_message(
        ipp.encode_request(ipp.OPERATION_CUPS_GET_PRINTERS, attributes, request_id=3)
    )

    assert message.version == (1, 1)
    assert message.status_code == ipp.OPERATION_CUPS_GET_PRINTERS
    assert message.request_id == 3
    group = message.group(ipp.GROUP_OPERATION)
    assert group is not None
    assert group.names() == (
        "attributes-charset",
        "attributes-natural-language",
        "requested-attributes",
    )
    assert group.get("attributes-charset") == "utf-8"
    assert group.all("requested-attributes") == ("printer-name", "printer-info")


def test_a_further_value_of_an_attribute_carries_no_name() -> None:
    payload = ipp.encode_request(
        1, [ipp.Attribute("requested-attributes", ipp.VALUE_KEYWORD, ("a", "b"))]
    )

    # RFC 8010 3.1.5: a `1setOf` is further values with a zero-length name, which
    # is what makes a server read both; two attributes called the same thing are
    # two attributes, and `requested-attributes` then answers only the first.
    assert payload.endswith(b"\x44\x00\x00\x00\x01b\x03")


def test_a_response_decodes_its_status_and_every_attribute_group() -> None:
    message = ipp.decode_message(_response())

    assert message.version == (2, 0)
    assert message.status_code == ipp.STATUS_SUCCESSFUL_OK
    assert message.request_id == 11
    assert message.data == b""
    assert [group.tag for group in message.groups] == [
        ipp.GROUP_OPERATION,
        ipp.GROUP_PRINTER,
    ]
    printer = message.group(ipp.GROUP_PRINTER)
    assert printer is not None
    assert printer.get("printer-name") == "ols-test"
    assert printer.get("printer-info") == "OLS Test Printer"
    assert printer.get("printer-state") == 3
    assert printer.get("printer-is-accepting-jobs") is True


def test_a_failed_status_is_decoded_rather_than_rejected() -> None:
    message = ipp.decode_message(_response(status=ipp.STATUS_CLIENT_ERROR_NOT_FOUND))

    # The codec reports the status; reading it as "no such printer" is the
    # caller's decision.
    assert message.status_code == ipp.STATUS_CLIENT_ERROR_NOT_FOUND


def test_every_group_a_listing_carries_is_readable() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_NAME, "printer-name", b"a"),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_NAME, "printer-name", b"b"),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    message = ipp.decode_message(payload)

    groups = message.groups_of(ipp.GROUP_PRINTER)
    assert [group.get("printer-name") for group in groups] == ["a", "b"]
    assert message.group(ipp.GROUP_JOB) is None


def test_a_repeated_attribute_keeps_every_value() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_KEYWORD, "printer-state-reasons", b"none"),
            _attribute(ipp.VALUE_KEYWORD, "printer-state-reasons", b"media-empty"),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_PRINTER)

    assert group is not None
    assert group.all("printer-state-reasons") == ("none", "media-empty")
    assert group.get("printer-state-reasons") == "none"


def test_the_short_form_of_a_further_value_joins_the_attribute_before_it() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_KEYWORD, "printer-state-reasons", b"none"),
            _attribute(ipp.VALUE_KEYWORD, "", b"media-empty"),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_PRINTER)

    assert group is not None
    assert group.names() == ("printer-state-reasons",)
    assert group.all("printer-state-reasons") == ("none", "media-empty")


def test_a_value_with_a_language_decodes_to_the_value() -> None:
    value = _u16(2) + b"en" + _u16(len(b"A printer")) + b"A printer"
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(ipp.VALUE_TEXT_WITH_LANGUAGE, "printer-info", value),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_PRINTER)

    assert group is not None
    assert group.get("printer-info") == "A printer"


def test_an_out_of_band_value_decodes_to_nothing() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(0x13, "printer-make-and-model", b""),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_PRINTER)

    assert group is not None
    assert group.get("printer-make-and-model") is None


def test_document_data_after_the_end_tag_is_kept() -> None:
    payload = _response() + b"document bytes"

    assert ipp.decode_message(payload).data == b"document bytes"


def test_a_truncated_message_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="ends before byte"):
        ipp.decode_message(_response()[:20])


def test_a_message_without_an_end_of_attributes_tag_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="end-of-attributes"):
        ipp.decode_message(_response()[: -1])


def test_a_value_tag_the_codec_does_not_know_is_rejected() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(1),
            bytes([ipp.GROUP_PRINTER]),
            _attribute(0x7F, "printer-name", b"x"),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    with pytest.raises(ipp.IppError, match="not supported"):
        ipp.decode_message(payload)


def test_encoding_a_value_the_codec_cannot_write_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="no encoding"):
        ipp.encode_request(1, [ipp.Attribute("x", 0x7F, (b"x",))])


def test_an_attribute_with_no_value_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="has no value"):
        ipp.Attribute("printer-name", ipp.VALUE_NAME, ())


def test_a_delimiter_that_opens_no_group_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="does not open an attribute group"):
        ipp.encode_request(1, [], group=ipp.END_OF_ATTRIBUTES)


def test_a_request_id_outside_the_protocol_range_is_rejected() -> None:
    with pytest.raises(ipp.IppError, match="request id"):
        ipp.encode_request(1, [], request_id=0)


def test_get_jobs_is_numbered_tenth_and_names_the_queue_and_the_selection() -> None:
    payload = ipp.encode_request(
        ipp.OPERATION_GET_JOBS,
        [
            ipp.Attribute(
                "printer-uri", ipp.VALUE_URI, ("ipp://printer.example:631/printers/ols-test",)
            ),
            ipp.Attribute("which-jobs", ipp.VALUE_KEYWORD, ("completed",)),
        ],
        request_id=9,
    )

    # RFC 8011 4.2.6 numbers Get-Jobs 0x000A, one below Get-Printer-Attributes.
    assert ipp.OPERATION_GET_JOBS == GET_JOBS
    assert payload[2:4] == b"\x00\x0a"
    group = ipp.decode_message(payload).group(ipp.GROUP_OPERATION)
    assert group is not None
    assert group.get("printer-uri") == "ipp://printer.example:631/printers/ols-test"
    assert group.get("which-jobs") == "completed"


def test_a_job_listing_decodes_one_group_for_each_job() -> None:
    payload = b"".join(
        [
            b"\x01\x01",
            _u16(ipp.STATUS_SUCCESSFUL_OK),
            _u32(12),
            bytes([ipp.GROUP_OPERATION]),
            _attribute(ipp.VALUE_CHARSET, "attributes-charset", b"utf-8"),
            bytes([ipp.GROUP_JOB]),
            _attribute(ipp.VALUE_INTEGER, "job-id", _u32(7)),
            _attribute(ipp.VALUE_ENUM, "job-state", _u32(9)),
            bytes([ipp.GROUP_JOB]),
            _attribute(ipp.VALUE_INTEGER, "job-id", _u32(8)),
            _attribute(ipp.VALUE_ENUM, "job-state", _u32(7)),
            bytes([ipp.END_OF_ATTRIBUTES]),
        ]
    )

    message = ipp.decode_message(payload)

    # RFC 8011 4.2.6.2 answers one job group per job, so a history is the groups the
    # message carries and not one attribute set that repeats itself.
    jobs = message.groups_of(ipp.GROUP_JOB)
    assert [job.get("job-id") for job in jobs] == [7, 8]
    assert [job.get("job-state") for job in jobs] == [9, 7]
    assert message.group(ipp.GROUP_PRINTER) is None


def test_a_boolean_and_a_resolution_encode_from_their_tags() -> None:
    payload = ipp.encode_request(
        1,
        [
            ipp.Attribute("printer-is-accepting-jobs", ipp.VALUE_BOOLEAN, (True,)),
            ipp.Attribute("printer-resolution", ipp.VALUE_RESOLUTION, ((300, 300, 3),)),
        ],
    )

    group = ipp.decode_message(payload).group(ipp.GROUP_OPERATION)

    assert group is not None
    assert group.get("printer-is-accepting-jobs") is True
    assert group.get("printer-resolution") == (300, 300, 3)
