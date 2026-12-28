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

## Windows with Docker Desktop

The app container has `cups-client`, not a printer driver. `lp` sends the PDF to a CUPS server on your LAN. The Windows print spooler is not used, so you need a CUPS host (for example a Raspberry Pi, NAS, or Linux VM) on the same network.

1. On the CUPS host, add the printer in `http://localhost:631` or with `lpadmin`. Then share the queue. In the commands below, `labels` is the queue name. Replace it with the name you used when you added the printer:

   ```bash
   sudo lpadmin -p labels -o printer-is-shared=true -E
   sudo cupsctl --share-printers
   ```

2. Open TCP port 631 on the CUPS host firewall.
3. On Windows, set the CUPS host and the queue name, then start the app (PowerShell):

   ```powershell
   $env:CUPS_SERVER="192.168.1.50:631"
   $env:PRINTER_NAME="labels"
   docker compose up --build
   ```

- `CUPS_SERVER`: LAN address of the CUPS host, with port `631`. Do not leave it empty in Docker.
- `PRINTER_NAME`: the shared CUPS queue name from step 1.

If the host address or queue name is wrong, the Print button shows the `lp` error. To check the connection from the container:

```powershell
docker compose exec label-server lpstat -h $env:CUPS_SERVER -v
```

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
