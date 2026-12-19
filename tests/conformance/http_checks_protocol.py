"""Black-box checks for common rules and the API protocol (`CN-*`, `AP-*`)."""

from __future__ import annotations

import math
import time

from http_support import (
    ASSET_COLLECTION,
    CALIBRATION_COLLECTION,
    COLLECTION_PATH,
    ERROR_TYPE_PREFIX,
    JOB_COLLECTION,
    MISSING_PATH,
    PALETTE_PNG,
    PRINT_JOB_COLLECTION,
    PRINTER_COLLECTION,
    STOCK_COLLECTION,
    CheckFailure,
    RunnerBase,
    calibration_document,
    error_code,
    error_entries,
    is_problem,
    is_timestamp,
    judge,
    link_relations,
    stock_document,
    template_document,
)
from outcomes import NotTested


def _path_matches(field: object, expected: str) -> bool:
    if not isinstance(field, str):
        return False
    normalized = field.lstrip("/").replace("/", ".")
    return normalized == expected


class ProtocolChecks(RunnerBase):
    """Checks for CN-101..106 and AP-101..115."""

    def cn_101(self) -> tuple[bool, str]:
        document = template_document(self.identifier("cn101"))
        document["page"]["width"] = float("nan")
        path = f"{COLLECTION_PATH}/{document['id']}/validate"
        response = self.post(path, json_body=document)
        if response.status not in (400, 422):
            return False, (
                f"fixture {document['id']} POST validate answered {response.status}; "
                f"expected 400 or 422: {response.text()}"
            )
        return True, (
            f"the NaN coordinate fixture {document['id']} was rejected with {response.status}"
        )

    def cn_103(self) -> tuple[bool, str]:
        template = template_document(self.identifier("cn103"))
        template["renderspec"] = "1.1"
        render_response = self.post(
            f"{COLLECTION_PATH}/{template['id']}/validate", json_body=template
        )
        stock = stock_document(self.identifier("cn103-stock"))
        stock["stockspec"] = "1.1"
        stock_response = self.post(STOCK_COLLECTION, json_body=stock)
        calibration = calibration_document(self.identifier("cn103-calibration"))
        calibration["calibrationspec"] = "1.1"
        calibration_response = self.post(CALIBRATION_COLLECTION, json_body=calibration)
        checks = {
            "RenderSpec version 1.1 answers 422": render_response.status == 422,
            "StockSpec version 1.1 answers 422": stock_response.status == 422,
            "CalibrationSpec version 1.1 answers 422": calibration_response.status == 422,
        }
        return judge(
            checks,
            "1.1 versions of RenderSpec, StockSpec and CalibrationSpec were rejected",
        )

    def cn_104(self) -> tuple[bool, str]:
        template = template_document(self.identifier("cn104"))
        template["unexpected_root"] = True
        template["layers"][0]["unexpected_nested"] = True
        render_response = self.post(
            f"{COLLECTION_PATH}/{template['id']}/validate", json_body=template
        )
        stock = stock_document(self.identifier("cn104-stock"))
        stock["unexpected_root"] = True
        stock_response = self.post(STOCK_COLLECTION, json_body=stock)
        calibration = calibration_document(self.identifier("cn104-calibration"))
        calibration["unexpected_root"] = True
        calibration_response = self.post(CALIBRATION_COLLECTION, json_body=calibration)
        checks = {
            "unknown RenderSpec properties are rejected": render_response.status == 422,
            "unknown StockSpec properties are rejected": stock_response.status == 422,
            "unknown CalibrationSpec properties are rejected": calibration_response.status == 422,
        }
        return judge(
            checks,
            "unknown properties at declared and nested levels were rejected with 422",
        )

    def cn_105(self) -> tuple[bool, str]:
        template = template_document(self.identifier("cn105"))
        template["unexpected_root"] = True
        response = self.post(
            f"{COLLECTION_PATH}/{template['id']}/validate", json_body=template
        )
        return judge(
            {"strict parsing is the default": response.status == 422},
            "the server rejected unknown properties by default; no forward-compatibility "
            "mode is exposed as the default",
        )

    def cn_106(self) -> tuple[bool, str]:
        template = template_document(self.identifier("cn106"))
        del template["page"]
        render_response = self.post(
            f"{COLLECTION_PATH}/{template['id']}/validate", json_body=template
        )
        render_entries = error_entries(render_response)
        stock = stock_document(self.identifier("cn106-stock"))
        stock["margins"]["left"] = -1.0
        stock_response = self.post(STOCK_COLLECTION, json_body=stock)
        stock_entries = error_entries(stock_response)
        checks = {
            "the RenderSpec rejection answers 422": render_response.status == 422,
            "the RenderSpec diagnostic names page": render_response.status == 422
            and any(_path_matches(entry.get("field"), "page") for entry in render_entries),
            "the StockSpec rejection answers 422": stock_response.status == 422,
            "the StockSpec diagnostic names margins.left": stock_response.status == 422
            and any(
                _path_matches(entry.get("field"), "margins.left") for entry in stock_entries
            ),
            "every diagnostic carries a message": all(
                isinstance(entry.get("message"), str)
                for entry in render_entries + stock_entries
            ),
        }
        return judge(
            checks,
            "validation diagnostics identified page and margins.left as dotted paths or pointers",
        )

    def ap_101(self) -> tuple[bool, str]:
        versioned = self.get(COLLECTION_PATH)
        unversioned = self.client.request("GET", "/templates")
        body = versioned.json()
        checks = {
            "GET /v1/templates answers 200": versioned.status == 200,
            "GET /v1/templates answers a list envelope": body.get("object") == "list"
            and isinstance(body.get("data"), list),
            "GET /templates is not a success response": not (200 <= unversioned.status < 300),
        }
        return judge(
            checks,
            f"/v1/templates answered {versioned.status} and /templates answered "
            f"{unversioned.status}",
        )

    def ap_102(self) -> tuple[bool, str]:
        info = self.get("/v1/info")
        missing = self.get(MISSING_PATH)
        body = info.json()
        checks = {
            "GET /v1/info answers 200": info.status == 200,
            "the info resource reports api_version 1.0": body.get("api_version") == "1.0",
            "the success response carries X-API-Version 1.0": info.headers.get(
                "x-api-version"
            )
            == "1.0",
            "the error response carries X-API-Version 1.0": missing.headers.get(
                "x-api-version"
            )
            == "1.0",
        }
        return judge(
            checks,
            f"/v1/info reports api_version {body.get('api_version')!r} and X-API-Version is "
            f"1.0 on a 200 and a {missing.status}",
        )

    def ap_103(self) -> tuple[bool, str]:
        response = self.client.request("GET", "/v1/health")
        body = response.json()
        checks = {
            "GET /v1/health answers 200": response.status == 200,
            "the body is JSON": response.content_type.split(";", 1)[0].strip()
            == "application/json",
            "the body reports status ok": body.get("status") == "ok",
        }
        return judge(checks, f"/v1/health answered {response.status} with status ok")

    def ap_104(self) -> tuple[bool, str]:
        invalid = template_document(self.identifier("ap104"))
        del invalid["page"]
        responses = {
            404: self.get(MISSING_PATH),
            422: self.post(
                f"{COLLECTION_PATH}/{invalid['id']}/validate", json_body=invalid
            ),
        }
        checks: dict[str, bool] = {}
        for status, response in responses.items():
            body = response.json()
            checks[f"the {status} status"] = response.status == status
            checks[f"the {status} media type"] = is_problem(response)
            checks[f"the {status} type"] = bool(body.get("type"))
            checks[f"the {status} title"] = bool(body.get("title"))
            checks[f"the {status} body status"] = body.get("status") == status
        return judge(
            checks,
            "a 404 and a 422 answered application/problem+json with type, title and their status",
        )

    def ap_105(self) -> tuple[bool, str]:
        if not self.auth_enabled:
            raise NotTested(
                "the server reports authentication disabled, so the 401 and 403 fixtures "
                "are not observable"
            )
        if not self.viewer_headers:
            raise NotTested(
                "no viewer credential is supplied, so the 403 fixture is not observable"
            )
        valid = template_document(self.identifier("ap105"))
        invalid = template_document(self.identifier("ap105-invalid"))
        del invalid["page"]
        viewer_doc = template_document(self.identifier("ap105-viewer"))
        viewer_response = self.call("POST", COLLECTION_PATH, auth="viewer", json_body=viewer_doc)
        if viewer_response.status == 201:
            self.track("templates", self.identifier("ap105-viewer"))
        fixtures = {
            400: (
                self.call(
                    "POST",
                    f"{COLLECTION_PATH}/{valid['id']}/validate",
                    body=b"{",
                    headers={"Content-Type": "application/json"},
                ),
                "bad-request",
            ),
            401: (self.get(COLLECTION_PATH, auth="none"), "unauthorized"),
            403: (viewer_response, "forbidden"),
            404: (self.get(f"/v1/no-such-resource-{self.run_id}"), "not-found"),
            409: (
                self.post(
                    f"{COLLECTION_PATH}/{self.identifier('ap105-other')}/validate",
                    json_body=valid,
                ),
                "conflict",
            ),
            422: (
                self.post(
                    f"{COLLECTION_PATH}/{invalid['id']}/validate", json_body=invalid
                ),
                "validation-error",
            ),
        }
        checks: dict[str, bool] = {}
        for status, (response, slug) in fixtures.items():
            checks[f"{status} fixture answers {status} with {slug}"] = (
                response.status == status
                and response.json().get("type") == ERROR_TYPE_PREFIX + slug
            )
        return judge(checks, "400, 401, 403, 404, 409 and 422 carried the §5.2 type URI")

    def ap_106(self) -> tuple[bool, str]:
        invalid = template_document(self.identifier("ap106"))
        del invalid["page"]
        response = self.post(
            f"{COLLECTION_PATH}/{invalid['id']}/validate", json_body=invalid
        )
        entries = error_entries(response)
        checks = {
            "the invalid submission answers 422": response.status == 422,
            "the body carries a non-empty errors array": bool(entries),
            "every entry carries field and message strings": bool(entries)
            and all(
                isinstance(entry.get("field"), str)
                and isinstance(entry.get("message"), str)
                for entry in entries
            ),
        }
        return judge(
            checks,
            f"the 422 carried {len(entries)} error entry with field and message",
        )

    def ap_107(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        missing = self.post(JOB_COLLECTION, json_body={})
        document = template_document(self.identifier("ap107"))
        unknown_printer = self.post(
            PRINT_JOB_COLLECTION,
            json_body={
                "document": document,
                "printer_id": self.identifier("no-such-printer"),
            },
        )
        unknown_stock = self.post(
            PRINT_JOB_COLLECTION,
            json_body={
                "document": document,
                "printer_id": printer,
                "stock_id": self.identifier("no-such-stock"),
            },
        )
        with self.tied_profiles("ap107", printer) as (created, _):
            ambiguous = self.post(
                PRINT_JOB_COLLECTION, json_body={"document": document, "printer_id": printer}
            )
        fixtures = {
            "missing-template-or-document": missing,
            "printer-not-found": unknown_printer,
            "stock-not-found": unknown_stock,
            "ambiguous-calibration-profile": ambiguous,
        }
        checks: dict[str, bool] = {
            "the tied profiles are stored": all(response.status == 201 for response in created)
        }
        for code, response in fixtures.items():
            checks[f"{code} answers 422"] = response.status == 422
            checks[f"{code} is the returned code"] = error_code(response) == code
        return judge(
            checks,
            "the four reachable §5.4 business codes answered 422 with their code; "
            "stock-translation-failed is unreachable through valid StockSpec documents "
            "under the v1.0 mapping (AJ-103)",
        )

    def ap_108(self) -> tuple[bool, str]:
        if not self.auth_enabled:
            raise NotTested(
                "the server reports authentication disabled; credential enforcement is not "
                "configured"
            )
        if not self.viewer_headers:
            raise NotTested(
                "no viewer credential is supplied; supply --viewer-bearer or --viewer-api-key"
            )
        anonymous = self.get(COLLECTION_PATH, auth="none")
        viewer_doc = template_document(self.identifier("ap108-viewer"))
        viewer_create = self.call("POST", COLLECTION_PATH, auth="viewer", json_body=viewer_doc)
        if viewer_create.status == 201:
            self.track("templates", self.identifier("ap108-viewer"))
        checks = {
            "an anonymous read answers 401": anonymous.status == 401,
            "the 401 carries the §4.7 challenge": anonymous.headers.get("www-authenticate")
            == 'Bearer realm="OpenLabelServer"',
            "a viewer may not create": viewer_create.status == 403,
        }
        return judge(
            checks,
            "anonymous read answered 401 with the challenge and viewer creation answered 403",
        )

    def ap_109(self) -> tuple[bool, str]:
        if not self.auth_enabled:
            raise NotTested(
                "the server reports authentication disabled; Bearer-first precedence is not "
                "observable"
            )
        bearer, key = self.ensure_primary_pair()
        accepted = self.call(
            "GET",
            COLLECTION_PATH,
            auth="none",
            headers={
                "Authorization": f"Bearer {bearer}",
                "X-API-Key": f"ols_invalid_{self.run_id}",
            },
        )
        rejected = self.call(
            "GET",
            COLLECTION_PATH,
            auth="none",
            headers={
                "Authorization": "Bearer invalid-token",
                "X-API-Key": key,
            },
        )
        return judge(
            {
                "valid Bearer plus invalid key succeeds": accepted.status == 200,
                "invalid Bearer plus valid key answers 401": rejected.status == 401,
            },
            "a valid Bearer token with an invalid API key succeeded, and an invalid Bearer "
            "token with the valid API key answered 401",
        )

    def ap_110(self) -> tuple[bool, str]:
        baseline = self.list_total(COLLECTION_PATH)
        if baseline is None:
            raise CheckFailure("GET /v1/templates did not answer a pagination envelope")
        created = 0
        for number in range(1, 128):
            document = template_document(
                self.identifier(f"ap110-{number:03d}"),
                f"Conformance seed {self.run_id} {number:03d}",
            )
            response = self.post(COLLECTION_PATH, json_body=document)
            if response.status == 201:
                self.track("templates", document["id"])
                created += 1
        expected = baseline + created
        third = self.get(f"{COLLECTION_PATH}?page=3&page_size=50").json()
        default = self.get(COLLECTION_PATH).json()
        third_page = third.get("pagination", {})
        default_page = default.get("pagination", {})
        third_pages = math.ceil(expected / 50) if expected else 0
        default_pages = math.ceil(expected / 20) if expected else 0
        third_len = max(0, min(50, expected - 100))
        default_len = min(20, expected)
        last = self.get(
            f"{COLLECTION_PATH}?page={default_pages}&page_size=20"
        ).json() if default_pages else {}
        last_page = last.get("pagination", {})
        last_len = expected - (default_pages - 1) * 20 if default_pages else 0
        checks = {
            "127 templates were created": created == 127,
            "page=3&page_size=50 holds the expected items": len(third.get("data", []))
            == third_len,
            "page=3&page_size=50 reports total_items": third_page.get("total_items")
            == expected,
            "page=3&page_size=50 reports total_pages": third_page.get("total_pages")
            == third_pages,
            "page=3&page_size=50 reports has_next": third_page.get("has_next")
            == (3 < third_pages),
            "page=3&page_size=50 reports has_previous": third_page.get("has_previous") is True,
            "the defaults are page 1 and page_size 20": default_page.get("page") == 1
            and default_page.get("page_size") == 20,
            "the default page reports the seeded total": default_page.get("total_items")
            == expected
            and default_page.get("total_pages") == default_pages
            and len(default.get("data", [])) == default_len,
            "the first page has no previous page": default_page.get("has_previous") is False
            and default_page.get("has_next") == (1 < default_pages),
            "the last page reports its remaining items and neighbours": len(
                last.get("data", [])
            )
            == last_len
            and last_page.get("has_next") is False
            and last_page.get("has_previous") == (default_pages > 1),
            "a page or page_size outside the bounds is rejected": self.get(
                f"{COLLECTION_PATH}?page=0"
            ).status
            == 400
            and self.get(f"{COLLECTION_PATH}?page_size=101").status == 400,
        }
        if default_pages <= 30:
            ids: list[str] = []
            neighbours = True
            for number in range(1, default_pages + 1):
                page = self.get(
                    f"{COLLECTION_PATH}?page={number}&page_size=20"
                ).json()
                pagination = page.get("pagination", {})
                neighbours = neighbours and pagination.get("has_next") == (
                    number < default_pages
                ) and pagination.get("has_previous") == (number > 1)
                ids.extend(str(item.get("id")) for item in page.get("data", []))
            checks["every page reports its own neighbours"] = neighbours
            checks["walking the pages yields every template once"] = len(ids) == expected and len(
                set(ids)
            ) == expected
        return judge(
            checks,
            f"{created} seeded templates produced {expected} items in total; page=3 of "
            f"page_size 50 holds {third_len} items over {third_pages} pages",
        )

    def ap_111(self) -> tuple[bool, str]:
        for number in range(1, 6):
            response, _ = self.create_template(f"ap111-{number}")
        middle = self.get(f"{COLLECTION_PATH}?page=2&page_size=2")
        links = link_relations(middle.headers.get("link", ""))
        absent = f"{COLLECTION_PATH}?page=999"
        next_page = self.get(links.get("next", absent)).json()
        first_page = self.get(links.get("first", absent)).json()
        next_pagination = next_page.get("pagination", {})
        first_pagination = first_page.get("pagination", {})
        checks = {
            "the middle page answers 200": middle.status == 200,
            "the response carries a next relation": "next" in links,
            "the response carries a first relation": "first" in links,
            "the next relation resolves to page 3": next_pagination.get("page") == 3,
            "the next relation keeps page_size 2": next_pagination.get("page_size") == 2,
            "the next relation holds items": len(next_page.get("data", [])) >= 1,
            "the first relation resolves to page 1": first_pagination.get("page") == 1,
            "the first relation holds a whole page": len(first_page.get("data", [])) == 2,
        }
        return judge(
            checks,
            "page 2 of the collection linked next and first relations that answered the "
            "pages they named",
        )

    def ap_112(self) -> tuple[bool, str]:
        printer = self.ensure_printer()
        if not self.auth_enabled:
            raise NotTested(
                "authentication is disabled, so no §4.4 api_key resource can be created"
            )
        template_response, template = self.create_template("ap112")
        stock_response, stock = self.create_stock("ap112")
        profile_suffix = "ap112-profile"
        profile_id = self.identifier(profile_suffix)
        profile_response, _ = self.create_printer_profile(profile_suffix, printer)
        asset_response = self.upload_asset("palette.png", PALETTE_PNG.read_bytes(), "image/png")
        asset_id = str(asset_response.json().get("id", ""))
        render_response = self.submit_render_job({"template_id": template["id"]})
        render_id = str(render_response.json().get("id", ""))
        print_response = self.submit_print_job(
            {
                "document": template_document(self.identifier("ap112-print")),
                "printer_id": printer,
                "calibration_id": profile_id,
            }
        )
        print_id = str(print_response.json().get("id", ""))
        retrieved = {
            "template": self.get(f"{COLLECTION_PATH}/{template['id']}"),
            "stock": self.get(f"{STOCK_COLLECTION}/{stock['metadata']['id']}"),
            "calibration": self.get(f"{CALIBRATION_COLLECTION}/{profile_id}"),
            "asset": self.get(f"{ASSET_COLLECTION}/{asset_id}"),
            "render job": self.get(f"{JOB_COLLECTION}/{render_id}"),
            "print job": self.get(f"{PRINT_JOB_COLLECTION}/{print_id}"),
            "printer": self.get(f"{PRINTER_COLLECTION}/{printer}"),
        }
        checks: dict[str, bool] = {
            "the resources were created": all(
                response.status in (201, 202)
                for response in (
                    template_response,
                    stock_response,
                    profile_response,
                    asset_response,
                    render_response,
                    print_response,
                )
            )
        }
        for name, response in retrieved.items():
            body = response.json()
            checks[f"the {name} was retrieved"] = response.status == 200
            checks[f"the {name} carries id"] = bool(body.get("id"))
            checks[f"the {name} names its object"] = bool(body.get("object"))
            checks[f"the {name} carries created_at"] = is_timestamp(body.get("created_at"))
        key_response = self.post(
            "/v1/auth/api-keys", json_body={"name": f"conformance-{self.run_id}"}
        )
        key_body = key_response.json()
        if key_response.status == 201 and key_body.get("id"):
            self.track("api_keys", str(key_body["id"]))
        checks["the §4.4 api_key resource carries id, object and created_at"] = (
            key_response.status == 201
            and bool(key_body.get("id"))
            and bool(key_body.get("object"))
            and is_timestamp(key_body.get("created_at"))
        )
        self.put(f"{COLLECTION_PATH}/{template['id']}", json_body=template)
        replaced_body = self.get(f"{COLLECTION_PATH}/{template['id']}").json()
        checks["a replaced template reports updated_at"] = is_timestamp(
            replaced_body.get("updated_at")
        )
        if print_response.status == 202 and print_id:
            for _ in range(20):
                current = self.get(f"{PRINT_JOB_COLLECTION}/{print_id}").json()
                if current.get("status") != "queued" or current.get("updated_at"):
                    break
                time.sleep(0.1)
            if current.get("status") != "queued" or current.get("updated_at"):
                checks["a claimed print job reports updated_at"] = is_timestamp(
                    current.get("updated_at")
                )
        return judge(
            checks,
            "retrieved template, stock, calibration, asset, render job, print job and "
            "printer resources carried id, object and created_at; updated_at was reported "
            "on the replaced template and the progressed print job",
        )

    def ap_115(self) -> tuple[bool, str]:
        accepts = {"Accept": "application/json"}
        responses = {
            "404": self.get(
                f"{JOB_COLLECTION}/rnd_absent_{self.run_id}", headers=accepts
            ),
            "422": self.post(JOB_COLLECTION, json_body={}, headers=accepts),
        }
        checks = {
            f"the {named} error answers {named} as application/problem+json": (
                response.status == int(named) and is_problem(response)
            )
            for named, response in responses.items()
        }
        return judge(
            checks,
            "a 404 and a 422 with Accept: application/json answered as "
            "application/problem+json",
        )
