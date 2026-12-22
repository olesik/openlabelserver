# Backend

FastAPI REST API service for OpenLabelServer.

## Responsibilities

- REST API defined in [specs/api/](../specs/api/)
- Asset storage and retrieval
- Render and print job queue management
- Authentication and configuration
- Logging and metrics

## Status

Wave 4 (Backend) has started: `backend/main.py` serves `GET /v1/health` and
`GET /v1/info` under the mandatory `/v1` prefix, stamps `X-API-Version: 1.0` on
every response and renders
errors as RFC 9457 `application/problem+json` problem documents
(`backend/problems.py`). The templates, stocks and calibration-profile resources
store RenderSpec, StockSpec and CalibrationSpec documents in a SQLite database whose
tables are the SQLAlchemy models `backend/models.py` declares (`backend/storage.py`),
and uploaded files are stored in the same database; the render and print queues
(`backend/execution.py`) execute the jobs this service accepts, and the info resource
reports the rendering formats and printing capability they provide. Authentication is
off unless `OPENLABEL_AUTH` configures it (API §4.1).

`OPENLABEL_AUTH` holds one JSON object — `{"principals": [{"id": …, "username": …,
"roles": […], "bearer_token": …, "api_key": …, "password": …}]}` — and each principal
carries the §4.5 identity, one or more of the §4.6 roles and at least one credential: a
`bearer_token` for `Authorization: Bearer`, an `api_key` for `X-API-Key` that must carry
the §4.4 `ols_` prefix, or a `password` for §4.3's password grant. A request presenting
both headers is decided by the Bearer token (§4.2); one presenting neither, or a
credential no principal holds, is the §4.7 `401` with
`WWW-Authenticate: Bearer realm="OpenLabelServer"`. Every role reads and only `admin`
writes, so a `viewer` or `operator` mutation is the §4.6 `403`; `GET /v1/health`,
`GET /v1/info` and `POST /v1/auth/token` answer without credentials, and `/v1/info`
reports `capabilities.authentication` as the configuration decides.

§4.3's grants issue stored tokens rather than signed ones: `POST /v1/auth/token`
exchanges a password, an API key — configured or issued — or a refresh token for an
access token and a single-use refresh token, the pair lives in the `tokens` table, so a
restart keeps it and rotation is deleting it, and the token names the configured
principal whose roles therefore never leave the configuration. `GET /v1/auth/me`
answers the §4.5 `User` the request authenticated as, with the moment the configuration
the identity comes from was read as its `created_at`. §4.4's lifecycle is
`/v1/auth/api-keys`: an administrator creates a key and is answered its secret once,
lists the keys by `prefix` and `last_used_at`, and revokes one, after which nothing
authenticates with it — the secret itself is stored as its digest, so no row can hand
it back.

Without the variable the service is the §4.1 implicit administrator, and §8.2's
operations answer `401` rather than inventing an identity to issue credentials for.

`POST /v1/templates/{template_id}/validate` validates a RenderSpec body against
the published [schema](../specs/renderspec/schema.json) without loading or
persisting anything (API §8.3, RFC-0001): `200` with `{"valid": true}` for a valid
document, `422` with one `errors` entry per failing field (§5.3), `409` when
`document.id` differs from the path id, and `400` for a body that is not JSON
(§5.2). The rules are the schema file itself, read through `jsonschema`, so the
API has no second definition of a RenderSpec to drift from — and the `app` image
copies that file next to `backend/`.

Templates are a stored resource (API §8.3). `POST /v1/templates` takes a RenderSpec
body, validates it against the published schema before storing anything, answers
`201` with the `Template` resource, `422` (§5.3) for a document that fails the
schema and `409 Conflict` for an id already in the catalog; the resource id is
`document.id` (§9.3). `GET /v1/templates/{id}` answers `200` or `404`,
`PUT /v1/templates/{id}` revalidates and replaces the document — `409` when
`document.id` names another identity, `404` when the path id is not stored —
`PATCH /v1/templates/{id}` merges the `name` and `description` OpenAPI's
`TemplatePatch` publishes into the document and validates the result before
storing it, and `DELETE /v1/templates/{id}` answers `204` or `404`.

`GET /v1/templates` lists the stored templates in the API §6.2 pagination
envelope, honouring the §6.1 `page` and `page_size` bounds and answering `400`
(§5.2) for anything outside them. `sort` names `id`, `created_at`, `updated_at`
or `name` with an optional `-` for descending (the default is `-created_at`, ties
broken by id) and `filter` matches a case-insensitive substring of
`document.name` — a RenderSpec carries no tag, so no template has one for the
OpenAPI parameter's tag half to match. An unknown sort field is the §5.2 `400`,
not a silent default. A response with another page carries the §6.3 `Link` header —
`rel="next"` while a next page exists and `rel="first"` when the request is not on
the first page — and each target keeps the request's page size and any `sort` /
`filter`, so following it stays in the same collection.

Stocks and calibration profiles are stored resources too (API §8.4 and §8.5,
`AR-104`), with the same six operations and the same `201`, `404`, `409` and `422`
answers, and their bodies are read through the published
[StockSpec](../specs/stockspec/schema.json) and
[CalibrationSpec](../specs/calibrationspec/schema.json) schemas — the `422` detail
names the document that failed, so a bad profile is not reported as a RenderSpec.
Their identity is `document.metadata.id` (§9.3): a create whose `metadata.id` is
already in the catalog is a `409 Conflict`, and a replace whose document names
another id is the `409` before the `404` an unknown path id earns. `PATCH` edits what
OpenAPI publishes for each patch body — `name`, `description` and `tags` inside
StockSpec `metadata`, and `name`, `description` and the root `enabled` flag for a
CalibrationSpec profile. A StockSpec document is also checked against the §6 geometry
rules the schema cannot express: pitch at least the label size
(`pitch.horizontal`/`pitch.vertical`, `SS-105`), every label inside the page
(`grid.columns`/`grid.rows`, `SS-106`), explicit right and bottom margins within
0.1 mm of the sheet space the grid leaves (`margins.right`/`margins.bottom`,
`SS-107`), a corner radius at most half the smaller label side
(`label.corner_radius`, `SS-109`) and a printable area inside the label
(`printable_area`, `SS-110`). `POST /v1/stocks` and `PUT /v1/stocks/{stock_id}` answer
the §5.3 `422` with those field names and rule codes and store nothing. The stocks
collection's `filter` matches a case-insensitive substring of `metadata.name`, and
the calibrations collection's `printer_id` keeps the profiles whose
`printer.identifier` is that printer.

Assets are files rather than documents (API §8.6, `AR-105`). `POST /v1/assets` reads
the required `multipart/form-data` `file` field and answers `201` with the `Asset`
resource: the id is a server-generated opaque `ast_` string, the name is the
optional field or the uploaded filename, the content type is the `content_type`
hint when given and the file part's own otherwise (`application/octet-stream` when
neither names one), and the size and SHA-256 describe the bytes actually stored.
The type must be one of the six §8.6 allows (`image/png`, `image/jpeg`,
`image/svg+xml`, `font/ttf`, `font/otf` and `application/octet-stream`); anything
else is the §5.3 `422` and stores nothing. `GET /v1/assets/{id}` answers that
metadata with `url` naming the §9.5 content URI, and `GET /v1/assets/{id}/content`
serves the bytes exactly as uploaded under their stored media type, so a PNG
survives the round trip unchanged. `GET /v1/assets` lists them in the §6.2 envelope,
newest first, with the `content_type` parameter keeping the assets of one media type
(compared case-insensitively, and an empty page rather than an error when nothing
was uploaded as that type), and `DELETE /v1/assets/{id}` answers `204` or the `404`
for an id nothing stored, after which the metadata and content operations answer
`404` too. A repeated `Idempotency-Key` replays the upload it already stored — the
same `201` and body, naming the same asset and creating no second one — and answers
the §5.2 `409` when the body under that key changed; the key is remembered for §10's
day, then free again, and a key whose asset has since been deleted is released rather
than replayed. `python-multipart` parses the upload; its own `422` for a body without a
`file` field is rewritten as the published problem document with a `file` entry, so
a missing required field is not the only error whose shape differs from §5.3.

A stored template names its uploaded assets the way API §9.5 asks (`AJ-107`).
`assets[].source` and `fonts[].variants[].source` are stored as the client sent them
unless they name a stored asset — by the opaque `ast_` id the upload answered, by the
`/v1/assets/{id}/content` path, or by that path on whatever host the client uploaded
through — in which case the document carries the URI this host serves. Create and
replace rewrite alike, and a document read back and stored again is already in the
published form, so it does not move between writes. An external HTTPS URL, a base64
data URI and a local path are the document's own content and are stored untouched, and
so is a reference to an `ast_` id nothing stored, which rewriting would turn into a URI
that answers `404`.

Render jobs are accepted rather than executed (API §8.7, `AR-107` to `AR-110`).
`POST /v1/render-jobs` takes the submission body the section publishes and answers
`202` with the job: an opaque `rnd_` id, `object: "render_job"`, `status: "queued"`,
`progress: 0`, the `template_id` / `stock_id` it named, and the `output` options it was
accepted with — the submission's own, or the `pdf` / `300` dpi defaults OpenAPI gives
them. Exactly one of `template_id` and `document` must be provided; neither or both is
the §5.4 `422` whose `errors[0].code` is `missing-template-or-document`, an
`output.format` outside `pdf` / `postscript` (or a `dpi` outside 72–2400) is the §5.3
`422` on `output.format` / `output.dpi`, and a `stock_id` no catalog holds is the §5.4
`422` `stock-not-found`. Nothing validates or renders the submitted document yet: an
effective RenderSpec only exists once §9.2.2 has translated a stock into it, so §9.1's
validation belongs to the execution that builds it, and a `template_id` the catalog
does not hold is not rejected at submission — §8.7 states no such rule and §5.4 names
no code for it — so both become facts of a job when one runs. `GET
/v1/render-jobs/{job_id}` answers the job or the §5.2 `404`, carrying the §5.5 `error`
of a failed job and the `completed_at` moment it stopped; `GET /v1/render-jobs` lists
the accepted jobs newest first in the §6.2 envelope, filters on the section's five
`status` values, and answers `400` for anything else. `DELETE /v1/render-jobs/{job_id}`
cancels a job the lifecycle still lets reach `cancelled` — a `queued` or `processing`
one — and answers the job it cancelled; a job that already finished is the `409` the
operation publishes, and an id no job has is its `404`. The transitions are the store's
rather than the API's: `backend/storage.py` holds the section's lifecycle (`queued` →
`processing` → `completed` / `failed`, and `cancelled` from either) and refuses every
other move, which is what the executor will drive once job execution exists.
`GET /v1/render-jobs/{job_id}/output` serves the file a completed job holds, under the
media type of the `output.format` it was accepted with — `application/pdf` or
`application/postscript` — and byte for byte, so a download is the render's own output
rather than a second render. A job that has not completed has no file to serve and
answers the `409` the operation publishes, and an id no job has is its `404`; the file
is stored by the execution that renders the job, through the same store.

`Idempotency-Key` makes a job submission replayable (API §10): a repeated key answers
the `202` the submission already earned and the job it accepted, with the same `rnd_`
or `prt_` id and no second job, and the same key with a different body is the `409`.
The key is claimed once the job is stored, so two requests racing for one key leave
that key naming one job, and a body without a key is a second job (the `AQ-104`
negative control).

A render job is executed by the queue the application starts on startup
(`backend/execution.py`): one `queued` job is claimed as `processing`, its effective
document is built in the §9.2.2 order — the stored template or the submitted document,
the §9.2.1 stock translation, the job's `data` — and rendered with
`renderer.output.artifact` in the `output.format` the submission was accepted with. The
renderer validates the document before it draws (§9.1), and an `assets` or `fonts`
reference this API serves (§9.5) is resolved in process to the stored bytes, so a job
never depends on the network. The artifact is the file the output download serves, and
a job that cannot be rendered ends `failed` with the §5.5 `error` on its resource: a
type drawn from the §5.2 table, a message, and the renderer's own reason when it was the
renderer that refused. A job cancelled while it renders keeps `cancelled`. There is no
operation that starts a job — §8.7 publishes none — and no job is executed when the
application is built but not served, which is why the tests drive `run_once` directly.
A print job is accepted `queued` and the print queue executes it: the document §9.2.2
builds is rendered, the CalibrationSpec Section 7 transform of the profile the
submission settled is composed into the page plan after layout and before emission, and
the document is submitted to the printer with IPP `Print-Job` (`printing/cups.py`). Its
status names the step it is in — `rendering` while the document is produced, `printing`
while the scheduler holds it — and the queue then follows the scheduler's job with
`Get-Job-Attributes`: `completed`, `cancelled` or `failed` when the scheduler reports
that ending, and progress from the impression counts the scheduler states. The
scheduler's job id is kept in the `print_job_tracking` table beside the job, because
§8.8 publishes no field for it. A job that cannot be rendered ends `failed` with a
`validation-error`; a profile
or asset that is gone is `not-found`; and a printer that would not take the document is
`service-unavailable`, or `not-found` when the scheduler no longer has the queue.

Print jobs are accepted the same way (API §8.8). `POST /v1/print-jobs` names the
printer the job prints on, settles the calibration profile it will print with, and
answers `202` with the job: an opaque `prt_` id, `object: "print_job"`, `status:
"queued"`, `progress: 0`, the `printer_id`, the `copies` OpenAPI defaults to `1`, and
the `calibration_id` it resolved. The printer has to be one discovery reported — the
`printers` table §8.9's `POST /v1/printers/discover` fills — so a submission naming a
printer no pass recorded is the §5.4 `422` `printer-not-found`. A named
`calibration_id` is used exclusively (§9.4), and one no catalog holds is a `422` on that
field carrying no business code, because §5.4 names none; an omitted one lets
CalibrationSpec Section 8 select over every stored profile, a tie `metadata.updated_at`
cannot order is the §5.4 `422` `ambiguous-calibration-profile` with the RFC-0004
`context` of `profiles` (the tied ids, ascending) and `precedence` — settled at
acceptance rather than by an execution, which only applies the profile the job
recorded — and a selection that matches nothing is the identity transform, so the job
records no profile. When an inline `document` or a stored `template_id` gives §9.2.2
a document to build, the effective document is validated before acceptance: a failure
of the translated `page` or `stock` is the §5.4 `422` `stock-translation-failed`,
reachable from a stock stored before this resource validated its documents because
the v1.0 StockSpec and RenderSpec constraints on the mapped fields are identical, and
anything else is the document's own §5.3 `422`. `GET /v1/print-jobs` lists the
accepted jobs newest first in the §6.2 envelope and filters on §8.8's six `status`
values (`processing` is a render job's, so it is a `400` here), and `GET
/v1/print-jobs/{job_id}` answers the job or the §5.2 `404`. `DELETE
/v1/print-jobs/{job_id}` cancels a job that has not finished and answers it with
`status: "cancelled"` and the `completed_at` moment it stopped — the store's §8.8
lifecycle decides which statuses reach `cancelled`, so `queued`, `rendering` and
`printing` do — while a job that already `completed`, `failed` or `cancelled` is the
§5.2 `409` AR-111 leaves to the implementation, which is the status OpenAPI publishes
for the operation. A job the scheduler had already taken is cancelled there too with
RFC 8011's `Cancel-Job`, named by the id the `print_job_tracking` table holds; a job
that never reached the printer has no id, so nothing is sent, and a scheduler that
refuses or cannot be reached leaves the stored `cancelled` because §8.8 publishes no
answer for it.

The catalogs are a SQLite database whose tables `backend/models.py` declares as
SQLAlchemy models (B2 — Storage). `OPENLABEL_DATABASE` names the file, which is
what keeps them across a restart; without it the service uses a process-local
(`:memory:`) database, so a stored document or asset outlives a request but not the
process. Only the identity, the document and the §7.1 timestamps are stored for a
catalog row — `object` is derived, because the catalog is the resource type — and an
asset row carries the metadata above with the file beside it. A render job row keeps
the submission, the status it has reached, its progress and, once it fails, the §5.5
error; a print job row keeps the same columns under §8.8's own lifecycle, the
scheduler's id of a job it is printing sits in the `print_job_tracking` table beside
it, and a `printers` row carries what discovery reported: the identifier, name and state, the connection,
the make-and-model string, the accepting flag and the capabilities as the
`PrinterCapabilities` document.

The conformance suite drives the application in-process: `AP-101` to `AP-112` and
`AP-115`, and `AR-101` to `AR-106` now that the catalogs store documents and assets,
`AR-107` to `AR-110` now that a render job can be
submitted and queried, `AJ-105`, `AJ-106` and `AJ-108` now that a print job settles
the calibration profile it prints with, and `AJ-101`, `AJ-102` and `AJ-104` now that
the queue renders a stock-translated job: the artifact's page and painted records are
the named stock's, an inline `stock` is replaced rather than merged, and both pipelines
refuse an effective document the schema rejects before anything is executed.
`AJ-103` stays open: it asks for a valid
StockSpec that translates into an invalid RenderSpec, and the v1.0 mapping preserves
the constraints the schema checks. `CP-API` is claimed by that suite: `AP-114` is
not-applicable because no rate limit is enforced, and `AJ-103` is the claim's
recorded limitation; `AP-113` binds an API client and belongs to `CP-CLI` under
[RFC-0007](../rfcs/RFC-0007-ap-113-is-a-client-requirement.md)
([CONFORMANCE.md](../CONFORMANCE.md)).

Every operation the service serves is held to the published contract
(`tests/test_openapi_contract.py`): an answer must be a status, media type and body
the operation documents, with the body validated against the OpenAPI document's own
schema, and every operation the contract publishes must be served or named in the
test as deferred to the subsystem that will serve it. §8.9's printers were the last
set named there and are now served, so nothing is deferred: `POST
/v1/printers/discover` reconciles the queues a CUPS server reports and the capabilities
each publishes into the `printers` table (`printing/discovery.py` is the pass, and the
`CUPS_SERVER` the backend service is given names the server), `GET /v1/printers` lists
the table in the §6.2 envelope, and `GET /v1/printers/{printer_id}` and its
`/capabilities` answer the recorded printer and what that pass found. The check also
holds the document to §5.2 — the operations that validate a body or a query parameter
publish the `400` they can answer, which the document left out for the printers
collection until it was served — and the §6.2 envelope of every collection is
validated with the rest, because the published list schemas require it.

The container healthcheck probes `GET /v1/health` in the `app` stage, while the
stub stage keeps the unversioned `/health` its placeholder server answers.

## Configuration

`backend/config.py` reads the environment once, when the application is built, and
the application takes every setting from the `Settings` it returns. These variables
configure the service:

| Variable | Default | Meaning |
|---|---|---|
| `OPENLABEL_DATABASE` | process-local (`:memory:`) | the SQLite file the catalogs, assets and jobs live in |
| `OPENLABEL_AUTH` | unset, so authentication is off (API §4.1) | the JSON principals `backend/auth.py` reads; a principal's `password` is what §4.3's password grant checks |
| `OLS_LOG_LEVEL` | `info` | the request log's threshold: `debug`, `info`, `warning`, `error` or `critical` |
| `CUPS_SERVER` | `localhost:631` | the CUPS server §8.9's discovery asks for its queues (`printing/cups.py`); an IPP endpoint as `host[:port]`, read by the printing client rather than by `Settings` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` | unset, so no metrics are exported | standard OpenTelemetry OTLP HTTP/protobuf endpoint the HTTP and job metrics export to; the signal-specific variable wins when both are set |
| `OTEL_SERVICE_NAME` | OpenTelemetry's default (`unknown_service`) | standard OpenTelemetry service name attached to exported metrics |
| `OTEL_METRICS_EXPORTER` | `otlp` | standard OpenTelemetry exporter choice; `none` disables export |

An unset variable and one set to an empty string mean the same thing — the default —
because that is how Compose passes a variable a deployment leaves out. A variable
set to something invalid stops the application instead of being defaulted away, and
the message names the variable, and for `OPENLABEL_AUTH` the principal and field at
fault.

The `OTEL_*` variables are standard OpenTelemetry configuration read by FastAPI and
the OpenTelemetry SDK when the application starts, not by `Settings`; the Metrics
section below names the ones the backend documents.

The rest of the process configuration belongs to the entrypoint rather than the
application: `scripts/entrypoints/backend.sh` takes `OLS_PORT` for the port uvicorn
binds and `OLS_MODE` for stub or application, while `OLS_ENV` is the other services'
to consume. The backend reads none of those, so it does not restate them and a setting
with no consumer cannot drift into one that looks configured but is ignored.

## Structured logging

Every HTTP request writes one JSON object to stderr (`backend/logging.py`): the §8
operation the request named — its published `operationId` and `summary`, declared on
the route — with `method`, `path`, `status` and `duration_ms`, under `time`, `level`,
`logger` and `message`. The status class selects the severity — `info` for a `2xx` or
`3xx`, `warning` for a `4xx` and `error` for a `5xx` — and `OLS_LOG_LEVEL` sets the
threshold the `openlabelserver.http` logger applies. A request the router never
matched carries no operation, because §8 publishes none for it, though its path and
outcome are still logged. The entrypoint runs uvicorn with `--no-access-log`, so the
structured line is the only request record.

## Metrics

The backend records standard OpenTelemetry HTTP server metrics through FastAPI's
built-in telemetry (`backend/main.py`): the `http.server.request.duration`
histogram in seconds and the `http.server.active_requests` up/down counter, with
the OpenTelemetry HTTP semantic-convention attributes such as
`http.request.method`, `url.scheme`, `http.route` and
`http.response.status_code`. A request the router matched carries its path
pattern as `http.route`; a request no route matched carries none.

The backend also records job metrics on the same meter provider
(`backend/metrics.py`): the `openlabelserver.jobs.accepted`,
`openlabelserver.jobs.completed` and `openlabelserver.jobs.failed` counters, each
carrying `job.type` (`render` or `print`), and the
`openlabelserver.jobs.duration` histogram in seconds with `job.type` and
`job.outcome` (`completed` or `failed`). A job is counted as accepted once the
submission is stored, and a replayed `Idempotency-Key` request counts no second job.
The duration runs from `created_at` to `completed_at` when the job completes or
fails. A cancelled job is not counted as completed or failed and records no
duration.

Two gauges on the same meter provider report the queue state, each carrying
`job.type`: `openlabelserver.jobs.queue.depth` in `{job}` counts the `queued` jobs
waiting in the render or print queue, and `openlabelserver.jobs.running` in `{job}`
counts the jobs the queue is executing (`processing` for a render job; `rendering`
or `printing` for a print job). The gauges are updated when a job is accepted, a
queue step runs, and a job is cancelled, and both are set to `0` when the queues
start.

The REST API publishes no metrics operation — API §8.1 has only `GET /v1/health`
and `GET /v1/info` — so the backend serves no `/metrics` route. To export the
metrics, point the standard OpenTelemetry variables at an OTLP HTTP/protobuf
collector (FastAPI reads them when the application starts):

```bash
export OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318
export OTEL_SERVICE_NAME=openlabelserver-backend
```

Use `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` for a metrics-only URL, set
`OTEL_METRICS_EXPORTER=none` to turn export off, and set
`OTEL_METRIC_EXPORT_INTERVAL` (milliseconds) to change the export period. Without
an endpoint the instrumentation is a no-op and nothing is exported. On shutdown
the queues stop after the job they hold, then FastAPI flushes its OTLP exporters, so
the last job metrics are exported before the process exits. The
OpenTelemetry SDK and OTLP HTTP exporter are pinned in
[backend/requirements.txt](requirements.txt); tests install an in-memory reader
in [tests/test_metrics.py](../tests/test_metrics.py).

## Database migrations, backup and retention

The SQLite schema has a version in `PRAGMA user_version`. `backend/storage.py` runs the
forward-only migrations in `backend/migrations.py` when it opens the database, so an
old file keeps its rows and gains what later versions added. A file whose schema
version is newer than the build supports is refused with an error.

`backend/maintenance.py` and `scripts/database.py` are the operator tools; the REST
API publishes none of these operations:

- `python3 scripts/database.py migrate catalog.sqlite` applies pending migrations.
- `python3 scripts/database.py backup catalog.sqlite backup.sqlite` copies a running
database with SQLite's online backup API and checks its integrity.
- `python3 scripts/database.py restore backup.sqlite catalog.sqlite --force` verifies
a backup and replaces the target. Stop the service first.
- `python3 scripts/database.py prune catalog.sqlite --job-days 30 --asset-days 30`
removes old finished jobs, their outputs and tracking rows, expired tokens and
idempotency records, and unreferenced old assets. Add `--dry-run` to only count them.

See [docs/development/database.md](../docs/development/database.md) for details.

## Running locally

```bash
python3 -m pip install -r backend/requirements.txt
python3 -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
curl -fsS http://127.0.0.1:8000/v1/health
curl -fsS http://127.0.0.1:8000/v1/info
curl -fsS http://127.0.0.1:8000/v1/templates
curl -fsS -X POST http://127.0.0.1:8000/v1/templates \
  -H 'Content-Type: application/json' \
  --data @specs/renderspec/examples/simple_label.json
curl -fsS http://127.0.0.1:8000/v1/templates/simple_address_label
curl -fsS -X DELETE http://127.0.0.1:8000/v1/templates/simple_address_label
curl -fsS -X POST http://127.0.0.1:8000/v1/templates/simple_address_label/validate \
  -H 'Content-Type: application/json' \
  --data @specs/renderspec/examples/simple_label.json
curl -fsS -X POST http://127.0.0.1:8000/v1/assets \
  -F file=@tests/conformance/fixtures/renderspec/assets/mark.png
curl -fsS -o mark.png http://127.0.0.1:8000/v1/assets/ast_.../content
```

The container image runs the same application through
`scripts/entrypoints/backend.sh` (`uvicorn backend.main:app`).

## Ownership

Owned by the **Backend** subsystem. See [AGENTS.md](../AGENTS.md).
