"""Where a printed label lands on the media, measured on the CI peer (ConformanceSpec 13.2).

`PH-101`, `PH-102` and `PH-103` ask where a label lands on paper, within `0.5` mm,
`0.5%` and `0.2` degrees. Paper needs a printer and a measuring device, so §13.2
reports those as `not-tested` when neither is there and this file claims none of
them. What the CI peer can observe is the print path up to the device input: the
document a scheduler hands the device, the media and resolution the device
declares, and whether the label sits where the StockSpec says it does when the
bytes are rasterized at that resolution.

The peer is a second `ippeveprinter` with `na_letter_8.5x11in` media and `300` dpi
declared in `tests/fixtures/ipp_geometry_printer.conf`, behind a raw CUPS queue.
The document is the published Avery 5160 stock, translated by API §9.2.1 and
rendered with a 5 mm mark at each label frame's origin, so the marks the raster
carries are the frames StockSpec names. `PH-104` (feed repeatability) and a
device's own mechanical error stay unmeasurable here.

The specification-test job starts the printer and sets
`OPENLABEL_CUPS_GEOMETRY_QUEUE`, `OPENLABEL_IPP_GEOMETRY` and
`OPENLABEL_CUPS_GEOMETRY_SPOOL`; without them these tests skip, and with
`OPENLABEL_CUPS_REQUIRED` set they fail instead, the way the other peer tests do.
"""

from __future__ import annotations

import http.client
import math
import os
import shutil
import statistics
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

import pytest
import yaml

import renderer.output
from backend import jobs
from printing import cups, ipp

ROOT = Path(__file__).resolve().parents[1]
# The published stock whose page, label and pitch the marks must follow.
STOCK = ROOT / "specs" / "stockspec" / "examples" / "avery_5160.yaml"
# The media type the raw queue carries to the device unchanged.
DOCUMENT_FORMAT = "application/postscript"

# The queue on `CUPS_SERVER`, the device that declares the media and resolution, and
# the directory it keeps its job files in.
QUEUE_VARIABLE = "OPENLABEL_CUPS_GEOMETRY_QUEUE"
DEVICE_VARIABLE = "OPENLABEL_IPP_GEOMETRY"
SPOOL_VARIABLE = "OPENLABEL_CUPS_GEOMETRY_SPOOL"
# The caller's statement that the peer must exist; CI sets it.
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"

# ConformanceSpec §13.2's limits. A rasterized mark is read to one pixel, which at
# 300 dpi is 0.085 mm, well inside each of them.
REGISTRATION_MM = 0.5
SCALE_RATIO = 0.005
SKEW_DEGREES = 0.2
# The mark painted at each frame's origin, in millimetres of the label's own frame.
MARK_MM = 5.0
# How long the device has to spool a job the scheduler accepted.
SPOOL_TIMEOUT = 60.0


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


def _ghostscript() -> str | None:
    """The Ghostscript executable that rasterizes the spooled document."""

    for candidate in (os.environ.get("OPENLABEL_GS"), "gs", "gswin64c", "gswin32c"):
        if candidate and shutil.which(candidate):
            return candidate
    return None


def _stock() -> dict[str, object]:
    """The published StockSpec document the marks are placed by."""

    return yaml.safe_load(STOCK.read_text(encoding="utf-8"))


def _document(stock: dict[str, object]) -> dict[str, object]:
    """A RenderSpec whose stock is `stock` and whose labels mark their own origin.

    Every record the grid holds is filled, because a frame without one paints
    nothing: the marks the raster carries are then exactly the frames StockSpec
    names, at the origins `renderer.layout` computes from its margins and pitch.
    """

    geometry = jobs.translate(stock)
    grid = stock["grid"]
    rows, columns = grid["rows"], grid["columns"]
    return {
        "renderspec": "1.0",
        "id": "geometry_marks",
        "name": "Geometry marks",
        "output": {"format": "postscript", "color_space": "rgb", "compress": False},
        **geometry,
        "data": [{"slot": index} for index in range(rows * columns)],
        "layers": [
            {
                "id": "marks",
                "name": "Marks",
                "objects": [
                    {
                        "id": "mark",
                        "type": "rect",
                        "x": 0.0,
                        "y": 0.0,
                        "width": MARK_MM,
                        "height": MARK_MM,
                        "fill_color": "#000000",
                    }
                ],
            }
        ],
    }


@dataclass(frozen=True)
class Raster:
    """A rasterized page: its pixels, and the resolution it was drawn at."""

    width: int
    height: int
    pixels: bytes
    dpi: int

    def pixels_for(self, value: float) -> int:
        """`value` millimetres as a whole pixel count."""

        return round(value * self.dpi / 25.4)

    def mm_for(self, pixels: float) -> float:
        """`pixels` as the millimetres they measure."""

        return pixels * 25.4 / self.dpi


def _read_pgm(payload: bytes, dpi: int) -> Raster:
    """The binary PGM Ghostscript writes, as a page of one-byte grey samples."""

    if not payload.startswith(b"P5"):
        raise AssertionError("Ghostscript did not write a binary PGM")
    index = 2
    fields: list[int] = []
    while len(fields) < 3:
        if payload[index : index + 1].isspace():
            index += 1
        elif payload[index : index + 1] == b"#":
            while payload[index : index + 1] not in {b"\n", b"\r"}:
                index += 1
        else:
            start = index
            while not payload[index : index + 1].isspace():
                index += 1
            fields.append(int(payload[start:index]))
    width, height, maximum = fields
    if maximum != 255:
        raise AssertionError(f"the raster's samples are 0..{maximum}, not one-byte grey")
    # Exactly one whitespace byte follows the maximum in a binary PGM.
    pixels = payload[index + 1 :]
    if len(pixels) < width * height:
        raise AssertionError(f"the raster is {len(pixels)} bytes for {width} x {height}")
    return Raster(width=width, height=height, pixels=pixels, dpi=dpi)


def _rasterize(executable: str, artifact: bytes, dpi: int) -> Raster:
    """Draw `artifact` the way the device would: page-sized, at the declared dpi."""

    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "spooled.ps"
        rendered = Path(directory) / "rendered.pgm"
        source.write_bytes(artifact)
        result = subprocess.run(
            [
                executable,
                "-q",
                "-dNOPAUSE",
                "-dBATCH",
                "-dSAFER",
                "-sDEVICE=pgmraw",
                f"-r{dpi}",
                f"-sOutputFile={rendered}",
                str(source),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            raise AssertionError(f"Ghostscript refused the document: {result.stderr}")
        return _read_pgm(rendered.read_bytes(), dpi)


def _dark_bounds(
    raster: Raster, left: float, top: float, right: float, bottom: float
) -> tuple[float, float] | None:
    """The top-left of the dark pixels inside a millimetre window, or `None`."""

    x0, x1 = raster.pixels_for(left), raster.pixels_for(right)
    y0, y1 = raster.pixels_for(top), raster.pixels_for(bottom)
    xs: list[int] = []
    ys: list[int] = []
    for y in range(max(0, y0), min(raster.height, y1)):
        row = raster.pixels[y * raster.width : (y + 1) * raster.width]
        dark = [x for x in range(max(0, x0), min(raster.width, x1)) if row[x] < 128]
        if dark:
            xs.extend((dark[0],))
            ys.append(y)
    if not xs:
        return None
    return raster.mm_for(min(xs)), raster.mm_for(min(ys))


def _frames(stock: dict[str, object]) -> list[tuple[int, int, float, float]]:
    """Every frame's row, column and origin, the way StockSpec Section 6.2 fixes them."""

    margins = stock["margins"]
    pitch = stock["pitch"]
    rows, columns = stock["grid"]["rows"], stock["grid"]["columns"]
    return [
        (
            row,
            column,
            margins["left"] + column * pitch["horizontal"],
            margins["top"] + row * pitch["vertical"],
        )
        for row in range(rows)
        for column in range(columns)
    ]


def _marks(raster: Raster, stock: dict[str, object]) -> list[tuple[int, int, float, float]]:
    """Each frame with the top-left the raster painted, raising when one is blank."""

    found: list[tuple[int, int, float, float]] = []
    for row, column, left, top in _frames(stock):
        # The mark starts at the frame's origin, and no frame is narrower than
        # 25 mm, so a window two millimetres either side cannot see its neighbour.
        bounds = _dark_bounds(raster, left - 2.0, top - 2.0, left + 7.0, top + 7.0)
        if bounds is None:
            pytest.fail(f"frame row {row} column {column} painted no mark at {left}, {top} mm")
        found.append((row, column, bounds[0], bounds[1]))
    return found


def _assert_geometry(raster: Raster, stock: dict[str, object]) -> str:
    """Check the painted frames against the stock, and report what was measured."""

    marks = _marks(raster, stock)
    nominal = _frames(stock)
    offsets_x = [mark[2] - frame[2] for mark, frame in zip(marks, nominal)]
    offsets_y = [mark[3] - frame[3] for mark, frame in zip(marks, nominal)]
    offset_x = statistics.median(offsets_x)
    offset_y = statistics.median(offsets_y)

    columns = stock["grid"]["columns"]
    top_row = [mark for mark in marks if mark[0] == 0]
    horizontal_pitch = stock["pitch"]["horizontal"]
    vertical_pitch = stock["pitch"]["vertical"]
    measured_span = top_row[-1][2] - top_row[0][2]
    nominal_span = (columns - 1) * horizontal_pitch
    scale_x = measured_span / nominal_span - 1.0
    measured_height = marks[-columns][3] - marks[0][3]
    nominal_height = (stock["grid"]["rows"] - 1) * vertical_pitch
    scale_y = measured_height / nominal_height - 1.0

    mean_x = statistics.fmean(mark[2] for mark in top_row)
    mean_y = statistics.fmean(mark[3] for mark in top_row)
    slope = sum((mark[2] - mean_x) * (mark[3] - mean_y) for mark in top_row) / sum(
        (mark[2] - mean_x) ** 2 for mark in top_row
    )
    skew = math.degrees(math.atan(slope))

    summary = (
        f"{len(marks)} frames at {raster.dpi} dpi: offset ({offset_x:+.3f}, "
        f"{offset_y:+.3f}) mm, scale ({scale_x * 100:+.3f}, {scale_y * 100:+.3f}) %, "
        f"skew {skew:+.3f} degrees"
    )
    assert abs(offset_x) <= REGISTRATION_MM, summary
    assert abs(offset_y) <= REGISTRATION_MM, summary
    assert abs(scale_x) <= SCALE_RATIO, summary
    assert abs(scale_y) <= SCALE_RATIO, summary
    assert abs(skew) <= SKEW_DEGREES, summary
    return summary


def _device_attributes(endpoint: str) -> ipp.Message:
    """Ask the device itself for the media and resolutions it declares.

    A printer's own `printer-uri` is `ipp://host:port/`, which is the resource
    `ippeveprinter` answers `Get-Printer-Attributes` for; the queue a scheduler
    publishes would only report the scheduler's answer.
    """

    host, _, port = endpoint.partition(":")
    payload = ipp.encode_request(
        ipp.OPERATION_GET_PRINTER_ATTRIBUTES,
        (
            ipp.Attribute("attributes-charset", ipp.VALUE_CHARSET, ("utf-8",)),
            ipp.Attribute("attributes-natural-language", ipp.VALUE_NATURAL_LANGUAGE, ("en",)),
            ipp.Attribute("printer-uri", ipp.VALUE_URI, (f"ipp://{endpoint}/",)),
            ipp.Attribute(
                "requested-attributes",
                ipp.VALUE_KEYWORD,
                ("media-ready", "printer-resolution-supported"),
            ),
        ),
    )
    connection = http.client.HTTPConnection(host, int(port or cups.DEFAULT_PORT), timeout=10.0)
    try:
        connection.request(
            "POST", "/", body=payload, headers={"Content-Type": cups.IPP_CONTENT_TYPE}
        )
        body = connection.getresponse().read()
    finally:
        connection.close()
    message = ipp.decode_message(body)
    assert message.status_code == ipp.STATUS_SUCCESSFUL_OK, message.status_code
    return message


def _declaration(message: ipp.Message) -> tuple[str, int]:
    """The media name and the dots-per-inch the device declares."""

    group = message.group(ipp.GROUP_PRINTER)
    assert group is not None
    media = [value for value in group.all("media-ready") if isinstance(value, str)]
    resolutions = [
        value[0]
        for value in group.all("printer-resolution-supported")
        if isinstance(value, tuple) and value[2] == cups.RESOLUTION_UNIT_DPI
    ]
    assert media, "the device declared no media-ready"
    assert resolutions, "the device declared no dots-per-inch resolution"
    return media[0], resolutions[0]


def _wait_for_spool(directory: Path, before: set[Path]) -> Path:
    """The document the device spooled for the job, once it has stopped growing."""

    deadline = time.monotonic() + SPOOL_TIMEOUT
    stable: tuple[Path, int] | None = None
    while time.monotonic() < deadline:
        spooled = sorted(
            path
            for path in directory.glob("*.ps")
            if path not in before and path.stat().st_size > 0
        )
        if spooled:
            size = spooled[0].stat().st_size
            if stable is not None and stable == (spooled[0], size):
                return spooled[0]
            stable = (spooled[0], size)
        time.sleep(0.25)
    raise AssertionError(f"no document appeared in {directory} within {SPOOL_TIMEOUT} s")


@pytest.fixture()
def peer() -> tuple[cups.CupsClient, str, Path]:
    """The raw queue, the device endpoint and the directory it spools into."""

    server = os.environ.get(cups.SERVER_VARIABLE, "").strip() or cups.DEFAULT_SERVER
    queue = os.environ.get(QUEUE_VARIABLE, "").strip()
    device = os.environ.get(DEVICE_VARIABLE, "").strip()
    spool = os.environ.get(SPOOL_VARIABLE, "").strip()
    if not queue or not device or not spool:
        _skip_or_fail(
            f"{QUEUE_VARIABLE}, {DEVICE_VARIABLE} and {SPOOL_VARIABLE} must name the "
            "geometry peer"
        )
    directory = Path(spool)
    if not directory.is_dir():
        _skip_or_fail(f"{SPOOL_VARIABLE} names {spool!r}, which is not a directory")
    return cups.CupsClient(server, timeout=10.0), device, directory


def test_the_measurement_reads_the_stock_geometry() -> None:
    """The raster the device would draw places every frame where StockSpec says.

    This is the measurement itself, without a printer: the peer needs a server and a
    declared resolution, and the check is that the frames of the published stock are
    read back from the painted page.
    """

    executable = _ghostscript()
    if executable is None:
        _skip_or_fail("Ghostscript rasterizes the spooled document and was not found")
    stock = _stock()
    artifact = renderer.output.artifact(_document(stock), format="postscript")

    raster = _rasterize(executable, artifact, 300)
    summary = _assert_geometry(raster, stock)

    page = stock["page"]
    assert raster.width == raster.pixels_for(page["width"])
    assert raster.height == raster.pixels_for(page["height"])
    assert f"{len(_frames(stock))} frames" in summary


def test_the_peer_declares_the_media_and_resolution_it_is_measured_at(
    peer: tuple[cups.CupsClient, str, Path],
) -> None:
    """The device answers with the media and resolution the peer file declares."""

    _, device, _ = peer
    stock = _stock()
    media, dpi = _declaration(_device_attributes(device))

    size = cups.media_size(media)
    assert (size.width_mm, size.height_mm) == (stock["page"]["width"], stock["page"]["height"])
    assert dpi > 0


def test_the_peer_prints_the_label_where_the_stock_places_it(
    peer: tuple[cups.CupsClient, str, Path],
) -> None:
    """A submitted label is spooled onto the declared media and measured there."""

    executable = _ghostscript()
    if executable is None:
        _skip_or_fail("Ghostscript rasterizes the spooled document and was not found")
    client, device, spool = peer
    stock = _stock()
    media, dpi = _declaration(_device_attributes(device))
    size = cups.media_size(media)
    assert (size.width_mm, size.height_mm) == (stock["page"]["width"], stock["page"]["height"]), (
        f"the device is loaded with {media}, and the stock's page is "
        f"{stock['page']['width']} x {stock['page']['height']} mm"
    )

    artifact = renderer.output.artifact(_document(stock), format="postscript")
    before = set(spool.glob("*"))
    client.submit_job(
        os.environ[QUEUE_VARIABLE], artifact, document_format=DOCUMENT_FORMAT
    )
    spooled = _wait_for_spool(spool, before)

    # The raw queue carries the document to the device unchanged, so what is
    # measured is the bytes this service emitted, not a scheduler's rendering of them.
    assert spooled.read_bytes() == artifact

    raster = _rasterize(executable, spooled.read_bytes(), dpi)
    summary = _assert_geometry(raster, stock)

    assert raster.mm_for(raster.width) == pytest.approx(stock["page"]["width"], abs=0.1)
    assert f"{len(_frames(stock))} frames at {dpi} dpi" in summary
