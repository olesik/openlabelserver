# OpenLabelServer Slim Household App: Agent Rules

This folder is a small, self-contained household label printer. Keep it small.
These rules override general project conventions.

## Hard Rules

1. Do NOT reintroduce `RenderSpec`, `StockSpec`, or any JSON/YAML label or stock specification.
2. Do NOT add frontend build tools: no Vue, React, Node, npm, bundlers, or transpilers. The UI is one vanilla HTML/CSS/JS page: `app/templates/index.html`.
3. Do NOT add a database, ORM, migrations, or persistent storage.
4. Do NOT split this into multiple services, job queues, workers, or background tasks. It is one FastAPI process.
5. Do NOT add authentication, users, sessions, or API keys.
6. Do NOT add dependencies beyond `requirements.txt` (fastapi, uvicorn[standard], jinja2, weasyprint, python-multipart, qrcode[pil], python-barcode) without a clear need.
7. Do NOT add `pyproject.toml`, packaging metadata, or extra config files.
8. Keep all Python in this folder under 250 lines total.
9. Keep presets in `PRESETS` in `app/main.py`. Keep print styles in `app/templates/label.html` with physical units (`in`/`mm`) and `@page { margin: 0; }`.
10. Keep the routes small: `GET /`, `POST /preview`, `POST /print`. Print only with `lp -d "$PRINTER_NAME"` through `subprocess.run`.

## Layout

```text
openlabelserver/
├── AGENTS.md
├── README.md
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── app/
    ├── __init__.py
    ├── main.py
    ├── templates/
    │   ├── index.html
    │   └── label.html
    └── static/
        └── .gitkeep
```

## Check Before You Finish

- `python -m compileall openlabelserver/app`
- `wc -l openlabelserver/app/*.py` stays under 250
- Start `uvicorn app.main:app` inside `openlabelserver` and open `http://localhost:8000`
