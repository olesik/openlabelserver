# API Versioning and Deprecation Policy

This policy explains how OpenLabelServer versions its REST API, announces
deprecations, and releases compatible changes. The normative requirements are
[API specification §3](../../specs/api/specification.md#3-versioning) and the
published [OpenAPI contract](../../specs/api/openapi.yaml). If this document and
the specification disagree, the specification wins.

The policy applies to `backend/main.py`, `specs/api/openapi.yaml`,
`specs/api/specification.md`, the API documentation, and every client-facing
package released from this repository. It is owned by the **Backend** subsystem
with review from **Governance** when a specification change needs an RFC.

## Version identifiers

| Identifier | Example | Meaning |
|------------|---------|---------|
| URI prefix | `/v1/` | Major API compatibility boundary. Every resource path carries it. |
| API version | `1.0` | `MAJOR.MINOR` exposed in `X-API-Version` and `GET /v1/info`. |
| OpenAPI `info.version` | `1.0.0` | `MAJOR.MINOR.PATCH` of the published contract; its `MAJOR.MINOR` equals the API version. |
| `API_VERSION` in `backend/main.py` | `1.0` | Server constant that supplies `X-API-Version` and `/v1/info`. |
| Release tag | `v0.1.0` | Repository release tag in `vMAJOR.MINOR.PATCH` form. |
| Domain version | `renderspec: "1.0"` | RenderSpec, StockSpec and CalibrationSpec carry their own version fields. |

The URI major prefix is the compatibility boundary. A breaking change to the
published API requires a new major prefix (`/v2`) and a new OpenAPI contract.
It does not change the meaning of an existing `/v1` operation.

The OpenAPI `info.version`, `API_VERSION`, and `X-API-Version` values move
together. During a minor API change, the patch component of `info.version` may
move independently, but `MAJOR.MINOR` must equal `API_VERSION`. The release
metadata script reads `API_VERSION` and puts it in the release notes.

## Change classification

| Change | Class | Rule |
|--------|-------|------|
| Clarify a description, fix an example, or add documentation without changing accepted inputs or produced outputs | Patch | Allowed in a patch release. The compatibility gate stays green. |
| Add an operation under `/v1`, add an optional request field, add a new response field, add an optional parameter, or add a new `2xx` or error response that does not change an existing one | Minor | Allowed. Clients must tolerate unknown JSON response properties per API §2. |
| Remove or rename a path, method, operation id, parameter, header, or status code | Breaking | Requires `/v2`. |
| Remove a request or response property, change its type or format, make an optional request input required, or add a required request input | Breaking | Requires `/v2`. |
| Tighten a request constraint, remove an accepted request enum value, widen a response type or constraint, add a response enum value, or change a response `oneOf`/`anyOf` alternative | Breaking | Requires `/v2`. |
| Mark an operation or field deprecated and add its replacement documentation | Deprecation | Not a breaking change when the operation and field still work. Follow the deprecation process below. |

The published OpenAPI contract is the source of truth for the machine-readable
shape. Client tolerance of unknown response properties does not permit a client
to ignore a changed existing property or a new value of an existing enum.

## OpenAPI compatibility gate

Every pull request, push to `main`, and release tag runs the breaking-change
gate:

```bash
python3 scripts/check_openapi_compatibility.py --base-ref origin/main
```

The **OpenAPI Compatibility** CI job compares `specs/api/openapi.yaml` with the
pull request's base branch, or with the previous commit on a push. The gate
resolves local `$ref` and `allOf` definitions, compares paths, operations,
parameters, request bodies, responses, headers and schemas, and exits non-zero
when it finds a breaking change. A local comparison against a file uses
`--base-file PATH`; comparing with the same file is a useful sanity check:

```bash
python3 scripts/check_openapi_compatibility.py \
  --base-file specs/api/openapi.yaml \
  --current specs/api/openapi.yaml
```

The gate has no bypass flag. A breaking change must be proposed as a new major
API version: add the replacement contract under a new major URI prefix such as
`/v2`, keep the `/v1` contract working through its deprecation window, and point
the gate at the new baseline when the old major is retired. The policy follows
API §3.2: breaking changes require a new major prefix, not an edit to the
existing `/v1` contract.

## Deprecation lifecycle

1. **Announce.** Mark the endpoint or field `deprecated: true` in the OpenAPI
   contract. The OpenAPI `description` must name the replacement and explain
   how to migrate. Record the deprecation in `CHANGELOG.md` and the release
   notes.
2. **Signal at runtime.** A response that uses a deprecated endpoint or field
   must set the `Deprecation` response header (API §3.4, RFC 8594), and should
   set the `Sunset` header to the planned removal date. The API, OpenAPI and
   release notes state the same replacement and sunset date.
3. **Keep working.** The deprecated endpoint or field must continue to
   function for at least one minor release cycle after the announcement, as
   API §3.4 requires. The project also keeps it working until the announced
   `Sunset` date. Do not remove it in the release that announces it.
4. **Remove only through a major boundary.** Removing the endpoint or field
   from a published major version is a breaking change. Publish the new major
   prefix (`/v2`), update the OpenAPI contract and release notes, and retire
   the old major only after its deprecation window and sunset date. An
   emergency security removal still follows the new-major path, or the
   specification process changes the rule first through an accepted RFC.

A field is deprecated in the OpenAPI schema with `deprecated: true`; an
operation is deprecated with `deprecated: true` at the operation object. The
replacement remains part of the published contract and must be tested before
the old behavior is removed. Deprecation does not relax the compatibility gate:
the old operation, field and accepted values remain until the major version
retires them.

## Release connection

Release tags use `vMAJOR.MINOR.PATCH`, and `CHANGELOG.md` must contain a
non-empty section for the release version. The **Release** workflow runs
`scripts/release_metadata.py`, which rejects an invalid tag or missing
changelog section and writes release notes that state the API version and carry
the changelog section. When that section is longer than GitHub's release body
limit, the notes keep the opening entries and point at `CHANGELOG.md` for the
rest. It runs the OpenAPI compatibility gate against the previous release tag
before it builds images.

The workflow builds the `app` target of the `backend` and `frontend`
Dockerfiles and the `stub` target of the `renderer` and `printing` Dockerfiles,
which the backend runs in its own process, and pushes each image to GitHub
Container Registry with the release version and `latest` tags. Each image job records its OCI
digest. The publish job creates a source archive, copies the OpenAPI contract,
writes `SHA256SUMS` and `release-manifest.json` with the file checksums and
image digests, and attaches those files to the GitHub release. See
[README.md](../../README.md#releases) and
[docker/README.md](../../docker/README.md#releases) for release steps and image
names.

## Change checklist

- [ ] The change is classified as patch, minor, breaking, or deprecation.
- [ ] `specs/api/openapi.yaml` and `specs/api/specification.md` are updated
      together when the public contract changes.
- [ ] The OpenAPI compatibility gate passes against the base branch.
- [ ] Deprecations name the replacement, set `deprecated: true` in OpenAPI,
      carry runtime headers, and give a sunset plan.
- [ ] Breaking changes use a new major prefix and keep the old major working
      through its deprecation window.
- [ ] `CHANGELOG.md`, API documentation, examples and conformance tests cover
      the change.
- [ ] Release metadata and checksums are generated by the release workflow;
      no checksum or release asset is edited by hand.
