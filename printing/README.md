# Printing

Print service for submitting rendered output to physical printers.

## Responsibilities

- Printer discovery (IPP)
- CUPS integration and queue management
- Calibration profile application ([CalibrationSpec](../specs/calibrationspec/))
- Print job history
- Raw PostScript submission
- Printer capability detection

## Status

Calibration is implemented in [calibration.py](calibration.py): the
CalibrationSpec Section 7 transform, Section 8 profile selection and the
Section 9.6 recommended-range warnings.

Selection follows the Section 8 precedence, where a `target` carrying only
informational fields (`media_type`) selects at the printer-only level exactly as
an absent `target` does ([ADR-0004](../docs/adr/ADR-0004-informational-target-selection.md)).
Profiles matching at one level are ordered by `metadata.updated_at`; when that
cannot order them the engine rejects with the `AJ-108` ambiguity error instead of
choosing, carrying the tied profile ids and the precedence level for the API's
`AJ-108` context ([RFC-0004](../rfcs/RFC-0004-ambiguous-profile-error-context.md));
that is why Section 6.1 recommends the timestamp for profiles that can only
match at the printer-only level.

The conformance suite verifies this module against ConformanceSpec `CP-CE`
(`CS-112`–`CS-119`) and `CS-122`, and uses it for `CS-106` (angle normalization)
and `CS-120` (YAML/JSON equivalence).

## Discovery

[ipp.py](ipp.py) is the IPP codec (RFC 8010): operation attributes encode to the
bytes a server parses, and a response decodes into its groups, status code and any
trailing document data. [cups.py](cups.py) is the client. `CupsClient` asks the
server `CUPS_SERVER` names for its queues (`CUPS-Get-Printers`) and asks one queue
for its own attributes (`Get-Printer-Attributes`), then maps the answer onto the
fields API §8.9 publishes for a `Printer`.

The mapping is literal, because the specification leaves no room for a guess.
`printer-name` is the `id`, `printer-info` the `name`, `printer-state` one of
`idle`, `processing`, `stopped` or `unknown`, and `printer-is-accepting-jobs` the
flag; a queue found on a CUPS scheduler is `connection: cups`. CUPS reports make
and model as the single `printer-make-and-model` string, so discovery carries it
whole as `make_and_model`: dividing it into the API's `make` and `model` would be a
split no specification authorizes, and the §8.9 route decides what to do with it. A
queue whose name does not match the `Printer.identifier` pattern is not reported,
because §8.9 requires the identifier to match and inventing one would rename a
printer. `CUPS_SERVER` is the endpoint a deployment already supplies, so discovery
adds no setting of its own, and IPP over HTTP is spoken with the standard library:
no CUPS binding and no vendor SDK.

## What remains

- **Capability detection.** §8.9's `PrinterCapabilities` maps `media-ready`,
  `printer-resolution-supported`, `color-supported` and `sides-supported`, which
  needs the media-size table the section's names imply. The codec already carries
  the resolution and range values those attributes use.
- **The §8.9 routes.** `printing/` has no `printing/main.py` for the printing
  image's `app` mode to start, and nothing reconciles a discovered queue into the
  `printers` table `backend/storage.py` already has, so the four operations stay
  deferred and print submission (§8.8) still answers `printer-not-found` for every
  printer it is offered.
- **A printer.** The specification-test job starts `cupsd` and `ippeveprinter`, so
  discovery is verified against a real CUPS server, but that peer is a test
  printer: its media, resolution, colour and sides attributes are its own defaults
  rather than a device's, so the physical-printing checks still need hardware. A
  Windows development host has no CUPS at all — no `cupsd`, and nothing listens on
  `127.0.0.1:631` — while the Compose stack defines no CUPS service: it passes an
  empty `CUPS_SERVER` and a spool volume, and the printing image installs
  `cups-client` and `ipp-usb`, a client and a USB bridge rather than a daemon.

## Testing against the peer

The specification-test job starts `cupsd` and `ippeveprinter` (from `cups-ipp-utils`),
creates one driverless queue named `ols-test` for `ipp://localhost:8631/ipp/print`, and
exports `CUPS_SERVER=localhost:631`. [tests/test_printing_peer.py](../tests/test_printing_peer.py)
asks that server for its queues; `OPENLABEL_CUPS_REQUIRED=1`, which the job sets, makes
a missing peer a failure, and without it a host with no CUPS skips the tests and names
why. [tests/test_printing_cups.py](../tests/test_printing_cups.py) asks the same server
through `CupsClient` — the listing, one queue's attributes, an unknown queue — and pins
the §8.9 field mapping anywhere, while
[tests/test_printing_ipp.py](../tests/test_printing_ipp.py) pins the codec's bytes
without a server.

## Ownership

Owned by the **Printing** subsystem. See [AGENTS.md](../AGENTS.md).
