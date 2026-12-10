import { defineConfig, devices } from "@playwright/test";

// The addresses the smoke test uses. They are not the dev server's, so a running
// `npm run dev` neither answers for the bundle nor hides a broken build.
const API = "http://127.0.0.1:8100";
const APP = "http://127.0.0.1:4173";

// The Python that runs `stub_backend.py` and `scripts/frontend_server.py`.
// `OLS_PYTHON` names another one, for a machine where `python3` is not the
// interpreter that can import nothing but the standard library it already has.
const PYTHON = process.env.OLS_PYTHON ?? "python3";

export default defineConfig({
  testDir: "./tests/browser",
  // The unit tests are `*.test.js` and belong to Vitest; only this suffix is a
  // browser test, so neither runner picks up the other's files.
  testMatch: "*.spec.js",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: APP,
    headless: true,
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: `${PYTHON} tests/browser/stub_backend.py --port 8100`,
      url: `${API}/v1/health`,
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      // The server the `app` image runs: `dist/` with `/v1` forwarded, so the
      // browser calls the stub API on one origin exactly as it does in a deploy.
      command: `${PYTHON} ../scripts/frontend_server.py --root dist --listen 127.0.0.1:4173 --api ${API}`,
      url: `${APP}/health`,
      reuseExistingServer: false,
      timeout: 30_000,
    },
  ],
});
