# Conformance Claim

This document is the published conformance claim ConformanceSpec §15 asks for. It
names the profiles the reference implementation in this repository claims, the
versions evaluated, where the report is produced, and every result that is not a
pass together with its reason.

## Implementation

| Component | Version |
|-----------|---------|
| OpenLabelServer reference implementation (`backend/`, `renderer/`, `printing/`) | 1.0 (unreleased `main`) |
| RenderSpec | 1.0 |
| StockSpec | 1.0 |
| CalibrationSpec | 1.0 |
| REST API | 1.0 |
| ConformanceSpec | 1.0 |

## Claimed profiles

| Profile | Scope |
|---------|-------|
| `CP-RS` | RenderSpec document validation |
| `CP-ST` | StockSpec document validation |
| `CP-CAL` | CalibrationSpec document validation |
| `CP-CE` | Calibration engine (`printing/calibration.py`) |
| `CP-API` | REST API server (`backend/main.py`), driven in process by `tests/conformance/api_cases.py` |

`CP-RND` (renderer output and determinism), `CP-PIPE` (pipeline and physical
output) and `CP-CLI` (API client) are **not claimed**. Their checks run where they
can — the renderer and determinism cases are part of the same suite — but the
profiles are not claimed until the remaining `RO-*`, `DT-*` and `PL-*`
requirements, including the cross-environment comparison `DT-102`, are verified.

## Report

The report is the JSON document ConformanceSpec §16 defines, produced by the suite
in this repository:

```bash
python3 tests/conformance/runner.py --json
# or, with the artifact CI publishes:
CONFORMANCE_REPORT=conformance-report.json bash scripts/test.sh
```

The **Specification Tests** workflow uploads it as the `conformance-report`
artifact and renders it as the run's job summary, one row per claimed profile with
its pass, fail, not-tested and not-applicable counts. A report covers a whole
profile, so `--json` cannot be combined with `--filter`.

No requirement of a claimed profile fails. One `CP-API` requirement is
`not-applicable`, and six requirements across the claimed profiles are `not-tested`
— two in `CP-API` and four in the document profiles; each is listed below with the
reason the report carries.

## Results that are not passes

| Requirement | Status | Reason |
|-------------|--------|--------|
| `AP-114` | not-applicable | API §10.1 makes rate limiting conditional ("when rate limiting is enforced"); this implementation enforces none, so the clause is not triggered. |
| `AP-113` | not-tested | The requirement binds an API **client** to tolerate unknown response properties. A REST API server has no clause to observe, and CP-CLI owns the client obligation. |
| `AJ-103` | not-tested | No valid StockSpec translates into an invalid RenderSpec under v1.0: §9.2.1 copies ten fields whose RenderSpec and StockSpec constraints are identical (and StockSpec's own rules are stricter), so the requirement's condition cannot occur. See the limitation below. |
| `SS-116` | not-tested | The stock-to-RenderSpec translation is observed through `CP-API`, by `AJ-102` and `AJ-107`. |
| `SS-117` | not-tested | The conflicting-inline-stock rule is observed through `CP-API`, by `AJ-102`. |
| `SS-120` | not-tested | Catalog uniqueness of `metadata.id` is observed through `CP-API`, by `AR-104`. |
| `CS-110` | not-tested | Strict-mode rejection is the common rule `CN-104`, whose case runs; a second case would restate it. |

## Environments

The report names the operating system, architecture, Python runtime, suite commit
and zlib build of every run, because a digest that differs between environments
cannot be explained without them. The **Specification Tests** workflow runs the
suite on Linux and a determinism job on Windows.

`DT-102` — byte-identical output across operating systems or architectures — is
**not** verified: `CP-RND` is not claimed, and no job compares digests across
environments yet. Golden artifacts are byte-pinned within one environment.

## Limitations

- **`AJ-103`.** The requirement cannot be observed under v1.0 without changing the
  specification: making the mapping lossy (a derived pitch, a unit conversion, a
  newly mapped field with a stricter RenderSpec bound) would create the failure
  mode the requirement describes rather than close a verification gap. The
  response the requirement names is exercised from a stock the catalog holds from
  before it validated its documents (`AP-107`'s `stock-translation-failed`
  fixture); that is evidence about the answer, not about a valid StockSpec reaching
  the code, and it is not counted as if it were. The requirement is reported
  `not-tested`, and this paragraph is its justification. It becomes observable, and
  its case becomes writable, when the mapping or the constraint sets diverge — a
  change that arrives as an RFC against the specification that owns it.
- **`AP-113`.** AP-113 is a client obligation, and ConformanceSpec §3 assigns only
  its client clause to `CP-CLI` while `CP-API`'s `AP-*` set still contains it. The
  suite reports it `not-tested` with that reason rather than asserting that a test
  client tolerates an unknown property, which would say nothing about this server.
  A ConformanceSpec clarification moving the requirement out of `CP-API` — or
  defining the server clause it implies — is pending; until one lands, this claim
  carries that one `not-tested` result.
- **`AP-114` and the `429` fixture.** With no rate limiting enforced, the clause
  does not bind and the §18 fixture for a rate-limited response has nothing to
  exercise. Both are recorded here rather than implemented for a test.
- **Physical output.** No printer is available to the suite, so `PH-*` is not
  tested and `CP-PIPE` is not claimed. The geometry peer measures the print path up
  to the device input, and nothing here claims paper.
- **Performance.** The `PF-*` targets are not measured by the suite and are not
  claimed.

## Reproducing

```bash
python3 tests/conformance/runner.py            # every case, one line each
python3 tests/conformance/runner.py --filter   # only one requirement prefix
python3 tests/conformance/runner.py --json     # the ConformanceSpec report
python3 scripts/conformance_summary.py --check # the job summary renders every profile
```

The report is validated against `CR-1`–`CR-7` and the published JSON Schema
(`specs/conformance/schema.json`) before it is printed; a run whose report does not
hold exits non-zero.
