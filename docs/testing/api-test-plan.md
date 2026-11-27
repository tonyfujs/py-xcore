# Test plan — the xcore SDMX API

Date: 2026-10-19 (first draft 2026-09-25). Status: P0 complete, P1–P2 largely
implemented; first full run executed — see
[`reports/xcore-api-issues-2026-10-19.md`](./reports/xcore-api-issues-2026-10-19.md).
Companion: [`client-test-plan.md`](./client-test-plan.md) (the Python client).

This plan is for two audiences. **The xcore service team** gets a conformance
suite that says what the service must do to be a correct SDMX 3.0
implementation, and which of its current behaviours fall short. **The py_xcore
maintainers** get a drift suite that says when the service changed, in either
direction, so the client's workarounds can be kept or retired on evidence.

Everything here builds on the as-built description in [`docs/api/`](../api/),
reconstructed by probing because the vendor's documentation describes the
product and not how this deployment behaves:
[`openapi.yaml`](../api/openapi.yaml), the 65-entry deviation register
[`DEVIATIONS.md`](../api/DEVIATIONS.md), the captured payloads in
[`examples/`](../api/examples/), and the executable probes in
[`probes.yaml`](../api/probes.yaml). Read `DEVIATIONS.md` first; this plan
refers to its entries by id (`D-nn`) throughout.

## Running it

| Command | What it does | Network |
|---|---|---|
| `make api-probe` | Runs every request in `probes.yaml` through curl, evaluates both lanes, the integrity checks and schema validation, and writes `reports/xcore-api-results-<date>.json` and the developer report `reports/xcore-api-issues-<date>.md` (~4 min, ~200 requests) | yes |
| `make insomnia` / `make postman` | Regenerate the two request collections from `probes.yaml`, each request carrying its conformance test; `make insomnia` also builds the basic-workflows collection from `workflows.yaml` | no |
| `make contract` | The pytest live lane (`tests/test_openapi_contract.py`) | yes |
| `make check` | Offline: lint, mypy, OpenAPI validation, and the tests that keep `probes.yaml`, the register and both collections in step | no |

Any change under `docs/api/` (the collections included) is followed by
`make api-manifest` in the same commit.

---

## 1. Scope

**System under test.** The xcore SDMX service, QA instance:
`https://idpms-qa.worldbank.org/disseminate/sdmx`, behind a Cloudflare edge
since 2026-10 (`D-55`). Its read surface is the 15 `GET` operations in
`openapi.yaml`: `/data` (2), `/structure` (2), `/availability` (3), `/schema`
(1), `/metadata` (4), `/registration` (3).

**Baseline.** SDMX-REST **v2.0.0** and SDMX-JSON **2.0.0** — the versions that
target SDMX 3.0. Not the 3.1 material, which reports 3–9 spurious errors per
payload ([`schemas/PROVENANCE.md`](../api/schemas/PROVENANCE.md)). `limit`,
`offset` and `sort` post-date the baseline and are judged against SDMX-REST
v2.2.0 (`basis: extension`). Every "SDMX requires" claim in `probes.yaml` was
checked against the text at those tags, not written from memory.

**In scope.** Routing, query grammar and parameter semantics, status codes and
error bodies, content negotiation and HTTP headers, payload conformance, data
integrity across requests, and light non-functional characterisation.

**Out of scope.**

- **Write verbs, beyond §5 K.** `POST`/`PUT`/`DELETE` on `/structure` are probed
  only by the write slices in §5 K, inside the sandbox agency, on the user's
  go-ahead. Slice 1 (2026-11-09) reached them. Since then a keyed `POST`
  labelled `application/json` creates and replaces (2026-11-12 and 2026-11-19,
  D-65 to D-67), while `PUT` and `DELETE` stay blocked (D-63); what remains is
  listed under "Unverified surface" in `DEVIATIONS.md`, not tested and not
  guessed.
- **Load, soak and stress testing.** QA is a shared instance. Section 5-J covers
  the light characterisation that is in scope. The runner enforces it: requests
  are sequential with a delay, identical requests are cached within a run, the
  run stops at a request budget, and any `/data` request that could stream the
  ~3 M-row population flow unbounded is refused before it is sent.
- **Production.** QA is the only verified instance. The base URL lives in
  `probes.yaml`'s `environment` block, so a run can be pointed elsewhere once an
  instance is named.

---

## 2. Two lanes, one source

The same requests answer two different questions, so they are asserted twice.

| | **Conformance lane** | **Drift lane** |
|---|---|---|
| Question | Does the service do what SDMX 3.0 requires? | Does the service still do what we documented? |
| Expectation | The standard (`standard:` blocks) | The as-built behaviour (`observed:` blocks) |
| A known deviation | **fails**, and the failure names `D-nn · severity · basis` | **passes** — it is documented behaviour |
| A fixed deviation | starts passing | **fails**: the register, the spec and a workaround are now stale |
| Audience | xcore service team | py_xcore maintainers |
| Runners | Insomnia and Postman (generated tests); `make api-probe` | `make api-probe` (scheduled pytest lane: P3) |
| Goal state | all green | all green, always |

```mermaid
flowchart LR
    P["docs/api/probes.yaml<br/>request + standard: + observed: + report:"]
    D["DEVIATIONS.md<br/>titles, severities"]
    P --> T["scripts/_collection_tree.py"]
    D --> T
    T --> I["Insomnia collection<br/>afterResponseScript from standard:"]
    T --> M["Postman collection<br/>test script from standard:"]
    P --> R["scripts/run_api_probes.py<br/>both lanes + invariants + schema"]
    D --> R
    R --> J["reports/xcore-api-results-date.json"]
    R --> X["reports/xcore-api-issues-date.md<br/>(xcore team)"]
```

### 2.1 The single source: `probes.yaml` (implemented)

Every request — baseline, deviation, control, observation — carries two
structured blocks; the free-text `expect:` line stays as the human summary.

```yaml
- name: deviation — an unrecognised attributes value strips attributes
  path: /data/dataflow/{flow}
  query: {attributes: TYPO}
  expect: attributes.observation = [] — a typo is indistinguishable from "none"
  observed: {status: 200, observation_attributes: []}          # drift lane
  standard: {basis: normative, rule: "an attributes value outside the vocabulary is rejected", status: 400}
```

- `basis` says how strong the expectation is: **normative** (SDMX-REST v2.0.0,
  SDMX-JSON 2.0.0, HTTP MUST), **extension** (post-baseline surface: `limit`,
  `offset`, `sort`, the non-normative `format=`), **recommended** (SHOULD, or
  the standard is silent — D-08, D-09, D-24), or **none** (a request that only
  feeds a comparison).
- The predicates are a **closed vocabulary**, implemented once in Python
  (`scripts/_probe_manifest.py`, evaluated by the runner) and once as
  JavaScript (emitted into both collections): `status`, `content_type`,
  `body_empty`, `json_valid`, `message_matches`, `observations`, `series`,
  `datasets`, `observations_per_dataset`, `observation_attributes`,
  `measures`, `data_shape`, `action`, `header` (`absent | present | ~regex |
  substring`), `json_path` (`equals | exists | length | matches | contains`),
  `csv_distinct`, and `schema_valid` (runner-only: no JSON Schema validator in
  the tools' sandboxes).
- The two implementations were cross-checked by running every generated test
  script in QuickJS against the captured responses: 183 scripted requests, 0
  disagreements with the Python verdicts (2026-10-19).
- Each probe also carries a `report:` block — `summary`, `requires`, `refs`,
  `impact`, `fix` — written for the service team. The top-level `report:` block
  holds the report's framing (themes, what changed, asks).
- Offline tests fail if a request lacks either block, uses a predicate outside
  the vocabulary, a probe lacks its report, an invariant names an unknown kind
  or deviation, or either collection drifts from a fresh build.

### 2.2 What needs more than one response (implemented in the runner)

The multi-request checks live in `scripts/_probe_invariants.py` and run in
`make api-probe` rather than in pytest:

- **Multi-request invariants** (§5-H) — paging, format and packaging parity,
  filter correctness, availability counts, first/last-N, multi-dataflow
  completeness, ETag stability. Each decodes every response against its own
  `structures` block (never by index across responses — D-24), with a decoder
  independent of `py_xcore`, whose workarounds would hide the defects.
- **Normative-schema validation** (§5-G) — every distinct `2xx` JSON payload of
  the run against the vendored SDMX-JSON 2.0.0 schemas, grouped by JSON
  pointer.
- **Snapshots** (§5-I) — still to do (P3).

### 2.3 Conformance runners

- **Insomnia** (`docs/api/insomnia/…insomnia_v4.json`): after-response scripts,
  run by Insomnia 9 and later; URL encoding disabled on every request.
- **Postman** (`docs/api/postman/…postman_collection.json`, Collection v2.1):
  test scripts, `protocolProfileBehavior.disableUrlEncoding` on every request.
- Both use one script body: `api` is `pm` in Postman and `insomnia` in
  Insomnia, which share the chai-based `test`/`expect` surface.
- **Basic workflows** (`docs/api/insomnia/py-xcore-workflows.insomnia_v5.yaml`,
  from `docs/api/workflows.yaml`) is a second Insomnia collection, with one
  folder per user journey:
  - list the dataflows;
  - fetch one with `references=all`;
  - fetch its data;
  - update a codelist (create, `PUT`, `isPartial` `POST`, delete);
  - update a dataset (an SDMX-CSV 2.0.0 guess at the unprobed data-write path).

  It has one environment per xcore instance (DEV, QA, PROD), each with its own
  `base_url` and API key, so the same requests run against any of them. Only
  QA and DEV are verified, and PROD's URL is not known yet. Its writes send the
  key as `x-api-key`. Its tests read the chosen dataflow from the environment
  at run time. The build refuses any write outside the sandbox. On today's QA
  service the two write folders' creates succeed, but their `PUT` and `DELETE`
  steps are blocked (`D-63`), and folder 5's data writes guess at a route that
  does not exist.
  `tests/test_workflow_manifest.py` holds the read checks against the captured
  responses in `docs/api/examples/`.
- **Not yet confirmed:** the Inso CLI headless path, and whether it is blocked
  on managed Windows machines (`CLAUDE.md` avoids `.exe` launchers). The
  desktop runners and `make api-probe` do not need it.

URL encoding stays off everywhere: the service validates path segments before
percent-decoding (D-04), so encoding `*`, `,` or `[` would silently change what
is being tested.

---

## 3. Preflight gate (implemented)

**`API-GATE-01`** — the first request of every run is
`GET /structure/dataflow/TN1/MILLED_RICE/1.0`, and it must return `200` **and**
a body containing `MILLED_RICE` (`probes.yaml` `gate:`). If it does not, the run
stops and reports *service unreachable*. Both collections carry the gate first
in folder 0.

Why a status is not enough: off the World Bank network, **every path returns
`404`**, including the host root. Several expectations are themselves `404`
(D-33), so without the gate an unreachable service passes them.

---

## 4. Environments and test data

**The QA fixture — three dataflows since 2026-10** (settles the old "one or
two?" question, C-7):

| Dataflow | Observations | Seed invariants checked every run | Unlocks |
|---|---|---|---|
| `TN1:MILLED_RICE(1.0)` | 97 | 97 obs, 26 series, key `REF_AREA.UNIT_MEASURE.FREQ` (baseline, `API-INTEG-07a`) | — the original fixture |
| `WB.DEC:DF_WDI_LABOR(1.0)` | 11 805 | `obs_count` = `/data` count (`API-INTEG-07b`); 21-year series `AFG.EMP.F._Z._Z._Z.A.ME_ILO.PT_EMP_W.A` | paging and parity at scale (fetchable whole); 10-dimension keys |
| `WB.DEC:DF_WDI_POPULATION(1.0)` | ~3 078 000 | `c[REF_AREA]=ABW,AFG` = 23 230 obs | observation-, group- and dataflow-level attributes (`D-11`, `D-58`); cross-agency queries (`D-54`) |

**POPULATION is never queried unbounded** — always with a key, a `c[...]`
filter, `lastNObservations` or `limit`. `scripts/run_api_probes.py` refuses
otherwise, and so should a human.

- Seed invariants live in `probes.yaml` (the observed blocks) and, for the
  client's live tests, in `tests/fixtures/fxtr_openapi.py`. A seed failure means
  *the data changed*, not the behaviour; read the other failures in that light.
- The QA data is test data (`"JUST TO LOAD..."`, `"TEST - DF_WDI"`), so
  seed-dependent findings (`D-53`, `D-60`) must be re-checked on production.

**What the fixture still cannot test.** `includeHistory` and `updatedAfter`
revisions (no revised observation), `attributes=series` (no series-level
attribute on any flow), multi-version resolution (every artefact has one
version, none final). **Asks of the xcore team** are in the report.

---

## 5. Test inventory

Columns: **ID** · what is checked · register entries · **Lanes** (C =
conformance, in the collections; D = drift, in `make api-probe`) · **Status**
after the 2026-10-19 run: **done** (in `probes.yaml` and run), **runner**
(multi-request, in `make api-probe` only), **pytest** (also in
`tests/test_openapi_contract.py`), or **open**.

### A. Routing surface

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-ROUTE-01 | Each of the 15 operations is reached at least once | — | C, D | done — all six resources probed; `/registration` by the baseline |
| API-ROUTE-02 | `/schema/{context}/…` → `501` | D-01 | C, D | done |
| API-ROUTE-03 | `/metadata/dataflow/…` is an alias of `/availability` | D-02 | C, D | done |
| API-ROUTE-04 | The normative `/metadata/structure|metadataflow|metadataset` shapes | D-03 | C, D | done |
| API-ROUTE-05 | An unknown first path segment | — | D | done — `400` is correct; D-20 withdrawn |
| API-ROUTE-06 | `HEAD` mirrors `GET` | D-44 | C, D | done |
| API-ROUTE-07 | `OPTIONS` returns `Allow` | D-45 | C, D | done |
| API-ROUTE-08 | The service root | D-48 | C, D | done |

### B. Structure queries

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-STRUCT-01 | Every artefact type of the v2.0.0 enum | D-56 | C, D | done — 20 standard types refused as "not an artefact name", `dataconstraint` a `404` (2026-11-27) |
| API-STRUCT-02 | Each `detail` value accepted; an invalid one a clean `400` | — | C, D | done (control) |
| API-STRUCT-03 | `references` by type and relationship; invalid → `400` | — | C, D | done (control); the set relations (`all ⊇ …`) open |
| API-STRUCT-04 | Item queries resolve child items | D-05 | C, D | done — on `CL_OCCUPATION` and `CL_PROVINCES`; also pytest on `SDMX:CL1` |
| API-STRUCT-05 | Version tokens: `1.0`, `*`, `~`, `+`, `1.0.0`, `%2B`, comma lists | D-04 | C, D | done — `+` → `404` is correct (no final artefact) |
| API-STRUCT-06 | `/structure/*/*/*/*` keeps the SDMX media type | D-26 | C, D | done |
| API-STRUCT-07 | `/structure?format=xml` | D-29 | C, D | done, pytest — falls back to SDMX-JSON since 2026-11-20 (it was a `500`, the retired D-31) |
| API-STRUCT-10 | SDMX-ML requested through `Accept` | D-68 | C, D | done, pytest — a plain-text `500` (2026-11-20) |
| API-STRUCT-08 | Payload self-description | D-32, D-39, D-40, D-42, D-43 | C, D | done |
| API-STRUCT-09 | Attributes presented at their declared level | D-58 | C, D | done (new) |
| API-STRUCT-10 | Dimension `position` numbering | D-59 | C, D | done (new) |

### C. Data query semantics

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-DATA-01 | Trailing key omission wildcards; an over-long key is rejected | D-08 | C, D | done — also on the 10-dimension LABOR key |
| API-DATA-02 | A comma union with an unresolvable member | D-09 | C, D | done |
| API-DATA-03 | An unknown component in `c[…]` is rejected | D-13 | C, D | done, pytest |
| API-DATA-04 | `c[…]` operators: all ten on coded dims, measure and attribute filters, the time grammar | D-13 | C, D | done — coded dims correct (`API-INTEG-05`), time refuses bare/`eq`/`ne` |
| API-DATA-05 | `+` as the AND joiner, encoded and raw | D-23 | C, D | done |
| API-DATA-06 | `dimensionAtObservation` default and side effects | D-06, D-51 | C, D | done |
| API-DATA-07 | `attributes`: every vocabulary value, attribute ids, a typo | D-11 | C, D | done — `obs` strips observation-level attributes (POPULATION) |
| API-DATA-08 | `measures`: `all`, `none`, a measure id, a typo | D-12 | C, D | done |
| API-DATA-09 | `limit`/`offset` degenerate values and statuses | D-14, D-19 | C, D | done |
| API-DATA-10 | `firstNObservations`/`lastNObservations` per series | — | C, D | done (control, `API-INTEG-09`) |
| API-DATA-11 | `updatedAfter`: past → data, future → none; action enum | D-52, D-61 | C, D | done |
| API-DATA-12 | `sort` | D-23 | C, D | done |
| API-DATA-13 | `includeHistory`; `asOf` before and after the first publication | D-33 | C, D | `asOf` done (2026-11-27): `200` from the data set's `validFrom`, `404` before it, `406` for a bad date; `includeHistory` accepted, unobservable on QA |
| API-DATA-14 | `format=` values (all the vendor's, 2026-11-27), `formatVersion`, CSV media-type parameters, the CSV delimiter and decimal separator under `Accept-Language`, unknown parameters | D-16, D-29, D-36 | C, D | done |
| API-DATA-15 | `SOURCE` declared dataflow-level but varies | D-53 | C, D | done |
| API-DATA-16 | A multi-dataflow query returns every data set complete | D-54 | C, D | done (new) |
| API-DATA-17 | `limit` on multi-dataflow and wildcarded-context queries | D-57 | C, D | done (new) |

### D. Availability

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-AVAIL-01 | `mode=exact` vs `available`; an invalid mode | — | C, D | done (control) |
| API-AVAIL-02 | By key | — | C, D | done (control) |
| API-AVAIL-03 | By component; an unknown component | D-18 | C, D | done |
| API-AVAIL-04 | Contexts other than `dataflow` | D-15 | C, D | done |
| API-AVAIL-05 | `references` other than `none` | D-30 | C, D | done |
| API-AVAIL-06 | `updatedAfter` changes the answer | D-17 | C, D | done |
| API-AVAIL-07 | Trailing path segments may be omitted | D-50 | C, D | done, pytest |
| API-AVAIL-08 | Empty result encoding: `values: []`, epoch range, `agencyID` | D-49, D-41, D-43 | C, D | done |
| API-AVAIL-09 | `c[…]` on `/availability` | D-13 | C, D | done — same grammar as `/data`; unknown components ignored |
| API-AVAIL-10 | Constraint ids are SDMX ids | D-60 | C, D | done (new) |

### E. Content negotiation and HTTP

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-HTTP-01 | `/data` SDMX media type | D-25 | C, D | done, pytest |
| API-HTTP-02 | `/availability` SDMX media type | D-27 | C, D | done |
| API-HTTP-03 | An unsatisfiable `Accept` (incl. SDMX-ML) | D-28 | C, D | done, pytest |
| API-HTTP-04 | The SDMX-JSON 1.0 shape is labelled | D-47 | C, D | done |
| API-HTTP-05 | `Vary: Accept` | D-46 | C, D | done |
| API-HTTP-06 | `ETag` stability and `If-None-Match` | D-37 | D | runner (`API-HTTP-06` invariant) |
| API-HTTP-07 | `Accept-Language` | D-36 | C, D | done |
| API-HTTP-08 | CORS | — | C, D | done (control) — correct |
| API-HTTP-09 | gzip | — | C, D | done — `/data`, `/availability` correct; single-type `/structure` not (OBS-01) |
| API-HTTP-10 | Anonymous read access | — | C, D | pytest |
| API-HTTP-11 | The gateway does not block valid SDMX URLs | D-55 | C, D | done (new) |
| API-HTTP-12 | No framework banner | — | C, D | done (OBS-02) |

### F. Error model

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-ERR-01 | Empty → `204`; `206` only for range requests | D-19 | C, D | done |
| API-ERR-02 | Error bodies are valid JSON (incl. the zero-byte CSV variant) | D-21 | C, D | done |
| API-ERR-03 | An invalid enum value → `400`, not `501` | D-22 | C, D | done |
| API-ERR-04 | A bad parameter value → `400`, not `406` | D-28 | C, D | done (incl. `lastNObservations=0`) |
| API-ERR-05 | `404` bodies distinguish the failure | D-33 | C, D | done |
| API-ERR-06 | An over-long URI → `414`; the threshold | D-34 | C, D | done — ~7 900 characters |

### G. Payload conformance

| ID | Check | D | Status |
|---|---|---|---|
| API-SCHEMA-01 | Every live `2xx` JSON payload validates against SDMX-JSON 2.0.0 | — | runner — 7 failing payloads, all registered |
| API-SCHEMA-02 | D-49 live: the empty availability result | D-49 | done (`schema_valid`) |
| API-SCHEMA-03 | D-52's `Merge` | D-52 | done (`schema_valid`) |
| API-SCHEMA-04 | The internal `_id` leak | D-38 | done |
| API-SCHEMA-05 | Constraint ids match `IDType` | D-60 | done (new) |
| API-SCHEMA-06 | An empty `updatedAfter` message | D-61 | done (new) |

### H. Data integrity (runner, multi-request)

These hold for any correct service without knowing the true data, which is what
makes them effective against silent data loss. All ran on 2026-10-19:

| ID | Invariant | D | Result |
|---|---|---|---|
| API-INTEG-01a/b | Pages reassemble the unpaged result (MILLED_RICE by 10, LABOR by 2 000) | D-14, D-24 | holds |
| API-INTEG-02 | Differently shaped responses agree once decoded against their own structures; raw index stability | D-24 | raw indices unstable (D-24); decoded agree |
| API-INTEG-03a/b | SDMX-CSV and SDMX-JSON carry the same observations (MILLED_RICE, LABOR) | — | holds |
| API-INTEG-04a/b | Flat and time-series packaging agree | D-06, D-51 | holds |
| API-INTEG-05 | Each `c[…]` filter (11 incl. all operators) returns exactly the selected rows | D-13 | holds |
| API-INTEG-06a | A full key equals the equivalent `c[…]` filters | — | holds |
| API-INTEG-06b | A key with a surplus time part equals the time filter | D-08 | violated |
| API-INTEG-07a/b | Availability `obs_count` equals the `/data` count | — | holds |
| API-INTEG-08 | `attributes=all` ⊇ `attributes=dsd` | D-11 | holds |
| API-INTEG-09 | `lastNObservations=2` gives each series its two latest periods | — | holds |
| API-INTEG-10a/b | Each data set of a multi-dataflow query equals that flow alone | D-54 | violated |

### I. Drift and snapshots

| ID | Check | Status |
|---|---|---|
| API-DRIFT-01 | Re-issue each captured example's request and diff against `examples/` | open (P3) |
| API-DRIFT-02 | A sidecar recording the request behind each example | open (P3) |
| API-DRIFT-03 | Every `Removed when` in `docs/upstream/workarounds.md` maps to a drift test | open (P2) — the drift tests exist; the map is below |

**Workaround retirement map** (unchanged — no registered defect was fixed on
2026-10-19, so no workaround can be retired):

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

New entries that the client does not yet work around, and should: **D-54**
(query one dataflow at a time), **D-55** (prefer `*` over `*.*.*` in
availability keys), **D-60**/**D-61** (tolerate the schema violations when
validating).

### J. Non-functional (light)

All requests are sequential, budgeted, and identify themselves with
`User-Agent: py-xcore-api-probe (+https://github.com/tonyfujs/py-xcore)`.

| ID | Check | Status |
|---|---|---|
| API-PERF-01 | Latency over 5 sequential repetitions of 5 baseline requests | runner — recorded in the report appendix (p50 ≈ 0.6 s) |
| API-PERF-02 | Empty replies over a run, counted | runner — 0 on 2026-10-19 |
| API-PERF-03 | The URL-length threshold | done — 7 914 characters pass, 7 954 fail (D-34) |
| API-PERF-04 | The largest bounded queries finish well inside 60 s | observed — POPULATION by two countries (23 k rows, ~1 MB) in ~1.4 s |

### K. Write surface (Stage 2 of the write design — in progress)

Probed only by `make api-probe-writes` (needs `XCORE_TOKEN`), inside the
sandbox agency (`sandbox` in `probes.yaml`'s environment: `PYXCORE_TEST`). Each
group below is one slice of
`docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md` §4.2, and
lands in one commit with its probes, examples, register entries and spec.

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-WSAFE-01 | Write tooling: sandbox guard, token gating, teardown, redaction | — | runner | done — `tests/test_sandbox.py`, `tests/test_run_api_probes.py` |
| API-AUTH-01 | A write with no token → probes D-63 (`PUT`, `PATCH`, `DELETE`) and D-64 (`POST`) | D-63, D-64 | C, D | done — 2026-11-09 |
| API-AUTH-02 | A write with a malformed token → OBS-AUTH-02 (a bare `Bearer`); another scheme, which holds, → control API-AUTH-02 | D-62 | C, D | done — 2026-11-09 |
| API-AUTH-03 | A write with a wrong token → OBS-AUTH-02; "nothing exists under the sandbox" → control API-AUTH-02 | D-62 | C, D | done — 2026-11-09 |
| API-AUTH-04 | A read with a valid token, compared with the anonymous read → OBS-AUTH-01, with the valid-token `POST` | D-62 | C, D | done — 2026-11-09 |
| API-AUTH-05 | A read with a bad token → probe D-62 | D-62 | C, D | done — 2026-11-09 |
| API-AUTH-06 | The API key as `x-api-key`, the service's scheme: a read (unchanged), a submit labelled `application/json` (read), the same submit with the key as `Authorization: Basic <key>` (read too, 2026-11-27), a wrong key (`401`) → control API-AUTH-06; the same submit under the SDMX media types (not read) → probe D-65; a keyed `PUT` and `DELETE` (gateway `403`) → probe D-63 | D-63, D-64, D-65 | C, D | done — 2026-11-11, `Basic` 2026-11-27 |
| API-SMAINT-01 | Bulk `POST /structure`: status and submit-result shape | D-65, D-66 | C, D | done — `201` with the service's own JSON summary, recorded by the client's live write tests (2026-11-19) → probe D-66 |
| API-SMAINT-02 | `POST /structure/{artefactType}` | — | C, D | open |
| API-SMAINT-03 | Accepted structure formats | D-65 | C, D | partial — only `application/json` is read; SDMX-JSON and SDMX-ML under their SDMX media types are not (2026-11-11) |
| API-SMAINT-04 | Missing references → `409` | — | C, D | open |
| API-SMAINT-05 | `PUT` replaces an artefact in full | D-63, D-67 | C, D | blocked for `PUT` (D-63); a second `POST` replaces in full, answered `201` (2026-11-19) → probe D-67 |
| API-SMAINT-06 | `isPartial` item-scheme update | — | C, D | open |
| API-SMAINT-07 | Versioning violation → `409` | — | C, D | open |
| API-SMAINT-08 | Resource type that does not match the body → `422` | — | C, D | open |
| API-SMAINT-09 | `PATCH` | D-45 | C, D | open |
| API-SMAINT-10 | `DELETE` an artefact | — | C, D | open |
| API-SMAINT-11 | `DELETE` an item | — | C, D | open |
| API-SMAINT-12 | `DELETE` a referenced artefact → `409` | — | C, D | open |
| API-SMAINT-13 | `DELETE` a stable artefact | — | C, D | open |
| API-DMAINT-01 | Where data is written; first load | — | C, D | blocked — `POST /data/dataflow/…` is not a method (`400 Unknown method: post for service: dataV3`, 2026-11-12) and no route names a data load; asked the xcore team |
| API-DMAINT-02 | Accepted data formats | — | C, D | open |
| API-DMAINT-03 | Append | — | C, D | open |
| API-DMAINT-04 | Replace | — | C, D | open |
| API-DMAINT-05 | Delete | — | C, D | open |
| API-WEFFECT-01 | A structure write shows in `/structure` | — | C, D | open |
| API-WEFFECT-02 | A data write shows in `/data` and `/availability` | — | C, D | open |
| API-WEFFECT-03 | `updatedAfter` sees a write | — | C, D | open |
| API-WEFFECT-04 | How quickly a write becomes visible | — | D | open |

The arrow in each `API-AUTH-*` row names the `probes.yaml` group that now holds
the check: a regressed check became a deviation probe, evidence needing a token
or a write went to `observations:`, and only `API-AUTH-02` survives as a control
id — for the other-scheme request and the sandbox check, not for a malformed
token. `API-AUTH-06` is a control too, written after the 2026-11-11 finding that
the service reads its key from `x-api-key`. Its first run (2026-11-11) kept the
three checks that held and moved the rest to probes D-63 and D-65.

Every `API-AUTH-*` row up to 05 sent the token as `Authorization: Bearer`, which
the service does not use (D-62, reframed 2026-11-11). Slice 2 (structure create)
is unblocked: with the key, a submission labelled `application/json` is read
(D-65). But D-63 holds with the key too — the gateway blocks `PUT`, `PATCH` and
`DELETE` — so anything created in the sandbox cannot be deleted again.

---

## 6. Deviation coverage

All **65** entries have a probe in `probes.yaml` with both blocks. The 60
read-side entries last ran on 2026-11-27, after QA's redeployment of
2026-11-26 (59 reproduced; D-35 is not observable in one run). D-62, D-63 and
D-64 were observed on 2026-11-09 by the two `make api-probe-writes` runs,
before their requests were regrouped into those probes, and D-65 on
2026-11-11 by the first writes run with the API key, which also re-checked
D-62 and D-63; D-66 and D-67 come from the client's live write tests
(2026-11-19), D-68 from the contract suite (2026-11-20) and D-69 from the
2026-11-27 run. In the collections, **62** carry a sandbox-checkable
conformance test;
D-24 and D-37 are multi-request comparisons and D-35 is sporadic, so those three
are asserted only by the runner's invariants and counters. D-49, D-60 and D-61 combine the
runner's `schema_valid` with a body or `json_path` proxy that the collections
can check.

| Severity | Count | Entries |
|---|---|---|
| data-loss | 7 | D-08, D-11, D-12, D-13, D-14, D-24, **D-54** |
| breaking | 25 | D-04, D-05, D-09, D-18, D-19, D-21, D-22, D-23, D-25, D-28, D-33, D-47, D-49, D-50, D-51, D-52, D-53, **D-55, D-56, D-57, D-60, D-61, D-63, D-65, D-68** |
| unimplemented | 6 | D-01, D-02, D-03, D-15, D-17, D-30 |
| cosmetic | 27 | D-06, D-16, D-26, D-27, D-29, D-32, D-34, D-35, D-36, D-37, D-38, D-39, D-40, D-41, D-42, D-43, D-44, D-45, D-46, D-48, **D-58, D-59, D-62, D-64, D-66, D-67, D-69** |

**Withdrawn:** D-20 (an unknown resource answered `400` is what
`doc/status.md` specifies). **Fixed:** D-31 (2026-11-20;
`/structure?format=xml` now falls back to SDMX-JSON, D-29). **Corrected:** D-04 (`+` → `404` is right while no
artefact is final; encoded segments are an interoperability hazard, not an RFC
violation), D-14 (`limit=5&offset=5` is `206`), D-24 (`?limit=100` now orders
like the unpaged response), D-34 (threshold ~7 900).

---

## 7. Pre-work: contradictions — all settled 2026-10-19

| # | Topic | Resolution |
|---|---|---|
| C-1 | D-14 control status | `206` (re-probed 3×). `DEVIATIONS.md` corrected. |
| C-2 | D-34 threshold | ~7 900 characters: 7 914 → `200`, 7 954 → `431` (3× each); the boundary moves by a few bytes because the limit is on the whole header block. Register and `openapi.yaml` corrected. |
| C-3 | `includeHistory` | Accepted; its effect is unobservable on QA (data disseminated once). `openapi.yaml`'s "silently ignored" corrected. |
| C-4 | CORS | Correct: `Access-Control-Allow-Origin: *` and preflights answered. `docs/api/README.md` corrected. |
| C-5 | Error media types in the spec | `ServerError` now declared under `application/xml`; the `malformed` example is now the literal capture (`externalValue`), which does not parse. |
| C-6 | Prescriptive `Limit minimum: 1` | Removed; the description states the standard's rule and that the service enforces none. |
| C-7 | Dataflow count | Three (§4). `docs/api/README.md` corrected; the repository `README.md` says three as well. |

---

## 8. Execution and reporting

### 8.1 Where each part runs

| Part | Runs | When |
|---|---|---|
| Offline checks: spec validity, captured examples, register integrity, `probes.yaml` structure, both collections fresh | GitHub Actions `ci.yml` (`make check`) | every pull request |
| Both lanes, integrity, schema validation, latency | `make api-probe`, writing the dated report | on demand; after every service deployment |
| Conformance by the xcore team | Insomnia or Postman collection runner | on demand |
| pytest live lane | `make contract` | on demand; scheduled report on Posit Connect (P3) |

### 8.2 Markers and make targets — still open

`make contract` ran `-m integration` (`Makefile`) until 2026-11-05, and now runs
`-m "integration and not writes"` (see below). Either way it also runs the
client's live tests and a third-party service (BIS) — so a BIS outage fails the
API contract. Register `api`, `client_live` and `external` markers, make
`make contract` run `-m "integration and api and not writes"`, and add
`make live`.

Since 2026-10, `make contract` also fails on `availability-by-component`
(`LIVE_CASES`), which the gateway now blocks (D-55). That failure is correct —
it is a service regression — and stays until the WAF is fixed.

The `writes` marker (2026-11-05) marks live tests that change QA. `make
contract` runs `-m "integration and not writes"`, so it never writes; `make
contract-write` runs `-m "integration and writes"`
(`tests/test_openapi_write_contract.py`, slice 1), and skips unless
`XCORE_TOKEN` is set.

### 8.3 Reading a conformance result (xcore team)

Each generated assertion is named `[D-nn · severity · basis] what SDMX
requires`, or `[control] …` for a request that behaves correctly today.

- **Pass** on a `D-nn` test — that part of the deviation is fixed.
- **Fail on a `D-nn` assertion** — a known deviation, documented with evidence
  in `DEVIATIONS.md` and the report. The severity says what to fix first.
- **Fail on a `[control]` assertion** — a regression. Highest priority.

### 8.4 Triage of a drift failure (py_xcore maintainers)

1. **Gate failed** → unreachable; nothing else is meaningful.
2. **A seed observed-block failed** (baseline counts, `API-INTEG-07`) → the
   data changed; re-read the other failures in that light.
3. **A deviation's verdict is `changed` or `not reproduced`** (the runner
   re-confirms both twice) → re-probe by hand. If fixed: update `DEVIATIONS.md`,
   `openapi.yaml` and `probes.yaml`, retire the workaround per §5-I, and run
   `make insomnia postman api-manifest`.
4. **A new behaviour** → a new register entry with evidence, a probe with both
   blocks and a `report:` block, and an `openapi.yaml` citation.
5. **A control or invariant failed** → a service regression; report it to the
   xcore team with the failing request from the report.

---

## 9. Roadmap

| Phase | Work | Status |
|---|---|---|
| **P0** | Settle C-1 to C-7; probe API-AVAIL-09; gate and seed checks; split markers | **done** except the marker split (§8.2) |
| **P1** | Data-loss coverage (D-08, D-24); the §5-H invariants; schema validation of live responses | **done** in `make api-probe` |
| **P2** | Structured blocks; generated assertions; the remaining entries; retirement map | **done** except API-DRIFT-03's automation and the Inso CLI check |
| **P3** | Snapshots and the examples sidecar; the drift lane scheduled on Connect | open |
| **P4** | Latency baselines | recorded per run; warn thresholds open |

Blocked on the xcore team: write verbs (authorisation), `includeHistory`,
series-level attributes, multi-version resolution, and production access — see
the asks in the report.
