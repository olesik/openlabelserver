# Frontend

Vue 3 web interface for OpenLabelServer.

## Responsibilities

- Label editor and live preview
- Asset, stock, printer and calibration profile management
- Calibration wizard
- Print job management

The UI must not contain printer-specific rendering logic. All layout is defined through RenderSpec.

## Status

Wave 6 (Frontend) per [MILESTONES.md](../MILESTONES.md). The application shell
is in place: Vite, Vue 3, Vue Router and the header navigation. The jobs screen
lists render jobs, submits one, links a completed job's output and opens each
job on its own page, and the preview screen submits one and shows the file it
rendered. The library screen
lists the stored templates, opens one in the editor, exports one as JSON and
imports a JSON document, the assets screen lists,
uploads, downloads and deletes the stored assets, the printers screen lists
the discovered printer queues, reads their capabilities and refreshes discovery,
the calibration wizard screen lists the stored calibration profiles and walks
through storing or replacing one, and the print jobs screen lists print jobs,
submits one, reads one job's details and cancels a pending job. The jobs list,
the per-job render job page and an open print job details panel read pending
jobs again after each answer until they finish.

## Development

```bash
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173
npm test         # shell, route, API client, jobs, render job, print jobs, preview, library, assets, stocks, printers, calibrations and editor screen tests
npm run build    # dist/
npm run test:browser   # every screen in the built bundle, in Chromium (see below)
```

## API access

The browser calls the REST API under `/v1` (API Spec §2.2). The Vite dev server
forwards that prefix to the backend named by `VITE_API_URL`, which defaults to
`http://127.0.0.1:8000`. The built app does the same in its container:
`scripts/frontend_server.py` forwards `/v1` to `OLS_API_URL`, which
`docker/docker-compose.yml` sets to `http://backend:8000`. The app and the API
then share one origin, so the browser's cross-origin rule does not apply and no
backend change is needed.

`src/api/client.js` is the only module that speaks to the API:

```js
import { request } from "../api/client.js";

const page = await request("/render-jobs", { query: { page: 1 } });
await request("/render-jobs", { method: "POST", body: submission });
```

A rejected request throws `ApiProblem`, built from the RFC 9457 problem document
API Spec §5.1 requires. It carries `status`, `type`, `title`, `detail`, `instance`
and the §5.3 `errors` entries, each with a `field` and a `message`. Show `detail`
and those messages; do not replace them with a generic failure.

## Render jobs

`src/views/JobsView.vue` is the jobs screen. It reads one page of
`GET /v1/render-jobs` at a time and tables each job's id, status, output format
and creation time; the job id links to that job's page at `/jobs/<job_id>`. The
form submits `POST /v1/render-jobs` with the template id
and output format it names, then reads page one again, so the row on screen is
the one the server stored. A rejected request shows the problem document's
`detail` and its `errors`.

A page is the §6.2 envelope's, not the screen's: Previous and Next are offered
when `pagination.has_previous` and `has_next` say so, and the screen says which
page of how many it shows. A `status` choice in the filter reads page one of
that status through the §8.7 `status` parameter; it offers the five statuses the
section defines. A job that is still `queued` or `processing` has a Cancel
button, which is `DELETE /v1/render-jobs/{job_id}` — the operation the server
answers with the cancelled job — and the screen then reads the page again, so
the status shown is the one the server recorded. A job the server refuses to
cancel shows its `409` detail, and a page that came back empty while earlier
pages hold jobs is read again from the page before it, so a cancel that empties
the page does not claim the catalog is empty.

While the page holds a `queued` or `processing` job, the screen reads that page
again through `GET /v1/render-jobs` one second after each answer until no pending
job remains. An automatic read keeps the table on screen instead of showing the
reading line; a read the server refuses stops the automatic reads and shows the
problem, and leaving the screen stops them too. Refresh reads the page at once.

A completed job links to `/v1/render-jobs/{job_id}/output`, the operation API
Spec §8.7 publishes, or to the `output_url` the job gave when it published one.
The link is built by `url()` in `src/api/client.js`, so the download is the file
the server rendered and not a second render, and the file name is the job id and
its format's usual extension. The link needs the dev proxy above, like every
other API call. The backend's job resource publishes no `output_url` today — the
contract makes the field optional — so the screen falls back to the operation.

`src/views/RenderJobView.vue` is the per-job page at `/jobs/<job_id>`. It reads
`GET /v1/render-jobs/{job_id}` (API §8.7) and shows the job's id, status,
progress, template, stock, output format and DPI, creation, update and completion
times, failure and output SHA-256; a field the resource omits shows a dash. A
completed job, or one with `output_url`, links Download to the output operation
or `output_url` with the same file name rule the jobs list uses, and the page
shows `None yet` otherwise. A `queued` or `processing` job has a Cancel button
that sends `DELETE /v1/render-jobs/{job_id}`, shows
`Cancelled <id>. The server now reports <status>.` and displays the job the
server answered with; a refused cancel shows its `409` detail and keeps the job.
While the job is `queued` or `processing`, the page reads
`GET /v1/render-jobs/{job_id}` again one second after each answer until the job
is completed, failed or cancelled. An automatic read keeps the fields on screen;
a refused read stops the automatic reads and shows the problem document's
`detail` and `errors`, and leaving the page ignores an answer still on its way.
Refresh reads the job at once.

`tests/renderJob.test.js` mounts the page at `/jobs/<id>` and pins every field,
the dashes for omitted fields, the PostScript download through §8.7, Cancel for
`queued` and `processing` only, a failed job's error, a refused cancel, a failed
read read again on Refresh, and a pending job read again until it finishes, kept
visible while the automatic read runs, and stopped on refusal or when the page is
left. `tests/jobs.test.js` pins the job link from the jobs list and the list's
automatic reads while a job is pending. The browser smoke test opens
`/jobs/rnd_missing` against the stub API, which answers the `404` problem.

## Print jobs

`src/views/PrintJobsView.vue` is the Print Management screen at `/print-jobs`,
linked from the header as **Print jobs**. It reads one page of
`GET /v1/print-jobs` at a time (API §8.8) with the same §6.2 pager the jobs
screen uses and tables each job's id, status, printer id, template id, stock id,
calibration id, copies, progress, failure, creation time and actions. A field
the resource omits shows a dash rather than a guess. The Status choice offers
the six print job statuses — `queued`, `rendering`, `printing`, `completed`,
`failed` and `cancelled` — and reads page one of the status chosen; a status
that matches nothing says so. An empty catalog says so, and a rejected read
shows the problem document's `detail` and `errors` until Refresh reads the page
again.

The submission form states the fields of `PrintJobCreateRequest` (API §8.8):
`template_id` and `printer_id` are required, `stock_id` and `calibration_id` are
optional, and `copies` is a whole number of at least 1 that defaults to 1. It
refuses an empty or patterned id the schema does not accept and copies outside
that bound before sending anything, and leaves an empty optional id out of the
body so the server selects or uses no profile. The screen submits a stored
template and offers no inline `document` or `data` list. On `202` it shows
`Submitted <id> with status <status>.` and reads page one again, where the server
lists the job. A refused submission shows the problem's `detail`, each `errors`
entry with its `code` when present, and, for `ambiguous-calibration-profile`
(API §5.4), the tied ids from `context.profiles` as `Tied profiles: ...`.

Each row has a Details button, which reads `GET /v1/print-jobs/{job_id}`
(API §8.8) and shows the status, progress, printer, template, stock, calibration,
copies, creation time, update time, completion time and failure under the table.
Close closes the panel, and a newer press or Close ignores an older answer still
on its way. While the open job is `queued`, `rendering` or `printing`, the panel
reads `GET /v1/print-jobs/{job_id}` again one second after each answer until the
job is completed, failed or cancelled. Close, a newer Details press, a filter
change, a submission, a cancel of that job and leaving the screen stop the
automatic reads. An automatic read keeps the panel on screen, and a refused read
stops the automatic reads and shows the server's problem. A job that is `queued`,
`rendering` or `printing` also has a Cancel button, which sends
`DELETE /v1/print-jobs/{job_id}` and shows `Cancelled <id>. The server now reports
<status>.`, then reads the current page again; a page that came back empty while
earlier pages hold jobs is read from the page before it. A finished job offers no
Cancel, and a refused cancel shows the server's `409` detail.

`tests/printJobs.test.js` mounts the screen against a mocked `fetch` and pins the
table columns and dashes, the empty catalog, paging, the step back from an empty
page, the status filter and its six statuses, the full and minimal submissions,
the copies and id refusals, the refused submission with its code and tied
profiles, the Details panel and its stale-answer guard, a refused Details read,
a pending Details read again until the job finishes while the panel stays on
screen, stopping after Close or leaving the screen and on a refused read, Cancel
for the three pending statuses, a refused cancel, the step back after a cancel
empties the page, and a failed read with Refresh. The browser smoke test opens
`/print-jobs` against the stub API, which answers an empty print job list.

## Library

`src/views/LibraryView.vue` lists the templates the server stores. It reads one
page of `GET /v1/templates` at a time (API §8.3) and tables each template's name,
id, page size, object count and the time it was last stored, with the same §6.2
pager the jobs screen uses: Previous and Next follow `has_previous` and
`has_next`, and the screen says which page of how many it shows. An empty
catalog says so, and a read the server rejected shows the problem document's
`detail` and its `errors` until Refresh reads the page again.

Each row links to the editor at `/editor?template=<id>`. The editor reads that
query when the screen opens and reads that template, so a stored template is
reached from this screen rather than by copying an id.

Export JSON reads the row's template through `GET /v1/templates/{template_id}`
(API §8.3) and saves its `document` as `<id>.json`. The file holds the RenderSpec
document, formatted with two-space indentation, so it can be imported again or
sent to `POST /v1/templates` as it is. A refused read shows the server's problem
and downloads nothing.

The Import a template form reads the chosen JSON file as a RenderSpec object and
sends it as the body of `POST /v1/templates` (API §8.3). The server validates
the document and stores it under its own id. On success the form shows
`Imported <name> as <id>.`, clears the chosen file and reads page one again so
the imported row is on screen. A file that is not valid JSON or does not hold a
JSON object is refused before a request is sent. A refusal from the server
shows the problem document's `detail` and `errors` and keeps the chosen file.
The screen offers no update or delete, and does not offer the `filter` and
`sort` parameters the list operation publishes.

`frontend/tests/library.test.js` mounts the screen against a mocked `fetch` and
pins the table and editor link, the empty catalog, the pager, a rejected list
read and Refresh, a document without a page, an export read and its download,
a refused export, an import through `POST /v1/templates` with the page one read
that follows, the server's validation reasons with the chosen file kept, and
the local checks for a missing file, invalid JSON and a non-object JSON value.
The browser smoke test opens `/library` against the stub API, which answers an
empty template list.

## Assets

`src/views/AssetsView.vue` is the asset manager screen. It reads one page of
`GET /v1/assets` at a time (API §8.6) and tables each asset's name, id, content
type, size in bytes, SHA-256 digest and creation time, with the same §6.2 pager
the jobs and library screens use. A field the resource omits shows a dash rather
than a guess. An empty catalog says so, and a read the server rejected shows the
problem document's `detail` and its `errors` until Refresh reads the page again.

A Content type choice above the table narrows the list through the `content_type`
query parameter API §8.6 publishes; the form does not offer the generic `filter`
because this collection matches media types instead. Find reads page one of the
chosen type, and the choice travels with every page and with Refresh, so paging
keeps the filter. A type that matches nothing says so rather than reporting an
empty catalog.

Each row links its Download to `/v1/assets/{asset_id}/content`. The `url` the
resource publishes is an absolute URI naming the API, which behind the frontend
server is the backend's internal address that the browser cannot reach, so
`url()` in `src/api/client.js` asks an absolute API URI of this same origin by its
path; the link becomes `/v1/assets/{asset_id}/content`, like a link the API
published relative. The browser requests the bytes directly, so the screen never
decodes them; the `download` attribute names the file with the asset's `name`,
or its id when the name is empty. The screen does not call
`GET /v1/assets/{asset_id}` because each row of the list already carries the
metadata the `Asset` schema publishes.

A form under the table uploads a file through `POST /v1/assets` (API §8.6). The
form states the three fields the operation publishes: `file` is required, while
`name` and the `content_type` hint are optional. An empty optional field is left
out of the multipart body, so the server falls back to the file's own name and
media type. The content type choice offers the six types §8.6 accepts:
`image/png`, `image/jpeg`, `image/svg+xml`, `font/ttf`, `font/otf` and
`application/octet-stream`. The bound `FormData` is sent as it is, so the browser
sets the multipart boundary. A missing file is refused before anything is sent;
a file the server refuses shows its problem document and §5.3 field errors above
the table, and the form keeps the values still to send. After an upload the form
clears, a note names the stored asset's id, content type and size, and the table
reads the page again so it shows what the server holds.

Each row ends in an Actions cell that holds the Download link and the Delete
button. Delete first asks, naming the asset and saying there is no undo, and only
the Delete it button that replaces it sends `DELETE /v1/assets/{asset_id}` (API
§8.6), so one mistyped click cannot remove an asset; Cancel keeps it. The
question takes the row's Actions cell until the writer answers. After the delete
the screen reads the page again, and a delete that empties the last page steps
back one page. The operation answers `204`, or the §5.2 `404` for an asset
another writer removed since the page was read, so a refusal keeps the server's
own reason on screen and the row stays.

`tests/assets.test.js` mounts the screen against a mocked `fetch` and pins the
list and its metadata, the empty catalog, paging, the content type filter kept
across pagination and Refresh, the multipart upload with and without the optional
fields, the missing-file refusal, the server's refusal and form values kept, the
delete question and Cancel, the delete and the page read again, the step back
from an emptied page, a refused delete's reason and a failed read with Refresh.
The browser smoke test opens the screen against the stub API, which answers an
empty asset list. A live browser run on the built bundle against a real backend
exercised upload, the content type filter, download and delete.

## Stocks

`src/views/StocksView.vue` lists the stocks the server stores. It reads one page of
`GET /v1/stocks` at a time (API §8.4) and tables each stock's name, id, label size
(StockSpec §5.3), grid as rows × columns (§5.4) and the margins its grid starts from
(§5.5), with the same §6.2 pager the jobs and library screens use. A document that
states none of that geometry shows a dash rather than a guess. An empty catalog says
so, and a read the server rejected shows the problem document's `detail` and its
`errors` until Refresh reads the page again.

Each row links to the editor at `/editor?stock=<id>`. The editor reads that query
with `GET /v1/stocks/{stock_id}`, keeps the stock until a template opens — because
the grid replaces the page of a document — and then puts it in through the §9.2.1
translation the sheet form applies. A stock no catalog holds shows its `404` detail
above the form.

A Name field above the table finds a stock through the `filter` parameter API §6.1
publishes, which §8.4 matches as a case-insensitive part of the stock's
`metadata.name`. Find reads page one of the matches, and the text travels with every
page, so Previous, Next and Refresh keep the search. A text that matches nothing says
so rather than reporting an empty catalog.

The document form under the table stores a stock, through `POST /v1/stocks` (API
§8.4). It states the sections StockSpec §4 requires — `metadata.id` and
`metadata.name`, the page, the label (§5.3), the grid (§5.4), the margins (§5.5) and
the pitch (§5.6) — and the optional fields the schema publishes: the metadata
`description`, `manufacturer`, `part_number` and `tags` (written as a
comma-separated list, §5.1), `page.format` (§5.2), `label.shape` and `corner_radius`
(§5.3), `margins.right` and `margins.bottom` (§5.5), and `printable_area` (§5.7). An
optional field left empty is left out of the document, so a stock without one
carries no empty property. `readStock()` in `src/editor/document.js` reads each
number with the bounds §6.1 states, refuses an id that is not a slug (§5.1) or an
empty name, and refuses a corner radius unless the shape is `rounded-rectangle`, as
the schema requires (§6.6). Both the store and replace forms then check the StockSpec
§6 geometry rules before sending: pitch at least the label size (§6.3), every label
inside the page (§6.4), explicit right and bottom margins within 0.1 mm of the space
the grid leaves (§6.5), a corner radius at most half the smaller label side (§6.6)
and a printable area inside the label (§6.7). `stockGeometryNote()` applies these
checks; a form that breaks one shows the rule and section in its note and sends
nothing, so a replacement whose new grid makes a stored outer margin inconsistent
must change or clear that margin first. The server checks the same rules on store
and replace. The resource id is that document's `metadata.id` (§9.3),
so a stock the catalog already holds is a `409`, and the server's reason stays on
screen. After a store the screen reads the page again and empties the form, so the
table shows what the server holds rather than an assumption that the store worked.
The `sort` parameter the operation publishes is not offered.

Each row ends in an Actions cell that holds the link to the editor and the buttons
that change, replace and delete that stock. Delete first asks, naming the stock and saying there
is no undo, and only the Delete it button that replaces it sends
`DELETE /v1/stocks/{stock_id}` (API §8.4), so one mistyped click cannot remove a stock;
Cancel keeps it. The question takes the row's Actions cell until the writer answers,
and asking closes a change or replace form that is open, so the screen holds one task
at a time.
After the delete the screen
reads the page again, so the table shows what the server holds rather than
an assumption that the delete worked. The operation answers `204`, or the §5.2 `404`
for a stock the catalog no longer holds — one another writer removed since the page
was read — so a refusal keeps the server's own reason on screen and the row stays. A
delete that empties the last page steps back one page, because that page no longer
exists and its pager would be gone.

Change fills a form with that stock's name and description. Save sends
`PATCH /v1/stocks/{stock_id}` (API §8.4), whose `StockPatch` publishes metadata only —
here `name` and `description`, and only the fields the writer changed, because the
operation leaves a field its body omits alone. `readStockChange()` in
`src/editor/document.js` refuses an empty name (§5.1) before anything is sent, and a
form with neither value changed sends nothing and says so. After a change the screen
reads the page again, because a new name moves the row in a catalog the server sorts by
name. The operation answers the changed resource, the §5.2 `404`, or the §5.3 errors of
a document it rejects, so a refusal keeps the server's reason on screen and the form
keeps the values still to send. Opening Change closes a replacement or a delete
question, so the screen holds one task at a time.

Replace fills the same document form with the stock's whole StockSpec document and
sends `PUT /v1/stocks/{stock_id}` (API §8.4). The form hides the ID field and keeps
the stock's own id as `metadata.id`, because the operation answers `409` when the
document names another stock (§9.3). The stored document's `metadata.created_at` and
`metadata.updated_at` are kept because the form does not edit them, and every other
field the form holds is sent as it stands: a replacement replaces the whole document,
so clearing an optional field removes it. `readStockReplace()` in
`src/editor/document.js` reads the document with the same checks as a store, and the
server answers the replaced resource, the §5.2 `404` for a stock another writer
removed, or the §5.3 errors of a document it rejects. A refusal keeps the server's
reason on screen and the form keeps the values still to send; a replacement names the
stock it replaced, closes the form and reads the page again, because a new name moves
the row in a catalog the server sorts by name. Cancel closes the replacement and turns
the form back to a new stock.

## Calibration

`src/views/CalibrationsView.vue` is the calibration wizard screen. It reads one
page of `GET /v1/calibrations` at a time (API §8.5) with the same §6.2 pager the
jobs, library, assets, stocks and printers screens use, and filters through the
`printer_id` query parameter OpenAPI publishes for the collection. The table
states each profile's name, id, printer identifier, target, offset, scale,
rotation, scope, enabled flag and update time; a value the document leaves out
shows a dash, except `scope` and `enabled`, whose defaults `page` and `true` come
from CalibrationSpec §5 and §6. An empty catalog says so, and a rejected read
shows the problem document's `detail` and `errors` until Refresh reads the page
again.

**Start the calibration wizard** opens a four-step form that walks the sections
CalibrationSpec §6 publishes and builds the document in `src/calibration.js`. The
steps are **Printer and target**, **Correction transform**, **Profile details**
and **Review**. Step one reads one page each of the stored printers and stocks so
the writer can fill a printer's identifier, model and connection and a stock's
target id and page format from a choice, or type them; the target is optional,
and an empty target is left out of the document. Step two asks for the scope,
offset in millimetres, either a uniform scale or separate X and Y scales (the
schema forbids both together, §9.3), rotation angle and optional origin. Step
three asks for the profile id, name, description, comma-separated tags,
`calibrated_by`, `calibration_method` (default `wizard`) and `enabled`. The review
step shows the whole CalibrationSpec JSON document and lists warnings for values
outside the §9.6 recommended ranges without blocking the store.

`readCalibration()` and its step readers refuse a value the schema or
CalibrationSpec would reject before anything is sent: a bad id or printer
identifier, a scale of zero or less, a non-numeric transform value, or an empty
name. **Store profile** sends `POST /v1/calibrations` (API §8.5); a row's
**Replace** action opens the same wizard prefilled with that profile's document
and sends `PUT /v1/calibrations/{calibration_id}`, keeping the profile's own id
and the stored `metadata.created_at` and `metadata.updated_at` timestamps. A
refusal keeps the wizard open with its values and shows the server's problem
document, including the §5.3 field errors.

Each row also has **Change**, **Replace** and **Delete** actions. Change sends
`PATCH /v1/calibrations/{calibration_id}` (API §8.5) with only the changed fields
of `name`, `description` and `enabled`, because `CalibrationPatch` publishes
those three and leaves omitted fields alone; a form with no change sends nothing,
and an empty name is refused (§6.1). Delete first asks "Delete the calibration
profile <name>? There is no undo." and only **Delete it** sends `DELETE
/v1/calibrations/{calibration_id}`, then reads the page again; a refused delete
keeps the server's reason and the row. Opening the wizard, change or delete
closes the other task, so the screen holds one at a time. `readCalibrationChange()`
in `src/calibration.js` builds the patch.

`tests/calibrations.test.js` mounts the screen against a mocked `fetch` and pins
the list table with its transform and metadata, defaults and dashes, the empty
catalog, paging, the `printer_id` filter, the four-step store with stored printer
and stock choices, each refused value, the §9.6 warnings on review, replacement
with kept id and timestamps, change with only changed fields and its no-change
and empty-name cases, delete behind its question, and refused delete, change and
store requests. The browser smoke test opens the screen against the stub API,
which answers an empty calibration list. No live browser run has exercised the
wizard against a real backend.

## Printers

`src/views/PrintersView.vue` is the printer manager screen. It reads one page of
`GET /v1/printers` at a time (API §8.9) and tables each discovered queue's name,
identifier, state, make and model, connection, whether it accepts jobs and the
time discovery recorded it, with the same §6.2 pager the jobs, library, assets and
stocks screens use. A field the resource omits shows a dash rather than a guess,
and a boolean the resource leaves out shows a dash rather than No. An empty list
says so, and a read the server rejected shows the problem document's `detail` and
its `errors` until Refresh reads the page again. The operation publishes no
`filter` or `sort` parameter, so the screen offers neither.

Discover printers sends `POST /v1/printers/discover` (API §8.9), which asks the
CUPS server for its queues and records them. The screen states what the answer's
`PrinterDiscoveryResult` holds — how many queues were found, the identifiers of
the printers added and the identifiers removed — and then reads the page again,
so the table shows what the server holds rather than an assumption that discovery
worked. A refusal, the §5.2 `503` when the CUPS server cannot be asked among them,
keeps the rows on screen and shows the server's own reason.

Each row ends in an Actions cell that holds a Capabilities button. It reads
`GET /v1/printers/{printer_id}/capabilities` (API §8.9) and shows the answer
under the table: each media size with its width × height in millimetres, the
resolutions in dots per inch, and whether the printer supports color and two-sided
printing. A media size that states no dimension shows a dash, a capability the
printer never reported shows a dash rather than a guess, and a printer that
reports no media size says so. Close closes the panel, and a newer press ignores
an answer still on its way. A refused read shows the server's reason above the
table. The screen does not call `GET /v1/printers/{printer_id}` because each row of
the list already carries the metadata the `Printer` schema publishes.

`tests/printers.test.js` mounts the screen against a mocked `fetch` and pins the
list and its metadata, the dashes for omitted fields, the empty list, paging, the
empty page, discovery with the printers it added and removed, discovery that
changed nothing, a refused discovery with the rows kept, the capabilities panel
with its media sizes and options, the dashes for unreported capabilities, a media
size with one missing side, a refused capabilities read, Close, and a failed list
read with Refresh. The browser smoke test opens the screen against the stub API,
which answers an empty printer list. No browser has exercised discovery or the
capabilities panel against a live backend.

## Editor

`src/views/EditorView.vue` edits a template the server stores. It asks for a
template id, or takes the one a link named at `/editor?template=<id>`, reads
`GET /v1/templates/{template_id}` and shows the RenderSpec
document: the page size, the stock grid or page-absolute mode, and every layer
and object in the order the renderer draws them, with a group's children under
the group. Selecting an object opens the properties RenderSpec §8.1 and §8.2
publish for its type — the transform, `visible` and `opacity`, then `content`,
`font_size`, `symbology`, `fill_color` and the rest of that type's fields. The
screen writes the property that changed and removes one that is cleared, so an
optional property stays absent rather than becoming an empty string. A property
the RenderSpec schema requires of that type — `content` of a `text`, `width` and
`height` of a `rect` or `image`, `symbology` of a `barcode`, and the like — is
marked `(required)`, offers no `Default` choice, and keeps its stored value when
the field is cleared, with the screen saying why. Each numeric property carries
the bounds the RenderSpec schema puts on it (§8.1, §8.2), and the panel checks
them before it writes. `readFieldNumber()` in `src/editor/document.js` answers the
number or the reason the value breaks: an object's `opacity` is from 0 to 1, a
`text`'s `line_spacing` is 0.5 or more, a `circle`'s `r`, an `ellipse`'s `rx` and
`ry`, a `text`'s `font_size` and `width` and `height`, an `image`'s `width` and
`height`, a `barcode`'s `width`, `height` and `caption_font_size`, a `qrcode`'s
`size`, and a `line`'s or `polyline`'s `stroke_width` are above zero, and the
other stroke widths, a `rect`'s `rx`, `ry`, `width` and `height` and a `barcode`'s
`caption_gap` are zero or more. A value the schema rejects is refused, the field
shows the stored number again and the panel's note says why; a value at a bound
the schema allows, such as a `rect` width of 0 or an opacity of 0, is written. A
refused value leaves the document as it was and does not mark it unsaved. The Add
form applies the same bounds to the required numbers it asks for. So a change
cannot make a document the server must reject.

The Document and output form edits the document's name and description
(RenderSpec §4.1) and its `output` options (§4.2). The Name field keeps the
stored name when it is cleared or blank, because §4 requires every document to
state one, and the heading above the form follows the new name. Clearing the
Description field removes the property, because §4 makes it optional. The output
form offers the values §4.2 publishes: `format` (`pdf` or `postscript`),
`color_space` (`rgb`, `cmyk` or `grayscale`), `resolution_dpi` (a whole number of
72 or more) and `pdf_version` (`1.3` to `1.7`, `a-1b`, `a-2b`, `a-3b`). A choice
left at Default is absent from the document, so the renderer applies the default
§4.2 gives (rgb, 300 dpi, PDF 1.4). `embed_fonts` and `compress` default to true,
so their boxes start checked: unchecking stores `false`, and checking removes the
property again so the default applies. `readDocumentName()`, `readOutputChoice()`,
`readOutputDpi()` and `setOutputValue()` in `src/editor/document.js` check each
value against §4.1 and §4.2, so a blank name or a resolution that is not a whole
number of 72 or more is refused with the reason in the form's note and the stored
value kept. A cleared output option is removed, and the output that loses its
last option is dropped, because §4 holds `output` as optional. A change to the
name, description or output joins the unsaved document, clears the answers on
screen and drops the preview page. The Preview button still submits its render
job as `format: pdf`, because the frame shows a PDF; the document's own `output`
options are stored for the render and print jobs that use the document.

Start a blank template asks for a New template ID and a Name and stores, through
`POST /v1/templates` (API §8.3), the blank RenderSpec document `readBlankTemplate()`
in `src/editor/document.js` makes: `renderspec` `1.0`, the id and name the form
names, a 100 × 60 mm page and one layer named Layer 1 with no object. RenderSpec
§4 requires `renderspec`, `id`, `name`, `page` and `layers`, and the schema requires
at least one layer, so the stored document is valid before the writer adds
anything; the page and stock form and Add then work on it as on an opened template.
The form refuses an id that is not letters, numbers, underscores and hyphens (§4)
or an empty name, with the reason under the form and nothing sent. The ID fields
carry `pattern="[a-zA-Z0-9_\-]+"`, with the hyphen escaped because browsers
compile `pattern` with the `v` flag, where an unescaped hyphen in a character
class makes the whole pattern invalid, so the browser ignores it and logs an
error. On `201` the
screen holds the stored template and edits it as Open edits one. A refused store
keeps the server's reason above the form, the typed id and name, and the template
on screen as it was. Starting a blank template while the document on screen has
unsaved changes asks the same unsaved-changes question another template gets.

Opening another template, from the form or from the one a query link names,
while the document on screen holds unsaved changes asks first. The screen shows
"Open the template <id>? The unsaved changes to the template on screen will be
lost. There is no undo." with Open it and discard the changes and Keep editing.
Leaving the screen through a link or the browser history asks the same way, with
Leave and discard the changes and Keep editing, and the route guard holds the
navigation until the writer answers. Keep editing closes the question and leaves
the document, the edit and the answers on screen as they were. A document that is
saved, created or unchanged opens the next template or leaves at once. A tab
close or reload gets the browser's own question through `beforeunload`, and the
listener goes when the screen unmounts. The screen sends no request while the
question waits.

The screen keeps a local undo history for the open document. Every change to the
document on screen — a property edit, an object add or delete, a move, a layer, a
page or stock change, a transform or an asset change — is one step, and a drag,
resize, turn or scale on the canvas is one step too. Undo puts the document before
the last step back on screen, and Redo puts that step back; a new edit after an
undo drops the steps that can be redone. The history keeps at most 50 steps. Undo
and redo replace the document on screen, so no object stays selected and the Add
form starts again at the last layer. A document that matches the one the server
holds is no longer marked unsaved. Opening a template, starting a blank one,
saving the document and creating a copy clear the history, because the screen then
holds a stored document. The history stays in the screen and is gone when the
screen is left; the API has no history operation.

While the document on screen holds unsaved changes, the screen keeps one draft
of it per template in browser storage (`localStorage`), under the key
`openlabelserver.editor.draft.<template_id>`; `src/editor/draft.js` reads,
writes and removes the entry. Each change to the unsaved document writes the
draft with the time it was saved, so a reload, a crash or a closed tab does not
lose the edits, even though the undo history stays in memory. When a template
opens and the browser holds a draft of it that differs from the stored document,
the screen shows the stored template and asks "A draft of the template <id> with
unsaved changes is saved in this browser from <time>. Restore it or discard it."
with Restore the draft and Discard the draft. Restore puts the draft on screen
and marks it unsaved against the stored template, with a fresh undo history
that starts at the draft; the draft stays in the browser until it is saved,
discarded or changed. Discard removes the draft and keeps the stored template.
Editing the stored template while the question shows replaces the draft with
the new edits and closes the question. The draft goes when Save stores the
document, when a copy is created, when undo returns the document to the stored
one, and when the writer confirms discarding the edits to open another
template, start blank or leave the screen. A tab close or reload cannot run the
screen's own cleanup, so the draft stays for the next open. When the browser
refuses storage or the draft does not fit, the screen says so above the form
and editing continues. A draft that matches the stored document is removed on
open and is not offered.

Validate sends the document to `POST /v1/templates/{template_id}/validate`, the
stateless operation API §8.3 publishes, and shows the §5.3 `errors` a rejection
names. Save replaces the stored document with `PUT /v1/templates/{template_id}`
and shows the resource the server answers, so the screen holds what the server
stored. Both are the §8.3 routes; the screen adds no interface. A property change
clears every answer on screen — accepted, saved or rejected — because the
document the server answered about is no longer the one on screen.

Preview renders the document on screen and shows the page beside the form. It is
a render job, because the API publishes no preview operation: `POST /v1/render-jobs`
accepts a `document` instead of a `template_id` (API §8.7 rule 1), so the screen
submits the edit as it stands and nothing is stored. It reads the job until the
server records `completed`, `failed` or `cancelled`, asks
`GET /v1/render-jobs/{job_id}/output` for the file — or the `output_url` the job
published — and shows the PDF in a frame, with a link to the same file. A job
that failed shows the §5.5 `error` it carries, a rejected submission shows the
RFC 9457 `detail` and the §5.3 `errors`, and a job still unfinished after a
minute leaves that reason on screen instead of spinning. A change to a property
drops the page and releases its file, because the page rendered the document the
change replaced; a cleared required property that the editor refuses keeps the
page, because the document did not change. Leaving the screen stops the polling.
The preview is PDF only, because a frame shows one; PostScript stays with the
Preview screen.

The Live preview checkbox under the form makes the editor render the document
again after the writer pauses. It starts off. When it is on, each change to the
document waits 0.6 seconds before the screen submits a render job, so a run of
keystrokes makes one job, and a new change starts the wait again. The manual
Preview button stays and renders at once; pressing it drops a live render that is
still waiting. A change to the document, a newer render or the manual button makes
an older job stale: the screen stops following that job and ignores any answer it
still sends, including a job the server started late and a poll that returns after
the screen moved on, so a slow job cannot replace the page of a newer document.
Switching Live preview off drops a waiting render, and leaving the screen drops it
too. A live preview stores nothing, like the manual button.

Create stores a new template from the document on screen. `POST /v1/templates` is
the operation API §8.3 publishes for that: it takes a whole RenderSpec document,
validates it and stores it under `document.id`. The form asks for a new id and a
new name, the screen sends the document with those and without the metadata
timestamps the copy inherited, and the answer is the stored template. The screen
then holds that resource and goes on editing it under its new id, so its next Save
replaces the template it created. The name starts as the open document's name and
` copy`; a `409` means the id is taken and its detail is shown, and a `422` names
the fields the server rejected. Create drops the page beside the form, because the
copy replaced the document it rendered.

Add joins an object to a layer. The form names the layer, the type, the object's
id and its position, and then asks for each property RenderSpec §8.2 requires of
that type: `content` of a `text`, `width` and `height` of a `rect` or a
`barcode`, `symbology` of a `barcode`, `size` of a `qrcode`, and the like. A
required choice starts at its first option, because it has no empty value. The
form refuses an id the layer already holds (§11 rule 6), an empty required
property and a size the schema rejects as zero, so the object it adds holds the
values the server accepts for those properties. The new object joins the layer
in drawing order and is selected, so its properties open.

Duplicate this object copies the selected object and puts the copy right after it in
the same layer or group, so the two draw in that order and the copy sits over the
object (§8.1). RenderSpec §11 rule 6 keeps an object's id unique in its layer, with
a group's children counted, so the copy takes the next unused id — `title_copy`,
then `title_copy_2`, and so on — and every child of a copied group takes its own
unused id too. The copy is offset 2 mm right and down from the object, rounded to
two places, so both can be seen and selected apart; an object that leaves `x` or
`y` out counts as 0. The copy is selected, so its properties open, and the change
joins the unsaved document as any other edit does.

Delete removes the selected object from the layer or the group that holds it.
RenderSpec lets a layer and a group hold no object, so the layer and its groups
stay and only the object goes. The outline drops it, the panel asks for another
selection, and the screen says what it removed and that Save stores the change.
Every answer on screen and the preview page describe the document before the
removal, so both go, as they do for any other edit.

Send back one place and Bring forward one place change the order in which the
renderer draws the objects of a layer, or the children of a group. RenderSpec
draws them in the order the array holds them (§8.1), so a later object covers an
earlier one. The buttons move the selected object one place inside the array
that holds it, keep it in its layer or group, and stop at the two ends, where
they are disabled. The screen selects the object again where it now sits, says
what it moved and marks the document unsaved.

Move to puts the selected object into another place in the document: another
layer, a group of any layer, or back out to the layer it sits in. RenderSpec holds
an object in one layer or in one group of a layer (§8.2.12), so the field lists
every layer and every group a layer holds, at any depth, in drawing order. The place
that holds it now is left out, because it would move nothing, and a group is not
offered itself or a group it holds. A place in a layer that already holds an object
with the object's id is left out too, because §11 rule 6 keeps an id unique in its
layer, a group's children counted, and the field says so under it, so the field
never offers a move the server must reject. The object joins the end of that place's
array, so it draws over the objects already there (§8.1); a move into another layer
puts the object in that layer, which draws where §6 rule 2 places the whole layer
over the page. The field goes back to its empty choice at once, never showing a
place the object has left, and the screen says where it went and marks the document
unsaved.

The sheet form above the outline edits the page and the stock. RenderSpec §5.1
requires a page `width` and `height` above zero, so the form refuses a size that is
cleared, that is not a number, or that states zero or less, and the field keeps the
stored one. RenderSpec §5.2 holds the inline `stock` as eight required properties —
the label size, the rows and columns, the two margins and the two pitches — where a
size and a pitch must be above zero, the rows and columns whole numbers of at least
one, and the margins zero or more; the form refuses a value outside its bound the
same way, so it cannot make a stock the server must reject. Add a stock of one label
per sheet states all eight from the page: a label the size of the page in its
top-left corner, one row and one column, and the pitches of the label's size. The
renderer then draws the page as it did, and the writer changes the numbers for the
sheet they have. Remove the stock returns the document to page-absolute mode, where
the objects sit on the page itself. A change to either is on the canvas at once,
because the canvas draws the label the stock states or the page, and it clears every
answer on screen and marks the document unsaved as any other edit does.

The same form reads the stocks the server stores, through `GET /v1/stocks`
(API §8.4). Read the stored stocks asks for every page of the §6.2 envelope — 100
items a page, the bound §6.1 gives, until the answer's `total_pages` ends the walk —
and the Stored stock field offers each one by its `metadata.name` and id. Choosing
one puts the stock's page and grid into the document through the translation
API §9.2.1 publishes, which is the one the server applies to a render job that names
a stock: `page.width` and `page.height` come from the stock's `page`, and the eight
`stock` fields from its `label`, `grid`, `margins` and `pitch`. The StockSpec fields
RenderSpec has no property for — `label.shape`, `corner_radius`, `printable_area`,
`margins.right` and `margins.bottom`, `metadata` and `page.format` — are left out,
and the document's own page margin and inline stock go with them, as §9.2 rule 4
discards them. The canvas draws one label of the new stock at once. A stored stock
that does not state every number leaves the document as it was, and a refused read
shows the problem document's `detail`.

The Assets section edits the document's `assets` registry (RenderSpec §7.2),
which an `image` names by its `asset_id` (§8.2.9, §11 rule 2). The section lists
each registered asset's id, type and source, with a Remove this asset button,
and an add form takes an id, a type of `svg`, `png` or `jpeg` and a source. The
entry joins the unsaved document, and the Add form then offers `image` with the
registry's ids as the choices of its Asset ID field. The form refuses an empty
id, an id the registry already holds, an empty source and a type RenderSpec does
not publish, so it cannot make a registry the server must reject. Removing an
asset an `image` names is refused with the ids of the objects that use it,
because §11 rule 2 requires every image's asset to stay in the registry; removing
the last asset drops the `assets` list, which RenderSpec holds as optional.

The upload form beside it stores a file through `POST /v1/assets` (API §8.6).
The browser sends the file as `multipart/form-data`, and `request()` in
`src/api/client.js` passes a `FormData` body through as it is, so the browser sets
the multipart `content-type` header with its boundary. The answer names the
stored `ast_` asset, its content type and its content URL. The entry joins the
registry under the id the form names, with the type `image/svg+xml`,
`image/png` or `image/jpeg` maps to and the server's content URL as its source,
and Save stores that reference with the document. A file the server stores as
another media type — a font, say — is not an asset RenderSpec §7.2 registers, so
the registry stays as it was and the note names the stored type. A refused upload
shows the problem document's `detail` and its §5.3 `errors`, and the registry
stays as it was. The section does not list the assets the server stores and does
not delete a stored asset; the Asset Manager item is its own screen.

The Fonts section edits the document's `fonts` registry (RenderSpec §7.1), which
a `text` object names through its `font_family` (§8.2.1) and a barcode's caption
through its `caption_font_family` (§8.2.8). The section lists each registered
family and its variants with their style, weight and source, with a Remove this
variant button for each variant. An add form takes a family, a style of
`normal`, `italic` or `oblique`, a weight of `normal`, `bold` or `100` to `900`,
and a source. A family the registry already names gets the new variant; a new
family starts with it. `readFontVariant()` and `addFont()` in
`src/editor/document.js` keep the registry one RenderSpec accepts: the form
refuses an empty family, an empty source, a style or weight RenderSpec does not
publish and a variant the family already holds with the same style and weight.
`removeFontVariant()` removes the chosen variant; removing a family's last
variant removes the family, because the schema requires at least one variant for
every family, and removing the last family drops the `fonts` list, which
RenderSpec holds as optional. A family can go even when a `text` or `barcode`
object names it, because §11 rule 3 makes that resolution a `SHOULD` and the
renderer falls back to a standard family. A font change joins the unsaved
document and the undo history, clears every answer on screen and drops the
preview page.

The Data rows section edits the document's `data` list (RenderSpec §4, §10).
Each row is a record of values, and a `text`, `barcode` or `qrcode` content names
one as `{{name}}` (§10.1); in stock-grid mode record `i` fills label `i`
(§10.2), while a page-absolute document resolves the names to empty text. The
section lists each row's index and values, with a Remove this row button. The
Add a row form asks for one value per column: `dataColumnsOf()` in
`src/editor/document.js` gives the variables the document's content names, in
order of first use, then any other key its rows hold. A document with no column
yet asks for a variable name and a value, so the first row can start the list.
Every value is stored as text, which §4 accepts as a record value. `addDataRow()`
and `removeDataRow()` write the list, and removing the last row drops `data`,
which §4 holds as optional.

The form under it imports rows from CSV text. `readDataCsv()` reads the first
record as the column names and each later record as one row: a value may be in
double quotes, with `""` for a quote inside it and commas or line breaks inside
the quotes, and an unquoted value loses the spaces around it. Blank records are
skipped. The reader refuses text the document cannot hold — no header, no data
row, an empty or duplicate column name, a column name with `{` or `}`, a quoted
value that does not close, or a row with a different number of values from the
header — with the reason in the section's note and the rows on screen as they
were. An import replaces the rows on screen, and Undo puts the old rows back in
one step. CSV values stay strings, so a value such as `0012` keeps its leading
zeros.

A data change joins the unsaved document as any other edit does: it joins the
undo history as one step, clears every answer on screen and drops the preview
page.

The Preview row field under the row list chooses what the preview renders. All
rows, the first choice, sends the document as it stands, so its own `data` rows
apply. A chosen row sends that record alone as the render job's `data` (API
§8.7), which §9.2.2 rule 3 applies in place of the document's rows. In stock-grid
mode the record fills the first label and the other labels stay empty (§10.2); in
a page-absolute document the renderer resolves placeholders to empty text,
because §10.2 assigns records to stock-grid label frames only. The choice resets
to All rows when a template opens or starts blank, when the document is saved or
copied, when undo or redo replaces the document, and when a row is removed or
CSV replaces the rows. Choosing another row drops the page that showed the old
row, and with Live preview on it renders the new choice after the wait.

A click on a layer name in the outline selects the layer, and the properties panel
edits it. RenderSpec §6 treats a layer as a whole: the array order is the drawing
order over the page, `visible: false` draws none of its objects, and `opacity`
multiplies down to each of them. The panel writes the layer's Name and ID, which §6
rule 3 requires, where an empty id and one another layer of the document holds are
refused (§11 rule 6) and the field keeps the stored value. Send this layer back one
place and Bring this layer forward one place move the layer in the drawing order,
the first layer as the background and the last over it (§6 rule 2), and stop at the
two ends. Visible writes `visible: false`, so the renderer draws none of the layer's
objects and the canvas drops them; it removes the property again to show the layer,
because a layer that states nothing is drawn. Opacity takes a number from 0 to 1,
which the schema bounds, so a number outside that range is refused; the canvas
applies it to every object in the layer, a group's child counted, as the renderer
does. Add a layer makes an empty layer above every other layer with the id
`layer_1`, `layer_2` and so on, whichever the document does not hold yet, and the
panel renames it; the Add form names it as the layer a new object joins. Delete
this layer removes the layer and the objects it holds, a group's children counted,
and the screen names how many went; the last layer stays, because the schema
requires at least one. A layer edit moves the path of every object the layer holds,
so the screen selects no object and forgets every answer, and the change joins the
unsaved document as any other edit does.

The canvas beside the outline draws the shapes the document holds, in the order
the renderer draws them: a later object covers an earlier one. It reads the same
document the outline names, so a click on a shape selects the object the outline
lists, and a layer or an object the document hides is not drawn. Each object
draws in its own millimetres under the transforms the document gives it: `x` and
`y` translate it inside its parent, `rotation` turns it about its own anchor,
`scale_x` and `scale_y` scale it there, and the object's `transforms` list (§9.1)
is applied after the scale in the order the list gives: a `translate`, a `scale`,
a `rotate` about a point and a `matrix` draw as the renderer composes them, so a
group's children draw inside the group. The panel edits that list under the
properties, so an entry the reader adds is drawn at once (see below). The plane is the page, or one
label of the stock, and the canvas says so
when the stock repeats the label across the sheet.

With a stock, the Show the whole sheet checkbox beside the canvas draws the sheet
view instead of one label. `sheetFramesOf()` in `src/editor/canvas.js` places a
frame for every row and column of the stock at
`(margin_left + column * horizontal_pitch, margin_top + row * vertical_pitch)` mm,
with the stock's `width` × `height`, as the Stock-Grid Layout Calculation of
RenderSpec §5.2 states, in row-major order. The view draws the page, each
frame's box and the same objects in every frame, clipped to the label frame as
the renderer clips them, so a writer can check the label count, the margins, the
pitch and whether the object content stays inside each label before printing. A
frame that extends past the right or bottom edge of the page is drawn in red,
and the note under the view says how many labels extend past the page, so a
pitch, margin, row or column count that does not fit the page shows before
printing. The sheet view is read-only: dragging, resizing and the handles stay
with the one-label view, and the checkbox goes back to off when another
template opens. The canvas is a guide, not
the page Preview renders: it has no fonts, no barcode bars and no asset pixels,
and an object
whose document sets no colour gets a dashed outline so it can be seen and
selected. A `barcode`, a `qrcode` and an `image` get that dashed guide over the
area they fill, because the canvas holds no symbol, module grid or asset pixels;
the guide never draws a border the renderer does not draw. A `barcode` keeps its
background colour and gets no caption, and a `text` run keeps its size, weight,
style and colour but stands in the browser's face for the font the renderer
embeds, so its width can differ from the printed run.

Drag a shape on the canvas to move its object. The screen turns the distance the
pointer travels into the millimetres of the layer or group that holds the object,
and adds it to that object's `x` and `y`, rounded to two places. The object
follows the pointer inside a turned or scaled group too, because RenderSpec maps
its own millimetres to the page through the transforms of its ancestors (§9). The
move joins the unsaved document, clears every answer on screen and drops the
preview page, and a press that does not move only selects the object. RenderSpec
puts no bound on an object's position, so a drag can place one outside the page
and Validate reports that as the boundary warning it is.

A selected object that states a size draws a box with a handle at its bottom-right
corner. Drag the handle to resize the object: a `rect`, a `text`, an `image` and a
`barcode` change their `width` and `height`, an `ellipse` its `rx` and `ry`, and a
`circle` its `r` and a `qrcode` its `size`, by the mean of the distance across and
the distance down, so the handle answers the same along either axis. The distance
is turned back through the object's own rotation and scale and those of the layers
and groups above it, so a corner inside a turned group stays under the pointer,
and an object's own `transforms` list joins that matrix, so a resize of an object
that states one still changes its own millimetres. A
size stops at 0.1 mm, because the schema requires a size above zero, and the
resize joins the unsaved document as a drag does. A type whose size is not one
number the canvas can change — a `line`, a `polyline`, a `polygon`, a `path` — and
an object whose size the document leaves out draw no handle.

That box carries two more handles. The square set back from the corner scales the
object: the distance from its anchor along each of its own axes, once at the press
and once at the pointer, gives the ratio, so a press changes nothing and a drag away
from the anchor grows the object. The ratio is read before the scale the document
states, so the scale follows the pointer rather than the pixels, and a scale stops
at 0.01, because a scale of zero would collapse the object to nothing. The round
handle just inside the middle of the top edge turns it: the angle the pointer takes about the
anchor gives the change, in degrees clockwise RenderSpec §9 names, and the object's
`rotation` is set to two places. Both are measured in the space of the layer or
group that holds the object, with that group's own place, rotation and scale taken
off the pointer first, so a child of a moved, turned or scaled group is measured
about its own anchor and its handle stays under the pointer. A turn and a scale join the unsaved document as a
drag and a resize do, and a press that does not move changes nothing. An object the
canvas reads no box for — a `line`, a `polyline`, a `polygon`, a `path`, a `group`,
and a `text` whose document leaves its `width` out — draws no handle at all.

Under the properties, the panel lists the selected object's `transforms` and adds
to it. RenderSpec §9.1 holds that list as an array of operations, so it is not
one field: the list shows each entry it holds in the order the list gives, with a
button that removes that entry, and a form adds one. The form names the operation
— a `translate` by `x` and `y` millimetres, a `scale` by `sx` and `sy`, a `rotate`
by an `angle` in degrees clockwise about an optional `cx` and `cy` centre, or a
`matrix` of six numbers — and offers the numbers that operation publishes. A new
entry joins the end of the list, because §9.1 composes the list in the order it
holds and the object's own rotation and scale come before it, so each later entry
works on what the earlier ones left. The form refuses an entry whose required
number is empty or is not a number, so the list cannot make a document the server
must reject; a `matrix` starts at the identity, which changes nothing, so the
writer types only the numbers that place the object. An object whose last entry is
removed holds no list at all, as any other cleared optional property is removed.
The canvas draws the list as it stands, so a turn, a scale or a move the entry
makes can be seen without a render job.

The Add form names the place a new object joins: the Layer or group field lists
each layer and every group it holds, at any depth, in drawing order, so an object
can be put inside a group. A `group` is offered like any other type: RenderSpec
requires its `objects` list (§8.2.12) but names no least number of children, so a
new group starts with none and the writer adds one by naming the group in a later
Add. Every group the document then holds becomes a place the form offers, so a
group can sit inside a group. An object's id must be unique in its layer with the
group's children counted too (§11 rule 6), so the form refuses an id any object of
that layer already holds, wherever it sits. An `image` is offered when the document
registers an asset: RenderSpec requires its `asset_id` to be the id of an asset the
registry names (§8.3), so the form gives those ids as the choices of the Asset ID
field and a document that registers none offers no `image` at all. A `polyline`
and a `polygon` are offered: their
`points` list is written into the form as `x,y` pairs separated by spaces, such
as `0,0 10,0 10,5`, and the form refuses text that is not a number pair or a
`polygon` with fewer than the three points RenderSpec §8.2.7 names. The panel
edits the `points` list of a `polyline` or a `polygon` the same way: it shows the
stored pairs as that text, writes the list back when the text is valid, and refuses
text that is not a number pair or gives fewer points than the schema's minimum
— two for a `polyline` (§8.2.6) and three for a `polygon` (§8.2.7) — keeping the
stored list in the document and saying why in the panel's note. The field keeps
the text the writer typed until it is valid, so the list can be typed one
character at a time. The document's `fonts` list is edited in the Fonts section
(§7.1). A
`transforms` list has its own editor,
which the panel shows under those fields. Apart from the blank template, Add, Delete, the two order buttons and Move to, the screen
does not author a layout from nothing: it opens a stored template or starts a
blank one with a page and one empty layer, changes the objects the document holds,
renders it beside the form and stores a copy of it under a new id. `frontend/tests/editor.test.js` mounts the screen against a mocked
`fetch` and pins the read, the fields offered per object type, the property
removed when cleared, the required properties that keep their value, the numbers
the schema bounds kept where a value outside them is refused, the document name
and description edited with a blank name kept, the output options edited and
cleared back to the defaults, the
validate and save requests, the answers a change clears, the save's own answer,
the reasons shown on a rejection, the preview (the submitted `document`, the page
and its file, a fresh job per press, the page dropped on a change, a failed job's
reason and the stop on unmount, and the live preview: a page rendered after the
typing pauses and again on each change, an older job's poll and submission ignored
once a newer render starts, nothing rendered while it is off, the manual button
cancelling a waiting render, and a waiting render stopped when the toggle turns
off or the screen is left), the undo history: a change undone and redone, several
changes stepped back with a new edit clearing redo, a canvas drag undone in one
step, and the history cleared when another template opens or the document is
saved, the template the form creates with its reasons,
the blank template the form starts with its document and the template it then
edits, the id and the name it refuses, the question before a blank template
replaces unsaved changes, and the reason a refused store shows, the unsaved-changes question before another template and before a route change,
with Keep editing and with discard, and the browser's `beforeunload` question,
the draft autosave: a draft stored for unsaved edits and offered on the next
open with Restore the draft, Discard the draft removing it, undo back to the
stored document and Save clearing it, a separate draft per template, and the
draft removed when another template opens with the changes discarded,
the handles a selected object draws, the turn a drag on the round handle makes and
the scale its square handle makes, a group's child turned and scaled about its own
anchor when the group sits away from the page origin, the object Add joins (its required properties,
the layer or group it names, the types the
document does not offer, the values it refuses, the `points` list it reads for a
`polyline` and a `polygon`, the `points` list the panel shows, edits and refuses,
the Assets section: an asset added by hand and the image the Add form then
offers, an asset removed with its empty list dropped, the add form's refusals, an
asset kept while an image names it, a file uploaded through `POST /v1/assets` and
the registry entry it makes, the upload's refusals, a non-image upload that leaves
the registry unchanged, and the server's reason shown for a refused upload, and
the asset ids an `image` offers), the data rows: a row added for each variable
the content names and a row removed with the list dropped when the last one goes,
a first row added from a variable name, CSV rows imported with quoted values and
replacing the rows, CSV text refused with the rows kept, and the preview with a
chosen row sent as the job's `data` — once by the button and once after the live
wait — with a new choice dropping the page, a `group` and the
children a later Add puts inside it, at any depth, and an id a group's child already
holds, the duplicate button: a copy with a new id in the same place right after the
object and offset 2 mm, the next unused id for a second copy, a copied group with
new ids for its children, and a group's child copied inside its group, and the
object Delete removes: from a
layer, from a group, and from a layer it leaves empty, and the order buttons
move: one place back and one place forward in a layer, among a group's children,
and no further at either end, the move into a group at any depth, into another
layer and into a group of another layer, and back out to the layer, with the
document Validate sends, and the places the field offers and leaves out across the
whole document, a layer that already holds the object's id among them, and the layers the outline selects: a layer added at
the top of the drawing order, a layer renamed with an id the document holds
refused, a layer hidden with its objects off the canvas, an opacity the canvas
applies to a group's child, a layer's own values kept where the schema would
reject them, a layer moved one place back, and a layer deleted with its objects
and the last one kept, the canvas draws: the page or one label, every
object type in its own millimetres, the transforms and the `transforms` list the
document sets, opacity and visibility, the object a click selects, and one label
of a stock, the sheet view: every label frame on the page at its margins and
pitch with the objects repeated and clipped, the frames outside the page marked
with the count, the view following a stock change, and the checkbox offered only
with a stock, the `transforms` list the panel adds: a translate and a scale in the
order §9.1 reads them, a rotate about a named centre and a matrix, the entry the
form refuses, and the removal that leaves no list, the
drag: the distance a pointer travels, a group's own axes, a press that does not
move, and the answers a move clears, and the resize: a rect's two sizes, a
circle's and a qrcode's one size, a group's own axes, an object's own `transforms`
list, the smallest size it leaves, and the types that draw no handle. The create
form has been used in Chromium against a live backend, and so have the resize
handle: a `border_rect` of 88 × 27 mm became 117.65 × 42.67 mm in one drag and
76.14 × 21.12 mm in the next, the points form: a `polygon` made from
`0,0 5,0 0,5` joined the document, the canvas drew it, and Validate accepted the
document that carried it, and the asset field: on a document that registers
`logo`, the Type list offered `image` and the Asset ID field offered `logo`, and
the image the form added drew a 30 × 20 mm guide the server accepted, and the
canvas handles: on a 20 × 10 mm rect the round handle turned it to 22.71° and the
square handle scaled it to 1.67 across and 1.11 down, and on a card inside a group
turned 30° and scaled 1.6 × 1.2 the round handle turned it to −19.43° and stayed
on the pointer's ray about its anchor, and the square handle scaled it to 1.85
across and 1.41 down and landed 0.7 pixels from the pointer, and Validate accepted
the document, and the transforms form: on a `card` rect of 30 × 18 mm at 10, 10 mm
a `translate` by 5, 4 mm, a `rotate` of 25° about 10, 10 mm and a `matrix` whose
`e` was −2 drew `translate(10 10) translate(5 4) translate(10 10) rotate(25)
translate(-10 -10) matrix(1 0 0 1 -2 0)`, Validate accepted the document, and
removing the entries one at a time left the list empty and the shape back at
`translate(10 10)`. The tests
still mount the screen in jsdom against a mocked `fetch`, and the Move to field was
used in Chromium against a live backend: the field offered a `text` the layer and
the group above it, the `text` moved into the group and a barcode moved back out
to the layer, and Validate accepted the document that carried both. A second visit
moved a `text` from Text Content into Border Layer: the outline listed it under
Border Layer, the canvas drew it after that layer's border, the screen said it moved
into the layer, and Validate accepted the document. On a document whose Border Layer
already held the same id, the field offered the other layer alone and the hint said
why Border Layer was missing. The layer
panel was opened in Chromium against a live backend on a stored 90 × 29 mm
label: a layer renamed to `Entered` kept its five objects on the canvas, hiding
`Border Layer` left only the five text shapes, an opacity of 0.5 drew every text
shape at 0.5 while the border layer stayed at 1, the field refused 1.5 and kept
0.5, the layer moved back drew first, and Add a layer made a third layer above
the other two. The Assets section and Preview were exercised in Chromium against
a live backend on a blank 100 × 60 mm template: an asset `hand` was added by hand
as a base64 PNG data URI, `mark.png` was uploaded through the upload form and
registered as `mark` with the content URL the server answered, the Add form
offered `image` with both registry ids, an `image` naming `mark` was added,
Validate answered that it accepts the document, Save stored the registry and the
image, and Preview's job reached `completed` with a PDF that paints the uploaded
image at 10, 10 mm in a 20 × 10 mm box. Opening the stored template again showed
both registry entries and previewed the same page, and the browser logged no
error after the `pattern` fix. No browser has shown the live preview, the undo
history, the duplicate button, the Delete button, the order buttons, the Data
rows section, the Document and output form, the sheet view or the draft autosave
prompt against a live backend.

## Preview

`src/views/PreviewView.vue` shows the page a template renders. The API publishes
no preview operation, so a preview is a render job: the screen submits
`POST /v1/render-jobs` with the template id and `output.format`, reads
`GET /v1/render-jobs/{job_id}` every half second until the server records
`completed`, `failed` or `cancelled`, and then asks
`GET /v1/render-jobs/{job_id}/output` for the file. A PDF is shown in the page
from a blob URL; PostScript is handed to the browser's download, because a
browser does not display it. A job that failed shows the §5.5 `error` it carries,
and a rejection shows the §5.3 `errors`. The screen stops reading after a minute
and says so rather than spinning, and it stops when it is left.

`requestFile()` in `src/api/client.js` is the client's call for a file: it asks
for PDF, PostScript or a problem document and answers the blob with the media
type the server gave it, so a rejected output request still carries the problem
document's reasons.

A preview of a document that is not stored is not offered yet: it needs the
editor. The screen reads a template the server holds.
## Browser tests

`tests/browser/` holds the tests that drive a real browser. The unit tests mount
every screen in jsdom against a mocked `fetch`, so they cannot see a bundle that
builds but does not run: a router path the server answers with a 404, a module
that throws as it loads, a component that fails to mount in Chromium, or a
frontend that disagrees with the real backend.

`tests/browser/screens.spec.js` is the browser smoke test. It loads the built
`dist/` through `scripts/frontend_server.py` — the server the `app` image runs —
with `/v1` forwarded to `tests/browser/stub_backend.py`, and requires each of the
nine screens to render its heading and the shell with no uncaught error in the
page. Nine more cases cover the root redirect, the jobs, stocks, library, assets,
printers, calibration and print jobs lists, which must show the empty catalog
the stub answered, and the per-job render job page, which shows the stub's `404`
problem, so a bundle that cannot reach `/v1` fails too. The stub API answers
`/v1/health` and the collection lists (`/v1/render-jobs`, `/v1/templates`,
`/v1/stocks`, `/v1/calibrations`, `/v1/assets`, `/v1/print-jobs` and
`/v1/printers`) with the §6.2 envelope and serves nothing else; it stores nothing
and is not the backend.

`tests/browser/live_backend.spec.js` is one live test of the render job flow
against the real backend. `tests/browser/live_backend.py` starts the application
through uvicorn on `127.0.0.1:8101` with its process-local SQLite database and
auth off, so stored templates and jobs last only as long as the test run. A
second `scripts/frontend_server.py` on `127.0.0.1:4174` serves
the same bundle with `/v1` forwarded to that backend. The test stores three
templates through `POST /v1/templates`: a 40 × 40 sheet that takes the render
queue several seconds, a normal PDF label and a label with a translucent stroke.
It submits the slow job from the jobs form, opens its per-job page from the list
and cancels it; submits the normal job, opens it, refreshes until it completes,
clicks Download and checks the `<job_id>.pdf` name and `%PDF-` bytes; and submits
the translucent job as PostScript, opens it and checks the `failed` status, the
renderer's transparency message, `None yet` and the absence of Download and
Cancel. No uncaught page error escapes.

```bash
pip install -r backend/requirements.txt   # for the live backend test
npx playwright install chromium          # once per machine
npm run build
npm run test:browser
```

`build.assetsDir` in `vite.config.js` names `/static` for the bundle's hashed JS
and CSS instead of Vite's default `assets/`, because the Assets screen lives at
`/assets`. With the default directory, the server answered that router path with
the bundle's directory (a 404) instead of `index.html`. The configuration starts
the stub stack on `127.0.0.1:4173` and `127.0.0.1:8100` and the live stack on
`127.0.0.1:4174` and `127.0.0.1:8101`, so a dev server on `:5173` neither answers
for the bundle nor hides a broken build. `OLS_PYTHON` names the Python that
starts the servers when `python3` is not the right one. The **Frontend** CI job
sets up Python 3.12, installs `backend/requirements.txt`, builds the bundle,
installs Chromium and runs both browser suites.

## Serving the built app

The `app` target of `docker/frontend/Dockerfile` builds the bundle and serves it
with `scripts/frontend_server.py`. One address answers the browser: `/health` is
the container's health, `/v1/...` is forwarded to the backend named by
`OLS_API_URL` (`http://backend:8000` in the Compose stack), and every other path
is a file in `dist/`, with `index.html` for a router path so a reload of `/jobs`
is the app and not a 404. The forwarding keeps the app and the API on one
origin, like the dev server above, so the backend needs no cross-origin change.

```bash
BUILD_TARGET=app docker compose -f docker/docker-compose.yml build frontend
BUILD_TARGET=app docker compose -f docker/docker-compose.yml up -d
```

`docker compose up` builds the frontend and the backend applications, so the
stack serves this bundle and the API it forwards to. `BUILD_TARGET=stub` builds
the placeholders instead.

## Ownership

Owned by the **Frontend** subsystem. See [AGENTS.md](../AGENTS.md).
