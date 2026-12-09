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
npm test         # shell and route tests
npm run build    # dist/
```

## Ownership

Owned by the **Frontend** subsystem. See [AGENTS.md](../AGENTS.md).
