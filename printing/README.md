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
- **Nothing in development or CI speaks IPP.** The Compose stack defines no CUPS
  service: it passes an empty `CUPS_SERVER` and a spool volume, and the printing
  image installs `cups-client` and `ipp-usb` — a client and a USB bridge, not a
  daemon and not a queue. A Windows development host has no `cupsd` and nothing
  listens on the standard local endpoint `127.0.0.1:631`, and the test jobs provision
  no endpoint either: the specification job installs Ghostscript only, the Docker job
  runs the stub printing image, and the determinism job runs `RO-111` and `DT` only.
- **Without a queue there is nothing to verify.** An IPP client written now could be
  exercised only against a responder written beside it, which shows the encoder
  agrees with the decoder rather than that CUPS answered; the capabilities would be
  invented rather than discovered, `AR-112`'s printer identifier would be
  unobservable, and `GET /v1/printers` would be permanently empty or report fixtures.

Unblocking it needs a CUPS daemon with at least one queue where the tests run — the
specification-test job can install and start one — then Wave 5's client and
capability detection, then the backend routes. `CUPS_SERVER` already names the
endpoint a deployment supplies, so the protocol work adds no configuration.

## Ownership

Owned by the **Printing** subsystem. See [AGENTS.md](../AGENTS.md).
