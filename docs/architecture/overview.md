# Architecture Overview

This document describes the OpenLabelServer reference implementation: its
subsystem boundaries, the flow from an HTTP request to a render or print job,
the rendering and printing pipelines, and the storage layer. OpenLabelServer is
specification-first: the documents in [specs/](../../specs/) define public
behavior. If this overview and a specification disagree, the specification wins.

## Published contracts

| Specification | Location | Machine-readable contract |
|---------------|----------|---------------------------|
| RenderSpec | [specs/renderspec/](../../specs/renderspec/) | `schema.json` |
| StockSpec | [specs/stockspec/](../../specs/stockspec/) | `schema.json` |
| CalibrationSpec | [specs/calibrationspec/](../../specs/calibrationspec/) | `schema.json` |
| REST API | [specs/api/](../../specs/api/) | `openapi.yaml` |
| Conformance | [specs/conformance/](../../specs/conformance/) | `schema.json` and `ph_measurement_schema.json` |

The API transports, validates, stores and orchestrates the domain documents; it
does not define layout rules. RenderSpec defines what is drawn, StockSpec defines
physical label geometry, and CalibrationSpec defines the printer correction
applied after layout and before emission. Architecture decisions are recorded in
[Architecture Decision Records](../adr/README.md), including
[ADR-0001 RenderSpec as the canonical layout contract](../adr/ADR-0001-renderspec.md),
[ADR-0002 YAML StockSpec for physical label geometry](../adr/ADR-0002-yaml-stock.md),
[ADR-0003 Printer calibration as a separate transform](../adr/ADR-0003-calibration-transform.md)
and
[ADR-0004 Informational target fields do not decide profile selection](../adr/ADR-0004-informational-target-selection.md).

## Subsystems

| Directory | Responsibility | Documentation |
|-----------|----------------|---------------|
| [backend/](../../backend/) | FastAPI REST API, authentication, SQLite storage, render and print job queues, structured logging and OpenTelemetry metrics | [backend/README.md](../../backend/README.md) |
| [frontend/](../../frontend/) | Vue 3 application: nine screens plus the per-job render job page, editor, live preview, assets, stocks, printers, calibration wizard, render jobs and print jobs | [frontend/README.md](../../frontend/README.md) |
| [renderer/](../../renderer/) | RenderSpec parsing and validation, layout, clipping, data binding, composition, objects, fonts, assets, SVG artwork, barcodes, QR codes and PDF/PostScript output | [renderer/README.md](../../renderer/README.md) |
| [printing/](../../printing/) | CalibrationSpec engine, IPP codec, CUPS client, printer discovery and print submission | [printing/README.md](../../printing/README.md) |
| [docker/](../../docker/) | Container images and the base, development and production Compose stacks | [docker/README.md](../../docker/README.md) |
| [tests/](../../tests/) | Unit, conformance, regression, performance and browser tests | [tests/README.md](../../tests/README.md) |
| [scripts/](../../scripts/) | Validation gates, OpenAPI compatibility check, release metadata, container entrypoints and the frontend server | [docs/development/setup.md](../development/setup.md) |

The reference implementation overview is [reference/README.md](../../reference/README.md).
The [user guide](../user-guide.md) describes using the screens and the API, and
the [deployment guide](../deployment.md) describes operating the stack.

## Request-to-job flow

A browser or API client sends HTTP requests under the `/v1` prefix. In the
Compose stack the frontend server serves the built Vue bundle and forwards `/v1`
to the backend, so the browser and the API share one origin. The backend also
publishes `/v1` directly.

1. **Authentication and authorization.** `backend/main.py` authenticates a Bearer
   token first and an API key second when `OPENLABEL_AUTH` configures principals
   (`backend/auth.py`, API §4). Every role reads and only `admin` writes. Without
   `OPENLABEL_AUTH`, the service answers as the single implicit administrator of
   API §4.1.
2. **Validation.** Routes read the request and validate domain documents against
   the published JSON Schemas (`backend/validation.py`) and request bodies or
   query parameters against the API rules. A failure is an RFC 9457
   `application/problem+json` response (`backend/problems.py`): `400` for
   malformed input, `401` and `403` for credentials and roles, `404` for a
   missing resource, `409` for an identity or state conflict, and `422` for schema
   or business-rule failures.
3. **Storage.** The catalogs, assets, jobs, outputs, idempotency records, tokens,
   API keys and discovered printers live in one SQLite database
   (`backend/storage.py`). A catalog row stores its identity from the nested
   document (API §9.3), the document itself and the §7.1 timestamps. Storing a
   template rewrites references to uploaded assets as the API content URI this
   server serves (API §9.5).
4. **Job acceptance.** `POST /v1/render-jobs` and `POST /v1/print-jobs` validate
   the submission and its references, store the job as `queued` and answer `202
   Accepted`. An `Idempotency-Key` replays the stored response for the same body
   and refuses a different body with `409` (API §10).
5. **Queue execution.** The render and print queues in `backend/execution.py`
   claim queued jobs and move them through the API §8.7 and §8.8 lifecycles to
   `completed`, `failed` or `cancelled`. A terminal job records `completed_at`;
   a failed job carries the §5.5 `error` object on its resource.

```text
Browser or API client
        |
        v
REST API (backend/main.py) -----> SQLite (backend/storage.py)
        |                             catalogs, assets, jobs,
        |                             outputs, printers, tokens
        +--> render queue (backend/execution.py)
        |         |
        |         +--> effective RenderSpec (backend/jobs.py)
        |         +--> renderer.output.artifact --> job_outputs
        |
        +--> print queue (backend/execution.py)
                  |
                  +--> effective RenderSpec + CalibrationSpec transform
                  +--> printing.cups submit_job (IPP Print-Job)
                  +--> CUPS --> printer
```

## Render flow

Both render and print jobs build one **effective RenderSpec** before rendering:

1. Start from the stored template named by `template_id` or the inline
   `document`.
2. When `stock_id` is present, load the StockSpec document and translate its
   page, label, grid, margins and pitch into RenderSpec `page` and `stock`
   fields with the normative mapping in API §9.2.1 (`backend/jobs.py`). The
   translated page and stock replace the template's values.
3. If the job carries `data`, use it instead of the template's data rows.
4. Validate the effective document against the RenderSpec schema before any
   output is produced (API §9.1).

The renderer consumes only RenderSpec. `renderer/renderspec.py` parses and
validates the document. `renderer/layout.py` places label frames for stock-grid
mode or one page-sized body for page-absolute mode, and `renderer/clip.py` clips
to the active boundary. `renderer/binding.py` resolves `{{variable}}` references
and maps data records to label frames. `renderer/composition.py` applies layer
order, visibility, opacity and the §9 transform chain. `renderer/objects.py`
turns each object into backend-neutral primitives, with `renderer/geometry.py`,
`renderer/barcode.py`, `renderer/pdf417.py`, `renderer/qrcode.py`,
`renderer/svg.py`, `renderer/fonts.py` and `renderer/assets.py` providing shape
geometry, symbologies, SVG artwork, fonts and raster pictures.
`renderer/plan.py` builds the page plan, and `renderer/output.py` emits an
artifact through `renderer/pdf.py` or `renderer/postscript.py`. An optional
calibration transform is composed into the page plan after layout and before
emission.

The rendered file is stored in `job_outputs`, and
`GET /v1/render-jobs/{job_id}/output` serves those bytes under the media type of
the accepted `output.format`. Identical inputs produce identical output: the
renderer does not embed timestamps or read the network, and the conformance
suite checks golden artifacts, raster equivalence and cross-platform
determinism.

## Print flow

Printer discovery and printing use the Printing subsystem:

1. **Discovery.** `POST /v1/printers/discover` runs `printing/discovery.py`,
   which asks the CUPS/IPP server named by `CUPS_SERVER` for its queues and each
   queue's attributes through `printing/cups.py` and the RFC 8010 codec in
   `printing/ipp.py`. The pass reconciles the queues into the `printers` table,
   records the published `Printer` fields and stores the capabilities document.
   Discovery is also available through `GET /v1/printers`,
   `GET /v1/printers/{printer_id}` and
   `GET /v1/printers/{printer_id}/capabilities`.
2. **Submission and calibration selection.** `POST /v1/print-jobs` requires a
   discovered `printer_id` and validates the effective RenderSpec. When
   `calibration_id` is supplied, that profile is used exclusively. When it is
   omitted, `printing/calibration.py` selects an enabled profile by the
   CalibrationSpec §8 precedence rules: stock match, then page-format match, then
   printer-only profile. A tie that timestamps cannot order is rejected with
   `422` and code `ambiguous-calibration-profile`, with the tied profile ids in
   `context.profiles`. A selection that matches nothing leaves the identity
   transform.
3. **Rendering and printing.** The print queue builds the effective document,
   renders it with the selected profile's CalibrationSpec Section 7 transform
   composed after layout and before emission, and submits the document with IPP
   `Print-Job` through `printing/cups.py`. A PDF or PostScript artifact is sent
   with its own media type. The scheduler's job id is stored beside the job in
   `print_job_tracking`, and `Get-Job-Attributes` follows the scheduler's state
   to `completed`, `cancelled` or `failed`. Cancelling a pending print job with
   `DELETE /v1/print-jobs/{job_id}` also sends `Cancel-Job` when the scheduler
   already holds the job.

## Storage

`OPENLABEL_DATABASE` names one SQLite file that holds every stored resource;
without it the backend uses a process-local `:memory:` database. The SQLAlchemy
models in `backend/models.py` declare these tables:

| Table | Contents |
|-------|----------|
| `templates` | Stored RenderSpec documents with identity and timestamps |
| `stocks` | Stored StockSpec documents with identity and timestamps |
| `calibrations` | Stored CalibrationSpec profiles with identity and timestamps |
| `assets` | Uploaded file bytes with name, media type, size and SHA-256 digest |
| `render_jobs` | Accepted render submissions, status, progress, error and timestamps |
| `print_jobs` | Accepted print submissions, status, progress, error and timestamps |
| `job_outputs` | Rendered artifact bytes for a completed render job |
| `print_job_tracking` | The scheduler's job id for a submitted print job |
| `printers` | Discovered queue metadata and the stored capabilities document |
| `tokens` | Access and single-use refresh tokens issued by API §4.3 |
| `api_keys` | Issued API keys as digests, with prefix and last-used time |
| `idempotency` | Request fingerprints and resource ids for API §10 keys |

The schema version is SQLite's `PRAGMA user_version`. Forward-only migrations
live in `backend/migrations.py` and run when `backend/storage.py` opens the file:
an older database keeps its rows and gains what later versions add, and a file
whose version is newer than the build supports is refused. `backend/maintenance.py`
and `scripts/database.py` provide operator commands for migration, online backup,
verified restore and retention pruning. The rules and commands are in
[Database migrations, backup and retention](../development/database.md), and
deployment storage guidance is in the
[deployment and configuration guide](../deployment.md#storage).

## Cross-cutting concerns

- **Configuration.** `backend/config.py` reads `OPENLABEL_DATABASE`,
  `OPENLABEL_AUTH` and `OLS_LOG_LEVEL` once when the application is built.
  Invalid values stop the application instead of falling back. See
  [backend/README.md](../../backend/README.md#configuration).
- **Logging and metrics.** Every request writes one structured JSON line to
  stderr through `backend/logging.py`. HTTP request metrics, job counters and
  duration, and queue depth and running gauges are recorded with OpenTelemetry
  in `backend/metrics.py` and exported when the standard `OTEL_*` variables name
  an OTLP collector. The API publishes no metrics route. See
  [backend/README.md](../../backend/README.md#metrics).
- **API versioning.** The `/v1` URI prefix is the compatibility boundary; the
  active version is exposed through `X-API-Version` and `GET /v1/info`.
  `scripts/check_openapi_compatibility.py` gates breaking changes in CI. The
  policy is in [API versioning and deprecation](../development/api-versioning.md).
- **Frontend boundary.** The Vue application has no printer-specific or layout
  rendering logic. `frontend/src/api/client.js` is its only API client, and
  `scripts/frontend_server.py` serves the built bundle and forwards `/v1` to the
  backend named by `OLS_API_URL`. The editor modules in `frontend/src/editor/`
  read and write RenderSpec documents, keep a local undo history and keep
  unsaved drafts in browser storage; the API has no editor state operation.
- **Conformance and validation.** `tests/conformance/` executes the requirement
  IDs of the claimed conformance profiles, `tests/regression/` holds the golden
  PDF and PostScript artifacts, and `tests/performance/` measures the optional
  performance requirements. `scripts/validate_schemas.py` and
  `scripts/validate_examples.py` validate the published and workflow examples
  against their schemas. The published claim is [CONFORMANCE.md](../../CONFORMANCE.md).

## Related documentation

- [Specifications index](../../specs/README.md)
- [RenderSpec specification](../../specs/renderspec/specification.md)
- [StockSpec specification](../../specs/stockspec/specification.md)
- [CalibrationSpec specification](../../specs/calibrationspec/specification.md)
- [REST API specification](../../specs/api/specification.md)
- [Conformance specification](../../specs/conformance/specification.md)
- [Architecture Decision Records](../adr/README.md)
- [Backend README](../../backend/README.md)
- [Frontend README](../../frontend/README.md)
- [Renderer README](../../renderer/README.md)
- [Printing README](../../printing/README.md)
- [Docker README](../../docker/README.md)
- [Tests README](../../tests/README.md)
- [Reference implementation overview](../../reference/README.md)
- [User guide](../user-guide.md)
- [Deployment and configuration guide](../deployment.md)
- [Database migrations, backup and retention](../development/database.md)
- [API versioning and deprecation](../development/api-versioning.md)
- [Shipping label workflow example](../../examples/shipping_workflow/README.md)
