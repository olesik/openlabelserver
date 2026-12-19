# Performance benchmarks

This directory holds the repeatable `CP-PERF` benchmarks from
[ConformanceSpec §14](../../specs/conformance/specification.md#14-performance-conformance-cp-perf-optional).
The thresholds and workload sizes are in [thresholds.json](thresholds.json) and
match the published limits; the runner is [benchmark.py](benchmark.py). The
optional `CP-PERF` profile stays unclaimed in [CONFORMANCE.md](../../CONFORMANCE.md),
and these results are published as their own report, not the conformance report.

## Requirements and method

All requirements use the published example
[`specs/renderspec/examples/simple_label.json`](../../specs/renderspec/examples/simple_label.json):
one label with two text objects and one rectangle, rendered to PDF. Timed
requirements run one warm-up sample and report the median of five samples.
The target reference hardware in ConformanceSpec §14 is `4` vCPU and `8 GiB` RAM;
the report records the actual operating system, architecture, Python version and
CPU count.

| Requirement | Limit | Workload | Measurement |
|-------------|-------|----------|-------------|
| `PF-101` | under `500` ms | `renderer.output.artifact(document, format="pdf")` | Median of five in-process single-label PDF renders after one warm-up. |
| `PF-102` | under `250` ms | The preview path `PreviewView.vue` uses: `POST /v1/render-jobs`, poll the job to completion, download `/v1/render-jobs/{job_id}/output` | Median of five preview jobs after one warm-up, against a real uvicorn server. |
| `PF-103` | under `512` MB | A fresh child process renders the document to PDF | Median peak resident memory of five fresh processes after one warm-up process. |
| `PF-104` | every response under `1` s | Ten concurrent clients each read `GET /v1/templates/{template_id}` ten times | Maximum response time; every read must answer `200` with the stored template. |
| `PF-105` | `100` concurrent queued jobs | One hundred concurrent submissions of `POST /v1/render-jobs` from one hundred client threads | All `202` accepted, `100` unique `rnd_` ids, all `100` completed, collection grows by `100`, and every output downloads as a `%PDF-` artifact. |

`PF-102` measures the API preview render-job flow because the REST API publishes
no separate preview operation: both the preview screen and the editor preview
submit a render job and fetch its PDF. `PF-103` reports peak RSS from
`resource.getrusage(RUSAGE_SELF)` on POSIX and
`GetProcessMemoryInfo(PeakWorkingSetSize)` on Windows.

`PF-104` and `PF-105` start one real `uvicorn` server on `127.0.0.1` with a
temporary SQLite database (`OPENLABEL_DATABASE`) and seed the published example
through `POST /v1/templates`. `PF-102` stores its warm-up and measured jobs
first; `PF-105` measures its own collection growth from the count before its
submissions. Each benchmark stops its server and removes the temporary database.

## Running

From the repository root, with the backend dependencies installed:

```bash
python3 tests/performance/benchmark.py --report performance-report.json
```

Use `--thresholds PATH` to test another thresholds file. Without `--report`,
the JSON report goes to standard output. The command prints one line per
requirement and a summary to standard error, writes the JSON report, and exits
`0` only when all five requirements pass; any failed limit, server error,
invalid submission or missing artifact exits non-zero.

The report carries the suite name, profile, timestamp, environment, thresholds,
one result per `PF-*` requirement with its metric, measured value, comparison,
limit, samples, details and any workload counters, plus `summary` counts.

## CI

The **Performance** job in [`.github/workflows/test.yml`](../../.github/workflows/test.yml)
runs the benchmark on `ubuntu-latest`, uploads `performance-report.json` as the
`performance-report` artifact even when the benchmark fails, and fails the job
when any `PF-*` requirement fails. It is separate from **Specification Tests**
so performance results do not enter the conformance report.

Unit tests for the thresholds, judging rules, report writer and measurement
helpers are in [`tests/test_performance_benchmarks.py`](../test_performance_benchmarks.py)
and run from `scripts/test.sh`.
