"""Black-box checks for cross-specification job behaviour and RFC-0001 cases."""

from __future__ import annotations

import uuid

from http_support import (
    ASSET_COLLECTION,
    COLLECTION_PATH,
    ERROR_TYPE_PREFIX,
    JOB_COLLECTION,
    PALETTE_PNG,
    PRINT_JOB_COLLECTION,
    CheckFailure,
    RunnerBase,
    error_code,
    first_error,
    is_problem,
    judge,
    painted_text,
    pdf_media_box,
    pdf_page_count,
    template_document,
)
from outcomes import NotTested


class JobChecks(RunnerBase):
    """Checks for AJ-101..108 and AQ-101..104."""

    def aj_101(self) -> tuple[bool, str]:
        template_response, template = self.create_template("aj101")
        stock_response, stock = self.create_stock("aj101-stock")
        data = [{}, {}, {}]
        accepted = self.submit_render_job(
            {
                "template_id": template["id"],
                "stock_id": stock["metadata"]["id"],
                "data": data,
            }
        )
        job_id = str(accepted.json().get("id", "rnd_absent"))
        self.wait_job(JOB_COLLECTION, job_id)
        download = self.get(f"{JOB_COLLECTION}/{job_id}/output")
        media = pdf_media_box(download.body) if download.status == 200 else None
        template_page = (template["page"]["width"], template["page"]["height"])
        stock_page = (stock["page"]["width"], stock["page"]["height"])
        checks = {
            "the template page differs from the stock page": template_page != stock_page,
            "the template and stock are stored": template_response.status == 201
            and stock_response.status == 201,
            "the job is accepted": accepted.status == 202,
            "the download is a PDF": download.status == 200
            and download.body.startswith(b"%PDF-"),
            "the artifact page is the stock page": media is not None
            and abs(media[0] - stock_page[0]) <= 0.01
            and abs(media[1] - stock_page[1]) <= 0.01,
            "the records painted are the job data": download.status == 200
            and painted_text(download.body) == len(data),
        }
        return judge(
            checks,
            f"a {template_page[0]} x {template_page[1]} mm template rendered as the "
            f"{stock_page[0]} x {stock_page[1]} mm stock page with {len(data)} records",
        )

    def aj_102(self) -> tuple[bool, str]:
        template = template_document(self.identifier("aj102"))
        template["stock"] = {
            "width": 20.0,
            "height": 10.0,
            "rows": 2,
            "columns": 2,
            "margin_left": 5.0,
            "margin_top": 5.0,
            "horizontal_pitch": 20.0,
            "vertical_pitch": 12.0,
        }
        stored_template = self.post(COLLECTION_PATH, json_body=template)
        if stored_template.status == 201:
            self.track("templates", template["id"])
        stock_response, stock = self.create_stock("aj102-stock")
        data = [{}, {}, {}, {}, {}]
        accepted = self.submit_render_job(
            {
                "template_id": template["id"],
                "stock_id": stock["metadata"]["id"],
                "data": data,
            }
        )
        job_id = str(accepted.json().get("id", "rnd_absent"))
        self.wait_job(JOB_COLLECTION, job_id)
        download = self.get(f"{JOB_COLLECTION}/{job_id}/output")
        media = pdf_media_box(download.body) if download.status == 200 else None
        stock_page = (stock["page"]["width"], stock["page"]["height"])
        checks = {
            "the template with inline stock is stored": stored_template.status == 201,
            "the named stock is stored": stock_response.status == 201,
            "more records than the inline grid holds": len(data) > 4,
            "the job is accepted": accepted.status == 202,
            "the download is a PDF": download.status == 200
            and download.body.startswith(b"%PDF-"),
            "the artifact page is the named stock page": media is not None
            and abs(media[0] - stock_page[0]) <= 0.01
            and abs(media[1] - stock_page[1]) <= 0.01,
            "one page holds every record": download.status == 200
            and pdf_page_count(download.body) == 1,
            "the named stock frames paint the records": download.status == 200
            and painted_text(download.body) == len(data),
        }
        return judge(
            checks,
            "the named 3 x 7 stock replaced the inline 2 x 2 geometry and painted all five "
            "records on one stock-sized page",
        )

    def aj_104(self) -> tuple[bool, str]:
        invalid = {"renderspec": "1.0"}
        accepted = self.submit_render_job({"document": invalid})
        render_id = str(accepted.json().get("id", "rnd_absent"))
        failed = self.wait_job(JOB_COLLECTION, render_id)
        error = failed.get("error") or {}
        checks = {
            "the render job is accepted": accepted.status == 202,
            "the render pipeline refuses the document": failed.get("status") == "failed",
            "the render refusal is a validation error": error.get("type")
            == ERROR_TYPE_PREFIX + "validation-error",
        }
        try:
            printer = self.ensure_printer()
        except NotTested as exc:
            raise NotTested(
                "the render pipeline refused the invalid effective document; the print "
                f"pipeline fixture could not run: {exc.reason}"
            ) from None
        suffix = "aj104-profile"
        profile_id = self.identifier(suffix)
        baseline = self.list_total(PRINT_JOB_COLLECTION)
        if baseline is None:
            raise CheckFailure("GET /v1/print-jobs did not answer a pagination envelope")
        try:
            self.create_printer_profile(suffix, printer)
            refused = self.post(
                PRINT_JOB_COLLECTION,
                json_body={
                    "document": invalid,
                    "printer_id": printer,
                    "calibration_id": profile_id,
                },
            )
            after = self.list_total(PRINT_JOB_COLLECTION)
            checks.update(
                {
                    "the print pipeline answers 422": refused.status == 422,
                    "the print pipeline stored no job": after == baseline,
                }
            )
        finally:
            self.remove_calibration(profile_id)
        return judge(
            checks,
            "the schema-invalid effective document answered 422 and queued no print job, "
            "and the render job holding it ended failed with validation-error",
        )

    def aj_105(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        with self.tied_profiles("aj105", printer) as (created, profile_ids):
            baseline = self.list_total(PRINT_JOB_COLLECTION)
            ambiguous = self.post(
                PRINT_JOB_COLLECTION,
                json_body={
                    "document": template_document(self.identifier("aj105")),
                    "printer_id": printer,
                },
            )
            after = self.list_total(PRINT_JOB_COLLECTION)
            named = self.submit_print_job(
                {
                    "document": template_document(self.identifier("aj105-named")),
                    "printer_id": printer,
                    "calibration_id": profile_ids[0],
                }
            )
            body = named.json()
            checks = {
                "the tied profiles are stored": all(
                    response.status == 201 for response in created
                ),
                "an ambiguous selection answers 422": ambiguous.status == 422,
                "the rejection carries ambiguous-calibration-profile": error_code(
                    ambiguous
                )
                == "ambiguous-calibration-profile",
                "the rejection created no job": after == baseline,
                "the explicit job reports the profile": body.get("calibration_id")
                == profile_ids[0],
            }
            return judge(
                checks,
                "an ambiguous selection answered 422 with ambiguous-calibration-profile "
                "and queued nothing, while naming one profile was accepted with it",
            )

    def aj_106(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        absent = self.post(
            PRINT_JOB_COLLECTION,
            json_body={
                "document": template_document(self.identifier("aj106-absent")),
                "printer_id": printer,
                "stock_id": self.identifier("absent-stock"),
            },
        )
        entry = first_error(absent)
        stock_response, stock = self.create_stock("aj106-stock")
        suffix = "aj106-profile"
        profile_id = self.identifier(suffix)
        try:
            self.create_printer_profile(suffix, printer)
            accepted = self.submit_print_job(
                {
                    "document": template_document(self.identifier("aj106")),
                    "printer_id": printer,
                    "stock_id": stock["metadata"]["id"],
                    "calibration_id": profile_id,
                }
            )
            checks = {
                "an unknown stock answers 422": absent.status == 422,
                "the rejection carries stock-not-found": entry.get("code")
                == "stock-not-found",
                "the stored stock is accepted": stock_response.status == 201
                and accepted.status == 202,
            }
            return judge(
                checks,
                "an unstored stock answered 422 stock-not-found, and a stored stock was accepted",
            )
        finally:
            self.remove_calibration(profile_id)

    def aj_107(self) -> tuple[bool, str]:
        png = PALETTE_PNG.read_bytes()
        upload = self.upload_asset("palette.png", png, "image/png").json()
        asset_id = str(upload.get("id", "ast_absent"))
        published = str(upload.get("url", ""))
        document = template_document(self.identifier("aj107"))
        document["assets"] = [
            {
                "id": "uploaded",
                "type": "png",
                "source": f"https://uploads.example/v1/assets/{asset_id}/content",
            },
            {"id": "remote", "type": "svg", "source": "https://cdn.example.com/mark.svg"},
            {"id": "inline", "type": "png", "source": "data:image/png;base64,iVBORw0KGgo="},
        ]
        created = self.post(COLLECTION_PATH, json_body=document)
        if created.status == 201:
            self.track("templates", document["id"])
        stored = self.get(f"{COLLECTION_PATH}/{document['id']}").json()
        sources = {
            str(asset.get("id")): asset.get("source")
            for asset in (stored.get("document") or {}).get("assets") or []
        }
        served = self.get(f"{ASSET_COLLECTION}/{asset_id}/content")
        checks = {
            "storing the template answers 201": created.status == 201,
            "the upload published a content URI": published.endswith(
                f"/v1/assets/{asset_id}/content"
            ),
            "the uploaded asset is stored as its API URI": sources.get("uploaded")
            == published,
            "the stored URI serves the uploaded bytes": served.status == 200
            and served.body == png,
            "an external HTTPS URL is stored as sent": sources.get("remote")
            == "https://cdn.example.com/mark.svg",
            "a base64 data URI is stored as sent": sources.get("inline")
            == "data:image/png;base64,iVBORw0KGgo=",
        }
        drawn = template_document(self.identifier("aj107-drawn"))
        drawn["assets"] = [
            {
                "id": "uploaded",
                "type": "png",
                "source": f"https://uploads.example/v1/assets/{asset_id}/content",
            }
        ]
        drawn["layers"][0]["objects"].append(
            {
                "id": "logo",
                "type": "image",
                "x": 40.0,
                "y": 10.0,
                "asset_id": "uploaded",
                "width": 6.0,
                "height": 6.0,
            }
        )
        drawn["output"] = {"format": "pdf", "compress": False}
        drawn_stored = self.post(COLLECTION_PATH, json_body=drawn)
        if drawn_stored.status == 201:
            self.track("templates", drawn["id"])
        job = self.submit_render_job({"template_id": drawn["id"]})
        job_id = str(job.json().get("id", "rnd_absent"))
        finished = self.wait_job(JOB_COLLECTION, job_id)
        output = self.get(f"{JOB_COLLECTION}/{job_id}/output")
        artifact = output.body
        checks.update(
            {
                "storing the drawn template answers 201": drawn_stored.status == 201,
                "the render job completed": finished.get("status") == "completed",
                "the artifact is a PDF": output.status == 200
                and artifact.startswith(b"%PDF-"),
                "the artifact carries the uploaded picture": b"/Width 2 /Height 2"
                in artifact,
                "the artifact paints it": b" Do" in artifact,
            }
        )
        return judge(
            checks,
            "the three asset forms were stored as published, the uploaded URI served the "
            "bytes, and a render job drew the uploaded 2 x 2 picture",
        )

    def aj_108(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        with self.tied_profiles("aj108", printer) as (created, profile_ids):
            response = self.post(
                PRINT_JOB_COLLECTION,
                json_body={
                    "document": template_document(self.identifier("aj108")),
                    "printer_id": printer,
                },
            )
            entry = first_error(response)
            context = entry.get("context") or {}
            profiles = context.get("profiles") if isinstance(context, dict) else None
            checks = {
                "the tied profiles are stored": all(
                    profile.status == 201 for profile in created
                ),
                "the selection answers 422": response.status == 422,
                "the field is calibration_id": entry.get("field") == "calibration_id",
                "the code is ambiguous-calibration-profile": entry.get("code")
                == "ambiguous-calibration-profile",
                "the profiles are the tied ids sorted": profiles == sorted(profile_ids),
                "the precedence is the shared level 3": isinstance(context, dict)
                and context.get("precedence") == 3,
            }
            return judge(
                checks,
                "the tie answered calibration_id with ambiguous-calibration-profile, the "
                "two sorted tied ids, and precedence 3",
            )

    def aq_101(self) -> tuple[bool, str]:
        document = template_document(self.identifier("aq101"))
        path = f"{COLLECTION_PATH}/{document['id']}/validate"
        validated = self.post(path, json_body=document)
        after = self.get(f"{COLLECTION_PATH}/{document['id']}")
        mismatch = self.post(
            f"{COLLECTION_PATH}/{self.identifier('aq101-another')}/validate",
            json_body=document,
        )
        stored_response, stored = self.create_template("aq101-stored", name="Stored")
        invalid = template_document(self.identifier("aq101-stored"))
        del invalid["page"]
        rejected = self.post(
            f"{COLLECTION_PATH}/{stored['id']}/validate", json_body=invalid
        )
        revalidated = self.post(
            f"{COLLECTION_PATH}/{stored['id']}/validate",
            json_body={**stored, "name": "Not Stored Either"},
        )
        after_revalidate = self.get(f"{COLLECTION_PATH}/{stored['id']}").json()
        checks = {
            "a valid document answers 200": validated.status == 200,
            "the body is ValidationSuccess": validated.json().get("valid") is True,
            "validation created no template": after.status == 404,
            "a mismatched id answers 409": mismatch.status == 409,
            "the mismatch is a problem document": is_problem(mismatch),
            "the mismatch names the conflict": mismatch.json().get("type")
            == ERROR_TYPE_PREFIX + "conflict",
            "the stored template is created": stored_response.status == 201,
            "an invalid body still fails against a stored id": rejected.status == 422,
            "the stored document is not overwritten": after_revalidate.get("document", {}).get(
                "name"
            )
            == "Stored",
            "a valid revalidation leaves the stored document unchanged": revalidated.status
            == 200,
        }
        return judge(
            checks,
            "validate answered 200 for the document's own id and 409 conflict for another, "
            "created nothing, and neither read nor overwrote a stored template",
        )

    def aq_102(self) -> tuple[bool, str]:
        png = PALETTE_PNG.read_bytes()
        key = str(uuid.uuid4())
        baseline = self.list_total(ASSET_COLLECTION)
        if baseline is None:
            raise CheckFailure("GET /v1/assets did not answer a pagination envelope")
        headers = {"Idempotency-Key": key}
        first = self.upload_asset("palette.png", png, "image/png", extra_headers=headers)
        repeated = self.upload_asset("palette.png", png, "image/png", extra_headers=headers)
        original, replay = first.json(), repeated.json()
        after_replay = self.list_total(ASSET_COLLECTION)
        unkeyed = self.upload_asset("palette.png", png, "image/png")
        after_unkeyed = self.list_total(ASSET_COLLECTION)
        changed = self.upload_asset(
            "palette.png", png + b"\x00", "image/png", extra_headers=headers
        )
        checks = {
            "the first upload answers 201": first.status == 201,
            "the repeated key answers 201": repeated.status == 201,
            "the replay is the original body": replay == original,
            "the key stored one asset": after_replay == baseline + 1,
            "the unkeyed upload answers 201": unkeyed.status == 201,
            "the unkeyed upload is a second asset": unkeyed.json().get("id")
            != original.get("id"),
            "without a key the catalog holds two assets": after_unkeyed == baseline + 2,
            "another body under the key answers 409": changed.status == 409,
        }
        return judge(
            checks,
            "a repeated Idempotency-Key replayed the original 201 with the same ast_ id "
            "and url, the same bytes without a key created a second asset, and other bytes "
            "under that key answered 409 conflict",
        )

    def aq_103(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        _, document = self.create_template("aq103")
        suffix = "aq103-profile"
        profile_id = self.identifier(suffix)
        try:
            self.create_printer_profile(suffix, printer)
            checks: dict[str, bool] = {}
            render_key = str(uuid.uuid4())
            render_baseline = self.list_total(JOB_COLLECTION)
            if render_baseline is None:
                raise CheckFailure("GET /v1/render-jobs did not answer a pagination envelope")
            render_body = {"template_id": document["id"]}
            render_changed = {
                "template_id": document["id"],
                "output": {"format": "postscript"},
            }
            headers = {"Idempotency-Key": render_key}
            first = self.submit_render_job(render_body, headers=headers)
            repeated = self.submit_render_job(render_body, headers=headers)
            keyed_total = self.list_total(JOB_COLLECTION)
            unkeyed = self.submit_render_job(render_body)
            changed = self.submit_render_job(render_changed, headers=headers)
            original, replay = first.json(), repeated.json()
            checks.update(
                {
                    "the render submission answers 202": first.status == 202,
                    "the repeated render key answers 202": repeated.status == 202,
                    "the render replay is the original body": replay == original,
                    "the render key stored one job": keyed_total == render_baseline + 1,
                    "an unkeyed render repeat is a second job": unkeyed.status == 202
                    and unkeyed.json().get("id") != original.get("id"),
                    "another render body under the key answers 409": changed.status == 409,
                }
            )
            print_key = str(uuid.uuid4())
            print_baseline = self.list_total(PRINT_JOB_COLLECTION)
            if print_baseline is None:
                raise CheckFailure("GET /v1/print-jobs did not answer a pagination envelope")
            print_body = {
                "template_id": document["id"],
                "printer_id": printer,
                "calibration_id": profile_id,
            }
            print_changed = {**print_body, "copies": 2}
            print_headers = {"Idempotency-Key": print_key}
            print_first = self.submit_print_job(print_body, headers=print_headers)
            print_repeated = self.submit_print_job(print_body, headers=print_headers)
            print_keyed_total = self.list_total(PRINT_JOB_COLLECTION)
            print_unkeyed = self.submit_print_job(print_body)
            print_changed_response = self.submit_print_job(
                print_changed, headers=print_headers
            )
            print_original, print_replay = print_first.json(), print_repeated.json()
            checks.update(
                {
                    "the print submission answers 202": print_first.status == 202,
                    "the repeated print key answers 202": print_repeated.status == 202,
                    "the print replay is the original body": print_replay == print_original,
                    "the print key stored one job": print_keyed_total == print_baseline + 1,
                    "an unkeyed print repeat is a second job": print_unkeyed.status == 202
                    and print_unkeyed.json().get("id") != print_original.get("id"),
                    "another print body under the key answers 409": print_changed_response.status
                    == 409,
                }
            )
            return judge(
                checks,
                "repeated render and print keys replayed their original 202 with the same "
                "id, stored one job each, refused a changed body with 409, and an unkeyed "
                "repeat created a second job",
            )
        finally:
            self.remove_calibration(profile_id)

    def aq_104(self) -> tuple[bool, str]:
        _, document = self.create_template("aq104")
        body = {"template_id": document["id"]}
        render_baseline = self.list_total(JOB_COLLECTION)
        if render_baseline is None:
            raise CheckFailure("GET /v1/render-jobs did not answer a pagination envelope")
        first = self.submit_render_job(body)
        second = self.submit_render_job(body)
        render_after = self.list_total(JOB_COLLECTION)
        checks = {
            "both render submissions answer 202": first.status == 202
            and second.status == 202,
            "the two render jobs are told apart": first.json().get("id")
            != second.json().get("id"),
            "both render jobs are stored": render_after == render_baseline + 2,
        }
        printer = self.listed_printer()
        if printer:
            suffix = "aq104-profile"
            profile_id = self.identifier(suffix)
            print_baseline = self.list_total(PRINT_JOB_COLLECTION)
            try:
                self.create_printer_profile(suffix, printer)
                print_body = {
                    "document": template_document(self.identifier("aq104-print")),
                    "printer_id": printer,
                    "calibration_id": profile_id,
                }
                print_first = self.submit_print_job(print_body)
                print_second = self.submit_print_job(print_body)
                print_after = self.list_total(PRINT_JOB_COLLECTION)
                checks.update(
                    {
                        "both print submissions answer 202": print_first.status == 202
                        and print_second.status == 202,
                        "the two print jobs are told apart": print_first.json().get("id")
                        != print_second.json().get("id"),
                        "both print jobs are stored": print_after == print_baseline + 2,
                    }
                )
            finally:
                self.remove_calibration(profile_id)
        return judge(
            checks,
            "the same render submission sent twice without a key stored two jobs with "
            "different ids; print jobs were checked the same way when a printer was available",
        )
