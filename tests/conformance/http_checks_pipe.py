"""Black-box checks for the print pipeline and physical output (`PL-*`, `PH-*`)."""

from __future__ import annotations

import measurement_cases
import yaml
from http_support import (
    CALIBRATION_COLLECTION,
    COLLECTION_PATH,
    JOB_COLLECTION,
    PRINT_JOB_COLLECTION,
    ROUND_STOCK,
    STOCK_COLLECTION,
    CheckFailure,
    RunnerBase,
    judge,
    pixel_at,
    rasterize_pdf,
)


class PipelineChecks(RunnerBase):
    """Checks for PL-102, PL-103 and PH-101..105."""

    def pl_102(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        template_response, template = self.create_template("pl102")
        stock_response, stock = self.create_stock("pl102-stock")
        suffix = "pl102-profile"
        profile_id = self.identifier(suffix)
        profile_response, _ = self.create_printer_profile(suffix, printer)
        try:
            paths = {
                "template": f"{COLLECTION_PATH}/{template['id']}",
                "stock": f"{STOCK_COLLECTION}/{stock['metadata']['id']}",
                "calibration": f"{CALIBRATION_COLLECTION}/{profile_id}",
            }
            before = {
                name: self.get(path).json().get("document")
                for name, path in paths.items()
            }
            accepted = self.submit_print_job(
                {
                    "template_id": template["id"],
                    "stock_id": stock["metadata"]["id"],
                    "printer_id": printer,
                    "calibration_id": profile_id,
                    "copies": 1,
                }
            )
            job_id = str(accepted.json().get("id", "prt_absent"))
            try:
                self.wait_job(PRINT_JOB_COLLECTION, job_id, timeout=min(self.timeout, 15.0))
                terminal = True
            except CheckFailure:
                terminal = False
            after = {
                name: self.get(path).json().get("document")
                for name, path in paths.items()
            }
            checks = {
                "the template and stock are stored": template_response.status == 201
                and stock_response.status == 201,
                "the calibration profile is stored": profile_response.status == 201,
                "the print job is accepted": accepted.status == 202,
                "the template document is unchanged": before["template"] == after["template"],
                "the stock document is unchanged": before["stock"] == after["stock"],
                "the calibration document is unchanged": before["calibration"]
                == after["calibration"],
            }
            return judge(
                checks,
                f"print job {job_id} was accepted and ended "
                f"{'terminal' if terminal else 'still running'}; all three stored documents "
                "stayed byte-equal to their pre-job content",
            )
        finally:
            self.remove_calibration(profile_id)

    def pl_103(self) -> tuple[bool, str]:
        stock = yaml.safe_load(ROUND_STOCK.read_text(encoding="utf-8"))
        stock_id = self.identifier("pl103-stock")
        stock["metadata"]["id"] = stock_id
        stock_response = self.post(STOCK_COLLECTION, json_body=stock)
        if stock_response.status == 201:
            self.track("stocks", stock_id)
        template = {
            "renderspec": "1.0",
            "id": self.identifier("pl103"),
            "name": "Round Label Bleed",
            "page": {"width": 50.8, "height": 50.8},
            "layers": [
                {
                    "id": "base",
                    "name": "Base",
                    "objects": [
                        {
                            "id": "bleed",
                            "type": "rect",
                            "x": 0.0,
                            "y": 0.0,
                            "width": 50.8,
                            "height": 50.8,
                            "fill_color": "#000000",
                        }
                    ],
                }
            ],
        }
        template_response = self.post(COLLECTION_PATH, json_body=template)
        if template_response.status == 201:
            self.track("templates", template["id"])
        accepted = self.submit_render_job(
            {"template_id": template["id"], "stock_id": stock_id, "data": [{}]}
        )
        job_id = str(accepted.json().get("id", "rnd_absent"))
        self.wait_job(JOB_COLLECTION, job_id)
        download = self.get(f"{JOB_COLLECTION}/{job_id}/output")
        checks = {
            "the round stock is stored": stock_response.status == 201,
            "the full-bleed template is stored": template_response.status == 201,
            "the render job is accepted": accepted.status == 202,
            "the download is a PDF": download.status == 200
            and download.body.startswith(b"%PDF-"),
        }
        if download.status != 200 or not download.body.startswith(b"%PDF-"):
            return judge(checks, "round-label artifact was not available for raster checks")
        ppm = rasterize_pdf(download.body, dpi=300)
        margin_left = float(stock["margins"]["left"])
        margin_top = float(stock["margins"]["top"])
        label_width = float(stock["label"]["width"])
        label_height = float(stock["label"]["height"])
        centre = (margin_left + label_width / 2, margin_top + label_height / 2)
        corner = (margin_left + 1.0, margin_top + 1.0)
        top_mid = (margin_left + label_width / 2, margin_top + 1.0)
        centre_pixel = pixel_at(ppm, *centre)
        corner_pixel = pixel_at(ppm, *corner)
        top_pixel = pixel_at(ppm, *top_mid)
        checks.update(
            {
                "the label centre receives ink": max(centre_pixel) < 96,
                "the label corner is blank": min(corner_pixel) > 176,
                "the top edge midpoint receives ink": max(top_pixel) < 96,
            }
        )
        return judge(
            checks,
            f"round label probes at 300 dpi: centre {centre_pixel}, top midpoint "
            f"{top_pixel}, corner {corner_pixel}; corners were blank and centre/edge inked",
        )

    def ph_101(self) -> tuple[bool, str]:
        return measurement_cases.ph_registration()

    def ph_102(self) -> tuple[bool, str]:
        return measurement_cases.ph_scale()

    def ph_103(self) -> tuple[bool, str]:
        return measurement_cases.ph_skew()

    def ph_104(self) -> tuple[bool, str]:
        return measurement_cases.ph_feed_spread()

    def ph_105(self) -> tuple[bool, str]:
        return measurement_cases.ph_calibration_residual()
