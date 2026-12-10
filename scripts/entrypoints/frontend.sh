#!/usr/bin/env bash
# Entrypoint of the frontend stub stage. The `app` stage starts
# scripts/frontend_server.py itself, because it carries the bundle and no npm.
set -euo pipefail

SERVICE="${OLS_SERVICE:-frontend}"
PORT="${OLS_PORT:-5173}"

echo "OpenLabelServer ${SERVICE} running in stub mode (application code not present)."
exec python3 /app/scripts/stubs/stub_http.py --host 0.0.0.0 --port "${PORT}" --service "${SERVICE}"
