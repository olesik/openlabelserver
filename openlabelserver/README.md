# OpenLabelServer Slim Household App

A small FastAPI app for household labels. One form, one PDF, straight to a CUPS printer.
No database, no Node, no build step, no multi-service stack.

## Run with Docker Compose

```bash
cd openlabelserver
PRINTER_NAME=MyPrinter CUPS_SERVER=host.docker.internal:631 docker compose up --build
```

Open <http://localhost:8000>.

- `PRINTER_NAME`: CUPS queue name for `lp -d`.
- `CUPS_SERVER`: CUPS server address. With Compose, set it to your CUPS host: `host.docker.internal:631` for CUPS on the Docker host, or a host name such as `cups.lan:631`. The Compose file maps `host.docker.internal` to the host gateway.
- For a local `uvicorn` run, leave `CUPS_SERVER` empty to use the local CUPS.

## Run locally

Install system packages (Debian/Ubuntu):

```bash
sudo apt-get install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core cups-client
```

Then:

```bash
cd openlabelserver
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
PRINTER_NAME=MyPrinter uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000>.

## Use

- Fill Title, Subtitle, Date / Batch, and Notes.
- Pick a preset: thermal rolls (4 x 2 in, 2.25 x 1.25 in, 62 x 29 mm) or US Letter 3 x 10 (Avery 5160).
- For the sheet preset, tick the slots to print on a partly used sheet.
- Pick a QR code or Code128 barcode, or None, and set the code value. Code128 takes ASCII text; use QR for other text.
- The preview updates through `POST /preview`. **Print** sends the same PDF through `POST /print` with `lp -d "$PRINTER_NAME"`.
