# Reference Implementation

The reference implementation demonstrates compliance with the published specifications in [specs/](../specs/).

Third-party implementations should be written using only the published specifications — no tribal knowledge from this codebase is required.

## Status

Waves 0–6 are complete: the renderer, backend, printing and Vue 3 frontend are
implemented and exercised by the conformance suite. The published claim in
[CONFORMANCE.md](../CONFORMANCE.md) covers `CP-RS`, `CP-ST`, `CP-CAL`, `CP-CE`,
`CP-RND`, `CP-API` and `CP-PIPE`; the physical print checks `PH-101`–`PH-105`
report `not-tested` when no printer measurement record is supplied, and
`CP-CLI` and `CP-PERF` are not claimed. Wave 7 (Quality Assurance) and Wave 8
(Documentation) remain.

## Subsystems

The implementation lives in the top-level subsystem directories:

| Directory | Responsibility |
|-----------|----------------|
| [backend/](../backend/) | FastAPI REST API, SQLite storage, authentication, jobs, queues, logging and metrics |
| [frontend/](../frontend/) | Vue 3 application: jobs and per-job render job page, print jobs, preview, label editor, library, assets, stocks, printers and calibration wizard |
| [renderer/](../renderer/) | RenderSpec parsing, layout, fonts, barcodes, QR codes, SVG artwork and PDF/PostScript output |
| [printing/](../printing/) | CalibrationSpec engine, CUPS/IPP client and printer discovery |

Each subsystem has its own README and tests. See [docker/](../docker/) for
container images and Compose stacks, [docs/README.md](../docs/README.md) for
guides, and [tests/README.md](../tests/README.md) for the test layers.

See [ROADMAP.md](../ROADMAP.md) and [MILESTONES.md](../MILESTONES.md) for milestone tracking.
