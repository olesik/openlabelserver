# User Guide

How to use the OpenLabelServer web interface and REST API for one label
workflow: store a stock and a template, upload an asset, render and download a
job, discover printers, calibrate a printer and submit a print job. The
published specifications in [specs/](../specs/) define behavior; if this guide
and a specification disagree, the specification wins.

Installation, Docker Compose setup, environment variables, storage and backup
are in the [deployment and configuration guide](deployment.md).

## Start the stack

Start the application stack from the repository root:

```bash
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml ps
```

Open the web interface at `http://127.0.0.1:5173/`. The frontend forwards `/v1`
to the backend, so the browser and the API share one origin. The backend also
serves the API directly at `http://127.0.0.1:8000/v1`. The health endpoints are
`GET /v1/health` on the backend and `/health` on the frontend.

Authentication is off when `OPENLABEL_AUTH` is not set. The backend then acts
as the single implicit administrator of API §4.1. Set `OPENLABEL_AUTH` in a
local Compose override to enable Bearer tokens and API keys. See the
[deployment guide](deployment.md#authentication).

## Browser screens

The header links nine screens. A render job also has its own page.

| Screen | Path | What you can do |
|--------|------|-----------------|
| Editor | `/editor` | Open a stored template, start a blank template, edit the document, objects, layers, page and stock on a canvas, use the sheet view, undo and redo, restore a draft, validate and save, and render a preview or live preview |
| Preview | `/preview` | Submit a render job for a stored template and show the PDF or a PostScript download |
| Library | `/library` | List stored templates, open one in the editor, export one as JSON and import a RenderSpec JSON file |
| Assets | `/assets` | List and filter stored assets, upload a file, download an asset and delete an asset behind a question |
| Stocks | `/stocks` | List and filter stored stocks, store a stock, change its name and description, replace its document, delete it and open it in the editor |
| Printers | `/printers` | List discovered printer queues, refresh discovery with **Discover printers** and read a queue's capabilities |
| Calibration | `/calibrations` | List and filter calibration profiles, store or replace a profile with the four-step wizard, change its metadata and enabled flag and delete it |
| Jobs | `/jobs` | List and filter render jobs, submit a render job, cancel a pending job and open a job's page |
| Render job page | `/jobs/{job_id}` | Read a render job's fields, failure and output digest, download its output and cancel a pending job |
| Print jobs | `/print-jobs` | List and filter print jobs, submit a print job, open a Details panel and cancel a pending job |

The Jobs screen, the render job page and an open print job Details panel read a
pending job again each second until it finishes. A screen that shows a server
problem keeps the problem's detail on screen.

### Store a stock

Use **Stocks** to store a stock. The form takes the sections StockSpec §4
requires — `metadata.id` and `metadata.name`, page, label, grid, margins and
pitch — and the optional fields the schema publishes, including the
manufacturer, part number, tags, page format, label shape, corner radius, outer
margins and printable area. The form checks the StockSpec §6 geometry rules
before it sends anything, and the server checks them again.

Each stock row has **Change**, **Replace** and **Delete** actions. **Change**
edits the name and description. **Replace** sends the whole StockSpec document
and keeps the stock's identity and timestamps. Delete asks for confirmation.

A stock row also links to the editor. In the editor's page and stock form, press
**Read the stored stocks** and choose a stock from **Stored stock** to translate
its page and grid into the template document through API §9.2.1.

### Store a template

Use **Library** to list stored templates, open one in the editor, export a
template as JSON or import a JSON RenderSpec document. The import sends the
document to `POST /v1/templates`; the server validates it and stores it under
its own `id`.

In the **Editor** screen you can edit a template and press **Validate** to check
it without saving or **Save** to replace the stored document. **Create** stores
a copy under a new id. **Start a blank template** stores a new empty 100 × 60 mm
page through `POST /v1/templates`. The editor keeps a draft of unsaved changes
in the browser and offers to restore it when you open the template again.

### Upload an asset

Use **Assets** to store an image or a font. Choose a file, optionally enter a
name and a content type, and press Upload. The allowed types are `image/png`,
`image/jpeg`, `image/svg+xml`, `font/ttf`, `font/otf` and
`application/octet-stream`. Each row shows the asset's id, content type, size
and SHA-256 digest, links Download and offers Delete behind a question.

The editor's **Assets** section can also upload a file and register it in the
document's `assets` registry. An `image` object then names that asset by its
registry id. From the Assets screen, copy the returned `ast_` id or content URL
into the RenderSpec `assets` registry. When a template is stored, the server
writes a reference to a stored asset as the API content URI it serves.

### Render and download a job

Use **Jobs** to submit a render job with a stored template id and an output
format (`pdf` or `postscript`). Each job id links to its own page at
`/jobs/{job_id}`. A completed job links **Download** to the rendered file. A
job that is still `queued` or `processing` has a Cancel button. A failed job
shows the error the server recorded.

Use **Preview** to submit a render job for a stored template and read it to the
end. The screen shows the PDF in the page or offers the PostScript file as a
download. The editor's **Preview** button renders the document on screen as a
render job without storing it; **Live preview** renders it again after you
pause typing.

### Discover printers

Use **Printers** to list the discovered CUPS queues. Press **Discover printers**
to send `POST /v1/printers/discover`; the screen reports the queues found, the
printers added and the identifiers removed. A row's **Capabilities** button
shows the media sizes, resolutions, color support and two-sided support the
queue reports.

The backend asks the CUPS/IPP server named by `CUPS_SERVER` for its queues. The
Compose stack includes no CUPS server, so set `CUPS_SERVER` to a server the
backend container can reach before discovery.

### Calibrate a printer

Use **Calibration** to list stored calibration profiles and filter them by
printer identifier. Press **Start the calibration wizard** to store a profile
in four steps:

1. **Printer and target** — choose a stored printer and optional stock, or type
   the printer identifier, make, model, connection and target.
2. **Correction transform** — enter the scope, offset in millimetres, a uniform
   scale or separate X and Y scales, rotation angle and optional origin.
3. **Profile details** — enter the profile id, name, description, tags,
   `calibrated_by`, `calibration_method` and whether the profile is enabled.
4. **Review** — check the whole CalibrationSpec document. The wizard warns when
   a value is outside the CalibrationSpec §9.6 recommended ranges without
   blocking the store.

**Store profile** sends `POST /v1/calibrations`. A row's **Replace** action
opens the same wizard prefilled and sends `PUT /v1/calibrations/{id}`. **Change**
edits only the name, description and enabled flag; **Delete** asks for
confirmation.

### Submit a print job

Use **Print jobs** to submit a print job. The form requires `template_id` and
`printer_id`; `stock_id` and `calibration_id` are optional and `copies` is at
least 1. Leave `calibration_id` empty to let the server select an enabled
profile, or name a profile to use it exclusively.

Each row has **Details**, which shows the job's status, progress, references,
copies, timestamps and failure, and a Cancel button while the job is `queued`,
`rendering` or `printing`. A refused submission shows the server's problem,
including `ambiguous-calibration-profile` and its tied profile ids.

## REST API basics

The REST API is published in the [API specification](../specs/api/specification.md)
with the machine-readable contract [openapi.yaml](../specs/api/openapi.yaml).
Every path starts with `/v1`. Request and response bodies are JSON unless the
operation states otherwise; errors use RFC 9457 Problem Details with media type
`application/problem+json`.

Collections return the API §6.2 envelope with `object: "list"`, a `data` array
and a `pagination` object. Use `page` and `page_size` to page through a
collection. Responses carry the `X-API-Version` header.

The examples below use the backend URL directly and assume authentication is
off:

```bash
API=http://127.0.0.1:8000/v1
```

When authentication is enabled, send a Bearer token or an API key on each
request:

```bash
AUTH='Authorization: Bearer <access-token>'
# or: AUTH='X-API-Key: ols_<api-key>'
```

Obtain an access token with the password grant using the published request
example:

```bash
curl -fsS -X POST "$API/auth/token" \
  -H 'Content-Type: application/json' \
  --data-binary @specs/api/examples/token_request.json
```

The roles are `admin`, `operator` and `viewer`; every role reads and only
`admin` writes (API §4.6). Add the `AUTH` header to the commands below when
authentication is enabled.

## Store a stock

The canonical StockSpec serialization is YAML, and the API accepts the
equivalent JSON. This 4x6 shipping roll is the stock used by the
[shipping workflow example](../examples/shipping_workflow/README.md):

```yaml
stockspec: "1.0"
metadata:
  id: "shipping_4x6"
  name: "Standard 4x6 Shipping Label"
  description: "Standard 4x6 inch label definition for thermal roll printers."
  manufacturer: "Generic"
  part_number: "SH-4X6"
  tags:
    - shipping
    - thermal
    - roll
  created_at: "2026-12-23T10:00:00Z"
  updated_at: "2026-12-23T10:00:00Z"

page:
  width: 101.6
  height: 152.4
  format: "roll"

label:
  width: 101.6
  height: 152.4
  shape: "rectangle"

grid:
  rows: 1
  columns: 1

margins:
  top: 0.0
  left: 0.0
  bottom: 0.0
  right: 0.0

pitch:
  horizontal: 101.6
  vertical: 152.4

printable_area:
  top: 3.175
  left: 3.175
  bottom: 3.175
  right: 3.175
```

Convert the YAML document to JSON and store it with `POST /v1/stocks`:

```bash
python3 -c 'import json, sys, yaml; json.dump(yaml.safe_load(open(sys.argv[1])), sys.stdout)' \
  examples/shipping_workflow/stock.yaml \
  | curl -fsS -X POST "$API/stocks" \
      -H 'Content-Type: application/json' \
      --data-binary @-
```

The server validates the document against the StockSpec schema and the §6
geometry rules. The resource id is `metadata.id`; a create with an id already in
the catalog answers `409 Conflict`, and an invalid document answers `422` with
field errors and stores nothing. Use `GET /v1/stocks`, `GET /v1/stocks/{id}`,
`PUT /v1/stocks/{id}`, `PATCH /v1/stocks/{id}` and `DELETE /v1/stocks/{id}` to
manage stored stocks.

## Store a template

A template is a RenderSpec document. This label has text, variable data and a
Code 128 tracking barcode:

```json
{
  "renderspec": "1.0",
  "id": "shipping_label",
  "name": "Shipping Label",
  "description": "4x6 shipping label with recipient text and a Code 128 tracking barcode.",
  "page": {
    "width": 101.6,
    "height": 152.4
  },
  "layers": [
    {
      "id": "content",
      "name": "Content",
      "objects": [
        {
          "id": "ship_to",
          "type": "text",
          "x": 6.0,
          "y": 8.0,
          "content": "SHIP TO",
          "font_family": "Helvetica",
          "font_size": 10.0,
          "font_weight": "bold",
          "color": "#000000"
        },
        {
          "id": "recipient",
          "type": "text",
          "x": 6.0,
          "y": 16.0,
          "content": "{{recipient}}",
          "font_family": "Helvetica",
          "font_size": 16.0,
          "font_weight": "bold",
          "color": "#000000"
        },
        {
          "id": "address",
          "type": "text",
          "x": 6.0,
          "y": 28.0,
          "content": "{{address}}",
          "font_family": "Helvetica",
          "font_size": 12.0,
          "color": "#000000"
        },
        {
          "id": "tracking_barcode",
          "type": "barcode",
          "x": 6.0,
          "y": 64.0,
          "content": "{{tracking}}",
          "symbology": "code128",
          "width": 89.6,
          "height": 24.0,
          "draw_text": true,
          "color": "#000000",
          "background_color": "#ffffff"
        },
        {
          "id": "tracking_text",
          "type": "text",
          "x": 6.0,
          "y": 100.0,
          "content": "Tracking: {{tracking}}",
          "font_family": "Helvetica",
          "font_size": 10.0,
          "color": "#000000"
        }
      ]
    }
  ],
  "data": [
    {
      "recipient": "Jane Doe",
      "address": "123 Main St, Springfield, IL 62701",
      "tracking": "1Z999AA10123456784"
    }
  ],
  "output": {
    "format": "pdf",
    "color_space": "grayscale",
    "resolution_dpi": 300
  }
}
```

Store it with `POST /v1/templates`:

```bash
curl -fsS -X POST "$API/templates" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/template.json
```

The template id equals `document.id`; a duplicate id is a `409 Conflict` and a
document that fails the RenderSpec schema is a `422` with field errors. Check a
document without storing it with `POST /v1/templates/{template_id}/validate`.
Use `GET /v1/templates`, `GET /v1/templates/{id}`, `PUT /v1/templates/{id}`,
`PATCH /v1/templates/{id}` and `DELETE /v1/templates/{id}` to manage stored
templates.

## Upload an asset

Upload a file with `multipart/form-data`. The `file` field is required; `name`
and `content_type` are optional:

```bash
curl -fsS -X POST "$API/assets" \
  -F 'file=@logo.png;type=image/png' \
  -F 'name=Company logo' \
  -F 'content_type=image/png'
```

The answer is `201 Created` with an `asset` resource. The server generates the
id: an opaque string that starts with `ast_`. The resource carries `name`,
`content_type`, `size_bytes`, `sha256` and, when read back, the content URL
`url`. Download the bytes with `GET /v1/assets/{asset_id}/content`. List assets
with `GET /v1/assets` and filter by media type with `content_type`. Retrieve
metadata with `GET /v1/assets/{asset_id}` and delete with
`DELETE /v1/assets/{asset_id}`.

Reference an uploaded asset in a RenderSpec `assets` entry by its `ast_` id or
by its content URL in `source`. When the template is stored, the server writes
the reference as the API content URI this host serves (API §9.5). An external
HTTPS URL or a base64 data URI is stored as sent. Use `Idempotency-Key` on an
upload to make a repeated request replay the first answer instead of storing a
second asset.

## Render and download a job

Submit a render job for the stored template and stock with the published
request example:

```json
{
  "template_id": "shipping_label",
  "stock_id": "shipping_4x6",
  "data": [
    {
      "recipient": "Jane Doe",
      "address": "123 Main St, Springfield, IL 62701",
      "tracking": "1Z999AA10123456784"
    }
  ],
  "output": {
    "format": "pdf",
    "dpi": 300
  }
}
```

```bash
curl -fsS -X POST "$API/render-jobs" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/render_job.json
```

Send exactly one of `template_id` or an inline RenderSpec `document`. When
`stock_id` is present, the server loads the stock, translates it into the
RenderSpec page and stock fields (API §9.2.1) and replaces the template's page
and inline stock. The answer is `202 Accepted` with a job whose id starts with
`rnd_`.

Read the job until its status is `completed`:

```bash
JOB=rnd_<job-id>
curl -fsS "$API/render-jobs/$JOB"
curl -fsS "$API/render-jobs/$JOB/output" -o shipping-label.pdf
```

The status values are `queued`, `processing`, `completed`, `failed` and
`cancelled`. The output operation serves the rendered file under the media type
of the accepted format: `application/pdf` or `application/postscript`. A failed
job carries an `error` object on the job resource. Cancel a `queued` or
`processing` job with `DELETE /v1/render-jobs/{job_id}`; a finished job answers
`409 Conflict`. Use `GET /v1/render-jobs` to list jobs and filter them by
`status`. A repeated `Idempotency-Key` replays the same job.

## Discover printers

Printer discovery asks the CUPS server named by `CUPS_SERVER` for its queues
and records them:

```bash
curl -fsS -X POST "$API/printers/discover"
curl -fsS "$API/printers"
```

`POST /v1/printers/discover` answers a discovery result with the number of
queues found (`discovered`), the printers added, and the identifiers removed.
`GET /v1/printers` lists the discovered printers; each printer's `id` is its
queue identifier. Read one printer with `GET /v1/printers/{printer_id}` and its
capabilities with `GET /v1/printers/{printer_id}/capabilities`.

The print job's `printer_id` must match a discovered printer. The
CalibrationSpec `printer.identifier` of the profile that applies to the job
must match the same identifier.

## Calibrate a printer

A calibration profile is a CalibrationSpec document. This profile corrects a
small offset for printer `warehouse-zebra` on stock `shipping_4x6`:

```yaml
calibrationspec: "1.0"
metadata:
  id: "warehouse_zebra_shipping"
  name: "Warehouse Zebra — 4x6 Shipping Correction"
  description: "Compensates a small feed offset on the 4x6 shipping roll."
  tags:
    - shipping
    - thermal
    - roll
  created_at: "2026-12-23T10:00:00Z"
  updated_at: "2026-12-23T10:00:00Z"
  calibrated_by: "warehouse-admin"
  calibration_method: "measured"

printer:
  identifier: "warehouse-zebra"
  make: "Zebra"
  model: "ZT410"
  connection: "network"

target:
  stock_id: "shipping_4x6"
  page_format: "roll"
  media_type: "thermal-direct"

transform:
  offset:
    x: -0.8
    y: -1.2
  scale:
    uniform: 1.0
  rotation:
    angle: 0.0

scope: "page"
enabled: true
```

Convert it to JSON and store it with `POST /v1/calibrations`:

```bash
python3 -c 'import json, sys, yaml; json.dump(yaml.safe_load(open(sys.argv[1])), sys.stdout)' \
  examples/shipping_workflow/calibration.yaml \
  | curl -fsS -X POST "$API/calibrations" \
      -H 'Content-Type: application/json' \
      --data-binary @-
```

The resource id is `metadata.id`. Change a profile's name, description or
`enabled` flag with `PATCH /v1/calibrations/{calibration_id}`, replace its
whole document with `PUT /v1/calibrations/{calibration_id}`, and delete it with
`DELETE /v1/calibrations/{calibration_id}`. List profiles with
`GET /v1/calibrations`; filter them with `printer_id`.

When a print job omits `calibration_id`, the server selects an enabled profile
using the CalibrationSpec §8 precedence rules: a profile matching the job's
stock, then a profile matching the page format, then a printer-only profile.
When several profiles match at the same precedence level and timestamps cannot
order them, the server rejects the job with `422` and error code
`ambiguous-calibration-profile`; `context.profiles` lists the tied profile ids.
Supply `calibration_id` on the job to select one profile exclusively.

## Submit a print job

Submit a print job for the stored template, stock, printer and calibration
profile:

```json
{
  "template_id": "shipping_label",
  "stock_id": "shipping_4x6",
  "printer_id": "warehouse-zebra",
  "calibration_id": "warehouse_zebra_shipping",
  "copies": 1,
  "data": [
    {
      "recipient": "Jane Doe",
      "address": "123 Main St, Springfield, IL 62701",
      "tracking": "1Z999AA10123456784"
    }
  ]
}
```

```bash
curl -fsS -X POST "$API/print-jobs" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/print_job.json
```

The answer is `202 Accepted` with a job whose id starts with `prt_`. Read it
with `GET /v1/print-jobs/{job_id}`:

```bash
PRINT_JOB=prt_<job-id>
curl -fsS "$API/print-jobs/$PRINT_JOB"
```

The status values are `queued`, `rendering`, `printing`, `completed`, `failed`
and `cancelled`. The job renders the label, applies the selected calibration
transform after layout and before emission, and submits the result to the
printer over IPP. A failed job carries an `error` object. Cancel a job that has
not finished with `DELETE /v1/print-jobs/{job_id}`; the operation cancels a job
the scheduler holds and answers `409 Conflict` for a job that already finished.

A `printer_id` that matches no discovered printer is a `422` with code
`printer-not-found`; a `stock_id` that matches no stored stock is a `422` with
code `stock-not-found`. Use `GET /v1/print-jobs` to list jobs and filter them
by `status`.

## Related documentation

- [Deployment and configuration guide](deployment.md)
- [Shipping label workflow example](../examples/shipping_workflow/README.md)
- [API specification](../specs/api/specification.md)
- [Frontend README](../frontend/README.md)
- [Backend README](../backend/README.md)
- [Database migrations, backup and retention](development/database.md)
- [API versioning and deprecation policy](development/api-versioning.md)
