# Frontend

Vue 3 web interface for OpenLabelServer.

## Responsibilities

- Label editor and live preview
- Asset, stock, and printer management
- Calibration wizard
- Print job management

The UI must not contain printer-specific rendering logic. All layout is defined through RenderSpec.

## Status

Wave 6 (Frontend) per [MILESTONES.md](../MILESTONES.md). The application shell
is in place: Vite, Vue 3, Vue Router and the header navigation. The jobs screen
lists render jobs, submits one and links a completed job's output. The editor,
preview, library and printers screens are placeholders.

## Development

```bash
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173
npm test         # shell, route, API client and jobs screen tests
npm run build    # dist/
```

## API access

The browser calls the REST API under `/v1` (API Spec §2.2). The Vite dev server
forwards that prefix to the backend named by `VITE_API_URL`, which defaults to
`http://127.0.0.1:8000` and is what `docker/docker-compose.dev.yml` sets for the
containerized stack. The app and the API then share one origin, so the browser's
cross-origin rule does not apply and no backend change is needed.

`src/api/client.js` is the only module that speaks to the API:

```js
import { request } from "../api/client.js";

const page = await request("/render-jobs", { query: { page: 1 } });
await request("/render-jobs", { method: "POST", body: submission });
```

A rejected request throws `ApiProblem`, built from the RFC 9457 problem document
API Spec §5.1 requires. It carries `status`, `type`, `title`, `detail`, `instance`
and the §5.3 `errors` entries, each with a `field` and a `message`. Show `detail`
and those messages; do not replace them with a generic failure.

## Render jobs

`src/views/JobsView.vue` is the jobs screen. It reads `GET /v1/render-jobs` and
tables each job's id, status, output format and creation time. The form submits
`POST /v1/render-jobs` with the template id and output format it names, then
reads the list again, so the row on screen is the one the server stored. A
rejected request shows the problem document's `detail` and its `errors`.

A completed job links to `/v1/render-jobs/{job_id}/output`, the operation API
Spec §8.7 publishes, or to the `output_url` the job gave when it published one.
The link is built by `url()` in `src/api/client.js`, so the download is the file
the server rendered and not a second render, and the file name is the job id and
its format's usual extension. The link needs the dev proxy above, like every
other API call. The backend's job resource publishes no `output_url` today — the
contract makes the field optional — so the screen falls back to the operation.

## Ownership

Owned by the **Frontend** subsystem. See [AGENTS.md](../AGENTS.md).
