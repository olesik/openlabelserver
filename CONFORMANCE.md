# Conformance Claim

This document is the published conformance claim ConformanceSpec §15 asks for. It
names the profiles the reference implementation in this repository claims, the
versions evaluated, where the report is produced, and every result that is not a
pass together with its reason.

## Implementation

| Component | Version |
|-----------|---------|
| OpenLabelServer reference implementation (`backend/`, `renderer/`, `printing/`) | 1.0 (unreleased `main`) |
| RenderSpec | 1.0 |
| StockSpec | 1.0 |
| CalibrationSpec | 1.0 |
| REST API | 1.0 |
| ConformanceSpec | 1.0 |

## Claimed profiles

| Profile | Scope |
|---------|-------|
| `CP-RS` | RenderSpec document validation |
| `CP-ST` | StockSpec document validation |
| `CP-CAL` | CalibrationSpec document validation |
| `CP-CE` | Calibration engine (`printing/calibration.py`) |
| `CP-RND` | Renderer output and determinism (`renderer/`), driven by `tests/conformance/renderer_cases.py` |
| `CP-API` | REST API server (`backend/main.py`), driven in process by `tests/conformance/api_cases.py` |
| `CP-PIPE` | Print pipeline (`PL-101`–`PL-103`) and physical output (`PH-101`–`PH-105`), driven by `tests/conformance/pipeline_cases.py`; the PH cases report `not-tested` with reason `no printer available` when no printer measurement record is supplied |

`CP-CLI` (API client) and `CP-PERF` (the optional performance profile) are
**not claimed**. This repository ships no API client, so `CP-CLI` is not claimed
either: its one requirement, `AP-113`, binds a client's tolerance of unknown
response members and undocumented headers, and the test client the suite drives
the server with is not a product. The optional performance benchmarks run in the
separate **Performance** job and publish their own JSON report, not the conformance
report.

## Report

The report is the JSON document ConformanceSpec §16 defines, produced by the suite
in this repository:

```bash
python3 tests/conformance/runner.py --json
# or, with the artifact CI publishes:
CONFORMANCE_REPORT=conformance-report.json bash scripts/test.sh
```

The **Specification Tests** workflow uploads it as the `conformance-report`
artifact and renders it as the run's job summary, one row per claimed profile with
its pass, fail, not-tested and not-applicable counts. A report covers a whole
profile, so `--json` cannot be combined with `--filter`. The separate
**Performance** workflow job runs `tests/performance/benchmark.py` and uploads
`performance-report.json`; it measures the optional performance targets outside
this report and does not change the claim.

`runner.py` audits its own bookkeeping before it runs a case: a requirement of a
claimed profile with neither a case nor a recorded reason, a case naming a check
that does not exist, a reason that has outlived its case, and a reason outside
every claimed profile each fail the run instead of reaching the report.

No requirement of a claimed profile fails: one requirement is `not-applicable`
and ten are `not-tested`, each listed below with the reason the report carries.
The five `PH-*` entries are conditional: they report `not-tested` with reason
`no printer available` when `OPENLABEL_PH_RECORD` names no measurement record,
and pass or fail against the record when one is supplied.

This file is checked, not only read. `scripts/check_claim.py` compares the claimed
table and the "not claimed" sentence with the profile table of ConformanceSpec §3
and with `PROFILE_REQUIREMENTS`, the results table and the counts with
`NOT_TESTED_REASONS`, `PRINTER_NOT_TESTED_REASONS` and
`NOT_APPLICABLE_REASONS`, and — when `--report` names the report the suite wrote —
the profiles, counts and non-pass results with that report. It reads [ROADMAP.md](ROADMAP.md) too: the conformance status row, the
v1.0 milestone and the deferred table must name the profiles the runner claims,
and a checked milestone may not name a requirement the reason tables record as
unobservable. The deferred table's harness row is held to `MUTATIONS` as well: it
must list exactly the `module.attribute` pairs the mutation table patches, so a
breakage that replaces a new private attribute cannot leave the row's list short.
[CHECKLIST.md](CHECKLIST.md)'s Conformance section is read the same way: the
profiles it claims, its count of `not-tested` requirements and the ids behind it,
its `not-applicable` id, the requirement it records as a limitation, the renderer
families it lists and the profiles it leaves open must agree with
`PROFILE_REQUIREMENTS` and both reason tables.

The Environments and Limitations sections are read against what they describe. The
cases the Environments section says the determinism job runs, the two runners it
names and the raster artifacts it says each platform uploads are read back from
`.github/workflows/test.yml`, and the **Cross-Platform Rasters** job must need
both platforms, so a job, runner or artifact that changes fails here until the
section says what CI now does. A limitation that names a requirement must name one the
reason tables still record, with the status the bullet states; a limitation that outlives
its reason, or names a profile or requirement family the suite claims, fails too.
Counts that record the past — the older changelog entries ROADMAP's deferred table
quotes, for one — stay prose, because they describe what a release wrote and not
what the suite does now.

ROADMAP.md's Current Status section is held to the repository in the same way. Its
phase line and each of its table rows are read back from the tree: the governance
row must find the files it calls complete, each published row the specification
whose title states the version it names and a schema beside it, the implementation
row the directories it names and a frontend that counts as started only when
`frontend/` holds a source tree or a manifest that declares one, and the Docker/CI
row the compose files and workflows it calls complete and no release workflow while
it calls the release pipeline pending. A phase line that names a claimed profile,
promises a printer while a claimed `PH-*` requirement exists, or calls the frontend
unstarted after it started fails too, and a status row the gate does not recognise
fails rather than joining the table unchecked. The wave range (*Waves 0–5 complete*)
and each row's account of what the code does stay prose, because a wave completing
is a planning decision and not a file.

A profile, a requirement, a status or a count that drifts from the
suite fails `scripts/test.sh` and with it the **Specification Tests** workflow,
which runs it against the artifact it publishes.

## Results that are not passes

| Requirement | Status | Reason |
|-------------|--------|--------|
| `AP-114` | not-applicable | API §10.1 makes rate limiting conditional ("when rate limiting is enforced"); this implementation enforces none, so the clause is not triggered. |
| `AJ-103` | not-tested | No valid StockSpec translates into an invalid RenderSpec under v1.0: §9.2.1 copies ten fields whose RenderSpec and StockSpec constraints are identical (and StockSpec's own rules are stricter), so the requirement's condition cannot occur. See the limitation below. |
| `SS-116` | not-tested | The stock-to-RenderSpec translation is observed through `CP-API`, by `AJ-102` and `AJ-107`. |
| `SS-117` | not-tested | The conflicting-inline-stock rule is observed through `CP-API`, by `AJ-102`. |
| `SS-120` | not-tested | Catalog uniqueness of `metadata.id` is observed through `CP-API`, by `AR-104`. |
| `CS-110` | not-tested | Strict-mode rejection is the common rule `CN-104`, whose case runs; a second case would restate it. |
| `PH-101` | not-tested | No printer is available to the suite; the case reports `no printer available` until a physical printer and a measurement record are supplied (`OPENLABEL_PH_RECORD`). |
| `PH-102` | not-tested | No printer is available to the suite; the case reports `no printer available` until a physical printer and a measurement record are supplied (`OPENLABEL_PH_RECORD`). |
| `PH-103` | not-tested | No printer is available to the suite; the case reports `no printer available` until a physical printer and a measurement record are supplied (`OPENLABEL_PH_RECORD`). |
| `PH-104` | not-tested | No printer is available to the suite; the case reports `no printer available` until a physical printer and a measurement record are supplied (`OPENLABEL_PH_RECORD`). |
| `PH-105` | not-tested | No printer is available to the suite; the case reports `no printer available` until a physical printer and a measurement record are supplied (`OPENLABEL_PH_RECORD`). |

## Environments

The report names the operating system, architecture, Python runtime, suite commit
and zlib build of every run, because a digest that differs between environments
cannot be explained without them. The **Specification Tests** workflow runs the
whole suite on Linux and a determinism job on Windows; that job runs `RO-111`,
`RO-114` and every `DT-*` case, so the published goldens and the cross-format
raster comparison are both observed on the two platforms.

`RO-114` also crosses the platform boundary. Each job exports the two rasters its
Ghostscript drew with a SHA-256 of their pixels and the boxes of the pictures it
decoded, uploads them as `conformance-rasters-linux` and
`conformance-rasters-windows`, and the **Cross-Platform Rasters** job, which needs
both, recomputes each digest from the uploaded PNG, requires it to describe the
file it names, and requires the two platforms' rasters to agree. It compares the
exported artifacts too: each one must hash to the digest its manifest publishes,
and the two platforms must publish the same bytes, because byte identity is what
leaves the interpreter's picture decoding as the only difference left to explain.
Both platforms
must run the same Ghostscript version; every pixel outside a picture's box must
match, so a moved bar, module or SVG subpath fails the run, while a picture's
box is compared by the ink it carries, because a picture's decoded and resampled
pixels belong to the interpreter: byte-identical artifacts rasterized by the
Linux and Windows builds of one version differed in 68,940 pixels inside the
JPEG and at the indexed PNG's edges, with the barcode, QR code and SVG
pixel-identical.

`DT-102` — byte-identical output across operating systems or architectures — is
verified against the published artifacts under `tests/regression/`, which are the
bytes one reference environment produced. The suite runs on `ubuntu-latest`
(x86_64) and the determinism job on `windows-latest` (AMD64); both run `DT-102`,
which re-renders every published document and compares the whole-output SHA-256
with the manifest, and each result names the platform it compared. A platform that
formatted a number, ordered a resource or deflated a stream differently fails the
case on that platform.

The published goldens set `output.compress: false`, so the comparison covers the
uncompressed path: deflate output can differ between zlib builds, and a
compression-enabled artifact is byte-unpinned across environments. That gap is
recorded in [ROADMAP.md](ROADMAP.md)'s deferred work, along with the fact that
macOS and arm64 are not among the two environments.

## Limitations

- **`AJ-103`.** The requirement cannot be observed under v1.0 without changing the
  specification: making the mapping lossy (a derived pitch, a unit conversion, a
  newly mapped field with a stricter RenderSpec bound) would create the failure
  mode the requirement describes rather than close a verification gap. The
  response the requirement names is exercised from a stock the catalog holds from
  before it validated its documents (`AP-107`'s `stock-translation-failed`
  fixture); that is evidence about the answer, not about a valid StockSpec reaching
  the code, and it is not counted as if it were. The requirement is reported
  `not-tested`, and this paragraph is its justification. It becomes observable, and
  its case becomes writable, when the mapping or the constraint sets diverge — a
  change that arrives as an RFC against the specification that owns it.
- **`AP-114` and the `429` fixture.** With no rate limiting enforced, the clause
  does not bind and the §18 fixture for a rate-limited response has nothing to
  exercise. Both are recorded here rather than implemented for a test.
- **Physical measurements.** The suite does not drive a printer itself. `PH-101`,
  `PH-102`, `PH-103`, `PH-104` and `PH-105` report `not-tested` with reason
  `no printer available` when no measurement record is supplied; a real printer,
  the published fixture and the procedure in
  [specs/conformance/ph-measurement.md](specs/conformance/ph-measurement.md) produce
  the record the cases check. The geometry peer measures the print path up to the
  device input, and nothing here claims paper.
- **Performance.** The `PF-*` targets are measured by the separate **Performance**
  job (`tests/performance/benchmark.py`) and are reported in
  `performance-report.json`, not in the conformance report; the optional performance
  profile remains unclaimed here.

## Reproducing

```bash
python3 tests/conformance/runner.py            # every case, one line each
python3 tests/conformance/runner.py --filter   # only one requirement prefix
python3 tests/conformance/runner.py --json     # the ConformanceSpec report
OPENLABEL_PH_RECORD=specs/conformance/examples/ph_measurement_record.json \
  python3 tests/conformance/runner.py --filter PH # check a physical measurement record
python3 scripts/conformance_summary.py --check # the job summary renders every profile
```

The report is validated against `CR-1`–`CR-7` and the published JSON Schema
(`specs/conformance/schema.json`) before it is printed; a run whose report does not
hold exits non-zero.
