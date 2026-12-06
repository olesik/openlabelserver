"""IPP codec: the binary message format CUPS and IPP printers speak (API §8.9).

An IPP message is a version, an operation or status code and a request id, then
attribute groups closed by an end-of-attributes tag, then any document data.
RFC 8010 defines the encoding and RFC 8011 the semantics. This module is the codec
alone: `encode_request` turns operation attributes into bytes and `decode_message`
turns bytes back into attribute groups, so the transport in `printing.cups` and
the tests can each be reasoned about on its own.

Attributes keep the order they were given, and a value encodes from its tag
alone, so identical input yields identical bytes - nothing here sorts, rounds or
guesses.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

# Delimiter tags open a group and never carry a value (RFC 8010 3.5.1).
GROUP_OPERATION = 0x01
GROUP_JOB = 0x02
END_OF_ATTRIBUTES = 0x03
GROUP_PRINTER = 0x04
GROUP_UNSUPPORTED = 0x05
DELIMITERS = frozenset({GROUP_OPERATION, GROUP_JOB, END_OF_ATTRIBUTES, GROUP_PRINTER,
                        GROUP_UNSUPPORTED})

# Value tags: the subset printer and operation attributes use (RFC 8010 3.5.2).
VALUE_INTEGER = 0x21
VALUE_BOOLEAN = 0x22
VALUE_ENUM = 0x23
VALUE_OCTET_STRING = 0x30
VALUE_RESOLUTION = 0x32
VALUE_RANGE_OF_INTEGER = 0x33
VALUE_TEXT_WITH_LANGUAGE = 0x35
VALUE_NAME_WITH_LANGUAGE = 0x36
VALUE_TEXT = 0x41
VALUE_NAME = 0x42
VALUE_KEYWORD = 0x44
VALUE_URI = 0x45
VALUE_CHARSET = 0x47
VALUE_NATURAL_LANGUAGE = 0x48
VALUE_MIME_MEDIA_TYPE = 0x49

# Tags whose value is UTF-8 text on the wire.
TEXT_TAGS = frozenset({
    VALUE_TEXT,
    VALUE_NAME,
    VALUE_KEYWORD,
    VALUE_URI,
    VALUE_CHARSET,
    VALUE_NATURAL_LANGUAGE,
    VALUE_MIME_MEDIA_TYPE,
})
# Out-of-band tags report a value the printer cannot supply (RFC 8011 4.1.5);
# the message carries no bytes for them.
OUT_OF_BAND = frozenset(range(0x10, 0x20))

# Operations this subsystem calls: seven standard ones and one CUPS extension
# (RFC 8011 4.2). Print-Job 0x0002 creates a job from the document the message
# carries after its attributes, Cancel-Job 0x0008 stops a job the scheduler holds
# (4.3.3), Get-Jobs 0x000A lists the jobs a queue holds, Get-Job-Attributes 0x0009
# answers for one job the scheduler holds, and Get-Printer-Attributes 0x000B answers
# one queue's attributes; Pause-Printer 0x0010 and Resume-Printer 0x0011 stop and
# start that queue's printing (4.2.7 and 4.2.8). CUPS-Get-Printers 0x4002 is the CUPS
# extension that lists the server's queues.
OPERATION_PRINT_JOB = 0x0002
OPERATION_CANCEL_JOB = 0x0008
OPERATION_GET_JOB_ATTRIBUTES = 0x0009
OPERATION_GET_JOBS = 0x000A
OPERATION_GET_PRINTER_ATTRIBUTES = 0x000B
OPERATION_PAUSE_PRINTER = 0x0010
OPERATION_RESUME_PRINTER = 0x0011
OPERATION_CUPS_GET_PRINTERS = 0x4002

# Status codes: the successful answer, the two a scheduler answers a job it cannot
# act on — no such job, and one it will not stop — the one discovery reads as "no such
# printer" rather than a failure, and the one a scheduler answers a client it will not
# let manage a queue (RFC 8011 Appendix B).
STATUS_SUCCESSFUL_OK = 0x0000
STATUS_CLIENT_ERROR_FORBIDDEN = 0x0401
STATUS_CLIENT_ERROR_NOT_POSSIBLE = 0x0404
STATUS_CLIENT_ERROR_NOT_FOUND = 0x0406


class IppError(Exception):
    """An IPP message cannot be encoded, or the bytes are not one."""


@dataclass(frozen=True)
class Attribute:
    """One attribute and the values the message carries for it, in order."""

    name: str
    tag: int
    values: tuple[Any, ...]

    def __post_init__(self) -> None:
        if not self.values:
            raise IppError(f"attribute {self.name!r} has no value")


@dataclass(frozen=True)
class Group:
    """The attributes one delimiter tag introduces."""

    tag: int
    attributes: tuple[Attribute, ...]

    def get(self, name: str, default: Any = None) -> Any:
        """The first value of `name`, or `default` when the message omits it."""

        for attribute in self.attributes:
            if attribute.name == name:
                return attribute.values[0]
        return default

    def all(self, name: str) -> tuple[Any, ...]:
        """Every value of `name`, which is how a `1setOf` attribute arrives."""

        return tuple(
            value
            for attribute in self.attributes
            if attribute.name == name
            for value in attribute.values
        )

    def names(self) -> tuple[str, ...]:
        """The attribute names, in the order the message carries them."""

        return tuple(dict.fromkeys(attribute.name for attribute in self.attributes))


@dataclass(frozen=True)
class Message:
    """A decoded IPP message: a response, or a request the codec round-trips."""

    version: tuple[int, int]
    code: int
    request_id: int
    groups: tuple[Group, ...]
    data: bytes = b""

    @property
    def status_code(self) -> int:
        """The status of a response; on a request, the operation id it names."""

        return self.code

    def group(self, tag: int) -> Group | None:
        """The first group `tag` introduces, or `None` when the message has none."""

        for group in self.groups:
            if group.tag == tag:
                return group
        return None

    def groups_of(self, tag: int) -> tuple[Group, ...]:
        """Every group `tag` introduces: one per printer, for a printer listing."""

        return tuple(group for group in self.groups if group.tag == tag)


def encode_request(
    operation_id: int,
    attributes: Sequence[Attribute],
    *,
    request_id: int = 1,
    version: tuple[int, int] = (1, 1),
    group: int = GROUP_OPERATION,
    data: bytes = b"",
) -> bytes:
    """Encode one operation request: header, `attributes` in one group, end tag."""

    if group not in DELIMITERS or group == END_OF_ATTRIBUTES:
        raise IppError(f"{group:#04x} does not open an attribute group")
    if not 0 < request_id <= 0x7FFFFFFF:
        raise IppError(f"request id {request_id} is outside 1..2^31-1")
    parts = [bytes(version), _u16(operation_id), _u32(request_id), bytes([group])]
    parts.extend(_encode_attribute(attribute) for attribute in attributes)
    parts.append(bytes([END_OF_ATTRIBUTES]))
    parts.append(data)
    return b"".join(parts)


def decode_message(payload: bytes) -> Message:
    """Decode a whole IPP message, attributes and any trailing document data."""

    reader = _Reader(payload)
    version = (reader.byte(), reader.byte())
    code = reader.u16()
    request_id = reader.u32()
    groups: list[Group] = []
    attributes: list[Attribute] = []
    current: int | None = None
    while reader.remaining():
        tag = reader.byte()
        if tag == END_OF_ATTRIBUTES:
            if current is not None:
                groups.append(Group(current, tuple(attributes)))
            return Message(version, code, request_id, tuple(groups), reader.rest())
        if tag in DELIMITERS:
            if current is not None:
                groups.append(Group(current, tuple(attributes)))
            current = tag
            attributes = []
            continue
        if current is None:
            raise IppError(f"attribute tag {tag:#04x} arrives before any group delimiter")
        name = _text(reader.read(reader.u16()))
        value = _decode_value(tag, reader.read(reader.u16()))
        if not name:
            # The protocol's short form for the next value of the same attribute.
            if not attributes:
                raise IppError("an attribute value names no attribute before it")
            previous = attributes[-1]
            attributes[-1] = Attribute(previous.name, previous.tag, previous.values + (value,))
        else:
            attributes.append(Attribute(name, tag, (value,)))
    raise IppError("the message ends without an end-of-attributes tag")


def _encode_attribute(attribute: Attribute) -> bytes:
    """Encode one attribute: its name once, then a further value without one.

    RFC 8010 3.1.5 encodes a `1setOf` as further values with a zero-length name.
    Repeating the name instead describes several attributes that happen to share
    it, and a server reading `requested-attributes` then honours only the first.
    """

    name = attribute.name.encode("utf-8")
    chunks = []
    for index, value in enumerate(attribute.values):
        encoded = _encode_value(attribute.tag, value)
        head = bytes([attribute.tag])
        chunks.append(head + _u16(len(name)) + name if index == 0 else head + _u16(0))
        chunks.append(_u16(len(encoded)) + encoded)
    return b"".join(chunks)


def _encode_value(tag: int, value: Any) -> bytes:
    if tag in TEXT_TAGS:
        return str(value).encode("utf-8")
    if tag in (VALUE_INTEGER, VALUE_ENUM):
        return struct.pack(">i", value)
    if tag == VALUE_BOOLEAN:
        return b"\x01" if value else b"\x00"
    if tag == VALUE_OCTET_STRING:
        return bytes(value)
    if tag == VALUE_RESOLUTION:
        across, down, units = value
        return struct.pack(">iiB", across, down, units)
    if tag == VALUE_RANGE_OF_INTEGER:
        lower, upper = value
        return struct.pack(">ii", lower, upper)
    raise IppError(f"value tag {tag:#04x} has no encoding")


def _decode_value(tag: int, raw: bytes) -> Any:
    if tag in OUT_OF_BAND:
        return None
    if tag in TEXT_TAGS:
        return _text(raw)
    if tag in (VALUE_INTEGER, VALUE_ENUM):
        return _unpack(">i", raw)[0]
    if tag == VALUE_BOOLEAN:
        return _unpack(">B", raw)[0] != 0
    if tag == VALUE_OCTET_STRING:
        return raw
    if tag == VALUE_RESOLUTION:
        return _unpack(">iiB", raw)
    if tag == VALUE_RANGE_OF_INTEGER:
        return _unpack(">ii", raw)
    if tag in (VALUE_TEXT_WITH_LANGUAGE, VALUE_NAME_WITH_LANGUAGE):
        # The language is a length-prefixed string ahead of the value itself.
        reader = _Reader(raw)
        reader.read(reader.u16())
        return _text(reader.read(reader.u16()))
    raise IppError(f"value tag {tag:#04x} is not supported")


def _u16(value: int) -> bytes:
    return value.to_bytes(2, "big")


def _u32(value: int) -> bytes:
    return value.to_bytes(4, "big")


def _unpack(fmt: str, raw: bytes) -> tuple[Any, ...]:
    try:
        return struct.unpack(fmt, raw)
    except struct.error as error:
        raise IppError(f"a {fmt!r} value cannot be {len(raw)} bytes: {error}") from None


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise IppError(f"a text value is not UTF-8: {error}") from None


class _Reader:
    """A cursor over the message, so a short or truncated one fails where it ends."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self._offset = 0

    def remaining(self) -> int:
        return len(self._payload) - self._offset

    def read(self, count: int) -> bytes:
        end = self._offset + count
        if count < 0 or end > len(self._payload):
            raise IppError(
                f"the message is {len(self._payload)} bytes and ends before byte {end}"
            )
        chunk = self._payload[self._offset:end]
        self._offset = end
        return chunk

    def byte(self) -> int:
        return self.read(1)[0]

    def u16(self) -> int:
        return int.from_bytes(self.read(2), "big")

    def u32(self) -> int:
        return int.from_bytes(self.read(4), "big")

    def rest(self) -> bytes:
        return self.read(self.remaining())
