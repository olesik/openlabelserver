"""Slim household label server: one form, one PDF, straight to CUPS."""
import base64
import io
import os
import subprocess
import tempfile

import qrcode
from barcode import Code128
from barcode.writer import ImageWriter
from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from weasyprint import HTML

BASE = os.path.dirname(os.path.abspath(__file__))
app = FastAPI(title="OpenLabelServer")
templates = Jinja2Templates(directory=os.path.join(BASE, "templates"))

# Thermal roll presets and one US Letter sheet preset (Avery 5160: 3 x 10).
PRESETS = {
    "roll_4x2": {"name": "Thermal roll 4 x 2 in", "unit": "in", "w": 4, "h": 2, "font": 12},
    "roll_225x125": {"name": "Thermal roll 2.25 x 1.25 in", "unit": "in", "w": 2.25, "h": 1.25, "font": 9},
    "roll_62x29": {"name": "Thermal roll 62 x 29 mm", "unit": "mm", "w": 62, "h": 29, "font": 9},
    "avery_5160": {
        "name": "US Letter sheet, 3 x 10 (Avery 5160)", "unit": "in",
        "w": 2.625, "h": 1, "font": 9, "page_w": 8.5, "page_h": 11,
        "cols": 3, "rows": 10, "left": 0.1875, "top": 0.5, "pitch_x": 2.75, "pitch_y": 1,
    },
}


def barcode_uri(kind: str, value: str) -> tuple[str, str]:
    """Render an optional QR code or Code128 barcode. Return (data URI, error)."""
    value = value.strip()
    if kind not in ("qr", "code128") or not value:
        return "", ""
    if kind == "code128" and not value.isascii():
        return "", "Code128 needs ASCII characters. Use a QR code for other text."
    buf = io.BytesIO()
    try:
        if kind == "qr":
            qrcode.make(value).save(buf, format="PNG")
        else:
            Code128(value, writer=ImageWriter()).write(buf)
    except Exception:
        return "", "Could not create the barcode. Check the code value."
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), ""


def build_context(title, subtitle, date_batch, notes, code_type, code_value, preset_key, slots):
    preset = PRESETS.get(preset_key, PRESETS["roll_4x2"])
    labels = [{"left": 0, "top": 0}]
    if preset.get("cols"):
        wanted = sorted({n for n in slots if 1 <= n <= preset["cols"] * preset["rows"]})
        labels = [
            {"left": round(preset["left"] + ((n - 1) % preset["cols"]) * preset["pitch_x"], 4),
             "top": round(preset["top"] + ((n - 1) // preset["cols"]) * preset["pitch_y"], 4)}
            for n in wanted
        ]
    barcode, error = barcode_uri(code_type, code_value)
    # QR codes are square. Code128 gets up to 45% of the label width.
    img_h = round(preset["h"] * 0.72, 2)
    img_w = img_h if barcode and code_type == "qr" else round(preset["w"] * 0.45, 2)
    return {
        "title": title.strip(), "subtitle": subtitle.strip(),
        "date_batch": date_batch.strip(), "notes": notes.strip(),
        "preset": preset, "page_w": preset.get("page_w", preset["w"]),
        "page_h": preset.get("page_h", preset["h"]), "labels": labels,
        "barcode": barcode, "error": error,
        "barcode_h": img_h, "barcode_w": img_w,
    }


def render_pdf(ctx) -> bytes:
    html = templates.get_template("label.html").render(ctx)
    return HTML(string=html, base_url=BASE).write_pdf()


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"presets": PRESETS})


def label_context(
    title: str = Form(""), subtitle: str = Form(""), date_batch: str = Form(""),
    notes: str = Form(""), code_type: str = Form("none"), code_value: str = Form(""),
    preset: str = Form("roll_4x2"), slots: list[int] = Form([]),
) -> dict:
    return build_context(title, subtitle, date_batch, notes, code_type, code_value, preset, slots)


@app.post("/preview")
def preview(ctx: dict = Depends(label_context)):
    if ctx["error"]:
        return JSONResponse({"ok": False, "message": ctx["error"]}, status_code=400)
    return Response(render_pdf(ctx), media_type="application/pdf",
                    headers={"Content-Disposition": "inline; filename=label.pdf"})


@app.post("/print")
def print_label(ctx: dict = Depends(label_context)):
    printer = os.environ.get("PRINTER_NAME", "").strip()
    if not printer:
        return JSONResponse({"ok": False, "message": "PRINTER_NAME is not set."}, status_code=400)
    if ctx["error"]:
        return JSONResponse({"ok": False, "message": ctx["error"]}, status_code=400)
    if not ctx["labels"]:
        return JSONResponse({"ok": False, "message": "Select at least one slot."}, status_code=400)
    pdf = render_pdf(ctx)
    path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf)
            path = tmp.name
        result = subprocess.run(["lp", "-d", printer, path], capture_output=True, text=True)
        if result.returncode == 0:
            return {"ok": True, "message": result.stdout.strip() or f"Sent to {printer}."}
        message = result.stderr.strip() or result.stdout.strip() or "lp failed."
        return JSONResponse({"ok": False, "message": message}, status_code=500)
    except FileNotFoundError:
        return JSONResponse({"ok": False, "message": "'lp' was not found. Install cups-client."}, status_code=500)
    finally:
        if path:
            os.unlink(path)
