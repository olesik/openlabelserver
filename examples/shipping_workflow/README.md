# Shipping Label Workflow

This example combines the three domain specifications and the REST API in one
workflow. It stores a 4x6 shipping roll, a shipping label template and a printer
calibration profile. It then renders the label to PDF and submits a print job to
a discovered printer.

The published specifications define the document formats and behavior:
[StockSpec](../../specs/stockspec/specification.md),
[RenderSpec](../../specs/renderspec/specification.md),
[CalibrationSpec](../../specs/calibrationspec/specification.md) and the
[REST API](../../specs/api/specification.md).

## Files

| File | Document | Purpose |
|------|----------|---------|
| [stock.yaml](stock.yaml) | StockSpec | 4x6 shipping roll, one label per page |
| [template.json](template.json) | RenderSpec | Label text and Code 128 tracking barcode with data bindings |
| [calibration.yaml](calibration.yaml) | CalibrationSpec | Offset correction for printer `warehouse-zebra` on stock `shipping_4x6` |
| [render_job.json](render_job.json) | API request | `RenderJobCreateRequest` for the label as a PDF |
| [print_job.json](print_job.json) | API request | `PrintJobCreateRequest` for the same label with a calibration profile |

The same identifiers connect the files:

- `shipping_4x6` is the StockSpec `metadata.id` and the job `stock_id`.
- `shipping_label` is the RenderSpec `id` and the job `template_id`.
- `warehouse_zebra_shipping` is the CalibrationSpec `metadata.id` and the print
  job `calibration_id`.
- `warehouse-zebra` is the CalibrationSpec `printer.identifier`, the print job
  `printer_id` and the CUPS queue identifier that discovery reports.

## Prerequisites

Start the stack as described in the
[deployment guide](../../docs/deployment.md). This example uses the backend URL
directly:

```bash
API=http://127.0.0.1:8000/v1
```

Authentication is off when `OPENLABEL_AUTH` is not set. When authentication is
enabled, add a credential header to each request:

```bash
AUTH='Authorization: Bearer <access-token>'
# or: AUTH='X-API-Key: ols_<api-key>'
```

The print steps need a CUPS/IPP server reachable from the backend and a queue
whose identifier is `warehouse-zebra`. Set `CUPS_SERVER` for the backend as
described in the deployment guide. To use another queue, change
`printer.identifier` in `calibration.yaml` and `printer_id` in `print_job.json`
to the identifier `GET /v1/printers` reports.

## 1. Store the stock

The REST API accepts JSON request bodies. Convert the canonical YAML StockSpec
to JSON and post it to `/v1/stocks`:

```bash
python3 -c 'import json, sys, yaml; json.dump(yaml.safe_load(open(sys.argv[1])), sys.stdout)' \
  examples/shipping_workflow/stock.yaml \
  | curl -fsS -X POST "$API/stocks" \
      -H 'Content-Type: application/json' \
      --data-binary @-
```

The response is the stored `stock` resource with id `shipping_4x6`.

## 2. Store the template

`template.json` is already JSON. Post it to `/v1/templates`:

```bash
curl -fsS -X POST "$API/templates" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/template.json
```

The response is the stored `template` resource with id `shipping_label`. The
server validates the RenderSpec against the published schema before it stores
the document.

## 3. Store the calibration profile

Convert `calibration.yaml` to JSON and post it to `/v1/calibrations`:

```bash
python3 -c 'import json, sys, yaml; json.dump(yaml.safe_load(open(sys.argv[1])), sys.stdout)' \
  examples/shipping_workflow/calibration.yaml \
  | curl -fsS -X POST "$API/calibrations" \
      -H 'Content-Type: application/json' \
      --data-binary @-
```

The response is the stored `calibration` resource with id
`warehouse_zebra_shipping`. The profile is `enabled` and targets stock
`shipping_4x6` for printer `warehouse-zebra`.

## 4. Render and download the label

Submit the render job:

```bash
curl -fsS -X POST "$API/render-jobs" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/render_job.json
```

The answer is `202 Accepted` with a job id prefixed `rnd_`. Read the job until
`status` is `completed`, then download its output:

```bash
JOB=rnd_<job-id>
curl -fsS "$API/render-jobs/$JOB"
curl -fsS "$API/render-jobs/$JOB/output" -o shipping-label.pdf
```

A failed job carries an `error` object on the job resource. A pending job can be
cancelled with `DELETE /v1/render-jobs/$JOB`.

## 5. Discover printers

Ask the configured CUPS server for its queues:

```bash
curl -fsS -X POST "$API/printers/discover"
curl -fsS "$API/printers"
```

`POST /v1/printers/discover` reconciles the queues into the printer catalog and
returns the number found, the printers added and the identifiers removed. Find
the queue id in `GET /v1/printers`. It must match `warehouse-zebra` for the
stored calibration profile to apply. Read a queue's capabilities with
`GET /v1/printers/{printer_id}/capabilities`.

## 6. Submit the print job

Submit the print job:

```bash
curl -fsS -X POST "$API/print-jobs" \
  -H 'Content-Type: application/json' \
  --data-binary @examples/shipping_workflow/print_job.json
```

The answer is `202 Accepted` with a job id prefixed `prt_`. Read the job with
`GET /v1/print-jobs/{job_id}`. Its status moves through `queued`, `rendering`
and `printing` to `completed`, `failed` or `cancelled`. The job renders the
label, applies the calibration transform after layout and before emission, and
submits the result to the printer with IPP `Print-Job`. A job that is still
pending can be cancelled with `DELETE /v1/print-jobs/{job_id}`.

If `calibration_id` is omitted, the server selects an enabled profile by the
CalibrationSpec Section 8 rules. When several profiles match at the same
precedence level, the server answers `422` with error code
`ambiguous-calibration-profile` and lists the tied profile ids in
`context.profiles`. Supply `calibration_id` to select one profile explicitly.

## Validate the example files

From the repository root, run the schema and example checks:

```bash
python3 scripts/validate_schemas.py
python3 scripts/validate_examples.py
```

`scripts/validate_schemas.py` validates `stock.yaml`, `template.json` and
`calibration.yaml` against the published StockSpec, RenderSpec and
CalibrationSpec schemas. `scripts/validate_examples.py` validates
`render_job.json` against `RenderJobCreateRequest` and `print_job.json` against
`PrintJobCreateRequest` in [openapi.yaml](../../specs/api/openapi.yaml).
