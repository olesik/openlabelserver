# OpenLabelServer Project Checklist

> **Project Philosophy**
>
> OpenLabelServer is an open, specification-first label rendering platform.
>
> The specifications are the product.
> The reference implementation exists to prove the specifications.
>
> If implementation and specification disagree, **the specification always wins**.

---

# Core Principles

These principles may only change through the RFC process.

- [ ] Specification First
- [ ] API First
- [ ] Renderer Agnostic
- [ ] Deterministic Rendering
- [ ] Reproducible Output
- [ ] Vector First
- [ ] Platform Independent
- [ ] Container Native
- [ ] Plugin Architecture
- [ ] Version Everything
- [ ] Test Before Optimize

---

# Repository

- [x] Repository structure finalized
- [x] README complete
- [x] CONTRIBUTING.md
- [x] CODE_OF_CONDUCT.md
- [x] SECURITY.md
- [x] CHANGELOG.md
- [x] ROADMAP.md
- [x] LICENSE
- [x] CODEOWNERS
- [x] GitHub Issue Templates
- [x] Pull Request Template

---

# Specifications

## RenderSpec

- [x] Object Model
- [x] Coordinate System
- [x] Layer Model
- [x] Asset Model
- [x] Font Model
- [x] Color Model
- [x] Output Options
- [x] Metadata
- [x] JSON Schema
- [x] Validation Rules
- [x] Example Documents

## StockSpec

- [x] YAML Schema
- [x] Page Definition
- [x] Grid Definition
- [x] Margins
- [x] Pitch
- [x] Label Geometry
- [x] Example Stocks
- [x] JSON Schema

## CalibrationSpec

- [x] Calibration Schema
- [x] Printer Profiles
- [x] Offset
- [x] Scaling
- [x] Rotation
- [x] JSON Schema

## API

- [x] REST Resources
- [x] OpenAPI
- [x] Error Model
- [x] Authentication
- [x] Versioning (policy in [docs/development/api-versioning.md](docs/development/api-versioning.md))

---

# Infrastructure

- [x] Docker
- [x] Docker Compose
- [ ] Development Container (not planned for v1.0: there is no `.devcontainer`, and `docker/docker-compose.dev.yml` carries the development overrides for local development)
- [x] Production Container
- [x] GitHub Actions
- [x] Linting
- [x] Automated Tests
- [x] Release Pipeline (tagged `app` images, image digests, `SHA256SUMS` and `release-manifest.json` attached to GitHub releases in [.github/workflows/release.yml](.github/workflows/release.yml))

---

# Backend

Implementation began in Wave 4 per [MILESTONES.md](MILESTONES.md) and is defined
by the [REST API specification](specs/api/specification.md). `backend/main.py`
serves every operation API §8 publishes — the system endpoints, the templates,
stocks, calibrations, assets, render job and print job resources, the stateless
`POST /v1/templates/{template_id}/validate` and the printers resource — stamps
`X-API-Version` on every response and answers every error as an RFC 9457
`application/problem+json` document. Templates, stocks, calibration profiles and
assets are stored in SQLite (`backend/storage.py`), and `OPENLABEL_AUTH` enables the
Bearer-token and API-key credential layer (`backend/auth.py`) that issues the §4.3
tokens and §4.4 keys it is configured for; §8.9's printers are the queues the Printing
subsystem discovers over CUPS/IPP and reconciles into the `printers` table, and a
submitted print job is executed through the §8.8 `rendering` and `printing` steps. An
item is checked once all of it is implemented, so only the finished ones are checked.

## Service (B1 — API)

- [x] FastAPI application and `/v1` routing for the endpoints in API Section 8: every operation the section publishes is served, including §8.9's printers resource (`GET /v1/printers`, `POST /v1/printers/discover`, `GET /v1/printers/{printer_id}` and `GET /v1/printers/{printer_id}/capabilities`), which reconciles the queues a CUPS server reports and the capabilities each publishes into the `printers` table and reads them back, so `tests/test_openapi_contract.py` defers no operation at all
- [x] Request and response validation against the published OpenAPI contract (`tests/test_openapi_contract.py`: every served operation answers a status, media type and body the contract documents, and every published operation is served or named as deferred)
- [x] RFC 9457 `application/problem+json` error model with the standard types (Section 5.2)
- [x] Stateless `POST /v1/templates/{template_id}/validate` with the RFC-0001 `409` and the Section 5.3 `422` body, including its `errors` entries (`AP-104`, `AP-106`, `AQ-101`)
- [x] Templates resource: paginated `GET /v1/templates` with the Section 6.2 list envelope, the Section 6.1 bounds, its `sort` / `filter` parameters, the `AP-110` arithmetic and the `AP-111` `Link` relations (`AP-101`, `AP-110`, `AP-111`), and `POST`, `GET`, `PUT`, `PATCH` and `DELETE` with the Section 9.3 identity rule, the `409` conflicts, the `422` before persistence and the `204` delete (`AR-101`, `AR-102`, `AR-103`, `AR-106`)
- [x] Stocks and calibration profiles: paginated `GET /v1/stocks` and `GET /v1/calibrations` with the Section 6.2 envelope, the Section 6.1 bounds, `sort`, the stocks `filter` and the calibrations `printer_id`, and `POST`, `GET`, `PUT`, `PATCH` and `DELETE` with the Section 9.3 `document.metadata.id` identity, catalog uniqueness, the `422` before persistence and the `204` delete (`AR-104`)
- [x] Stable business-rule codes (Section 5.4): all five are answered — `missing-template-or-document`, `stock-not-found`, `printer-not-found` and `stock-translation-failed` by `tests/test_print_jobs.py` and the render job tests, and `ambiguous-calibration-profile` with its RFC-0004 `context` compared whole with the published `ambiguous_calibration_error.json` (`AJ-108`) — while `stock-translation-failed` is reachable only from a stock stored before the resource validated its documents, because the v1.0 StockSpec and RenderSpec constraints on the mapped fields are identical, so `AJ-103` stays open and is recorded as untested in [tests/conformance/README.md](tests/conformance/README.md#requirements-that-cannot-be-observed-yet) rather than proposed as an RFC
- [x] Authentication: Bearer token, `X-API-Key`, and viewer/operator/admin roles (§4, configured by `OPENLABEL_AUTH`), with §4.3's password, API-key and refresh-token grants issuing access and single-use refresh tokens the `tokens` table holds, §4.4's key lifecycle under `/v1/auth/api-keys` storing only a digest and answering the secret once, and `GET /v1/auth/me` answering the §4.5 principal
- [x] Pagination envelope on every collection (Section 8): the §6.2 envelope of every served collection — templates, stocks, calibrations, assets, render jobs, print jobs and printers — is validated against the published list schemas

## Persistence (B2 — Storage)

- [x] SQLAlchemy models for templates, stocks, calibrations, assets, jobs and printers (`backend/models.py`): a printer row carries what discovery reported — the identifier, name and state the `Printer` schema requires, the connection, the make-and-model string, the accepting flag and the capabilities as the document `PrinterCapabilities` publishes
- [x] SQLite database (the file `OPENLABEL_DATABASE` names, process-local otherwise)
- [x] Configuration loading for the database path and the credentials (`backend/config.py`, `tests/test_config.py`): `Settings.from_environment` reads `OPENLABEL_DATABASE` and `OPENLABEL_AUTH` once, when the application is built, and `create_app` takes both from the `Settings` it returns — an unset variable and an empty one both mean the default, and a value that is present but invalid stops the application with a message naming the variable and, for `OPENLABEL_AUTH`, the principal and field at fault — while the bind address, port and log level stay with `scripts/entrypoints/backend.sh` because no backend code reads them
- [x] Configuration loading for the storage root: the storage root is the SQLite file `OPENLABEL_DATABASE` names, because the asset bytes are rows of it beside the catalog, token and job rows, so the location a deployment configures is that path and there is no directory setting to add while the assets live inside the database
- [x] SQLite catalog store behind `backend/storage.py`, holding the templates, stocks and calibrations tables the file `OPENLABEL_DATABASE` names (process-local otherwise), with the Section 7.1 timestamps (`AR-101`, `AR-104`)
- [x] Database schema versioning, forward migrations, backup/restore and retention (`backend/migrations.py`, `backend/maintenance.py`, `scripts/database.py`, `tests/test_database_migrations.py`, `tests/test_database_maintenance.py`, [docs/development/database.md](docs/development/database.md)): SQLite `PRAGMA user_version` records the schema version and `backend/storage.py` migrates an older file on open while preserving its rows; backup uses SQLite's online backup API and restore verifies the backup before replacing the target; prune removes old terminal jobs and their output and tracking rows, expired tokens and idempotency records, and old assets no template or active job references. No API change

## Assets (B3 — Assets)

- [x] Upload, retrieval, metadata, listing and deletion for binary assets, with the §6.2 envelope and its `content_type` filter (`AR-105`)
- [x] Idempotent replay for asset uploads, refusing a reused key whose body changed (`AQ-102`)
- [x] All three asset reference forms: API asset URI, external HTTPS URL, base64 data URI, with an uploaded asset rewritten to the API asset URI when a template is stored, and a render job of a template drawing that upload completing with the 2 x 2 picture embedded and painted in its artifact (`AJ-107`)

## Jobs (B4 — Jobs)

- [x] Render job submission with `202 Accepted` and the documented status transitions (Section 8.7), with the `AR-107` one-of rule, the `AR-108` output formats, the `AR-109` opaque identifiers and the `AR-110` status values; `GET /v1/render-jobs` and `GET /v1/render-jobs/{job_id}` read the jobs, `DELETE /v1/render-jobs/{job_id}` cancels a pending one (`AR-111`), and `GET /v1/render-jobs/{job_id}/output` serves a completed job's rendered file under its format's media type (`AR-115`)
- [x] Print job submission, applying calibration after layout and before print submission (Section 9.4): `POST /v1/print-jobs` answers `202` with the `prt_` job, validates the effective document §9.2.2 builds (`backend/jobs.py` is the §9.2.1 translation), and answers `printer-not-found` and `stock-translation-failed`; `GET /v1/print-jobs` and `GET /v1/print-jobs/{job_id}` read the jobs, `DELETE /v1/print-jobs/{job_id}` cancels a pending one (`AR-111`) and stops it at the printer with RFC 8011's `Cancel-Job` when the scheduler already holds it, and the queue executes it through §8.8's `rendering` and `printing` steps to `completed` or `failed` (`tests/test_print_execution.py`)
- [x] Effective document construction in the Section 9.2.2 order, observed at the rendered artifact (`AJ-101`, `AJ-102`): a render job naming a `stock_id` renders the stock's page with the job's `data`, and a template's inline `stock` is replaced rather than merged; both the render and print pipelines validate the effective document against the published schema before execution (`AJ-104`)
- [x] Calibration selection through the engine, including the `AJ-108` context and the `calibration_id` override (`AJ-105`, `AJ-106`, `AJ-108`; an unknown `calibration_id` is a `422` with no business code, because §5.4 names none)
- [x] Idempotent replay for render and print job submissions (`AQ-103`, and the `AQ-104` negative control): a repeated `Idempotency-Key` answers the `202` the submission already earned, with the same `rnd_`/`prt_` id and no second job, another body under that key is the §10 `409`, and the same body without a key stores a second job
- [x] Queue execution with job failure details exposed on the job resource (Section 5.5): `backend/execution.py` is the render job queue the application starts on startup, claiming one `queued` job at a time, building the effective document §9.2.2 states, resolving §9.5 asset references to the stored bytes, and rendering the accepted format; the artifact is the file `GET /v1/render-jobs/{job_id}/output` serves, and a job that cannot render ends `failed` with the §5.5 `error` its resource carries (`AR-116`). Print jobs run through the same queue: a claimed job is `rendering`, submits its document with IPP `Print-Job` as §8.8's `printing` step, and ends `completed` or `failed` with the §5.5 `error` its resource carries; it stores no artifact, because §8.8 publishes no operation that serves one

## Operations

- [x] Structured logging: one JSON line per request carrying the §8 operation's published `operationId` and `summary` with the outcome's method, path, status and duration, written at `info`, `warning` or `error` by the status class and thresholded by the existing `OLS_LOG_LEVEL` (`backend/logging.py`, `tests/test_request_logging.py`)
- [x] Metrics (`backend/main.py`, `backend/requirements.txt`, `tests/test_metrics.py`, `backend/README.md`): HTTP request metrics use FastAPI's built-in OpenTelemetry telemetry — the `http.server.request.duration` histogram and the `http.server.active_requests` up/down counter with the standard HTTP attributes and the matched route — and export to an OTLP HTTP/protobuf collector configured by the standard `OTEL_*` variables; `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http` are pinned beside `opentelemetry-api`. No HTTP metrics route is added, because API §8 publishes no metrics operation.
- [x] Job metrics (`backend/metrics.py`, `backend/execution.py`, `backend/main.py`, `tests/test_metrics.py`, `backend/README.md`): render and print jobs record OpenTelemetry counters for accepted, completed and failed jobs with `job.type`, and a duration histogram in seconds with `job.type` and `job.outcome` from acceptance to a completed or failed end, exported through the same standard `OTEL_*` OTLP configuration as the HTTP metrics; a cancelled job is not counted as completed or failed. No HTTP metrics route is added.
- [x] Queue gauges (`backend/metrics.py`, `backend/execution.py`, `backend/main.py`, `tests/test_metrics.py`, `backend/README.md`): render and print queues record the `openlabelserver.jobs.queue.depth` and `openlabelserver.jobs.running` gauges in `{job}` with `job.type` (`render` or `print`), exported through the same standard `OTEL_*` OTLP configuration as the HTTP and job metrics; depth counts `queued` jobs and running counts `processing` render jobs or `rendering` and `printing` print jobs. The gauges are updated on acceptance, queue steps and cancellation, and set to `0` when the queues start. No HTTP metrics route is added.
- [x] `GET /v1/health` returning `200` with `status: "ok"` (`AP-103`)

## Verification

- [x] `CP-API` conformance: protocol, resources, cross-specification behaviour and the RFC-0001 replay cases (`AP-*`, `AJ-*`, `AQ-*`) are claimed and published in [CONFORMANCE.md](CONFORMANCE.md), with `AJ-103` reported not-tested and `AP-114` not-applicable, each with its reason, and `AP-113` out of the set because it binds a client (`CP-CLI`, RFC-0007)
  - [x] Ambiguous-profile rejection asserted against the published `context` (`AJ-108`: the `422` body compared whole with `specs/api/examples/ambiguous_calibration_error.json`)
  - [x] Printer discovery asserted against the published verification (`AR-112`): a discovery fixture's queue is listed, discoverable, retrievable by its id and answered with the capabilities it publishes, and a calibration profile stored against the same queue names the id the listing published, so the profile's `printer.identifier` and the printer's `id` are equal

---

# Renderer

`renderer/` implements text, shapes, raster images, SVG artwork, barcodes and QR
codes in PDF and PostScript. Raster images are carried as the stream the
document supplied — PNG and JPEG in PDF, and in PostScript a JPEG whole and a
PNG as its unfiltered rows, since a Level 2 image dictionary has no deflate
filter. SVG assets are drawn as vector subpaths through the RenderSpec
Section 7.2.1 profile, and a construct outside that profile is reported rather
than rasterized or approximated.

## Core

- [x] RenderSpec Parser
- [x] Layout Engine
- [x] Coordinate Engine
- [x] Font Engine

## Objects

- [x] Text
- [x] Shapes
- [x] Images
- [x] PNG images in PostScript
- [x] SVG (RenderSpec Section 7.2.1 profile; constructs outside it are reported)
- [x] Barcode (Code 128, Code 39, EAN-13, EAN-8, UPC-A, UPC-E, ITF and Codabar)
- [x] PDF417 (the stacked 2D symbology)
- [x] The human-readable barcode caption (`draw_text`; RenderSpec Section 8.2.10 defines its face, size, band and string)
- [x] QR Code (Model 2, byte mode, versions 1-40)
- [x] Barcode decode verification (`RO-107`; the suite rasterizes every symbology and reads it back with `tests/conformance/barcode_reader.py`)
- [x] QR decode verification (`RO-108`; the suite rasterizes the symbol and reads it back with `tests/conformance/qr_reader.py`)
- [x] Cross-format raster equivalence (`RO-114`; one document carrying a barcode, a stacked `pdf417`, a QR code, PNG, JPEG, SVG artwork and text set in a registered face is rasterized from both the PDF and the PostScript artifact at 300 dpi and compared pixel for pixel, and each CI platform publishes its rasters, pixel digests and picture boxes for a job that requires the Linux and Windows results to agree, comparing pictures by ink because their decoded pixels belong to the interpreter, and requiring both platforms' exported artifacts to be byte-identical; mutations that drop the first bar the PostScript writer paints, point its Type 42 glyph at `.notdef` and lose one pdf417 row prove the case fails when one backend's page is incomplete)

## Outputs

- [x] PDF
- [x] PostScript

---

# Printing

`printing/` implements the CalibrationSpec engine — the Section 7 transform, the
Section 8 profile selection with the RFC-0004 ambiguity error, and the Section 9.6
recommended-range warnings (`CP-CE`) — and the CUPS/IPP discovery §8.9's printers
come from: `ipp.py` is the RFC 8010 codec, `cups.py` the client that maps a queue and
its capabilities onto the published fields, and `discovery.py` the pass that asks for
every queue with its capabilities. Beyond `CUPS-Get-Printers`,
`Get-Printer-Attributes`, `Get-Jobs`, `Print-Job`, `Pause-Printer` and
`Resume-Printer`, the client speaks no operation, and
[printing/README.md](printing/README.md) records what remains.

- [x] Printer Discovery
- [x] IPP
- [x] CUPS
- [x] Queue Management (`printing/cups.py`): `CupsClient.pause_printer` and `resume_printer` stop and start a queue with RFC 8011's standard `Pause-Printer` (4.2.7) and `Resume-Printer` (4.2.8), a paused queue keeping the jobs it already holds; a queue the server does not have is `False` and any other refusal is the IPP status the error carries. `Purge-Jobs` is deprecated in RFC 8011 and `printer-is-accepting-jobs` is read-only under RFC 3380, so neither is implemented; §8.9 publishes no operation that changes a printer, so this is a capability of the subsystem (`tests/test_printing_cups.py`)
- [x] Job Cancellation (`printing/cups.py`): `CupsClient.cancel_job` stops a job the scheduler holds with RFC 8011's standard `Cancel-Job` (4.3.3), naming it by the `/jobs/{id}` URI; a job the server no longer has and one that already finished are `False`, and any other refusal is the IPP status the error carries. `DELETE /v1/print-jobs/{job_id}` sends it for the job `print_job_tracking` names, so a job that had reached `printing` stops at the printer rather than only here, and a job cancelled during its submission stops the job the answer names (`tests/test_print_execution.py`, `tests/test_printing_cups.py`)
- [x] Job History (`printing/cups.py`): `CupsClient.get_jobs` asks a queue with `Get-Jobs`, `which-jobs: "completed"` being the scheduler's finished history — `completed`, `canceled` and `aborted` — and `all` the queue's whole list, and maps each job group to a `PrinterJob` of id, name, state and completion time, newest first; §8.8 publishes no operation that serves it, so it is read by the subsystem rather than reported on a resource (`tests/test_printing_cups.py`, `tests/test_printing_ipp.py`)
- [x] Calibration profile engine (CalibrationSpec Section 7 transform, Section 8 selection, Section 9.6 ranges)
- [x] Applying a calibration profile to a print job (Section 9.4: after layout, before submission): `printing.calibration.matrix` is the Section 7 transform, `renderer.output.artifact` composes it into the page plan after layout and before emission (`tests/test_renderer_output.py`), and the print queue passes the profile the submission settled to that renderer (`tests/test_print_execution.py`)
- [x] Raw PostScript (`printing/cups.py`, `tests/test_print_execution.py`): a print job that renders to PostScript submits the artifact the renderer emitted, byte for byte, with `Print-Job` stating `application/postscript` — the test renders the document for real and compares what the printer is asked to take with that artifact, so a conversion or a re-encoding would fail. The media type is the caller's to state, so the transport can also put the same bytes on a queue as `application/vnd.cups-raw`, the CUPS media type that asks the scheduler to filter nothing; §8.8 publishes no field that selects a raw path, so a served print job states the artifact's own media type
- [x] Printer Capability Detection

---

# Frontend

`frontend/` is the Vue 3 application shell: Vue Router, a header that links nine
sections and a screen for each. Every screen speaks to the API. `JobsView.vue`
lists the render jobs, submits one, links each job to its own page and links a
completed job's file. `RenderJobView.vue` reads one render job at `/jobs/{job_id}`,
shows its fields, failure and output link, and cancels a pending job.
`PreviewView.vue` submits a render job for a stored template, reads it to an end
and shows the page it rendered, a PDF in the page and PostScript as a download.
`LibraryView.vue` reads one page of the stored templates, links each to the
editor, exports a template as JSON through `GET /v1/templates/{template_id}` and
imports a JSON RenderSpec document through `POST /v1/templates`. `AssetsView.vue` reads one page of the stored assets, offers a download
link and a delete with a question for each, and uploads a file through
`POST /v1/assets`. `StocksView.vue` reads one page of the stored stocks, filters
them by name, stores a stock, changes its metadata, replaces its document and
deletes it, and links each to the editor. `PrintersView.vue` reads one page of the discovered
printers, refreshes discovery through `POST /v1/printers/discover` and reads one
printer's capabilities through `GET /v1/printers/{printer_id}/capabilities`.
`CalibrationsView.vue` reads one page of the stored calibration profiles, filters
them by printer identifier, stores or replaces a profile through the four-step
CalibrationSpec wizard, changes a profile's name, description and enabled flag,
and deletes one behind a question. `PrintJobsView.vue` reads one page of the
stored print jobs, filters them by status, submits a print job, reads one job's
details in a panel and cancels a pending job. The jobs list, per-job render job
page and open print job details read a pending job again through the published
GET operations once a second after each answer until it finishes, keeping the
screen visible and stopping on a refused read or leaving the screen. The unit
tests mount every screen in jsdom against a mocked `fetch`, one browser smoke
test opens the built bundle in Chromium with `/v1` forwarded to a stub API, and
one live browser test runs the render job submit, cancel, download and failure
flow against the real backend on a temporary SQLite database in CI, so a build
that cannot run or backend and frontend drift fails the **Frontend** job. The `app`
target of `docker/frontend/Dockerfile` serves the built bundle and forwards
`/v1` to the backend, and `docker compose up` builds that target. An item is
checked once all of it is implemented, so only the finished ones are checked.

- [x] Vue Application: the shell, its routing and the nine screens that speak to the API, the library, the assets, the stocks, the calibration wizard and print jobs among them, and the per-job render job page at `/jobs/{job_id}` (the **Frontend** CI job runs the tests, builds `dist/`, opens every screen in Chromium against a stub API and runs one live job flow against a real temporary backend)
- [x] Label Editor (`EditorView.vue` reads a stored template, edits the document's name, description and output options (RenderSpec §4.1, §4.2), edits the properties RenderSpec publishes for each object type, keeps the value of a property its type requires and refuses a number outside the bounds the schema states, validates the document through `POST /v1/templates/{template_id}/validate`, saves it with `PUT`, stores a new template from the document on screen through `POST /v1/templates` and renders the document on screen beside the form through `POST /v1/render-jobs`; adding an object of the types whose required properties hold one value, deleting the selected object, duplicating it right after itself with a new unused id and a 2 mm offset, moving it one place in the order it is drawn and moving it into another layer, a group of any layer, or back out to its layer, a read-only canvas that draws the objects in that order and applies each object's `transforms` list, with a sheet view that draws every label of a stock on the page at its margins and pitch, marks labels that extend past the page and counts them, a drag that moves an object on the canvas, handles that resize, turn and scale one, an `image` that names an asset the document registers, a panel that authors the object's `transforms` list and edits a `polyline`'s or a `polygon`'s `points` list, an Add form that makes a `group` and puts a later object inside it, at any depth, the document's page size and its stock: a stock added from the page, its eight properties changed and removed again, a stock opened from the catalog through `GET /v1/stocks` and its page and grid translated by API §9.2.1, and the document's layers: a layer added, deleted, renamed, moved in the drawing order, hidden and set to an opacity, and starts a blank template from a 100 × 60 mm page with one empty layer through `POST /v1/templates`, are in place; opening another template or leaving the screen asks before unsaved changes are lost, and the browser asks on tab close or reload; a draft of the unsaved document is kept per template in browser storage, and opening the template again offers to restore or discard it; undo and redo step through a local history of the open document, where each change and each canvas gesture is one step, and the history clears when a template opens or starts blank, is saved or is copied; the document's `assets` registry is edited on the screen: an asset is added by hand, removed when no `image` names it, or uploaded through `POST /v1/assets` and registered with the content URL the server answers; the document's `data` rows are edited: rows are added and removed, rows are imported from CSV, and the document is previewed with one chosen row sent as the render job's `data`; the document's `fonts` registry is edited: a variant is added to a family or starts a new family, and a variant is removed with its family and the empty list dropped; the assets screen is its own item)
- [x] Live Preview (the preview screen shows what a stored template renders, and the editor renders the document on screen when asked and, with Live preview on, again after a change pauses; a newer change or render ignores an older job)
- [x] Asset Manager (`AssetsView.vue` lists one page of the stored assets through `GET /v1/assets`, filtering by the `content_type` query parameter §8.6 publishes, with each asset's name, id, content type, size in bytes, SHA-256 digest and creation time, a link that downloads `/v1/assets/{asset_id}/content`, and a Delete that asks before sending `DELETE /v1/assets/{asset_id}`, reads the page again and steps back when a delete empties the page; a form uploads a file through `POST /v1/assets` as multipart with the required `file` and the optional `name` and `content_type` hint, omitting empty optional fields, and shows the server's reason on refusal; a failed read or delete keeps the problem document's `detail` and `errors` on screen until Refresh or a confirmed action; the route is `/assets`, the header links it, and `frontend/tests/assets.test.js`, the route and shell tests and the browser smoke test cover it; see [frontend/README.md](frontend/README.md))
- [x] Stock Manager (`StocksView.vue` lists one page of `GET /v1/stocks` with each stock's name, id, label size, grid and margins, filters by name through `filter`, pages through the catalog and links a stock to the editor, where its page and grid go into the document through API §9.2.1; the document form stores a stock through `POST /v1/stocks` with the required sections and the optional metadata, page format, label shape and corner radius, right and bottom margins and printable area, checking the StockSpec §6 geometry rules (pitch at least the label size, grid inside the page, outer margins within 0.1 mm, corner radius at most half the smaller label side, printable area inside the label) as the backend does when it stores or replaces a stock, changing one's name and description through `PATCH /v1/stocks/{stock_id}`, replacing one's whole document through `PUT /v1/stocks/{stock_id}` keeping its id and metadata timestamps, and deleting one through `DELETE /v1/stocks/{stock_id}` with a question before it, and opening one task closes the others; a failed read, store, change, replace or delete keeps the problem document's `detail` and `errors` on screen until Refresh or a confirmed action; the route is `/stocks`, the header links it, and `frontend/tests/stocks.test.js` and the browser smoke test cover it; see [frontend/README.md](frontend/README.md))
- [x] Printer Manager (`PrintersView.vue` lists one page of the discovered printers through `GET /v1/printers`, with each queue's name, identifier, state, make and model, connection, accepting flag and creation time, paging through the list; Discover printers sends `POST /v1/printers/discover` and states the queues found and the printers added and removed, then reads the page again, and a refused discovery keeps the rows; a Capabilities button reads `GET /v1/printers/{printer_id}/capabilities` and shows the media sizes, resolutions, color support and two-sided support, showing a dash for a value the printer never reported; a failed read keeps the problem document's `detail` and `errors` on screen until Refresh; the route is `/printers`, the header links it, and `frontend/tests/printers.test.js`, the route and shell tests and the browser smoke test cover it; see [frontend/README.md](frontend/README.md); the calibration wizard is its own item)
- [x] Calibration Wizard (`CalibrationsView.vue` lists one page of `GET /v1/calibrations`, filters by `printer_id` and tables each profile's printer, target, offset, scale, rotation, scope, enabled flag and update time; a four-step wizard takes a printer and optional target, offering the stored printers and stocks as choices, a correction transform with offset, uniform or separate scale, rotation and origin, and profile metadata; it validates the values against CalibrationSpec before sending, shows the §9.6 recommended-range warnings, reviews the whole document, stores through `POST /v1/calibrations` and replaces through `PUT /v1/calibrations/{calibration_id}` keeping the profile's id and timestamps; a row changes its name, description and enabled flag through `PATCH /v1/calibrations/{calibration_id}` with only changed fields and deletes through `DELETE /v1/calibrations/{calibration_id}` behind a question; a refused request keeps the problem document's `detail` and `errors` on screen; the route is `/calibrations`, the header links it as Calibration, and `frontend/tests/calibrations.test.js`, the route and shell tests and the browser smoke test cover it; see [frontend/README.md](frontend/README.md))
- [x] Render Job Management (`JobsView.vue` lists one page of `GET /v1/render-jobs`, filters by status, submits a job and cancels a pending job, reads the current page again one second after each answer while it holds a `queued` or `processing` job, each job id links to `/jobs/{job_id}`, and a completed job links its output; `RenderJobView.vue` reads `GET /v1/render-jobs/{job_id}`, shows the job's id, status, progress, template, stock, output format and DPI, timestamps, failure and output SHA-256, reads a pending job again one second after each answer until it finishes, links Download to `output_url` or the published output operation and shows a dash for an omitted field; it cancels a `queued` or `processing` job through `DELETE /v1/render-jobs/{job_id}` and shows a refused cancel or failed read as the server's problem; automatic reads keep the screen visible and stop on a refused read or leaving the screen; `frontend/tests/jobs.test.js`, `frontend/tests/renderJob.test.js`, the route and shell tests and the browser smoke test cover it, and one Playwright test drives submit, open, cancel, completed download and a failed PostScript job against a real temporary backend in CI; see [frontend/README.md](frontend/README.md))
- [x] Print Management (`PrintJobsView.vue` lists one page of `GET /v1/print-jobs` with each job's id, status, printer, template, stock, calibration, copies, progress, failure and creation time, filters by the six print job statuses and pages through the list; the form submits `POST /v1/print-jobs` with the required template and printer ids, the optional stock and calibration ids and copies of at least 1, leaving empty optional ids out, refusing values outside the published patterns or copies bound before sending, and showing the problem's `detail`, `errors`, business `code` and tied calibration profiles on refusal; a Details panel reads `GET /v1/print-jobs/{job_id}`, ignores stale answers and reads a pending job again one second after each answer until it finishes, stopping on Close, a newer press, a filter change, a submission, a cancel of that job or leaving the screen and on a refused read while keeping the panel visible; Cancel sends `DELETE /v1/print-jobs/{job_id}` for queued, rendering and printing jobs, reads the page again and steps back when it empties, showing the server's reason on refusal; the route is `/print-jobs`, the header links it as Print jobs, and `frontend/tests/printJobs.test.js`, the route and shell tests and the browser smoke test cover it; see [frontend/README.md](frontend/README.md))

---

# Plugin System

- [ ] Plugin Interface
- [ ] Plugin Discovery
- [ ] Capability Registration
- [ ] Version Compatibility
- [ ] Lifecycle Management

---

# Validation

## Schema

- [x] RenderSpec Validation
- [x] StockSpec Validation — the schema, and the §6 geometry rules (pitch at least the label size, grid inside the page, outer margins within 0.1 mm, corner radius at most half the smaller label side, printable area inside the label) when a stock is stored or replaced and in the stock form
- [x] Calibration Validation
- [x] Example and snippet validation — `scripts/validate_examples.py` validates
      every published API example against its OpenAPI component schema, checks
      embedded JSON and YAML blocks in the specifications, README, docs and RFCs
      against their example files (full copies or snippets), and validates every
      other embedded block against its named schema

Schema validation runs in `scripts/test.sh` on every push and pull request, and
`tests/conformance/` adds the semantic rules a schema cannot express.

## Rendering

- [x] Coordinate Accuracy (`RT-*` cases in `CP-RND` assert label frame origins within 1e-6 mm, the transform composition order and the point-to-millimetre font size conversion)
- [x] Embedded Fonts (`RO-104` and `DT-103` assert the embedded subset fonts, deterministic subsetting and the `embed_fonts` default, and the golden font artifacts pin the committed font bytes)
- [x] SVG Fidelity (`RO-103` and `RO-113` assert SVG artwork as vector subpaths with no raster image, and constructs outside the §7.2.1 profile reported by name)
- [x] Barcode Validation — `RO-107` decodes every symbology back to its content
      from the rendered pixels
- [x] QR Validation — `RO-108` decodes a rendered symbol at every
      error-correction level

## Physical Printing

The physical print measurements (`PH-101`–`PH-105`) wait for a real printer and
a measurement record supplied through `OPENLABEL_PH_RECORD`; see
[specs/conformance/ph-measurement.md](specs/conformance/ph-measurement.md).

- [ ] Registration
- [ ] Scaling
- [ ] Rotation
- [ ] Feed Consistency
- [ ] Calibration Accuracy

## Regression

- [x] Golden PDFs
- [x] Golden PostScript
- [x] Snapshot Tests (golden PDF and PostScript artifacts with their SHA-256 manifest in [tests/regression/](tests/regression/), re-rendered and compared byte for byte)
- [x] PDF Hash Validation

## Performance

Benchmarks run through [tests/performance/](tests/performance/README.md) with the
published limits in `thresholds.json`. The **Performance** CI job publishes
`performance-report.json` and fails when a requirement fails; the optional
`CP-PERF` profile remains unclaimed in [CONFORMANCE.md](CONFORMANCE.md).

- [x] Render < 500 ms (`PF-101`, median of five single-label PDF renders after warm-up)
- [x] Preview < 250 ms (`PF-102`, median of five preview render-job downloads after warm-up)
- [x] Memory < 512 MB (`PF-103`, median peak RSS of five fresh render processes)
- [x] 10+ Concurrent Users (`PF-104`, ten clients each read the stored template ten times, every response under 1 s)
- [x] 100+ Concurrent Jobs (`PF-105`, one hundred concurrent jobs accepted and completed with one PDF artifact each)

---

# Conformance

- [x] RenderSpec Conformance
- [x] StockSpec Conformance
- [x] Calibration Conformance
- [x] API Conformance (`CP-API`, with the reasons and limitations [CONFORMANCE.md](CONFORMANCE.md) records)
- [x] The suite audits its own claim before running: a claimed-profile requirement with neither a case nor a recorded reason, a case naming a check that no module registers, a reason that has outlived its case, and a reason outside every claimed profile each fail the run (`tests/conformance/runner.py`, `tests/test_conformance_audit.py`)
- [x] `CONFORMANCE.md` is checked against the suite: the claimed-profile table, the unclaimed sentence, the results table and the counts must agree with §3's profiles, `PROFILE_REQUIREMENTS`, both reason tables and the report the run wrote, so the published prose cannot drift from what the suite executes (`scripts/check_claim.py`, `tests/test_claim_docs.py`, `scripts/test.sh`); `ROADMAP.md` is held to the round's claims as well — its conformance status row, its v1.0 milestone and the items its deferred table names must agree with the profiles the runner claims, a checked milestone cannot name a requirement the reason tables record as unobservable, and its harness row must list exactly the private attributes `MUTATIONS` replaces, so a new breakage cannot leave the row stale; this file's own Conformance section is checked too — the profiles it claims, its count of `not-tested` requirements and the ids behind it, its `not-applicable` id, the requirement it records as a limitation, the renderer families it lists and the profiles it leaves open must agree with the runner and both reason tables; the claims this file makes outside that section — `AJ-103` recorded as untested, `AP-114` not-applicable and `AP-113` out of the claimed set because it binds a client — are read against the same tables, and `ROADMAP.md`'s phase line and Current Status table are held to the repository — the files, specifications, directories, frontend state and release workflow they name
- [x] Renderer Conformance (`CP-RND`: `RS-*`, `RT-*`, `RB-*`, `RO-*` and `DT-*` executed and claimed in [CONFORMANCE.md](CONFORMANCE.md), with `DT-102` comparing Linux and Windows against the published digests)
- [x] Pipeline Conformance (`CP-PIPE`: `PL-101`–`PL-103` executed and `PH-101`–`PH-105` reported not-tested with reason `no printer available` when no printer measurement record is supplied, with the measurement procedure and record format in [specs/conformance/ph-measurement.md](specs/conformance/ph-measurement.md))

Document-level conformance is executed by `tests/conformance/` against the
requirements of ConformanceSpec profiles `CP-RS`, `CP-ST` and `CP-CAL`, and
`CP-CE` covers the calibration engine in `printing/calibration.py`. Four
requirements of those profiles are reported as not-tested rather than passing:
`SS-116`, `SS-117` and `SS-120` need the API pipeline, and `CS-110` restates
`CN-104`, whose case already runs. API (`CP-API`) conformance is claimed: every
requirement the §8 routes serve is executed in process, with `AP-114` not-applicable (no rate limit is
enforced) and `AJ-103` recorded as a limitation, and `AP-113` left to `CP-CLI`
because it binds a client, and no valid StockSpec translates into an invalid
RenderSpec under v1.0. Renderer (`CP-RND`) conformance is claimed too: `RS-*`,
`RT-*`, `RB-*`, `RO-*` and `DT-*` are executed, and the cross-environment case
`DT-102` compares Linux and Windows against the published digests. Pipeline
(`CP-PIPE`) conformance is claimed: `PL-101`–`PL-103` execute against the backend
and renderer, and `PH-101`–`PH-105` report `not-tested` with reason `no printer
available` when no printer measurement record is supplied.

---

# Definition of Done

OpenLabelServer v1.0 is complete when:

- Every specification is versioned.
- Every specification has a published schema.
- Every specification includes examples.
- The reference implementation passes the complete conformance suite.
- Rendering is deterministic.
- Physical print accuracy meets specification.
- Every subsystem is independently testable.
- Third-party implementations can be written using only the published specifications.
- Continuous Integration validates schemas, regression tests, conformance tests and performance benchmarks.
