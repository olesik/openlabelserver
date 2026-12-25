# OpenLabelServer

> **Open-source, self-hosted platform for deterministic label rendering and printing.**
>
> **Render once. Print anywhere.**

OpenLabelServer is a vendor-independent label generation platform designed for professional print workflows. It generates deterministic, vector-based output for pre-cut label sheets and prints directly through CUPS using standards-based PDF and PostScript.

Unlike traditional label software, OpenLabelServer does **not** rely on proprietary templates, Windows printer drivers, or manufacturer SDKs. Every label layout is defined declaratively and rendered with repeatable, pixel-accurate results.

---

## Project Goals

* Deterministic rendering
* Self-hosted deployment
* Vector-first rendering pipeline
* API-first architecture
* Docker-native deployment
* Vendor-independent printing
* Extensible and modular design
* Reproducible output
* Open standards

---

## Features

* Published v1.0 specifications with schemas and examples: RenderSpec, StockSpec, CalibrationSpec, REST API and ConformanceSpec
* FastAPI REST API with Bearer-token and API-key authentication, SQLite storage, migrations, backup and retention
* Render and print job queues that execute jobs and expose status, errors and output artifacts
* Deterministic PDF and PostScript rendering: text, shapes, PNG and JPEG images, SVG artwork, barcodes (including PDF417), QR codes, embedded fonts and variable data
* Vue 3 web interface with nine screens and a per-job render job page, including the label editor with canvas editing, undo and redo, drafts and live preview
* CUPS/IPP printer discovery, queue management, job cancellation and calibration profile selection and application
* Docker Compose stack, tagged-release workflow for container images and GitHub releases, and CI for lint, tests, conformance, OpenAPI compatibility, performance and browser checks
* Conformance suite and published claim for `CP-RS`, `CP-ST`, `CP-CAL`, `CP-CE`, `CP-RND`, `CP-API` and `CP-PIPE`, plus golden PDF and PostScript regression tests

---

## User guide

How to use the browser screens and the REST API to store stocks and templates,
upload assets, render and download jobs, discover printers, calibrate a printer
and submit print jobs is in [docs/user-guide.md](docs/user-guide.md).

---

## Architecture

```text
Browser
    │
    ▼
Web UI (Vue)
    │
REST API (FastAPI)
    │
RenderSpec
    │
Renderer
    │
PDF / PostScript
    │
Print Service
    │
CUPS
    │
Printer
```

---

## Core Principles

OpenLabelServer is built around a few simple principles.

### Declarative

Everything is described as data.

Layouts are defined in a versioned RenderSpec rather than hardcoded rendering logic.

### Deterministic

Identical inputs should always produce identical output.

Rendering should be reproducible across operating systems, deployments, and printers.

### Vendor Independent

No proprietary label formats.

No Windows-only dependencies.

No manufacturer SDKs.

### Open Standards

The project is built on widely adopted technologies including:

* PDF
* PostScript
* SVG
* IPP
* OpenType
* Docker
* OpenAPI

---

## RenderSpec

The heart of OpenLabelServer is **RenderSpec**.

RenderSpec is a versioned JSON document describing everything required to render a label:

* page geometry
* stock definition
* objects
* assets
* fonts
* variable data
* output options

The renderer consumes only RenderSpec.

This allows multiple renderers (PDF, PostScript, SVG, ZPL, EPL, etc.) to share a common specification.

---

## Label Stock

Label stock geometry is defined by the versioned StockSpec, whose canonical serialization is YAML and which also accepts equivalent JSON.

Example:

```yaml
stockspec: "1.0"

page:
  width: 215.9
  height: 279.4
  format: letter

label:
  width: 66.675
  height: 25.4

grid:
  rows: 10
  columns: 3

margins:
  top: 12.7
  left: 4.76

pitch:
  horizontal: 69.85
  vertical: 25.4
```

Adding new label stock should never require code changes.

---

## Repository Structure

```text
openlabelserver/

├── specs/              Published specifications, schemas, and examples
├── backend/            REST API service (FastAPI)
├── frontend/           Web UI (Vue 3)
├── renderer/           RenderSpec rendering engine
├── printing/           CUPS / print service
├── docker/             Container images and Compose stacks
├── scripts/            CI, lint, and validation tooling
├── tests/              Automated and conformance tests
├── examples/           End-to-end workflow examples
├── docs/               Setup, database, API versioning and ADR guides
├── rfcs/               Requests for Comments
├── plugins/            Optional extension modules
├── reference/          Reference implementation overview
└── .github/            Workflows, issue templates, CODEOWNERS
```

Published JSON Schemas and OpenAPI contracts live under `specs/`. See [specs/README.md](specs/README.md) for the specification index, and [docs/README.md](docs/README.md) for the documentation index. The [shipping workflow example](examples/shipping_workflow/README.md) shows one complete workflow through StockSpec, RenderSpec, CalibrationSpec and the REST API.

---

## Roadmap

See [ROADMAP.md](ROADMAP.md) for current status and milestone tracking.

**Current phase:** Waves 0–8 complete. The specifications, platform scaffolding and CI, the renderer, the backend, printing and the Vue 3 frontend are in place, with the conformance suite, regression goldens, performance benchmarks and the user, deployment, architecture, database and API versioning guides. The v1.0 release is pending the open v1.0 items in the roadmap and a physical printer measurement record; the physical print checks report `not-tested` when no printer record is available. The roadmap lists the remaining v1.0 work and the deferred items.

---

## Releases

Releases use Semantic Versioning tags of the form `vMAJOR.MINOR.PATCH`, such as
`v0.1.0`. Before you push the tag, move the `[Unreleased]` entries in
[CHANGELOG.md](CHANGELOG.md) into a new section headed
`## [MAJOR.MINOR.PATCH] - YYYY-MM-DD` and leave `[Unreleased]` for later work.

```bash
git tag v0.1.0
git push origin v0.1.0
```

The **Release** workflow at `.github/workflows/release.yml` runs on the pushed
tag. It checks that the tag has the `vMAJOR.MINOR.PATCH` form and that
`CHANGELOG.md` has a non-empty section for that version. It reads the API version
from `API_VERSION` in `backend/main.py` (API §8.1) and checks the OpenAPI
contract against the previous release tag with
[`scripts/check_openapi_compatibility.py`](scripts/check_openapi_compatibility.py).
It builds the `app` target of the `backend` and `frontend` Dockerfiles and the
`stub` target of the `renderer` and `printing` Dockerfiles — the backend runs
render and print jobs in its own process, so those two services stay
placeholders — and pushes each image to GitHub Container Registry as
`ghcr.io/<owner>/<repository>/<service>:<version>` and `:latest`, recording the
OCI digest of each image. The publish job creates a source archive and copies
the OpenAPI contract, writes `SHA256SUMS` and `release-manifest.json` with the
file checksums and image digests, verifies the checksums, and creates a GitHub
release titled `OpenLabelServer v<version>` whose notes state the API version
and carry the changelog section. When the section is longer than GitHub's
release body limit, the notes keep the opening entries and point at
`CHANGELOG.md` for the rest. The release assets include the archive, the
contract, the checksum list and the manifest.

The workflow uses the automatic `GITHUB_TOKEN` with `packages: write` for the
images and `contents: write` for the release; no other repository secret is
needed. Image names and tags are in [docker/README.md](docker/README.md#releases).
The API versioning, compatibility and deprecation rules are in
[docs/development/api-versioning.md](docs/development/api-versioning.md).

---

## Deployment and configuration

To run OpenLabelServer with Docker Compose, configure its services, and keep
its data, see [docs/deployment.md](docs/deployment.md). Container details and
image names are in [docker/README.md](docker/README.md).

---

## Project Status

**Waves 0–8 complete.** The specifications, platform and CI, renderer, backend,
printing and Vue 3 frontend are implemented, and the quality assurance and
documentation work is in place. The v1.0 release is pending the open v1.0 items
and a physical printer measurement record.

| Area | Status |
|------|--------|
| Repository structure and governance | Complete |
| Specifications | Published (v1.0 draft): RenderSpec, StockSpec, CalibrationSpec, REST API and ConformanceSpec |
| Platform and CI | Compose stack, lint and test workflows, and tagged-release workflow for container images and GitHub releases |
| Reference implementation | Renderer, backend, printing and Vue 3 frontend with nine screens and a per-job render job page |
| Conformance | Seven profiles executed and claimed — `CP-RS`, `CP-ST`, `CP-CAL`, `CP-CE`, `CP-RND`, `CP-API` and `CP-PIPE`; `CP-CLI` and `CP-PERF` are not claimed. See [CONFORMANCE.md](CONFORMANCE.md) |

See [ROADMAP.md](ROADMAP.md) and [CHECKLIST.md](CHECKLIST.md) for milestone tracking.

---

## Contributing

Contributions are welcome.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide. Related governance documents:

- [PROJECT_CHARTER.md](PROJECT_CHARTER.md)
- [MILESTONES.md](MILESTONES.md)
- [AGENTS.md](AGENTS.md)
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- [SECURITY.md](SECURITY.md)
- [CHANGELOG.md](CHANGELOG.md)
- [ROADMAP.md](ROADMAP.md)
- [CONFORMANCE.md](CONFORMANCE.md) — the published ConformanceSpec claim

Use the GitHub issue templates (bug report, feature request, specification change) when opening issues. Before implementing new functionality, open an issue to discuss significant architectural or specification changes.

The project follows one guiding principle:

> **The specification is the product; the code is an implementation of the specification.**

---

## License

Licensed under the Apache License 2.0.

See the `LICENSE` file for details.

---

## Vision

OpenLabelServer aims to become the open platform for professional label generation.

By separating layout, rendering, and printing through a stable, versioned specification, the project enables deterministic output, long-term maintainability, and support for multiple rendering and printing backends without changing application logic.
