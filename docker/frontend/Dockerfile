# Build context: repository root (..)
# `stub` (default) answers /health until the application image is asked for.
# `app` builds the Vue bundle and serves it, forwarding /v1 to OLS_API_URL.
ARG BUILD_TARGET=stub

FROM node:22-bookworm-slim AS base

LABEL org.opencontainers.image.title="OpenLabelServer Frontend"
LABEL org.opencontainers.image.description="Vue 3 web interface for OpenLabelServer"

ENV OLS_SERVICE=frontend \
    OLS_PORT=5173

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl python3 \
    && rm -rf /var/lib/apt/lists/*

COPY scripts/entrypoints/frontend.sh /entrypoint.sh
COPY scripts/stubs/stub_http.py /app/scripts/stubs/stub_http.py

RUN chmod +x /entrypoint.sh

EXPOSE 5173

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${OLS_PORT}/health" || exit 1

FROM base AS stub
ENTRYPOINT ["/entrypoint.sh"]

FROM node:22-bookworm-slim AS build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# The bundle is served by scripts/frontend_server.py: /health for the healthcheck,
# dist/ for a page, index.html for a router path, and /v1 forwarded to the backend,
# so the browser and the API share one origin as they do behind the dev server.
FROM python:3.12-slim-bookworm AS app

LABEL org.opencontainers.image.title="OpenLabelServer Frontend"
LABEL org.opencontainers.image.description="Vue 3 web interface for OpenLabelServer"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OLS_SERVICE=frontend \
    OLS_MODE=app \
    OLS_PORT=5173 \
    OLS_API_URL=http://backend:8000

WORKDIR /app

COPY --from=build /app/frontend/dist /app/frontend/dist
COPY scripts/frontend_server.py /app/scripts/frontend_server.py

EXPOSE 5173

# The stub's healthcheck uses curl, which this image does not carry.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('OLS_PORT', '5173'), timeout=3)" || exit 1

CMD ["sh", "-c", "exec python3 /app/scripts/frontend_server.py --root /app/frontend/dist --listen 0.0.0.0:${OLS_PORT} --api ${OLS_API_URL}"]

# The final stage is chosen by the BUILD_TARGET build arg (see docker/docker-compose.yml),
# so this FROM names a build stage rather than an untagged image.
# hadolint ignore=DL3006
FROM ${BUILD_TARGET} AS final
