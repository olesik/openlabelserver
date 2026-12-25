# Specification Development Guide

How OpenLabelServer specifications are organized, changed and validated.

Published specifications define public behavior. The reference implementation
demonstrates those specifications. If implementation and specification disagree,
the specification wins until an accepted RFC changes it. Specifications are owned
by **Governance**; see [AGENTS.md](../../AGENTS.md).

## Specification set

| Specification | Normative document | Machine-readable contract | Examples |
|---------------|--------------------|---------------------------|----------|
| RenderSpec | [specification.md](../../specs/renderspec/specification.md) | [schema.json](../../specs/renderspec/schema.json) (JSON Schema Draft-07) | [examples/](../../specs/renderspec/examples/) |
| StockSpec | [specification.md](../../specs/stockspec/specification.md) | [schema.json](../../specs/stockspec/schema.json) (JSON Schema Draft-07) | [examples/](../../specs/stockspec/examples/) |
| CalibrationSpec | [specification.md](../../specs/calibrationspec/specification.md) | [schema.json](../../specs/calibrationspec/schema.json) (JSON Schema Draft-07) | [examples/](../../specs/calibrationspec/examples/) |
| REST API | [specification.md](../../specs/api/specification.md) | [openapi.yaml](../../specs/api/openapi.yaml) (OpenAPI 3.1.0) | [examples/](../../specs/api/examples/) |
| ConformanceSpec | [specification.md](../../specs/conformance/specification.md) | [schema.json](../../specs/conformance/schema.json) (report) and [ph_measurement_schema.json](../../specs/conformance/ph_measurement_schema.json) (physical measurements) | [examples/](../../specs/conformance/examples/) |

StockSpec and CalibrationSpec use YAML 1.2 as their canonical serialization and
MUST also accept equivalent JSON. RenderSpec uses JSON. Each domain schema
declares its own `$id`, such as
`https://openlabelserver.org/schemas/renderspec-v1.0.json`, and the version
fields (`renderspec`, `stockspec`, `calibrationspec`) are `"1.0"`.

The specification document and its machine-readable contract MUST agree. Update
both in the same change.

## Choose the change path

- **Editorial clarification or non-observable bug fix.** Open a
  [Specification Change issue](../../.github/ISSUE_TEMPLATE/specification_change.yml)
  and update the specification. An RFC is not required when the wording change
  does not change an observable outcome (ConformanceSpec §17).
- **New public behavior or a specification change.** Open a Specification
  Change issue or an RFC. Breaking specification changes, new public APIs or
  specification versions, multi-subsystem architectural decisions and changes
  to core principles require an RFC under [rfcs/](../../rfcs/README.md).
- **Implementation does not match a clear specification.** Fix the
  implementation and add a test. Do not change the specification to match the
  implementation. If the specification is wrong or ambiguous, change the
  specification first through the issue or RFC path.
- **Architectural decision.** Record significant accepted decisions as an ADR
  under [docs/adr/](../adr/README.md), following the existing context, decision
  and consequences structure.

RFCs follow the process in [rfcs/README.md](../../rfcs/README.md): copy
[RFC-0000-template.md](../../rfcs/RFC-0000-template.md) to
`RFC-NNNN-short-title.md`, open a pull request for discussion, address review,
then implement the accepted change. Add accepted RFCs to the status table in
[rfcs/README.md](../../rfcs/README.md).

## Change workflow

1. **Describe and classify the change.** State the motivation, affected
   specification, observable outcome and backward compatibility. For a REST API
   change, classify it as patch, minor, breaking or deprecation with
   [api-versioning.md](api-versioning.md). Breaking API changes require a new
   major URI prefix; the compatibility gate has no bypass flag.
2. **Update the specification document.** Use RFC 2119 keywords (`MUST`,
   `SHOULD`, `MAY`) for normative statements and keep the section structure and
   examples table accurate. Keep the scope owned by that specification; do not
   move layout rules into the API or printer-specific behavior into the UI.
3. **Update the contract.** Change the JSON Schema or OpenAPI contract together
   with the specification text. In ConformanceSpec, requirement IDs are
   permanent: never reuse or renumber an ID, update the Appendix A counts, and
   add an RFC when a requirement is added or made mandatory (ConformanceSpec
   §17). ConformanceSpec MUST NOT relax a `MUST` from a domain specification.
4. **Update examples and embedded snippets.** Add or update files under
   `specs/<specification>/examples/` and validate them against the schema. If a
   document embeds a `json` or `yaml` fence, map it in
   [scripts/validate_examples.py](../../scripts/validate_examples.py):
   - `EMBEDDED` for an exact copy or subset of an example file;
   - `INLINE_BLOCKS` for a snippet validated against an OpenAPI component schema;
   - `FRAGMENT_BLOCKS` for a key-by-key snippet validated against a published
     domain schema (add the schema to `SPEC_SCHEMAS` when needed);
   - `SCHEMA_BLOCKS` for a block validated in full against a schema file.

   This applies to `specs/*/specification.md`, `docs/**/*.md`, `rfcs/*.md` and
   the root `README.md`. Use `bash` or `text` for other code fences. An
   unmapped block, a stale mapping or an invalid example fails the validator.
5. **Update conformance and tests.** Add or update requirement checks, fixtures
   and unit tests where the change is observable. Requirement IDs in
   [ConformanceSpec](../../specs/conformance/specification.md) are the primary
   test identifiers. See [tests/conformance/README.md](../../tests/conformance/README.md)
   and [tests/README.md](../../tests/README.md). Change a conformance claim only
   when the suite and report support it; `scripts/check_claim.py` checks the
   published claim in [CONFORMANCE.md](../../CONFORMANCE.md). If a change
   intentionally changes golden output, republish the goldens with
   `tests/regression/publish.py`.
6. **Update documentation and changelog.** Update affected guides, examples,
   ADR or RFC status tables and the `[Unreleased]` section of
   [CHANGELOG.md](../../CHANGELOG.md). State whether the change affects the API,
   schema or runtime.

## Validation

Run the checks from the repository root after following
[setup.md](setup.md):

```bash
python3 scripts/validate_schemas.py
python3 scripts/validate_openapi.py
python3 scripts/validate_examples.py
python3 -m pytest -q tests/test_validate_examples.py
python3 scripts/check_openapi_compatibility.py --base-ref origin/main
python3 tests/conformance/runner.py
python3 scripts/check_claim.py
bash scripts/lint.sh
bash scripts/test.sh
git diff --check
```

Run `validate_openapi.py` and the OpenAPI compatibility gate for any change to
`specs/api/openapi.yaml`. Run the conformance runner and claim check for changes
that affect requirements or claims. Run `validate_schemas.py`,
`validate_examples.py` and `tests/test_validate_examples.py` for every schema,
example or embedded-document change. `bash scripts/test.sh` runs the schema,
OpenAPI, example, unit and conformance checks together; see
[setup.md](setup.md) for the tools and entry points.

## Review checklist

- [ ] An issue or accepted RFC covers the change and states backward
      compatibility.
- [ ] The specification document and its JSON Schema or OpenAPI contract agree.
- [ ] Examples validate, and every embedded `json` or `yaml` block is mapped in
      `scripts/validate_examples.py`.
- [ ] Requirement IDs stay stable; conformance tests, fixtures and the
      published claim match the behavior.
- [ ] REST API changes pass the OpenAPI compatibility gate and follow
      [api-versioning.md](api-versioning.md).
- [ ] Documentation, links and `CHANGELOG.md` are updated.
- [ ] No public interface is invented outside the specifications, RenderSpec
      remains the layout contract, and deterministic rendering is preserved.

## Related documents

- [CONTRIBUTING.md](../../CONTRIBUTING.md) — workflow, branches and pull request checklist
- [rfcs/README.md](../../rfcs/README.md) — when an RFC is required and its status
- [docs/adr/README.md](../adr/README.md) — Architecture Decision Records
- [api-versioning.md](api-versioning.md) — API versioning, deprecation and compatibility gate
- [setup.md](setup.md) — local environment, lint and test commands
- [specs/README.md](../../specs/README.md) — specification layout
- [ConformanceSpec](../../specs/conformance/specification.md) — requirements, profiles and claims
- [tests/conformance/README.md](../../tests/conformance/README.md) — conformance suite coverage
