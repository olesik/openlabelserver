# Deployment and Configuration

How to run OpenLabelServer with Docker Compose, configure its services, and keep
its data. The published specifications in [specs/](../specs/) define behavior;
this guide covers operating the reference implementation.

## What the stack runs

`docker/docker-compose.yml` defines the stack:

| Service | Image target | Host port | Role |
|---------|--------------|-----------|------|
| `backend` | `app` | `8000` (`OLS_BACKEND_PORT`) | FastAPI REST API, render and print job queues |
| `frontend` | `app` | `5173` (`OLS_FRONTEND_PORT`) | serves the built Vue bundle and forwards `/v1` to the backend |
| `renderer` | `stub` | `8001` (`OLS_RENDERER_PORT`) | placeholder; the backend renders in its own process |
| `printing` | `stub` | — | placeholder; the backend submits print jobs in its own process |
| `ci` | `ci` | — | validation tools, started with the `ci` profile |

`docker compose up` builds the `app` target for `backend` and `frontend`, so the
stack serves the application. The `renderer` and `printing` services stay
placeholders in the base stack, because the backend renders and submits in its
own process.

The services share the `openlabelserver` network. The base stack also declares
two named volumes: `openlabelserver-output` for the renderer's
`/var/lib/openlabelserver/output`, and `openlabelserver-cups-spool` for the
printing service's `/var/spool/cups`.

## Prerequisites

- Docker Engine or Docker Desktop with the Compose v2 plugin (`docker compose
  version`).
- Commands below run from the repository root.

## Start the stack

Check the effective Compose configuration, then build and start the services:

```bash
docker compose -f docker/docker-compose.yml config
docker compose -f docker/docker-compose.yml up --build
```

To run in the background:

```bash
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml ps
docker compose -f docker/docker-compose.yml logs -f backend
docker compose -f docker/docker-compose.yml down
```

Open the web interface at `http://127.0.0.1:5173/`. The frontend forwards `/v1`
to the backend, so the browser and the API share one origin. The backend also
publishes its API directly at `http://127.0.0.1:8000/v1`. Health endpoints are
`http://127.0.0.1:8000/v1/health` for the backend and
`http://127.0.0.1:5173/health` for the frontend.

The Compose files set host ports with `OLS_BACKEND_PORT`,
`OLS_FRONTEND_PORT` and `OLS_RENDERER_PORT`; see
[Environment variables](#environment-variables).

The `ci` service runs under the `ci` profile:

```bash
docker compose -f docker/docker-compose.yml --profile ci run --rm ci
```

### Development and production overrides

| Files | Use |
|-------|-----|
| `docker/docker-compose.yml` | Base stack with the application images |
| `docker/docker-compose.yml` + `docker/docker-compose.dev.yml` | Development stack: `restart: "no"`, `OLS_LOG_LEVEL: debug`, read-only source mounts for `backend`, `renderer`, `printing` and `specs` |
| `docker/docker-compose.yml` + `docker/docker-compose.prod.yml` | Production stack: `restart: always`, `OLS_ENV: production`, `OLS_LOG_LEVEL: info`, read-only root filesystem for `backend` and `renderer` with a `/tmp` tmpfs |

```bash
# Development
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.dev.yml \
  up

# Production
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.prod.yml \
  up -d
```

The development frontend still serves the built bundle. For live reload while
changing frontend code, run `npm run dev` in `frontend/` instead. The production
override makes the backend root filesystem read-only, so mount a writable
volume for its database as shown under [Storage](#storage).

### Pass extra settings with a local override

The base Compose file passes only some variables into the services. Variables
such as `OPENLABEL_DATABASE`, `OPENLABEL_AUTH`, `OLS_LOG_LEVEL` and the
`OTEL_*` metrics settings belong in a local Compose override file. Create
`docker/docker-compose.override.yml` (it is gitignored; relative paths in it
resolve from `docker/`):

```text
services:
  backend:
    environment:
      OLS_LOG_LEVEL: info
      OPENLABEL_DATABASE: /data/catalog.sqlite
      OPENLABEL_AUTH: '{"principals": [{"id": "admin", "username": "admin", "roles": ["admin"], "bearer_token": "replace-with-a-secret"}]}'
    volumes:
      - ../database:/data
```

Pass the override file with `-f` on every Compose command:

```bash
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.prod.yml \
  -f docker/docker-compose.override.yml \
  up -d
```

## Environment variables

Set Compose interpolation variables in the shell or in a `.env` file at the
repository root before running `docker compose`. Variables a container reads
must also be listed in that service's `environment` block; use a local override
for the backend settings the base Compose file does not pass.

### Compose variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `BUILD_TARGET` | `app` for `backend` and `frontend`, `stub` for `renderer` and `printing` | Build stage; set `stub` to build placeholders for every service |
| `OLS_IMAGE_TAG` | `dev` | Tag for built images (`openlabelserver/<service>:<tag>`) |
| `OLS_ENV` | `development` in the base stack; `development` or `production` in the overrides | Environment name passed to the services |
| `OLS_BACKEND_PORT` | `8000` | Host port mapped to backend port `8000` |
| `OLS_FRONTEND_PORT` | `5173` | Host port mapped to frontend port `5173` |
| `OLS_RENDERER_PORT` | `8001` | Host port mapped to renderer port `8001` |
| `CUPS_SERVER` | unset | CUPS/IPP server `host[:port]` for discovery and print submission; passed to `backend` and `printing`. Unset uses `localhost:631` inside the container |

### Backend variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `OPENLABEL_DATABASE` | `:memory:` | SQLite file for catalogs, assets, jobs, outputs, tokens, keys and printers. The base Compose file does not pass it; set it in an override and mount its directory |
| `OPENLABEL_AUTH` | unset | JSON object with `principals`; unset disables authentication and uses the implicit administrator of API §4.1. Set it in an override |
| `OLS_LOG_LEVEL` | `info` | Request log threshold: `debug`, `info`, `warning`, `error` or `critical`; an invalid value stops the application with the variable's name |
| `CUPS_SERVER` | `localhost:631` | CUPS/IPP endpoint `host[:port]`; the base Compose file passes it through |
| `OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` | unset | Standard OpenTelemetry OTLP HTTP/protobuf endpoint for HTTP and job metrics; the signal-specific variable wins when both are set |
| `OTEL_SERVICE_NAME` | OpenTelemetry default | Service name on exported metrics, for example `openlabelserver-backend` |
| `OTEL_METRICS_EXPORTER` | `otlp` | Exporter choice; set `none` to disable metrics export |
| `OTEL_METRIC_EXPORT_INTERVAL` | OpenTelemetry default | Export period in milliseconds |

An unset variable and an empty variable both mean the default. An invalid value
stops the application instead of falling back. See
[backend/README.md](../backend/README.md#configuration) for the settings and
[backend/README.md](../backend/README.md#metrics) for metrics.

#### Authentication

`OPENLABEL_AUTH` holds one JSON object with a `principals` array. Each principal
needs a non-empty `id`, `username` and non-empty `roles` array, plus at least one
credential: `bearer_token`, `api_key` (must start with `ols_`), or `password`.
The roles are `admin`, `operator` and `viewer`; every role reads and only
`admin` writes (API §4.6). Without `OPENLABEL_AUTH`, authentication is off and
the service answers as the single implicit administrator of API §4.1.

The override example above configures one administrator with a bearer token.
Replace the placeholder secret before you start the stack. The API §4.3 token
grant, §4.4 API-key lifecycle and §4.5 identity are served under `/v1/auth`.

#### Printing and CUPS

The Compose stack includes no CUPS server. The backend asks the server named by
`CUPS_SERVER` for queues during `POST /v1/printers/discover` and submits print
jobs to it over IPP. Point `CUPS_SERVER` at a CUPS/IPP server the backend
container can reach, for example a CUPS service on the `openlabelserver`
network or an address of a host server. Keep the server reachable from the
backend container; `localhost:631` means the container itself.

### Frontend variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `OLS_API_URL` | `http://backend:8000` in Compose | Backend URL the frontend server forwards `/v1` to |
| `OLS_PORT` | `5173` | Port the frontend server listens on inside the container; use `OLS_FRONTEND_PORT` for the host port |

The images set the entrypoint settings `OLS_SERVICE`, `OLS_MODE` and `OLS_PORT`.
Change them only for custom images.

## Storage

### Where data lives

OpenLabelServer keeps its catalogs, assets, jobs, outputs, tokens, API keys,
idempotency records and discovered printers in one SQLite database named by
`OPENLABEL_DATABASE`. The base Compose file sets neither the variable nor a data
volume for the backend, so the default is the process-local `:memory:`
database: data disappears when the backend container stops.

To keep data, set `OPENLABEL_DATABASE` to a path inside a mounted directory.
The local override example uses `/data/catalog.sqlite` and mounts host directory
`database/` at `/data`; the host file is `database/catalog.sqlite` from the
repository root, and `database/` is gitignored. The mount is writable, so it
also works with the production override's read-only root filesystem.

The named volumes declared by the base Compose file belong to the placeholder
services:

| Volume | Mounted at | Service |
|--------|------------|---------|
| `openlabelserver-output` | `/var/lib/openlabelserver/output` | `renderer` |
| `openlabelserver-cups-spool` | `/var/spool/cups` | `printing` |

`docker compose down` keeps named volumes; `docker compose down -v` deletes
them. Back up the database before removing volumes or changing the stack.

### Backup and restore

`scripts/database.py` provides backup, restore, migration and retention
commands. The full rules are in
[Database migrations, backup and retention](development/database.md). Run the
commands from a checkout with the backend dependencies installed:

```bash
python3 -m pip install -r backend/requirements.txt
```

With the database at `database/catalog.sqlite` on the host, back up a running
database with SQLite's online backup API:

```bash
mkdir -p database/backups
python3 scripts/database.py backup database/catalog.sqlite database/backups/catalog-2026-12-19.sqlite
```

Restore replaces the database file. Stop the backend first, restore, then start
it again:

```bash
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.prod.yml \
  -f docker/docker-compose.override.yml \
  stop backend
python3 scripts/database.py restore database/backups/catalog-2026-12-19.sqlite database/catalog.sqlite --force
docker compose \
  -f docker/docker-compose.yml \
  -f docker/docker-compose.prod.yml \
  -f docker/docker-compose.override.yml \
  start backend
```

A backup is integrity-checked before it replaces the target, and a backup whose
schema version is newer than the build supports is refused. Back up before a
schema upgrade.

### Migrations and retention

The backend migrates an older database when it opens it. To migrate a file
without starting the API, stop the backend and run:

```bash
python3 scripts/database.py migrate database/catalog.sqlite
```

`prune` removes finished jobs and their outputs older than the job window,
unreferenced assets older than the asset window, and expired tokens and
idempotency records. Run a dry run first:

```bash
python3 scripts/database.py prune database/catalog.sqlite --job-days 30 --asset-days 30 --dry-run
python3 scripts/database.py prune database/catalog.sqlite --job-days 30 --asset-days 30
```

Schedule `prune` as needed, for example from a daily cron job or systemd timer.
See [development/database.md](development/database.md) for the retention rules
and defaults.

## Related documentation

- [docker/README.md](../docker/README.md) — images, Compose quick start and releases
- [backend/README.md](../backend/README.md#configuration) — backend configuration, logging and metrics
- [docs/development/database.md](development/database.md) — migrations, backup, restore and retention
- [docs/development/api-versioning.md](development/api-versioning.md) — API versioning and deprecation policy
- [docs/development/setup.md](development/setup.md) — local development environment and checks
- [specs/](../specs/) — published specifications and OpenAPI contract
