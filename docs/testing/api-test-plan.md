# Test plan — the xcore SDMX API

Date: 2026-09-25. Status: draft for review.
Companion: [`client-test-plan.md`](./client-test-plan.md) (the Python client).

This plan is for two audiences. **The xcore service team** gets a conformance
suite that says what the service must do to be a correct SDMX 3.0
implementation, and which of its current behaviours fall short. **The py_xcore
maintainers** get a drift suite that says when the service changed, in either
direction, so the client's workarounds can be kept or retired on evidence.

Everything here builds on the as-built description in [`docs/api/`](../api/),
reconstructed by probing because the service ships no documentation of its own:
[`openapi.yaml`](../api/openapi.yaml), the 51-entry deviation register
[`DEVIATIONS.md`](../api/DEVIATIONS.md), the captured payloads in
[`examples/`](../api/examples/), and the executable probes in
[`probes.yaml`](../api/probes.yaml). Read `DEVIATIONS.md` first; this plan
refers to its entries by id (`D-nn`) throughout.

---

## 1. Scope

**System under test.** The xcore SDMX service, QA instance:
`https://idpms-qa.worldbank.org/disseminate/sdmx`. Its read surface is the 15
`GET` operations in `openapi.yaml:139-635`: `/data` (2), `/structure` (2),
`/availability` (3), `/schema` (1), `/metadata` (4), `/registration` (3).

**Baseline.** SDMX-REST **v2.0.0** and SDMX-JSON **2.0.0** — the versions that
target SDMX 3.0. Not the 3.1 material, which reports 3–9 spurious errors per
payload ([`schemas/PROVENANCE.md`](../api/schemas/PROVENANCE.md)).

**In scope.** Routing, query grammar and parameter semantics, status codes and
error bodies, content negotiation and HTTP headers, payload conformance, data
integrity across requests, and light non-functional characterisation.

**Out of scope.**

- **Write verbs.** `POST`/`PUT`/`DELETE` on `/structure` were never probed
  (`DEVIATIONS.md` "Unverified surface"). Testing them needs explicit
  authorisation to write to QA; until then they are not tested, not guessed.
- **Load, soak and stress testing.** QA is a shared instance. Section 5-J covers
  the light characterisation that is in scope.
- **Production.** QA is the only verified instance. The suite takes its base URL
  from `XCORE_BASE_URL`, so it can be pointed at production once one is named,
  but no production URL appears anywhere in this repository today.

---

## 2. Two lanes, one source

The same requests answer two different questions, so they are asserted twice.

| | **Conformance lane** | **Drift lane** |
|---|---|---|
| Question | Does the service do what SDMX 3.0 requires? | Does the service still do what we documented? |
| Expectation | The standard | The as-built behaviour (`openapi.yaml`, `DEVIATIONS.md`, `examples/`) |
| A known deviation | **fails**, and the failure names `D-nn · severity` | **passes** — it is documented behaviour |
| A fixed deviation | starts passing | **fails**: the register, the spec and a workaround are now stale |
| Audience | xcore service team | py_xcore maintainers |
| Runner | Insomnia (collection with generated assertions) | pytest |
| Goal state | all green | all green, always |

```mermaid
flowchart LR
    P["docs/api/probes.yaml<br/>request + standard: + observed:"]
    D["DEVIATIONS.md<br/>titles, severities"]
    P --> B["scripts/build_insomnia.py"]
    D --> B
    B --> I["Insomnia collection<br/>afterResponseScript from standard:"]
    P --> T["pytest drift module<br/>parametrized over observed:"]
    I --> C["Conformance report<br/>(xcore team)"]
    T --> R["Scheduled live report<br/>on Posit Connect"]
```

### 2.1 The single source: `probes.yaml`

`probes.yaml` already holds a control/deviation request pair for **all 51**
register entries and generates the Insomnia collection
(`docs/api/insomnia/py-xcore-deviations.insomnia_v4.json`, 140 requests). What
it lacks is anything a machine can assert: every `expect:` is free text, and
every generated request has an empty `afterResponseScript`.

Each request gains two structured blocks. The free-text `expect:` becomes
`note:`.

```yaml
- name: deviation — an unrecognised attributes value strips attributes
  path: /data/dataflow/{flow}
  query: {attributes: TYPO}
  standard:                 # conformance lane — what SDMX requires
    basis: normative        # normative | extension | recommended
    status: [400]
  observed:                 # drift lane — what the service does today
    status: [200]
    content_type: application/json
    body: {observation_attributes: none}
  note: |
    Free text, as `expect:` was.
```

- `basis` says how strong the expectation is. **normative** cites SDMX-REST
  v2.0.0 or SDMX-JSON 2.0.0. **extension** covers post-baseline surface such as
  `limit`/`offset`/`sort` (SDMX-REST 2.2.x) and the non-normative `format=`
  extension. **recommended** covers entries where the standard is silent — D-08
  (too many key components) and D-24 (index stability) — so the xcore team can
  see which failures are standards violations and which are design advice.
- `body` uses a **small closed vocabulary of predicates**, each implemented once
  in the generator (JavaScript) and once in the pytest module (Python):
  `observations` (count or `{min, max}`), `json_valid`, `body_empty`,
  `message_matches` (regex), `observation_attributes`, `measures`,
  `data_shape` (`structures` vs `structure`), `action`, and `header`
  (`{name: value | absent}`). Anything richer is a pytest-only check (§2.2).
- **Control requests** — the ones that behave correctly — carry identical
  `standard:` and `observed:` blocks, and pass in both lanes.
- An offline test (extending `tests/test_insomnia_collection.py`, which already
  proves the committed collection equals a fresh build) fails if any request
  lacks either block, or uses a predicate outside the vocabulary.

### 2.2 What stays in pytest only

Insomnia after-response scripts check one response at a time. Three kinds of
check need more, and live only in the drift lane:

- **Multi-request invariants** (§5-H) — paging, format parity, index stability.
  These are the main defence against silent data loss.
- **Normative-schema validation** (§5-G) — JSON Schema draft 2020-12 against
  the vendored SDMX-JSON 2.0.0 schemas.
- **Snapshots** (§5-I) — diffing live payloads against `examples/`.

### 2.3 Conformance runner

The Insomnia **Collection Runner** in the desktop app is the primary path: the
xcore team imports one file and runs it, with no Python. The **Inso CLI**
(`inso run collection`) is the headless path for the xcore team's own CI.

Two things to confirm before relying on either (roadmap P2):

- that the Insomnia and Inso versions in use execute after-response scripts
  with the `insomnia.test` / `insomnia.expect` API the generator will emit;
- that Inso is not blocked on managed Windows machines — this repository
  already avoids `.exe` launchers for that reason (`CLAUDE.md`). If it is, the
  desktop runner is the only path, and that is acceptable.

Every generated request keeps `settingEncodeUrl=false`: the service validates
path segments before percent-decoding (D-04), so letting Insomnia encode `*`,
`,` or `[` would silently change what is being tested (`probes.yaml:25-27`).

---

## 3. Preflight gate

**`API-GATE-01`** — the first request of every run is
`GET /structure/dataflow/TN1/MILLED_RICE/1.0`, and it must return `200` **and**
a body containing the dataflow id `MILLED_RICE`. If it does not, the run stops
and reports *service unreachable*; nothing else is executed or reported.

Why a status is not enough: off the World Bank network, **every path returns
`404`**, including the host root (`README.md:65-66`). Several expectations are
themselves `404` (D-33, the `asOf` trap), so without the gate an unreachable
service passes them.

- Insomnia: folder `0 — gate`, first in run order, with the check in its
  after-response script.
- pytest: a session-scoped fixture that every live test depends on, failing
  with one clear message rather than dozens.

---

## 4. Environments and test data

**The QA fixture.** One dataflow, `TN1:MILLED_RICE(1.0)`, 97 observations, key
order `REF_AREA.UNIT_MEASURE.FREQ`, annotated `NonProductionDataflow=true`
(`docs/api/README.md:231-237`). Many expectations depend on it: the guards in
`tests/test_openapi_contract.py` compare against `QA_TOTAL_OBSERVATIONS = 97`
(`tests/fixtures/fxtr_openapi.py:40-42`), and the client's live tests expect 26
series (`tests/test_client_live.py:70`).

- **`API-SEED-01`** — checks the seed invariants on their own: the dataflow
  list, the observation count, the series count, the key order. When it fails,
  *the data changed*, not the behaviour, and every seed-dependent failure in the
  same run should be read in that light.
- Seed invariants live in one place, `tests/fixtures/fxtr_openapi.py`. Tests
  that depend on them carry a marker and are skipped against any other
  `XCORE_BASE_URL`.
- **Open question — one dataflow or two?** `README.md:59` and
  `docs/api/README.md:231` say exactly one; `user_guide/02-quick-start.qmd:31-32`
  shows `TN1:MILLED_RICE` and `WB.DEC:DF_WDI_LABOR`. Settle by re-probe (§7).

**What the fixture cannot test.** `DEVIATIONS.md` "Unverified surface" lists
what one dataflow cannot exercise: `includeHistory`, series-level attributes,
multi-version resolution, cross-agency wildcards. **Ask of the xcore team:** a
second QA dataflow with series-level attributes, two versions and at least one
revised observation would unlock those tests (they are listed as `blocked` in
§5).

---

## 5. Test inventory

Columns: **ID** · what is checked · register entries · **Lanes** (C =
conformance/Insomnia, D = drift/pytest) · **Pri** (roadmap phase, §9) ·
**Today** (the existing guard, or **gap**).

`TOC` below is `tests/test_openapi_contract.py`; `TLR` is its
`TestLiveResponses`; `TDD` is its `TestDocumentedDeviations`.

### A. Routing surface

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-ROUTE-01 | Each of the 15 operations is reached at least once and returns its documented status | — | C, D | P2 | 9 of 15: eight via `TLR` `LIVE_CASES` (`TOC:260-356`), getStructureItem only through the D-05 test, which can skip. **Gap:** getAvailabilityByKey, the three normative `/metadata` shapes, two of three `/registration` routes |
| API-ROUTE-02 | `/schema/{context}/…` → `501` | D-01 | C, D | P2 | implicit, `LIVE_CASES` `schema-501` |
| API-ROUTE-03 | `/metadata/dataflow/…` is byte-identical to `/availability` once `meta` is removed | D-02 | C, D | — | `TDD::test_metadata_endpoint_is_an_availability_alias` |
| API-ROUTE-04 | The normative `/metadata/structure|metadataflow|metadataset` shapes | D-03 | C, D | P2 | **gap** |
| API-ROUTE-05 | An unknown first path segment → SDMX `404`; observed `400` | D-20 | C, D | P2 | **gap** |
| API-ROUTE-06 | `HEAD` mirrors `GET` headers with no body | D-44 | C, D | P2 | **gap** |
| API-ROUTE-07 | `OPTIONS` returns an `Allow` header | D-45 | C, D | P2 | **gap** |
| API-ROUTE-08 | The service root: discovery document, no leaked `undefined` | D-48 | C, D | P2 | **gap** |

### B. Structure queries

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-STRUCT-01 | Every artefact type in the `structureType` enum: `200` with the right array, or the documented refusal | — | C, D | P2 | 2 types via `LIVE_CASES` |
| API-STRUCT-02 | Each `detail` value is accepted; an invalid one gets the documented status and message | D-22 | C, D | P2 | **gap** |
| API-STRUCT-03 | `references` set relations hold: `parentsandsiblings ⊇ parents`, `descendants ⊇ children`, `all ⊇` both | — | D | P2 | `references=all` only, via `LIVE_CASES`. A drift guard on *correct* behaviour (`DEVIATIONS.md:846`) |
| API-STRUCT-04 | Item queries resolve child items, not only parentless ones | D-05 | C, D | P2 | `TDD::test_structure_item_query_fails_for_child_items` — **skips** if `SDMX:CL1` is absent; pin a child item that exists |
| API-STRUCT-05 | Version tokens: `1.0`, `~`, `*`, `1.0.0`, `1.0+`, `%2B`-encoded, percent-encoded path segments | D-04 | C, D | P2 | **gap** (the `asOf` test at `TOC:471` cites D-04 by mistake) |
| API-STRUCT-06 | `/structure/*/*/*/*` keeps the SDMX structure media type | D-26 | C, D | P3 | **gap** |
| API-STRUCT-07 | `/structure?format=xml` → `500` with an `application/xml` label on a JSON body | D-31 | C, D | — | `TDD::test_structure_format_xml_returns_500` |
| API-STRUCT-08 | Payload self-description: `meta.schema` URL, `isFinal`, `contentConstraints` vs `dataConstraints` | D-32, D-39, D-40 | C, D | P3 | **gap** (captured files only) |

### C. Data query semantics

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-DATA-01 | Trailing key omission wildcards (standard-mandated, *not* a deviation); an over-long key is rejected rather than truncated | D-08 | C, D | **P1** | **gap** |
| API-DATA-02 | A comma union with an unresolvable member fails or reports it, rather than dropping it | D-09 | C, D | P2 | **gap** |
| API-DATA-03 | An unknown component in `c[…]` is rejected, not ignored | D-13 | C, D | — | `TDD::test_unknown_component_filter_broadens_the_query` |
| API-DATA-04 | `c[TIME_PERIOD]` operand grammar: `ge:`/`le:`/`eq:`, a bare value, a missing operator | D-13, D-21 | C, D | P2 | **gap** |
| API-DATA-05 | `+` as the AND joiner inside `c[…]`, encoded and raw | D-23 | C, D | P2 | **gap** |
| API-DATA-06 | `dimensionAtObservation`: the default packaging, `AllDimensions` and its side effects, `TIME_PERIOD` | D-06, D-51 | C, D | P2 | `TDD::test_data_defaults_to_flat_packaging` (D-51); D-06 **gap** |
| API-DATA-07 | `attributes`: every vocabulary value, a legal component id, a typo | D-11 | C, D | P1 | `TDD::test_attributes_obs_drops_observation_attributes`, `::test_unrecognised_attributes_value_silently_strips`; component-id values **gap** |
| API-DATA-08 | `measures`: `all`, `none`, a legal component id, a typo | D-12 | C, D | P1 | `TDD::test_unrecognised_measures_value_silently_strips`; component-id values **gap** |
| API-DATA-09 | `limit`/`offset`: offset alone, `offset=0`, `limit=0`/`-1`/`abc`, limit with offset, and the status of each | D-14, D-19 | C, D | P1 | `TDD::test_offset_without_limit_returns_nothing`, `::test_degenerate_limit_values_succeed`; `offset=0` and `limit=0` **gap** |
| API-DATA-10 | `firstNObservations`/`lastNObservations` apply per series | — | C, D | P2 | **gap** (client live test only) |
| API-DATA-11 | `updatedAfter`: a past cutoff returns data, a future one returns none; the action stays in the 2.0.0 enum | D-52 | C, D | P2 | **gap** |
| API-DATA-12 | `sort`: one component, several, with and without `dimensionAtObservation` | D-23 | C, D | P2 | `TDD::test_sort_requires_explicit_dimension_at_observation` (partial) |
| API-DATA-13 | `includeHistory` — blocked on the fixture (§4); `asOf` → `404` (a trap, not a deviation) | — | D | blocked | `TDD::test_as_of_returns_404` |
| API-DATA-14 | `format=csv`; `formatVersion` ignored; other `format` values; unknown parameters ignored | D-16, D-29 | C, D | P3 | `TDD::test_unknown_query_parameters_are_ignored` (partial) |
| API-DATA-15 | `SOURCE` is declared dataflow-level but varies per observation | D-53 | C, D | P2 | **gap** (client tests only) |

### D. Availability

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-AVAIL-01 | `mode=exact` and `mode=available` differ as specified; an invalid mode is rejected | — | C, D | P2 | **gap** (a correct behaviour to guard, `DEVIATIONS.md:845`) |
| API-AVAIL-02 | By key (getAvailabilityByKey) | — | C, D | P2 | **gap** |
| API-AVAIL-03 | By component; an unknown component is an error, not an empty list | D-18 | C, D | P2 | known component via `LIVE_CASES`; unknown **gap** |
| API-AVAIL-04 | Contexts other than `dataflow` | D-15 | C, D | P2 | **gap** |
| API-AVAIL-05 | `references` values other than `none` | D-30 | C, D | P2 | **gap** |
| API-AVAIL-06 | `updatedAfter` changes the answer | D-17 | C, D | P2 | **gap** |
| API-AVAIL-07 | Trailing path segments may be omitted | D-50 | C, D | — | `TDD::test_availability_rejects_trailing_segment_omission` |
| API-AVAIL-08 | An empty result: `values` omitted rather than `[]`, no epoch sentinel, timezone-aware timestamps, `include` not `isIncluded`, the real `agencyID` | D-49, D-41, D-42, D-43 | C, D | P2 | D-49 **offline only** (`TOC:190`); the rest **gap** |
| API-AVAIL-09 | `c[TIME_PERIOD]` on `/availability`: an operator-less value, `ge:`/`le:`, an unknown component. Does D-13's grammar apply here too? Unblocks the client's CL-DEF-04 | D-13 | C, D | P0 | **gap** — never probed |

### E. Content negotiation and HTTP

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-HTTP-01 | `/data` answers with an SDMX data media type | D-25 | C, D | — | `TDD::test_data_never_returns_an_sdmx_media_type` |
| API-HTTP-02 | `/availability` answers with an SDMX structure media type | D-27 | C, D | P3 | implicit, `LIVE_CASES` Content-Type prefix |
| API-HTTP-03 | An unsatisfiable `Accept` → `406` | D-28 | C, D | — | `TDD::test_accept_header_is_not_negotiated` |
| API-HTTP-04 | The SDMX-JSON 1.0 shape is labelled when served | D-47 | C, D | P2 | **gap** |
| API-HTTP-05 | `Vary: Accept` on negotiated responses | D-46 | C, D | P3 | **gap** |
| API-HTTP-06 | `ETag` changes when content changes; `If-None-Match` → `304` | D-37 | C, D | P3 | **gap** |
| API-HTTP-07 | `Accept-Language` is honoured or ignored, never echoed misleadingly | D-36 | C, D | P3 | **gap** |
| API-HTTP-08 | CORS: `Access-Control-Allow-Origin` and preflight | — | D | P0 | **gap** — contradictory evidence, §7 C-4 |
| API-HTTP-09 | `Content-Encoding: gzip` when requested | — | D | P3 | **gap** (a correct behaviour to guard, `DEVIATIONS.md:847`) |
| API-HTTP-10 | Anonymous read access | — | C, D | — | `TLR::test_service_requires_no_authentication` |

### F. Error model

| ID | Check | D | Lanes | Pri | Today |
|---|---|---|---|---|---|
| API-ERR-01 | An empty result is `204` (SDMX), observed `200`; `206` means truncation | D-19 | C, D | P2 | `TLR::test_empty_result_is_200_not_204`; the `206` inversion **gap** |
| API-ERR-02 | Every error body is valid JSON, ideally SDMX-JSON `errors[]` | D-21 | C, D | P2 | `TDD::test_some_error_bodies_are_not_valid_json`; the zero-byte CSV-negotiated variant **gap** |
| API-ERR-03 | An invalid enum value → `400`, not `501` | D-22 | C, D | P2 | **gap** |
| API-ERR-04 | A bad parameter value → `400`, not `406` | D-28 | C, D | P2 | **gap** (only the Accept half is guarded) |
| API-ERR-05 | `404` bodies distinguish unknown agency, dataflow and version | D-33 | C, D | P2 | implicit, `LIVE_CASES` `not-found` (status only) |
| API-ERR-06 | An over-long URI → `414` with a body; the observed threshold | D-34 | C, D | P2 | **gap** — contradictory evidence, §7 C-2 |

### G. Payload conformance (pytest only)

| ID | Check | D | Pri | Today |
|---|---|---|---|---|
| API-SCHEMA-01 | Every live JSON `2xx` payload validates against the vendored normative 2.0.0 data or structure schema. Known violations are allowlisted **by JSON pointer**, so any new violation fails | — | P1 | captured files only (`TOC:181`). Live responses are validated only against the spec's own schemas, which are loose enough to accept `{}` (`DataMessage` has no `required`, `openapi.yaml:1974`) |
| API-SCHEMA-02 | D-49 re-probed live: exactly the three `minItems` errors at the documented pointers | D-49 | P1 | offline only; reuse `KNOWN_SCHEMA_VIOLATION` (`fxtr_openapi.py:78-82`) |
| API-SCHEMA-03 | D-52's `Merge` action is the only violation on an `updatedAfter` response | D-52 | P1 | **gap** |
| API-SCHEMA-04 | The internal database `_id` is still leaked at the documented sites | D-38 | P3 | **gap** |

### H. Data integrity (pytest only, multi-request)

These invariants hold for any correct service without knowing the true data,
which is what makes them effective against silent data loss. Each compares two
or more responses, decoded against each response's own `structures` block
(never by index across responses — D-24).

| ID | Invariant | D | Pri |
|---|---|---|---|
| API-INTEG-01 | Pages `limit=n, offset=0,n,2n,…` add up to the unpaged result: same multiset of observations, no duplicates, no gaps | D-14, D-24 | P1 |
| API-INTEG-02 | The same observation decodes to the same codes across differently shaped queries (`limit`, no parameters, `limit=5`) | D-24 | P1 |
| API-INTEG-03 | SDMX-CSV and SDMX-JSON return the same observations with the same values | — | P1 |
| API-INTEG-04 | Flat (`AllDimensions`) and series (`TIME_PERIOD`) packaging return the same observations | D-06, D-51 | P1 |
| API-INTEG-05 | A `c[DIM]=v` result equals the unfiltered result filtered client-side; a subset for every dimension and value | D-13 | P1 |
| API-INTEG-06 | A key and the equivalent `c[…]` filter return the same observations | D-08, D-09 | P1 |
| API-INTEG-07 | Availability `obs_count` equals the number of observations `/data` returns for the same selection | — | P1 |
| API-INTEG-08 | `attributes=all` and `attributes=dsd` return the same observations; `all`'s attributes are a superset | D-11 | P1 |
| API-INTEG-09 | `firstNObservations=N` / `lastNObservations=N` return at most N per series, and the right N by time | — | P2 |

### I. Drift and snapshots (pytest only)

| ID | Check | Pri |
|---|---|---|
| API-DRIFT-01 | Re-issue each captured example's request and diff against `examples/`, after normalising the volatile fields (`meta.prepared`, `meta.id`, timestamps). A difference is reported as a diff, not a bare failure | P3 |
| API-DRIFT-02 | A sidecar that records the request URL, status and response headers of each example. Five files record none today (`data.csv`, `error-notfound.json`, `error-notimplemented.json`, `error-malformed.txt`, `error-vocabulary.json`). The sidecar lives in `docs/api/`, so its PR runs `make api-manifest` | P3 |
| API-DRIFT-03 | Every `Removed when` condition in [`docs/upstream/workarounds.md`](../upstream/workarounds.md) maps to a drift test (table below), so an upstream fix surfaces as a failing test that names the workaround to retire | P2 |

**Workaround retirement map** (the Active table of `workarounds.md`; P-nn rows are
pysdmx's and are tracked in the client plan):

| Workaround answers | Drift test that fails when upstream fixes it |
|---|---|
| D-04 (version `+`, raw path segments) | API-STRUCT-05 |
| D-11, D-12 (attribute/measure vocabulary) | API-DATA-07, API-DATA-08 |
| D-13 (`TIME_PERIOD` equality) | API-DATA-04 |
| D-14 (`offset` without `limit`) | API-DATA-09 |
| D-17 (availability `updatedAfter`) | API-AVAIL-06 |
| D-21 (tolerant error parsing) | API-ERR-02 |
| D-23 (`+` in the query) | API-DATA-05 |
| D-32, D-39 (`validate=False` default) | API-STRUCT-08 |
| D-35 (one retry) | API-PERF-02 |
| D-41, D-42, D-49 (client-side availability decoding) | API-AVAIL-08, API-SCHEMA-02 |
| D-52 (informational action) | API-DATA-11, API-SCHEMA-03 |
| D-53 (varying `SOURCE`) | API-DATA-15 |

### J. Non-functional (light, pytest only)

All live requests are sequential, stay within a per-run request budget, and send a
`User-Agent` that identifies the suite, so the xcore team can tell test traffic
apart. No load, soak or concurrency testing.

| ID | Check | D | Pri |
|---|---|---|---|
| API-PERF-01 | p50/p95 latency over 5 sequential repetitions of each baseline request, recorded in the report. Warns above 2× the recorded baseline; never fails | — | P4 |
| API-PERF-02 | The rate of empty responses over a run (counted, not asserted) | D-35 | P4 |
| API-PERF-03 | The URL-length threshold, found by bisection between 4 000 and 8 000 characters — a one-off characterisation | D-34 | P0 |
| API-PERF-04 | The largest documented queries (unpaged data, `references=all`) finish well inside the client's 60 s default timeout | — | P4 |

---

## 6. Deviation coverage matrix

Every register entry, with its guard today and the lanes that will cover it.
Probes exist for all 51 (`probes.yaml`). **Today:** *live* = an explicit
assertion in `TDD`/`TLR`; *implicit* = only a `LIVE_CASES` status or
Content-Type check; *offline* = checked against a captured file only; **none**.
**C** = conformance assertion planned; *n/a* = no single-call standard
expectation.

| D | Severity | Today | C | Drift test |
|---|---|---|---|---|
| D-01 | unimplemented | implicit | ✓ | API-ROUTE-02 |
| D-02 | unimplemented | live | ✓ | API-ROUTE-03 |
| D-03 | unimplemented | **none** | ✓ | API-ROUTE-04 |
| D-04 | breaking | **none** | ✓ | API-STRUCT-05 |
| D-05 | breaking | live (may skip) | ✓ | API-STRUCT-04 |
| D-06 | cosmetic | **none** | ✓ | API-DATA-06 |
| D-08 | **data-loss** | **none** | ✓ recommended | API-DATA-01, API-INTEG-06 |
| D-09 | breaking | **none** | ✓ | API-DATA-02 |
| D-11 | **data-loss** | live | ✓ | API-DATA-07, API-INTEG-08 |
| D-12 | **data-loss** | live | ✓ | API-DATA-08 |
| D-13 | **data-loss** | live | ✓ | API-DATA-03, API-DATA-04, API-INTEG-05, API-AVAIL-09 |
| D-14 | **data-loss** | live | ✓ extension | API-DATA-09, API-INTEG-01 |
| D-15 | unimplemented | **none** | ✓ | API-AVAIL-04 |
| D-16 | cosmetic | **none** | ✓ extension | API-DATA-14 |
| D-17 | unimplemented | **none** | ✓ | API-AVAIL-06 |
| D-18 | breaking | **none** | ✓ | API-AVAIL-03 |
| D-19 | breaking | live (partial) | ✓ | API-ERR-01 |
| D-20 | breaking | **none** | ✓ | API-ROUTE-05 |
| D-21 | breaking | live + offline | ✓ | API-ERR-02 |
| D-22 | breaking | **none** | ✓ | API-ERR-03 |
| D-23 | breaking | live (partial) | ✓ extension | API-DATA-05, API-DATA-12 |
| D-24 | **data-loss** | **none** | n/a | API-INTEG-01, API-INTEG-02 |
| D-25 | breaking | live | ✓ | API-HTTP-01 |
| D-26 | cosmetic | **none** | ✓ | API-STRUCT-06 |
| D-27 | cosmetic | implicit | ✓ | API-HTTP-02 |
| D-28 | breaking | live (Accept half) | ✓ | API-HTTP-03, API-ERR-04 |
| D-29 | cosmetic | live (partial) | ✓ extension | API-DATA-14 |
| D-30 | unimplemented | **none** | ✓ | API-AVAIL-05 |
| D-31 | breaking | live | ✓ | API-STRUCT-07 |
| D-32 | cosmetic | **none** | ✓ | API-STRUCT-08 |
| D-33 | breaking | implicit | ✓ | API-ERR-05 |
| D-34 | cosmetic | **none** | ✓ | API-ERR-06, API-PERF-03 |
| D-35 | cosmetic | **none** | n/a | API-PERF-02 |
| D-36 | cosmetic | **none** | ✓ | API-HTTP-07 |
| D-37 | cosmetic | **none** | ✓ | API-HTTP-06 |
| D-38 | cosmetic | **none** | ✓ | API-SCHEMA-04 |
| D-39 | cosmetic | **none** | ✓ | API-STRUCT-08 |
| D-40 | cosmetic | **none** | ✓ | API-STRUCT-08 |
| D-41 | cosmetic | **none** | ✓ | API-AVAIL-08 |
| D-42 | cosmetic | **none** | ✓ | API-AVAIL-08 |
| D-43 | cosmetic | **none** | ✓ | API-AVAIL-08 |
| D-44 | cosmetic | **none** | ✓ | API-ROUTE-06 |
| D-45 | cosmetic | **none** | ✓ | API-ROUTE-07 |
| D-46 | cosmetic | **none** | ✓ | API-HTTP-05 |
| D-47 | breaking | **none** | ✓ | API-HTTP-04 |
| D-48 | cosmetic | **none** | ✓ | API-ROUTE-08 |
| D-49 | breaking | offline | ✓ | API-AVAIL-08, API-SCHEMA-02 |
| D-50 | breaking | live | ✓ | API-AVAIL-07 |
| D-51 | breaking | live | ✓ | API-DATA-06, API-INTEG-04 |
| D-52 | breaking | **none** | ✓ | API-DATA-11, API-SCHEMA-03 |
| D-53 | breaking | **none** | ✓ | API-DATA-15 |

**Today:** 15 live, 3 implicit, 1 offline-only, **32 with no guard** — including
two of the six data-loss entries (D-08, D-24).
**Target:** 51 of 51 in the drift lane; 49 in the conformance lane (D-24 and D-35
cannot be a single-call assertion).

Order of work for the 32: **data-loss** first (D-08, D-24, roadmap P1), then
**breaking** (D-04, D-09, D-18, D-20, D-22, D-33 beyond its status, D-47, D-52,
D-53), then **unimplemented**, then **cosmetic** (all P2).

---

## 7. Pre-work: contradictions to settle by re-probing

An expectation cannot be written down while the repository's own documents
disagree about it. Each of these needs one re-probe; the answer is then corrected
everywhere it appears, and becomes the `observed:` block.

| # | Topic | The conflicting claims |
|---|---|---|
| C-1 | D-14 control status | `limit=5&offset=5` returns `200` (`DEVIATIONS.md:319`) or `206` (`probes.yaml:359`, verified 2026-09-09 at `:379-384`) |
| C-2 | D-34 threshold | between 4 000 and 16 000 (`DEVIATIONS.md:550`), "above roughly 16 000" (`openapi.yaml:1405`), between 4 000 and 8 000 (`probes.yaml:697-699`, verified 2026-09-09) |
| C-3 | `includeHistory` | "accepted and silently ignored (D-16)" (`openapi.yaml:1042`) vs "that conclusion was not supported by the evidence" (`DEVIATIONS.md:382-384`) |
| C-4 | CORS | sends `Access-Control-Allow-Origin: *` and answers preflights (`README.md:63-64`), "correct end to end" (`DEVIATIONS.md:847`), vs "no evidence it sends `Access-Control-Allow-Origin`" (`docs/api/README.md:92-96`) |
| C-5 | Error media types in the spec | `ServerError` is declared `application/json` (`openapi.yaml:1434`) but the service labels it `application/xml` (D-31); the `malformed` example wraps the pseudo-JSON in a valid JSON string, so the example itself parses (`openapi.yaml:1358-1361`) |
| C-6 | Prescriptive constraint in an as-built spec | `Limit` declares `minimum: 1` (`openapi.yaml:1069`); the service accepts `-1` and `abc` (D-14) |
| C-7 | Dataflow count | one (`README.md:59`, `docs/api/README.md:231`) vs two (`user_guide/02-quick-start.qmd:31-32`) |

Corrections to `docs/api/` land with `make api-manifest` in the same commit
(`CLAUDE.md`).

---

## 8. Execution and reporting

### 8.1 Where each part runs

| Part | Runs | When |
|---|---|---|
| Offline checks: spec validity, captured-example validation, register integrity, Insomnia freshness, `probes.yaml` structure | GitHub Actions `ci.yml` | every pull request (these exist today, plus the new `probes.yaml` check) |
| Conformance lane | Insomnia Collection Runner (xcore team, anyone), or Inso CLI | on demand; after every service deployment |
| Drift lane, integrity, snapshots, non-functional | pytest inside the scheduled live report on Posit Connect ([client plan §7](./client-test-plan.md#7-the-scheduled-live-report-on-posit-connect)) | on a schedule, and on demand with `make contract` |

### 8.2 Markers and make targets

Today `make contract` runs `-m integration` (`Makefile:61-62`), which also runs
the client's live tests and a third-party service (BIS,
`tests/test_client_live.py:28`) — so a BIS outage fails the API contract.

- Register two markers in `pyproject.toml`: `api` (tests the upstream service)
  and `client_live` (tests py_xcore against a live service), plus `external`
  for services outside the World Bank's control.
- `make contract` becomes `-m "integration and api"`; a new `make live` runs
  `-m "integration and client_live"`.
- The scheduled report shows `external` results but does not fail on them.

### 8.3 Reading a conformance result (xcore team)

Each generated assertion is named `[D-nn · severity · basis] what SDMX requires`,
or `[control] …` for a request that behaves correctly today.

- **Pass** — conformant.
- **Fail on a `D-nn` assertion** — a known deviation, documented with evidence in
  `DEVIATIONS.md`. The severity says what to fix first: the six **data-loss**
  entries return wrong data with a `200`.
- **Fail on a `[control]` assertion** — a regression: something that worked
  stopped working. Highest priority.

### 8.4 Triage of a drift failure (py_xcore maintainers)

1. **Gate failed** → unreachable; nothing else is meaningful.
2. **`API-SEED-01` failed** → the seed data changed; re-read the seed-dependent
   failures in that light and update `fxtr_openapi.py`.
3. **A deviation's drift test failed** → re-probe by hand (Insomnia, the matching
   `D-nn` folder). If the deviation is fixed: update `DEVIATIONS.md`,
   `openapi.yaml` and `probes.yaml`, retire the workaround per the retirement map
   (§5-I) and `docs/upstream/README.md`, and run `make api-manifest`.
4. **A new behaviour** → a new register entry with evidence, a probe with both
   blocks, and tests in both lanes.
5. **A control or invariant failed** → a service regression; report it to the
   xcore team with the failing request.

---

## 9. Roadmap

| Phase | Work | Done when |
|---|---|---|
| **P0** | Settle C-1 to C-7 by re-probing (includes API-PERF-03 and API-HTTP-08), and probe API-AVAIL-09; add the gate (API-GATE-01) and seed check (API-SEED-01); split the markers and make targets (§8.2) | the documents agree; `make contract` touches only the xcore service |
| **P1** | Data-loss coverage: D-08 (API-DATA-01), D-24 (API-INTEG-02); the §5-H invariants; normative-schema validation of live responses (§5-G) | all six data-loss entries guarded; every live JSON payload schema-checked |
| **P2** | Structured `standard:`/`observed:` blocks in `probes.yaml`; generated Insomnia assertions; the drift module; the remaining breaking, unimplemented and cosmetic entries; the retirement map (API-DRIFT-03) | 51/51 drift, 49/51 conformance; Insomnia runner confirmed (§2.3) |
| **P3** | Snapshots and the examples sidecar (§5-I); the drift lane running in the scheduled Connect report | a scheduled run reports drift without anyone asking |
| **P4** | Latency baselines and the other light non-functional checks (§5-J) | baselines recorded; regressions warn |

Blocked on the xcore team: `includeHistory`, series-level attributes,
multi-version resolution and cross-agency wildcards (a richer QA fixture, §4),
and every write verb (authorisation, §1).
