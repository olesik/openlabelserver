# Conformance Suite

Executable checks for the requirements in [ConformanceSpec v1.0](../../specs/conformance/specification.md).

Each case names a requirement ID, a document, and the expected outcome. The suite
enforces the published JSON Schemas plus the semantic rules a schema cannot
express, so a specification change that weakens a rule breaks the suite.

## Current coverage

| Area | Requirement IDs | Status |
|------|-----------------|--------|
| Common rules | `CN-101`–`CN-106` | Covered |
| RenderSpec parser and coordinates | `CN-102`, `CN-105`, against `renderer/` | Covered |
| RenderSpec | `RS-101`–`RS-117` (structural and semantic) | Covered |
| StockSpec | `SS-101`–`SS-103`, `SS-105`–`SS-111`, `SS-114`, `SS-119` | Covered |
| Layout engine | `SS-104`, `SS-113`, `SS-115`, `SS-118`, `RS-118`, against `renderer/layout.py` | Covered |
| Label clipping | `SS-112`, `RT-104`, against `renderer/clip.py` | Covered |
| Page placement | `RT-101`, `RT-102`, against `renderer/layout.py` | Covered |
| Data binding | `RB-101`–`RB-104`, `RT-105`, `RT-106`, against `renderer/binding.py` | Covered |
| Composition | `RT-107`–`RT-112`, `RT-117`, against `renderer/composition.py` | Covered |
| Object primitives | `RT-103`, `RT-113`–`RT-116`, `RT-118`, against `renderer/objects.py`, `renderer/renderspec.py` and `renderer/layout.py` | Covered |
| Renderer output | `RS-119`, `RO-101`–`RO-114`, `DT-101`–`DT-109`, against `renderer/output.py`, `renderer/fonts.py`, `renderer/svg.py`, `renderer/pdf.py`, `renderer/postscript.py`, [qr_reader.py](qr_reader.py), [barcode_reader.py](barcode_reader.py) and the [golden artifacts](../regression/) | Covered and claimed as `CP-RND` |
| CalibrationSpec | `CS-101`–`CS-112`, `CS-118`, `CS-120`, `CS-121` | Covered |
| Calibration engine (`CP-CE`) | `CS-113`–`CS-117`, `CS-119`, `CS-122`, against `printing/calibration.py` | Covered |
| Report format | `CR-1`–`CR-7` | Covered |
| REST API (`AP`, `AR`, `AQ`) | `AP-101`–`AP-112`, `AP-115`, `AR-101`–`AR-114`, `AR-115`, `AR-116`, `AJ-101`, `AJ-102`, `AJ-104`–`AJ-108`, `AQ-101`–`AQ-104`, against `backend/` | Claimed; the service has the two system endpoints, a credential layer when `OPENLABEL_AUTH` configures one, the stored templates, stocks, calibrations and assets resources, the render job resource, the print job resource, the stateless validate operation and, when `OPENLABEL_AUTH` configures credentials, the §4.3 token and §4.4 API-key operations under `/v1/auth`, so `CP-API` is claimed ([CONFORMANCE.md](../../CONFORMANCE.md)); `AP-114` is reported not-applicable with its reason and `AJ-103` is the claim's recorded limitation, while `AP-113` binds a client, belongs to `CP-CLI` (RFC-0007) and is in no claimed profile. `AP-101` runs the requirement's published verification — `GET /v1/templates` succeeds under the prefix and no unversioned `/templates` does — and `AP-105` asserts the `type` URI of all six statuses its verification names — `400`, `401`, `403`, `404`, `409` and `422`. `AR-101` exercises all seven template operations against the SQLite-backed catalog; `AR-102` requires `409` for a replace whose document names another identity, `AR-103` for a duplicate create, and `AR-106` for a schema-invalid body, which must leave the catalog unchanged. `AQ-101` requires validate to answer `200` for the document's own id and `409 conflict` for another, to create nothing, and to leave a template stored at the path id unread and unmodified. `AP-110` seeds 127 templates and checks the collection's arithmetic where it can be wrong — `page=3&page_size=50` is 27 items on page 3 of 3 with no next page, the defaults are 20 items over 7 pages, every page reports its own neighbours, walking all seven pages repeats no id, and a `page` or `page_size` outside the §6.1 bounds is a `400`. `AP-111` asserts the §6.3 `Link` relations: page 2 of 3 carries `rel="next"` and `rel="first"`, and each target answers the page it names at the same page size. `AR-104` stores a stock and a calibration profile and requires `409` for a duplicate create and for a replace whose path names another identity, with the stored documents unchanged. `AR-105` uploads a PNG through the required `multipart/form-data` `file` field, requires `201` with a server-generated `ast_` id, downloads the content and compares it with the bytes sent, and requires an `image/gif` upload to be rejected with `422`. `AR-107` to `AR-110` submit a render job and require `202` with an opaque `rnd_` id, `422` with `missing-template-or-document` for neither or both of `template_id` and `document`, `422` for an `output.format` the schema does not publish, and a queried job whose status is one of the five the section names. `AQ-102` uploads once under an `Idempotency-Key`, repeats the upload under the same key and requires the stored `201`, the same body with the same `ast_` id and url and one asset, then sends other bytes under that key and requires `409`. `AP-108` requires an anonymous read to answer `401` with the §4.7 challenge and a viewer create to answer `403`; `AP-109` requires a valid Bearer token beside an invalid API key to succeed and an invalid Bearer token beside the administrator's API key to answer `401`. `AJ-107` stores a template whose uploaded asset is named on another host and requires the stored source to be the API asset URI the upload published, that URI to serve the uploaded bytes, and the external URL and base64 forms to be stored as sent; a render job of a template drawing that upload completes with the 2 x 2 picture embedded and painted in its artifact; `AJ-101`, `AJ-102` and `AJ-104` drive the render queue and require the artifact's page and painted records to be the named stock's, the inline stock to be discarded, and both pipelines to refuse an effective document the schema rejects; `AR-115` drives the store to `completed` and compares the download with the bytes the job holds, under the format's media type, while a job without one must answer no file; `AQ-103` repeats a render and a print submission under one key and requires the stored `202` with the same id and one job each, a changed body under that key a `409`, and the same body without a key a second job; `AR-116` drives the render queue one job at a time and requires the completed job's download, while a job whose document fails validation ends `failed` with the §5.5 `error` on its resource; `AR-112` answers discovery with a fixture queue, requires it to be listed and retrievable by id with the capabilities it publishes, and requires a calibration profile stored against that queue to name the id the listing published. `AR-113` requires a print job naming a `printer_id` discovery never reported to answer `422` with `printer-not-found` on that field and to queue nothing, while the discovered printer is accepted; `AR-114` requires two profiles tied at the same precedence to make an unnamed submission a `422` `ambiguous-calibration-profile` and the same body naming one of them to be accepted queued with it, so no selection ran beside the explicit id; `AP-107` requires one fixture per §5.4 business code, the fifth (`stock-translation-failed`) being a stock the catalog holds from before its documents were validated, because no valid StockSpec translates into geometry RenderSpec rejects; `AP-112` requires `id`, `object` and `created_at` on a retrieved resource of every kind the §8 routes publish and on the §4.4 key, with `updated_at` where the moment is known; `AP-115` requires a `404` and a `422` asked for `application/json` to be answered as `application/problem+json` |
| Pipeline and physical (`PL`, `PH`) | `PL-101`–`PL-103`, `PH-101`–`PH-105`, against `backend/`, `renderer/` and the PH measurement record | Claimed as `CP-PIPE`; `PL-*` execute and `PH-*` report `not-tested` with reason `no printer available` when no printer measurement record is supplied |

`RO-111` compares the published goldens under
[tests/regression/](../regression/) byte for byte: a base-14 stock label, a
document that sets text in a registered face, a raster document carrying a JPEG
whole and a paletted PNG, and a multi-page stock grid whose records overflow the
first page. The check verifies the committed files against
their manifest, re-renders each document and reports the observed byte count and
SHA-256 against the published one. It then renders every artifact with
Ghostscript and requires the PostScript one to paint where the PDF of the same
document paints, because byte-identical output can still be a page no
interpreter draws; `OPENLABEL_GS` selects the executable when it is not on
`PATH`, and CI installs it.

A second `RO-111` case reads the raster golden's paletted picture down to the
pixel. Its samples are table indices, so a wrong `Decode` paints every index as
entry 0 while still producing stable bytes and a stable digest. The case
rasterizes both published artifacts and reads the colour painted in each
quadrant of the picture's 2 x 2 grid, requiring the palette entry the source
declares, so neither the regression nor a republished golden with the wrong
`Decode` can pass.

A third `RO-111` case reads the multi-page golden page by page in both writers.
`golden_pages.json` carries five records over a 2 x 2 grid, so record E starts a
second page and the three frames after it stay empty. The PDF declares two
pages, paints records A to D in the first page's content stream and E alone in
the second; the PostScript declares two pages, puts A to D before the first
`showpage` and E alone before the second. A writer that dropped the page break,
kept the first page's labels on every page or painted an empty frame fails.

`RO-108` renders a 25 mm `qrcode` at each error-correction level to both
artifacts, rasterizes each at 600 dpi and decodes the symbol back from its
pixels with [qr_reader.py](qr_reader.py) — an ISO/IEC 18004 reader that finds the
finder and timing patterns, reads both format-information copies (level and
mask), unmasks the data area and parses the byte-mode segment. It shares no
table with `renderer/qrcode.py` and reads the single-block versions 1 and 2. The
content, the level, the 25 x 25 module grid and the painted extent within
`0.1` mm must all come back.

The reader also evaluates the block's Reed-Solomon syndromes at every generator
root and requires them zero, and the case checks the degree it evaluated for
each level. It then flips one module of the first error codeword in the `M`
symbol: the data codewords still decode, so only a syndrome can reject it, and
the case requires exactly that (`S0` nonzero) — a misplaced, missing or damaged
error block cannot pass unnoticed.

`RO-107` renders one `barcode` per symbology — `code128`, `code39`, `ean13`,
`ean8`, `upca`, `upce`, `itf`, `codabar` and the stacked `pdf417` — to both
artifacts, rasterizes each at 600 dpi and decodes it back from its pixels with
[barcode_reader.py](barcode_reader.py). The reader fits every element of a scan
line to one module grid, inverts the standard's published pattern tables and
computes its own check digits (modulo 10 and modulo 103), so a wrong bar or a
missing character cannot pass. For `pdf417` it reads every row's start and stop
pattern and codewords, recovers the column, row and error-correction level from
the row indicators, decompacts the byte mode and requires every Reed-Solomon
syndrome to be zero. Each symbol must decode to the payload its symbology prints
— the EAN/UPC check digits are expected back — and paint its declared box within
`0.1` mm.

`RO-103` draws an SVG asset from the RenderSpec Section 7.2.1 profile — a rect, a
circle and a stroked path in a `0 0 20 10` viewBox — and requires the plan to
carry a fill and a stroke and no picture, the artwork to cover its declared
box, and the PDF and PostScript artifacts to carry path operators with no image
XObject or `image` operator. `RO-113` draws two assets outside the profile, one
with a `text` element and one with a gradient reference, and requires each to be
reported by name with no artifact produced.

`RO-114` renders one 80 x 60 mm document carrying every object kind the two
backends write differently — a `code128` with its caption, a `pdf417` stacked
across its rows, a 20 mm `qrcode`, a JPEG and an indexed PNG, SVG artwork, and a
run set in a registered face — to both formats, rasterizes both with one
interpreter at 300 dpi and requires pixel-identical output. The run reaches the
Type 42 font PostScript embeds whole against the subset PDF embeds, and the
stacked symbol reaches the framed rows a single row of bars would not; both lie
outside the picture boxes, so the cross-platform job compares them by value.
Each object's declared box must also carry ink, so an artifact that paints
nothing on both sides cannot agree with itself into a pass. Ghostscript previously compared the
two backends only for the three golden documents, and only their painted
extents at that.

The case runs on one platform, so it cannot see another platform's pixels.
[export_cross_format_rasters.py](../../scripts/export_cross_format_rasters.py)
re-renders the same document and writes the two PNGs with a `digests.json`
holding the SHA-256 of each one's pixels, the interpreter that drew it and the
boxes of the pictures it decoded; each CI job uploads that directory. The
**Cross-Platform Rasters** job downloads both and
[compare_cross_format_rasters.py](../../scripts/compare_cross_format_rasters.py)
recomputes each digest from the uploaded PNG — a digest that does not describe
its file fails — and requires the Linux and Windows rasters to agree. Both must
name the same Ghostscript version, and it reports the two when they do not. The
artifacts are compared too: each export publishes both artifacts' byte count and
SHA-256, the gate recomputes them from the `page.pdf` and `page.ps` beside each
manifest, and it requires each manifest to describe its own artifact and the two
platforms to have written the same bytes, because that byte identity is what
leaves the interpreter's picture decoding as the only difference left to
explain. Every pixel outside a picture's box must match, allowing only the few a
build may round differently, so a moved bar, module, glyph or SVG subpath fails. A
picture's box is compared by the ink it carries instead: a picture's decoded and
resampled pixels are the interpreter's, and the Linux and Windows builds of one
version differed in 68,940 pixels inside the JPEG and at the indexed PNG's edges
while the barcode, QR code and SVG were pixel-identical.

`RT-118` renders a 40 x 12 mm `code128` and an `ean8` with their caption defaults
and reads the plan's single text run: its content, 2.1167 mm em size, em-box top
at `y + 12.5` mm and centre line at `x + 20` mm must match the section, and
`draw_text: false` must paint no run.

`SS-116`, `SS-117`, `SS-120` and `CS-110` need an API server or a common rule, and
are deferred with the profiles that own them. `PH-101` to `PH-105` need a physical
printer and a measuring device; the suite reads the record the published procedure
produces from the file `OPENLABEL_PH_RECORD` names, and reports each case as
`not-tested` with reason `no printer available` when that variable is unset.

### Requirements that cannot be observed yet

`AJ-103` asks for a StockSpec that is valid and still translates into an invalid
RenderSpec. API §9.2.1 maps ten fields one for one, and the two schemas constrain
every one of them identically: `page.width`, `page.height`, `stock.width`,
`stock.height` and the two pitches are `exclusiveMinimum 0`, `rows` and `columns`
are integers of at least `1`, and the two margins are `minimum 0`. StockSpec's own
rules are stricter still, since a pitch is at least the label it repeats and the
grid must fit inside the page. The translation copies values without transforming
them, so every valid StockSpec translates into geometry RenderSpec accepts and no
document a client can store reaches the code.

The decision, recorded here rather than as an RFC: `AJ-103` stays open for the
reason above, and no claimed profile reports it as `not-tested` — the runner lists
only claimed profiles there. An RFC would have to propose a specification
change and there is none to propose — the requirement is vacuous under v1.0
rather than wrong, and a stock a client must be unable to express would add a
failure mode instead of closing a gap. No issue is filed for it:
[CHECKLIST.md](../../CHECKLIST.md) and this file are where `AJ-103` has been
recorded. It becomes observable, and its fixture becomes a valid StockSpec, when a
change makes the mapping lossy or the constraint sets diverge: a field §9.2.1
starts to compute rather than copy (a pitch derived from the page, a unit
conversion), a newly mapped field whose RenderSpec constraint is stricter, or a
relaxed StockSpec bound on a field RenderSpec still limits. That change arrives as
an RFC against the specification that owns it, with the fixture in the same change.

The code's answer — a `422` carrying `stock-translation-failed` — is exercised from
the catalog-held fixture the rules below describe, and that pass is evidence about
the response and not about `AJ-103`: it does not show a valid StockSpec reaching
the code, and it is not counted as if it did.

`AP-113` is not executed here. It binds an API client to tolerate unknown response
properties and undocumented headers; since [RFC-0007](../../rfcs/RFC-0007-ap-113-is-a-client-requirement.md)
sets `CP-API`'s `AP` range explicitly without it and gives it to `CP-CLI`, it is in
no profile this suite claims and the report carries no entry for it. Asserting that
this suite's test client ignores an extra property would say nothing about the
server under test, so the suite does not claim `CP-CLI` either.

`AP-114` is conditional rather than unobservable: it binds a server only when that
server enforces rate limiting, which this implementation does not, so the report
carries `not-applicable` and its reason (`CR-4`). The §18 rate-limit fixture has
nothing to exercise for the same reason.

## Layout

```text
tests/conformance/
├── cases.json              Declared cases: requirement, document, expected outcome
├── runner.py               In-process case runner, checks and claim audit
├── report.py               Shared Section 16 report builder and CR-1–CR-7 validator
├── pipeline_cases.py       In-process CP-PIPE checks against backend/ and renderer/
├── measurement_cases.py    PH-101–PH-105 record checks shared by both runners
├── ph_helper.py            PH record builder, validator and CalibrationSpec suggester
├── outcomes.py             NotTested outcome carrying the CR-5 reason
├── http_runner.py          Black-box HTTP runner CLI for CP-API and CP-PIPE
├── http_client.py          Stdlib HTTP/multipart transport used by http_runner.py
├── http_support.py         Fixtures, credentials, polling, PDF/PPM helpers
├── http_checks_protocol.py CN-* and AP-* HTTP checks
├── http_checks_resources.py AR-* HTTP checks
├── http_checks_jobs.py     AJ-* and AQ-* HTTP checks
├── http_checks_pipe.py     PL-* and PH-* HTTP checks
├── mutations.py            Named renderer breakages that the cases must catch
├── rules.py                Schema plus semantic checks, one rule per requirement ID
├── qr_reader.py            ISO/IEC 18004 reader for the RO-108 raster check
├── barcode_reader.py       ISO/IEC 15417/16388/15420/16390/16389/15438 readers for RO-107
└── fixtures/
    ├── renderspec/{valid,invalid}/
    ├── stockspec/{valid,invalid}/
    └── calibrationspec/{valid,invalid}/
```

Cases point at the published examples under `specs/*/examples/` where one exists,
so the examples are checked by CI in the same pass.

## Running

```bash
python3 tests/conformance/runner.py               # all cases, one line each
python3 tests/conformance/runner.py --filter SS   # only SS-* requirements
python3 tests/conformance/runner.py --json        # ConformanceSpec report
OPENLABEL_PH_RECORD=specs/conformance/examples/ph_measurement_record.json \
  python3 tests/conformance/runner.py --filter PH # check a physical measurement record
```

The runner exits non-zero if any case fails and prints the requirement, the
fixture and the observed result. It runs from `scripts/test.sh`, so the
**Specification Tests** workflow covers it on every push and pull request.

## PH measurement helper

`ph_helper.py` turns raw PH readings into a record that passes
`specs/conformance/ph_measurement_schema.json` and checks the medians, scale
errors, feed spread and results against the samples. It also suggests a valid
CalibrationSpec profile from the calibration-before medians:

```bash
python3 tests/conformance/ph_helper.py raw_readings.json \
  --record ph_measurement_record.json \
  --profile suggested_calibration.json
```

Raw readings have the record metadata plus the raw sample arrays; derived
medians, `y_spread_mm` and `results` are recomputed. The helper fills the
published fixture digest and a UTC timestamp when they are omitted. The profile
uses the inverse of the measured offset, scale and skew: `offset` negates the
medians, `scale` is `100.0 / median length` on each axis and `rotation.angle` is
`-median skew_deg`. The suggestion is a starting correction, so apply it and
verify the residual with `PH-105`.

The helper work is pinned by `tests/test_ph_helper.py`, and the procedure is
described in [specs/conformance/ph-measurement.md](../../specs/conformance/ph-measurement.md#7-building-a-record-and-suggesting-a-calibrationspec-profile).

## Black-box HTTP runner

`http_runner.py` tests any OpenLabelServer-compatible server from a base URL and
credentials. It imports no backend, renderer or FastAPI test client: every check
sends HTTP requests and writes the ConformanceSpec §16 report for `CP-API` and
`CP-PIPE`, validated against the schema and CR-1 to CR-7 before it is written.

```bash
python3 tests/conformance/http_runner.py \
  --base-url http://127.0.0.1:8000 \
  --api-key ols_admin_key --bearer admin-token \
  --viewer-bearer viewer-token \
  --report conformance-report.json
```

The same values can come from `OPENLABEL_BASE_URL`, `OPENLABEL_API_KEY`,
`OPENLABEL_BEARER`, `OPENLABEL_USERNAME`/`OPENLABEL_PASSWORD`,
`OPENLABEL_VIEWER_API_KEY`, `OPENLABEL_VIEWER_BEARER` and
`OPENLABEL_VIEWER_USERNAME`/`OPENLABEL_VIEWER_PASSWORD`. A `--username` and
`--password` pair is exchanged with `POST /v1/auth/token` when authentication is
enabled. A viewer credential is needed only for the role and `403` checks; those
checks report `not-tested` with that reason when it is absent. When the server
reports authentication disabled, credential-enforcement checks report
`not-tested` rather than failing an unconfigured layer.

A `--run-id` prefix keeps created resource ids unique; the runner deletes every
template, stock, calibration, asset and API key it created, and cancels pending
jobs, in a `finally` block. `--timeout` bounds both per-request waits and job
polling. `--report PATH` writes the JSON report to a file (otherwise it goes to
stdout) and the process exits non-zero only when a requirement reports `fail`.

Printer-dependent checks use a printer already listed or one returned by
`POST /v1/printers/discover`; when CUPS is unavailable they report `not-tested`
with that reason. `PL-103` rasterizes the round-label PDF with Ghostscript to
probe the corners; when Ghostscript is absent (`OPENLABEL_GS` or `gs`), it
reports `not-tested`. `PH-101` to `PH-105` use the same measurement-record
checks and `OPENLABEL_PH_RECORD` variable as the in-process suite.

`CP-PIPE` inherits the `CP-RND` and `CP-CE` requirement lists by profile rule 2.
The HTTP runner reports those renderer-internal and calibration-engine entries as
`not-tested` with the reason that they need in-process or artifact evidence it
does not collect. `AJ-103` is unreachable through valid StockSpec documents and
`PL-101` needs pipeline instrumentation, so both carry their reasons; `AP-114` is
`not-applicable` unless the server enforces rate limiting.

## Section 18 fixture coverage

ConformanceSpec Section 18 lists the negative fixtures the suite MUST publish. Each
RenderSpec item maps to one file under `fixtures/renderspec/invalid/` and, where a
case asserts the rejection, to that case:

| §18 RenderSpec item | Fixture | Case |
| :--- | :--- | :--- |
| invalid version | `version_1_1.json` | `RS-101` |
| invalid `id` | `id_invalid.json` | `RS-102` |
| zero page dimension | `page_zero_width.json` | `RS-103` |
| stock missing a pitch | `stock_missing_pitch.json` | `RS-104` |
| `rows: 0` | `stock_rows_zero.json` | `RS-104` |
| duplicate layer ids | `duplicate_layer_id.json` | `RS-111` |
| duplicate object ids in one layer | `duplicate_object_id.json` | `RS-111` |
| unresolved `asset_id` | `missing_asset_reference.json` | `RS-112` |
| `type: "star"` | `object_type_unknown.json` (its first object is a literal `star`) | `RS-110` |
| `circle` without `r` | `circle_without_radius.json` | `RS-110` |
| `"none"` used as a text color | `color_none_on_text.json` | `RS-108` |
| unknown property | `unknown_property.json` | `RS-115` |
| NaN coordinate | `nonfinite_coordinate.json` (a literal `NaN` on `objects[].x`) | `RS-118` / `CN-101` |
| `align` without `width` | `text_align_without_width.json` | `RT-115` (the case parses this file) |

The other areas are published too, with two entries that are not documents:

| §18 area | Where it lives |
| :--- | :--- |
| StockSpec, all eleven items | `fixtures/stockspec/invalid/`, one file each; the conflicting inline stock is `AJ-102`, which builds the template-and-`stock_id` request rather than a single document |
| CalibrationSpec, all eight items | `fixtures/calibrationspec/invalid/`, one file each (`scope_invalid.yaml` carries `scope: sheet`) |
| API, all items but the last | `api_cases.py` cases (`AP-105`–`AP-112`, `AR-105`, `AJ-105`): each is a request, not a document, so it is built by its case |
| API, `rate-limited` (`429`) | **not published**: the service enforces no rate limit, so `AP-114` is `not-applicable` and a `429` fixture would assert a status nothing produces |
| RFC-0001, all items | `AQ-101`–`AQ-104`: validate success, identity mismatch and no `404`; asset replay, replay with changed bytes and the same bytes without a key; job replay, replay with changed body and the same body without a key |

## The suite audits its own claim

Before it runs a case, `runner.py` checks the bookkeeping the claim rests on and
exits non-zero if any of these is true:

- a requirement of a claimed profile has neither a case in `cases.json` nor a
  reason in `NOT_TESTED_REASONS` or `NOT_APPLICABLE_REASONS`;
- a case names a check that no module registers, so it would assert nothing while
  looking executed;
- a requirement has both a case and a recorded reason, so one of them is stale;
- a conditional reason in `PRINTER_NOT_TESTED_REASONS` has no case, or a
  requirement carries both a conditional and a static reason;
- a reason names a requirement that no claimed profile contains.

Without this gate a requirement can leave `cases.json` and the claim still prints,
and a renamed check becomes a name nothing resolves. The reason tables remain the
place to record a requirement the suite cannot execute; the audit only requires
that every requirement of a claimed profile is either executed or explained.

The claim itself is checked too. `scripts/check_claim.py` reads
[CONFORMANCE.md](../../CONFORMANCE.md)'s claimed-profile table, its "not claimed"
sentence, its results table and its counts, and compares them with the §3 profile
table, `PROFILE_REQUIREMENTS`, the static and conditional reason tables, and the
report the run wrote when `--report` names it. A profile that leaves the runner or
the table, a result row that loses its requirement or gains one, a status that
contradicts the reason table, and a count that no longer matches all fail
`scripts/test.sh`.

[ROADMAP.md](../../ROADMAP.md) is checked the same way, because it restates the
claim in three places: the conformance status row, the v1.0 milestone and the
items the Tech Debt table defers. The status row's claimed profiles must be the
runner's, its count word must match, and no profile it calls unclaimed or defers
may be one the suite claims; a checked milestone that names a profile the runner
does not claim, or a requirement the reason tables record as unobservable, fails
too. Without this the roadmap is the one place the claim can go stale, which is
how it kept claiming `CP-API` after the suite had stopped claiming it. The
deferred table's harness row is compared with `MUTATIONS` as well: the private
attributes it lists are the ones the mutation table patches, so a mutation that
replaces a new attribute — `postscript._type42` was the last — fails the gate
until the row names it.

[CHECKLIST.md](../../CHECKLIST.md) restates the claim and its counts without a
table, so `scripts/check_claim.py` reads its Conformance section sentence by
sentence: the profiles it runs and claims, its count of `not-tested` requirements
and the ids behind it, its `not-applicable` id, the requirement it records as a
limitation, the renderer families it lists and the profiles it leaves open each
have to agree with `PROFILE_REQUIREMENTS` and both reason tables. Without that the
checklist could keep saying four requirements are untested after one gained a
case, or keep calling a profile open after the runner claimed it.

[CONFORMANCE.md](../../CONFORMANCE.md)'s own prose is read past its tables. The
Environments section describes CI, so the cases it says the determinism job runs,
the runners it names and the raster artifacts it says each platform uploads are
read back from `.github/workflows/test.yml`, and the **Cross-Platform Rasters** job
must need both platforms: a job, runner or artifact that changes fails the gate
until the section says what CI now does. The Limitations section explains the
requirements the suite cannot execute, so each bullet's labelled requirement must
be recorded with the status the bullet states, and no limitation may name a
profile or requirement family the suite claims. CHECKLIST.md's asides outside its
Conformance section are read the same way: a requirement it calls untested or
not-applicable, or puts outside the claimed set while a claimed profile contains
it, fails the gate. Counts that record the past, such as the older changelog
entries ROADMAP's deferred table quotes, stay prose.

[ROADMAP.md](../../ROADMAP.md)'s Current Status is read the same way: its phase line
and each status row name files, so each claim is read back from the tree. The
governance row is held to the files it calls complete, a published row to the
specification whose title states its version and the schema beside it, the
implementation row to the directories it names and a frontend that counts as
started only when `frontend/` gains a source tree or a manifest that declares one,
and the Docker/CI row to the compose files and workflows it calls complete and to
no release workflow while it calls the pipeline pending. A phase line that names a
profile the suite claims, promises a printer while a claimed `PH-*` requirement
exists, or calls the frontend unstarted after it started fails, and so does a status
row the gate does not know. The wave range and each row's account of what the code
does stay prose: a wave completing is a planning decision, not a file.

`mutations.py` keeps the cases honest. It applies eight named renderer breakages
— a group's matrix, its opacity and its visibility ignored, a creation timestamp
written into the PDF, one font subset cached across documents, the PostScript
writer leaving out the first bar it paints, its Type 42 font pointing a glyph at
`.notdef`, and its `pdf417` losing one stacked row, all three of which `RO-114`
catches because only that backend's page is then incomplete — and requires the
case that owns each property to pass unbroken, then fail with a detail that
names the breakage. `scripts/test.sh` runs it, so a case that stops being able to
fail fails the build instead of reporting the same `pass` whether the renderer
honours the requirement or not.

```bash
python3 tests/conformance/mutations.py            # every mutation
python3 tests/conformance/mutations.py --filter alpha
```

`CONFORMANCE_REPORT` makes `scripts/test.sh` write the `--json` report as it
runs, and CI publishes that file as the **`conformance-report`** artifact of the
Specification Tests workflow, including when cases fail. `scripts/conformance_summary.py`
turns the same file into the run's job summary: one row per claimed profile with
its pass, fail and not-tested counts, so the profile status is on the run page.

```bash
CONFORMANCE_REPORT=conformance-report.json bash scripts/test.sh
```

### Report output

`--json` prints a report in the Section 16 format of ConformanceSpec v1.0 and
suppresses the per-case lines:

```json
{
  "conformance": "1.0",
  "profiles": ["CP-RS", "CP-ST", "CP-CAL"],
  "implementation": {"name": "OpenLabelServer published specifications", "version": "1.0"},
  "specifications": {"renderspec": "1.0", "stockspec": "1.0", "calibrationspec": "1.0"},
  "suite": {"name": "openlabelserver-conformance", "version": "1.0.0"},
  "environment": {
    "os": "linux",
    "arch": "x86_64",
    "runtime": "python 3.12.3",
    "suite_commit": "9f1c2abd4e6f5a0b7c8d9e0f1a2b3c4d5e6f7a8b",
    "zlib": "1.3.1"
  },
  "results": [
    {"requirement": "RS-101", "status": "pass", "details": "2 case(s) passed"},
    {"requirement": "SS-116", "status": "not-tested", "reason": "StockSpec to RenderSpec translation belongs to the API profile"}
  ],
  "summary": {"total": 96, "passed": 92, "failed": 0, "not_applicable": 0, "not_tested": 4},
  "generated_at": "2026-11-15T00:00:00Z"
}
```

`environment` also names the suite commit (from `GITHUB_SHA`, else `git rev-parse HEAD`, else `unknown`) and the zlib build it deflated with, because a digest that differs between two environments cannot be explained without them.

The suite claims `CP-RS`, `CP-ST`, `CP-CAL`, `CP-CE`, `CP-RND`, `CP-API` and
`CP-PIPE`, and the claim itself is published in [CONFORMANCE.md](../../CONFORMANCE.md).
`CP-PIPE` includes the `CP-RND` and `CP-CE` requirements by claim rule 2; its
`PL-101`–`PL-103` cases execute, while `PH-101`–`PH-105` report `not-tested` with
reason `no printer available` when `OPENLABEL_PH_RECORD` names no measurement
record. `CP-CLI` is not claimed, because the repository ships no API client.

`DT-102` compares two operating systems against one published output: the
artifacts under [tests/regression/](../regression/) are the bytes a reference
environment produced, the Specification Tests job renders them on `ubuntu-latest`,
the determinism job does the same on `windows-latest`, and each run's result names
the platform it compared. The goldens set `output.compress: false`, so the
comparison covers the uncompressed path — deflate output can differ between zlib
builds, which is why the compressed artifacts stay unpinned. `DT-108` is `CS-119`'s
engine comparison in the determinism family, and `DT-109` reads the painted strings
back to check they follow the declared layer and object order. `results` holds one entry per requirement of
every claimed profile — a failing case yields `fail` with the observed details, an
executed requirement `pass`, a requirement in a claimed profile that the suite does
not execute `not-tested` with the reason it is deferred, a case that reports
`not-tested` with its reason when the hardware it needs is absent (as `PH-101` to
`PH-105` do without `OPENLABEL_PH_RECORD`), or `not-applicable` with its reason
where the requirement's own text is conditional (`CR-4`), as `AP-114` is.

A report must cover a whole profile, so `--json` cannot be combined with
`--filter`; the runner rejects that combination instead of emitting a partial
report. Before printing, the report is validated against `CR-1`–`CR-7`
(version, profile completeness, status values, reasons, failure details,
summary consistency, ISO 8601 timestamp) and the run exits non-zero if it does
not hold. The `CR-1` case exercises the same builder and validator.

## Fixture rules

- One invalid fixture per rule, so a failure names a single requirement.
- A case may assert the exact rule (`expect_rule`) and the reported location
  (`expect_path`). A `reject` case is judged on its errors and an `accept` case
  on its warnings, so a RECOMMENDED warning is asserted by accepting the
  document and naming its rule. A path must equal the diagnostic's path exactly,
  never appear in its message, so a location bug cannot hide behind the text.
- A fixture that cannot be written through a resource is stored through the catalog
  and says so in the case, as the `stock-translation-failed` fixture is.
- `fixtures/renderspec/invalid/nonfinite_coordinate.json` intentionally contains
  a bare `NaN` token. Strict JSON cannot express a non-finite number, and the
  fixture exists to exercise `CN-101`; Python's `json` module accepts it.
- Valid fixtures satisfy every rule the suite implements, so an accepted
  document also proves the rules do not over-reject.

## Adding a case

1. Add the fixture under the matching `valid/` or `invalid/` directory.
2. Add an entry to `cases.json` with the requirement ID, the `spec` kind
   (`renderspec`, `stockspec` or `calibrationspec`), and `expect`.
3. Run the suite; a new semantic rule belongs in `rules.py` with its requirement
   ID as the diagnostic's `requirement`.
