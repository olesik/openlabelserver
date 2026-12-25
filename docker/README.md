# OpenLabelServer Container Platform

Docker images and Compose stacks for local development, CI, and production
deployments of OpenLabelServer.

## Layout

```text
docker/
├── backend/          FastAPI REST API image
├── frontend/         Vue web UI image
├── renderer/         RenderSpec rendering engine image
├── printing/         CUPS / print service image
├── ci/               CI tooling image (schema validation, lint helpers)
├── docker-compose.yml
├── docker-compose.dev.yml
└── docker-compose.prod.yml
```

Application source lives outside this directory (`backend/`, `frontend/`,
`renderer/`, `printing/`). Each service Dockerfile exposes two build targets:

| Target | Purpose |
|--------|---------|
| `stub` | Runnable placeholder; `BUILD_TARGET=stub` asks for it |
| `app` | Full service image (the default for `backend` and `frontend`) |

The `backend` and `frontend` services build their `app` target, so the stack
serves the application. The `renderer` and `printing` services keep the `stub`
target, because the backend renders and submits in its own process.

## Quick Start

For deployment setup, environment variables, persistent storage, backup and
restore, see [docs/deployment.md](../docs/deployment.md).

From the repository root:

```bash
# Validate compose configuration
docker compose -f docker/docker-compose.yml config

# Build the application images (the backend and the frontend bundle)
docker compose -f docker/docker-compose.yml build

# Serve it: http://127.0.0.1:5173 gets the built app and its /v1 API
docker compose -f docker/docker-compose.yml up

# Build the placeholders instead
BUILD_TARGET=stub docker compose -f docker/docker-compose.yml build

# Start the development stack
docker compose -f docker/docker-compose.yml -f docker/docker-compose.dev.yml up

# Run CI validation inside the CI container
docker compose -f docker/docker-compose.yml --profile ci run --rm ci
```

## Compose Files

| File | Use |
|------|-----|
| `docker-compose.yml` | Base service definitions, networks, and volumes |
| `docker-compose.dev.yml` | Development overrides (bind mounts, debug ports) |
| `docker-compose.prod.yml` | Production overrides (restart policy, read-only root) |

### Production

```bash
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.prod.yml \
  up -d
```

The stack builds the `app` target for the backend and the frontend, so the
production stack serves the built Vue bundle and the API it forwards `/v1` to.
Set `BUILD_TARGET=stub` in the environment to build the placeholders instead.

## Releases

On a pushed `vMAJOR.MINOR.PATCH` tag, the **Release** workflow
(`.github/workflows/release.yml`) checks the tag and changelog entry, checks
the OpenAPI contract against the previous release, and builds the `app` target of
the `backend` and `frontend` Dockerfiles and the `stub` target of the `renderer`
and `printing` Dockerfiles, which the backend runs in its own process. It pushes
four images to GitHub Container Registry:

```text
ghcr.io/<owner>/<repository>/backend:<version>
ghcr.io/<owner>/<repository>/frontend:<version>
ghcr.io/<owner>/<repository>/renderer:<version>
ghcr.io/<owner>/<repository>/printing:<version>
```

Each image gets the version without its leading `v` (tag `v0.1.0` gives
`0.1.0`) and the `latest` tag. The image job records the OCI digest reported by
the build (`sha256:...`); the publish job attaches a source archive, the OpenAPI
contract, `SHA256SUMS` for the file checksums, and `release-manifest.json` with
the tagged image references, digests and asset checksums to the GitHub release.
Verify the checksums after downloading the assets:

```bash
sha256sum -c SHA256SUMS
```

The workflow also publishes the GitHub release notes with the API version and
the changelog section for that version. See the Releases section of the root
[README](../README.md#releases) and
[docs/development/api-versioning.md](../docs/development/api-versioning.md) for
the tag, changelog and API compatibility rules.

## Services

| Service | Port (dev) | Description |
|---------|------------|-------------|
| `backend` | 8000 | FastAPI REST API |
| `frontend` | 5173 | Vue 3 web interface |
| `renderer` | 8001 | RenderSpec PDF/PostScript engine |
| `printing` | — | CUPS print integration |
| `ci` | — | Schema and specification validation (profile: `ci`) |

## Environment Variables

Common variables are documented inline in `docker-compose.yml`. Set Compose
interpolation variables in a `.env` file at the repository root, or use a local
`docker-compose.override.yml` (gitignored) for variables the base file does not
pass into a service, such as `OPENLABEL_DATABASE`, `OPENLABEL_AUTH` and the
`OTEL_*` metrics settings. See [docs/deployment.md](../docs/deployment.md) for
the full deployment and configuration guide.

The frontend `app` target serves its bundle and forwards `/v1` to the backend in
`OLS_API_URL` (Compose sets `http://backend:8000`), so the browser and the API
share one origin and no cross-origin rule applies.

The backend exports OpenTelemetry HTTP request metrics, job counters and duration, and
queue depth and running job gauges when
`OTEL_EXPORTER_OTLP_ENDPOINT` (or `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT`) names an
OTLP HTTP/protobuf collector; set `OTEL_SERVICE_NAME=openlabelserver-backend` to
name the service. It serves no `/metrics` route, because API §8 publishes no
metrics operation. See [backend/README.md](../backend/README.md#metrics).

For smaller build contexts, copy or symlink `docker/.dockerignore` to the
repository root as `.dockerignore` once the Platform team adopts it project-wide.

## Subsystem Ownership

This directory is owned by the **Platform** subsystem. Application Dockerfiles
must not embed printer-specific logic or bypass RenderSpec. See
[AGENTS.md](../AGENTS.md) and [MILESTONES.md](../MILESTONES.md).
