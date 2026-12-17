"""Run the real backend with a temporary process-local database for the browser test.

The live browser test needs a real API that stores templates and jobs and renders
through the application's own render queue. Its data must not outlive the test
run, so this launcher clears `OPENLABEL_DATABASE` and `OPENLABEL_AUTH` and lets the
backend use its process-local SQLite database without sign-in. The stored
templates and jobs live only as long as this server process.

Run it from `frontend/`, as `frontend/playwright.config.js` does; the repository
root is then added to the import path for `backend.main:app`.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the real backend for the browser test.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8101)
    arguments = parser.parse_args()

    sys.path.insert(0, str(ROOT))
    # The test backend needs no sign-in and no state outside its own process.
    os.environ.pop("OPENLABEL_AUTH", None)
    os.environ.pop("OPENLABEL_DATABASE", None)
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host=arguments.host,
        port=arguments.port,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
