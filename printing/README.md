# Printing

Print service for submitting rendered output to physical printers.

## Responsibilities

- Printer discovery (IPP)
- CUPS integration and queue management
- Calibration profile application ([CalibrationSpec](../specs/calibrationspec/))
- Print job history
- Raw PostScript submission
- Printer capability detection

## Status

Calibration is implemented in [calibration.py](calibration.py): the
CalibrationSpec Section 7 transform, Section 8 profile selection and the
Section 9.6 recommended-range warnings.

Selection follows the Section 8 precedence, where a `target` carrying only
informational fields (`media_type`) selects at the printer-only level exactly as
an absent `target` does ([ADR-0004](../docs/adr/ADR-0004-informational-target-selection.md)).
Profiles matching at one level are ordered by `metadata.updated_at`; when that
cannot order them the engine rejects with the `AJ-108` ambiguity error instead of
choosing, carrying the tied profile ids and the precedence level for the API's
`AJ-108` context ([RFC-0004](../rfcs/RFC-0004-ambiguous-profile-error-context.md));
that is why Section 6.1 recommends the timestamp for profiles that can only
match at the printer-only level.

The conformance suite verifies this module against ConformanceSpec `CP-CE`
(`CS-112`–`CS-119`) and `CS-122`, and uses it for `CS-106` (angle normalization)
and `CS-120` (YAML/JSON equivalence).

## Discovery

[ipp.py](ipp.py) is the IPP codec (RFC 8010): operation attributes encode to the
bytes a server parses, and a response decodes into its groups, status code and any
trailing document data. [cups.py](cups.py) is the client. `CupsClient` asks the
server `CUPS_SERVER` names for its queues (`CUPS-Get-Printers`) and asks one queue
for its own attributes (`Get-Printer-Attributes`), then maps the answer onto the
fields API §8.9 publishes for a `Printer`.

The mapping is literal, because the specification leaves no room for a guess.
`printer-name` is the `id`, `printer-info` the `name`, `printer-state` one of
`idle`, `processing`, `stopped` or `unknown`, and `printer-is-accepting-jobs` the
flag; a queue found on a CUPS scheduler is `connection: cups`. CUPS reports make
and model as the single `printer-make-and-model` string, so discovery carries it
whole as `make_and_model`: dividing it into the API's `make` and `model` would be a
split no specification authorizes, and the §8.9 route decides what to do with it. A
queue whose name does not match the `Printer.identifier` pattern is not reported,
because §8.9 requires the identifier to match and inventing one would rename a
printer. `CUPS_SERVER` is the endpoint a deployment already supplies, so discovery
adds no setting of its own, and IPP over HTTP is spoken with the standard library:
no CUPS binding and no vendor SDK.

Every request that names a queue gives it as the `identifier` the published pattern
accepts, because the name becomes both the request path and the `printer-uri`: a value
the pattern rejects is a `ValueError` before anything is sent, rather than a request
against another resource. A query waits `timeout` (ten seconds) for its answer; a
submission, which carries a whole document rather than an attribute list, waits
`submission_timeout` (sixty), so a slow link does not turn a large job into a failure.

## Capabilities

`CupsClient.get_capabilities` asks one queue the four attributes §8.9's
`PrinterCapabilities` is read from and maps them the way the schema names them.
`printer-resolution-supported` is `resolutions`, `color-supported` is
`color_supported`, and `sides-supported` is `duplex_supported`: the flag answers
whether any mode the printer reports is `two-sided`, so a printer that offers only
`one-sided` answers `false` while one that omits the attribute answers nothing at
all. `media-ready` is `media_sizes`, and a size is not a keyword alone: a PWG
5101.1 name states the size it designates in its last field
(`iso_a4_210x297mm`, `na_letter_8.5x11in`), so `width_mm` and `height_mm` are read
from the name rather than from a table kept in step beside it, with an inches
figure converted at 25.4 mm. A name that states no size is reported by name alone,
because the schema's dimensions are optional and inventing them would be worse than
omitting them.

A value is only used when it is the attribute's own type, and a resolution is only
reported when its units are dots per inch: the field is an integer dpi, and a
dots-per-centimetre figure is neither that number nor a whole one. Omitted
attributes leave their field empty, so a capability no printer claimed is
`null` rather than a guess.

## Reconciliation and the §8.9 routes

[discovery.py](discovery.py) is the pass API §8.9's discovery operation runs: it asks
the server for its queues once and then one capabilities question per queue, so a
printer is recorded whole rather than in two walks that could disagree about which
queues exist. A queue the listing reported and that then answers as absent is left
out — the scheduler no longer has it, so there is no capabilities answer to record —
and a server that cannot be reached, or that answers an IPP failure, is reported as
an error rather than as an empty printer list.

`backend/main.py` serves the four operations from this pass and the `printers` table
(`backend/storage.py`). `POST /v1/printers/discover` reconciles every discovered queue
in one transaction — recording a new one, rewriting one whose answer changed and
removing one the server stopped reporting — and answers the published
`PrinterDiscoveryResult`; `GET /v1/printers` lists the table in the §6.2 envelope,
`GET /v1/printers/{printer_id}` answers the recorded printer and its `/capabilities`
answers what that pass found, so reading a printer never depends on a CUPS server that
is up. A refresh that finds nothing changed does not restamp `updated_at`, and a
capability no printer reported is left out rather than answered `false`. CUPS reports
make and model as one string, so the route publishes it as `model`: the schema has no
combined field, and dividing the string into `make` and `model` would report a split
no specification defines. The endpoint is the `CUPS_SERVER` the backend service's
Compose file passes; a server nothing answers at, or one that answers an IPP failure,
is the `503` the operation publishes.

## Print submission

`CupsClient.submit_job` submits a rendered document to a discovered queue with the
standard `Print-Job` operation (RFC 8011 4.2.1). The document travels in the message
body after the end-of-attributes tag, so one request is the operation together with its
file; `printer-uri` names the queue the way discovery does, and `copies` is sent only
when the caller has one to state, because an omitted one is the printer's own default.
`document-format` is required: the protocol requires the client to state the media type
of the bytes it sends, and this module does not read a document to guess one. Success
means the scheduler took the job for the queue, and its answer names the job the
scheduler created (RFC 8011 4.2.1.2), which `submit_job` returns so the queue can
follow it; §8.8's `PrintJob` publishes no field for that id, so it stays in the
subsystem rather than on the resource. A queue the server no longer has is the same
refusal as a document the printer rejects, an IPP status `CupsStatusError` carries.

The specification-test job submits a document to its `ols-test` queue, so a real
scheduler accepting a job is verified there; the bytes and the `copies` omission are
pinned on any machine by a client whose transport records the request instead of
posting it.

## Raw PostScript

A job that renders to PostScript is submitted as the artifact the renderer emitted,
byte for byte: `Print-Job` states `application/postscript` and carries exactly those
bytes, so nothing converts, wraps or re-encodes the document on its way to the queue.
Which media type a document is sent as is the caller's to state, so the same transport
can put those bytes on a queue as `application/vnd.cups-raw`, the CUPS media type that
asks a scheduler to pass a document to the device without filtering; a served print job
states the artifact's own media type, because §8.8 publishes no field that would select
a raw path, and this module adds no operation to guess at one.

## Print execution

`backend/execution.py` runs the print queue over this transport. A `queued` job is
claimed as `rendering`, its document is built the way a render job's is, and the
CalibrationSpec Section 7 transform of the profile the submission settled is applied
after layout and before emission: `calibration.matrix` is that transform as
`[a, b, c, d, e, f]`, and `renderer.output.artifact` composes it into the page plan each
writer emits, with `scope: "label"` read in each label cell's own frame. The document
then goes to `submit_job`, which is the section's `printing` step; the scheduler's job
id is recorded beside the job, and the job stays `printing` until the scheduler reports
how it ended, which the queue reads with `Get-Job-Attributes` on each pass. A renderer
or printer that refuses the submission ends `failed` with the §5.5 `error` the resource
carries. A profile disabled since submission applies nothing (Section 9.8).

## Job history

`CupsClient.get_jobs` reads a queue's jobs with the standard `Get-Jobs` operation
(RFC 8011 4.2.6). `which-jobs` is the selection the section defines: `completed` —
the default — is the scheduler's finished history, which covers `completed`,
`canceled` and `aborted` jobs rather than `completed` alone, while `all` asks for the
queue's whole list. Each job group becomes a `PrinterJob`: `job-id` is the
`identifier`, `job-name` the `name`, `job-state` the keyword RFC 8011 4.3.7 numbers
(`pending` through `completed`, and `unknown` for a number outside that vocabulary),
and `time-at-completed` the UTC moment it states, absent when the answer states none.
The records are ordered by id, newest first, so a history reads the way a queue fills.
A queue the server does not have is the IPP status `CupsStatusError` carries, the same
refusal a submission to it earns.

No API operation serves this. §8.8's job resources report the jobs this service
accepted, and the section publishes no operation for the printer's own job list, so
the history is read by the subsystem and not reported on a resource.

## Printer-side job tracking

`CupsClient.get_job` follows one scheduler-held job with the standard
`Get-Job-Attributes` operation (RFC 8011 4.3.4). The decision §8.8 leaves open is
narrower than it looks: the section publishes `printing` as a status and `progress` as a
number from 0 to 100, but neither the printer's job id nor a progress value of its own,
so the scheduler may say how the job is doing and not what to call it. The queue
therefore records the job id `Print-Job` answers with — in the `print_job_tracking`
table, beside the resource, because the published `PrintJob` has no field for it — and
reads the scheduler's `job-state` on each pass: the job stays `printing` while the
scheduler holds it, and becomes `completed`, `cancelled` or `failed` when the scheduler
reports it finished, was cancelled, or was aborted. A job the scheduler no longer
reports at all is `failed` as `not-found`. Progress is read from
`job-impressions`/`job-impressions-completed` (RFC 8011 5.3.17.2) only when the
scheduler states both, because a percentage without a stated total would have to be
invented; otherwise it stays where the job left it, and completion sets it to 100. One
queue prints its jobs in order, so a second submission waits while the first is still
`printing`.

## Cancelling a print job

`CupsClient.cancel_job` stops a job the scheduler holds with the standard
`Cancel-Job` operation (RFC 8011 4.3.3). It names the job by the same `/jobs/{id}`
URI `Get-Job-Attributes` reads, and it asks for no attributes back, because the
answer is only the scheduler's status. `DELETE /v1/print-jobs/{job_id}` cancels the
job §8.8 publishes and then asks the scheduler to cancel the copy it holds, when
`print_job_tracking` recorded one for that job; a job that had not reached the
printer yet has no id to name, so nothing is sent, and a job cancelled while its
submission was still in flight stops the job the answer has just named. Two
scheduler answers mean there is nothing left to stop — a job the server no longer
has, and one it will not cancel because it has already finished — so they are
`False` rather than failures, while any other refusal is the IPP status
`CupsStatusError` carries.

§8.8 publishes no answer for a scheduler that refuses or cannot be reached, so that
refusal cannot change the status the resource reports: the service's cancellation
stands, and the printer keeps the job it would not stop. That is the one case where
`cancelled` can be reported for a job the device still prints.

## Queue management

`CupsClient.pause_printer` and `CupsClient.resume_printer` stop and start a queue with
RFC 8011's standard `Pause-Printer` (4.2.7) and `Resume-Printer` (4.2.8) operations. A
paused queue keeps the jobs it holds: they stay queued and the scheduler prints them once
the queue is resumed, so a misbehaving device is taken out of service without losing the
jobs already taken. Both answer `False` when the server has no such queue — the same
"nothing there" a read of it reports — and any other refusal is the IPP status
`CupsStatusError` carries; a scheduler treats queue management as administrative, so a
client with no credential for it is refused rather than obeyed.

A scheduler asks the caller to authenticate for those two operations. `CupsClient`
accepts an optional HTTP Basic username and password (RFC 7617) and sends the
`Authorization` header on every request it makes; without them it sends none. A
credential is one whole pair or absent, because half of one would state a secret the
caller did not give, and a username cannot contain the colon that joins the pair. Basic
credentials travel unencrypted, so they belong on the loopback or another trusted link,
which is where the specification-test peer runs.

Two things this does not do, because the standards do not offer them here. `Purge-Jobs`
is deprecated in RFC 8011, which says a new implementation should not support it, and it
destroys the history `get_jobs` reads. Whether a queue accepts new jobs is the
`printer-is-accepting-jobs` attribute, which RFC 3380 makes read-only; CUPS changes it
through its own accept and reject operations, and this module speaks no vendor operation
beyond the queue listing `CUPS-Get-Printers` that discovery already needs.

No API operation serves this. §8.9 publishes reads of a printer and its capabilities,
not a way to change its state, so queue management is a capability of the subsystem.

## What remains

- **A printer.** The specification-test job starts `cupsd` and `ippeveprinter`, so
  discovery is verified against a real CUPS server, but that peer is a test
  printer: its media, resolution, colour and sides attributes are its own defaults
  rather than a device's, so the physical-printing checks still need hardware. A
  Windows development host has no CUPS at all — no `cupsd`, and nothing listens on
  `127.0.0.1:631` — while the Compose stack defines no CUPS service: it passes an
  empty `CUPS_SERVER` and a spool volume, and the printing image installs
  `cups-client` and `ipp-usb`, a client and a USB bridge rather than a daemon.

## Measuring printed geometry

[tests/test_printing_geometry.py](../tests/test_printing_geometry.py) measures where a
label lands, as far as a virtual device can show it (ConformanceSpec 13.2). The
specification-test job starts a second `ippeveprinter` whose `-a` file declares
`na_letter_8.5x11in` media and `300` dpi
([tests/fixtures/ipp_geometry_printer.conf](../tests/fixtures/ipp_geometry_printer.conf)),
behind a raw CUPS queue, so the document reaches the device unchanged. The test renders
the published Avery 5160 stock with a 5 mm mark at every label frame's origin, submits
it, reads the document the device spooled, and rasterizes it at the dpi the device
declares: every mark must sit within `0.5` mm of the origin the stock's margins and
pitch state, the span within `0.5%`, and the top row within `0.2` degrees.

That is the print path up to the device input, and it is not paper. `PH-104` (feed
repeatability) and a device's own mechanical error still need hardware, so §13.2's
physical requirements stay `not-tested` and nothing here claims them.

## Testing against the peer

The specification-test job starts `cupsd` and `ippeveprinter` (from `cups-ipp-utils`),
creates one driverless queue named `ols-test` for `ipp://localhost:8631/ipp/print`, and
exports `CUPS_SERVER=localhost:631`. [tests/test_printing_peer.py](../tests/test_printing_peer.py)
asks that server for its queues; `OPENLABEL_CUPS_REQUIRED=1`, which the job sets, makes
a missing peer a failure, and without it a host with no CUPS skips the tests and names
why. [tests/test_printing_cups.py](../tests/test_printing_cups.py) asks the same server
through `CupsClient` — the listing, one queue's attributes, its capabilities, a
submitted document, an unknown queue — and pins the §8.9 field mappings and the
`Print-Job` request bytes anywhere, while
[tests/test_printing_ipp.py](../tests/test_printing_ipp.py) pins the codec's bytes
without a server. [tests/test_printing_discovery.py](../tests/test_printing_discovery.py)
runs the discovery pass and [tests/test_printers.py](../tests/test_printers.py) the four
operations, against a stub client everywhere and against this peer where it runs, so
the reconciliation is checked on a host with no CUPS as well as on one with a queue.
The same tests follow a submitted document by the job id the scheduler's answer names
and require the scheduler to report it `completed`, which is the printer-side tracking
`backend/execution.py` uses for a print job.

The job also creates a password-bearing account in the scheduler's `SystemGroup` and
exports it as `OPENLABEL_CUPS_USERNAME` and `OPENLABEL_CUPS_PASSWORD`, which a pause
requires. [tests/test_printing_cups.py](../tests/test_printing_cups.py) pauses
`ols-test` with that credential, submits a document, requires the job to stay unprinted
(`pending` or `pending-held`, never `processing`), resumes the queue inside a `finally`,
and waits for the scheduler to report the job `completed`.

## Ownership

Owned by the **Printing** subsystem. See [AGENTS.md](../AGENTS.md).
