# OpenLabelServer Roadmap

This document tracks planned work and current status. It complements [MILESTONES.md](MILESTONES.md), which defines development waves and agent ownership.

> **Rule #1:** If implementation conflicts with a published specification, **the specification wins.**

---

## Current Status

**Phase:** Waves 0–8 complete — specifications, platform scaffolding and CI, the renderer, the backend, printing and the Vue 3 frontend are in place. Wave 6 (Frontend) is complete with the Vue 3 application shell and its nine screens plus the per-job render job page; its jobs screen lists, submits and reads render jobs, links a completed job's file and opens each job on its own page, its print jobs screen lists, filters, submits, reads and cancels print jobs, its preview screen shows what a stored template renders, its editor reads, edits, renders and live-previews a stored template's document beside the form, its library screen lists the stored templates and opens one in the editor, its assets screen lists, uploads, downloads and deletes the stored assets, its stocks screen stores, changes, replaces and deletes stocks, its printers screen lists discovered printers, refreshes discovery and reads capabilities, and its calibration screen stores, replaces, changes and deletes calibration profiles. Wave 7 (Quality Assurance) is complete — the conformance suite, regression goldens, performance benchmarks and CI checks are in place — and Wave 8 (Documentation) is complete with the user guide, deployment, architecture, database and API versioning guides. The v1.0 release is pending the open v1.0 items and a physical printer measurement record; the physical print checks report `not-tested` when no printer measurement record is available.

OpenLabelServer is preparing its v1.0 release. The public specifications are published and stable enough for conformance-driven implementation, and the renderer implements them for text, shapes, images, barcodes, QR codes and SVG artwork. The backend serves every operation API §8 publishes and executes the render and print jobs it accepts; printing discovers CUPS queues, applies the CalibrationSpec Section 7 transform and submits and reads back jobs over IPP; the frontend is a Vue 3 shell whose jobs, print jobs, preview, editor, library, assets, stocks, printers and calibration wizard screens read the API, with a page for each render job.

| Area | Status |
|------|--------|
| Governance & repository | Complete |
| RenderSpec v1.0 | Published (v1.0 draft) |
| StockSpec v1.0 | Published (v1.0 draft) |
| CalibrationSpec v1.0 | Published (v1.0 draft) |
| REST API v1.0 | Published (v1.0 draft) |
| Conformance specification | Published (v1.0 draft) |
| Conformance suite | Seven profiles executed and claimed — `CP-RS`, `CP-ST`, `CP-CAL`, `CP-CE`, `CP-RND`, `CP-API` and `CP-PIPE`; see [CONFORMANCE.md](CONFORMANCE.md). `CP-CLI` needs a client |
| Reference implementation | Renderer implemented for text, shapes, images, barcodes, QR codes and SVG artwork (`renderer/`); backend serves API §8 and executes render and print jobs (`backend/`); printing discovers CUPS queues, applies calibration profiles and submits and reads back jobs over IPP (`printing/`); frontend shell in place (`frontend/`: Vue 3, Vue Router, nine screens — the jobs, print jobs, preview, editor, library, assets, stocks, printers and calibration wizard screens read the API — and a per-job render job page) |
| Docker / CI | Platform scaffolding complete; release workflow publishes tagged container images and GitHub releases with SHA-256 checksums |

See [CHECKLIST.md](CHECKLIST.md) for the full completion criteria.

---

## Guiding Priorities

1. **Stabilize specifications** — Schemas, examples, and observable behavior before large implementation efforts
2. **Conformance** — Define how implementations prove compliance
3. **Platform** — Reproducible development and CI environments
4. **Renderer** — Deterministic PDF and PostScript output from RenderSpec
5. **Backend & printing** — API service, job orchestration, CUPS integration
6. **Frontend** — Editor, preview, and administration UI
7. **Quality & release** — Regression suite, performance benchmarks, v1.0

---

## Version Milestones

### v0.1 — Foundation

**Goal:** Repository ready for collaborative development.

- [x] Project charter and architecture documentation
- [x] AI agent and contributor guidance (AGENTS.md)
- [x] Development milestones and checklist
- [x] Governance documents complete (CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CHANGELOG, ROADMAP)
- [x] Repository structure (`backend/`, `frontend/`, `renderer/`, etc.)
- [x] GitHub configuration (issue templates, PR template, CODEOWNERS)
- [x] Docker Compose skeleton
- [x] FastAPI and Vue application skeletons (`backend/main.py` is the FastAPI application that serves API §8, and `frontend/` is the Vue 3 application shell the v0.5 item below describes)
- [x] CI pipeline (lint, schema validation)

### v0.2 — Render Pipeline

**Goal:** Validated RenderSpec in, vector PDF out.

- [x] RenderSpec JSON Schema validation in CI (all three schemas and the OpenAPI contract)
- [x] RenderSpec parser and layout engine
- [x] PDF renderer for text and shapes
- [x] Image objects in the PDF and PostScript output (PNG and JPEG in both formats)
- [x] SVG artwork support (the RenderSpec Section 7.2.1 vector profile)
- [x] StockSpec grid layout
- [ ] StockSpec YAML loading (the REST API accepts StockSpec documents as JSON, the equivalent form StockSpec §3 requires implementations to accept; YAML is the canonical file format and the conformance validator reads both the YAML examples and their JSON forms, but no published interface loads a YAML stock file, so no YAML loader is added)
- [x] Golden PDF regression tests

### v0.3 — Rich Content & Data

**Goal:** Production-like label content and variable data.

- [x] Barcode generation (Code 128, Code 39, EAN-13, EAN-8, UPC-A, UPC-E, ITF and Codabar)
- [x] PDF417 barcode generation
- [x] Barcode human-readable caption (`draw_text`)
- [x] QR code generation (Model 2, byte mode, versions 1-40)
- [x] Barcode decode verification (`RO-107`; the suite reads every rasterized symbology back)
- [x] QR code decode verification (`RO-108`; the suite reads a rasterized symbol back)
- [x] Variable data binding and iteration
- [x] Font embedding and typography conformance
- [x] Snapshot-based regression testing (golden PDF and PostScript artifacts under `tests/regression/` with their byte counts and SHA-256 digests in `tests/regression/artifacts.json`, re-rendered and compared byte for byte by the conformance suite; multi-page artifact pagination stays deferred, see Tech Debt and Follow-Up Work)
- [x] PostScript output backend (initial)

### v0.4 — Printing

**Goal:** Print from the platform through standards-based paths.

- [x] REST API reference implementation (render jobs)
- [x] CUPS integration
- [x] IPP printer discovery
- [x] Calibration profile application (CalibrationSpec)
- [x] Queue management
- [x] Job history
- [ ] Physical print conformance tests (registration, scaling) — the cases are implemented and report `not-tested` with reason `no printer available` until a physical printer and a measurement record are supplied through `OPENLABEL_PH_RECORD`

### v0.5 — Web Interface

**Goal:** Operate the platform through a browser.

- [x] Vue 3 application shell (`frontend/`: Vue 3, Vue Router and the header navigation; the jobs screen lists, submits and reads render jobs, links a completed job's file and opens each job on its own page that shows its fields, failure and output and cancels a pending job, the preview screen shows what a stored template renders, the editor reads, edits, stores and renders a stored template's document beside the form, the library screen lists the stored templates and opens one in the editor, the assets screen lists, uploads, downloads and deletes the stored assets, the stocks screen lists the stored stocks, stores, changes, replaces and deletes them and opens one in the editor, the printers screen lists the discovered printers, refreshes discovery and reads one printer's capabilities, the calibration wizard screen lists the stored profiles, stores and replaces them through a four-step CalibrationSpec wizard, changes their metadata and enabled flag and deletes them, and the print jobs screen lists print jobs, filters on a status, submits one, reads one job's details in a panel and cancels a pending one; see [frontend/README.md](frontend/README.md))
- [x] Label editor (RenderSpec authoring: the editor opens and edits a stored document, adds an object of the types whose required properties hold one value, deletes the selected object, duplicates it right after itself with a new unused id and a 2 mm offset, moves it one place in the order it is drawn or into another layer or group and back out to its layer, draws those objects on a read-only canvas that applies each object's `transforms` list, with a sheet view that draws every label of a stock on the page at its margins and pitch and marks labels that extend past the page, moves an object by dragging it on the canvas, resizes, turns and scales one from handles on the canvas, adds an `image` from an asset the document registers, authors an object's `transforms` list, edits a `polyline`'s or a `polygon`'s `points` list, refuses a property number outside the bounds the schema states and keeps the stored one, edits the document's name, description and output options (§4.1, §4.2), edits the document's `assets` registry: adds an asset by hand, removes one no `image` names, and uploads a file through `POST /v1/assets` and registers the stored asset with the content URL the server answers, edits the document's `data` rows: adds and removes rows, imports them from CSV, and previews the document with one chosen row sent as the render job's `data`, adds a `group` and an object inside it at any depth, changes the page size and the stock, opens a stock the catalog stores and translates its grid into the document, adds, deletes, renames and moves a layer, hides it and sets its opacity, and stores a copy of it under a new id through `POST /v1/templates`, starts a blank template from a 100 × 60 mm page with one empty layer through `POST /v1/templates`, undoes and redoes changes through a local history that clears when a template opens or is saved, keeps a draft of unsaved edits per template in browser storage and offers to restore it when the template opens again, and asks before another template or leaving the screen discards unsaved changes)
- [x] Live PDF preview (the editor renders the page beside the form on request and, with Live preview on, again after a change pauses; an older job whose answer arrives late is ignored)
- [x] Stock and asset management (the stocks screen lists one page of the stored stocks with each one's label, grid and margins, filters by name and opens one in the editor, where its page and grid go into the document through API §9.2.1; the screen stores a stock through `POST /v1/stocks` with the optional metadata and geometry, changes one's name and description through `PATCH /v1/stocks/{stock_id}`, replaces one's whole document through `PUT /v1/stocks/{stock_id}` keeping its id and metadata timestamps, checks the StockSpec §6 geometry rules (pitch at least the label size, grid inside the page, outer margins within 0.1 mm, corner radius at most half the smaller label side, printable area inside the label) in the form and on store and replace, and deletes one through `DELETE /v1/stocks/{stock_id}`; the assets screen lists one page of the stored assets filtered by content type, uploads a file through `POST /v1/assets`, links each asset's download and deletes one through `DELETE /v1/assets/{asset_id}`)
- [x] Printer and calibration administration (the printers screen lists one page of `GET /v1/printers`, refreshes discovery through `POST /v1/printers/discover` and reads a printer's capabilities through `GET /v1/printers/{printer_id}/capabilities`; the calibration wizard screen lists one page of `GET /v1/calibrations`, filters by `printer_id`, stores and replaces profiles through a four-step CalibrationSpec wizard, changes metadata and `enabled` through `PATCH` and deletes behind a question)
- [x] Job management UI (the jobs screen reads one page at a time, filters on a status, links each job to its own page and cancels a pending job; the per-job render job page reads `GET /v1/render-jobs/{job_id}`, shows the job's status, progress, references, output options, timestamps, failure and output SHA-256, links a completed job's output and cancels a `queued` or `processing` job; and the print jobs screen lists, filters, submits, reads and cancels print jobs)

### v1.0 — Stable Platform

**Goal:** Production-ready reference implementation and stable public contracts.

- [x] All specifications versioned with published schemas and examples (RenderSpec, StockSpec, CalibrationSpec, REST API and ConformanceSpec publish v1.0 specifications, schemas or OpenAPI contract, and examples under `specs/`)
- [x] Conformance specification and compliance test suite (profiles `CP-RS`,
  `CP-ST`, `CP-CAL`, `CP-CE`, `CP-RND`, `CP-API` and `CP-PIPE` claimed in
  [CONFORMANCE.md](CONFORMANCE.md))
- [x] Deterministic rendering verified across environments (`DT-102`: Linux and
  Windows match the published digests; the compressed path stays unpinned, see
  [Tech Debt and Follow-Up Work](#tech-debt-and-follow-up-work))
- [x] Stable REST API with documented versioning and migration policy (the `/v1` path, the `1.0` API version, the policy in [docs/development/api-versioning.md](docs/development/api-versioning.md), the OpenAPI compatibility gate `scripts/check_openapi_compatibility.py` and its **OpenAPI Compatibility** CI job, and the contract tests in `tests/test_openapi_contract.py`)
- [x] Complete user and developer documentation ([docs/README.md](docs/README.md) indexes the user guide, deployment and configuration guide, architecture overview, development setup, database and API versioning guides and the ADRs; subsystem READMEs cover backend, frontend, renderer, printing, tests and docker; plugin development documentation follows the post-v1.0 plugin system)
- [x] Performance targets met (see CHECKLIST.md): the five targets are checked in [CHECKLIST.md](CHECKLIST.md) and measured by `tests/performance/benchmark.py` against `tests/performance/thresholds.json` in the **Performance** CI job
- [ ] Third-party implementations feasible using only published specs (the specifications, schemas, examples and the HTTP conformance runner `tests/conformance/http_runner.py` let an independent server be checked from a base URL; no independent third-party implementation has been written yet)

---

## Development Waves

Wave dependencies from [MILESTONES.md](MILESTONES.md):

```text
Wave 0 — Foundation
    ↓
Wave 1 — Specifications (RenderSpec, StockSpec, CalibrationSpec, API, Conformance)
    ↓
Wave 2 — Platform (Docker, CI/CD)
    ↓
Wave 3 — Renderer
    ↓
Wave 4 — Backend
    ↓
Wave 5 — Printing
    ↓
Wave 6 — Frontend
    ↓
Wave 7 — Quality Assurance
    ↓
Wave 8 — Documentation
    ↓
Release
```

No large-scale implementation should bypass RenderSpec or violate the architectural principles in [PROJECT_CHARTER.md](PROJECT_CHARTER.md).

---

## Specification Maturity

Specifications evolve independently. Target maturity for v1.0:

| Specification | Location | v1.0 Target |
|---------------|----------|-------------|
| RenderSpec | `specs/renderspec/` | Stable schema, full object model, validation rules, examples |
| StockSpec | `specs/stockspec/` | Stable YAML schema, grid model, example stocks |
| CalibrationSpec | `specs/calibrationspec/` | Stable profile schema, transform rules, examples |
| REST API | `specs/api/` | Stable OpenAPI, auth, errors, job lifecycle |
| Conformance | `specs/conformance/` | Requirement IDs, conformance profiles, verification procedures, claim format |

Specification changes follow the RFC process described in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Non-Goals

This roadmap does not include:

- Vendor SDK integrations
- Windows-only printing paths
- Proprietary label template formats
- Desktop publishing or general graphics editing
- Non-deterministic rendering shortcuts

See [PROJECT_CHARTER.md](PROJECT_CHARTER.md) for the full non-goals list.

---

## Tech Debt and Follow-Up Work

Items below are not on the critical path of the normal use case — validating a
RenderSpec document and rendering it to a deterministic PDF or PostScript. They
are recorded here so they are not lost, and each names what would schedule it.

| Item | Why it is deferred | Trigger |
|------|--------------------|---------|
| `DT-102` beyond the uncompressed path | The comparison now runs on `ubuntu-latest` and `windows-latest` against the published manifest, but the goldens set `output.compress: false` because deflate output can differ between zlib builds, and macOS and arm64 are not in CI | A zlib build that matches across runners, or goldens that pin compressed bytes |
| Harness patches private renderer attributes | `mutations.py` replaces `composition.object_matrix`, `composition._opacity`, `composition._hidden`, `pdf.write`, `fonts.Sfnt.subset`, `postscript._op` and `postscript._type42`; a rename breaks the harness loudly instead of skipping it, but the file needs the same edit, and `scripts/check_claim.py` reads this list from `MUTATIONS`, so a mutation that patches a new attribute fails CI until this row names it | Whenever those modules are refactored |
| Compression-enabled golden artifact | Both published goldens set `output.compress: false` because deflate output can differ between zlib builds, so the default compressed path is byte-unpinned | When the zlib builds match across runners |
| Artifact-level pagination | Page expansion is covered at the plan level; the artifact's page count and page order are not asserted | The first multi-page stock document |
| Physical print measurements | The suite reads a measurement record from `OPENLABEL_PH_RECORD`; without a printer and record, `PH-101`–`PH-105` report `not-tested` with reason `no printer available` | A physical printer and a completed record from the published procedure |
| Parallel case runner | 600 dpi rasterization across the suite dominates CI time; running cases concurrently would help, but risks flakiness in a suite whose value is determinism | When CI runtime starts blocking review |
| Stale requirement counts | Two older changelog entries state "96 requirement entries: 92 pass, 4 not-tested", which the suite has since outgrown | Historical text; left alone until the next release |

## How This Document Changes

- **CONFORMANCE.md** — The published claim; its claimed table, results table and counts, its Environments section and its Limitations section are checked by `scripts/check_claim.py` — the Environments claims against `.github/workflows/test.yml` and the Limitations claims against the reason tables — so a workflow job, runner or artifact it describes that changed, or a limitation whose requirement gained a case, fails CI
- **ROADMAP.md** — High-level direction and milestone status (this file); its conformance status row, its v1.0 milestone, its deferred table and the attribute list of its harness row are checked against the suite by `scripts/check_claim.py`, and its phase line and Current Status table are checked against the repository — the governance files, each published specification's title and schema, the implementation directories, the frontend start, the compose files and workflows, with a release workflow when the row names one, so a profile it calls pending after the suite claimed it, or an attribute list a new mutation has outgrown, fails CI
- **MILESTONES.md** — Wave definitions and subsystem ownership
- **CHECKLIST.md** — Granular completion tracking; the profiles and counts its Conformance section restates are checked against the runner and both reason tables by `scripts/check_claim.py`
- **CHANGELOG.md** — What shipped in each release

Update the roadmap when milestones shift. Record delivered work in the changelog at release time.

---

## Contributing to the Roadmap

Open an issue to propose roadmap changes. Significant architectural shifts require an RFC. Implementation PRs should reference the milestone or checklist items they address.
