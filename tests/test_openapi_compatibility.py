"""Tests for the OpenAPI breaking-change gate."""

from __future__ import annotations

import copy
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_openapi_compatibility as gate  # noqa: E402

OPENAPI_PATH = ROOT / "specs" / "api" / "openapi.yaml"


def _document(
    *,
    paths: dict[str, Any] | None = None,
    schemas: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": "Test API", "version": "1.0.0"},
        "paths": paths or {},
        "components": {"schemas": schemas or {}},
    }


def _operation(
    *,
    operation_id: str = "getThing",
    request_schema: dict[str, Any] | None = None,
    response_schema: dict[str, Any] | None = None,
    parameters: list[dict[str, Any]] | None = None,
    deprecated: bool = False,
) -> dict[str, Any]:
    operation: dict[str, Any] = {
        "operationId": operation_id,
        "responses": {
            "200": {
                "description": "OK",
                "content": {
                    "application/json": {
                        "schema": response_schema
                        or {
                            "type": "object",
                            "properties": {"ok": {"type": "boolean"}},
                        }
                    }
                },
            }
        },
    }
    if deprecated:
        operation["deprecated"] = True
    if request_schema is not None:
        operation["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": request_schema}},
        }
    if parameters is not None:
        operation["parameters"] = parameters
    return operation


def _paths(operation: dict[str, Any]) -> dict[str, Any]:
    return {"/things": {"post": operation}}


def _problems(base: dict[str, Any], current: dict[str, Any]) -> list[str]:
    return gate.check_compatibility(base, current)


def test_the_published_contract_is_compatible_with_itself() -> None:
    document = gate.load_document(OPENAPI_PATH)

    assert _problems(document, copy.deepcopy(document)) == []


def test_removing_an_operation_or_path_is_breaking() -> None:
    operation = _paths(_operation())
    operation["/things"]["delete"] = _operation(operation_id="deleteThing")
    with_delete = _document(paths=operation)
    without_delete = _document(paths=_paths(_operation()))

    problems = _problems(with_delete, without_delete)
    assert any("DELETE /things was removed" in problem for problem in problems)

    without_path = _document(paths={})
    problems = _problems(_document(paths=_paths(_operation())), without_path)
    assert any("path '/things' was removed" in problem for problem in problems)


def test_adding_a_new_operation_and_optional_request_field_is_compatible() -> None:
    request = {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}},
    }
    base = _document(paths=_paths(_operation(request_schema=request)))
    changed = copy.deepcopy(request)
    changed["properties"]["description"] = {"type": "string"}
    current_paths = _paths(_operation(request_schema=changed))
    current_paths["/other"] = {"get": _operation(operation_id="getOther")}

    assert _problems(base, _document(paths=current_paths)) == []


def test_a_new_required_request_property_is_breaking() -> None:
    request = {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}},
    }
    base = _document(paths=_paths(_operation(request_schema=request)))
    changed = copy.deepcopy(request)
    changed["required"].append("description")
    changed["properties"]["description"] = {"type": "string"}
    current = _document(paths=_paths(_operation(request_schema=changed)))

    problems = _problems(base, current)
    assert any("new required request property 'description'" in problem for problem in problems)


def test_removing_a_request_property_or_response_field_is_breaking() -> None:
    request = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "note": {"type": "string"}},
    }
    response = {
        "type": "object",
        "required": ["id", "ok"],
        "properties": {"id": {"type": "string"}, "ok": {"type": "boolean"}},
    }
    base = _document(
        paths=_paths(_operation(request_schema=request, response_schema=response))
    )
    changed_request = {"type": "object", "properties": {"name": {"type": "string"}}}
    changed_response = {
        "type": "object",
        "required": ["ok"],
        "properties": {"id": {"type": "string"}, "ok": {"type": "boolean"}},
    }
    current = _document(
        paths=_paths(_operation(request_schema=changed_request, response_schema=changed_response))
    )

    problems = _problems(base, current)
    assert any("request property 'note' was removed" in problem for problem in problems)
    assert any("response property 'id' is no longer required" in problem for problem in problems)


def test_removing_a_response_property_is_breaking() -> None:
    response = {
        "type": "object",
        "properties": {"id": {"type": "string"}, "ok": {"type": "boolean"}},
    }
    base = _document(paths=_paths(_operation(response_schema=response)))
    changed = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    current = _document(paths=_paths(_operation(response_schema=changed)))

    problems = _problems(base, current)
    assert any("response property 'id' was removed" in problem for problem in problems)


def test_changing_a_property_type_is_breaking() -> None:
    base = _document(
        paths=_paths(
            _operation(
                request_schema={
                    "type": "object",
                    "properties": {"count": {"type": "integer"}},
                }
            )
        )
    )
    current = _document(
        paths=_paths(
            _operation(
                request_schema={
                    "type": "object",
                    "properties": {"count": {"type": "string"}},
                }
            )
        )
    )

    problems = _problems(base, current)
    assert any("type changed" in problem and "count" in problem for problem in problems)


def test_request_constraints_may_relax_and_must_not_tighten() -> None:
    relaxed_base = _document(
        paths=_paths(
            _operation(
                request_schema={
                    "type": "object",
                    "properties": {
                        "count": {"type": "integer", "minimum": 5, "maxLength": 20}
                    },
                }
            )
        )
    )
    relaxed_current = _document(
        paths=_paths(
            _operation(
                request_schema={
                    "type": "object",
                    "properties": {
                        "count": {"type": "integer", "minimum": 1, "maxLength": 30}
                    },
                }
            )
        )
    )
    assert _problems(relaxed_base, relaxed_current) == []

    tightened = _document(
        paths=_paths(
            _operation(
                request_schema={
                    "type": "object",
                    "properties": {
                        "count": {"type": "integer", "minimum": 6, "maxLength": 10}
                    },
                }
            )
        )
    )
    problems = _problems(relaxed_base, tightened)
    assert any("minimum changed" in problem for problem in problems)
    assert any("maxLength changed" in problem for problem in problems)


def test_response_constraints_may_narrow_and_must_not_widen() -> None:
    base = _document(
        paths=_paths(
            _operation(
                response_schema={
                    "type": "object",
                    "properties": {"id": {"type": "string", "maxLength": 20}},
                }
            )
        )
    )
    narrowed = _document(
        paths=_paths(
            _operation(
                response_schema={
                    "type": "object",
                    "properties": {"id": {"type": "string", "maxLength": 10}},
                }
            )
        )
    )
    widened = _document(
        paths=_paths(
            _operation(
                response_schema={
                    "type": "object",
                    "properties": {"id": {"type": "string", "maxLength": 30}},
                }
            )
        )
    )

    assert _problems(base, narrowed) == []
    assert any("maxLength changed" in problem for problem in _problems(base, widened))


def test_removed_request_enum_values_and_added_response_enum_values_are_breaking() -> None:
    request = {"type": "object", "properties": {"kind": {"type": "string", "enum": ["a", "b"]}}}
    response = {"type": "object", "properties": {"kind": {"type": "string", "enum": ["a"]}}}
    base = _document(
        paths=_paths(_operation(request_schema=request, response_schema=response))
    )
    changed_request = copy.deepcopy(request)
    changed_request["properties"]["kind"]["enum"] = ["a"]
    changed_response = copy.deepcopy(response)
    changed_response["properties"]["kind"]["enum"] = ["a", "b"]
    current = _document(
        paths=_paths(
            _operation(request_schema=changed_request, response_schema=changed_response)
        )
    )

    problems = _problems(base, current)
    assert any("request enum values were removed" in problem for problem in problems)
    assert any("response enum values were added" in problem for problem in problems)


def test_parameter_removal_and_a_new_required_parameter_are_breaking() -> None:
    base = _document(
        paths=_paths(
            _operation(
                parameters=[
                    {"name": "page", "in": "query", "schema": {"type": "integer"}},
                ]
            )
        )
    )
    removed = _document(paths=_paths(_operation(parameters=[])))
    added_required = _document(
        paths=_paths(
            _operation(
                parameters=[
                    {"name": "page", "in": "query", "schema": {"type": "integer"}},
                    {
                        "name": "tenant",
                        "in": "header",
                        "required": True,
                        "schema": {"type": "string"},
                    },
                ]
            )
        )
    )

    assert any("query parameter 'page' was removed" in p for p in _problems(base, removed))
    assert any(
        "new required header parameter 'tenant' was added" in p
        for p in _problems(base, added_required)
    )


def test_marking_an_operation_deprecated_is_compatible() -> None:
    base = _document(paths=_paths(_operation()))
    current = _document(paths=_paths(_operation(deprecated=True)))

    assert _problems(base, current) == []


def test_all_of_and_local_references_are_resolved() -> None:
    base = _document(
        paths=_paths(
            _operation(
                response_schema={"$ref": "#/components/schemas/Thing"},
            )
        ),
        schemas={
            "Thing": {
                "allOf": [
                    {"$ref": "#/components/schemas/Timestamps"},
                    {"type": "object", "properties": {"name": {"type": "string"}}},
                ]
            },
            "Timestamps": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
            },
        },
    )
    current = copy.deepcopy(base)
    del current["components"]["schemas"]["Timestamps"]["properties"]["id"]

    problems = _problems(base, current)
    assert any("response property 'id' was removed" in problem for problem in problems)


def test_the_cli_writes_a_success_message_and_returns_one_for_breaking_changes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _document(paths=_paths(_operation()))
    current = copy.deepcopy(base)
    del current["paths"]["/things"]["post"]
    current["paths"]["/things"]["get"] = _operation(operation_id="getThings")
    base_path = tmp_path / "base.yaml"
    current_path = tmp_path / "current.yaml"
    base_path.write_text(yaml.safe_dump(base), encoding="utf-8")
    current_path.write_text(yaml.safe_dump(current), encoding="utf-8")

    assert gate.main(["--base-file", str(base_path), "--current", str(base_path)]) == 0
    assert "backward compatible" in capsys.readouterr().out

    assert gate.main(["--base-file", str(base_path), "--current", str(current_path)]) == 1
    captured = capsys.readouterr()
    assert "BREAKING: operation POST /things was removed" in captured.err
    assert "docs/development/api-versioning.md" in captured.err


def test_the_cli_reports_a_missing_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert gate.main(["--base-file", str(tmp_path / "missing.yaml")]) == 2
    assert "cannot read" in capsys.readouterr().err
