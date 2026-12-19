#!/usr/bin/env python3
"""Fail on backward-incompatible changes to the published OpenAPI contract.

The check compares the current `specs/api/openapi.yaml` with a baseline revision
or file. It reports removed operations, parameters, request or response fields,
changed types, newly required request inputs, narrowed request constraints and
widened response values. Adding optional request fields, response fields and new
operations is compatible. A breaking change requires a new major URI prefix
(`/v2`) and a new published contract; see `docs/development/api-versioning.md`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "specs" / "api" / "openapi.yaml"
HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")


class CompatibilityError(RuntimeError):
    """The gate could not read or parse a specification."""


def load_document(path: Path) -> dict[str, Any]:
    """Load an OpenAPI YAML or JSON document from disk."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CompatibilityError(f"cannot read {path}: {exc}") from exc
    try:
        if path.suffix.lower() in (".yaml", ".yml"):
            data = yaml.safe_load(text)
        else:
            data = json.loads(text)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        raise CompatibilityError(f"cannot parse {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise CompatibilityError(f"{path} must contain an OpenAPI object")
    return data


def read_git_document(ref: str, path: Path = OPENAPI_PATH) -> dict[str, Any]:
    """Read the OpenAPI document at `ref` from git history."""

    try:
        relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        relative = path.as_posix()
    result = subprocess.run(
        ["git", "show", f"{ref}:{relative}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or "git show failed"
        raise CompatibilityError(f"cannot read {relative} at {ref!r}: {detail}")
    try:
        data = yaml.safe_load(result.stdout)
    except yaml.YAMLError as exc:
        raise CompatibilityError(f"cannot parse {relative} at {ref!r}: {exc}") from exc
    if not isinstance(data, dict):
        raise CompatibilityError(f"{relative} at {ref!r} must contain an OpenAPI object")
    return data


def _pointer(document: Mapping[str, Any], pointer: str) -> Any:
    if not pointer.startswith("#/"):
        return None
    node: Any = document
    for raw in pointer[2:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, Mapping) and token in node:
            node = node[token]
        elif isinstance(node, list):
            try:
                node = node[int(token)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return node


def _merge_schema(target: dict[str, Any], part: Mapping[str, Any]) -> None:
    for key, value in part.items():
        if key == "properties" and isinstance(value, Mapping):
            properties = target.setdefault("properties", {})
            if isinstance(properties, dict):
                properties.update(value)
        elif key == "required" and isinstance(value, list):
            required = list(target.get("required", []))
            for item in value:
                if item not in required:
                    required.append(item)
            target["required"] = required
        elif key == "allOf":
            continue
        elif key not in target:
            target[key] = value


def _resolve(node: Any, document: Mapping[str, Any], active: frozenset[str] = frozenset()) -> Any:
    if not isinstance(node, Mapping):
        return node
    if "$ref" in node and isinstance(node["$ref"], str):
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return dict(node)
        if ref in active:
            return {}
        target = _pointer(document, ref)
        if not isinstance(target, Mapping):
            return dict(node)
        merged = dict(target)
        for key, value in node.items():
            if key != "$ref":
                merged[key] = value
        return _resolve(merged, document, active | {ref})
    if isinstance(node.get("allOf"), list):
        merged: dict[str, Any] = {key: value for key, value in node.items() if key != "allOf"}
        for part in node["allOf"]:
            resolved = _resolve(part, document, active)
            if isinstance(resolved, Mapping):
                _merge_schema(merged, resolved)
        return merged
    return dict(node)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _types(schema: Mapping[str, Any]) -> set[str]:
    declared = schema.get("type")
    types: set[str] = set()
    if isinstance(declared, str):
        types.add(declared)
    elif isinstance(declared, list):
        types.update(str(item) for item in declared)
    if schema.get("nullable") is True:
        types.add("null")
    if not types:
        if "properties" in schema or "additionalProperties" in schema:
            types.add("object")
        elif "items" in schema:
            types.add("array")
    return types


def _compare_schema(
    old: Any,
    new: Any,
    old_document: Mapping[str, Any],
    new_document: Mapping[str, Any],
    location: str,
    context: str,
    problems: list[str],
) -> None:
    old_schema = _resolve(old, old_document)
    new_schema = _resolve(new, new_document)
    if not isinstance(old_schema, Mapping) or not isinstance(new_schema, Mapping):
        if old_schema != new_schema:
            problems.append(f"{location}: schema changed")
        return
    if old_schema == new_schema:
        return

    old_ref = old.get("$ref") if isinstance(old, Mapping) else None
    new_ref = new.get("$ref") if isinstance(new, Mapping) else None
    if isinstance(old_ref, str) and not old_ref.startswith("#/") and old_ref != new_ref:
        problems.append(f"{location}: schema reference changed from {old_ref!r} to {new_ref!r}")
        return

    old_types = _types(old_schema)
    new_types = _types(new_schema)
    if old_types != new_types:
        changed = False
        if context == "request":
            changed = not old_types.issubset(new_types)
        else:
            changed = not new_types.issubset(old_types)
        if changed:
            problems.append(
                f"{location}: type changed from {sorted(old_types)} to {sorted(new_types)}"
            )

    old_props = old_schema.get("properties") or {}
    new_props = new_schema.get("properties") or {}
    old_required = set(old_schema.get("required") or [])
    new_required = set(new_schema.get("required") or [])
    if isinstance(old_props, Mapping) and isinstance(new_props, Mapping):
        if context == "request":
            for name in sorted(new_required - old_required):
                problems.append(f"{location}: new required request property {name!r} was added")
            for name in sorted(old_props):
                if name not in new_props:
                    problems.append(f"{location}: request property {name!r} was removed")
                else:
                    _compare_schema(
                        old_props[name],
                        new_props[name],
                        old_document,
                        new_document,
                        f"{location}.{name}",
                        context,
                        problems,
                    )
        else:
            for name in sorted(old_required - new_required):
                problems.append(
                    f"{location}: response property {name!r} is no longer required"
                )
            for name in sorted(old_props):
                if name not in new_props:
                    problems.append(f"{location}: response property {name!r} was removed")
                else:
                    _compare_schema(
                        old_props[name],
                        new_props[name],
                        old_document,
                        new_document,
                        f"{location}.{name}",
                        context,
                        problems,
                    )

    if "items" in old_schema or "items" in new_schema:
        if "items" not in old_schema or "items" not in new_schema:
            problems.append(f"{location}: array item schema was added or removed")
        else:
            _compare_schema(
                old_schema["items"],
                new_schema["items"],
                old_document,
                new_document,
                f"{location}[]",
                context,
                problems,
            )

    old_enum = old_schema.get("enum")
    new_enum = new_schema.get("enum")
    if old_enum is not None or new_enum is not None:
        if not isinstance(old_enum, list) or not isinstance(new_enum, list):
            problems.append(f"{location}: enum was added or removed")
        else:
            old_values = {_canonical(value) for value in old_enum}
            new_values = {_canonical(value) for value in new_enum}
            if context == "request":
                removed = old_values - new_values
                if removed:
                    problems.append(
                        f"{location}: request enum values were removed: {sorted(removed)}"
                    )
            else:
                added = new_values - old_values
                if added:
                    problems.append(f"{location}: response enum values were added: {sorted(added)}")

    if "const" in old_schema or "const" in new_schema:
        if old_schema.get("const") != new_schema.get("const"):
            problems.append(f"{location}: const value changed")

    if old_schema.get("format") != new_schema.get("format"):
        problems.append(
            f"{location}: format changed from {old_schema.get('format')!r} to "
            f"{new_schema.get('format')!r}"
        )

    _compare_bounds(old_schema, new_schema, location, context, problems)
    _compare_alternatives(old_schema, new_schema, location, context, problems)
    _compare_additional_properties(
        old_schema, new_schema, old_document, new_document, location, context, problems
    )


def _compare_bounds(
    old: Mapping[str, Any],
    new: Mapping[str, Any],
    location: str,
    context: str,
    problems: list[str],
) -> None:
    for key in ("minimum", "exclusiveMinimum"):
        if key in old and key in new and old[key] != new[key]:
            broken = new[key] > old[key] if context == "request" else new[key] < old[key]
            if broken:
                problems.append(
                    f"{location}: {key} changed from {old[key]!r} to {new[key]!r}"
                )
    for key in ("maximum", "exclusiveMaximum"):
        if key in old and key in new and old[key] != new[key]:
            broken = new[key] < old[key] if context == "request" else new[key] > old[key]
            if broken:
                problems.append(
                    f"{location}: {key} changed from {old[key]!r} to {new[key]!r}"
                )
    for key in ("minLength", "minItems"):
        if key in old and key in new and old[key] != new[key]:
            broken = new[key] > old[key] if context == "request" else new[key] < old[key]
            if broken:
                problems.append(
                    f"{location}: {key} changed from {old[key]!r} to {new[key]!r}"
                )
    for key in ("maxLength", "maxItems"):
        if key in old and key in new and old[key] != new[key]:
            broken = new[key] < old[key] if context == "request" else new[key] > old[key]
            if broken:
                problems.append(
                    f"{location}: {key} changed from {old[key]!r} to {new[key]!r}"
                )
    for key in ("pattern", "multipleOf"):
        if old.get(key) != new.get(key):
            problems.append(f"{location}: {key} changed from {old.get(key)!r} to {new.get(key)!r}")
    if context == "request":
        # A constraint added to a request schema narrows what the server accepts.
        for key in (
            "minimum",
            "maximum",
            "exclusiveMinimum",
            "exclusiveMaximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
            "pattern",
            "multipleOf",
            "const",
        ):
            if key not in old and key in new:
                problems.append(f"{location}: request constraint {key!r} was added")


def _compare_alternatives(
    old: Mapping[str, Any],
    new: Mapping[str, Any],
    location: str,
    context: str,
    problems: list[str],
) -> None:
    for key in ("oneOf", "anyOf"):
        old_alternatives = old.get(key)
        new_alternatives = new.get(key)
        if old_alternatives is None and new_alternatives is None:
            continue
        if not isinstance(old_alternatives, list) or not isinstance(new_alternatives, list):
            problems.append(f"{location}: {key} was added or removed")
            continue
        old_values = [_canonical(value) for value in old_alternatives]
        new_values = [_canonical(value) for value in new_alternatives]
        if old_values == new_values:
            continue
        if context == "request":
            missing = [value for value in old_values if value not in new_values]
            if missing:
                problems.append(f"{location}: {key} request alternatives changed or were removed")
        else:
            problems.append(f"{location}: {key} response alternatives changed")


def _compare_additional_properties(
    old: Mapping[str, Any],
    new: Mapping[str, Any],
    old_document: Mapping[str, Any],
    new_document: Mapping[str, Any],
    location: str,
    context: str,
    problems: list[str],
) -> None:
    old_value = old.get("additionalProperties", True)
    new_value = new.get("additionalProperties", True)
    if old_value == new_value:
        return
    if context == "request" and old_value is not False and new_value is False:
        problems.append(f"{location}: request additionalProperties was restricted")
    if isinstance(old_value, Mapping) and isinstance(new_value, Mapping):
        _compare_schema(
            old_value,
            new_value,
            old_document,
            new_document,
            f"{location}.additionalProperties",
            context,
            problems,
        )


def _parameters(entries: Any, document: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    if not isinstance(entries, list):
        return result
    for entry in entries:
        parameter = _resolve(entry, document)
        if not isinstance(parameter, Mapping):
            continue
        name = parameter.get("name")
        location = parameter.get("in")
        if isinstance(name, str) and isinstance(location, str):
            result[(location, name)] = dict(parameter)
    return result


def _compare_parameters(
    old_operation: Mapping[str, Any],
    new_operation: Mapping[str, Any],
    old_path_item: Mapping[str, Any],
    new_path_item: Mapping[str, Any],
    old_document: Mapping[str, Any],
    new_document: Mapping[str, Any],
    label: str,
    problems: list[str],
) -> None:
    old_params = {
        **_parameters(old_path_item.get("parameters"), old_document),
        **_parameters(old_operation.get("parameters"), old_document),
    }
    new_params = {
        **_parameters(new_path_item.get("parameters"), new_document),
        **_parameters(new_operation.get("parameters"), new_document),
    }
    for key, old_param in sorted(old_params.items()):
        name = f"{key[0]} parameter {key[1]!r}"
        if key not in new_params:
            problems.append(f"{label}: {name} was removed")
            continue
        new_param = new_params[key]
        if not old_param.get("required", False) and new_param.get("required", False):
            problems.append(f"{label}: {name} became required")
        if "schema" in old_param or "schema" in new_param:
            _compare_schema(
                old_param.get("schema", {}),
                new_param.get("schema", {}),
                old_document,
                new_document,
                f"{label} {name}",
                "request",
                problems,
            )
    for key, new_param in sorted(new_params.items()):
        if key not in old_params and new_param.get("required", False):
            problems.append(f"{label}: new required {key[0]} parameter {key[1]!r} was added")


def _compare_operation(
    method: str,
    path: str,
    old_operation: Mapping[str, Any],
    new_operation: Mapping[str, Any],
    old_path_item: Mapping[str, Any],
    new_path_item: Mapping[str, Any],
    old_document: Mapping[str, Any],
    new_document: Mapping[str, Any],
    problems: list[str],
) -> None:
    label = f"{method.upper()} {path}"
    old_operation_id = old_operation.get("operationId")
    new_operation_id = new_operation.get("operationId")
    if old_operation_id and old_operation_id != new_operation_id:
        problems.append(
            f"{label}: operationId changed from {old_operation_id!r} to {new_operation_id!r}"
        )

    _compare_parameters(
        old_operation,
        new_operation,
        old_path_item,
        new_path_item,
        old_document,
        new_document,
        label,
        problems,
    )

    old_body = _resolve(old_operation.get("requestBody"), old_document)
    new_body = _resolve(new_operation.get("requestBody"), new_document)
    if old_body is not None:
        if new_body is None:
            problems.append(f"{label}: request body was removed")
        elif isinstance(old_body, Mapping) and isinstance(new_body, Mapping):
            if not old_body.get("required", False) and new_body.get("required", False):
                problems.append(f"{label}: request body became required")
            old_content = old_body.get("content") or {}
            new_content = new_body.get("content") or {}
            if isinstance(old_content, Mapping) and isinstance(new_content, Mapping):
                for media in sorted(old_content):
                    if media not in new_content:
                        problems.append(f"{label}: request media type {media!r} was removed")
                        continue
                    old_schema = (old_content[media] or {}).get("schema", {})
                    new_schema = (new_content[media] or {}).get("schema", {})
                    _compare_schema(
                        old_schema,
                        new_schema,
                        old_document,
                        new_document,
                        f"{label} request {media}",
                        "request",
                        problems,
                    )
    elif new_body is not None and isinstance(new_body, Mapping) and new_body.get("required", False):
        problems.append(f"{label}: a required request body was added")

    old_responses = _resolve(old_operation.get("responses"), old_document) or {}
    new_responses = _resolve(new_operation.get("responses"), new_document) or {}
    if isinstance(old_responses, Mapping) and isinstance(new_responses, Mapping):
        for status in sorted(old_responses, key=str):
            if status not in new_responses:
                problems.append(f"{label}: response {status} was removed")
                continue
            old_response = _resolve(old_responses[status], old_document)
            new_response = _resolve(new_responses[status], new_document)
            if not isinstance(old_response, Mapping) or not isinstance(new_response, Mapping):
                continue
            old_headers = old_response.get("headers") or {}
            new_headers = new_response.get("headers") or {}
            if isinstance(old_headers, Mapping) and isinstance(new_headers, Mapping):
                for header_name in sorted(old_headers):
                    if header_name not in new_headers:
                        problems.append(
                            f"{label} response {status}: header {header_name!r} was removed"
                        )
                        continue
                    old_header = _resolve(old_headers[header_name], old_document)
                    new_header = _resolve(new_headers[header_name], new_document)
                    if isinstance(old_header, Mapping) and isinstance(new_header, Mapping):
                        _compare_schema(
                            old_header.get("schema", {}),
                            new_header.get("schema", {}),
                            old_document,
                            new_document,
                            f"{label} response {status} header {header_name}",
                            "response",
                            problems,
                        )
            old_content = old_response.get("content") or {}
            new_content = new_response.get("content") or {}
            if isinstance(old_content, Mapping) and isinstance(new_content, Mapping):
                for media in sorted(old_content):
                    if media not in new_content:
                        problems.append(
                            f"{label} response {status}: media type {media!r} was removed"
                        )
                        continue
                    old_schema = (old_content[media] or {}).get("schema", {})
                    new_schema = (new_content[media] or {}).get("schema", {})
                    _compare_schema(
                        old_schema,
                        new_schema,
                        old_document,
                        new_document,
                        f"{label} response {status} {media}",
                        "response",
                        problems,
                    )


def check_compatibility(
    base: Mapping[str, Any], current: Mapping[str, Any]
) -> list[str]:
    """Return human-readable breaking changes from `base` to `current`."""

    problems: list[str] = []
    old_paths = base.get("paths") or {}
    new_paths = current.get("paths") or {}
    if isinstance(old_paths, Mapping) and isinstance(new_paths, Mapping):
        for path in sorted(old_paths):
            if path not in new_paths:
                problems.append(f"path {path!r} was removed")
                continue
            old_item = _resolve(old_paths[path], base)
            new_item = _resolve(new_paths[path], current)
            if not isinstance(old_item, Mapping) or not isinstance(new_item, Mapping):
                continue
            for method in HTTP_METHODS:
                if method not in old_item:
                    continue
                if method not in new_item:
                    problems.append(f"operation {method.upper()} {path} was removed")
                    continue
                old_operation = _resolve(old_item[method], base)
                new_operation = _resolve(new_item[method], current)
                if isinstance(old_operation, Mapping) and isinstance(new_operation, Mapping):
                    _compare_operation(
                        method,
                        path,
                        old_operation,
                        new_operation,
                        old_item,
                        new_item,
                        base,
                        current,
                        problems,
                    )
    return problems


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    base_group = parser.add_mutually_exclusive_group()
    base_group.add_argument(
        "--base-ref",
        help="git revision holding the previous OpenAPI contract (default: origin/main)",
    )
    base_group.add_argument(
        "--base-file",
        type=Path,
        help="file holding the previous OpenAPI contract",
    )
    parser.add_argument(
        "--current",
        type=Path,
        default=OPENAPI_PATH,
        help="current OpenAPI contract (default: specs/api/openapi.yaml)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        current = load_document(args.current)
        if args.base_file is not None:
            baseline_name = str(args.base_file)
            base = load_document(args.base_file)
        else:
            ref = args.base_ref or "origin/main"
            baseline_name = ref
            base = read_git_document(ref, args.current)
    except CompatibilityError as exc:
        print(f"OpenAPI compatibility check failed: {exc}", file=sys.stderr)
        return 2

    problems = check_compatibility(base, current)
    if problems:
        for problem in problems:
            print(f"BREAKING: {problem}", file=sys.stderr)
        print(
            f"OpenAPI compatibility check failed: {len(problems)} breaking change(s) "
            f"against {baseline_name}. A breaking change requires a new major URI prefix "
            "and contract; see docs/development/api-versioning.md.",
            file=sys.stderr,
        )
        return 1
    print(f"OpenAPI contract is backward compatible with {baseline_name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
