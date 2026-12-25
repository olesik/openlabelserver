# Tests

Automated tests for the reference implementation and specification conformance.

## Test layers

| Layer | Where | Purpose |
|-------|-------|---------|
| Schema and examples | `scripts/validate_schemas.py`, `scripts/validate_openapi.py`, `scripts/validate_examples.py` | Validate documents and API request examples against the JSON Schemas and OpenAPI contract |
| Conformance | [tests/conformance/](conformance/) | Fixture-driven requirement cases for the claimed profiles |
| Unit and subsystem | [tests/test_*.py](.) | Renderer, printing, backend, storage, metrics, frontend server and script checks |
| Regression | [tests/regression/](regression/) | Golden PDF and PostScript artifacts with their SHA-256 digests (`RO-111`) |
| Performance | [tests/performance/](performance/) | Optional `CP-PERF` benchmarks |
| Frontend | [frontend/tests/](../frontend/tests/) | Vitest unit tests and Playwright browser tests |

## Layout

```text
tests/
├── conformance/     Requirement cases, rules, runners and fixtures for the claimed profiles
├── fixtures/        CUPS/IPP printer configuration for the printing geometry tests
├── performance/     CP-PERF benchmarks and thresholds
├── regression/      Golden PDF/PostScript artifacts and manifest
├── README.md
└── test_*.py        Unit and subsystem tests, one file per area
```

The Python tests are flat files named by subsystem:

| Area | Test files |
|------|------------|
| Renderer | `test_renderer_assets.py`, `test_renderer_barcode.py`, `test_renderer_binding.py`, `test_renderer_clip.py`, `test_renderer_composition.py`, `test_renderer_coordinates.py`, `test_renderer_fonts.py`, `test_renderer_geometry.py`, `test_renderer_layout.py`, `test_renderer_objects.py`, `test_renderer_output.py`, `test_renderer_pdf417.py`, `test_renderer_qrcode.py`, `test_renderer_renderspec.py`, `test_renderer_svg.py` |
| Printing | `test_printers.py`, `test_print_execution.py`, `test_print_jobs.py`, `test_printing_calibration.py`, `test_printing_cups.py`, `test_printing_discovery.py`, `test_printing_geometry.py`, `test_printing_ipp.py`, `test_printing_peer.py`, `test_printing_registration.py` |
| Backend API, jobs and storage | `test_api_app.py`, `test_api_auth.py`, `test_config.py`, `test_job_execution.py`, `test_request_logging.py`, `test_storage_models.py`, `test_database_migrations.py`, `test_database_maintenance.py` |
| Metrics | `test_metrics.py` |
| Frontend server and Compose build | `test_frontend_server.py`, `test_compose_app_stack.py` |
| Conformance tooling | `test_claim_docs.py`, `test_conformance_audit.py`, `test_conformance_mutations.py`, `test_conformance_rasters.py`, `test_compare_rasters.py`, `test_http_conformance_runner.py`, `test_pipeline_cases.py`, `test_ph_helper.py`, `test_ph_measurement_record.py` |
| Gates and release | `test_validate_examples.py`, `test_openapi_contract.py`, `test_openapi_compatibility.py`, `test_release.py`, `test_gate_contract.py` |
| Performance | `test_performance_benchmarks.py` |

## Conformance suite

[tests/conformance/](conformance/) runs the requirement IDs defined in
[ConformanceSpec v1.0](../specs/conformance/specification.md):

```bash
python3 tests/conformance/runner.py
```

The published claim in [CONFORMANCE.md](../CONFORMANCE.md) covers seven profiles:

| Profile | Scope |
|---------|-------|
| `CP-RS` | RenderSpec document validation |
| `CP-ST` | StockSpec document validation |
| `CP-CAL` | CalibrationSpec document validation |
| `CP-CE` | Calibration engine (`printing/calibration.py`) |
| `CP-RND` | Renderer output and determinism (`renderer/`) |
| `CP-API` | REST API server (`backend/main.py`) |
| `CP-PIPE` | Print pipeline (`PL-101`–`PL-103`) and physical output (`PH-101`–`PH-105`) |

`CP-CLI` (API client) and `CP-PERF` (the optional performance profile) are not
claimed. No requirement fails: `AP-114` reports `not-applicable`, and ten report
`not-tested` — `AJ-103`, `SS-116`, `SS-117`, `SS-120`, `CS-110` and
`PH-101`–`PH-105`. The five `PH-*` cases are conditional: they report
`not-tested` with reason `no printer available` when `OPENLABEL_PH_RECORD` names
no measurement record, and pass or fail against the record when it is set. See
[tests/conformance/README.md](conformance/README.md) for the requirement tables,
the reason for each non-pass result, the black-box HTTP runner
(`tests/conformance/http_runner.py`) and the PH measurement helper
(`tests/conformance/ph_helper.py`).

## Regression artifacts

[tests/regression/](regression/) publishes the golden PDF and PostScript
artifacts for the representative documents — base-14 text and stock placement, a
registered face, raster pictures and a multi-page stock grid — with their
manifest, which records each exact byte count and SHA-256 digest (`RO-111`). The
conformance suite verifies the committed bytes against the manifest and
re-renders each document for a byte comparison. It renders each PostScript
artifact with Ghostscript, so the suite needs `gs` on `PATH` or
`OPENLABEL_GS` pointing at the executable. Republish with
`python3 tests/regression/publish.py` after an intentional change. See
[regression/README.md](regression/README.md).

## Request metrics

[test_metrics.py](test_metrics.py) pins the backend's OpenTelemetry HTTP request
metrics (`backend/main.py`): the `http.server.request.duration` histogram and the
`http.server.active_requests` up/down counter, their attributes for a successful
request and a `404`, a real OTLP export to a local collector configured through the
standard `OTEL_*` variables, and that no `/metrics` or `/v1/metrics` route is served.
The OTLP export test runs one completed and one failed render job and checks that the
HTTP metric, the job counters, the duration histogram and both gauges reach the local
collector. A second subprocess test keeps the periodic exporter quiet with a long
export interval and checks that the job counters, duration histogram and gauges still
reach the collector when the backend shuts down. It also pins the render and print job
metrics (`backend/metrics.py`): the accepted,
completed and failed counters with `job.type`, the duration histogram in seconds with
`job.type` and `job.outcome` for completed and failed jobs, the fact that a cancelled
job records neither, and the queue depth and running job gauges with `job.type` as a
render or print job is accepted, runs, finishes or is cancelled.

## Database maintenance

[test_database_migrations.py](test_database_migrations.py) pins the schema version in
`PRAGMA user_version`, migration of an unversioned database that keeps its rows,
idempotent reopening and refusal of a newer schema version.
[test_database_maintenance.py](test_database_maintenance.py) pins backup and restore
round trips and refusals, retention counts, preservation of active jobs, referenced
assets and recent rows, dry-run behavior, and the `scripts/database.py` command line.
See [docs/development/database.md](../docs/development/database.md).

## PH registration fixture

[test_printing_registration.py](test_printing_registration.py) pins the published
registration fixture for ConformanceSpec Section 13.2 (`specs/conformance/examples/registration_fixture.json`):
it validates against the RenderSpec schema, carries a full-label border and a
100.0 mm crosshair, and renders to PDF and PostScript with the declared 100.0 x
150.0 mm page.

[test_ph_measurement_record.py](test_ph_measurement_record.py) pins the published PH
measurement procedure (`specs/conformance/ph-measurement.md`) and record format
(`specs/conformance/ph_measurement_schema.json`, example
`specs/conformance/examples/ph_measurement_record.json`): the example validates
against the schema, names the fixture's SHA-256 digest, its five-sample medians and
ten-label feed spread agree with its raw samples, its results copy those values
against the published limits, and the schema rejects wrong sample counts, changed
limits and missing results.

[test_ph_helper.py](test_ph_helper.py) pins `tests/conformance/ph_helper.py`: it
builds a schema-valid record from raw readings, recomputes medians, scale errors,
feed spread and results, rejects non-finite values and wrong sample counts, and
suggests a valid CalibrationSpec profile whose offset, scale and rotation invert
the calibration-before medians.

[test_pipeline_cases.py](test_pipeline_cases.py) pins the `CP-PIPE` cases in
`tests/conformance/pipeline_cases.py`: `PL-101` to `PL-103` pass against the
backend and renderer, `PH-101` to `PH-105` report `not-tested` with reason
`no printer available` when `OPENLABEL_PH_RECORD` is unset, pass against the
published example record, and fail when a recorded sample is outside its limit.

## Performance benchmarks

[tests/performance/](performance/) measures the five optional `CP-PERF`
requirements in ConformanceSpec §14: render time, preview time, peak render
memory, concurrent readers and concurrent jobs. The published limits and workload
sizes are in [thresholds.json](performance/thresholds.json), and the runner is
[tests/performance/benchmark.py](performance/benchmark.py):

```bash
python3 tests/performance/benchmark.py --report performance-report.json
```

The **Performance** CI job runs it on every push and pull request, uploads the
JSON report and fails when a threshold fails. [tests/performance/README.md](performance/README.md)
records each measurement method. [test_performance_benchmarks.py](test_performance_benchmarks.py)
pins the thresholds to ConformanceSpec §14, strict judging, report writing and
the measurement helpers; `CP-PERF` remains unclaimed in [CONFORMANCE.md](../CONFORMANCE.md).

## API compatibility and release tests

[test_openapi_compatibility.py](test_openapi_compatibility.py) pins the
OpenAPI breaking-change gate in `scripts/check_openapi_compatibility.py`: it
accepts compatible additions and deprecation markers, rejects removed
operations, fields, parameters and enum values, required input additions,
tighter request constraints and wider response values, and reports the CLI
exit status. [test_release.py](test_release.py) pins `scripts/release_metadata.py`,
`scripts/release_checksums.py` and `.github/workflows/release.yml`: release tag
and changelog validation, API version reading, release notes, image digest
recording, `SHA256SUMS` and `release-manifest.json`, tagged image builds and the
GitHub release publish step. See
[docs/development/api-versioning.md](../docs/development/api-versioning.md).

## Printing peer

[test_printing_peer.py](test_printing_peer.py) checks the CUPS server the printing
work discovers printers from. The **Specification Tests** job installs `cupsd` and
`ippeveprinter` (`cups-ipp-utils`), creates one driverless queue, and exports
`CUPS_SERVER` and `OPENLABEL_CUPS_REQUIRED=1`, so a job that lost the peer fails;
a development host without CUPS skips the tests that need the peer and names the
reason.

[test_printing_ipp.py](test_printing_ipp.py) pins the IPP codec without a server:
the bytes a request starts with, the attributes a response decodes to, the `Print-Job`
request whose document follows the end tag, and the messages the codec must reject.
[test_printing_cups.py](test_printing_cups.py) asks that peer for its queues, for
one queue's attributes, for its capabilities and for its job history through
`printing.cups`, has the peer accept a submitted document, shows it in the history it
reports and follows it by the job id the answer names until the scheduler reports it
`completed`, and pins the §8.9 field mappings, the `Print-Job` request bytes, the
`Get-Job-Attributes` and `Cancel-Job` requests, the `Get-Jobs` selection and the
`Pause-Printer`/`Resume-Printer` requests, the wait each request is given and the queue
names it refuses, on any machine;
its peer tests skip or fail the same way, under the same variable. The job also makes a
scheduler administrator and exports its Basic credential as `OPENLABEL_CUPS_USERNAME`
and `OPENLABEL_CUPS_PASSWORD`; the peer test pauses the queue with it, submits a
document, requires the job to stay unprinted, then resumes the queue and waits for the
job to complete; a second peer test cancels a job the paused queue holds and waits for
the scheduler to report it `canceled`.
[test_printing_geometry.py](test_printing_geometry.py) measures the printed geometry
on a second peer that declares its Letter media and 300 dpi: the published Avery 5160
stock is rendered with a mark at every label frame's origin, submitted through a raw
CUPS queue, rasterized from the document the device spooled, and required to place
every frame within `0.5` mm, the span within `0.5%` and the top row within `0.2`
degrees of the stock's geometry. [test_printing_discovery.py](test_printing_discovery.py) runs
the pass that asks for every queue with its capabilities, and [test_printers.py](test_printers.py)
the four §8.9 operations — reconcile, list, retrieve and capabilities — against a stub
client everywhere and against that peer where it runs, including the `503` a server
that cannot be asked earns.

[test_printing_calibration.py](test_printing_calibration.py) checks the Section 7 map
`printing.calibration.matrix` against `apply_transform` point by point, and
[test_print_execution.py](test_print_execution.py) drives the print queue: the statuses
it walks, the profile that reaches the renderer as that map, the media type and copies
it submits, the PostScript artifact it hands the printer unchanged, the cancellation
that reaches the printer and the one it cannot make, and the §5.5 failure each step
earns.

## Status

`scripts/test.sh` runs Compose validation, schema validation, OpenAPI validation,
example validation, the unit and subsystem tests under `tests/test_*.py`, the
conformance runner, the mutations check, the claim gate and the job summary
check. The **Specification Tests** workflow runs it on every push and pull
request with Ghostscript and a local CUPS/IPP printer peer, and uploads the
conformance report and the Linux cross-format rasters. The **Determinism
(Windows)** job runs `RO-111`, `RO-114` and the `DT-*` cases on Windows;
**Cross-Platform Rasters** compares the two platforms' rasters; **Performance**
runs `tests/performance/benchmark.py`; **OpenAPI Compatibility** runs
`scripts/check_openapi_compatibility.py`; and **Frontend** runs the Vitest suite,
the build and the browser tests under `frontend/tests/`.

## Ownership

Owned by the **QA** subsystem. See [AGENTS.md](../AGENTS.md).
