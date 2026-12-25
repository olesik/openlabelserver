# Conformance

Defines how implementations prove compliance with OpenLabelServer specifications.

The published document is [specification.md](specification.md) — **ConformanceSpec v1.0**.
The executable suite lives in [tests/conformance/](../../tests/conformance/) and runs from `scripts/test.sh`.
The reference implementation's published claim is [CONFORMANCE.md](../../CONFORMANCE.md).

## Examples

- [examples/worked_transform.yaml](examples/worked_transform.yaml) — the calibration worked example the specification quotes.
- [examples/registration_fixture.json](examples/registration_fixture.json) — the published RenderSpec registration fixture for the `PH-*` physical print checks: a 100.0 mm crosshair and a full-label border on a 100.0 x 150.0 mm page.
- [ph-measurement.md](ph-measurement.md) — the measurement procedure and record format for `PH-101` to `PH-105`: five-sample medians, the ten-label feed spread for `PH-104`, before-and-after calibration, and the published pass/fail limits.
- [ph_measurement_schema.json](ph_measurement_schema.json) and [examples/ph_measurement_record.json](examples/ph_measurement_record.json) — the JSON Schema and worked example for the PH measurement record.

## Purpose

A conforming implementation must:

- Accept documents that validate against published schemas
- Produce observable behavior defined by the specifications
- Pass the conformance test suite

Third-party renderers, APIs, and print services should be verifiable using only the published specifications and conformance documents.

## Claimed profiles

The reference implementation claims seven profiles. Their versions are recorded in
[CONFORMANCE.md](../../CONFORMANCE.md).

| Profile | Scope | Status in the claim |
|---------|-------|---------------------|
| `CP-RS` | RenderSpec document validation | Claimed |
| `CP-ST` | StockSpec document validation | Claimed; `SS-116`, `SS-117` and `SS-120` are `not-tested` |
| `CP-CAL` | CalibrationSpec document validation | Claimed; `CS-110` is `not-tested` |
| `CP-CE` | Calibration engine (`printing/calibration.py`) | Claimed |
| `CP-RND` | Renderer output and determinism (`renderer/`) | Claimed |
| `CP-API` | REST API server (`backend/main.py`) | Claimed; `AP-114` is `not-applicable` and `AJ-103` is `not-tested` |
| `CP-PIPE` | Print pipeline and physical output (`PL-101`–`PL-103`, `PH-101`–`PH-105`), including the `CP-RND` and `CP-CE` requirements | Claimed; `PL-*` execute and `PH-*` are conditional |

`CP-PIPE` includes the `CP-RND` and `CP-CE` requirements by profile rule 2.
`CP-CLI` (API client) and the optional `CP-PERF` (performance) profile are **not
claimed**. The repository ships no API client, so `CP-CLI` is not claimed. The
performance benchmarks run in the separate **Performance** job and publish their
own report, not the conformance report.

## Results that are not passes

No requirement of a claimed profile fails. `AP-114` is `not-applicable`, and ten
requirements are `not-tested`: `AJ-103`, `SS-116`, `SS-117`, `SS-120`, `CS-110`
and `PH-101`–`PH-105`. The results table and reasons are in
[CONFORMANCE.md](../../CONFORMANCE.md#results-that-are-not-passes).

The report is the JSON document ConformanceSpec §16 defines. The reference
implementation produces it with [tests/conformance/runner.py](../../tests/conformance/runner.py);
the **Specification Tests** workflow uploads it as the `conformance-report`
artifact and renders it as the job summary. A report covers a whole profile, so
`--json` cannot be combined with `--filter`.

## Physical printing (PH) status

`PH-101` to `PH-105` belong to `CP-PIPE`. The suite does not drive a printer
itself and CI has no printer. When `OPENLABEL_PH_RECORD` names no measurement
record, all five cases report `not-tested` with reason `no printer available`.
When a record is supplied, the cases check it against the published limits and
pass or fail.

To verify physical output with a real printer, print
[examples/registration_fixture.json](examples/registration_fixture.json), follow
[ph-measurement.md](ph-measurement.md), and build the record with
[tests/conformance/ph_helper.py](../../tests/conformance/ph_helper.py). The
record must validate against [ph_measurement_schema.json](ph_measurement_schema.json).
Then check it with the suite:

```bash
OPENLABEL_PH_RECORD=specs/conformance/examples/ph_measurement_record.json \
  python3 tests/conformance/runner.py --filter PH
```

`PH-101` to `PH-105` are conditional results in the claim: an unset
`OPENLABEL_PH_RECORD` does not fail the suite, and a supplied record may pass or
fail. The printed-paper evidence is the record, not a claim that the suite
measured paper.

## Third-party verification

The published specifications and ConformanceSpec v1.0 reports let a third party
check another implementation without importing this repository's backend or
renderer.

### Black-box HTTP runner

[tests/conformance/http_runner.py](../../tests/conformance/http_runner.py) tests
any OpenLabelServer-compatible server from a base URL and credentials. It imports
no backend, renderer or FastAPI test client. Every check sends HTTP requests and
writes a ConformanceSpec §16 report for `CP-API` and `CP-PIPE`, validated against
the published schema and `CR-1` to `CR-7` before it is written.

```bash
python3 tests/conformance/http_runner.py \
  --base-url http://127.0.0.1:8000 \
  --api-key ols_admin_key --bearer admin-token \
  --viewer-bearer viewer-token \
  --report conformance-report.json
```

The base URL and credentials can also come from `OPENLABEL_BASE_URL`,
`OPENLABEL_API_KEY`, `OPENLABEL_BEARER`, `OPENLABEL_USERNAME` / `OPENLABEL_PASSWORD`,
`OPENLABEL_VIEWER_API_KEY`, `OPENLABEL_VIEWER_BEARER` and
`OPENLABEL_VIEWER_USERNAME` / `OPENLABEL_VIEWER_PASSWORD`. See
[tests/conformance/README.md](../../tests/conformance/README.md#black-box-http-runner)
for credential handling, cleanup, printer checks, and how the runner reports
renderer-internal and calibration-engine entries it does not collect.

### PH measurement helper

[tests/conformance/ph_helper.py](../../tests/conformance/ph_helper.py) turns raw
PH readings into a record that passes [ph_measurement_schema.json](ph_measurement_schema.json)
and checks the medians, scale errors, feed spread and results against the
samples. It also suggests a valid CalibrationSpec profile from the
calibration-before medians:

```bash
python3 tests/conformance/ph_helper.py raw_readings.json \
  --record ph_measurement_record.json \
  --profile suggested_calibration.json
```

The suggested profile is a starting correction. Apply it and verify the residual
with `PH-105`. The procedure is in
[ph-measurement.md §7](ph-measurement.md#7-building-a-record-and-suggesting-a-calibrationspec-profile),
and the helper behavior is pinned in
[tests/conformance/README.md](../../tests/conformance/README.md#ph-measurement-helper).

## Ownership

Owned by the **QA** and **Governance** subsystems. See [AGENTS.md](../../AGENTS.md).
