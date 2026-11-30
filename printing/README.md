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

Printer discovery, CUPS/IPP, queue management and job history are not yet
implemented. They are Wave 5's two PRs per [MILESTONES.md](../MILESTONES.md): CUPS
owns printer discovery and queues, and IPP owns IPP communication and capability
detection.

## What a minimal discovery implementation is

API §8.9's printers are the queues a CUPS/IPP server reports, so the smallest honest
implementation is one client and no vendor SDK: ask a CUPS server for its queues
(`CUPS-Get-Printers`) and, for one printer, for its attributes
(`Get-Printer-Attributes`); map `printer-name`, `printer-info`,
`printer-make-and-model`, `printer-state` and `printer-is-accepting-jobs` onto the
published `Printer`; and reconcile the result into the `printers` table
`backend/storage.py` already has. Capabilities map `media-ready`,
`printer-resolution-supported`, `color-supported` and `sides-supported` onto
`PrinterCapabilities`, which needs the media-size table the §8.9 names imply. The
endpoint is the standard `CUPS_SERVER` variable the Compose files already pass, so no
new setting is needed, and IPP over HTTP is the protocol — no CUPS binding and no
vendor SDK.

## What blocks it

- **The owning work has not started.** `printing/` holds `calibration.py` only: there
  is no `printing/main.py` for the printing image's `app` mode to start, and no CUPS
  or IPP client to call. Serving §8.9 from the backend instead would put Wave 5's
  CUPS protocol work in the wrong subsystem.
- **No CUPS server in development, and only a test peer in CI.** The
  specification-test job installs `cupsd` and `ippeveprinter` and starts one
  driverless queue, so the protocol has a real server to answer it. A Windows
  development host still has none — no `cupsd`, and nothing listens on
  `127.0.0.1:631` — while the Compose stack defines no CUPS service: it passes an
  empty `CUPS_SERVER` and a spool volume, and the printing image installs
  `cups-client` and `ipp-usb`, a client and a USB bridge rather than a daemon.
- **The client and the capability mapping do not exist.** `printing/` holds
  `calibration.py` only, so discovery has nothing to call; and the peer is a test
  printer, so its media, resolution, colour and sides attributes are its own
  defaults rather than a physical device's, which leaves the physical-printing
  checks needing hardware even after `AR-112` and §8.9 are observable.

With the peer in place, Wave 5's client and capability detection can be written and
verified against a CUPS server rather than a responder written beside the tests, then
the backend routes follow. `CUPS_SERVER` names the endpoint a deployment supplies, so
the protocol work adds no configuration; the physical checks stay with a printer.

## Testing against the peer

The specification-test job starts `cupsd` and `ippeveprinter` (from `cups-ipp-utils`),
creates one driverless queue named `ols-test` for `ipp://localhost:8631/ipp/print`, and
exports `CUPS_SERVER=localhost:631`. [tests/test_printing_peer.py](../tests/test_printing_peer.py)
asks that server for its queues; `OPENLABEL_CUPS_REQUIRED=1`, which the job sets, makes
a missing peer a failure, and without it a host with no CUPS skips the tests and names
why.

## Ownership

Owned by the **Printing** subsystem. See [AGENTS.md](../AGENTS.md).
