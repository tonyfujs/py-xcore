# Deviations from SDMX 3.0

How the xcore service at `idpms-qa.worldbank.org/disseminate/sdmx` differs from
the standard it is meant to implement.

## Baseline

"SDMX 3.0" here means two specific normative artefacts, not a general impression:

| Concern | Normative artefact | Version |
|---|---|---|
| REST grammar, parameters, status codes | [`sdmx-twg/sdmx-rest`](https://github.com/sdmx-twg/sdmx-rest) | **v2.0.0** |
| Wire format of the payloads | [`sdmx-twg/sdmx-json`](https://github.com/sdmx-twg/sdmx-json) | **2.0.0** |

The 2.0.0 JSON schemas are vendored in [`schemas/`](./schemas/) so every payload
claim below is reproducible offline. The service's own media type
(`application/vnd.sdmx.structure+json;version=2.0.0`) confirms 2.0.0 is the right
baseline.

**This matters.** Validating against SDMX-JSON **2.1.0** (SDMX 3.1) — the version
bundled with the `sdmx-json` agent skill in this repo — reports 3 to 9 errors per
payload. Every one of those is 3.1-only drift. Against the correct 2.0.0 baseline
**every captured payload validates cleanly except one** — the empty availability
result, `D-49`, which is a genuine violation and would have been lost in the
noise. Several plausible-looking "deviations" were discarded on the same ground;
see [What is *not* a deviation](#what-is-not-a-deviation).

SDMX-REST v2.0.0, v2.1.0 and v2.2.0 all describe themselves as "The RESTful API
for SDMX 3.0"; v2.2.1 is the first for SDMX 3.1. So surface that arrives in
v2.2.0 — `limit`, `offset`, `sort`, `asOf` — is outside this baseline, but it is
SDMX 3.0, not SDMX 3.1 and not a vendor extension.

The maintenance rules (`POST`, `PUT`, `DELETE` on `/structure`) come from
`doc/maintenance.md`. The part of SDMX-REST that calls itself normative, its
OpenAPI definition, declares `GET` operations only at every tag.

### Which API this is

The service is a deployment of the **sxs** SDMX server (`meta.server: "sXs"` on
every response), which answers two REST APIs. Everything here is the **v3** API:

| Path | sxs API | Standard |
|---|---|---|
| `/disseminate/sdmx/…` | v3, the default | SDMX-REST v2.x (SDMX 3.0) |
| `/disseminate/v3/sdmx/…` | v3, named explicitly | the same |
| `/disseminate/v2/sdmx/…` | v2 | SDMX-REST v1.x (SDMX 2.1) |

Every probe uses the first form, and the service confirms what it is: its errors
name the handler (`service: dataV3`). The table was verified on 2026-11-27:
`/disseminate/v3/sdmx/…` returns the same structures and data as
`/disseminate/sdmx/…`, except that its self link doubles the prefix (`D-69`);
`/disseminate/v2/sdmx/…` answers in the SDMX 2.1 grammar
(`/v2/sdmx/data/TN1,MILLED_RICE,1.0`) and labels structures
`application/vnd.sdmx.structure+json; version=1.0`. The v3 API also routes a
bare artefact path (`/disseminate/sdmx/dataflow/…`, without `/structure`) to the
structure service. Only `D-69`'s probe uses another form than the first. Mind
the numbering: the vendor's "v3" is SDMX-REST **v2.x**, so a "v2.0.0" below is
the standard, never the v2 API.

### The vendor's documentation

sxs is documented at <https://sxs.dbmx.io/guide/>, and its source is published at
<https://gitlab.com/dbmx/sxs>. Neither is the baseline: this register measures
the service against SDMX, and a behaviour the vendor documents is still a
deviation when SDMX says otherwise. Both are cited below where they explain an
observation, or contradict an earlier reading of one. They describe the vendor's
current release, and QA does not match it everywhere — the vendor documents that
`limit` counts series on a series request, and QA counts observations there
(`D-14`) — so a vendor statement is a lead to probe, not an observation. Which
release QA runs is unknown: its `/healthcheck` reports an empty `gitHash`.

## Method

Derived from ~285 read-only `GET` probes against the QA instance, plus a
first-hand re-verification pass of every entry published here. Each entry quotes
the exact URL and the exact response. Captured payloads are in
[`examples/`](./examples/).

**Re-verified 2026-10-19** by `make api-probe`
(`scripts/run_api_probes.py`), which replays every request in
[`probes.yaml`](./probes.yaml) through curl and checks each one twice — against
what this register says (`observed:`) and against what SDMX requires
(`standard:`). The run, with every curl command and response excerpt, is in
[`docs/testing/reports/`](../testing/reports/); the issue report for the service
developers is generated from it.

**The write side, 2026-11-09.** Two `make api-probe-writes` runs (08:36 and
10:12 UTC, 25 and 27 requests) sent the first writes and the first requests
carrying a token, every write aimed at the sandbox agency `PYXCORE_TEST`. They
found `D-62`, `D-63` and `D-64`, and created nothing. Their results are
`xcore-api-results-2026-11-09-writes-run1.json` and
`xcore-api-results-2026-11-09-writes.json` in the same folder; the token appears
in neither, and the `CF-RAY` ids quoted below come from them.

**Authentication, 2026-11-11.** Those runs sent the token as
`Authorization: Bearer`, which is not how the service reads an API key. It
reads the key from an `x-api-key` header, which the user established on
2026-11-11. `D-62` is reframed accordingly. A writes run that day (16:32 UTC, 25 requests, the key as
`x-api-key`) confirmed the key, found `D-65` and confirmed `D-63` with the key,
and created nothing: `xcore-api-results-2026-11-11-writes.json`.

**Re-checked 2026-11-20** by the live contract suite (`make contract`): `D-31`
no longer reproduces (fixed, see the Summary), a related request found `D-68`,
and `D-55` still holds.

**The client's writes, 2026-11-19.** The live write tests of `py_xcore`
(`tests/test_client_write_live.py`, run by the user with the key, 17:16–18:20
UTC, every write through the sandbox guard) recorded the first responses to
successful writes: 16 submissions to `POST /structure`, all `201` (`D-66`,
`D-67`), and blocked `PUT` and `DELETE` (`D-63`). Each response's status,
content type, `CF-RAY` and body (an HTML page reduced to its title) went to a
gitignored evidence file; the key appears nowhere in it.

**Read against the vendor's documentation and the standard, 2026-11-26.** No
request was sent. The register was compared with the sxs documentation and
published source (see [The vendor's documentation](#the-vendors-documentation))
and with SDMX-REST at tags v2.0.0, v2.1.0 and v2.2.0 to v2.2.2. That corrected
statements about the standard (`limit`/`offset`/`sort`/`asOf` are SDMX 3.0
surface from v2.2.0; `allstubs` does not depend on `references`; `D-13` rests on
a "should"), reframed `D-62`, and withdrew conclusions the evidence never
carried: `asOf` "unsupported" (`D-33`), `format=` "`csv` only" (`D-29`),
`Accept-Language` "cosmetic" (`D-36`). Where the vendor contradicts an
observation, the observation stands and the conflict is listed under
[Unverified surface](#unverified-surface) for the next probe run.

**Re-probed against QA, 2026-11-27.** QA had restarted on 2026-11-26 at 06:26
UTC (`/healthcheck` `startTime`). A full `make api-probe` run
(`xcore-api-results-2026-11-27.json` and the issue report beside it) re-checked
every entry, and about 150 further read-only requests settled the leads the
2026-11-26 reading had listed: `asOf` works (`D-33`); every `format=` value the
vendor documents is served (`D-29`); `allstubs` applies without `references`;
a comma in a key unions whole keys; `Accept-Language` sets the SDMX-CSV
delimiter (`D-36`); `X-Range` and `rmax` page, and `limit` counts observations
on a series request too (`D-14`); `dataconstraint` is now a `404`, not a `400`
(`D-56`); the `/v3` prefix answers as the default one, with a broken self link
(`D-69`, new); `Prefer: respond-async` is ignored; `/healthcheck` and `/ready`
answer at the host root; the binary formats need an explicit
`dimensionAtObservation` (`D-06`). The one write the leads call for, the API key
sent as `Authorization: Basic`, went through `make api-probe-writes` that day
(control `API-AUTH-06`, 11:14 UTC): it authenticates a write as `x-api-key`
does.

**Entry ids are stable, not ordered.** A `D-nn` id is assigned once and never
reused, so entries appear in the section where they belong rather than in numeric
order, and a relocated or withdrawn entry leaves its number retired. Do not read a
gap or an out-of-sequence id as an error.

Three dataflows exist on the QA instance (2026-10-19):

| Dataflow | Observations | Notes |
|---|---|---|
| `TN1:MILLED_RICE(1.0)` | 97 | 26 series, key `REF_AREA.UNIT_MEASURE.FREQ`; the original fixture |
| `WB.DEC:DF_WDI_LABOR(1.0)` | 11 805 | 10 dimensions; attributes declared but no values loaded |
| `WB.DEC:DF_WDI_POPULATION(1.0)` | ~3 078 000 | observation-, group- and dataflow-level attributes. **Never query it unbounded** |

Until 2026-09 only MILLED_RICE existed, and entries written then say so where it
matters.

## Severity

| | Meaning |
|---|---|
| **data-loss** | Returns wrong or incomplete data with a `2xx`. A correct client cannot detect the problem. |
| **breaking** | Correct SDMX clients fail, or must special-case this service. |
| **unimplemented** | Standard surface that is absent. Honest, but incomplete. |
| **cosmetic** | Wrong but harmless if you know about it. |

## Summary

| Severity | Count | Entries |
|---|---|---|
| **data-loss** | 7 | D-08, D-11, D-12, D-13, D-14, D-24, D-54 |
| **breaking** | 25 | D-04, D-05, D-09, D-18, D-19, D-21, D-22, D-23, D-25, D-28, D-33, D-47, D-49, D-50, D-51, D-52, D-53, D-55, D-56, D-57, D-60, D-61, D-63, D-65, D-68 |
| **unimplemented** | 6 | D-01, D-02, D-03, D-15, D-17, D-30 |
| **cosmetic** | 27 | D-06, D-16, D-26, D-27, D-29, D-32, D-34, D-35, D-36, D-37, D-38, D-39, D-40, D-41, D-42, D-43, D-44, D-45, D-46, D-48, D-58, D-59, D-62, D-64, D-66, D-67, D-69 |

65 entries. **Fix these seven first** — they are the only ones that corrupt
results silently: `D-54` (a multi-dataflow query truncates every data set to the
first dataflow's size), `D-11`, `D-12` (parameters that fail open to discarding
data), `D-13` (a typo'd dimension broadens the query to everything), `D-14`
(`offset` alone returns nothing), `D-08` (over-long keys silently truncated),
`D-24` (index instability across pages). On the write side, writes
authenticate with an `x-api-key` header; only `POST` reaches the service, with
the key too (`D-63`); and a submission is read only when labelled
`application/json` (`D-65`). So an artefact can be created, and replaced by
submitting it again (answered `201`, `D-67`), but not deleted.

`D-20` was withdrawn on 2026-10-19 — see [What is *not* a
deviation](#what-is-not-a-deviation). `D-31` (`/structure?format=xml`
answered `500` with a leaked Node `TypeError`) was **fixed** by 2026-11-20:
that request now falls back to SDMX-JSON, which `D-29` records. Both numbers
are retired.

The counts and membership above are recomputed from the entry headings by
`tests/test_openapi_contract.py`, so they cannot drift.

---

## A. Unimplemented surface

### D-01 — `/schema` is not implemented · unimplemented
**SDMX 3.0:** `/schema/{context}/{agencyID}/{resourceID}/{version}` returns the
validation rules applying in a context.
**Observed:** every request returns `501`.
```
GET /schema/dataflow/TN1/MILLED_RICE/1.0
501  {"message":"schema query not yet implemented!"}
```
An honest `501` — unlike `D-22`.

### D-02 — `/metadata/{context}/…` is an undocumented alias of `/availability` · unimplemented
**SDMX 3.0:** the `/metadata` resource returns *reference metadata*
(`data.metadataSets`).
**Observed:** a non-standard path shape returns `200` with a **constraint**
message. Verified byte-identical to `/availability` after removing the
per-request `meta` block:
```
GET /metadata/dataflow/TN1/MILLED_RICE/1.0   -> 200, data.dataConstraints[]
GET /availability/dataflow/TN1/MILLED_RICE/1.0 -> 200, data.dataConstraints[]
data blocks identical: True
```
No reference metadata is obtainable from this service by any route. The endpoint
is worse than absent: it returns `200` for a question it does not answer.

It is deliberate, and still undocumented: the vendor's published source routes
`metadata` and `availability` to the same handler, and its documentation does
not mention the alias.

### D-03 — the normative `/metadata` shapes are unroutable · unimplemented
**Observed:** the second path segment is parsed as a `{context}`, so every
standard metadata shape fails.
```
GET /metadata/structure/dataflow/TN1/MILLED_RICE/1.0
501  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
```
Affects `/metadata/structure/…`, `/metadata/metadataflow/…` and
`/metadata/metadataset/…`.

---

## B. Path and grammar

### D-04 — the version segment is a semver *range*, validated before percent-decoding · breaking
**SDMX 3.0:** version is an SDMX version token supporting `*`, `+` (latest
stable), `~` (latest of any status) and explicit versions.
**Observed:** a semver-range validator that is not even stock node-semver, applied
to the raw undecoded segment.

| Sent | Result |
|---|---|
| `1.0` | `200` |
| `*`, `~` | `200` |
| *(omitted)* | `200` — resolves latest |
| `1.0.0` | `404` — no normalisation against the stored `1.0` |
| `+` | `404` — **correct**: every artefact reports `isFinal: false`, so there is no stable version |
| `~1.0.0` | `400 {"message":"Invalid SemVer Range: ~1.0.0"}` — node-semver accepts this |
| `1.0+` | `400 {"message":"Invalid SemVer Range: 1.0+"}` |
| `%2B` | `400 {"message":"Invalid SemVer Range: %2B"}` — the **encoded** form is echoed |
| `%2A`, `%7E` | `400 {"message":"Invalid SemVer Range: %2A"}` — encoded `*` and `~` fail the same way |

Two consequences: never percent-encode this segment, and use omission or `~`
rather than `+` to request the latest version. A comma list of versions
(`1.0,9.9`) works. `~1.0.0` is not SDMX-REST v2.0.0 syntax, and its prose
defines no `1.0+` either, so their `400` is right; only the SemVer wording of
the message is an implementation leak. (The `versions` pattern in the v2.0.0
OpenAPI file does let `1.0+` through; v2.1.0 rewrote it and defined the
wildcards, as `1.0.0+`, `1.0+.0` and `1+.0.0`.)

**What kind of defect this is** (corrected 2026-10-19). RFC 3986 §2.2 says URIs
that differ by percent-encoding a *reserved* character are not equivalent, and
`*`, `,` and `+` are all sub-delimiters — so a server may treat `%2A` as a literal
asterisk. The encoded-segment behaviour is therefore an interoperability hazard
(pysdmx encodes unconditionally), not a standards violation, and the `standard:`
blocks in `probes.yaml` mark it `recommended`. An earlier revision also counted
`+` → `404` as a deviation; with no final artefact on QA, it is not.

The key segment is matched before decoding too, and fails silently rather than
loudly: `/data/dataflow/TN1/MILLED_RICE/1.0/%2A.%2A.%2A` and
`.../1.0/ASIKHM001%2CASIKHM002.TONES.A` both return `200` with **zero**
observations, where the raw `*.*.*` and `ASIKHM001,ASIKHM002.TONES.A` return 97
and 7. Percent-encoding is legal in a URI path, and some client libraries apply
it to `*`, `~` and `,` unconditionally (pysdmx's `RestService` does). Against
this service, every path segment must be sent raw. Query-string values *are*
decoded, with the `+` caveat in `D-23`.

### D-05 — item-level structure queries resolve only parentless items · breaking
**SDMX 3.0:** `/structure/{itemSchemeType}/{agency}/{id}/{version}/{itemID}`
returns any item of the scheme.
**Observed:** child items `404`.
```
GET /structure/codelist/SDMX/CL1/1.0.0/A                  -> 200   (code A, no parent)
GET /structure/codelist/SDMX/CL1/1.0.0/B                  -> 404   (code B, parent = A)
GET /structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1        -> 200   (top level)
GET /structure/codelist/SDMX/CL_OCCUPATION/1.0/OC11       -> 404   (parent OC1)
GET /structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1111     -> 404   (grandchild)
GET /structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1,OC11   -> 200   OC1 only — the child is dropped
GET /structure/codelist/TN1/CL_PROVINCES/1.0/ASIKHM001    -> 404   (parent ASIKHM)
```
Re-verified 2026-10-19 on all three codelists.
Renders item queries useless on any hierarchical codelist — 609 of the 619 codes
of `CL_OCCUPATION` and 25 of 26 in `CL_PROVINCES` are children. Workaround: fetch
the scheme and select client-side.

### D-08 — over-long keys are silently truncated · data-loss
**SDMX 3.0:** trailing components may be omitted — "any dimension value omitted at
the end of the Key is assumed as equivalent to a wildcard" (`sdmx-rest` v2.0.0
`doc/data.md:18`). The standard says nothing about a key with **too many**
components.
**Observed:** the extra component is discarded and the query runs unfiltered.
```
GET .../1.0/ASIKHM005.TONES       -> 200, 4 obs  (FREQ wildcarded — REQUIRED behaviour)
GET .../1.0/ASIKHM005.TONES.A.2014 -> 200, 4 obs  (the "2014" silently dropped)
```
Only the second is a deviation; the first is mandated, and an earlier revision of
this entry wrongly counted it. The same holds on the 10-dimension LABOR flow:
`AFG.EMP.F._Z._Z._Z.A.ME_ILO.PT_EMP_W.A.2010` returns all 21 years of the series,
where `c[TIME_PERIOD]=ge:2010%2Ble:2010` returns 1; a 14-part key is accepted too. Appending a time value — the natural mistake,
since `TIME_PERIOD` *is* DSD position 3 — returns the unfiltered 4-year series
looking exactly like a successful filtered query. Filter time with
`c[TIME_PERIOD]` instead; the key covers non-time dimensions only.

### D-09 — comma unions silently drop unresolvable members · breaking
```
GET /data/dataflow/TN1,ECB/MILLED_RICE/1.0   -> 200, full TN1 data (no ECB exists)
GET /data/dataflow/BOGUSAG,ALSOBOGUS/.../1.0 -> 404
```
`404` only when *no* member resolves. A client cannot learn that half its request
was ignored.

### D-54 — a multi-dataflow query truncates every data set to the first dataflow's size · data-loss
**SDMX 3.0:** a data query returns all matching data. SDMX-REST v2.0.0 offers
`413` for a result the service will not produce; SDMX-REST 2.2 adds "If no limit
is set, all matching observations … must be returned".
**Observed** (2026-10-19, confirmed on three runs): when one `/data` request
spans several dataflows, every data set is cut to the **total** observation count
of whichever dataflow the server lists first — with a `200` and no signal.
```
GET /data/dataflow/*/*?c[REF_AREA]=ASIKHM005,ABW
200  data sets: MILLED_RICE 4, LABOR 3, POPULATION 97     <- POPULATION alone: 11 615
GET /data/dataflow/WB.DEC/*?c[REF_AREA]=ABW,AFG
200  data sets: LABOR 53, POPULATION 11 805               <- POPULATION alone: 23 230
GET /data/dataflow/TN1,WB.DEC/MILLED_RICE,DF_WDI_LABOR/1.0
200  data sets: MILLED_RICE 97, LABOR 97                  <- LABOR alone: 11 805
```
97 is MILLED_RICE's total and 11 805 LABOR's — not the first data set's filtered
count, and not a fixed page size. It looks like a range computed from the first
dataflow's `obs_count` and reused for every data set. Every cross-dataflow query
(agency `*`, flow `*`, any comma union) is affected, and how much is lost changes
whenever a dataflow is added. **Query one dataflow at a time.**

**Re-probed 2026-11-27**, after QA grew from three dataflows to eight: the same
three flows, named by agency, are cut exactly as before, and agency `*` now loses
different rows.
```
GET /data/dataflow/TN1,WB.DEC/*?c[REF_AREA]=ASIKHM005,ABW
200  data sets: MILLED_RICE 4, LABOR 3, POPULATION 97     <- unchanged
GET /data/dataflow/WB.DEC/*?c[REF_AREA]=ABW,AFG
200  data sets: LABOR 53, POPULATION 11 805               <- unchanged
GET /data/dataflow/*/*?c[REF_AREA]=ASIKHM005,ABW
200  data sets: PYXCORE_TEST:DF_WF 0, MILLED_RICE 2, DF_PIP 0, TEST_DF_IDS 0,
     LABOR 3, POPULATION 11 615                           <- MILLED_RICE alone: 4
GET /data/dataflow/PYXCORE_TEST,TN1/*?c[REF_AREA]=ASIKHM005,ABW
200  data sets: DF_WF 0, MILLED_RICE 2
```
With agency `*` the sandbox's `DF_WF`, which holds two observations, is listed
first, and MILLED_RICE is cut to 2. LABOR and POPULATION are not cut in that
query, although each exceeds 2, so the first-dataflow rule does not account for
every selection; no simpler rule fits all four. The probe now names the agencies
(`TN1,WB.DEC`), which isolates the three original dataflows and does not move
when another agency adds one.

### D-57 — `limit` counts per data set across dataflows, and is refused on a wildcarded context · breaking
`limit` is post-baseline (SDMX-REST 2.2: "the maximum number of observations …
to be returned"), so this is an extension defect. The per-data-set count is how
the vendor documents it — "limit search param used with multi dataset queries is
applied to all subqueries" — so it is by design, where the standard's `limit`
bounds the response.
```
GET /data/dataflow/WB.DEC?limit=1   -> 200, two observations (one per dataflow)
GET /data?limit=1                   -> 400 {"message":"Cannot use range data requests with many contexts"}
```
Combined with `D-54`, a cross-dataflow query can be neither paged nor fetched
whole.

### D-50 — `/availability` alone rejects trailing-segment omission · breaking
**SDMX 3.0:** "Default values do not need to be supplied if they are the last
element in the path" (`sdmx-rest` v2.0.0 `doc/availability.md`), and every
availability path parameter defaults to `*`.
**Observed:** the service honours that on two resources and not the third.
```
GET /data          -> 200  (the whole flat dataset — no longer sent: with three
                           dataflows it streams ~3.1 M observations; /data/dataflow/TN1
                           shows the same omission)
GET /structure     -> 200  (dataflows)
GET /availability  -> 501  {"message":"'context' param must be one or many of
                            ['datastructure', 'dataflow', 'provisionagreement', '*']"}
```
The `501` is doubly wrong: the omission is legal, and the error names `*` as an
acceptable value while `D-15` records that `*` is refused when actually supplied.

### D-06 — `dimensionAtObservation=AllDimensions` has five undocumented side effects · cosmetic
The default `/data` response is already flat with `AllDimensions`-style keys, so
the parameter looks cosmetic. It is not — passing it explicitly switches an
internal code path:

| | omitted | `=AllDimensions` |
|---|---|---|
| `sort` | `406` | honoured |
| `Content-Range` | absent (a total of `undefined` until 2026-11-26) | `values …/97` |
| `limit=0` status | `200` | `206` |
| dimension value order | sorted | storage order |
| `format=parquet`, `arrow`, `arrowstream`, `protobuf` | `406 {"message":"Unknown dimension at observation \"undefined\" param!"}` | served (2026-11-27) |

It also silently changes results and explains several otherwise-contradictory
behaviours, so always send it explicitly. The binary formats need only some
explicit value (`TIME_PERIOD` works too): their `406` names the JavaScript
`undefined` that the omitted parameter becomes on the way to their writer.

The *default packaging* this entry describes is a separate, genuine deviation —
see `D-51`. An earlier revision of D-06 disclaimed it ("not a standards deviation
in itself"); that was wrong.

### D-51 — `/data` defaults to flat packaging where the standard defaults to the time dimension · breaking
**SDMX 3.0:** `dimensionAtObservation` has no fixed default — the parameter table
gives "Depends on DSD", and the service "is expected to default to TimeDimension,
if the data structure definition has one, or else, to default to AllDimensions"
(`sdmx-rest` v2.0.0 `doc/data.md:23`). `TN1:MILLED_RICE(1.0)`
has one: `TIME_PERIOD`, at DSD position 3.
**Observed:** the default is `AllDimensions`-style flat packaging.
```
GET /data/dataflow/TN1/MILLED_RICE/1.0                            (no parameters)
200  97 observations, dataSets[0].observations present, `series` ABSENT

GET /data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=TIME_PERIOD
200  26 series, dimensions split series=[REF_AREA,UNIT_MEASURE,FREQ] / observation=[TIME_PERIOD]
```
A conformant client that omits the parameter and expects a time-series view gets a
flat message instead — with no error, and no signal in the envelope. It must read
`dataSets[].series` vs `dataSets[].observations` to find out.

**Send `dimensionAtObservation` explicitly on every request.** That is good advice
against this service regardless (`D-06`), but here it is the only way to get the
packaging the standard would have given you by default.

Scope note: the standard's verb is "is expected to", not MUST, so a service that
documented a different default would be defensible. This one documents the
standard's: the vendor's Formats guide says "a specific dimension (by default the
time dimension) returns series". The flat default contradicts that too.

---

## C. Query parameters

### D-11 — `attributes` fails open to discarding data · data-loss
**SDMX 3.0:** `attributes` ∈ `dsd | msd | dataset | series | obs | all | none |
{attribute_id}`, **default `dsd`** (`sdmx-rest` v2.0.0 `doc/data.md:24` — only
`measures` defaults to `all`). The options are not all attachment levels: `dsd`
and `msd` select by *where the attribute is defined*, `all`/`none` are totals, and
`{attribute_id}` names components directly. The `{attribute_id}` form is the
sharpest untested case of the defect below — a *legal* component id may well strip
too.
**Observed:** binary, and any unrecognised value strips attributes silently.
```
GET .../1.0                  -> attributes.observation=['SOURCE'], obs arrays len 2
GET .../1.0?attributes=all   -> ['SOURCE'], len 2
GET .../1.0?attributes=dsd   -> ['SOURCE'], len 2
GET .../1.0?attributes=obs   -> [],         len [0,1]
GET .../1.0?attributes=TYPO  -> [],         len [0,1]     <- identical to 'obs'
```
Effective rule: `∈ {all, dsd}` includes, **everything else strips**. A misspelled
value therefore loses data with a `200` and no warning.

POPULATION settles the case MILLED_RICE could not (2026-10-19). Its DSD declares
`OBS_STATUS` and `DECIMALS` at **observation** level, `UNIT_MULT` on the
dimensions `SEX`, `UNIT_MEASURE`, and `EST_METHOD` at dataflow level:
```
GET .../DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&attributes=all
    -> attributes.observation = [UNIT_MULT, OBS_STATUS, DECIMALS, EST_METHOD]
...&attributes=obs                 -> []   <- strips the observation-level attributes it asks for
...&attributes=dataset             -> []   <- strips the dataflow-level EST_METHOD
...&attributes=OBS_STATUS,DECIMALS -> [OBS_STATUS, DECIMALS]   (ids work)
```
So the effective rule is `∈ {all, dsd}` or explicit attribute ids include, and
every other value — standard or not — strips everything. `series` and `msd` stay
unproven (no flow has series-level or reference-metadata attributes). `none` is
the one value for which stripping everything is the right answer; the defect is
the typo, `obs` and `dataset`. The vendor documents `all`, `none`, `dsd`, `msd`
and a list of ids, and none of `dataset`, `series` or `obs`.

`obs` deserves a fair reading. `TN1:MILLED_RICE(1.0)` declares `SOURCE` with an
`attributeRelationship` of `dataflow`, so excluding it from an *observation-level*
request is defensible. **But the same response presents `SOURCE` under
`attributes.observation`.** The DSD and the message contradict each other; that
inconsistency, not the filtering, is the defect. Fixing it means either
re-declaring `SOURCE` or presenting it at dataflow level.

### D-12 — `measures` fails open the same way · data-loss
```
GET .../1.0?measures=all   -> measures.observation=[OBS_VALUE], obs [5541424, "MAFF_..."]
GET .../1.0?measures=none  -> measures.observation=[],          obs ["MAFF_..."]
GET .../1.0?measures=TYPO  -> measures.observation=[],          obs ["MAFF_..."]
```
Rule: `all` or a measure id (`measures=OBS_VALUE`, verified 2026-10-19)
includes; everything else strips. When measures are stripped,
**position 0 of each observation array holds the first attribute**. A positional
decoder assuming the measure comes first will silently read an attribute as the
value.

Note the shape: `measures` retains its `observation` key and **empties the
array** — it does not become `{}`. That distinction is load-bearing, because
SDMX-JSON gives an *absent* `measures` key a different meaning (one implicit
`OBS_VALUE` at position 0, the backward-compatibility rule) from a
present-but-empty one (genuinely zero measures). A decoder that tests the key for
falsiness conflates the two and will re-insert a measure that was stripped.
`attributes` behaves the same way — all four level keys stay, emptied.

### D-13 — an unknown component in `c[…]` silently broadens the query · data-loss
**SDMX 3.0:** names no rule for an unknown component id. The nearest text is
`422`, which a service "should return … when a request is syntactically correct
but fails a semantic validation" (`sdmx-rest` v2.0.0 `doc/status.md`) — a filter
on a component the DSD lacks fits that. The standard's leniency advice ("be
lenient and return the data matching the query", `doc/tips.md`) is about unknown
*codes*, and dropping a whole filter does not return the data matching the query.
So the basis is a "should", not a "must": `probes.yaml` marks the `standard:`
block `recommended`.
**Observed:** ignored entirely.
```
GET .../1.0?c[REF_AREA]=ASIKHM001  -> 200, 3 observations
GET .../1.0?c[NOSUCHDIM]=X         -> 200, 97 observations  (the full unfiltered set)
```
A typo'd dimension turns a narrow query into "everything" while still returning
`200`. Contrast `dimensionAtObservation`, the one parameter that does reject a bad
value. Validate ids against `/structure` before filtering.

`/availability` behaves the same (2026-10-19): `c[NOSUCHDIM]=X` returns the
unfiltered answer (`obs_count "97"`), and an operator-less `c[TIME_PERIOD]=2016`
gets a (well-formed) `400`. On coded dimensions all ten operators work —
`eq ne lt le gt ge co nc sw ew`, checked against client-side filtering — and so
do filters on the measure (`c[OBS_VALUE]=gt:1000000`) and on an attribute
(`c[SOURCE]=…`).

Related, and also non-standard: **the operand grammar differs by component type.**
Coded dimensions take bare values with `,` for OR. The time dimension *requires* a
range operator and rejects `eq:`:
```
c[TIME_PERIOD]=2017      -> 400 { message: malformed start TIME_PERIOD condition, operator is required }
c[TIME_PERIOD]=eq:2017   -> 400 { message: wrong operator: eq is not accepted }
c[TIME_PERIOD]=ne:2015   -> 400 (malformed JSON body)
c[TIME_PERIOD]=ge:2016   -> 200, 46 observations
```
(Both of those `400` bodies are malformed JSON — see `D-21`.)

### D-14 — `offset` is inert without `limit`, and degenerate values succeed · data-loss
`limit`/`offset` are **not in the SDMX-REST v2.0.0 baseline**: they arrive in
v2.2.0, still an SDMX 3.0 release. Against this baseline that makes it an
extension defect rather than a deviation — but it silently returns empty results,
which is worse in practice.
```
GET .../1.0?offset=5          -> 200, 0 observations   (206 until 2026-11-26)
GET .../1.0?offset=0          -> 200, 0 observations
GET .../1.0?limit=5&offset=5  -> 200, 5 observations   (correct rows; 206 from 2026-10-19 to 2026-11-26)
GET .../1.0?limit=-1          -> 200, exactly 1 observation
GET .../1.0?limit=abc         -> 200, 0 observations
GET .../1.0?limit=0           -> 200, 0 observations
```
Sending `offset` alone — the obvious way to skip a page — yields "no data" rather
than an error. An unvalidated client value (`limit=abc`) looks like an empty
dataflow.

The vendor's published source shows the arithmetic: once either parameter is
present, a missing or non-numeric `limit` becomes `0` and a negative one its
absolute value. Its documentation adds two more ways to page, both verified on
2026-11-27: `rmax`, an alias of `limit` (`rmax=5` → 5 observations), and an
`X-Range` request header — `values=0-9` returns 10 observations, `values=10-19`
the next ten, and a malformed value is refused with
`400 {"message":"Wrong X-Range value"}`, the one paging input the service
validates.

**On a series request, all three count observations** (2026-11-27). The vendor
documents that "series ranges count series, not observations"; QA does not:
```
GET .../1.0?dimensionAtObservation=TIME_PERIOD&limit=2          -> 200, 2 series of 1 observation each
GET .../1.0?dimensionAtObservation=TIME_PERIOD&limit=5          -> 200, 5 series of 1 observation each
GET .../1.0?dimensionAtObservation=TIME_PERIOD                  -> 200, 26 series, 97 observations
```
The first `N` observations in storage order come back, grouped into whatever
series they belong to, with `200` and no `Content-Range`. SDMX-REST v2.2.0
allows either count ("observations (or series keys)"), so this is a mismatch with
the vendor's documentation, not with the standard. But a client that pages a
series request expecting whole series gets fragments, and nothing in the
response says the series are incomplete.

`limit` also prunes `data.structures[].dimensions[].values[]` to the returned
page, which is what makes `D-24` fatal for pagination.

### D-23 — `sort` is single-component and requires an explicit `dimensionAtObservation` · breaking
`sort` is not in the SDMX-REST v2.0.0 baseline: v2.2.0 adds it, with `+` joining
components.
```
GET .../1.0?sort=REF_AREA
406  { message: sort query param is not supported to extract series! }
GET .../1.0?sort=REF_AREA&dimensionAtObservation=AllDimensions
200  ascending by REF_AREA
GET .../1.0?sort=REF_AREA:desc&dimensionAtObservation=AllDimensions
200  descending
```
Multi-component sort is **impossible**. SDMX joins components with `+`, but the
service form-decodes `+` to a space:
```
?sort=REF_AREA+TIME_PERIOD:desc&dimensionAtObservation=AllDimensions
406  { message: Unknown component ID REF_AREA TIME_PERIOD in sort param }
```
Percent-encoding as `%2B` embeds a literal `+` inside one id and fails equally.

The form-decoding is global to the query string, so it also breaks the standard
AND joiner inside `c[…]`:
```
GET .../1.0?c[TIME_PERIOD]=ge:2015+le:2016
400  { message: Wrong start date format: 2015 le:2016 }     (malformed JSON, D-21)
GET .../1.0?c[TIME_PERIOD]=ge:2015%2Ble:2016
200  46 observations — the inclusive 2015–2016 range
GET .../1.0?c[TIME_PERIOD]=ge:2015&c[TIME_PERIOD]=le:2016
400  { message: Malformed query for TIME_PERIOD! }
```
(The last `400` is right in itself: the standard allows `c` "only once per
Component", `doc/data.md`. It is listed because it rules out the obvious way
around the broken `+`.)

Send `+` as `%2B` in every query value — including the offset sign of
`updatedAfter`, where a raw `+00:00` becomes
`406 {"message":"Invalid date '2020-01-01T00:00:00 00:00' for updatedAfter"}`.

### D-15 — `/availability` supports only the `dataflow` context, but advertises three · unimplemented
```
GET /availability/datastructure/TN1/MILLED_RICE/1.0
501  {"message":"'context' param must be 'dataflow' other values not yet supported"}
GET /availability
501  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
```
The two messages contradict each other: the second advertises values the first
refuses. The context segment is also **mandatory** here, unlike every other
resource.

### D-16 — `formatVersion` is accepted and ignored · cosmetic
`formatVersion` is part of the documented **non-normative** `format=` extension
(v2.0.0 `doc/extend.md`: "an example of how to extend the API and not … a
normative part of the standard"), so this is an
extension defect rather than missing standard surface — the same class as `D-29`.

Ignored both alone and alongside `format=csv`, where the output is byte-identical
(10 302 bytes, same header row) whatever version is requested. The vendor's
documentation agrees: "The SDMX-CSV version follows the API version: SDMX-CSV
1.0 on the V2 API and SDMX-CSV 2.0 on the V3 API."

`includeHistory` **is** SDMX 3.0 surface, but this fixture cannot test it — see
"Unverified surface". An earlier revision filed it here as "accepted and ignored";
that conclusion was not supported by the evidence.

### D-17 — `/availability?updatedAfter=` is format-validated then ignored · unimplemented
```
GET /availability/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z
200  obs_count "97", all 26 codes, full 2014-2017 range
     (byte-identical to baseline after stripping meta)
GET /availability/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=bogus
406  {"message":"Invalid date 'bogus' for updatedAfter"}
```
Rejecting bad values while ignoring good ones is the worst combination: the
parameter looks functional. It works correctly on `/data`.

### D-18 — `/availability` reports unknown components as empty rather than erroring · breaking
```
GET /availability/dataflow/TN1/MILLED_RICE/1.0/*/NOSUCHCOMPONENT
200  "keyValues": []
```
Indistinguishable from a component that genuinely has no values — and the answer
itself violates SDMX-JSON 2.0.0 (`keyValues` has `minItems: 1`). Since 2026-10 the
`*.*.*/{componentId}` form of this request is blocked by the gateway (`D-55`);
`*` as the whole key is equivalent and passes.

### D-30 — `/availability?references=` accepts only `none` · unimplemented
```
GET /availability/dataflow/TN1/MILLED_RICE/1.0?references=all
400  {"message":"references query parameter only supports values 'none'!"}
```
SDMX-REST v2.0.0 defines seven values (v2.2.0 adds `valuelist`). Consequence:
availability never returns the referenced codelists, so resolving a code to a
label needs a second `/structure` call — exactly the round trip `references`
exists to avoid.

### D-29 — `format=` answers a value it does not serve with JSON, silently · cosmetic
`format=`/`formatVersion=` are a documented non-normative SDMX extension. Its
own tokens differ from the vendor's: `jsondata` is its name for SDMX-JSON and
`csvdata` for SDMX-CSV.

**Served** (2026-11-27, every value the vendor documents; the four binary ones
only with an explicit `dimensionAtObservation`, without which they answer
`406 … "undefined" param!`, `D-06`):
```
?format=json              -> 200, application/json (SDMX-JSON 2.0, as with no format)
?format=csv               -> 200, application/vnd.sdmx.data+csv, 10302 bytes
                             content-disposition: attachment; filename=TN1_MILLED_RICE_1_0.csv
?format=csvfile           -> the same as csv
?format=csvfilewithlabels -> 200, application/vnd.sdmx.data+csv, 15510 bytes, a label column after each id column
?format=parquet           -> 200, application/vnd.apache.parquet
?format=arrow             -> 200, application/vnd.apache.arrow
?format=arrowstream       -> 200, application/vnd.apache.arrow.stream
?format=protobuf          -> 200, application/protobuf
```
**Not served, and not refused:**
```
?format=csvdata               -> 200, JSON   (the extension's own SDMX-CSV token)
?format=xml                   -> 200, JSON
?format=structurespecificdata -> 200, JSON
?format=nosuchformat          -> 200, JSON
?format=jsondata              -> 200, JSON   (the format asked for, labelled application/json — D-25)
```
The defect is the fallback: a client asking for a format the service does not
serve gets another one with `200`, and the extension's own `csvdata` is one of
them. An earlier title, "implemented for `csv` only", rested on three values;
the 2026-11-26 revision withdrew it, and the 2026-11-27 run showed six more
served.

The vendor also documents that `format=csv`, like a plain
`Accept: application/vnd.sdmx.data+csv`, is not always SDMX-CSV: once the
operator enables native CSV it returns another column layout, with `;` as the
delimiter, under the same media type, and `csvfilewithlabels` is what "always
uses the SDMX-CSV formatter". (Its published source keeps the `Accept` header on
SDMX-CSV when it carries `labels=both` or `labels=name`.) QA returns SDMX-CSV
2.0 for `format=csv`, so native CSV is off here. A `;` delimiter on QA comes from
`Accept-Language` instead, which is conformant (see `D-36`).

`/structure` behaves the same way since 2026-11-20 (until then it answered
`500`, the retired `D-31`):
```
GET /structure/dataflow/TN1/MILLED_RICE/1.0?format=xml -> 200, application/vnd.sdmx.structure+json  a5d59bbdaf5cd28d-FRA
```
Asking for SDMX-ML through `Accept` instead gets a `500` (`D-68`).

---

## D. Status codes and the error model

**The normative requirement, stated once.** SDMX-JSON 2.0.0 defines an error
message precisely: a top-level **`errors[]`** array of status-message objects,
each with a **required numeric `code`** (data schema `:25-29,187-194`; structure
schema `:399-437`). The member is `errors`; `statusInformation` appears in neither
2.0.0 schema.

Measured against that: **no error body this service emits is a conformant
SDMX-JSON error message.** `{"message": …}` is the wrong container, it carries no
machine-readable code, and one shape (`D-21`) is not parseable JSON at all. Every
entry below is a consequence of that single fact.

### D-19 — empty results are `200`/`206`, never `204`; `206` does not mean truncation · breaking
**SDMX 3.0:** a query that matches nothing **should** return `204 No Content` — a
recommendation, not a requirement. Neither `206` nor `Content-Range` appears
anywhere in SDMX-REST at any version, so the paging half below is measured against
HTTP semantics, not SDMX.
**Observed:** `204` was never produced by any probe. An empty result is `200` with
`"observations": {}` and a complete envelope.

`206` and `Content-Range` depend on whether `dimensionAtObservation=AllDimensions`
is sent, not on whether the response is partial (re-probed 2026-11-27; no request
sent a `Range` header):

| Request | Status | Rows | `Content-Range` |
|---|---|---|---|
| `?limit=2` (genuinely truncating, 2 of 97) | **`200`** | 2 | absent |
| `?offset=5` (degenerate, returns nothing) | `200` (was **`206`** until 2026-11-26) | 0 | absent |
| `?dimensionAtObservation=AllDimensions` (no paging) | `200` | 97 | `values 0-96/97` |
| `…&limit=2` | **`206`** | 2 | `values 0-1/97` |
| `…&offset=5` | **`206`** | 0 | `values 5-4/97` |
| `…&limit=0` | **`206`** | 0 | `values 0--1/97` |
| `…&limit=10&offset=90` | **`206`** | 7 | `values 90-99/97` |

Under the default packaging, a truncated page is `200` and says nothing. Under an
explicit `AllDimensions`, every paging response is `206`, an empty one as much as
a real page, and the ranges are impossible: an end before the start, a negative
end, an end beyond the total. Until the 2026-11-26 redeployment the default
packaging answered `offset=5` with `206` too, and its `Content-Range` carried
literal JavaScript values (`values undefined-NaN/undefined`); `values 0-969/97`
was also recorded. Neither was seen on 2026-11-27. Never use the status code to
detect paging, nor `Content-Range`. **Derive counts from the payload.** The
header is deliberately not described in `openapi.yaml`.

The header is a documented vendor feature — "Range requests return a
`Content-Range` header; series ranges count series, not observations" — fed by
`limit`/`offset` or an `X-Range` request header (`values=N-M` in the published
source). The vendor's changelog records fixes to it in 2026-09 and 2026-10.
`X-Range` works (2026-11-27, `D-14`): `values=0-9` answers `206` with
`Content-Range: values 0-9/97`. QA does not follow the documented series rule:
on a series request no `Content-Range` is sent at all.

### D-21 — some error bodies are not valid JSON · breaking
**The single most important entry for a client author.** The `/data`
query-parameter validation layer emits pseudo-JSON with an unquoted key and an
unquoted value — while advertising `Content-Type: application/json`.
```
GET .../1.0?dimensionAtObservation=NOPE
406  application/json
{ message: Unknown dimension at observation "NOPE" param! }

>>> json.loads(body)
JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 3 (char 2)
```
Byte-confirmed with `od -c`: `7b 20 6d 65 73 73 61 67 65 3a 20` → `{ message: `.
Note the value itself contains raw double quotes, so it is not salvageable by
naive quoting either.

Known malformed emitters: bad `dimensionAtObservation`, bad `sort`, and
`c[TIME_PERIOD]` syntax errors. Well-formed emitters at the *same status*: bad
`updatedAfter`. **The shape cannot be predicted from the status code.**

Two further body shapes exist: **zero bytes with no `Content-Type`** — on `431`,
and on **every `/data` parameter-validation error under CSV negotiation**:
```
GET .../1.0?format=csv&dimensionAtObservation=NOPE   -> 406, 0 bytes
GET .../1.0?format=csv&c[TIME_PERIOD]=ge:abc         -> 400, 0 bytes
```
The pseudo-JSON body of the JSON path is simply absent, so a CSV client has only
the status code to go on. (The `+`-key case recorded in an earlier revision is
one instance of this rule.)

Client rule: try `json.loads`; on failure extract the text after `message:`; on an
empty body synthesise from the status. Any code path calling `response.json()`
on a non-2xx response will raise and mask the real error.

### D-22 — `501` is used for plain invalid enum values · breaking
```
GET /data/nosuchcontext/TN1/MILLED_RICE/1.0
501  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
```
This is a `400`-class problem. Because `/schema` legitimately returns `501`, a
client cannot use the status to decide whether to stop calling an endpoint.

### D-28 — `406` means "bad parameter value", not "unacceptable media type" · breaking
```
GET .../1.0?dimensionAtObservation=NOPE            -> 406
GET .../1.0?lastNObservations=0                    -> 406 {"message":"Invalid value 0 for lastNObservations"}
GET .../1.0  with  Accept: application/pdf         -> 200, application/json
GET .../1.0  with  Accept: application/vnd.sdmx.data+xml;version=3.0.0 -> 200, application/json
```
Exactly inverted from the HTTP meaning. Content negotiation is effectively absent
(`D-25`–`D-27`), so `406` was repurposed.

### D-33 — `404` is completely undifferentiated · breaking
Unknown agency, unknown dataflow, unknown version and an `asOf` earlier than the
first publication of the data all return the byte-identical 23-byte body:
```
{"message":"Not Found"}
```
A client cannot report which part of the request was wrong — and, per the section
preamble, has no `code` to branch on either. Severity is `breaking` on that
grounding: the normative envelope exists precisely so a client can discriminate,
and here there is nothing to discriminate with.

**`asOf` works; only its "nothing then" answer is this `404`** (settled
2026-11-27). The service selects the data sets published on or before the
instant, to the second, as the vendor's published source does.
`TN1:MILLED_RICE(1.0)`'s data set has `validFrom: 2020-10-01T12:27:16.000Z`:
```
GET /data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions&asOf=…
  2020-10-01T12:27:15Z   -> 404 {"message":"Not Found"}
  2020-10-01T12:27:16Z   -> 200, 97 observations, data sets identical to no asOf
  2026-11-27T00:00:00Z   -> 200, the same
  2026-11-27             -> 200, the same
  2099-01-01T00:00:00Z   -> 200, the same
  garbage                -> 406 {"message":"Invalid date 'garbage' for asOf"}
GET /availability/dataflow/TN1/MILLED_RICE/1.0?asOf=2019-01-01T00:00:00Z -> 404, the same body
GET /structure/dataflow/TN1/MILLED_RICE/1.0?asOf=2019-01-01T00:00:00Z    -> 200, asOf ignored
```
Earlier revisions took the 2019 `404` to mean "`asOf` is unsupported — never send
it"; that one request predated every QA data set. A `404` for "no data as of
then" is the right status. It is in this entry only because its body is the
same 23 bytes as a missing dataflow's.

### D-68 — `/structure` answers an SDMX-ML `Accept` header with a plain-text `500` · breaking
**SDMX 3.0:** a structure query selects its format by content negotiation, and
SDMX-REST v2.0.0 lists SDMX-ML 3.0 (`application/vnd.sdmx.structure+xml;version=3.0.0`)
among the structure formats; a service that does not produce the requested
format answers `406 Not Acceptable`
([`doc/status.md`](https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md)).
**Observed** (2026-11-20, anonymous reads): every SDMX-ML structure media type,
on every artefact type tried, gets a `500` from the application.
```
GET /structure/dataflow/TN1/MILLED_RICE/1.0
  Accept: application/vnd.sdmx.structure+xml;version=3.0.0  -> 500 text/plain "Internal Server Error"  a5d59f5448c1d3bd-FRA
  the same again                                            -> 500                                      a5d59f55ac60d3bd-FRA
  Accept: application/vnd.sdmx.structure+xml;version=2.1    -> 500                                      a5d59f56bf4ed3bd-FRA
  Accept: application/vnd.sdmx.structure+xml                -> 500                                      a5d59f57c9c3d3bd-FRA
  Accept: application/vnd.sdmx.structure+json;version=2.0.0 -> 200 SDMX-JSON (control)                  a5d59f58dcb6d3bd-FRA
  Accept: application/xml                                   -> 200 SDMX-JSON                            a5d59e671ee61e53-FRA
GET /structure/codelist/TN1/CL_PROVINCES
  Accept: application/vnd.sdmx.structure+xml;version=3.0.0  -> 500 text/plain                          a5d59f59df60d3bd-FRA
```
Every `500` carries `X-Powered-By: Express`: it comes from the Node application,
not the gateway. The body is Express's default 21-byte `Internal Server Error`,
the same as a bearer header's (`D-62`). This request had never been sent before;
the related `format=xml` path, which answered `500` until it was fixed (the
retired `D-31`), now falls back to JSON (`D-29`). On `/data`, an SDMX-ML `Accept`
is answered with JSON instead (`D-28`).

**Impact:** a client that asks for SDMX-ML gets a server error that says nothing
about the format, and must ask for SDMX-JSON instead. `py_xcore` always asks for
SDMX-JSON. **Fix:** serve SDMX-ML, or answer a structure format the service does
not produce with `406`.

### D-62 — any `Authorization: Bearer` header is answered `500` instead of `401`, on reads and writes · cosmetic
**HTTP:** credentials in a scheme the server does not support are refused with
`401` and a challenge naming the schemes it does
([RFC 9110 §11.6.1](https://www.rfc-editor.org/rfc/rfc9110#section-11.6.1),
[§15.5.2](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2)); a resource that needs no
credentials can ignore them. A `500` means the server met "an unexpected
condition" ([RFC 9110 §15.6.1](https://www.rfc-editor.org/rfc/rfc9110#section-15.6.1)).
**The scheme** (2026-11-11): the service reads its API key from an `x-api-key`
header, which it announces nowhere (`D-64`). The vendor's documentation
describes API keys sent as `Authorization: Basic <key>`, and its published
source reads either header, `x-api-key` first. On a read `Basic` is ignored;
on a write it authenticates as `x-api-key` does (2026-11-27, control
`API-AUTH-06`): an id-less submit got the handler's own
`400 {"message":"id cannot be null"}`, which sxs reaches only past its
write-permission check, where a missing or wrong key gets `401`. The key goes
raw after the word `Basic`, not as RFC 7617's base64 `user:password`. The
user established
`x-api-key`: with the key sent that way, `POST /structure` reaches the
application, and WF-4's create in `workflows.yaml` was answered
`400 {"message":"Wrong empty message"}` — about the body, not the key. A read
with `x-api-key: pyxcore-probe-invalid-0000000000000000` is `200`, unchanged.
Control `API-AUTH-06` in `probes.yaml` checks the key end to end.
**Observed** (2026-11-09, the two writes runs): every request with an
`Authorization: Bearer …` header that reached the service, whatever followed
the word, got `500`, `Content-Type: text/plain; charset=utf-8` and the 21-byte
body `Internal Server Error`, on reads and writes alike. (The bearer-carrying
`DELETE`s never reached it: the gateway answered them first, `D-63`.)
```
POST /structure                        Bearer <valid token>        -> 500  a57c09ea693fd6a7-IAD
POST /structure                        Bearer pyxcore-probe-invalid-0000000000000000
                                                                   -> 500  a57c0a117aca6fa1-IAD
POST /structure                        Bearer   (no token)         -> 500  a57c0a0478b437c5-IAD
GET  /data/dataflow/TN1/MILLED_RICE/1.0  Bearer <valid token>      -> 500  a57b7dd9e81735e8-FRA, a57c0a267a172f18-IAD
GET  /data/dataflow/TN1/MILLED_RICE/1.0  Bearer pyxcore-probe-invalid-0000000000000000
                                                                   -> 500  a57b7deaaeebd2a8-FRA, a57c0a394bff7f56-IAD
GET  /structure/dataflow               Bearer <valid token>        -> 500  a57b7de4fba64d54-FRA, a57c0a330a331972-IAD

The same requests without the header:
GET  /data/dataflow/TN1/MILLED_RICE/1.0                            -> 200, 97 observations
GET  /structure/dataflow                                           -> 200, three dataflows
POST /structure                                                    -> 401 (D-64)
```
`GET /structure/dataflow` with the invalid token, which neither run sent,
answered `500` as well when the live guard
`TestDocumentedDeviations::test_a_bearer_header_on_a_read_returns_500` first ran
(2026-11-09). Re-checked 2026-11-11: `GET /structure/dataflow?detail=allstubs`
with that bearer header is still `500`, and so is the same request with
`x-api-key` alongside; without the bearer header it is `200`. The `500` carries
`X-Powered-By: Express` and an `ETag`, so it comes from the application, not the
Cloudflare edge. The body is captured verbatim in
[`examples/publish/bearer-failure-response.txt`](./examples/publish/bearer-failure-response.txt).

**Bearer is a scheme of the product, not a foreign one** (corrected 2026-11-26).
Earlier revisions called it "a scheme the service does not use". The vendor's
documentation says the opposite — its auth pipeline "Validates OIDC tokens or API
keys" — and its published source hands a bearer token to an authentication
service, treats a `401` or `403` from it as "anonymous", and rethrows any other
failure. A rethrown failure reaches Express's error handler: the plain-text
`500` seen here, whatever follows the word `Bearer`. So this is the product's token
validation failing on this deployment. Whether the deployment is meant to accept
tokens, and what a valid one gets, is unknown: the API key is not a token, and
no token issuer for xcore is known. If it is meant to, this entry is `breaking`,
not `cosmetic`.

**Consequence:** harmless once known — send the key as `x-api-key`, and no
`Authorization` header. But a client configured with a bearer token, the usual
way to attach a credential to every request, gets only `500`s, reads included,
and nothing tells it why (`D-64`). It is what made the 2026-11-09 runs conclude
that no authenticated request could succeed, a conclusion withdrawn on
2026-11-11. Another scheme, `Authorization: Token …`, is refused properly with
`401` (control `API-AUTH-02`), so the `500` is specific to bearer. **Fix:**
refuse a bearer token that cannot be validated with `401` and a challenge, or
ignore it on a public read, on every route. The cause is bearer handling that
throws, with an exception that reaches Express's error handler.

Probe `D-62` sends only the deliberately invalid token, so `make api-probe`
reproduces it without one; the valid key sent as a bearer token is
`OBS-AUTH-01`, and the writes with a malformed or wrong bearer token
`OBS-AUTH-02`, in `probes.yaml`, sent only by `make api-probe-writes`.

### D-34 — `431` instead of `414` for an over-long URI · cosmetic
Zero-byte body, no `Content-Type`. Node's header-size limit rather than an
application check. Measured 2026-10-19: a 7 914-character URL succeeds and a
7 954-character one fails, three times each; the boundary moves by a few bytes
from one request to the next because the limit applies to the whole header block,
to which the Cloudflare edge adds headers. That is consistent with an 8 KiB
`--max-http-header-size` (Node's default is 16 KiB). Earlier revisions bracketed
it between 4 000 and 16 000.

### D-56 — `/structure` refuses most SDMX 3.0 artefact types as "not an artefact name" · breaking
**SDMX 3.0:** the artefact type is one of 34 values (`sdmx-rest` v2.0.0
`doc/structures.md`), among them `dataconstraint` — not the SDMX 2.1
`contentconstraint`. "All SDMX web services should implement all the standard
interfaces, even if their only function is to return [`501`]" (`doc/status.md`).
**Observed** (2026-11-27, all 34 swept with `detail=allstubs`):
```
GET /structure/dataconstraint     -> 404 {"message":"Not Found"}       (a 400 "not an artefact name" on 2026-10-19)
GET /structure/dataconstraint/TN1/CC_A_TN1_MILLED_RICE_1_0_DSET_6a5faf79562e8984711d9d52/1.0 -> 404
GET /structure/contentconstraint  -> 200 data.contentConstraints[]     (the 2.1 name works; 11 constraints)
GET /structure/hierarchy          -> 404
GET /structure/rulesetscheme      -> 501 Structure query for resource "rulesetscheme" not yet implemented!
```
Eight types are served: `datastructure`, `metadatastructure`, `categoryscheme`,
`conceptscheme`, `codelist`, `agencyscheme`, `dataflow`, `categorisation`.
Twenty get the `400`: `valuelist`, `dataconsumerscheme`, `metadataproviderscheme`,
`organisationunitscheme`, `metadataflow`, `reportingtaxonomy`,
`metadataprovisionagreement`, `structuremap`, `representationmap`,
`conceptschememap`, `categoryschememap`, `organisationschememap`,
`reportingtaxonomymap`, `process`, `metadataconstraint`, `transformationscheme`,
`userdefinedoperatorscheme`, `customtypescheme`, `namepersonalisationscheme`,
`vtlmappingscheme`. Five get `404` (`hierarchy`, `hierarchyassociation`,
`dataproviderscheme`, `provisionagreement`, `dataconstraint`), one `501`. Three
different answers to "unsupported", and the 3.0 name for the service's own
constraints still returns none of them: it is now recognised, but answers as if
there were none, which a client cannot tell from an empty registry.

Corrected 2026-11-27: until then this entry counted nineteen `400`s and four
`404`s — 32 of the 34 — because the 2026-10-19 sweep never sent
`metadataproviderscheme` and `reportingtaxonomymap`; both get the `400`. `dataconstraint` moved from the `400`s to the `404`s
between 2026-10-19 and 2026-11-27, most likely in the redeployment of 2026-11-26.

The 34 are the list in `doc/structures.md`. The v2.0.0 OpenAPI enum differs from
it — 32 types and `*`, with `structureset` and without `reportingtaxonomy`,
`metadataprovisionagreement` and `metadataproviderscheme` — and lists the
document's 34 only from v2.1.0. So three of the twenty are documented at v2.0.0
but absent from its normative enum. (`structureset` gets the `400` too.)

### D-35 — sporadic empty responses · cosmetic
One probe request returned 0 bytes with no status line; the identical retry
succeeded. Clients should retry once on an empty or short read.

---

## E. Media types and HTTP

### D-55 — the gateway WAF blocks some valid SDMX wildcard queries with an HTML `403` · breaking
**SDMX 3.0:** `*` is the wildcard for every path parameter and for each key part;
`/availability/{context}/{agencyID}/{resourceID}/{version}/{key}/{componentId}`
is a standard shape.
**Observed** (2026-10-19, deterministic): the Cloudflare edge in front of the
service answers some such URLs itself, with `403`, `Content-Type: text/html` and a
25 KB page titled "Request Blocked by WAF".
```
GET /data/dataflow/*/*/*?limit=1                         -> 403 (WAF)
GET /availability/dataflow/*/*/*                         -> 403 (WAF)
GET /availability/dataflow/TN1/MILLED_RICE/1.0/*.*.*/REF_AREA   -> 403 (WAF)  — any componentId
GET /availability/dataflow/TN1/MILLED_RICE/1.0/*/REF_AREA       -> 200        — equivalent, passes
GET /structure/dataflow/*/*/*                            -> 200
GET /availability/dataflow/WB.DEC/DF_WDI_LABOR/1.0/*.*.*.*.*.*.*.*.*.*/INDICATOR -> 200
```
The third line was the `availability-by-component` request that
`tests/test_openapi_contract.py::LIVE_CASES` used as a known-good example. Since
2026-11-20 the suite uses the equivalent key `*` there, and checks the block
separately (`TestDocumentedDeviations`), as it still held that day
(`a5d59bb7befcd28d-FRA`; `*` instead: `a5d59bb81807d28d-FRA`). The pattern is not obvious — a managed
SQL-injection rule reacting to `*` and `/` sequences is the likely cause — and it
is outside the Node application: the body is Cloudflare's, and `Server:
cloudflare` and `CF-RAY` identify the edge. The fix is a WAF exemption for the
SDMX path grammar.

### D-63 — the gateway WAF blocks `PUT`, `PATCH` and `DELETE` under `/structure` with an HTML `403` · breaking
**SDMX 3.0:** SDMX-REST v2.0.0 replaces an artefact with `PUT` and deletes one
with `DELETE`, both on `/structure/{artefactType}/{agencyID}/{resourceID}/{version}`
([`doc/maintenance.md`](https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md)).
Refusing a write without credentials is the service's job, with `401`
([RFC 9110 §15.5.2](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2)).
**Observed** (2026-11-09, every request): the Cloudflare edge answers every
`PUT`, `PATCH` and `DELETE` sent to a sandbox codelist itself, with `403`,
`Content-Type: text/html` and the same 25 KB page titled "Request Blocked by
WAF" as `D-55`. For `DELETE`, the credentials make no difference.
```
DELETE /structure/codelist/PYXCORE_TEST/PROBE_AUTH_ABSENT/1.0.0-draft
  no Authorization                                 -> 403 (WAF)  a57b7db2ecb8dcc2-FRA, a57c09fe0c9f73eb-IAD
  Authorization: Bearer   (no token)               -> 403 (WAF)  a57b7dc62a078ed3-FRA
  Authorization: Token pyxcore-probe-not-a-bearer  -> 403 (WAF)  a57b7dcacab43826-FRA
  Authorization: Bearer pyxcore-probe-invalid-0000000000000000
                                                   -> 403 (WAF)  a57b7dcf9f1d39eb-FRA
  Authorization: Bearer <valid token>              -> 403 (WAF)  a57b7dbcfda5d2db-FRA
PUT    same path, anonymous, id-less codelist      -> 403 (WAF)  a57c09f13fd0d6f7-IAD
PATCH  same path, anonymous, id-less codelist      -> 403 (WAF)  a57c09f788ab2d09-IAD
POST   /structure, anonymous, same body            -> 401 from the service (D-64)

2026-11-11, with the API key as x-api-key (the service's scheme):
PUT    same path, id-less codelist                 -> 403 (WAF)  a58eb2261a874f00-LHR
DELETE same path                                   -> 403 (WAF)  a58eb22afc666419-LHR
```
Every one of these responses is `403` with `Content-Type: text/html;
charset=UTF-8` and `Server: cloudflare`, and none carries `X-Powered-By` or
`ETag`: the Node application never sees the request. The page is titled
"Request Blocked by WAF" and says "Your request was automatically blocked
because it matched a pattern we use to protect against security threats." It
is not reproduced here, because it embeds the requester's IP address. The run-1
teardown, `DELETE …/PYXCORE_TEST/PROBE_CL_AUTH/1.0.0-draft` with the valid
token, was blocked the same way (`a57b7dc19da0dcb2-FRA`); nothing had been
created to delete.

`PATCH` is not SDMX-REST v2.0.0 surface — `OPTIONS` advertises it only as the
Express `cors` default (`D-45`) — so it is recorded here and not described in
`openapi.yaml`. `PUT` and `DELETE` are, as `replaceStructure` and
`deleteStructure`, with this `403` as their only observed response. With the
key, a `POST` now creates (`D-65` aside), so an artefact can be put into the
sandbox but not taken out again until this is fixed.

**Impact:** only `POST` reaches the service. No artefact can be replaced or
deleted through this host, so structure maintenance cannot be tested beyond
`POST`, and a client cannot clean up after itself. The body is not an SDMX
error. **Fix:** for the infrastructure team, as for `D-55`, the related gateway
entry: exempt `PUT` and `DELETE` under `/disseminate/sdmx/structure/` from the
managed WAF rule (the `CF-RAY` ids identify the events), and let the service
authenticate them.

### D-64 — the `401` for an unauthenticated write carries no `WWW-Authenticate` challenge · cosmetic
**HTTP:** "The server generating a 401 response MUST send a WWW-Authenticate
header field containing at least one challenge applicable to the target
resource" ([RFC 9110 §15.5.2](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2)).
No scheme is registered for API keys, so the challenge names the service's own,
e.g. `ApiKey`.
**Observed** (2026-11-09):
```
POST /structure
Content-Type: application/vnd.sdmx.structure+json; version=2.0.0
(no Authorization)

401  Content-Type: application/json; charset=utf-8     (no WWW-Authenticate)
{"message":"Unauthorized"}
```
`a57b7db7cfaed25e-FRA` (run 1, with a valid codelist as the body) and
`a57c09e3efcf2084-IAD` (run 2, with the id-less codelist): the body makes no
difference. Credentials in another scheme, `Authorization: Token
pyxcore-probe-not-a-bearer`, get the byte-identical response
(`a57c0a0b3b8e057a-IAD`) — the right status for an unsupported scheme, with the
same missing challenge, and so does a wrong API key in `x-api-key`
(2026-11-11, `a58eb2306f97cdae-LHR`). The `401` carries `X-Powered-By: Express`:
it comes from the application. Captured verbatim in
[`examples/publish/write-unauthorized-response.json`](./examples/publish/write-unauthorized-response.json).

**Impact:** harmless once the scheme is known — it is an `x-api-key` header,
and `openapi.yaml` says so — but nothing in the service does: the `401` names no
scheme, no document describes it, and a bearer token, what a generic client tries
first, crashes the request (`D-62`). It took until 2026-11-11 to find. **Fix:**
send a challenge with every `401`, e.g.
`WWW-Authenticate: ApiKey realm="xcore", header="x-api-key"`, and document the
scheme.

### D-65 — a structure submission is read only when labelled `application/json`; under its SDMX media type the body is ignored · breaking
**SDMX 3.0:** a client submitting structures "MUST set the `Content-type`
header according to the format of the submitted Artefact(s)"
([`doc/maintenance.md`](https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md)),
and SDMX-JSON 2.0.0 is `application/vnd.sdmx.structure+json;version=2.0.0`. A
body in a format the server does not read is refused with `415 Unsupported
Media Type` ([RFC 9110 §15.5.16](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.16)).
**Observed** (2026-11-11, the writes run with the API key as `x-api-key`): the
same id-less codelist, which cannot be stored, sent to `POST /structure` under
three labels.
```
Content-Type: application/vnd.sdmx.structure+json; version=2.0.0
  -> 400 {"message":"Wrong empty message"}   a58eb2150df0555f-LHR
Content-Type: application/json
  -> 400 {"message":"id cannot be null"}     a58eb21aab9eaebb-LHR
Content-Type: application/vnd.sdmx.structure+xml; version=3.0.0   (the SDMX-ML 3.0 twin)
  -> 400 {"message":"Wrong empty message"}   a58eb220cc52ecf8-LHR
```
Only the `application/json` body was read: the error names the missing `id`.
Under either SDMX media type the service answers as if no body had been sent.
Earlier that day a valid SDMX-JSON 2.0.0 codelist (WF-4's create in
`workflows.yaml`), labelled with the SDMX-JSON type, got the same
"Wrong empty message". All three responses carry `X-Powered-By: Express`, whose
JSON parser reads only `application/json` unless configured otherwise — the
likely cause.

**Impact:** an SDMX client that labels its submission correctly fails, with an
error that blames the message rather than the label; to be read, SDMX-JSON must
be sent as `application/json`. Whether SDMX-ML is read under any label is
unknown. **Fix:** read the SDMX media types (for Express,
`express.json({type: ['application/json', 'application/*+json']})`), and answer
a format the service does not read with `415`.

### D-66 — a structure submission is answered with the service's own JSON summary, not a `SubmitStructureResponse` · cosmetic
**SDMX 3.0:** the server "MUST return a `SubmitStructureResponse` message with
the result of the action(s), according to the `Accept` header, or the default,
if the `Accept` type is not supported (currently available only in SDMX-ML
format)", in every case: success, partial success and failure
([`doc/maintenance.md`](https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md),
"Response" and ANNEX II). That message is part of the SDMX-ML
`RegistryInterface`. (v2.0.0 names no media type for it:
`application/vnd.sdmx.registry+xml;version=3.0.0` first appears at v2.2.0, for
registration queries.)
**Observed** (2026-11-19, the client's live write tests, `py_xcore`'s
`XcoreClient.submit_structures`, no `Accept` header): every successful
submission is answered with a JSON object that lists each artefact under the
name of its structure array.
```
POST /structure     (x-api-key, Content-Type: application/json, four artefacts)

201  Content-Type: application/json; charset=utf-8
{"codelists":[{"id":"CL_WF_AREA","agencyID":"PYXCORE_TEST","version":"1.0.0-draft","action":"Replace","code":201}],
 "conceptSchemes":[{"id":"CS_WF",…,"action":"Replace","code":201}],
 "dataflows":[{"id":"DF_WF",…,"action":"Replace","code":201}],
 "dataStructures":[{"id":"DSD_WF",…,"action":"Replace","code":201}]}
```
`a5d1007dfffb360b-FRA`; the same shape for a single codelist
(`a5d0dd1d29a7fc94-FRA`, and 13 more that day). An artefact the service did not
hold is reported `"action":"Append"`, one it held `"action":"Replace"`, both
with `code: 201` (`D-67`). Captured verbatim in
[`examples/publish/workflow-dataset-structures-response.json`](./examples/publish/workflow-dataset-structures-response.json),
[`examples/publish/workflow-codelist-create-response.json`](./examples/publish/workflow-codelist-create-response.json)
and
[`examples/publish/workflow-codelist-resubmit-response.json`](./examples/publish/workflow-codelist-resubmit-response.json).
It carries what a `SubmissionResult` does — the artefact, the action and a
per-artefact code — but in no SDMX format, and without a status
(`Success`/`Failure`/`Warning`) or a message text.

**Impact:** harmless to a client that checks the status code, as `py_xcore`
does; a client that reads the per-artefact results, which a `207` would need,
must parse this format for this service alone. **Fix:** return a
`SubmitStructureResponse`, in SDMX-ML by default; while that is pending, document
this format.

### D-67 — a submission that replaces an artefact is answered `201 Created`, and reports the replacement as code `201` · cosmetic
**SDMX 3.0:** a submission may replace an artefact the service holds — "`POST`
may also be used in case more than one resources need to be updated" — and the
server "MUST respond with `200` in case of successful update"; `201` is for a
creation ([`doc/maintenance.md`](https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md),
"Replace full Artefacts" and its response-code matrix).
**Observed** (2026-11-19): the service does replace on a second `POST`, as the
standard allows, and replaces in full — but answers it as a creation.
```
POST /structure   WF_CODELIST codes A, B                     201  a5d0dd1d29a7fc94-FRA
POST /structure   the same, one second later                 201  a5d0dd257c17e8ae-FRA
   body: {"codelists":[{"id":"WF_CODELIST",…,"action":"Replace","code":201}]}

POST /structure   WF_CODELIST codes A (renamed), B, C        201  a5d13b4ecb72d2e7-FRA
POST /structure   WF_CODELIST codes A, B                     201  a5d13b520e49d2e7-FRA
GET  /structure/codelist/PYXCORE_TEST/WF_CODELIST/1.0.0-draft  -> codes A, B: C is gone

after WF_CODELIST was deleted by hand (19:13 UTC):
POST /structure   WF_CODELIST codes A, B                     201  a5d1880d1a2e65c9-FRA
   body: {"codelists":[{"id":"WF_CODELIST",…,"action":"Append","code":201}]}
POST /structure   the same, a second later                   201  a5d18812ad96f89e-FRA
   body: {"codelists":[{"id":"WF_CODELIST",…,"action":"Replace","code":201}]}
```
The four structures of WF-5, stored since 2026-11-12, were answered the same way
when submitted again (`a5d1007dfffb360b-FRA`, D-66). The body's own `action`
tells the two apart, `Append` for a creation and `Replace` for a replacement,
while the status and the per-artefact `code` say `201` for both.

**Impact:** a client cannot tell a creation from a replacement by the status,
only by reading `action` in the body (D-66). `py_xcore` relies on the
replacement itself: its `XcoreClient.replace_structure` sends a `POST`, because
`PUT` is blocked (`D-63`). **Fix:** answer a replacement with `200`, and give
each artefact's `code` the same rule.

### D-25 — `/data` never returns an SDMX media type · breaking
**SDMX 3.0:** `application/vnd.sdmx.data+json;version=2.0.0`.
**Observed:** always bare `application/json`, even when that exact type is
requested. `/structure` *does* set the SDMX type. The difference is architectural,
not negotiated: `/structure` buffers a complete body (`Content-Length`, `ETag`)
and sets the type explicitly, while `/data` streams (`Transfer-Encoding: chunked`,
no `ETag`) and lets Express stamp the default.

**Content-Type is a property of the handler, not of the request.**

### D-26 — the wildcard `/structure/*/*/*/*` loses the SDMX media type · cosmetic
Single-type queries return
`application/vnd.sdmx.structure+json;version=2.0.0`; the wildcard query returns
bare `application/json`. A client dispatching on media type mishandles precisely
the query that returns everything.

### D-27 — `/availability` never returns an SDMX media type · cosmetic
Always bare `application/json`.

### D-47 — the SDMX-JSON 1.0 payload shape is served unlabelled · breaking
Serving the 1.0 shape for `Accept: application/vnd.sdmx.data+json;version=1.0.0` is
*correct* negotiation — it is a registered format. The deviation is that the switch
is **unlabelled**: the response `data` object switches from `structures` (an array, SDMX-JSON 2.x) to
`structure` (a single object, SDMX-JSON 1.0) — **with no change to any response
header.** Both are labelled `application/json`. A client must sniff
`data.structures` vs `data.structure` to know what it received.

This is the only Accept value besides `application/vnd.sdmx.data+csv` (with or
without `;version=2.0.0`) that changes anything, out of 22 probed. Generic
`text/csv` does **not** work; the SDMX media type is required.

The vendor's documentation puts the two payload versions on two APIs: "The V2
API returns SDMX-JSON 1.0; the V3 API returns the 2.x data message schema." That
the v3 API also serves the 1.0 shape on request is not in it. This project uses
the v3 API and the 2.0.0 message only; do not ask for 1.0.

### D-46 — no `Vary: Accept` on any response · cosmetic
Since `Accept` genuinely changes the `/data` response (`D-47`), its absence is a
real shared-cache correctness bug — a cache may serve CSV to a JSON client. The
only `Vary` values emitted are `Accept-Encoding` and
`Access-Control-Request-Headers`.

### D-44 — `HEAD` is broken three ways · cosmetic
```
HEAD /data/dataflow/TN1/MILLED_RICE/1.0   -> 200 with NO entity headers at all
HEAD /structure/dataflow/TN1/MILLED_RICE/1.0 -> 400   (GET is 200)
HEAD /data/dataflow/TN1/NOPE/1.0          -> 200   (GET is 404)
```
**Never use `HEAD` as an existence check against this service.**

### D-45 — `OPTIONS` returns no `Allow` header · cosmetic
`204`, empty body. The only method list is the Express `cors` default
`GET,HEAD,PUT,PATCH,POST,DELETE` — which advertises writes on a read-only service
and contradicts the fact that even `HEAD` fails.

### D-37 — conditional caching is impossible · cosmetic
`/structure` emits an `ETag`, but 11 semantically identical requests produced 11
**unique** ETags, because Express hashes a body containing a fresh `meta.id` UUID
and a millisecond-precision `meta.prepared`. `If-None-Match` therefore never
matches. `/data` emits no `ETag`. No `Cache-Control`, `Last-Modified` or `Link`
anywhere.

gzip, by contrast, works correctly end to end (`Content-Encoding: gzip`,
`Vary: Accept-Encoding`, ~80 % saving) — the one HTTP feature that is right.

### D-36 — `meta.contentLanguages` echoes `Accept-Language`, not the payload's languages · cosmetic
`meta.contentLanguages` echoes whatever was requested — including a nonexistent
`zz` — while the payload stays English (`names={"en": "Milled rice"}` in every
case).

The normative hook is not a missing `406`: SDMX-REST v2.0.0 has no such rule (a
`406` for an unavailable language appears from v2.1.0, in the non-normative
extension, and for its `lang` parameter). It is the field's own definition:
SDMX-JSON 2.0.0 defines
`meta.contentLanguages` as the languages **used anywhere in the message** (data
schema `:61`). Echoing a language the payload does not contain — `zz` included —
contradicts the definition outright.
**Read the keys of a `names` object; never trust `meta.contentLanguages`.**

This entry is about that field only. An earlier title called `Accept-Language`
itself "cosmetic", which the evidence does not show. Name selection cannot be
tested on QA, whose 24 901 code names and every artefact name are English only.
The vendor documents selection by `Accept-Language`, then a `locales` or `locale`
query parameter, then the member's default language. On QA, `locale=fr` and
`locales=fr` change nothing observable, not even `meta.contentLanguages`.

**`Accept-Language` does change SDMX-CSV** (2026-11-27), as the vendor documents:
when the first language is French, German, Spanish or Italian, the delimiter is
`;` and the decimal separator `,`.
```
GET /data/dataflow/TN1/MILLED_RICE/1.0?format=csv
  (no Accept-Language)                 -> STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,…
  Accept-Language: fr | de | es | it    -> STRUCTURE;STRUCTURE_ID;ACTION;REF_AREA;…
  Accept-Language: fr-FR,fr;q=0.9,en;q=0.8 -> ;
  Accept-Language: en | en-US | pt | zz -> ,
  Accept-Language: en-US,en;q=0.9,fr;q=0.8 -> ,

GET /data/dataflow/WB.DEC/DF_WDI_LABOR/1.0?format=csv&limit=1
  (no Accept-Language) | en            -> …,"A","2000",12.23906434
  Accept-Language: fr-FR,fr;q=0.9      -> …;"A";"2000";12,23906434
```
Numbers are localised with the delimiter: the decimal separator becomes `,`,
unquoted. (MILLED_RICE holds integers, which is why the first pass on
2026-11-27 recorded only the delimiter.) The same holds through
`Accept: application/vnd.sdmx.data+csv;version=2.0.0`.
That is conformant, not a deviation — see [What is *not* a
deviation](#what-is-not-a-deviation) — but a client that parses SDMX-CSV with a
fixed `,` gets one column per row behind a European `Accept-Language`, and one
that only switches the delimiter reads `12,23906434` as text. No
`Content-Language` header is sent, which SDMX-CSV 2.0.0 recommends.

### D-48 — no service root or discovery document; the root leaks a JS `undefined` · cosmetic
```
GET /      -> 400 {"message":"resource \"undefined\" is not an artefact name"}
```
There is no way to discover the service's capabilities from the service itself.
That is the reason this document exists.

---

## F. Payload

With **one exception** (`D-49`), every captured payload validates with zero
errors against the normative SDMX-JSON 2.0.0 schemas ([`schemas/`](./schemas/)).
A second violation, `D-52`, needs `updatedAfter` to trigger and is not among the
captures.
The other entries in this section are therefore not schema violations. They
matter because the 2.0.0 schemas leave objects **open** (no
`unevaluatedProperties`, and only 8/2 `additionalProperties` occurrences across
the two documents) — so undefined keys are *tolerated*, not *sanctioned*.
SDMX-JSON 2.1 closes those objects, and every entry here becomes a hard
validation error the moment the service moves to SDMX 3.1.

### D-49 — an empty availability result emits a schema-invalid message · breaking
**The only outright schema violation on this service.** When an availability
query matches nothing, each coded dimension is reported with an empty `values`
array — but SDMX-JSON 2.0.0 requires at least one entry:

```
/definitions/CubeRegionKeyType/properties/values
  {"type": "array", "minItems": 1, "items": {...}}
```
```
GET /availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A
200  {"id": "REF_AREA", "values": []}
     {"id": "UNIT_MEASURE", "values": []}
     {"id": "FREQ", "values": []}

jsonschema: data/dataConstraints/0/cubeRegions/0/keyValues/1/values: [] should be non-empty
            data/dataConstraints/0/cubeRegions/0/keyValues/2/values: [] should be non-empty
            data/dataConstraints/0/cubeRegions/0/keyValues/3/values: [] should be non-empty
```

A strict SDMX client that validates responses will reject the empty result
outright. The correct encoding is to omit the `keyValues` entry, or to omit the
cube region, rather than to emit an empty array.

The same response also pins `TIME_PERIOD.timeRange` to the 1970 epoch — see
`D-41`. Both are symptoms of the empty case being constructed by zeroing a
populated template instead of being handled on its own path.

### D-60 — availability constraint ids for the WB.DEC dataflows are not valid SDMX ids · breaking
**SDMX-JSON 2.0.0:** artefact ids are `IDType`, `^[A-Za-z0-9_@$-]+$`.
**Observed** (2026-10-19; LABOR's re-probed 2026-11-27):
```
GET /availability/dataflow/WB.DEC/DF_WDI_LABOR/1.0       -> data.dataConstraints[0].id = "WB.DEC_DF_WDI_LABOR(1.0)_CONSTRAINTS"
                                                            ("TEST - DF_WDI_CONSTRAINTS" until 2026-11)
GET /availability/dataflow/WB.DEC/DF_WDI_POPULATION/1.0  -> data.dataConstraints[0].id = "WDI POPULATION TEST_CONSTRAINTS"
jsonschema: $.data.dataConstraints[0].id does not match '^[A-Za-z0-9_@$-]+$'
```
POPULATION's id looks built from the internal dataset's free-text `name`
(`"WDI POPULATION TEST"`, see `D-38`). LABOR's is now built from the dataflow's
reference instead, but keeps its `.` and parentheses, which `IDType` does not
allow either. MILLED_RICE's validates. A validating client rejects the whole
availability answer for these two flows.

### D-61 — an empty `updatedAfter` result is a schema-invalid data message · breaking
**SDMX-JSON 2.0.0:** `structures[].dataSets` lists the data sets using that
structure, with `minItems: 1`.
**Observed:**
```
GET /data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z
200  "dataSets": [], "structures": [{ ..., "dataSets": [] }]
jsonschema: $.data.structures[0].dataSets: [] should be non-empty
```
An empty *key* result (`/BOGUSCODE.TONES.A`) keeps one empty data set and
validates; only the `updatedAfter` path builds the message without one. A
validating client therefore rejects the "nothing changed" answer to every
incremental poll. (`204` would be the SDMX answer — `D-19`.)

### D-24 — observation-key indices are unstable across queries · data-loss
Observation keys such as `"0:0:0:0"` are indices into
`data.structures[].dimensions[].values[]`. That ordering is deterministic for a
fixed URL but **changes when the query changes**:

| Query | `REF_AREA` values[0:5] | `TIME_PERIOD` |
|---|---|---|
| *(no params)* | `ASIKHM, ASIKHM001, ASIKHM002, ASIKHM003, ASIKHM004` | `2017, 2014, 2015, 2016` |
| `?limit=5` | `ASIKHM005, ASIKHM010, ASIKHM011, ASIKHM016, ASIKHM021` | `2014` only |

So `"0:0:0:0"` is `ASIKHM`/2017 in one response and `ASIKHM005`/2014 in the
other. (Until 2026-09 `?limit=100` had a third order, starting `ASIKHM005`; it now
matches the unpaged response.) Decoded against their own `structures`, the
responses agree on every shared observation — the invariant `API-INTEG-02`
checks exactly that. Combined with
`limit` pruning the value lists to the page (`D-14`), **two pages cannot be merged
by index**, and a code-to-index map must never be cached across requests.

Not a standards deviation — index encoding is how SDMX-JSON works — but the
instability is under-specified and is the most likely source of silent corruption
in a naive client. Always decode against the `structures` block of the same
response.

### D-38 — internal database identity is exposed · cosmetic
`dataSets[].dataset` and `structures[].dataset` carry the backing store's primary
key and an internal note:
```json
{"_id": "6a5faf79562e8984711d9d52", "name": "...", "description": "JUST TO LOAD..."}
```
Constraint ids embed it verbatim
(`CC_A_TN1_MILLED_RICE_1_0_DSET_6a5faf79562e8984711d9d52`). Two such constraints
exist for one dataflow, which reveals that a dataflow may be backed by more than
one physical dataset and that `/data` silently picks one.

Undefined at every SDMX-JSON version. An information-disclosure concern
independent of the standard.

### D-32 — schema self-description is wrong on every response · cosmetic
| Endpoint | `$schema` | `meta.schema` |
|---|---|---|
| `/data` | `json.sdmx.org/2.1/…data-schema.json` | `raw.githubusercontent.com/…/`**`master`**`/data-message/tools/schemas/2.0.0/…` |
| `/structure` | `json.sdmx.org/2.1/…structure-schema.json` | identical to `$schema` |
| `/availability`, `/metadata` alias | *(absent)* | `raw.githubusercontent.com/…/`**`sdmx3.0.0`**`/data-message/…` — a **data** schema for a **constraint** body |

Three distinct values, not one. Two independent defects:

- **`/data` declares two different versions in one document** — `$schema` says 2.1,
  `meta.schema` says 2.0.0. `/structure` does not: its two URLs agree.
- **Both `raw.githubusercontent.com` URLs are dead** — `master` and `sdmx3.0.0`
  alike return `404` (checked 2026-08-26). The `/data` value is a faithful echo of
  the normative 2.0.0 schema's own declared `id`; upstream moved the file, so this
  half is inherited rather than invented.

No schema declaration on this API is usable. Version-detect structurally instead
(`data.structures` array ⇒ 2.x; `data.structure` object ⇒ 1.0 — see `D-47`).

### D-40 — `contentConstraints` on `/structure` vs `dataConstraints` on `/availability` · cosmetic
The same artefact type is returned under two different array names by two
endpoints of the same service. `dataConstraints` is the name defined in the
normative 2.0.0 structure schema; `contentConstraints` is the SDMX-JSON 1.0
spelling and appears nowhere in it. A client must handle both.

### D-39 — `isFinal` is not defined by SDMX-JSON 2.0.0 · cosmetic
Emitted on every maintainable artefact. Absent from the 2.0.0 schema (confirmed by
search) and from 2.1. Tolerated only by the open-object rule.

### D-41 — constraint timestamps are naive and of inconsistent precision · cosmetic
`cubeRegions[].keyValues[].timeRange` periods carry no timezone, and precision
varies between artefacts on the same service:
`"2014-01-01T00:00:00.000"` on two constraints, `"2014-01-01T00:00:00"` on a
third. Not RFC 3339 instants; normalise before parsing.

Related: an **empty** availability result pins the range to the 1970 epoch
(`1970-01-01T00:00:00.000` … `1970-01-01T00:00:00.999`) with `obs_count "0"`.
That is a sentinel — never display it as a real date range.

### D-42 — `cubeRegions[]` carries a non-normative `isIncluded` alongside `include` · cosmetic
**Read `include`, and fall back to `isIncluded` only when it is absent.**

`include` is the normative key: SDMX-JSON 2.0.0 defines it on `CubeRegionType`
(the `cubeRegions[]` item, with `"default": true`) and on `CubeRegionKeyType`
(the `keyValues[]` item). `isIncluded` is defined at exactly one place in the
whole schema — `DataKeySetType` — which is a different type. 2.1 is identical.

Three consequences, in order of how much they cost:

1. `isIncluded` is the key SDMX-JSON **2.1 will reject**, because 2.1 closes these
   objects with `unevaluatedProperties: false`. A client keyed on it breaks on the
   service's next upgrade.
2. Only `include` carries `"default": true`. A client reading `isIncluded` also
   loses the defaulting rule and has to invent one.
3. The two are **not** always emitted together. Of the three constraints in
   `examples/structure-references-all.json`, the third carries `isIncluded`
   alone — so a client keyed on `include` still needs the fallback.

Earlier revisions of this register advised reading `isIncluded`. That was wrong;
`openapi.yaml` carried the same inversion in its `x-sdmx-vendor-extension` marker.
Both are corrected.

### D-43 — `dataConstraints[].agencyID` is hardcoded to `"SDMX"` · cosmetic
Not the owning agency of the dataflow (`TN1`). Also `name`
(`"Autogenerated data constraints"`) differs from `names.en`
(`"Autogenerated content constraint"`) on the same object.

Also note `annotations[].title` carries the observation count **as a string**
(`"97"`, not `97`).

### D-52 — `updatedAfter` switches the dataset action to `Merge`, which SDMX 3.0 does not define · breaking
**SDMX 3.0:** `dataSets[].action` is an `enum` of exactly `Information`,
`Append`, `Replace`, `Delete` (data schema `:768-776`). `Merge` arrives with
SDMX 3.1 / SDMX-JSON 2.1, where it supersedes `Information`; the SDMX-CSV
`ACTION` column follows the same history (`I`, `A`, `R`, `D` at 2.0, `M` added
at 2.1).
**Observed:** the action of the *same* dataset depends on whether the query
carried `updatedAfter`, in both renderings:
```
GET .../1.0?limit=1                                        -> "action": "Information"
GET .../1.0?updatedAfter=2020-01-01T00:00:00Z&limit=1      -> "action": "Merge"
GET .../1.0?format=csv                                     -> ACTION column: I
GET .../1.0?format=csv&updatedAfter=2020-01-01T00:00:00Z   -> ACTION column: M
```
The second outright schema violation on this service, after `D-49`: a client that
validates the 2.0.0 data message rejects every incremental query. Readers that
tolerate it disagree on the meaning — pysdmx accepts `M` only in 2.1 files and
maps it to `Append`, which is not what `Merge` (an upsert) means. Treat the action
of an `updatedAfter` response as informational.

### D-53 — `SOURCE` is declared a dataflow-level attribute but varies per observation · breaking
**SDMX 3.0:** an attribute's `attributeRelationship` fixes where its value
attaches. The DSD declares `SOURCE` with `"attributeRelationship": {"dataflow": {}}`
(`examples/structure-datastructure.json`) — one value for the whole dataflow.
**Observed:** the data carries one value per year, four distinct values across
the 97 observations:
```
cut -d, -f9 examples/data.csv | sort | uniq -c
     26 "MAFF_Agricultural Statistics_2017"
     26 "MAFF_Agricultural Statistics_2015"
     25 "MAFF_Agricultural Statistics_2014"
     20 "MAFF_Agricultural Statistics_2016"
```
The SDMX-JSON rendering presents the same attribute under
`attributes.observation` (`examples/data-flat.json`), the contradiction `D-11`
already records. A client that honours the DSD keeps one value and discards
three with no signal — pysdmx does exactly that when it attaches a structure to
a dataset (it takes the first distinct value). Either the DSD should attach
`SOURCE` at observation level, or the data should carry a single value.

### D-58 — data messages present every attribute at observation level · cosmetic
**SDMX-JSON 2.0.0:** a data message places attribute values at the level the DSD
attaches them — `dataSet`, `series`, `dimensionGroup` or `observation`.
**Observed** (2026-10-19), in flat and in series packaging alike:
```
GET /data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&dimensionAtObservation=TIME_PERIOD
structures[0].attributes = {dataSet: [], series: [], dimensionGroup: [],
                            observation: [UNIT_MULT, OBS_STATUS, DECIMALS, EST_METHOD]}
```
`EST_METHOD` is attached to the dataflow and `UNIT_MULT` to the dimensions `SEX`
and `UNIT_MEASURE`, yet both are repeated on each of the ~3.08 M observations.
On POPULATION the values do respect the declared relationships (one
`EST_METHOD`; one `UNIT_MULT` per `SEX × UNIT_MEASURE`), so nothing is lost here;
on MILLED_RICE the same mechanism carries `D-53`'s contradiction.

### D-59 — dimension `position` is 1-based on the WB.DEC DSDs, 0-based on TN1's · cosmetic
**SDMX-JSON 2.0.0:** `position` "explicitly specifies the position of the
dimension in the data structure, starting at 0. It is optional and if specified
must be consistent with the position of the dimension in the key descriptor."
**Observed:** `TN1:MILLED_RICE` numbers `REF_AREA` 0 … `TIME_PERIOD` 3; both
`WB.DEC` DSDs number their dimensions from **1** (`REF_AREA` 1 … `FREQ` 10 on
LABOR, 7 on POPULATION), and give their time dimension no position at all. A client that uses `position` as a key index builds wrong
keys for the WB.DEC flows; order dimensions by array order instead.

### D-69 — on the `/v3` prefix, the self link doubles the prefix and does not resolve · cosmetic
**HTTP:** a link with the relation `self` "conveys an identifier for the link's
context" ([RFC 8288](https://www.rfc-editor.org/rfc/rfc8288) and the IANA link
relations registry); here, the message's own URL. On the default prefix,
`meta.links[0]` (`rel: self`) echoes the request URL verbatim.
**Observed** (2026-11-27, anonymous reads, on the explicit v3 prefix):
```
GET /disseminate/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  meta.links[0] = {"rel": "self", "href":
    "https://idpms-qa.worldbank.org/disseminate/sdmx/disseminate/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0"}
GET that href -> 400 {"message":"resource \"disseminate\" is not an artefact name"}
```
`/data` does the same. The service prefixes its configured root to the whole
request path, so the prefix appears twice. Nothing else in the response differs
from the default prefix's but `meta.id` and `meta.prepared`.
**Consequence:** none for a client of the default prefix, which this project
uses. A client that follows `self` to re-request or page from the `/v3` prefix
gets a `400`. **Fix:** build the self link from the request URL, not from the
configured root plus the full path.

---

## What is *not* a deviation

Recorded so the register can be trusted. Each of these looks like a defect and is
not, against the SDMX 3.0 baseline.

| Not a deviation | Why |
|---|---|
| `isSequence` / `isMultiLingual` on a time-dimension format | **Tolerated, not defined.** Both keys exist in 2.0.0 *and* 2.1, on the same four text-format definitions — but never on `TimeTextFormatType`, which is where the service emits them. 2.0.0 accepts them only because it leaves objects open; 2.1 rejects them via `unevaluatedProperties: false`. |
| `type: "Dimension"` / `"TimeDimension"` on DSD components | **Tolerated, not defined.** A component `type` property exists in *neither* version. Same open-object mechanism. |
| `position` on `timeDimension` | **Tolerated, not defined.** `position` is defined on `DimensionType` at *both* versions and on `TimeDimensionType` at *neither*. Same mechanism. |
| `action: "Information"` on a dataSet | Legal in 2.0.0; deprecated in 2.1 in favour of `Merge`. (2.1 *retains* it in the enum — deprecation is stated in the SDMX-JSON 2.1 field guide, not by a schema keyword.) |
| The `/registration` family being unrouted | **`/registration` is not in SDMX-REST v2.0.0.** `doc/registration.md` does not exist at that tag, which declares 8 paths across 5 resources. The resource arrived at v2.1.0. Its `400` is still worth knowing (`D-20` covers the status-code shape), but it is not a missing v2.0.0 feature. |
| `asOf` returning `404` | **Right status, settled 2026-11-27.** `asOf` is not in the v2.0.0 baseline (SDMX-REST v2.2.0 adds it), and it works: an instant on or after a data set's publication returns the data, an earlier one has no data, and `404` is the standard's answer for no data. Only the body is wrong — the same as a missing dataflow's (`D-33`). |
| `limit`, `offset`, `sort`, `reportingYearStartDay` | Post-baseline standard surface, first appearing in SDMX-REST **v2.2.0** — zero occurrences across the whole v2.0.0 tag. Not "vendor extensions", and not SDMX 3.1 either: v2.2.0 is still an SDMX 3.0 release. Their defects are listed as extension defects (`D-14`, `D-23`). |
| `+` not acting as OR inside a key (was `D-07`) | At v2.0.0 the key is a `style: simple` array: `,` separates whole keys (it is not an OR inside one component, and `*`, not an empty position, is the wildcard), and `+` has **no key semantics at all** (it is the AND joiner *inside* `c[…]`, and OR only for `providerRef`). A literal non-match is correct. v2.0.0 states no key-encoding rule either way, so "must be sent unencoded" had no normative basis. |
| `all` rejected as an artefact type, and literal inside a key (was `D-10`) | Both responses are conformant. `all` is in no SDMX-REST v2.x `structureType` enum, so `400` is right (the standard's own prose does still use it, in the example `/structure/all/ECB?detail=allstubs`); in `/availability/…/1.0/all` the token lands in the `{key}` slot, where the grammar makes it a literal dimension value, so an empty match is right. A **legacy-client compatibility trap** — many SDMX 2.1 clients still emit `all` — but not a deviation. (That same empty response *is* non-conformant, for reasons already registered: `D-49` and `D-41`.) |
| `detail=referencestubs` (and the other `reference…` values) having no effect under `references=none` | **Correct SDMX semantics.** Those values act on *referenced* artefacts, and there are none. `allstubs` and `allcompletestubs`, which apply to every returned artefact with or without `references` (`doc/structures.md`), do so here (verified 2026-11-27: `/structure/codelist?detail=allstubs` is 8.6 KB against 7.85 MB in full, and `allcompletestubs` adds descriptions and annotations). |
| A comma in a key | **Conformant, verified 2026-11-27.** `,` unions whole keys, as SDMX-REST v2.0.0 defines it: on POPULATION, `ABW,AFG.*.F.*.*.*.*` returns 164 series — `ABW` (115) plus `AFG.*.F.*.*.*.*` (49) — where an OR inside `REF_AREA` would give 98. |
| SDMX-CSV separated by `;`, with `,` decimals | **Conformant** (2026-11-27). When `Accept-Language` puts `fr`, `de`, `es` or `it` first, SDMX-CSV uses `;` between fields and `,` in numbers (`12,23906434`). The SDMX-CSV 2.0.0 field guide recommends exactly that: messages "according to the locale of the user (e.g. as indicated in the http Accept-Language header)", the separator being "the character that follows the fixed first column header term *STRUCTURE*"; its Example 4 transforms "the field separator from comma (,) to semicolon (;), and the decimal separator from dot (.) to comma (,)". A trap for a client with a fixed `,` or a fixed decimal point, not a defect. (Only the missing `Content-Language` header falls short of a recommendation.) |
| `limit` and `X-Range` counting observations on a series request | **Allowed.** SDMX-REST v2.2.0 defines `limit` as "the maximum number of observations (or series keys)", so either count conforms. The vendor documents series counting; QA counts observations (`D-14`). |
| `Prefer: respond-async` ignored | **Allowed** (2026-11-27). The vendor documents an asynchronous export (`202`); QA answers synchronously with `200`. RFC 7240 lets a server ignore a preference, and SDMX defines none. |
| `400` for an unknown first path segment (was `D-20`) | **Withdrawn 2026-10-19.** `/nosuchresource/…` is a query that "doesn't comply with the SDMX REST API", which is exactly what `doc/status.md` assigns `400` to. The entry argued that v2.0.0 merges a `404` into all eight GET operations — but no operation matches an unknown resource, so that response never applies. The robustness problem at the service root is `D-48`; the mishandled *standard* artefact types are `D-56`. |
| `+` → `404` on every artefact (was part of `D-04`) | Every artefact on QA reports `isFinal: false`, so there is no "latest stable" version to return. |
| `mode=exact` / `mode=available` | Correctly implemented, with a properly enforced enum (re-verified 2026-10-19: `available` keeps all 26 `REF_AREA` codes selectable under `c[REF_AREA]=ASIKHM001`, `exact` narrows to one). |
| `c[...]` operators on coded dimensions, measures and attributes | All ten operators work and agree with client-side filtering (`API-INTEG-05`); only the time dimension is restricted (`D-13`). |
| `firstNObservations` / `lastNObservations` | Applied per series, and `lastNObservations=2` returns exactly the two latest periods of each of the 26 series (`API-INTEG-09`). |
| `detail` and `references` on `/structure` | Every `detail` value (including `referencepartial` and `raw`) and `references=ancestors` are accepted; invalid values get a well-formed `400`. |
| SDMX-CSV negotiation | The unversioned vendor type and the `labels=both|name` / `timeFormat` media-type parameters are honoured. SDMX-CSV 2.0.0 allows attribute columns to be omitted ("Attributes can but do not need to be included"), so LABOR's attribute-free CSV is conformant. |
| Paging, packaging and format parity | Pages reassemble the unpaged result exactly (MILLED_RICE and LABOR); flat and series packaging, and CSV and JSON, carry the same observations and values; availability `obs_count` matches `/data` (`API-INTEG-01`, `-03`, `-04`, `-07`). |
| `references` on `/structure` | Fully correct: `parentsandsiblings ⊃ parents`, `descendants ⊃ children`, `all = parentsandsiblings ∪ descendants`. |
| CORS | Correct end to end: `Access-Control-Allow-Origin: *`, and preflights are answered. |
| Writes without credentials | **Refused** (2026-11-09): an anonymous `POST /structure`, and one carrying credentials in another scheme (`Authorization: Token …`), get `401` whatever the body (`API-AUTH-02`). The service reads its API key from an `x-api-key` header (2026-11-11). The defects are around it: the `401` names no scheme (`D-64`), and any bearer header gets `500` instead (`D-62`). |
| A second `POST` of an artefact replacing it | **Conformant** (2026-11-19): SDMX-REST v2.0.0 lets `POST` replace as well as create. The replacement is complete: codes the new definition omits are removed. Only its status is wrong (`D-67`). |
| gzip | Correct on `/data`, `/availability` and the wildcard `/structure/*/*/*/*`. **Not** on single-type `/structure` responses (the ones labelled with the SDMX media type) since the Cloudflare edge appeared: with `Accept-Encoding: gzip` the body comes back uncompressed (brotli works). A performance problem, not a conformance one — the issue report lists it as `OBS-01`. |

The SDMX 3.0 `/data` parameter set is exactly
`{c}`, `{updatedAfter}`, `{firstNObservations}`, `{lastNObservations}`,
`{dimensionAtObservation}`, `{attributes}`, `{measures}`, `{includeHistory}` —
taken from the URL template in `sdmx-rest` v2.0.0 `doc/data.md`. Anything else on
`/data` is an extension, and is judged as one here.

---

## Unverified surface

**Structure maintenance verbs.** SDMX 3.0 defines `POST`, `PUT` and `DELETE` on
`/structure`. **Write paths have now been reached** (2026-11-09, slice 1 of the
write probes, inside the sandbox agency `PYXCORE_TEST`): an anonymous
`POST /structure` reaches the service and is refused with `401` (`D-64`), a
bearer token makes the service answer `500` (`D-62`), and `PUT`, `PATCH` and
`DELETE` never got past the gateway (`D-63`). On 2026-11-11 the user
established that the service reads its API key from an `x-api-key` header, and
a writes run with the key confirmed it: a submission is read only when labelled
`application/json` (`D-65`), and `PUT` and `DELETE` are still stopped by the
gateway (`D-63`). `openapi.yaml` documents `submitStructures`,
`replaceStructure` and `deleteStructure` with the responses observed.

**The first successful write** (2026-11-12, the user's run of WF-5 in
`workflows.yaml`): `POST /structure` with the key, labelled `application/json`,
carrying a codelist, a concept scheme, a DSD and a dataflow under
`PYXCORE_TEST`, all `1.0.0-draft`. All four were stored: an anonymous
`GET /structure/dataflow/PYXCORE_TEST/DF_WF/1.0.0-draft?references=all` returns
the dataflow, its DSD, codelist and concept scheme as sent. The status and body
of the response were not recorded. While `D-63` stands, nothing can delete
them.

**The first recorded responses** (2026-11-19, the client's live write tests):
a successful submission is answered `201` with the service's own JSON summary
(`D-66`); a second submission of the same artefact replaces it completely, and
is answered `201` as well (`D-67`); the body says `Append` for a creation and
`Replace` for a replacement; `PUT` and `DELETE` with the key still stop at the
gateway (`D-63`). The artefacts in the sandbox now are `WF_CODELIST`,
`CL_WF_AREA`, `CS_WF`, `DSD_WF` and `DF_WF`, all `1.0.0-draft`, and `DF_WF`
holds two observations, loaded by hand around 2026-11-15.

**Data is not loaded through this API** (2026-11-12; vendor reference added
2026-11-26). SDMX-REST v2.0.0 defines no data write, and the vendor's
documentation says where data goes instead: "Ingestion requests —
`dbmx.data.store`, `dbmx.structure.store` and `dbmx.data.transfer` — are consumed
by the loader capacity", that is, through sxs's ingestion queue and message bus,
or its Xplor interface, not over SDMX REST. Its published source gives the data
service `GET` and `HEAD` only. What this deployment exposes of that is for the
xcore team to say. The same run tried
`POST /data/dataflow/PYXCORE_TEST/DF_WF/1.0.0-draft` with the key and an SDMX-CSV
2.0.0 body:
```
400 {"message":"Malformed request, Unknown method: post for service: dataV3"}   a5945c01dce75d98-FRA
```
`/data` has no `POST`. No route or error names another way in: `/upload`,
`/import` and `/data/upload` answer as unknown resources or with the read
side's own validation. The xcore team has been asked which ingestion route this
deployment offers (the issue report's asks).

What remains unverified:

- whether SDMX-ML is read under any label: it is not under its SDMX media type
  (`D-65`);
- the remaining structure-maintenance outcomes: partial update (`isPartial`),
  delete, item delete, missing references, versioning rules, resource-type
  mismatch, and what a failed or partly failed submission (`207`) returns;
- every rule of `PUT` and `DELETE`, which never reach the service, with or
  without the key (`D-63`). The vendor's published source defines `GET`, `POST`
  and `DELETE` on the structure service and no `PUT` or `PATCH`, so a `PUT` let
  through the gateway would most likely be answered
  `400 … Unknown method: put for service: structureV3`, the shape `POST /data`
  already gets. That is a reading of the source, not an observation;
- whether a write the key is not entitled to gets a `403` from the service: the
  vendor documents that "a denied agency write is rejected with 403". Every
  write here went to the sandbox agency, so the only `403` seen is the
  gateway's HTML one (`D-63`).

Not sent by the probes: `POST /structure/{artefactType}` and `DELETE` of an
item. (`workflows.yaml` WF-4 does send `POST /structure/codelist`; no response
to it is recorded here.) On the data side, only `POST` to a dataflow's data URL
was tried, and it is not a method (above).

`OPTIONS` advertises `PUT/PATCH/POST/DELETE`, but that is the Express `cors`
default and is not evidence of write support (`D-45`).

Probing beyond `POST` needs `D-63` fixed by whoever runs the gateway: with the
key, a created artefact cannot be deleted again.

**Other gaps.** Most were consequences of the single-dataflow fixture; the two
WB.DEC dataflows (2026-10) settled `*` across agencies (it unions — and truncates,
`D-54`), observation-level `attributes` (`D-11`) and attachment levels (`D-58`).
What remains:

- `includeHistory` — **untestable on this fixture, not shown to be ignored.** A
  probe returns one dataSet with `validFrom` present and `validTo` absent, which is
  exactly what a conformant service returns for data disseminated once. Settling it
  needs a dataflow with two or more disseminations, or a revised observation.
- `detail=partialraw` — leaked by an error message, never sent.
  (`referencepartial` and `references=ancestors` are accepted; whether
  `referencepartial` really trims the item schemes is unchecked.)
- `reportingYearStartDay` — never sent. Not v2.0.0 surface either (it arrives in
  SDMX-REST v2.2.0), so it is listed here only for completeness.
- Whether `attributes=series` is correctly honoured or merely falls through to the
  strip path — no dataflow has a series-level attribute (`UNIT_MULT` is attached
  to a dimension group).
- Any server-side maximum on `limit` — `limit=99999` is uncapped on a 97-row flow.

**Documented by the vendor, settled on QA** (2026-11-27). The 2026-11-26
reading listed these as leads; each was then sent to QA.

- **The other API prefixes** — `/v3/sdmx/` answers as `/sdmx/`, but for its
  self link (`D-69`); `/v2/sdmx/` is the SDMX 2.1 API; a bare artefact path is
  routed to the structure service. See [Which API this is](#which-api-this-is).
- **`asOf`** — works on `/data` and `/availability`, ignored on `/structure`
  (`D-33`).
- **`detail=allstubs` and `allcompletestubs` without `references`** — applied,
  as the standard says (see "What is *not* a deviation").
- **`format=`** — all six further values are served (`D-29`). Native CSV is off.
- **Language selection** — `Accept-Language` sets the SDMX-CSV delimiter and
  decimal separator;
  `locale` and `locales` change nothing observable; names cannot be tested on
  English-only data (`D-36`).
- **Paging** — `X-Range: values=N-M` pages (`206`, `Content-Range`), and a
  malformed value is a `400`; `rmax` is an alias of `limit`; on a series request
  `limit`, `offset` and `X-Range` count observations, not series as the vendor
  documents (`D-14`).
- **A comma in a key** — unions whole keys (see "What is *not* a deviation").
- **`Prefer: respond-async`** — ignored: one request on MILLED_RICE got a
  synchronous `200` with the full data, no `202` and no export.
- **`/healthcheck` and `/ready`** — answer at the host root
  (`https://idpms-qa.worldbank.org/healthcheck`), not under `/disseminate`:
  `200` JSON with `startTime`, an empty `gitHash`, `modes` (`sdmx`, `loader`,
  `rpc`, `bulk`), the state of MongoDB, ClickHouse and the AMQP bus, and process
  memory. Under `/disseminate` they answer `502` and `404`; under
  `/disseminate/sdmx`, `400 … is not an artefact name`.
- **`Authorization: Basic <key>`** — ignored on a read (`200`, any value). On a
  write it authenticates, as `x-api-key` does: an id-less submit got
  `400 {"message":"id cannot be null"}`, where a wrong key gets `401` (control
  `API-AUTH-06`, 2026-11-27). The key goes raw after `Basic`; a standard
  RFC 7617 credential, base64 of `user:key`, was not tried, and the vendor
  source would read the base64 text as the key.

**Documented by the vendor, still not probed.** Each line is a lead from
<https://sxs.dbmx.io/guide/> or the published source, not an observation.

- What a valid bearer (OIDC) token gets (`D-62`); no token issuer for xcore is
  known.
- **Large requests**: `413` above the synchronous limit (five million
  observations by default — POPULATION alone holds 3.08 M), `429` with
  `Retry-After` when the export queue is full, and `406` for a multi-dataset
  request that needs the bulk profile or history. Each needs a request heavy
  enough to load QA.

The QA data is test data: MILLED_RICE's backing dataset is described `"JUST TO
LOAD..."`, and the WB.DEC datasets are named `"TEST - DF_WDI"` and `"WDI POPULATION
TEST"` (MILLED_RICE no longer carries the `NonProductionDataflow` annotation it had
in 2026-08). Findings that depend on seed data (`D-53`, `D-60`) should be re-checked
against production before being reported as product defects.
