# Conformance

Defines how implementations prove compliance with OpenLabelServer specifications.

The published document is [specification.md](specification.md) — **ConformanceSpec v1.0**.
The executable suite lives in [tests/conformance/](../../tests/conformance/) and runs from `scripts/test.sh`.

## Examples

- [examples/worked_transform.yaml](examples/worked_transform.yaml) — the calibration worked example the specification quotes.
- [examples/registration_fixture.json](examples/registration_fixture.json) — the published RenderSpec registration fixture for the `PH-*` physical print checks: a 100.0 mm crosshair and a full-label border on a 100.0 x 150.0 mm page.
- [ph-measurement.md](ph-measurement.md) — the measurement procedure and record format for `PH-101` to `PH-105`: five-sample medians, the ten-label feed spread for `PH-104`, before-and-after calibration, and the published pass/fail limits.
- [ph_measurement_schema.json](ph_measurement_schema.json) and [examples/ph_measurement_record.json](examples/ph_measurement_record.json) — the JSON Schema and worked example for the PH measurement record.
- [tests/conformance/ph_helper.py](../../tests/conformance/ph_helper.py) — builds a validated record from raw readings and suggests a CalibrationSpec profile from the calibration-before medians (see [ph-measurement.md §7](ph-measurement.md#7-building-a-record-and-suggesting-a-calibrationspec-profile)).

## Purpose

A conforming implementation must:

- Accept documents that validate against published schemas
- Produce observable behavior defined by the specifications
- Pass the conformance test suite

Third-party renderers, APIs, and print services should be verifiable using only the published specifications and conformance documents.

## Coverage

| Area | Specification | Requirements | Status |
|------|---------------|--------------|--------|
| RenderSpec | [renderspec/](../renderspec/) | `CN-*`, `RS-*`, `RT-*`, `RB-*` | Published; `RS-*` executed |
| StockSpec | [stockspec/](../stockspec/) | `SS-*` | Published; executed |
| CalibrationSpec | [calibrationspec/](../calibrationspec/) | `CS-*` | Published; `CS-101`–`CS-121` executed |
| REST API | [api/](../api/) | `AP-*`, `AR-*`, `AJ-*`, `AQ-*` | Published; suite pending |
| Renderer output | Golden PDF/PostScript | `RO-*`, `DT-*`, `PL-*` | Published; suite pending |
| Physical printing | Registration, scaling, rotation, feed | `PH-*` | Published; needs hardware |
| Performance (optional) | Render, preview, memory, concurrency | `PF-*` | Published; benchmarks in [tests/performance/](../../tests/performance/) |

## Status

ConformanceSpec v1.0 defines the profiles, requirement identifiers, verification procedures, reporting format and claim format. The executable suite is started: it covers the common rules and the document requirements for RenderSpec, StockSpec and CalibrationSpec. Renderer, API and physical checks follow with their profiles. See [CHECKLIST.md](../../CHECKLIST.md).

## Ownership

Owned by the **QA** and **Governance** subsystems. See [AGENTS.md](../../AGENTS.md).
