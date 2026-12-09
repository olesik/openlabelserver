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
is in place: Vite, Vue 3, Vue Router, the header navigation and one placeholder
screen each for the editor, preview, library, printers and jobs. No screen is
implemented yet.

## Development

```bash
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173
npm test         # shell, route and API client tests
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

## Ownership

Owned by the **Frontend** subsystem. See [AGENTS.md](../AGENTS.md).
