# RFC-0007: `AP-113` Is an API Client Requirement

- **Status:** Accepted
- **Author(s):** OpenLabelServer maintainers
- **Created:** 2026-12-06
- **Updated:** 2026-12-06
- **Accepted:** 2026-12-06
- **Specification:** ConformanceSpec v1.0

## Summary

`AP-113` — "An API client MUST tolerate unknown JSON properties in responses and
SHOULD ignore undocumented headers" — constrains a client, but §3's profile table
puts every `AP-*` requirement in `CP-API`, whose implementation class is "REST API
server". This RFC moves `AP-113` into `CP-CLI`'s requirement set and leaves its ID
and text unchanged. `CP-API` becomes the protocol, resource, cross-specification
and RFC-0001 requirements it is actually about.

Accepted on 2026-12-06; the profile table, Section 10.1, the suite's `CP-API` set
and the published claim changed in the same change.

## Motivation

### The requirement is about clients

Read the sentence: it says what a *client* must do with a response. Nothing a
server returns can satisfy it, and nothing a server does can break it. A server
that emits a perfect response and a server that emits a broken one are equally
compatible with `AP-113`; only the reader of the response can fail it.

`CP-API`'s implementation class is "REST API server" (§3). A requirement that a
server cannot satisfy is not a statement about servers.

### The profile table is internally inconsistent

§3 gives `CP-CLI` the prefix "`AP-113` (client clause only)". The parenthetical
implies there is a *server* clause of `AP-113` as well — one that `CP-API` would
cover. §10.1 defines no such clause: the requirement is one sentence about
clients, with one verification ("feed a response with an extra property to the
client; it MUST NOT fail") that names a client as the subject of both the actor
and the test. So either a server clause exists and is unwritten, or the
parenthetical is wrong. This RFC takes the second reading.

### It blocks a CP-API claim today

The reference suite executes every `CP-API` requirement against
[`backend/main.py`](../backend/main.py) in process. `AP-113` is the one it cannot
execute, so it is reported `not-tested` with the reason recorded in
[`CONFORMANCE.md`](../CONFORMANCE.md). The suite's own reason already reads the
requirement the way this RFC does — "an API client obligation with no server-side
clause, so a REST API server cannot observe it; CP-CLI owns that clause and a
ConformanceSpec clarification is pending" — and this is that clarification.

ConformanceSpec §15 forbids claiming a profile whose mandatory requirements
include "any `fail` or unjustified `not-tested` result". Whether that entry is
*justified* is a judgement about wording, not a fact the implementation can
settle: the requirement is either in scope for a server or it is not, and the
table says both. A claim that rests on a judgement of justification is weaker
than one where every requirement was either executed or is conditional by its
own text.

### Existing text already treats it as a client rule

[RFC-0004](RFC-0004-ambiguous-profile-error-context.md) introduces an open
`context` object and says: "Keys are defined per `code`; clients MUST ignore keys
they do not understand (ConformanceSpec `AP-113`)." That is the requirement doing
what a client requirement does — constraining the reader so the writer can grow
the payload. Moving its profile membership does not disturb that reference: the ID
and the text are unchanged.

## Detailed design

### 1. Profile table (§3)

| Profile | Implementation class | Requirement prefixes |
| :--- | :--- | :--- |
| `CP-API` | REST API server | `CN-*`, `AP-101`–`AP-112`, `AP-114`, `AP-115`, `AR-*`, `AJ-*`, `AQ-*` |
| `CP-CLI` | API client | `AP-113` |

`AP-101`–`AP-112`, `AP-114` and `AP-115` are written out rather than left as
`AP-*` so the exclusion is visible in the table instead of in a footnote. No
other profile row changes.

`CP-API`'s claim rule 3 (§3) is unaffected: a `CP-API` claim still requires
`CP-RS`, `CP-ST` and `CP-CAL`.

### 2. Section 10.1 keeps the requirement and gains one sentence

Requirement IDs are permanent (§17.1), so `AP-113` stays where it is and is
still found by search. §10.1 gains an introductory sentence stating that every
requirement in the section constrains the server except `AP-113`, which
constrains a client and is evaluated under `CP-CLI`. The row itself keeps its ID,
its MUST and its SHOULD.

### 3. `AP-113`'s verification names the client under test

The verification column becomes:

> Feed a response carrying an unknown JSON member and an undocumented header to
> the client under test; the client MUST complete without failing. Observed only
> by a `CP-CLI` claim.

`RFC-0004`'s `context` object is the natural fixture: a validation-error entry
with an unknown key inside `context`, plus a response header the client does not
document. Today's wording ("feed a response with an extra property to the
client") already says this; the addition names the header clause the requirement
states and the profile that evaluates it.

### 4. What changes for a claim

| Claim | Before | After |
| :--- | :--- | :--- |
| `CP-API` | must satisfy `AP-113`, which a server cannot observe | `AP-113` is out of scope; every remaining requirement is executable or conditional |
| `CP-CLI` | `AP-113` "client clause only" | `AP-113`, whole |

The reference implementation claims `CP-API` and does not claim `CP-CLI`: it
ships no API client, only the test client the suite drives the server with, and a
test client proving that it tolerates an unknown member says nothing about a
product's client.

### 5. Reference suite on acceptance

- [`tests/conformance/runner.py`](../tests/conformance/runner.py): `CP-API`'s
  `_ids("AP", 101, 115)` becomes `_ids("AP", 101, 112) + ["AP-114", "AP-115"]`,
  the same range minus `AP-113`; the `NOT_TESTED_REASONS["AP-113"]` entry is
  deleted, because nothing reports it any more.
- No `CP-CLI` profile is added to `PROFILE_REQUIREMENTS` in the same change. The
  suite has no client to run `AP-113` against, and a profile listed but never
  executed would put a `not-tested` entry exactly where this RFC removes one.
- [`CONFORMANCE.md`](../CONFORMANCE.md): the `AP-113` row leaves "Results that are
  not passes" and the limitations list; the claim gains a sentence saying no
  `CP-CLI` claim is made and why.
- The report keeps `"conformance": "1.0"`; see the versioning question below.

## Specification impact

| Location | Change |
| :--- | :--- |
| [ConformanceSpec §3](../specs/conformance/specification.md) | `CP-API` and `CP-CLI` rows; one sentence after the table |
| [ConformanceSpec §10.1](../specs/conformance/specification.md) | Introductory sentence placing `AP-113` under `CP-CLI`; `AP-113`'s verification names the client and the header clause |
| [`tests/conformance/runner.py`](../tests/conformance/runner.py) | `CP-API` list; `AP-113` reason removed |
| [`CONFORMANCE.md`](../CONFORMANCE.md), [`tests/conformance/README.md`](../tests/conformance/README.md), [`CHECKLIST.md`](../CHECKLIST.md) | Records of the result |
| [`rfcs/README.md`](README.md) | Status row for this RFC |

No schema, example document, OpenAPI contract or API behaviour changes. No
requirement is added, removed, retired or reworded in its MUST/SHOULD clause; no
ID is reused.

## Backward compatibility

- **IDs and text.** `AP-113` keeps both. Anything citing it — RFC-0004 among
  them — keeps pointing at the same rule.
- **`CP-API` claims.** Strictly easier: one requirement that no server can
  observe leaves the set. A claim that covered it before still covers the rest.
- **`CP-CLI` claims.** The obligation is the same rule the profile already named.
  The parenthetical "(client clause only)" disappears, which removes the
  suggestion that a server clause exists; an implementation that claimed
  `CP-CLI` while failing to tolerate unknown members was never conformant, and
  this change does not make it so.
- **`CR-4`.** No requirement becomes `not-applicable`; the change is to profile
  membership, not to a status.
- **Versions.** Every other RFC in this repository edited the v1.0 text in place
  while the specifications are unreleased ([RFC-0001](RFC-0001-api-validation-and-idempotency-corrections.md),
  [RFC-0004](RFC-0004-ambiguous-profile-error-context.md)), and this proposal
  follows that practice: ConformanceSpec v1.0 is amended, and its report format
  is untouched.

## Alternatives considered

- **Observe `AP-113` in the API suite.** Rejected. The only client the suite owns
  is its own `TestClient`; requiring it to ignore an unknown member would pass
  against every server, including one that returns a body no client could parse.
  It is evidence about the harness, not about the implementation.
- **Keep `AP-113` in `CP-API` and write the missing server clause.** Rejected.
  The only server-side rules in this area are the opposite of tolerance: the
  RenderSpec, StockSpec and CalibrationSpec schemas set `additionalProperties:
  false`, so a server *must* reject unknown properties in documents. A server
  clause about tolerating unknown properties in requests would contradict the
  domain schemas, and the requirement's text is about responses anyway.
- **Report `AP-113` as `not-applicable`.** Rejected. `CR-4` allows
  `not-applicable` for a requirement of a claimed profile only when "the
  requirement's text explicitly allows it". `AP-113` has no conditional clause;
  `AP-114` does ("When rate limiting is enforced"), which is why that one is
  `not-applicable` and this one cannot be.
- **Retire `AP-113`.** Rejected. §17.1 makes IDs permanent and the rule has value:
  it is what makes an additive response change like RFC-0004's `context` safe for
  existing clients. Retiring it would remove the guarantee, not the confusion.
- **Leave the table and rely on a justified `not-tested`.** Rejected. It makes
  every `CP-API` claim depend on a reviewer accepting "a server cannot observe a
  client rule" as justification, and it leaves the table saying two things at
  once — `CP-API` owns `AP-*`, and `CP-CLI` owns `AP-113`'s client clause.

## Unresolved questions

- **Versioning (resolved on acceptance).** The amendment stays inside
  ConformanceSpec v1.0, as RFC-0001 and RFC-0004 did, because nothing is tagged
  yet. Once v1.0 is released, a change to what a claim covers is a minor revision
  and the report's `conformance` value moves with it.
- **Does `CP-CLI` also include the common rules?** Every other profile lists
  `CN-*`; `CP-CLI` lists `AP-113` alone. The common rules are about validating
  domain documents, which an API client does not do, so this RFC leaves the
  row as it is — but the asymmetry deserves an explicit sentence in §3 if the
  profile is ever claimed.
- **Should the suite ever claim `CP-CLI`?** That needs a client the repository
  owns — not the test harness — and a fixture for the header clause. Out of scope
  here; recorded so the gap is not lost.
- **Should client requirements get their own section?** `AP-113` stays in §10.1
  because IDs are permanent, but a future ConformanceSpec revision could group
  client rules into a section of their own and leave the IDs where they are.
