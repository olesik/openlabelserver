"""Black-box checks for the REST resources (`AR-101` to `AR-116`)."""

from __future__ import annotations

import re
from typing import Any

from http_support import (
    ASSET_COLLECTION,
    CALIBRATION_COLLECTION,
    COLLECTION_PATH,
    ERROR_TYPE_PREFIX,
    JOB_COLLECTION,
    JOB_STATUSES,
    PALETTE_PNG,
    PRINT_JOB_COLLECTION,
    PRINT_JOB_STATUSES,
    PRINTER_COLLECTION,
    STOCK_COLLECTION,
    CheckFailure,
    RunnerBase,
    calibration_document,
    error_code,
    first_error,
    is_problem,
    judge,
    stock_document,
    template_document,
)
from outcomes import NotTested


def _bulk_render_document(identifier: str) -> dict[str, Any]:
    """A valid RenderSpec with enough objects to stay pending long enough to cancel."""

    document = template_document(identifier)
    document["layers"][0]["objects"] = [
        {
            "id": f"rect-{number}",
            "type": "rect",
            "x": 1.0,
            "y": 1.0,
            "width": 40.0,
            "height": 20.0,
            "fill_color": "#06c",
        }
        for number in range(120)
    ]
    return document


class ResourceChecks(RunnerBase):
    """Checks for AR-101..116."""

    def ar_101(self) -> tuple[bool, str]:
        created, document = self.create_template("ar101")
        path = f"{COLLECTION_PATH}/{document['id']}"
        retrieved = self.get(path)
        replaced = self.put(path, json_body={**document, "name": "Conformance Template v2"})
        patched = self.patch(path, json_body={"name": "Conformance Template v3"})
        listed = self.get(COLLECTION_PATH)
        listed_ids = [item.get("id") for item in listed.json().get("data", [])]
        deleted = self.delete(path)
        gone = self.get(path)
        validated = self.post(f"{path}/validate", json_body=document)
        checks = {
            "POST /v1/templates answers 201": created.status == 201,
            "GET returns the created document": retrieved.status == 200
            and retrieved.json().get("document") == document,
            "PUT returns the replaced document": replaced.status == 200
            and replaced.json().get("document", {}).get("name")
            == "Conformance Template v2",
            "PATCH returns the patched name": patched.status == 200
            and patched.json().get("document", {}).get("name")
            == "Conformance Template v3",
            "list includes the stored template": document["id"] in listed_ids,
            "DELETE answers 204": deleted.status == 204,
            "GET after DELETE answers 404": gone.status == 404,
            "POST validate answers 200": validated.status == 200,
        }
        return judge(
            checks,
            "create, retrieve, replace, patch, list, delete and validate each answered "
            "the published status and body",
        )

    def ar_102(self) -> tuple[bool, str]:
        created, document = self.create_template("ar102", name="Stored")
        response = self.put(
            f"{COLLECTION_PATH}/{self.identifier('ar102-other')}",
            json_body={**document, "name": "Renamed"},
        )
        after = self.get(f"{COLLECTION_PATH}/{document['id']}").json()
        checks = {
            "the stored document is created": created.status == 201,
            "the mismatch replace answers 409": response.status == 409,
            "the response is a problem document": is_problem(response),
            "the type names the conflict": response.json().get("type")
            == ERROR_TYPE_PREFIX + "conflict",
            "the stored document is unchanged": after.get("document", {}).get("name")
            == "Stored",
        }
        return judge(
            checks,
            "a document stored under one id answered 409 conflict when replaced through "
            "another path id",
        )

    def ar_103(self) -> tuple[bool, str]:
        first, document = self.create_template("ar103", name="First")
        duplicate = self.post(COLLECTION_PATH, json_body={**document, "name": "Second"})
        stored = self.get(f"{COLLECTION_PATH}/{document['id']}").json()
        checks = {
            "the first create answers 201": first.status == 201,
            "the duplicate create answers 409": duplicate.status == 409,
            "the duplicate is a problem document": is_problem(duplicate),
            "the type names the conflict": duplicate.json().get("type")
            == ERROR_TYPE_PREFIX + "conflict",
            "the stored document is the first one": stored.get("document", {}).get("name")
            == "First",
        }
        return judge(checks, "a second create of the same template answered 409 conflict")

    def ar_104(self) -> tuple[bool, str]:
        stock_response, stock = self.create_stock("ar104-stock")
        profile_response, profile = self.create_calibration("ar104-profile")
        duplicate_stock = self.post(STOCK_COLLECTION, json_body=stock)
        duplicate_profile = self.post(CALIBRATION_COLLECTION, json_body=profile)
        stock_mismatch = self.put(
            f"{STOCK_COLLECTION}/{self.identifier('ar104-other-stock')}", json_body=stock
        )
        profile_mismatch = self.put(
            f"{CALIBRATION_COLLECTION}/{self.identifier('ar104-other-profile')}",
            json_body=profile,
        )
        stored_stock = self.get(
            f"{STOCK_COLLECTION}/{stock['metadata']['id']}"
        ).json()
        stored_profile = self.get(
            f"{CALIBRATION_COLLECTION}/{profile['metadata']['id']}"
        ).json()
        checks = {
            "creating a stock answers 201": stock_response.status == 201,
            "the stock id is its metadata id": stock_response.json().get("id")
            == stock["metadata"]["id"],
            "creating a calibration answers 201": profile_response.status == 201,
            "the calibration id is its metadata id": profile_response.json().get("id")
            == profile["metadata"]["id"],
            "a duplicate stock is a 409": duplicate_stock.status == 409,
            "a duplicate profile is a 409": duplicate_profile.status == 409,
            "a stock mismatch is a 409": stock_mismatch.status == 409,
            "a profile mismatch is a 409": profile_mismatch.status == 409,
            "the refused requests left both documents unchanged": stored_stock.get("document")
            == stock
            and stored_profile.get("document") == profile,
        }
        return judge(
            checks,
            "stocks and calibrations normalised id from metadata.id, refused duplicates "
            "and mismatched paths with 409, and left the stored documents unmodified",
        )

    def ar_105(self) -> tuple[bool, str]:
        png = PALETTE_PNG.read_bytes()
        created = self.upload_asset("palette.png", png, "image/png")
        body = created.json()
        asset_id = str(body.get("id", "ast_absent"))
        download = self.get(f"{ASSET_COLLECTION}/{asset_id}/content")
        rejected = self.upload_asset("notes.gif", b"GIF89a", "image/gif")
        checks = {
            "uploading a PNG answers 201": created.status == 201,
            "the asset id is opaque with ast_ prefix": re.fullmatch(
                r"ast_[A-Za-z0-9_-]+", asset_id
            )
            is not None,
            "the asset reports the uploaded content type": body.get("content_type")
            == "image/png",
            "the download answers 200": download.status == 200,
            "the download is the uploaded file byte for byte": download.body == png,
            "an unsupported content type answers 422": rejected.status == 422,
        }
        return judge(
            checks,
            "a PNG upload answered 201 with an ast_ id and downloaded byte for byte, and "
            "a GIF upload was rejected as a problem document",
        )

    def ar_106(self) -> tuple[bool, str]:
        invalid_template = template_document(self.identifier("ar106"))
        del invalid_template["page"]
        rejected_create = self.post(COLLECTION_PATH, json_body=invalid_template)
        missing = self.get(f"{COLLECTION_PATH}/{invalid_template['id']}")
        stored_response, stored = self.create_template("ar106-valid", name="Stored")
        still_invalid = {**stored, "name": "Not Stored"}
        del still_invalid["page"]
        rejected_replace = self.put(
            f"{COLLECTION_PATH}/{stored['id']}", json_body=still_invalid
        )
        after = self.get(f"{COLLECTION_PATH}/{stored['id']}").json()
        invalid_stock = stock_document(self.identifier("ar106-stock"))
        del invalid_stock["page"]
        stock_rejected = self.post(STOCK_COLLECTION, json_body=invalid_stock)
        stock_absent = self.get(
            f"{STOCK_COLLECTION}/{invalid_stock['metadata']['id']}"
        )
        if stock_rejected.status == 201:
            self.track("stocks", invalid_stock["metadata"]["id"])
        invalid_calibration = calibration_document(self.identifier("ar106-calibration"))
        del invalid_calibration["transform"]
        calibration_rejected = self.post(
            CALIBRATION_COLLECTION, json_body=invalid_calibration
        )
        calibration_absent = self.get(
            f"{CALIBRATION_COLLECTION}/{invalid_calibration['metadata']['id']}"
        )
        if calibration_rejected.status == 201:
            self.track("calibrations", invalid_calibration["metadata"]["id"])
        checks = {
            "invalid template create answers 422": rejected_create.status == 422,
            "the invalid template was not stored": missing.status == 404,
            "a valid template is stored afterwards": stored_response.status == 201,
            "invalid template replace answers 422": rejected_replace.status == 422,
            "the stored template keeps its content": after.get("document", {}).get("name")
            == "Stored",
            "invalid stock create answers 422 and stores nothing": stock_rejected.status
            == 422
            and stock_absent.status == 404,
            "invalid calibration create answers 422 and stores nothing": calibration_rejected.status
            == 422
            and calibration_absent.status == 404,
        }
        return judge(
            checks,
            "invalid RenderSpec, StockSpec and CalibrationSpec documents answered 422 and "
            "were never stored",
        )

    def ar_107(self) -> tuple[bool, str]:
        baseline = self.list_total(JOB_COLLECTION)
        if baseline is None:
            raise CheckFailure("GET /v1/render-jobs did not answer a pagination envelope")
        _, document = self.create_template("ar107")
        accepted = self.submit_render_job({"template_id": document["id"]})
        neither = self.post(JOB_COLLECTION, json_body={})
        both = self.post(
            JOB_COLLECTION,
            json_body={
                "template_id": document["id"],
                "document": template_document(self.identifier("ar107-inline")),
            },
        )
        inline = self.submit_render_job(
            {"document": template_document(self.identifier("ar107-inline"))}
        )
        after = self.list_total(JOB_COLLECTION)
        checks = {
            "a template submission is accepted": accepted.status == 202,
            "neither input answers 422": neither.status == 422,
            "both inputs answer 422": both.status == 422,
            "both rejections carry missing-template-or-document": error_code(neither)
            == "missing-template-or-document"
            and error_code(both) == "missing-template-or-document",
            "an inline document is accepted": inline.status == 202,
            "the refusals created no job": after == baseline + 2,
        }
        return judge(
            checks,
            "neither or both inputs answered 422 with missing-template-or-document, while "
            "template_id and document alone were accepted and created exactly two jobs",
        )

    def ar_108(self) -> tuple[bool, str]:
        _, document = self.create_template("ar108")
        unsupported = self.post(
            JOB_COLLECTION,
            json_body={
                "template_id": document["id"],
                "output": {"format": "svg"},
            },
        )
        entry = first_error(unsupported)
        postscript = self.submit_render_job(
            {
                "template_id": document["id"],
                "output": {"format": "postscript"},
            }
        )
        body = postscript.json()
        job_id = str(body.get("id", "rnd_absent"))
        read = self.get(f"{JOB_COLLECTION}/{job_id}").json()
        checks = {
            "svg format answers 422": unsupported.status == 422,
            "the rejection names output.format": entry.get("field") == "output.format",
            "postscript is accepted": postscript.status == 202
            and body.get("output", {}).get("format") == "postscript",
            "the queried job keeps postscript": read.get("output", {}).get("format")
            == "postscript",
        }
        return judge(
            checks,
            "svg answered 422 on output.format while postscript was accepted and reported",
        )

    def ar_109(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        _, document = self.create_template("ar109")
        first = self.submit_render_job({"template_id": document["id"]})
        second = self.submit_render_job({"template_id": document["id"]})
        first_body, second_body = first.json(), second.json()
        render_id = str(first_body.get("id", "rnd_absent"))
        profile_suffix = "ar109-profile"
        profile_id = self.identifier(profile_suffix)
        profile_response, _ = self.create_printer_profile(profile_suffix, printer)
        print_job = self.submit_print_job(
            {
                "document": template_document(self.identifier("ar109-print")),
                "printer_id": printer,
                "calibration_id": profile_id,
            }
        )
        try:
            print_body = print_job.json()
            print_id = str(print_body.get("id", "prt_absent"))
            checks = {
                "the print profile is stored": profile_response.status == 201,
                "the render ids are prefixed with rnd_": render_id.startswith("rnd_"),
                "the render ids are opaque": re.fullmatch(
                    r"rnd_[A-Za-z0-9_-]+", render_id
                )
                is not None,
                "the render id does not carry the template": document["id"] not in render_id,
                "two render submissions take different ids": first_body.get("id")
                != second_body.get("id"),
                "the print job is accepted": print_job.status == 202,
                "the print id is prefixed with prt_": print_id.startswith("prt_"),
                "the print id is opaque": re.fullmatch(
                    r"prt_[A-Za-z0-9_-]+", print_id
                )
                is not None,
            }
            return judge(
                checks,
                "render job ids were opaque rnd_ values and the print job id was an "
                "opaque prt_ value",
            )
        finally:
            self.remove_calibration(profile_id)

    def ar_110(self) -> tuple[bool, str]:
        _, document = self.create_template("ar110")
        accepted = self.submit_render_job({"template_id": document["id"]})
        job = accepted.json()
        job_id = str(job.get("id", "rnd_absent"))
        read = self.get(f"{JOB_COLLECTION}/{job_id}").json()
        checks = {
            "the render submission is queued": accepted.status == 202
            and job.get("status") == "queued",
            "the queried render status is documented": read.get("status") in JOB_STATUSES,
            "every render status filters": all(
                self.get(f"{JOB_COLLECTION}?status={status}").status == 200
                for status in JOB_STATUSES
            ),
            "every print status filters": all(
                self.get(f"{PRINT_JOB_COLLECTION}?status={status}").status == 200
                for status in PRINT_JOB_STATUSES
            ),
        }
        printer = self.listed_printer()
        if printer:
            suffix = "ar110-profile"
            profile_id = self.identifier(suffix)
            self.create_printer_profile(suffix, printer)
            try:
                print_job = self.submit_print_job(
                    {
                        "document": template_document(self.identifier("ar110-print")),
                        "printer_id": printer,
                        "calibration_id": profile_id,
                    }
                )
                checks["a print job reports a documented status"] = (
                    print_job.status == 202
                    and print_job.json().get("status") in PRINT_JOB_STATUSES
                )
            finally:
                self.remove_calibration(profile_id)
        return judge(
            checks,
            "render jobs used the five documented statuses and print status vocabulary was "
            "accepted by the print collection",
        )

    def ar_111(self) -> tuple[bool, str]:
        document = _bulk_render_document(self.identifier("ar111"))
        created = self.post(COLLECTION_PATH, json_body=document)
        if created.status == 201:
            self.track("templates", document["id"])
        cancelled = None
        cancelled_id = ""
        for _ in range(5):
            accepted = self.submit_render_job({"template_id": document["id"]})
            if accepted.status != 202:
                raise CheckFailure(
                    f"render job submission answered {accepted.status}: {accepted.text()}"
                )
            cancelled_id = str(accepted.json().get("id"))
            response = self.delete(f"{JOB_COLLECTION}/{cancelled_id}")
            if response.status >= 500:
                raise CheckFailure(f"DELETE pending render job answered {response.status}")
            if response.status == 200 and response.json().get("status") == "cancelled":
                cancelled = response
                break
        if cancelled is None:
            raise NotTested(
                "the server executed every submitted render job before DELETE could cancel "
                "it, so pending-job cancellation was not observable"
            )
        read = self.get(f"{JOB_COLLECTION}/{cancelled_id}").json()
        again = self.delete(f"{JOB_COLLECTION}/{cancelled_id}")
        finished = self.submit_render_job({"template_id": document["id"]})
        finished_id = str(finished.json().get("id"))
        self.wait_job(JOB_COLLECTION, finished_id)
        finished_delete = self.delete(f"{JOB_COLLECTION}/{finished_id}")
        checks = {
            "a pending render job answers 200 as cancelled": cancelled.status == 200,
            "the read returns the cancelled job": read.get("status") == "cancelled",
            "repeating the request is not a 5xx": again.status < 500,
            "cancelling a completed job is not a 5xx": finished_delete.status < 500,
        }
        printer = self.listed_printer()
        if printer:
            suffix = "ar111-profile"
            profile_id = self.identifier(suffix)
            self.create_printer_profile(suffix, printer)
            try:
                print_cancelled = False
                for _ in range(5):
                    accepted = self.submit_print_job(
                        {
                            "document": template_document(self.identifier("ar111-print")),
                            "printer_id": printer,
                            "calibration_id": profile_id,
                        }
                    )
                    if accepted.status != 202:
                        break
                    job_id = str(accepted.json().get("id"))
                    response = self.delete(f"{PRINT_JOB_COLLECTION}/{job_id}")
                    if response.status >= 500:
                        raise CheckFailure(
                            f"DELETE pending print job answered {response.status}"
                        )
                    if response.status == 200 and response.json().get("status") == "cancelled":
                        print_cancelled = True
                        checks["a pending print job answers 200 as cancelled"] = True
                        checks["repeating the print request is not a 5xx"] = (
                            self.delete(f"{PRINT_JOB_COLLECTION}/{job_id}").status < 500
                        )
                        break
                if not print_cancelled:
                    checks["a pending print job answers 200 as cancelled"] = False
            finally:
                self.remove_calibration(profile_id)
        return judge(
            checks,
            "a pending render job answered 200 as cancelled and repeated deletes stayed out "
            "of 5xx; print cancellation was exercised when a printer was available",
        )

    def ar_112(self) -> tuple[bool, str]:
        discover = self.post(f"{PRINTER_COLLECTION}/discover")
        if discover.status == 503:
            raise NotTested(
                "the server reported CUPS unavailable (503) during printer discovery; no "
                "discovery fixture is available"
            )
        if discover.status != 200:
            raise CheckFailure(
                f"POST /v1/printers/discover answered {discover.status}: {discover.text()}"
            )
        result = discover.json()
        if not isinstance(result.get("discovered"), int) or result["discovered"] < 1:
            raise NotTested("printer discovery found no CUPS queues to verify")
        listing = self.get(PRINTER_COLLECTION)
        entries = listing.json().get("data") if listing.status == 200 else []
        entries = entries if isinstance(entries, list) else []
        added = result.get("added") if isinstance(result.get("added"), list) else []
        printer_id = str(added[0].get("id")) if added else ""
        if not printer_id:
            printer_id = str(entries[0].get("id")) if entries else ""
        if not printer_id:
            raise CheckFailure("printer discovery reported queues but the listing is empty")
        self._printer_id = printer_id
        detail = self.get(f"{PRINTER_COLLECTION}/{printer_id}")
        capabilities = self.get(f"{PRINTER_COLLECTION}/{printer_id}/capabilities")
        listed_entry = next(
            (entry for entry in entries if entry.get("id") == printer_id), {}
        )
        caps = capabilities.json()
        suffix = "ar112-profile"
        profile_id = self.identifier(suffix)
        try:
            profile_response, _ = self.create_printer_profile(suffix, printer_id)
            stored = self.get(f"{CALIBRATION_COLLECTION}/{profile_id}")
            identifier = (
                stored.json().get("document", {}).get("printer", {}).get("identifier")
            )
            checks = {
                "the queue is listed": listing.status == 200
                and listing.json().get("object") == "list"
                and any(entry.get("id") == printer_id for entry in entries),
                "the listed printer is retrievable by id": detail.status == 200
                and detail.json() == listed_entry,
                "its capabilities are served for that id": capabilities.status == 200
                and caps.get("printer_id") == printer_id,
                "capabilities publish media and resolutions": isinstance(
                    caps.get("media_sizes"), list
                )
                and isinstance(caps.get("resolutions"), list),
                "the calibration profile is stored": profile_response.status == 201,
                "the calibration printer identifier equals the printer id": identifier
                == printer_id,
            }
            return judge(
                checks,
                "discovery reported the queue, the listing and detail route returned it, "
                "its capabilities named the same id, and a calibration profile stored against "
                "that id agreed with both",
            )
        finally:
            self.remove_calibration(profile_id)

    def ar_113(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        baseline = self.list_total(PRINT_JOB_COLLECTION)
        if baseline is None:
            raise CheckFailure("GET /v1/print-jobs did not answer a pagination envelope")
        unknown = self.post(
            PRINT_JOB_COLLECTION,
            json_body={
                "document": template_document(self.identifier("ar113")),
                "printer_id": self.identifier("no-such-printer"),
            },
        )
        entry = first_error(unknown)
        after = self.list_total(PRINT_JOB_COLLECTION)
        suffix = "ar113-profile"
        profile_id = self.identifier(suffix)
        try:
            profile_response, _ = self.create_printer_profile(suffix, printer)
            accepted = self.submit_print_job(
                {
                    "document": template_document(self.identifier("ar113-accepted")),
                    "printer_id": printer,
                    "calibration_id": profile_id,
                }
            )
            checks = {
                "an unknown printer_id answers 422": unknown.status == 422,
                "the rejection names printer_id": entry.get("field") == "printer_id",
                "the rejection carries printer-not-found": entry.get("code")
                == "printer-not-found",
                "the rejection created no job": after == baseline,
                "the print profile is stored": profile_response.status == 201,
                "the discovered printer is accepted": accepted.status == 202,
                "the accepted job names that printer": accepted.json().get("printer_id")
                == printer,
            }
            return judge(
                checks,
                f"an unknown printer answered 422 printer-not-found and stored no job, "
                f"while the discovered {printer!r} was accepted",
            )
        finally:
            self.remove_calibration(profile_id)

    def ar_114(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        with self.tied_profiles("ar114", printer) as (created, profile_ids):
            automatic = self.post(
                PRINT_JOB_COLLECTION,
                json_body={
                    "document": template_document(self.identifier("ar114-auto")),
                    "printer_id": printer,
                },
            )
            named = profile_ids[1]
            explicit = self.submit_print_job(
                {
                    "document": template_document(self.identifier("ar114-explicit")),
                    "printer_id": printer,
                    "calibration_id": named,
                }
            )
            body = explicit.json()
            checks = {
                "the tied profiles are stored": all(
                    response.status == 201 for response in created
                ),
                "automatic selection answers 422 ambiguous": automatic.status == 422
                and error_code(automatic) == "ambiguous-calibration-profile",
                "naming one is accepted": explicit.status == 202,
                "the job reports the named profile": body.get("calibration_id") == named,
            }
            return judge(
                checks,
                "the tied profiles refused automatic selection with 422 and the explicit "
                f"calibration_id {named!r} was accepted with that profile",
            )

    def ar_115(self) -> tuple[bool, str]:
        invalid = self.submit_render_job({"document": {"renderspec": "1.0"}})
        invalid_id = str(invalid.json().get("id", "rnd_absent"))
        self.wait_job(JOB_COLLECTION, invalid_id)
        no_file = self.get(f"{JOB_COLLECTION}/{invalid_id}/output")
        document = template_document(self.identifier("ar115"))
        for obj in document["layers"][0]["objects"]:
            if str(obj.get("stroke_color", "")).startswith("rgba"):
                # PostScript has no transparency; pin the published fixture's
                # translucent stroke to an opaque colour so both formats render.
                obj["stroke_color"] = "#000000"
        created = self.post(COLLECTION_PATH, json_body=document)
        if created.status == 201:
            self.track("templates", document["id"])
        checks = {
            "the opaque template is created": created.status == 201,
            "a job without output answers no file": no_file.status == 409,
        }
        for output_format, media_type, header in (
            ("pdf", "application/pdf", b"%PDF-"),
            ("postscript", "application/postscript", b"%!PS-Adobe"),
        ):
            job = self.submit_render_job(
                {
                    "template_id": document["id"],
                    "output": {"format": output_format},
                }
            )
            job_id = str(job.json().get("id", "rnd_absent"))
            finished = self.wait_job(JOB_COLLECTION, job_id)
            served = self.get(f"{JOB_COLLECTION}/{job_id}/output")
            checks[f"the {output_format} job completed"] = finished.get("status") == "completed"
            checks[f"the {output_format} download is its bytes as {media_type}"] = (
                served.status == 200
                and served.content_type.split(";", 1)[0].strip() == media_type
                and served.body.startswith(header)
            )
        return judge(
            checks,
            "a failed job answered 409 with no file, and completed PDF and PostScript jobs "
            "served their bytes under the format's media type",
        )

    def ar_116(self) -> tuple[bool, str]:
        _, document = self.create_template("ar116")
        accepted = self.submit_render_job({"template_id": document["id"]})
        job_id = str(accepted.json().get("id", "rnd_absent"))
        completed = self.wait_job(JOB_COLLECTION, job_id)
        download = self.get(f"{JOB_COLLECTION}/{job_id}/output")
        broken = self.submit_render_job({"document": {"renderspec": "1.0"}})
        broken_id = str(broken.json().get("id", "rnd_absent"))
        failed = self.wait_job(JOB_COLLECTION, broken_id)
        error = failed.get("error") or {}
        refused = self.get(f"{JOB_COLLECTION}/{broken_id}/output")
        checks = {
            "the queued job was rendered": completed.get("status") == "completed",
            "its download is the rendered file": download.status == 200
            and download.body.startswith(b"%PDF-"),
            "a job that cannot render fails": failed.get("status") == "failed",
            "the failure carries a type": bool(error.get("type")),
            "the failure carries a message": bool(error.get("message")),
            "the failed job holds no file": refused.status == 409,
        }
        return judge(
            checks,
            "a queued job completed with a PDF download, while an invalid document ended "
            "failed with a type and message and no file",
        )
