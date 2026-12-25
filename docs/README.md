# Documentation

Supplementary documentation for OpenLabelServer.

OpenLabelServer has completed Waves 0–8: the specifications, platform and CI,
renderer, backend, printing and Vue 3 frontend are in place, with the test
suites and the guides below. The v1.0 release is pending; see
[ROADMAP.md](../ROADMAP.md) for current status and remaining v1.0 work.

## Guides

| Guide | Contents |
|-------|----------|
| [user-guide.md](user-guide.md) | User guide (browser screens and REST API: stocks, templates, assets, render jobs, printers, calibration and print jobs) |
| [architecture/overview.md](architecture/overview.md) | Architecture overview (subsystem responsibilities, request-to-job and render/print flows, storage) |
| [deployment.md](deployment.md) | Deployment and configuration guide (Docker Compose, environment variables, storage and backup) |
| [development/setup.md](development/setup.md) | Local environment and the checks to run before a pull request |
| [development/specifications.md](development/specifications.md) | Specification development guide (specification set, change workflow, schemas, examples, conformance and validation) |
| [development/database.md](development/database.md) | Database migrations, backup, restore and retention |
| [development/api-versioning.md](development/api-versioning.md) | API versioning, deprecation, compatibility gate and release policy |
| [adr/](adr/) | Architecture Decision Records |

## Examples

- [Shipping label workflow](../examples/shipping_workflow/README.md) — a complete StockSpec, RenderSpec, CalibrationSpec and REST API workflow.

## Authoritative sources

| Topic | Location |
|-------|----------|
| Published specifications | [specs/](../specs/) |
| Project charter | [PROJECT_CHARTER.md](../PROJECT_CHARTER.md) |
| Development milestones | [MILESTONES.md](../MILESTONES.md) |
| Completion criteria | [CHECKLIST.md](../CHECKLIST.md) |
| Current roadmap | [ROADMAP.md](../ROADMAP.md) |
| Contributor guide | [CONTRIBUTING.md](../CONTRIBUTING.md) |
| Conformance claim | [CONFORMANCE.md](../CONFORMANCE.md) |
| Deployment and configuration guide | [deployment.md](deployment.md) |
| Database migrations, backup and retention | [development/database.md](development/database.md) |
| API versioning and deprecation policy | [development/api-versioning.md](development/api-versioning.md) |

When documentation conflicts, **published specifications in `specs/` win**.
