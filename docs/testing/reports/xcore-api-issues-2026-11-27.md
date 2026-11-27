# xcore SDMX API — issue report

**For:** the xcore service team · **Run:** 2026-11-27 10:28:01 UTC · **Instance:** `https://idpms-qa.worldbank.org/disseminate/sdmx` · **Requests sent:** 228 · **Probe commit:** `438e5da`

**Baseline:** SDMX 3.0 — [SDMX-REST v2.0.0](https://github.com/sdmx-twg/sdmx-rest/tree/v2.0.0) and [SDMX-JSON 2.0.0](https://github.com/sdmx-twg/sdmx-json/tree/2.0.x). `limit`, `offset` and `sort` post-date that baseline and are judged against SDMX-REST v2.2.0.

This report lists every defect found in the xcore SDMX dissemination service (QA instance), measured against SDMX 3.0 — SDMX-REST v2.0.0 and SDMX-JSON 2.0.0 — and, where the standard is silent or post-dates the service, against HTTP and SDMX-REST 2.2. Each issue has the exact curl commands that reproduce it, the result this run observed, the rule it breaks with a link to the standard, its impact and a suggested fix. The same requests are in the Insomnia and Postman collections, where each one carries a test of what SDMX requires: a deviation's test fails today and passes once it is fixed.

The core of the service works. Well-formed single-dataflow queries return the right data: pages reassemble the unpaged result exactly, CSV and JSON carry the same values, flat and time-series packaging agree, `c[...]` filters return exactly the rows they select, and availability counts match the data. The problems are at the edges — but seven of them return wrong or incomplete data with a `200`, which no client can detect.

## Summary

| Severity | Issues | Meaning |
|---|---|---|
| **data-loss** | 7 | Returns wrong or incomplete data with a `2xx`; no client can tell. |
| **breaking** | 25 | Correct SDMX clients fail, or must special-case this service. |
| **unimplemented** | 6 | Standard surface that is absent. Honest, but incomplete. |
| **cosmetic** | 27 | Wrong, but harmless once known. |

59 of 60 registered issues reproduced on this run; D-35 not assessed. Not run without a token: 5 (`make api-probe-writes`). Any verdict other than a plain reproduction is re-checked on two further passes before it is reported.

### Where to start

- **Silent data loss — fix first** ([D-54](#d-54), [D-11](#d-11), [D-12](#d-12), [D-13](#d-13), [D-14](#d-14), [D-08](#d-08), [D-24](#d-24)). These answer a well-formed `200` with wrong or incomplete data. D-54 is new and the most severe: any query spanning several dataflows truncates every data set to the size of the first dataflow.
- **The error model** ([D-21](#d-21), [D-33](#d-33), [D-28](#d-28), [D-22](#d-22), [D-19](#d-19), [D-68](#d-68), [D-34](#d-34)). No error response is an SDMX-JSON error message (`errors[]` with a numeric `code`); some bodies are not JSON at all, some are empty, and status codes are used inconsistently (`406` for bad parameters, `501` for bad enum values, `206` for empty results). A single error-handling middleware that always emits `{"errors":[{"code":…,"title":…}]}` with the right status would close most of this group.
- **Request parsing and validation** ([D-04](#d-04), [D-23](#d-23), [D-13](#d-13), [D-08](#d-08), [D-09](#d-09), [D-11](#d-11), [D-12](#d-12), [D-14](#d-14), [D-18](#d-18), [D-29](#d-29), [D-56](#d-56), [D-50](#d-50), [D-15](#d-15)). Path segments are matched before percent-decoding, `+` in the query is form-decoded to a space, and unknown values — components, parameters, attribute keywords, key parts, union members — are ignored or treated as "none" instead of being rejected. Validating every input against the DSD and the parameter vocabularies, and answering `400` otherwise, fixes the class.
- **Media types and HTTP semantics** ([D-25](#d-25), [D-26](#d-26), [D-27](#d-27), [D-46](#d-46), [D-47](#d-47), [D-44](#d-44), [D-45](#d-45), [D-37](#d-37)). `Content-Type` is set by whichever handler runs, not by negotiation; `HEAD` and `OPTIONS` are not routed through the `GET` handlers; and caching validators change on every request.
- **Payload conformance** ([D-18](#d-18), [D-49](#d-49), [D-52](#d-52), [D-60](#d-60), [D-61](#d-61), [D-58](#d-58), [D-59](#d-59), [D-40](#d-40), [D-42](#d-42), [D-32](#d-32), [D-36](#d-36), [D-38](#d-38), [D-39](#d-39), [D-41](#d-41), [D-43](#d-43), [D-53](#d-53)). Five kinds of response fail SDMX-JSON 2.0.0 schema validation outright (D-18, D-49, D-52, D-60, D-61). The rest pass only because 2.0.0 leaves objects open, and will fail SDMX-JSON 2.1 validation.
- **Gateway** ([D-55](#d-55)). The Cloudflare WAF answers some valid SDMX wildcard URLs itself, with an HTML `403`. This is an infrastructure fix, not an application one.
- **Publishing** ([D-62](#d-62), [D-63](#d-63), [D-64](#d-64), [D-65](#d-65)). Writes authenticate with an `x-api-key` header, which the service announces nowhere (D-64); a bearer token, a scheme the vendor documents for the product and what an OAuth-style client sends first, turns every request into a `500` (D-62). With the key, a submission is read only when labelled `application/json`: under its own SDMX media type the body is ignored, and the answer is `400 "Wrong empty message"` (D-65). The gateway blocks `PUT`, `PATCH` and `DELETE`, with the key too (D-63). So an artefact can be created — on 2026-11-12 a workflow stored four in the sandbox, the first write seen to succeed — but not replaced or deleted again. And data cannot be loaded over the SDMX REST API: `POST /data` answers `400 "Malformed request, Unknown method: post for service: dataV3"` (2026-11-12), SDMX-REST defines no data-write API, and the vendor documents loading through its ingestion queue instead.

### What changed

Since the deviation register was last verified (2026-09): QA gained two WB.DEC dataflows, which exposed eight new defects (D-54 to D-61), turned D-11's weak evidence into a proof, and showed D-05, D-08 and D-13 recur on the new data. A Cloudflare edge now fronts the service: it blocks some wildcard queries (D-55), changed the URL-length limit (D-34, now about 7 900 characters) and stopped gzip on `/structure` (OBS-01). Two earlier claims were withdrawn after checking the normative text — D-20 (`400` for an unknown resource is what SDMX specifies) and the `+` half of D-04 (no artefact on QA is final). No previously registered defect has been fixed. On 2026-11-09 the first write probes, confined to the sandbox agency `PYXCORE_TEST`, found three more (D-62 to D-64) and created nothing. On 2026-11-11 the user established that the service authenticates with an `x-api-key` header: D-62 is no longer "no authenticated request can succeed" but "any bearer header is a `500`", now cosmetic. A writes run that day, with the key, found D-65 (a submission labelled with its SDMX media type is not read) and confirmed D-63 with the key. On 2026-11-12 a workflow's create stored four structures in the sandbox, which cannot be deleted while D-63 stands, and `POST /data` turned out not to be a method of the service. On 2026-11-26 the register was read against the vendor's documentation (https://sxs.dbmx.io/guide/) and SDMX-REST v2.0.0 to v2.2.2, with no new probes: `asOf` (D-33), the untested `format=` values (D-29) and `detail=allstubs` are recorded as not settled, D-62 is reframed (bearer is a scheme of the product, not a foreign one), and D-13 rests on a "should". On 2026-11-27, after QA's redeployment of 2026-11-26, a full run and about 150 further reads settled those: `asOf` works, and only its "no data then" `404` is D-33; every vendor `format=` value is served, and only the silent fallback, `csvdata` included, is D-29; `allstubs` applies without `references`; `dataconstraint` is now recognised but returns none of the constraints (D-56); the paging statuses moved (D-14, D-19, D-06); QA's new dataflows moved D-54's numbers under agency `*` without fixing it; and the explicit `/v3` prefix has a broken self link (D-69, new). A writes run that day found `Authorization: Basic <key>` authenticates a write as `x-api-key` does (API-AUTH-06).

## How to reproduce

Read requests are plain, anonymous `GET`s (or `HEAD`/`OPTIONS`) — no
credentials. Write probes (`POST`, `PUT`, `PATCH`, `DELETE`) need the API key,
sent as `x-api-key`, run only with `make api-probe-writes`, and touch nothing
outside the sandbox agency. Their commands show the token as `***` and read the
body from the committed file under `docs/api/examples/publish/`, where
`{sandbox}` stands for the sandbox agency id. A write issue's reproduction
lists its setup and teardown requests too, in the order they ran: run all of
them. The service is reachable only from the World Bank network; off it, every
path answers `404`.

- **curl.** Each issue lists the exact commands this run executed (minus `-sS`,
  output files and the user agent). They work as printed in bash, zsh and
  PowerShell — in Windows PowerShell type `curl.exe`, not `curl`, which is an
  alias there. Keep `-g`: without it curl reads the brackets of `c[...]` as a
  glob range.
- **Never let a tool re-encode the URL.** The service matches path segments
  before percent-decoding them (D-04), so an encoded `*`, `,` or `[` changes
  what is being tested — usually into a `200` with zero rows.
- **Insomnia** (`docs/api/insomnia/py-xcore-deviations.insomnia_v4.json`):
  Import → From File. Every request has URL encoding disabled and an
  after-response test asserting what SDMX requires (Insomnia 9 or later runs
  them; use the Collection Runner to run a folder).
- **Postman** (`docs/api/postman/py-xcore-deviations.postman_collection.json`):
  Import → File. Every request has *Encode URL automatically* disabled and a
  test script with the same assertions.
- Both tools also import any single curl command from this report (Import →
  paste the command).

In both collections the tests in folders 1 to 4 **fail on today's service** — a
deviation's test is its definition of done. Folders 0 and 5 should pass.

To regenerate this report after a fix: `make api-probe` (it needs the network
and takes about four minutes).

## Issue index

| ID | Issue | Severity | Resource | This run |
|---|---|---|---|---|
| [D-08](#d-08) | over-long keys are silently truncated | data-loss | `/data` | reproduced |
| [D-11](#d-11) | `attributes` fails open to discarding data | data-loss | `/data` | reproduced |
| [D-12](#d-12) | `measures` fails open the same way | data-loss | `/data` | reproduced |
| [D-13](#d-13) | an unknown component in `c[…]` silently broadens the query | data-loss | `/data`, `/availability` | reproduced |
| [D-14](#d-14) | `offset` is inert without `limit`, and degenerate values succeed | data-loss | `/data` | reproduced |
| [D-24](#d-24) | observation-key indices are unstable across queries | data-loss | `/data` | reproduced |
| [D-54](#d-54) | a multi-dataflow query truncates every data set to the first dataflow's size | data-loss | `/data` | reproduced |
| [D-04](#d-04) | the version segment is a semver *range*, validated before percent-decoding | breaking | `/data` | reproduced |
| [D-05](#d-05) | item-level structure queries resolve only parentless items | breaking | `/structure` | reproduced |
| [D-09](#d-09) | comma unions silently drop unresolvable members | breaking | `/data` | reproduced |
| [D-18](#d-18) | `/availability` reports unknown components as empty rather than erroring | breaking | `/availability` | reproduced |
| [D-19](#d-19) | empty results are `200`/`206`, never `204`; `206` does not mean truncation | breaking | `/data` | reproduced |
| [D-21](#d-21) | some error bodies are not valid JSON | breaking | `/data` | reproduced |
| [D-22](#d-22) | `501` is used for plain invalid enum values | breaking | `/data` | reproduced |
| [D-23](#d-23) | `sort` is single-component and requires an explicit `dimensionAtObservation` | breaking | `/data` | reproduced |
| [D-25](#d-25) | `/data` never returns an SDMX media type | breaking | `/data` | reproduced |
| [D-28](#d-28) | `406` means "bad parameter value", not "unacceptable media type" | breaking | `/data` | reproduced |
| [D-33](#d-33) | `404` is completely undifferentiated | breaking | `/data` | reproduced |
| [D-47](#d-47) | the SDMX-JSON 1.0 payload shape is served unlabelled | breaking | `/data` | reproduced |
| [D-49](#d-49) | an empty availability result emits a schema-invalid message | breaking | `/availability` | reproduced |
| [D-50](#d-50) | `/availability` alone rejects trailing-segment omission | breaking | `/availability` | reproduced |
| [D-51](#d-51) | `/data` defaults to flat packaging where the standard defaults to the time dimension | breaking | `/data` | reproduced |
| [D-52](#d-52) | `updatedAfter` switches the dataset action to `Merge`, which SDMX 3.0 does not define | breaking | `/data` | reproduced |
| [D-53](#d-53) | `SOURCE` is declared a dataflow-level attribute but varies per observation | breaking | `/data` | reproduced |
| [D-55](#d-55) | the gateway WAF blocks some valid SDMX wildcard queries with an HTML `403` | breaking | `/data`, `/availability` | reproduced |
| [D-56](#d-56) | `/structure` refuses most SDMX 3.0 artefact types as "not an artefact name" | breaking | `/structure` | reproduced |
| [D-57](#d-57) | `limit` counts per data set across dataflows, and is refused on a wildcarded context | breaking | `/data` | reproduced |
| [D-60](#d-60) | availability constraint ids for the WB.DEC dataflows are not valid SDMX ids | breaking | `/availability` | reproduced |
| [D-61](#d-61) | an empty `updatedAfter` result is a schema-invalid data message | breaking | `/data` | reproduced |
| [D-63](#d-63) | the gateway WAF blocks `PUT`, `PATCH` and `DELETE` under `/structure` with an HTML `403` | breaking | `/structure` | skipped (needs token) |
| [D-65](#d-65) | a structure submission is read only when labelled `application/json`; under its SDMX media type the body is ignored | breaking | `/structure` | skipped (needs token) |
| [D-68](#d-68) | `/structure` answers an SDMX-ML `Accept` header with a plain-text `500` | breaking | `/structure` | reproduced |
| [D-01](#d-01) | `/schema` is not implemented | unimplemented | `/schema` | reproduced |
| [D-02](#d-02) | `/metadata/{context}/…` is an undocumented alias of `/availability` | unimplemented | `/metadata` | reproduced |
| [D-03](#d-03) | the normative `/metadata` shapes are unroutable | unimplemented | `/metadata` | reproduced |
| [D-15](#d-15) | `/availability` supports only the `dataflow` context, but advertises three | unimplemented | `/availability` | reproduced |
| [D-17](#d-17) | `/availability?updatedAfter=` is format-validated then ignored | unimplemented | `/availability` | reproduced |
| [D-30](#d-30) | `/availability?references=` accepts only `none` | unimplemented | `/availability` | reproduced |
| [D-06](#d-06) | `dimensionAtObservation=AllDimensions` has five undocumented side effects | cosmetic | `/data` | reproduced |
| [D-16](#d-16) | `formatVersion` is accepted and ignored | cosmetic | `/data` | reproduced |
| [D-26](#d-26) | the wildcard `/structure/*/*/*/*` loses the SDMX media type | cosmetic | `/structure` | reproduced |
| [D-27](#d-27) | `/availability` never returns an SDMX media type | cosmetic | `/availability` | reproduced |
| [D-29](#d-29) | `format=` answers a value it does not serve with JSON, silently | cosmetic | `/data`, `/structure` | reproduced |
| [D-32](#d-32) | schema self-description is wrong on every response | cosmetic | `/data`, `/availability` | reproduced |
| [D-34](#d-34) | `431` instead of `414` for an over-long URI | cosmetic | `/data` | reproduced |
| [D-35](#d-35) | sporadic empty responses | cosmetic | `/data` | not assessed |
| [D-36](#d-36) | `meta.contentLanguages` echoes `Accept-Language`, not the payload's languages | cosmetic | `/data` | reproduced |
| [D-37](#d-37) | conditional caching is impossible | cosmetic | `/structure` | reproduced |
| [D-38](#d-38) | internal database identity is exposed | cosmetic | `/data`, `/structure` | reproduced |
| [D-39](#d-39) | `isFinal` is not defined by SDMX-JSON 2.0.0 | cosmetic | `/structure` | reproduced |
| [D-40](#d-40) | `contentConstraints` on `/structure` vs `dataConstraints` on `/availability` | cosmetic | `/structure` | reproduced |
| [D-41](#d-41) | constraint timestamps are naive and of inconsistent precision | cosmetic | `/structure`, `/availability` | reproduced |
| [D-42](#d-42) | `cubeRegions[]` carries a non-normative `isIncluded` alongside `include` | cosmetic | `/structure` | reproduced |
| [D-43](#d-43) | `dataConstraints[].agencyID` is hardcoded to `"SDMX"` | cosmetic | `/availability` | reproduced |
| [D-44](#d-44) | `HEAD` is broken three ways | cosmetic | `/data`, `/structure` | reproduced |
| [D-45](#d-45) | `OPTIONS` returns no `Allow` header | cosmetic | `/data` | reproduced |
| [D-46](#d-46) | no `Vary: Accept` on any response | cosmetic | `/data` | reproduced |
| [D-48](#d-48) | no service root or discovery document; the root leaks a JS `undefined` | cosmetic | `/` | reproduced |
| [D-58](#d-58) | data messages present every attribute at observation level | cosmetic | `/data` | reproduced |
| [D-59](#d-59) | dimension `position` is 1-based on the WB.DEC DSDs, 0-based on TN1's | cosmetic | `/structure` | reproduced |
| [D-62](#d-62) | any `Authorization: Bearer` header is answered `500` instead of `401`, on reads and writes | cosmetic | `/data`, `/structure` | reproduced |
| [D-64](#d-64) | the `401` for an unauthenticated write carries no `WWW-Authenticate` challenge | cosmetic | `/structure` | skipped (needs token) |
| [D-66](#d-66) | a structure submission is answered with the service's own JSON summary, not a `SubmitStructureResponse` | cosmetic | `/structure` | skipped (needs token) |
| [D-67](#d-67) | a submission that replaces an artefact is answered `201 Created`, and reports the replacement as code `201` | cosmetic | `/structure` | skipped (needs token) |
| [D-69](#d-69) | on the `/v3` prefix, the self link doubles the prefix and does not resolve | cosmetic | `/structure`, `/disseminate` | reproduced |

## Issues

## Data-loss issues

Returns wrong or incomplete data with a `2xx`; no client can tell.

<a id="d-08"></a>

### D-08 — over-long keys are silently truncated

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-08)

**What happens.** A key with **more** parts than the DSD has dimensions is accepted, and the surplus parts are discarded. `ASIKHM005.TONES.A.2014` returns all four years of the series; on the 10-dimension LABOR flow, `AFG.EMP.F._Z._Z._Z.A.ME_ILO.PT_EMP_W.A.2010` returns all 21 years, and a 14-part key is accepted too. All with `200`.

**What the standard requires.** The key is "the combination of dimension values" of the DSD; trailing parts may be **omitted** (an omitted value is a wildcard). The standard says nothing about surplus parts, so rejecting them is a recommendation — but silently ignoring them cannot be right.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *control — a 2-part key wildcards FREQ, as mandated*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES
  ```

  Observed: `200` · `application/json` · 5,711 bytes · observations: 4

  SDMX (normative): omitted trailing key parts are wildcards — holds.

- *deviation — a 4th key part is silently discarded*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES.A.2014
  ```

  Observed: `200` · `application/json` · 5,718 bytes · observations: 4

  SDMX (recommended): a key with more parts than dimensions is rejected — **fails**.

- *control — the full LABOR series has 21 years*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_LABOR/1.0/AFG.EMP.F._Z._Z._Z.A.ME_ILO.PT_EMP_W.A
  ```

  Observed: `200` · `application/json` · 8,911 bytes · observations: 21

  SDMX (normative): a complete key returns its series — holds.

- *deviation — an 11th part on LABOR is discarded too*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_LABOR/1.0/AFG.EMP.F._Z._Z._Z.A.ME_ILO.PT_EMP_W.A.2010
  ```

  Observed: `200` · `application/json` · 8,916 bytes · observations: 21

  SDMX (recommended): an 11-part key on a 10-dimension DSD is rejected — **fails**.

**Integrity check API-INTEG-06b** — **violated**: key …A.2014: 4 observations; c[TIME_PERIOD] 2014: 1. Only in key …A.2014: 3; only in c[TIME_PERIOD] 2014: 0; same key, different content: 0.

**Impact.** Appending a year — the natural mistake, since `TIME_PERIOD` is the next DSD position — returns the unfiltered series looking exactly like a successful filtered query.

**Suggested fix.** Answer `400` naming the expected number of key parts.

<a id="d-11"></a>

### D-11 — `attributes` fails open to discarding data

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-11)

**What happens.** The `attributes` parameter honours `all`, `dsd` and explicit attribute ids; **every other value strips every attribute**, with a `200` — including the standard values `obs`, `dataset`, `series`, `msd`, and any misspelling. On POPULATION, `attributes=obs` drops `OBS_STATUS` and `DECIMALS`, which the DSD declares at **observation** level — exactly the attributes that value asks for. `attributes=dataset` drops the dataflow-level `EST_METHOD`. `attributes=TYPO` is indistinguishable from `none`.

**What the standard requires.** `attributes` ∈ `dsd | msd | dataset | series | obs | all | none | {attribute_id}`, default `dsd`. A value outside the vocabulary does not comply with the API (`400`).

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *control — attributes=all*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?attributes=all'
  ```

  Observed: `200` · `application/json` · 15,870 bytes · observation attributes: ['SOURCE']

  SDMX (normative): attributes=all returns every attribute — holds.

- *control — attributes=dsd (the SDMX default)*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?attributes=dsd'
  ```

  Observed: `200` · `application/json` · 15,870 bytes · observation attributes: ['SOURCE']

  SDMX (normative): attributes=dsd returns every DSD attribute — holds.

- *control — an attribute id selects that attribute*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&attributes=OBS_STATUS,DECIMALS'
  ```

  Observed: `200` · `application/json` · 13,958 bytes · observation attributes: ['OBS_STATUS', 'DECIMALS']

  SDMX (normative): attributes={id,id} returns those attributes — holds.

- *deviation — attributes=obs strips the observation-level attributes*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&attributes=obs'
  ```

  Observed: `200` · `application/json` · 11,545 bytes · observation attributes: []

  SDMX (normative): attributes=obs returns the observation-level attributes — **fails**.

- *deviation — attributes=dataset strips the dataflow-level attribute*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&attributes=dataset'
  ```

  Observed: `200` · `application/json` · 11,549 bytes · observation attributes: [] · json path: len(data.structures[0].attributes.dataSet)=0

  SDMX (normative): attributes=dataset returns the dataflow-level attribute — **fails**.

- *deviation — attributes=TYPO strips everything, with a 200*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?attributes=TYPO'
  ```

  Observed: `200` · `application/json` · 11,991 bytes · observation attributes: []

  SDMX (normative): an attributes value outside the vocabulary is rejected — **fails**.

**Impact.** Observation status and decimals — needed to interpret the values — are lost silently when a client asks for exactly those. A typo loses all attributes with no warning.

**Suggested fix.** Implement each vocabulary value by attachment level (from the DSD's `attributeRelationship`), and answer `400` for anything that is neither a vocabulary value nor an attribute id of the DSD.

<a id="d-12"></a>

### D-12 — `measures` fails open the same way

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-12)

**What happens.** `measures=all` and `measures=OBS_VALUE` include the measure; any other value — `none`, or a misspelling — strips it with a `200`. When the measure is stripped, position 0 of every observation array holds the **first attribute**.

**What the standard requires.** `measures` ∈ `all | none | {measure_id}`, default `all`. A value outside the vocabulary does not comply with the API (`400`).

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *control — measures=all*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?measures=all'
  ```

  Observed: `200` · `application/json` · 15,868 bytes · measures: ['OBS_VALUE']

  SDMX (normative): measures=all returns the measure — holds.

- *control — a measure id selects it*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?measures=OBS_VALUE'
  ```

  Observed: `200` · `application/json` · 15,874 bytes · measures: ['OBS_VALUE']

  SDMX (normative): measures={id} returns that measure — holds.

- *control — measures=none empties the array but keeps the key*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?measures=none'
  ```

  Observed: `200` · `application/json` · 15,001 bytes · measures: []

  SDMX (normative): measures=none returns no measure — holds.

- *deviation — measures=TYPO behaves like none*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?measures=TYPO'
  ```

  Observed: `200` · `application/json` · 15,001 bytes · measures: []

  SDMX (normative): a measures value outside the vocabulary is rejected — **fails**.

**Impact.** A misspelt value drops every observation value. A positional decoder then reads an attribute (`"MAFF_Agricultural Statistics_2017"`, or an attribute index `0` on POPULATION) as the observation value.

**Suggested fix.** Answer `400` for a value that is neither `all`, `none` nor a measure id of the DSD.

<a id="d-13"></a>

### D-13 — an unknown component in `c[…]` silently broadens the query

**Severity:** data-loss · **Resource:** `/data`, `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-13)

**What happens.** A `c[...]` filter on a component the DSD does not have is **ignored**: `c[NOSUCHDIM]=X` returns all 97 observations with `200`, on `/data` and on `/availability` alike. Separately, the time dimension accepts only `ge`/`gt`/`le`/`lt`: an operator-less value (`c[TIME_PERIOD]=2017`), `eq:` and `ne:` are refused with `400` — and on `/data` those `400` bodies are not valid JSON (D-21).

**What the standard requires.** `c` filters data by component value; the operators are `eq`, `ne`, `lt`, `le`, `gt`, `ge`, `co`, `nc`, `sw`, `ew`, and `eq` "is the default if no operator is specified". A filter on a component the DSD lacks fails a semantic validation, for which a service "should return" `422`; it is never "no filter".

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *control — a real dimension filters*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ASIKHM001'
  ```

  Observed: `200` · `application/json` · 5,556 bytes · observations: 3

  SDMX (normative): c[DIM]=code filters — holds.

- *deviation — an unknown dimension broadens to everything*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[NOSUCHDIM]=X'
  ```

  Observed: `200` · `application/json` · 15,874 bytes · observations: 97

  SDMX (recommended): a filter on an unknown component is rejected — **fails**.

- *deviation — the same on /availability*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?c[NOSUCHDIM]=X'
  ```

  Observed: `200` · `application/json` · 1,505 bytes · json path: data.dataConstraints[0].annotations[0].title="97"

  SDMX (recommended): an availability filter on an unknown component is rejected — **fails**.

- *deviation — bare time operand is refused*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=2017'
  ```

  Observed: `400` · `application/json` · 73 bytes · json valid: not valid JSON · message matches: 'operator is required'

  ```text
  { message: malformed TIME_PERIOD condition "2017", operator is required }
  ```

  SDMX (normative): an operator-less value means eq — **fails**.

- *deviation — eq: is refused on a time dimension*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=eq:2017'
  ```

  Observed: `400` · `application/json` · 47 bytes · message matches: 'eq is not accepted'

  ```text
  { message: wrong operator: eq is not accepted }
  ```

  SDMX (normative): eq: is accepted on the time dimension — **fails**.

- *deviation — ne: is refused on a time dimension*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=ne:2015'
  ```

  Observed: `400` · `application/json` · 47 bytes · json valid: not valid JSON

  ```text
  { message: wrong operator: ne is not accepted }
  ```

  SDMX (normative): ne: is accepted on the time dimension — **fails**.

- *control — ge: is accepted*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=ge:2016'
  ```

  Observed: `200` · `application/json` · 12,832 bytes · observations: 46

  SDMX (normative): ge: filters time — holds.

**Impact.** A typo in a component id turns a narrow query into "everything", still with `200` — the most dangerous behaviour on the service. Standard single-year filters (`c[TIME_PERIOD]=2017`) fail.

**Suggested fix.** Validate `c[...]` component ids against the DSD (answer `400`/`422`), and accept all ten operators — including an implicit `eq` — on the time dimension.

<a id="d-14"></a>

### D-14 — `offset` is inert without `limit`, and degenerate values succeed

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-14)

**What happens.** `offset` without `limit` returns **nothing** (`offset=5` and `offset=0` → `200`, 0 rows). Invalid `limit` values succeed: `limit=-1` returns exactly one row, `limit=abc` and `limit=0` return none. All with a `2xx`. On a series request, `limit` counts observations and returns fragments of series, with `200` and no `Content-Range` (the vendor documents series counting). The vendor's `X-Range` header and `rmax` alias page as `limit` does.

**What the standard requires.** `limit`/`offset` arrive in SDMX-REST 2.2 (after the v2.0.0 baseline): `offset` is "the number of observations … to skip" (default 0) and `limit` a positive integer; "if no limit is set, all matching observations … must be returned".

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.2.0/doc/data.md>

**Reproduce.**

- *deviation — offset without limit returns nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?offset=5'
  ```

  Observed: `200` · `application/json` · 1,498 bytes · observations: 0

  SDMX (extension): offset=5 skips 5 and returns the remaining 92 — **fails**.

- *deviation — offset=0 also returns nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?offset=0'
  ```

  Observed: `200` · `application/json` · 1,498 bytes · observations: 0

  SDMX (extension): offset=0 returns everything — **fails**.

- *control — offset with limit paginates correctly*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=5&offset=5'
  ```

  Observed: `200` · `application/json` · 6,197 bytes · observations: 5

  SDMX (extension): limit with offset returns one page — holds.

- *deviation — limit=-1 returns exactly one row*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=-1'
  ```

  Observed: `200` · `application/json` · 5,185 bytes · observations: 1

  SDMX (extension): a negative limit is rejected — **fails**.

- *deviation — a non-numeric limit returns nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=abc'
  ```

  Observed: `200` · `application/json` · 1,499 bytes · observations: 0

  SDMX (extension): a non-numeric limit is rejected — **fails**.

- *deviation — limit=0 returns nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=0'
  ```

  Observed: `200` · `application/json` · 1,497 bytes · observations: 0

  SDMX (extension): limit must be a positive integer — **fails**.

- *control — the X-Range header pages a flat request*

  ```bash
  curl -g -i -H 'X-Range: values=0-9' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions'
  ```

  Observed: `206` · `application/json` · 7,495 bytes · observations: 10 · header: Content-Range: values 0-9/97

- *control — a malformed X-Range is refused*

  ```bash
  curl -g -i -H 'X-Range: garbage' https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `400` · `application/json` · 33 bytes · message matches: 'Wrong X-Range value'

  ```text
  {"message":"Wrong X-Range value"}
  ```

- *control — rmax is an alias of limit*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?rmax=5'
  ```

  Observed: `200` · `application/json` · 6,200 bytes · observations: 5

- *deviation — on a series request limit counts observations, not series*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=TIME_PERIOD&limit=2'
  ```

  Observed: `200` · `application/json` · 5,524 bytes · series: 2 · observations: 2 · header: Content-Range: absent

**Impact.** `offset` alone — the obvious way to skip a page — reads as "no data". An unvalidated client value (`limit=abc`) looks like an empty dataflow.

**Suggested fix.** Apply `offset` independently of `limit`, and answer `400` for a `limit` or `offset` that is not a non-negative integer.

<a id="d-24"></a>

### D-24 — observation-key indices are unstable across queries

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-24)

**What happens.** Observation keys such as `"0:0:0:0"` are positions in that response's `structures[].dimensions[].values[]`, and the value order changes with the query: `"0:0:0:0"` is `ASIKHM`/2017 in the unpaged response and `ASIKHM005`/2014 under `?limit=5`. Combined with `limit` pruning the value lists to the page (D-14), pages cannot be merged by index.

**What the standard requires.** SDMX-JSON only requires keys to be meaningful against the message they are in, so this is conformant — but the instability is unnecessary and is the most likely source of silent corruption in naive clients.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json>

**Reproduce.**

- *compare 1 of 3 — limit=100*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=100'
  ```

  Observed: `200` · `application/json` · 15,865 bytes · json path: data.structures[0].dimensions.observation[0].values[0].id="ASIKHM"

- *compare 2 of 3 — no parameters*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 15,855 bytes · json path: data.structures[0].dimensions.observation[0].values[0].id="ASIKHM"

- *compare 3 of 3 — limit=5*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=5'
  ```

  Observed: `200` · `application/json` · 6,201 bytes · json path: data.structures[0].dimensions.observation[0].values[0].id="ASIKHM005"

**Integrity check API-INTEG-02** — **violated**: The positional key "0:0:0:0" decodes to 2 different observations across 3 responses. Decoded against their own structures, the responses disagree on 0 shared observations.

**Impact.** A client caching a code→index map across requests mislabels observations.

**Suggested fix.** Order dimension values deterministically (by codelist order or code id) in every response.

<a id="d-54"></a>

### D-54 — a multi-dataflow query truncates every data set to the first dataflow's size

**Severity:** data-loss · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-54)

**What happens.** When one `/data` query spans several dataflows, **every data set is silently truncated to the total observation count of the first dataflow**, with a `200`. `/data/dataflow/TN1,WB.DEC/*?c[REF_AREA]=ASIKHM005,ABW` returns MILLED_RICE (4 rows), LABOR (3) and POPULATION cut to **97** — MILLED_RICE's total — although POPULATION alone has 11 615 matching rows. With LABOR first, the cap becomes LABOR's total, 11 805: `/data/dataflow/WB.DEC/*?c[REF_AREA]=ABW,AFG` returns POPULATION with 11 805 of its 23 230 rows. Nothing in the response says so. With agency `*`, which spans eight dataflows since 2026-11, the sandbox's DF_WF (two observations) is listed first and MILLED_RICE comes back with 2 of its 4 rows (2026-11-27).

**What the standard requires.** A data query returns all matching data. SDMX-REST 2.2 makes it explicit — "If no limit is set, all matching observations … must be returned" — and v2.0.0 defines `413` for a result larger than the service is willing to produce. Silent truncation is neither.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.2.0/doc/data.md>

**Reproduce.**

- *deviation — agencies TN1 and WB.DEC cap POPULATION at MILLED_RICE's 97*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1,WB.DEC/*?c[REF_AREA]=ASIKHM005,ABW'
  ```

  Observed: `200` · `application/json` · 29,636 bytes · observations per dataset: [4, 3, 97]

  SDMX (normative): every data set of a multi-dataflow query is complete — **fails**.

- *deviation — agency WB.DEC caps POPULATION at LABOR's 11 805*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/*?c[REF_AREA]=ABW,AFG'
  ```

  Observed: `200` · `application/json` · 513,423 bytes · observations per dataset: [53, 11805]

  SDMX (normative): every data set of a multi-dataflow query is complete — **fails**.

- *control — POPULATION alone is complete*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0?c[REF_AREA]=ABW,AFG'
  ```

  Observed: `200` · `application/json` · 973,563 bytes · observations: 23230

  SDMX (normative): a single-dataflow query is complete — holds.

- *control — LABOR alone*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_LABOR/1.0?c[REF_AREA]=ABW,AFG'
  ```

  Observed: `200` · `application/json` · 12,947 bytes · observations: 53

  SDMX (normative): a single-dataflow query is complete — holds.

**Integrity check API-INTEG-10a** — **violated**: TN1:MILLED_RICE(1.0): 2 in the combined query, 4 alone; WB.DEC:DF_WDI_LABOR(1.0): 3 in the combined query, 3 alone; WB.DEC:DF_WDI_POPULATION(1.0): 11615 in the combined query, 11615 alone; PYXCORE_TEST:DF_WF(1.0.0-draft): 0 in the combined query, not queried alone; WB.DEC.DG:DF_PIP(1.0): 0 in the combined query, not queried alone; WB.DEC.DG:TEST_DF_IDS(1.0.0): 0 in the combined query, not queried alone.

**Integrity check API-INTEG-10b** — **violated**: WB.DEC:DF_WDI_LABOR(1.0): 53 in the combined query, 53 alone; WB.DEC:DF_WDI_POPULATION(1.0): 11805 in the combined query, 23230 alone.

**Impact.** Any cross-dataflow query (agency `*`, flow `*`, or a comma union) loses data with no signal. The amount lost depends on which flow the server happens to list first — it changes when dataflows are added.

**Suggested fix.** Apply no per-data-set cap when no `limit` is given (the cap looks like a range computed from the first dataflow's `obs_count` and reused for all of them). If the result must be bounded, answer `413`.

## Breaking issues

Correct SDMX clients fail, or must special-case this service.

<a id="d-04"></a>

### D-04 — the version segment is a semver *range*, validated before percent-decoding

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-04)

**What happens.** The version and key path segments are validated **before** percent-decoding. `%2B` in the version is rejected as `Invalid SemVer Range: %2B`; `%2A.%2A.%2A` and `ASIKHM001%2CASIKHM002.TONES.A` in the key return `200` with **zero** observations, where the raw `*.*.*` and `ASIKHM001,ASIKHM002.TONES.A` return 97 and 7. A stored legacy version `1.0` is not found as `1.0.0`.

**What the standard requires.** RFC 3986 lets a server treat a percent-encoded reserved character (`*`, `,`, `+` are sub-delimiters) differently from the raw one, so this is **not** a standards violation. It is an interoperability hazard: widely used SDMX clients (pysdmx's `RestService`) percent-encode these characters unconditionally. Note that `+` (latest **stable**) returning `404` is correct today — every artefact on QA reports `isFinal: false`.

References: <https://www.rfc-editor.org/rfc/rfc3986#section-2.2> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/structures.md>

**Reproduce.**

- *control — version 1.0*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 15,855 bytes · observations: 97

  SDMX (normative): an explicit version resolves — holds.

- *control — version \* resolves every version*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/*'
  ```

  Observed: `200` · `application/json` · 15,853 bytes · observations: 97

  SDMX (normative): the * version wildcard resolves — holds.

- *control — version ~ resolves the latest of any status*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/~'
  ```

  Observed: `200` · `application/json` · 15,853 bytes · observations: 97

  SDMX (normative): the ~ version operator resolves — holds.

- *control — version + finds no stable version, correctly*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/+
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): + (latest stable) finds nothing when no version is final — holds.

- *deviation — version 1.0.0 is not normalised to 1.0*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0.0
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (recommended): the legacy version 1.0 is also found as 1.0.0 — **fails**.

- *deviation — %2B is validated before decoding, and echoed encoded*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/%2B
  ```

  Observed: `400` · `application/json` · 39 bytes · message matches: 'Invalid SemVer Range: %2B'

  ```text
  {"message":"Invalid SemVer Range: %2B"}
  ```

  SDMX (recommended): an encoded + is decoded and treated as the + operator — **fails**.

- *control — raw key \*.\*.\* returns everything*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/*.*.*'
  ```

  Observed: `200` · `application/json` · 15,861 bytes · observations: 97

  SDMX (normative): a wildcarded key returns every series — holds.

- *deviation — encoded key %2A.%2A.%2A silently returns nothing*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/%2A.%2A.%2A
  ```

  Observed: `200` · `application/json` · 1,501 bytes · observations: 0

  SDMX (recommended): an encoded key is decoded before matching — **fails**.

- *control — raw comma union*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM001,ASIKHM002.TONES.A
  ```

  Observed: `200` · `application/json` · 6,098 bytes · observations: 7

  SDMX (normative): a comma-separated list of keys returns their union — holds.

- *deviation — encoded comma union returns nothing*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM001%2CASIKHM002.TONES.A
  ```

  Observed: `200` · `application/json` · 1,519 bytes · observations: 0

  SDMX (recommended): an encoded comma in the key is decoded before matching — **fails**.

**Impact.** A client that encodes the path gets an empty dataset with a `200`, which is indistinguishable from "no data". The SemVer wording in the version errors exposes an implementation detail, not SDMX syntax.

**Suggested fix.** Percent-decode path segments before parsing them (Express already decodes `req.params`; the raw `req.path` appears to be parsed instead). Optionally treat `X.Y` and `X.Y.0` as the same legacy version.

<a id="d-05"></a>

### D-05 — item-level structure queries resolve only parentless items

**Severity:** breaking · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-05)

**What happens.** An item query resolves only top-level items. `/structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1` returns the code, but its child `OC11` and grandchild `OC1111` return `404`, although the full codelist lists them. A comma list `OC1,OC11` returns `200` with `OC1` only — the child is dropped silently. Same on `TN1:CL_PROVINCES` (`ASIKHM` resolves, `ASIKHM001` does not).

**What the standard requires.** `/structure/{itemSchemeType}/{agencyID}/{resourceID}/{version}/{itemID}` returns the item(s) with that id, wherever they sit in a hierarchy; ids may be comma-separated.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/structures.md>

**Reproduce.**

- *control — the codelist proves both codes exist*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL_OCCUPATION/1.0?detail=full'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 146,041 bytes · json path: data.codelists[0].codes[0].id="OC1"

  SDMX (normative): the codelist resolves with every code — holds.

- *control — a top-level item resolves*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 1,904 bytes · json path: len(data.codelists[0].codes)=1

  SDMX (normative): a top-level item resolves — holds.

- *deviation — a child item does not resolve*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL_OCCUPATION/1.0/OC11
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): a child item resolves by id — **fails**.

- *deviation — a grandchild item does not resolve*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1111
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): a grandchild item resolves by id — **fails**.

- *deviation — a comma list silently drops the child*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL_OCCUPATION/1.0/OC1,OC11
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 1,909 bytes · json path: len(data.codelists[0].codes)=1

  SDMX (normative): a comma list of items returns all of them — **fails**.

- *deviation — the same on TN1:CL_PROVINCES*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/TN1/CL_PROVINCES/1.0/ASIKHM001
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): a child province resolves by id — **fails**.

**Impact.** Item lookup is unusable on any hierarchical codelist: 609 of the 619 codes of `CL_OCCUPATION` and 25 of the 26 of `CL_PROVINCES` are children.

**Suggested fix.** Match `itemID` against every item of the scheme, not only those without a parent.

<a id="d-09"></a>

### D-09 — comma unions silently drop unresolvable members

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-09)

**What happens.** A comma union of agencies or dataflow ids that contains an unresolvable member answers for the members that resolve and drops the rest without a word: `TN1,ECB` (no `ECB` exists) returns the full TN1 data with `200`; `DF_WDI_LABOR,DF_NOPE` likewise. Only when **no** member resolves is the answer `404`.

**What the standard requires.** SDMX allows several values per path segment, separated by `,`. It does not say what to do when some do not resolve; reporting it is a recommendation.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *deviation — an unresolvable agency is dropped*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1,ECB/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 15,859 bytes · observations: 97

  SDMX (recommended): an unresolvable union member is reported, not dropped — **fails**.

- *deviation — an unresolvable dataflow is dropped*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_LABOR,DF_NOPE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,757 bytes · datasets: 1

  SDMX (recommended): an unresolvable dataflow in a union is reported, not dropped — **fails**.

- *control — 404 only when NO member resolves*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/BOGUSAG,ALSOBOGUS/MILLED_RICE/1.0
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): a union with no resolvable member is not found — holds.

**Impact.** A typo in one member of a multi-agency or multi-dataflow query is invisible.

**Suggested fix.** Answer `404` naming the unresolved member, or include the unresolved members in the response (e.g. an annotation or a `Warning` header).

<a id="d-18"></a>

### D-18 — `/availability` reports unknown components as empty rather than erroring

**Severity:** breaking · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-18)

**What happens.** Asking `/availability` for a component the DSD does not have returns `200` with an empty constraint — the same answer as a real component with no values — and that answer (`"keyValues": []`) itself violates SDMX-JSON 2.0.0 (`minItems: 1`).

**What the standard requires.** `componentId` is "the id of the Dimension for which to obtain availability information". A request that is syntactically correct but semantically invalid should get `422` (or `400`).

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *control — a real component*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*/REF_AREA'
  ```

  Observed: `200` · `application/json` · 1,254 bytes · json path: len(data.dataConstraints[0].cubeRegions[0].keyValues[0].values)=26

  SDMX (normative): availability for one component lists its values — holds.

- *deviation — an unknown component reports empty, not an error*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*/NOSUCHCOMPONENT'
  ```

  Observed: `200` · `application/json` · 924 bytes · schema valid: 1 violation(s), e.g. $.data.dataConstraints[0].cubeRegions[0].keyValues: [] should be non-empty · json path: len(data.dataConstraints[0].cubeRegions[0].keyValues)=0

  SDMX (recommended): an unknown componentId is rejected — **fails**.

**Impact.** A typo in a component id reads as "no data available".

**Suggested fix.** Validate `componentId` against the DSD and answer `400`/`422`.

<a id="d-19"></a>

### D-19 — empty results are `200`/`206`, never `204`; `206` does not mean truncation

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-19)

**What happens.** An empty result is `200` (never `204`). With an explicit `dimensionAtObservation=AllDimensions`, every `limit`/`offset` response is `206 Partial Content`, though no `Range` header was sent — the empty `offset=5` (0 rows) as much as a real page — and `Content-Range` describes impossible ranges (`values 5-4/97`, `values 0--1/97`, `values 90-99/97` for 7 rows). Without it, every response is `200` and carries no `Content-Range` (since 2026-11-26).

**What the standard requires.** "If the result from the query is empty, the web service should return" `204`. HTTP: `206` answers a range request; `Content-Range` describes the range sent.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.3.7> · <https://www.rfc-editor.org/rfc/rfc9110#section-14.4>

**Reproduce.**

- *deviation — a genuinely truncated page is 200*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=2'
  ```

  Observed: `200` · `application/json` · 5,445 bytes · observations: 2 · header: Content-Range: absent

- *deviation — a degenerate empty result is 206 under AllDimensions*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?offset=5&dimensionAtObservation=AllDimensions'
  ```

  Observed: `206` · `application/json` · 1,535 bytes · observations: 0 · header: Content-Range: values 5-4/97

  SDMX (normative): 206 is only sent in answer to a Range request — **fails**.

- *deviation — the same request without AllDimensions is 200*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?offset=5'
  ```

  Observed: `200` · `application/json` · 1,498 bytes · observations: 0 · header: Content-Range: absent

- *deviation — empty is 200, never 204*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A
  ```

  Observed: `200` · `application/json` · 1,507 bytes · observations: 0

  SDMX (recommended): an empty result is 204 — **fails**.

**Impact.** Status codes and `Content-Range` carry no reliable paging information.

**Suggested fix.** Send `204` for an empty result, never `206` without a `Range` request, and drop (or correct) `Content-Range`.

<a id="d-21"></a>

### D-21 — some error bodies are not valid JSON

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-21)

**What happens.** Error bodies come in three shapes and the shape cannot be predicted from the status. The `/data` parameter validator emits **invalid JSON** under `Content-Type: application/json` — `{ message: Unknown dimension at observation "NOPE" param! }` (unquoted key, unquoted value with raw quotes inside). Other errors at the same status are valid JSON. Under CSV negotiation the same errors have **zero-byte** bodies with no `Content-Type`.

**What the standard requires.** SDMX-JSON 2.0.0 defines the error message: a top-level `errors[]` of objects with a required numeric `code`. A body labelled `application/json` must be JSON.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json> · <https://www.rfc-editor.org/rfc/rfc8259>

**Reproduce.**

- *deviation — a 406 body that is NOT valid JSON*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=NOPE'
  ```

  Observed: `406` · `application/json` · 59 bytes · json valid: not valid JSON · message matches: '{ message: Unknown dimension'

  ```text
  { message: Unknown dimension at observation "NOPE" param! }
  ```

  SDMX (normative): an application/json body is valid JSON — **fails**.

- *control — same status, well-formed body*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=bogus'
  ```

  Observed: `406` · `application/json` · 51 bytes · json valid: valid JSON

  ```text
  {"message":"Invalid date 'bogus' for updatedAfter"}
  ```

  SDMX (normative): an application/json body is valid JSON — holds.

- *deviation — zero-byte body under CSV negotiation*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&dimensionAtObservation=NOPE'
  ```

  Observed: `406` · 0 bytes

  SDMX (normative): an error response carries an error message — **fails**.

- *deviation — zero-byte 400 under CSV negotiation*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&c[TIME_PERIOD]=ge:abc'
  ```

  Observed: `400` · 0 bytes

  SDMX (normative): an error response carries an error message — **fails**.

**Impact.** Any client that parses an error body as JSON crashes on these, masking the real error.

**Suggested fix.** Serialise errors with `JSON.stringify` (the malformed ones look hand-built), and use the SDMX `errors[]` envelope for every error — including under CSV negotiation.

<a id="d-22"></a>

### D-22 — `501` is used for plain invalid enum values

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-22)

**What happens.** An invalid data context (`/data/nosuchcontext/…`) gets `501 Not Implemented`. That status means "this interface exists in the standard but is not implemented here" — `/schema` uses it correctly (D-01).

**What the standard requires.** `400`: the query does not comply with the SDMX REST API.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *deviation — 501 for a plain bad enum value*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/nosuchcontext/TN1/MILLED_RICE/1.0
  ```

  Observed: `501` · `application/json` · 109 bytes

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (normative): an invalid context is a 400 — **fails**.

**Impact.** A client cannot use the status to decide whether to stop calling an endpoint.

**Suggested fix.** Answer `400` for values outside the context enum.

<a id="d-23"></a>

### D-23 — `sort` is single-component and requires an explicit `dimensionAtObservation`

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-23)

**What happens.** The query string is form-decoded, so a raw `+` arrives as a space. This breaks the SDMX `AND` joiner inside `c[...]` (`ge:2015+le:2016` → `400 Wrong start date format: 2015 le:2016`) and multi-component `sort` (`REF_AREA+TIME_PERIOD` → `406 Unknown component ID REF_AREA TIME_PERIOD`). `sort` also requires an explicit `dimensionAtObservation=AllDimensions` (`406` otherwise).

**What the standard requires.** The `+` is the AND joiner in `c` (v2.0.0) and the component separator in `sort` (v2.2). RFC 3986 gives `+` no special meaning in a query; mapping it to a space is an HTML-form convention.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.2.0/doc/data.md> · <https://www.rfc-editor.org/rfc/rfc3986#section-3.4>

**Reproduce.**

- *deviation — sort alone*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA'
  ```

  Observed: `406` · `application/json` · 65 bytes · message matches: 'sort query param is not supported'

  ```text
  { message: sort query param is not supported to extract series! }
  ```

  SDMX (extension): sort works with the default packaging — **fails**.

- *control — sort with AllDimensions*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/json` · 15,906 bytes

  SDMX (extension): sort=REF_AREA is honoured — holds.

- *control — descending*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA:desc&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/json` · 15,909 bytes

  SDMX (extension): sort=REF_AREA:desc is honoured — holds.

- *deviation — a second sort component is refused*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA+TIME_PERIOD:desc&dimensionAtObservation=AllDimensions'
  ```

  Observed: `406` · `application/json` · 68 bytes · message matches: 'Unknown component ID REF_AREA TIME_PERIOD'

  ```text
  { message: Unknown component ID REF_AREA TIME_PERIOD in sort param }
  ```

  SDMX (extension): a + separated multi-component sort is honoured — **fails**.

- *deviation — a raw + in an AND joiner is form-decoded to a space*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=ge:2015+le:2016'
  ```

  Observed: `400` · `application/json` · 50 bytes · message matches: 'Wrong start date format: 2015 le:2016'

  ```text
  { message: Wrong start date format: 2015 le:2016 }
  ```

  SDMX (normative): + is the AND joiner inside c[...] — **fails**.

- *control — the same filter with %2B works*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[TIME_PERIOD]=ge:2015%2Ble:2016'
  ```

  Observed: `200` · `application/json` · 12,843 bytes · observations: 46

  SDMX (normative): an encoded + joins two time conditions — holds.

**Impact.** Standard time ranges and multi-key sorts fail unless the client knows to send `%2B`. A raw `+` in `updatedAfter` (`+00:00`) also fails.

**Suggested fix.** Parse the query string without form-decoding `+` (e.g. a custom `query parser` in Express), and accept `sort` without an explicit packaging.

<a id="d-25"></a>

### D-25 — `/data` never returns an SDMX media type

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-25)

**What happens.** `/data` always answers `Content-Type: application/json`, even when `application/vnd.sdmx.data+json;version=2.0.0` is requested explicitly. `/structure` does set its SDMX media type.

**What the standard requires.** SDMX-JSON data messages are `application/vnd.sdmx.data+json;version=2.0.0` (the default data format of SDMX-REST v2.0.0).

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *deviation — /data ignores an SDMX Accept*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+json;version=2.0.0' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes

  SDMX (normative): SDMX-JSON data is labelled with its SDMX media type — **fails**.

- *control — /structure does set it*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes

  SDMX (normative): SDMX-JSON structure is labelled with its SDMX media type — holds.

**Impact.** Clients that dispatch on media type cannot recognise SDMX data or its version.

**Suggested fix.** Set the SDMX media type on `/data` responses (the streaming handler leaves Express's default).

<a id="d-28"></a>

### D-28 — `406` means "bad parameter value", not "unacceptable media type"

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-28)

**What happens.** `406 Not Acceptable` is used for **bad parameter values** (`dimensionAtObservation=NOPE`, `lastNObservations=0`, `updatedAfter=bogus`), while a genuinely unacceptable `Accept` — `application/pdf`, or SDMX-ML `application/vnd.sdmx.data+xml;version=3.0.0` — is answered `200` with JSON.

**What the standard requires.** `400`: the query does not comply with the API. `406`: "a client asks for a resource representation that the web service does not offer".

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.7>

**Reproduce.**

- *deviation — 406 for a bad parameter value*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=NOPE'
  ```

  Observed: `406` · `application/json` · 59 bytes

  ```text
  { message: Unknown dimension at observation "NOPE" param! }
  ```

  SDMX (normative): a bad parameter value is a 400 — **fails**.

- *deviation — 406 for lastNObservations=0*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?lastNObservations=0'
  ```

  Observed: `406` · `application/json` · 51 bytes · json valid: valid JSON

  ```text
  {"message":"Invalid value 0 for lastNObservations"}
  ```

  SDMX (normative): a bad parameter value is a 400 — **fails**.

- *deviation — an impossible Accept is honoured with 200*

  ```bash
  curl -g -i -H 'Accept: application/pdf' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes

  SDMX (recommended): an Accept the service cannot satisfy gets 406 — **fails**.

- *deviation — SDMX-ML is requested, JSON is served*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+xml;version=3.0.0' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes

  SDMX (recommended): an SDMX-ML request is served SDMX-ML or refused with 406 — **fails**.

**Impact.** A client cannot tell a bad parameter from a format it should not request.

**Suggested fix.** Answer `400` for parameter validation failures, and `406` when nothing in `Accept` can be produced.

<a id="d-33"></a>

### D-33 — `404` is completely undifferentiated

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-33)

**What happens.** Unknown agency, unknown dataflow, unknown version and an `asOf` earlier than the data all return the byte-identical 23-byte body `{"message":"Not Found"}`.

**What the standard requires.** SDMX-JSON error messages carry `errors[]` with a numeric `code` and a human-readable `title`, so a client can tell what failed.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json>

**Reproduce.**

- *deviation — unknown agency*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/NOSUCHAGENCY/MILLED_RICE/1.0
  ```

  Observed: `404` · `application/json` · 23 bytes · message matches: '{"message":"Not Found"}'

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): the error uses the SDMX-JSON errors[] envelope — **fails**.

- *deviation — unknown dataflow*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/NOPE/1.0
  ```

  Observed: `404` · `application/json` · 23 bytes · message matches: '{"message":"Not Found"}'

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): the error uses the SDMX-JSON errors[] envelope — **fails**.

- *deviation — unknown version*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/9.9
  ```

  Observed: `404` · `application/json` · 23 bytes · message matches: '{"message":"Not Found"}'

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): the error uses the SDMX-JSON errors[] envelope — **fails**.

- *deviation — an asOf before the data existed produces the same 404*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?asOf=2019-01-01T00:00:00Z'
  ```

  Observed: `404` · `application/json` · 23 bytes · message matches: '{"message":"Not Found"}'

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): the error uses the SDMX-JSON errors[] envelope — **fails**.

- *control — an asOf after the first publication returns the data*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?asOf=2026-11-01T00:00:00Z'
  ```

  Observed: `200` · `application/json` · 15,885 bytes · observations: 97

  SDMX (extension): asOf returns the data as published at that instant — holds.

**Impact.** A client cannot report which part of its request was wrong.

**Suggested fix.** Return an SDMX-JSON error naming what was not found — the artefact, or data as of the instant asked for.

<a id="d-47"></a>

### D-47 — the SDMX-JSON 1.0 payload shape is served unlabelled

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-47)

**What happens.** `Accept: application/vnd.sdmx.data+json;version=1.0.0` switches `/data` to the SDMX-JSON 1.0 shape (`data.structure`, one object, instead of `data.structures[]`), but the response is still labelled `application/json` — no header reveals which shape was sent.

**What the standard requires.** The response `Content-Type` identifies the format version served.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *control — the 2.0.0 payload shape*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+json;version=2.0.0' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · data shape: structures

  SDMX (normative): version 2.0.0 is served in the 2.0 shape — holds.

- *deviation — the 1.0 shape, served with the same Content-Type*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+json;version=1.0.0' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,181 bytes · data shape: structure

  SDMX (normative): the 1.0 shape is labelled version=1.0.0 — **fails**.

**Impact.** Clients must sniff `data.structures` vs `data.structure`.

**Suggested fix.** Label each shape with its SDMX media type and version.

<a id="d-49"></a>

### D-49 — an empty availability result emits a schema-invalid message

**Severity:** breaking · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-49)

**What happens.** An availability query that matches nothing returns each coded dimension with `"values": []`, which SDMX-JSON 2.0.0 forbids (`minItems: 1`). A validating client rejects a legitimate "no data" answer.

**What the standard requires.** `CubeRegionKeyType.values` has `minItems: 1`.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — an empty availability result violates the schema*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A
  ```

  Observed: `200` · `application/json` · 1,185 bytes · schema valid: 3 violation(s), e.g. $.data.dataConstraints[0].cubeRegions[0].keyValues[1].values: [] should be non-empty · json path: len(data.dataConstraints[0].cubeRegions[0].keyValues[1].values)=0

  SDMX (normative): an empty availability result has no empty values arrays (validates against SDMX-JSON 2.0.0) — **fails**.

**Impact.** Strict clients fail on empty results.

**Suggested fix.** Omit the `keyValues` entries (or the cube region) when there is nothing available, or answer `204`.

<a id="d-50"></a>

### D-50 — `/availability` alone rejects trailing-segment omission

**Severity:** breaking · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-50)

**What happens.** `/data` and `/structure` accept a path whose trailing segments are omitted; `/availability` refuses it with `501` and a message that lists `*` as an accepted context — while D-15 shows `*` is refused when sent.

**What the standard requires.** "Default values do not need to be supplied if they are the last element in the path", and every availability path parameter defaults to `*`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *control — /data accepts the omission*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1
  ```

  Observed: `200` · `application/json` · 15,839 bytes · observations: 97

  SDMX (normative): /data accepts omitted trailing segments — holds.

- *control — /structure accepts the omission*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure
  ```

  Observed: `200` · `application/json` · 8,542,366 bytes · json path: len(data.dataflows)=8

  SDMX (normative): /structure accepts omitted trailing segments — holds.

- *deviation — /availability alone refuses it*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability
  ```

  Observed: `501` · `application/json` · 109 bytes · message matches: "'context' param must be one or many of"

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (normative): /availability accepts omitted trailing segments — **fails**.

**Impact.** Generic clients that build the shortest valid URL fail on one resource only.

**Suggested fix.** Default omitted availability segments to `*` (or to `dataflow` for the context).

<a id="d-51"></a>

### D-51 — `/data` defaults to flat packaging where the standard defaults to the time dimension

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-51)

**What happens.** Without `dimensionAtObservation`, `/data` answers in the flat (`AllDimensions`) packaging, although every DSD on QA has a time dimension.

**What the standard requires.** "In case this parameter is not set, the service is expected to default to TimeDimension, if the data structure definition has one."

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *deviation — the default packaging is flat*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 15,855 bytes · observations: 97 · series: 0

  SDMX (recommended): the default packaging is by the time dimension — **fails**.

- *control — the standard default, requested explicitly*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=TIME_PERIOD'
  ```

  Observed: `200` · `application/json` · 16,228 bytes · series: 26

  SDMX (normative): TIME_PERIOD packaging gives one series per key — holds.

**Impact.** Clients expecting time series get a flat message with no signal.

**Suggested fix.** Default to the time dimension, or document the flat default.

<a id="d-52"></a>

### D-52 — `updatedAfter` switches the dataset action to `Merge`, which SDMX 3.0 does not define

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-52)

**What happens.** With `updatedAfter`, the data set `action` becomes `Merge` (CSV `ACTION` `M`), a value SDMX-JSON 2.0.0 does not define; without it, `Information` (`I`).

**What the standard requires.** `dataSets[].action` ∈ `Information | Append | Replace | Delete` (2.0.0).

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json> · <https://github.com/sdmx-twg/sdmx-csv/blob/v2.0.0/data-message/docs/sdmx-csv-field-guide.md>

**Reproduce.**

- *control — action without updatedAfter*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · action: Information

  SDMX (normative): the action is a 2.0.0 value — holds.

- *deviation — updatedAfter switches it to Merge*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2020-01-01T00:00:00Z&limit=1'
  ```

  Observed: `200` · `application/json` · 5,216 bytes · action: Merge · schema valid: 1 violation(s), e.g. $.data.dataSets[0].action: 'Merge' is not one of ['Information', 'Append', 'Replace', 'Delete']

  SDMX (normative): the action is a 2.0.0 value — **fails**.

- *control — the same contrast in CSV*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · action: I

  SDMX (normative): the CSV action is a 2.0 value — holds.

- *deviation — CSV ACTION becomes M*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&updatedAfter=2020-01-01T00:00:00Z'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · action: M

  SDMX (normative): the CSV action is a 2.0 value — **fails**.

**Impact.** Validating clients reject every incremental query; others misread `M`.

**Suggested fix.** Use `Replace` (or `Information`) under SDMX 3.0 media types; reserve `Merge` for 3.1.

<a id="d-53"></a>

### D-53 — `SOURCE` is declared a dataflow-level attribute but varies per observation

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-53)

**What happens.** MILLED_RICE's DSD attaches `SOURCE` at **dataflow** level (one value for the whole dataflow), but the data carries four different values, one per year.

**What the standard requires.** An attribute's `attributeRelationship` fixes where — and how often — its value attaches.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *control — the DSD says SOURCE is dataflow-level*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/datastructure/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 2,795 bytes · json path: data.dataStructures[0].dataStructureComponents.attributeList.attributes[0].attributeRelationship.dataflow found=True

- *deviation — but it varies per observation*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · csv distinct: {'SOURCE': 4}

  SDMX (normative): a dataflow-level attribute has one value — **fails**.

**Impact.** A client honouring the DSD keeps one value and silently discards three (pysdmx does).

**Suggested fix.** Attach `SOURCE` at observation level in the DSD, or load a single value.

<a id="d-55"></a>

### D-55 — the gateway WAF blocks some valid SDMX wildcard queries with an HTML `403`

**Severity:** breaking · **Resource:** `/data`, `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-55)

**What happens.** The Cloudflare WAF in front of the service blocks some valid SDMX queries with `403` and a 25 KB HTML page titled "Request Blocked by WAF". Blocked (2026-10-19): `/data/dataflow/*/*/*`, `/availability/dataflow/*/*/*`, and every `/availability/dataflow/TN1/MILLED_RICE/1.0/*.*.*/{componentId}` — the shape of the as-built documentation's `availability-by-component` example, which therefore uses the key `*` instead (still blocked on 2026-11-20). Equivalent forms pass: `/structure/dataflow/*/*/*`, `/availability/…/1.0/*/REF_AREA`, and the 10-part `*.*.*.*.*.*.*.*.*.*/INDICATOR` on LABOR.

**What the standard requires.** `*` is the SDMX wildcard for any path parameter and for each key part; `/availability/{context}/{agencyID}/{resourceID}/{version}/{key}/{componentId}` is a standard shape. An HTML page is not an SDMX error.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *deviation — three wildcard segments on /data are blocked*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/*/*/*?limit=1'
  ```

  Observed: `403` · `text/html` · 25,493 bytes · message matches: 'Request Blocked by WAF'

  ```text
  HTML page "Request Blocked by WAF" · Server: cloudflare · CF-RAY: a61075d4fb28dc78-FRA
  ```

  SDMX (normative): a wildcarded data query reaches the service — **fails**.

- *deviation — the availability-by-component example is blocked*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*.*.*/REF_AREA'
  ```

  Observed: `403` · `text/html` · 25,493 bytes · message matches: 'Request Blocked by WAF'

  ```text
  HTML page "Request Blocked by WAF" · Server: cloudflare · CF-RAY: a61075d9cc60d21b-FRA
  ```

  SDMX (normative): availability by key and component reaches the service — **fails**.

- *deviation — three wildcard segments on /availability are blocked*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/*/*/*'
  ```

  Observed: `403` · `text/html` · 25,493 bytes · message matches: 'Request Blocked by WAF'

  ```text
  HTML page "Request Blocked by WAF" · Server: cloudflare · CF-RAY: a61075de6fbf4db6-FRA
  ```

  SDMX (normative): a wildcarded availability query reaches the service — **fails**.

- *control — the equivalent single-\* key passes*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*/REF_AREA'
  ```

  Observed: `200` · `application/json` · 1,254 bytes

  SDMX (normative): availability by component reaches the service — holds.

- *control — three wildcard segments on /structure pass*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/*/*/*'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 3,852 bytes · json path: len(data.dataflows)=8

  SDMX (normative): a wildcarded structure query reaches the service — holds.

**Impact.** Standard wildcard queries fail for every client, with a body no SDMX client can parse. The blocking is pattern-based, so it looks random to users.

**Suggested fix.** For the infrastructure team: find the managed WAF rule matching these URLs (the `CF-RAY` ids in the evidence identify the events) and exempt the SDMX path grammar under `/disseminate/sdmx/`, or tune the rule.

<a id="d-56"></a>

### D-56 — `/structure` refuses most SDMX 3.0 artefact types as "not an artefact name"

**Severity:** breaking · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-56)

**What happens.** `/structure` answers 20 of the 34 SDMX 3.0 artefact types with `400 resource "…" is not an artefact name` — among them `metadataflow`, `valuelist` and `structuremap`. It serves the service's constraints only as `contentconstraint`, the SDMX 2.1 name: `dataconstraint`, the 3.0 name, answers `404` as if there were none (a `400` until 2026-11-26). Unsupported types get three different answers: `400` (20 types), `404` (`hierarchy`, `hierarchyassociation`, `dataproviderscheme`, `provisionagreement`, `dataconstraint`) and `501` (`rulesetscheme`).

**What the standard requires.** The artefact type is one of 34 values including `dataconstraint` (not `contentconstraint`). "All SDMX web services should implement all the standard interfaces, even if their only function is to return" `501`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/structures.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *deviation — dataconstraint (SDMX 3.0) returns none of the constraints*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataconstraint
  ```

  Observed: `404` · `application/json` · 23 bytes · message matches: '{"message":"Not Found"}'

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): dataconstraint returns the data constraints — **fails**.

- *control — contentconstraint (SDMX 2.1) is accepted*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/contentconstraint
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 48,529 bytes · json path: data.contentConstraints found=True

- *deviation — metadataflow is not an artefact name*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/metadataflow
  ```

  Observed: `400` · `application/json` · 63 bytes · message matches: 'is not an artefact name'

  ```text
  {"message":"resource \"metadataflow\" is not an artefact name"}
  ```

  SDMX (normative): a standard artefact type is never 'not an artefact name' — **fails**.

- *deviation — valuelist is not an artefact name*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/valuelist
  ```

  Observed: `400` · `application/json` · 60 bytes · message matches: 'is not an artefact name'

  ```text
  {"message":"resource \"valuelist\" is not an artefact name"}
  ```

  SDMX (normative): a standard artefact type is never 'not an artefact name' — **fails**.

- *deviation — structuremap is not an artefact name*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/structuremap
  ```

  Observed: `400` · `application/json` · 63 bytes · message matches: 'is not an artefact name'

  ```text
  {"message":"resource \"structuremap\" is not an artefact name"}
  ```

  SDMX (normative): a standard artefact type is never 'not an artefact name' — **fails**.

- *control — hierarchy is recognised (none exist)*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/hierarchy
  ```

  Observed: `404` · `application/json` · 23 bytes

  ```text
  {"message":"Not Found"}
  ```

  SDMX (normative): a supported type with no artefacts is not found — holds.

- *control — rulesetscheme is declared not implemented*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/rulesetscheme
  ```

  Observed: `501` · `application/json` · 81 bytes

  ```text
  {"message":"Structure query for resource \"rulesetscheme\" not yet implemented!"}
  ```

  SDMX (normative): an unimplemented type is a 501 — holds.

- *control — an invented type is rejected*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/bogustype
  ```

  Observed: `400` · `application/json` · 60 bytes

  ```text
  {"message":"resource \"bogustype\" is not an artefact name"}
  ```

  SDMX (normative): a type outside the enum is a 400 — holds.

**Impact.** An SDMX 3.0 client cannot retrieve the service's constraints by their 3.0 name, and cannot tell "not implemented" from "no such artefact" from "invalid request".

**Suggested fix.** Map `dataconstraint` to the stored constraints (and return them under `dataConstraints`, see D-40); answer `404`/`204` for supported types with no artefacts and `501` for unsupported ones — never "not an artefact name" for a standard type.

<a id="d-57"></a>

### D-57 — `limit` counts per data set across dataflows, and is refused on a wildcarded context

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-57)

**What happens.** On a query spanning several dataflows, `limit` is applied **per data set**: `/data/dataflow/WB.DEC?limit=1` returns two observations, one per dataflow. With the context wildcarded — bare `/data?limit=1` — the request is refused: `400 {"message":"Cannot use range data requests with many contexts"}`.

**What the standard requires.** SDMX-REST 2.2: `limit` is "the maximum number of observations (or series keys) to be returned" — for the response, not per data set.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.2.0/doc/data.md>

**Reproduce.**

- *deviation — limit=1 returns one row per dataflow*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC?limit=1'
  ```

  Observed: `200` · `application/json` · 12,954 bytes · observations per dataset: [1, 1]

  SDMX (extension): limit bounds the whole response — **fails**.

- *deviation — limit is refused on a wildcarded context*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data?limit=1'
  ```

  Observed: `400` · `application/json` · 63 bytes · message matches: 'Cannot use range data requests with many contexts'

  ```text
  {"message":"Cannot use range data requests with many contexts"}
  ```

  SDMX (extension): limit works on a query of any context — **fails**.

**Impact.** A client paging a multi-dataflow query receives up to `limit × N` rows and cannot tell where the next page starts; cross-context queries cannot be paged at all, and unpaged they hit D-54.

**Suggested fix.** Count `limit`/`offset` across the whole response, and support it for every context.

<a id="d-60"></a>

### D-60 — availability constraint ids for the WB.DEC dataflows are not valid SDMX ids

**Severity:** breaking · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-60)

**What happens.** The availability constraints of both WB.DEC dataflows have ids that are not valid SDMX identifiers. POPULATION's, `WDI POPULATION TEST_CONSTRAINTS`, contains spaces, derived from the internal dataset's free-text name (`"WDI POPULATION TEST"`). LABOR's was `TEST - DF_WDI_CONSTRAINTS` until 2026-11; it is now `WB.DEC_DF_WDI_LABOR(1.0)_CONSTRAINTS`, derived from the dataflow's reference — but `.` and parentheses are not IDType characters either. MILLED_RICE's constraint id is valid.

**What the standard requires.** Artefact ids are SDMX `IDType`: `^[A-Za-z0-9_@$-]+$`. Both responses fail SDMX-JSON 2.0.0 validation on that pattern.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *control — MILLED_RICE's constraint id is valid*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · schema valid: 0 violation(s)

  SDMX (normative): the availability message validates — holds.

- *deviation — LABOR's constraint id contains a dot and parentheses*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/WB.DEC/DF_WDI_LABOR/1.0
  ```

  Observed: `200` · `application/json` · 2,808 bytes · schema valid: 1 violation(s), e.g. $.data.dataConstraints[0].id: 'WB.DEC_DF_WDI_LABOR(1.0)_CONSTRAINTS' does not match '^[A-Za-z0-9_@$-]+$' · json path: data.dataConstraints[0].id="WB.DEC_DF_WDI_LABOR(1.0)_CONSTRAINTS"

  SDMX (normative): the constraint id is an SDMX IDType (the message validates) — **fails**.

- *deviation — POPULATION's constraint id contains spaces*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/WB.DEC/DF_WDI_POPULATION/1.0
  ```

  Observed: `200` · `application/json` · 3,217 bytes · schema valid: 1 violation(s), e.g. $.data.dataConstraints[0].id: 'WDI POPULATION TEST_CONSTRAINTS' does not match '^[A-Za-z0-9_@$-]+$' · json path: data.dataConstraints[0].id="WDI POPULATION TEST_CONSTRAINTS"

  SDMX (normative): the constraint id is an SDMX IDType (the message validates) — **fails**.

**Impact.** Validating clients reject the whole availability answer for these flows; the id cannot be used in a URL or a URN without escaping.

**Suggested fix.** Derive constraint ids from SDMX identifiers (agency, dataflow id, version), never from display names.

<a id="d-61"></a>

### D-61 — an empty `updatedAfter` result is a schema-invalid data message

**Severity:** breaking · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-61)

**What happens.** An `updatedAfter` query with nothing to report returns `200` with `"dataSets": []` and a structure whose own `dataSets` index list is empty, which SDMX-JSON 2.0.0 forbids (`structures[].dataSets` has `minItems: 1`).

**What the standard requires.** Each structure in a data message lists at least one data set; an empty result should be `204` (see D-19).

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *control — an empty key result is schema-valid*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A
  ```

  Observed: `200` · `application/json` · 1,507 bytes · schema valid: 0 violation(s)

  SDMX (normative): an empty data message validates — holds.

- *deviation — nothing updated since 2030 is schema-invalid*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z'
  ```

  Observed: `200` · `application/json` · 1,116 bytes · schema valid: 1 violation(s), e.g. $.data.structures[0].dataSets: [] should be non-empty · json path: len(data.structures[0].dataSets)=0

  SDMX (normative): an empty incremental answer has no empty dataSets list (validates, or is a 204) — **fails**.

**Impact.** Validating clients reject the "nothing changed" answer to every incremental poll.

**Suggested fix.** Answer `204`, or emit one empty data set referenced by the structure.

<a id="d-63"></a>

### D-63 — the gateway WAF blocks `PUT`, `PATCH` and `DELETE` under `/structure` with an HTML `403`

**Severity:** breaking · **Resource:** `/structure` · **This run:** skipped — needs a token (`make api-probe-writes`) · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-63)

**What happens.** The Cloudflare WAF in front of the service answers every `PUT`, `PATCH` and `DELETE` under `/structure` itself, with `403` and the same 25 KB HTML page "Request Blocked by WAF" as D-55 (2026-11-09). A `DELETE` was blocked whatever the credentials: none, a bare `Bearer`, another scheme, a wrong token or the valid one. Only `POST` reaches the service.

**What the standard requires.** SDMX-REST v2.0.0 replaces an artefact with `PUT` and deletes one with `DELETE`, both on `/structure/{artefactType}/{agencyID}/{resourceID}/{version}`. A write without credentials is the service's to refuse, with `401`. An HTML page is not an SDMX error.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2>

**Reproduce.**

- *deviation — DELETE without a token is blocked by the gateway*

  ```bash
  (not run)
  ```

- *deviation — PUT without a token is blocked by the gateway*

  ```bash
  (not run)
  ```

- *deviation — PATCH without a token is blocked by the gateway*

  ```bash
  (not run)
  ```

- *deviation — a PUT with the API key is blocked by the gateway*

  ```bash
  (not run)
  ```

- *deviation — a DELETE with the API key is blocked by the gateway*

  ```bash
  (not run)
  ```

**Impact.** No artefact can be replaced or deleted through this host, so structure maintenance cannot be used or tested beyond `POST`, and a client cannot clean up after itself. The body is not an SDMX error.

**Suggested fix.** For the infrastructure team, as for D-55: exempt `PUT` and `DELETE` under `/disseminate/sdmx/structure/` from the managed WAF rule (the `CF-RAY` ids in the register identify the events), and let the service authenticate them.

<a id="d-65"></a>

### D-65 — a structure submission is read only when labelled `application/json`; under its SDMX media type the body is ignored

**Severity:** breaking · **Resource:** `/structure` · **This run:** skipped — needs a token (`make api-probe-writes`) · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-65)

**What happens.** With the API key, a structure submission is read only when it is labelled `application/json`. Labelled with its own SDMX media type — `application/vnd.sdmx.structure+json; version=2.0.0`, or SDMX-ML 3.0's `application/vnd.sdmx.structure+xml; version=3.0.0` — the body is ignored, and the service answers `400 {"message":"Wrong empty message"}` whatever it holds. The same id-less codelist labelled `application/json` is read and refused with `400 {"message":"id cannot be null"}` (2026-11-11). A valid codelist labelled with the SDMX-JSON type got the same "Wrong empty message".

**What the standard requires.** SDMX-REST v2.0.0: a client submitting structures "MUST set the `Content-type` header according to the format of the submitted Artefact(s)" (doc/maintenance.md), and the SDMX-JSON 2.0.0 format is `application/vnd.sdmx.structure+json;version=2.0.0`. A body in a format the server does not read is refused with `415 Unsupported Media Type` (RFC 9110 §15.5.16), not with a `400` that calls it empty.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.16>

**Reproduce.**

- *deviation — a keyed submit labelled SDMX-JSON is not read*

  ```bash
  (not run)
  ```

- *deviation — the same codelist in SDMX-ML 3.0 is not read*

  ```bash
  (not run)
  ```

**Impact.** Every SDMX client that labels its submission correctly fails, with an error that blames the message rather than the label. A client must send SDMX-JSON as `application/json` to be read. Whether SDMX-ML is read under any label is unknown.

**Suggested fix.** Read the SDMX media types: the responses carry `X-Powered-By: Express`, and Express's JSON parser reads only `application/json` unless told otherwise (`express.json({type: ['application/json', 'application/*+json']})`). Answer a format the service does not read with `415`.

<a id="d-68"></a>

### D-68 — `/structure` answers an SDMX-ML `Accept` header with a plain-text `500`

**Severity:** breaking · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-68)

**What happens.** `/structure` answers an SDMX-ML `Accept` header — any of `application/vnd.sdmx.structure+xml` with `version=3.0.0`, `2.1` or no version — with `500`, `text/plain`, `Internal Server Error`, on every artefact type tried (2026-11-20). The same query asking for SDMX-JSON gets `200`.

**What the standard requires.** SDMX-REST v2.0.0 selects a structure format by content negotiation and lists SDMX-ML 3.0 among the structure formats; a format the service does not produce is refused with `406 Not Acceptable` (doc/status.md), and a `500` is for failures no other status describes.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/structures.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *deviation — an SDMX-ML 3.0 Accept gets a plain-text 500*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.structure+xml;version=3.0.0' https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `500` · `text/plain` · 21 bytes · message matches: 'Internal Server Error'

  ```text
  Internal Server Error
  ```

  SDMX (normative): a structure format the service does not produce is refused with 406 — **fails**.

- *control — an SDMX-JSON 2.0.0 Accept gets the structure*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.structure+json;version=2.0.0' https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes

  SDMX (normative): an SDMX-JSON structure query is answered — holds.

**Impact.** A client that asks for SDMX-ML gets a server error that says nothing about the format, and must fall back to SDMX-JSON by trial.

**Suggested fix.** Serve SDMX-ML structures, or answer an unsupported structure format with `406`.

## Unimplemented issues

Standard surface that is absent. Honest, but incomplete.

<a id="d-01"></a>

### D-01 — `/schema` is not implemented

**Severity:** unimplemented · **Resource:** `/schema` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-01)

**What happens.** Every `/schema` request returns `501 {"message":"schema query not yet implemented!"}`. No validation rules for a dataflow, DSD or provision agreement can be obtained from the service.

**What the standard requires.** SDMX-REST defines `/schema/{context}/{agencyID}/{resourceID}/{version}` to return the schema (the validation rules) that apply in a context. `501` is the sanctioned answer for an interface that is not yet implemented, so this is a gap in coverage rather than a violation.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/schema.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *deviation — /schema is not implemented*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/schema/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `501` · `application/json` · 47 bytes · message matches: 'schema query not yet implemented'

  ```text
  {"message":"schema query not yet implemented!"}
  ```

  SDMX (recommended): /schema returns the schema for the context — **fails**.

**Impact.** Clients cannot validate data against the service's own constraints before submission or after retrieval.

**Suggested fix.** Implement `/schema` for the `dataflow` context at least.

<a id="d-02"></a>

### D-02 — `/metadata/{context}/…` is an undocumented alias of `/availability`

**Severity:** unimplemented · **Resource:** `/metadata` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-02)

**What happens.** `/metadata/dataflow/{agency}/{id}/{version}` — a path shape SDMX does not define — returns `200` with a data **constraint** that is identical to the `/availability` answer (once the per-request `meta` block is removed). It never returns reference metadata.

**What the standard requires.** The `/metadata` resource returns reference metadata (`metadataSets`) through three path shapes: `/metadata/metadataset/…`, `/metadata/metadataflow/…` and `/metadata/structure/…`. A query that does not comply with the REST API is a `400`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/metadata.md> · <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md>

**Reproduce.**

- *control — /availability*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · json path: len(data.dataConstraints)=1

  SDMX (normative): /availability returns a data constraint — holds.

- *deviation — /metadata returns the same thing*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/metadata/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,482 bytes · json path: len(data.dataConstraints)=1

  SDMX (normative): a non-standard /metadata path is rejected, not answered with a constraint — **fails**.

**Impact.** A client asking for metadata receives a well-formed `200` that answers a different question. Nothing in the response signals the substitution.

**Suggested fix.** Remove the alias (answer `400`), and route `/metadata/structure/…` and `/metadata/metadataflow/…` to a reference-metadata implementation, or `501` until one exists (see D-03).

<a id="d-03"></a>

### D-03 — the normative `/metadata` shapes are unroutable

**Severity:** unimplemented · **Resource:** `/metadata` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-03)

**What happens.** The three standard `/metadata` path shapes all return `501` with the message `'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']` — the router reads the second path segment as a data `{context}`, so the message describes a different resource.

**What the standard requires.** `/metadata/metadataset/{providerID}/{metadatasetID}/{version}`, `/metadata/metadataflow/{flowAgencyID}/{flowID}/{flowVersion}/{providerRef}` and `/metadata/structure/{artefactType}/{agencyID}/{resourceID}/{version}`. `501` is acceptable for an unimplemented interface, but not with an error that misdescribes the request.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/metadata.md>

**Reproduce.**

- *deviation — /metadata/structure/... is unroutable*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/metadata/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `501` · `application/json` · 109 bytes · message matches: "'context' param must be"

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (recommended): /metadata/structure/... is routed (200, 204 or 404) — **fails**.

- *deviation — /metadata/metadataflow/... is unroutable*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/metadata/metadataflow/TN1/MILLED_RICE/1.0/TN1
  ```

  Observed: `501` · `application/json` · 109 bytes · message matches: "'context' param must be"

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (recommended): /metadata/metadataflow/... is routed (200, 204 or 404) — **fails**.

- *deviation — /metadata/metadataset/... is unroutable*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/metadata/metadataset/TN1/MILLED_RICE/1.0
  ```

  Observed: `501` · `application/json` · 109 bytes · message matches: "'context' param must be"

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (recommended): /metadata/metadataset/... is routed (200, 204 or 404) — **fails**.

**Impact.** No reference metadata is obtainable; the error misleads whoever debugs it.

**Suggested fix.** Route the three shapes. Until reference metadata exists, answer `501` with a message that says so.

<a id="d-15"></a>

### D-15 — `/availability` supports only the `dataflow` context, but advertises three

**Severity:** unimplemented · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-15)

**What happens.** `/availability` supports only the `dataflow` context: `/availability/datastructure/…` returns `501 'context' param must be 'dataflow' other values not yet supported`, while the error for a missing context lists `datastructure`, `provisionagreement` and `*` as acceptable.

**What the standard requires.** The availability context is one of `datastructure`, `dataflow`, `provisionagreement` (default `*`). `501` is acceptable for an unimplemented context, but the two messages contradict each other.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *deviation — /availability supports only dataflow*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/datastructure/TN1/MILLED_RICE/1.0
  ```

  Observed: `501` · `application/json` · 79 bytes · message matches: "must be 'dataflow' other values not yet supported"

  ```text
  {"message":"'context' param must be 'dataflow' other values not yet supported"}
  ```

  SDMX (recommended): availability by datastructure is implemented — **fails**.

- *deviation — omitting the context advertises three more values*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability
  ```

  Observed: `501` · `application/json` · 109 bytes · message matches: "'datastructure', 'dataflow', 'provisionagreement', '*'"

  ```text
  {"message":"'context' param must be one or many of ['datastructure', 'dataflow', 'provisionagreement', '*']"}
  ```

  SDMX (normative): availability with every segment omitted defaults to * — **fails**.

**Impact.** Clients working by DSD or provision agreement cannot use availability.

**Suggested fix.** Implement the other contexts, or make the two error messages agree.

<a id="d-17"></a>

### D-17 — `/availability?updatedAfter=` is format-validated then ignored

**Severity:** unimplemented · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-17)

**What happens.** `/availability?updatedAfter=` is validated (a bad date gets `406`) and then **ignored**: a cut-off in the future (2030) returns the full availability — `obs_count "97"`, all 26 codes, 2014–2017.

**What the standard requires.** With `updatedAfter`, availability "should only include the dimension values for the data that have changed since that point in time".

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *control — availability baseline*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · json path: data.dataConstraints[0].annotations[0].title="97"

  SDMX (normative): availability reports 97 observations — holds.

- *deviation — a future updatedAfter changes nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z'
  ```

  Observed: `200` · `application/json` · 1,524 bytes · json path: data.dataConstraints[0].annotations[0].title="97"

  SDMX (normative): nothing changed after 2030, so nothing is reported — **fails**.

- *control — the format is validated*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=bogus'
  ```

  Observed: `406` · `application/json` · 51 bytes · json valid: valid JSON

  ```text
  {"message":"Invalid date 'bogus' for updatedAfter"}
  ```

  SDMX (normative): a malformed updatedAfter is rejected — holds.

**Impact.** Incremental availability checks always report everything as changed.

**Suggested fix.** Apply the same `updatedAfter` filter `/data` already applies correctly.

<a id="d-30"></a>

### D-30 — `/availability?references=` accepts only `none`

**Severity:** unimplemented · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-30)

**What happens.** `/availability?references=` accepts only `none`; every other value gets `400 references query parameter only supports values 'none'!`.

**What the standard requires.** Availability `references` takes `codelist`, `datastructure`, `conceptscheme`, `dataflow`, `dataproviderscheme`, `none`, `all`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *control — references=none*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?references=none'
  ```

  Observed: `200` · `application/json` · 1,502 bytes

  SDMX (normative): references=none is accepted — holds.

- *deviation — every other value is refused*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `400` · `application/json` · 69 bytes · message matches: "only supports values 'none'"

  ```text
  {"message":"references query parameter only supports values 'none'!"}
  ```

  SDMX (recommended): references=all returns the referenced structures — **fails**.

**Impact.** Resolving available codes to labels always needs a second `/structure` round trip.

**Suggested fix.** Implement `references` (at least `codelist` and `all`).

## Cosmetic issues

Wrong, but harmless once known.

<a id="d-06"></a>

### D-06 — `dimensionAtObservation=AllDimensions` has five undocumented side effects

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-06)

**What happens.** Sending `dimensionAtObservation=AllDimensions` explicitly — which only restates the flat default (D-51) — switches the server to another code path: `sort` starts working, a `Content-Range` header appears (absent without it since 2026-11-26, when it carried a total of `undefined`), `limit=0` changes from `200` to `206`, dimension values come in storage order instead of sorted order, and the binary formats work: without it, `format=parquet`, `arrow`, `arrowstream` and `protobuf` answer `406 {"message":"Unknown dimension at observation \"undefined\" param!"}` (2026-11-27).

**What the standard requires.** A parameter set to its effective default must not change the response.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/data.md>

**Reproduce.**

- *deviation — sort alone is refused*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA'
  ```

  Observed: `406` · `application/json` · 65 bytes

  ```text
  { message: sort query param is not supported to extract series! }
  ```

  SDMX (extension): sort works without restating the default packaging — **fails**.

- *control — sort works once AllDimensions is set*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?sort=REF_AREA&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/json` · 15,906 bytes · observations: 97

  SDMX (extension): sort is honoured — holds.

- *deviation — limit=0 alone*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=0'
  ```

  Observed: `200` · `application/json` · 1,497 bytes · header: Content-Range: absent

  SDMX (recommended): limit=0 behaves the same with or without the default packaging restated — **fails**.

- *deviation — limit=0 with AllDimensions*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=0&dimensionAtObservation=AllDimensions'
  ```

  Observed: `206` · `application/json` · 1,534 bytes · header: Content-Range: values 0--1/97

  SDMX (recommended): limit=0 behaves the same with or without the default packaging restated — **fails**.

- *deviation — a binary format without dimensionAtObservation is refused*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=parquet'
  ```

  Observed: `406` · `application/json` · 67 bytes · message matches: 'Unknown dimension at observation \\"undefined'

  ```text
  {"message":"Unknown dimension at observation \"undefined\" param!"}
  ```

  SDMX (recommended): format=parquet works with the default packaging, as with it restated — **fails**.

**Impact.** Responses differ for requests that mean the same thing.

**Suggested fix.** Normalise the parameter (absent ≡ `AllDimensions` today) before choosing the handler.

<a id="d-16"></a>

### D-16 — `formatVersion` is accepted and ignored

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-16)

**What happens.** `formatVersion` is accepted and ignored: `format=csv&formatVersion=1.0.0` returns byte-for-byte the same CSV as `format=csv`.

**What the standard requires.** `format`/`formatVersion` are a documented but non-normative SDMX extension, so this is an extension defect.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/extend.md>

**Reproduce.**

- *control — CSV without formatVersion*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · observations: 97

  SDMX (extension): format=csv returns SDMX-CSV — holds.

- *deviation — formatVersion is accepted and ignored*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&formatVersion=1.0.0'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · message matches: 'STRUCTURE,STRUCTURE_ID,ACTION,'

  SDMX (extension): formatVersion=1.0.0 yields SDMX-CSV 1.0 (no STRUCTURE columns) or 406 — **fails**.

**Impact.** A client asking for an older CSV version gets the current one without notice.

**Suggested fix.** Honour `formatVersion`, or answer `406` for versions not offered.

<a id="d-26"></a>

### D-26 — the wildcard `/structure/*/*/*/*` loses the SDMX media type

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-26)

**What happens.** Single-type structure queries are labelled `application/vnd.sdmx.structure+json;version=2.0.0`, but the wildcard query `/structure/*/*/*/*` (1.4 MB, every structure) is labelled bare `application/json`.

**What the standard requires.** SDMX-JSON structure messages carry their SDMX media type.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/structures.md>

**Reproduce.**

- *control — a single-type structure query*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes

  SDMX (normative): structure is labelled with its SDMX media type — holds.

- *deviation — the wildcard query loses the SDMX type*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/*/*/*/*'
  ```

  Observed: `200` · `application/json` · 9,606,946 bytes

  SDMX (normative): a wildcard structure query keeps the SDMX media type — **fails**.

**Impact.** Media-type dispatch fails on precisely the query that returns everything.

**Suggested fix.** Use the same response path (and media type) for wildcard queries.

<a id="d-27"></a>

### D-27 — `/availability` never returns an SDMX media type

**Severity:** cosmetic · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-27)

**What happens.** `/availability` always answers bare `application/json`.

**What the standard requires.** Availability returns a data constraint, i.e. a structure message: `application/vnd.sdmx.structure+json;version=2.0.0`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/availability.md>

**Reproduce.**

- *deviation — /availability never sets an SDMX media type*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes

  SDMX (normative): availability is labelled as an SDMX structure message — **fails**.

**Impact.** Media-type dispatch cannot recognise availability answers.

**Suggested fix.** Set the structure media type on `/availability` responses.

<a id="d-29"></a>

### D-29 — `format=` answers a value it does not serve with JSON, silently

**Severity:** cosmetic · **Resource:** `/data`, `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-29)

**What happens.** `format=` serves every value the vendor documents — `json`, `csv`, `csvfile`, `csvfilewithlabels`, `parquet`, `arrow`, `arrowstream`, `protobuf` (2026-11-27) — and answers any other value with JSON and `200`: `xml`, a typo, and `csvdata`, the extension's own token for SDMX-CSV, on `/data` and, since 2026-11-20, `xml` on `/structure`. `jsondata` returns JSON without its SDMX media type. Unknown query parameters are ignored.

**What the standard requires.** `format=` is a documented non-normative extension, in which `jsondata` is the token for SDMX-JSON; a format the service does not serve should not be answered with a different one silently.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/extend.md>

**Reproduce.**

- *control — format=csv is implemented*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 10,302 bytes · header: Content-Disposition: attachment; filename=TN1_MILLED_RICE_1_0.csv

  SDMX (extension): format=csv returns SDMX-CSV — holds.

- *control — format=csvfilewithlabels adds label columns*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csvfilewithlabels'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 15,510 bytes · message matches: 'REF_AREA,Reference area'

- *control — format=parquet is Apache Parquet*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=parquet&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/vnd.apache.parquet` · 4,630 bytes

- *control — format=arrow is an Arrow file*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=arrow&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/vnd.apache.arrow` · 4,146 bytes

- *control — format=arrowstream is an Arrow stream*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=arrowstream&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/vnd.apache.arrow.stream` · 3,576 bytes

- *control — format=protobuf is protobuf*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=protobuf&dimensionAtObservation=AllDimensions'
  ```

  Observed: `200` · `application/protobuf` · 7,979 bytes

- *deviation — format=csvdata, the extension's own token, falls back to JSON*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csvdata'
  ```

  Observed: `200` · `application/json` · 15,870 bytes

  SDMX (extension): format=csvdata returns SDMX-CSV or is refused — **fails**.

- *deviation — format=xml silently falls back to JSON*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=xml'
  ```

  Observed: `200` · `application/json` · 15,866 bytes

  SDMX (extension): an unimplemented format is refused — **fails**.

- *deviation — format=xml on /structure falls back to SDMX-JSON too*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?format=xml'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 864 bytes

  SDMX (extension): an unimplemented format is refused — **fails**.

- *deviation — format=jsondata returns JSON without its SDMX media type*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=jsondata'
  ```

  Observed: `200` · `application/json` · 15,871 bytes

  SDMX (extension): format=jsondata is labelled as SDMX-JSON data or refused — **fails**.

- *deviation — an entirely unknown parameter is ignored*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?thisParameterDoesNotExist=1'
  ```

  Observed: `200` · `application/json` · 15,883 bytes · observations: 97

  SDMX (recommended): an unknown query parameter is reported — **fails**.

**Impact.** A client asking for XML parses JSON, or fails.

**Suggested fix.** Answer `406` (or `400`) for `format` values that are not served.

<a id="d-32"></a>

### D-32 — schema self-description is wrong on every response

**Severity:** cosmetic · **Resource:** `/data`, `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-32)

**What happens.** Schema self-description is wrong: `/data` declares SDMX-JSON **2.1** in `$schema` and a **2.0.0** schema in `meta.schema` in the same document; `/availability` points `meta.schema` at a **data** schema for a constraint body; and both `raw.githubusercontent.com` URLs are dead (`404`).

**What the standard requires.** `meta.schema` identifies the schema the message conforms to; the payloads conform to SDMX-JSON 2.0.0.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json> · <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — /data declares two schema versions at once*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · json path: $schema="https://json.sdmx.org/2.1/sdmx-json-data-schema.json"; meta.schema="https://raw.githubusercontent.com/sdmx-twg/sdmx-json/master/…

  SDMX (normative): the data message declares the 2.0.0 data schema — **fails**.

- *deviation — /availability sends a DATA schema for a CONSTRAINT body*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · json path: $schema found=False; meta.schema="https://raw.githubusercontent.com/sdmx-twg/sdmx-json/sdmx3.0.0/data-message/too

  SDMX (normative): a constraint message declares the structure schema — **fails**.

- *control — /structure is at least self-consistent*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes · json path: $schema="https://json.sdmx.org/2.1/sdmx-json-structure-schema.json"; meta.schema="https://raw.githubusercontent.com/sdmx-twg/sdmx-json/de…

**Impact.** No schema declaration on this API can be used to validate or version-detect.

**Suggested fix.** Declare one live 2.0.0 URL per message type (data vs structure), in both fields, on every endpoint.

<a id="d-34"></a>

### D-34 — `431` instead of `414` for an over-long URI

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-34)

**What happens.** A URI longer than about 7 900 characters gets `431 Request Header Fields Too Large` with an empty body and no `Content-Type` (re-measured 2026-10-19: a 7 914-character URL succeeds, 7 954 fails; the boundary moves by a few bytes because the limit applies to the whole header block).

**What the standard requires.** `414` (URI Too Long) is the code for an over-long request target.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.15>

**Reproduce.**

- *control — a 7 700-character value still succeeds*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
  ```

  Observed: `200` · `application/json` · 9,206 bytes

  SDMX (normative): a long but reasonable URI is served — holds.

- *deviation — an 8 000-character value returns 431, not 414*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
  ```

  Observed: `431` · 0 bytes

  SDMX (normative): an over-long URI is a 414 — **fails**.

**Impact.** Long `c[...]` filters (many codes) fail with a misleading code, and some HTTP clients (httpx) raise a protocol error instead of showing a status.

**Suggested fix.** Raise Node's `--max-http-header-size` (default 16 KiB; this looks like 8 KiB), and answer `414` with an error body above the limit.

<a id="d-35"></a>

### D-35 — sporadic empty responses

**Severity:** cosmetic · **Resource:** `/data` · **This run:** not observable in a single run · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-35)

**What happens.** Very occasionally a request gets an empty reply (no status line). An identical retry succeeds. Not reproducible on demand: one probe in about 285 in 2026-08; the runner counts these on every run.

**What the standard requires.** N/A — reliability, not conformance.

**Reproduce.**

- *retry probe — send this repeatedly*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes

**Impact.** Clients without a retry see a transport error.

**Suggested fix.** Check the proxy/keep-alive timeouts between the gateway and Node.

<a id="d-36"></a>

### D-36 — `meta.contentLanguages` echoes `Accept-Language`, not the payload's languages

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-36)

**What happens.** `meta.contentLanguages` echoes the request's `Accept-Language` — even a non-existent language `zz` — while every name in the payload stays English.

**What the standard requires.** SDMX-JSON defines `meta.contentLanguages` as the languages **used** in the message.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json>

**Reproduce.**

- *deviation — an invalid language is echoed back as content*

  ```bash
  curl -g -i -H 'Accept-Language: zz' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · json path: meta.contentLanguages=["zz"]; data.structures[0].names={"en": "Milled rice"}

  SDMX (normative): contentLanguages lists the languages actually used — **fails**.

**Impact.** A client trusting the field mislabels English text.

**Suggested fix.** Fill `contentLanguages` from the languages actually present in the payload.

<a id="d-37"></a>

### D-37 — conditional caching is impossible

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-37)

**What happens.** Conditional requests never succeed: every `/structure` response carries a fresh `ETag` because the hashed body contains a new `meta.id` and a millisecond `meta.prepared`, so `If-None-Match` never matches. `/data` sends no `ETag`; nothing sends `Cache-Control` or `Last-Modified`.

**What the standard requires.** SDMX-REST lists `304` for "no changes since the version specified by … `If-None-Match`". (A changing ETag for a changing body is correct HTTP; the problem is that the body changes on every request.)

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/status.md> · <https://www.rfc-editor.org/rfc/rfc9110#section-8.8.3>

**Reproduce.**

- *compare — send this twice and diff the ETag*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes · header: ETag: W/"355-Em/zK0CMGQ5059Zi95uyZz9eaz8"

**Integrity check API-HTTP-06** — **violated**: ETag 1 = W/"355-W4LZv134Xyf+/jZTavxVfIscHdc"; ETag 2 = W/"355-P9Gm0oCiyNCqelVhDXUO89zYluw"; If-None-Match with ETag 1 -> 200.

**Impact.** Every client re-downloads every structure, every time.

**Suggested fix.** Compute the ETag over the artefacts (excluding `meta`), and honour `If-None-Match`.

<a id="d-38"></a>

### D-38 — internal database identity is exposed

**Severity:** cosmetic · **Resource:** `/data`, `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-38)

**What happens.** Data and structure messages expose the backing store: `dataSets[].dataset` carries the MongoDB `_id` and an internal note (`"description": "JUST TO LOAD..."`), and constraint ids embed the `_id` (`CC_A_TN1_MILLED_RICE_1_0_DSET_6a5faf79562e8984711d9d52`). Two such constraints exist for MILLED_RICE, revealing two physical datasets.

**What the standard requires.** Not defined at any SDMX-JSON version (tolerated only by open objects).

**Reproduce.**

- *deviation — internal database ids in the data message*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · json path: data.dataSets[0].dataset._id found=True

  SDMX (recommended): no internal database ids on the wire — **fails**.

- *deviation — and embedded in constraint ids*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,863 bytes · json path: data.contentConstraints[0].id="CC_A_TN1_MILLED_RICE_1_0_DSET_69934b475aa3592669e4ca6d"

  SDMX (recommended): constraint ids carry no internal ids — **fails**.

**Impact.** Information disclosure; clients may start depending on internal ids.

**Suggested fix.** Remove `dataset` from the wire, and derive constraint ids from SDMX identifiers.

<a id="d-39"></a>

### D-39 — `isFinal` is not defined by SDMX-JSON 2.0.0

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-39)

**What happens.** Every maintainable artefact carries `isFinal`, which SDMX-JSON 2.0.0 does not define (SDMX 3.0 derives stability from the version string).

**What the standard requires.** Not defined in SDMX-JSON 2.0.0; rejected by 2.1's closed objects.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — isFinal is not defined by SDMX-JSON 2.0.0*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes · json path: data.dataflows[0].isFinal found=True

  SDMX (recommended): no isFinal on SDMX-JSON 2.0.0 artefacts — **fails**.

**Impact.** Breaks SDMX-JSON 2.1 validation on the next upgrade.

**Suggested fix.** Drop `isFinal`, or express stability through the semantic version.

<a id="d-40"></a>

### D-40 — `contentConstraints` on `/structure` vs `dataConstraints` on `/availability`

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-40)

**What happens.** The same artefact type is returned as `contentConstraints` by `/structure` (the SDMX-JSON 1.0 name) and as `dataConstraints` by `/availability` (the 2.0.0 name).

**What the standard requires.** SDMX-JSON 2.0.0 structure messages name the array `dataConstraints`.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — /structure calls them contentConstraints*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,863 bytes · json path: data.contentConstraints found=True

  SDMX (normative): constraints are returned as dataConstraints — **fails**.

- *control — /availability calls them dataConstraints*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · json path: data.dataConstraints found=True

  SDMX (normative): constraints are returned as dataConstraints — holds.

**Impact.** A 2.0.0 client finds no constraints in `/structure` responses.

**Suggested fix.** Emit `dataConstraints` from `/structure`.

<a id="d-41"></a>

### D-41 — constraint timestamps are naive and of inconsistent precision

**Severity:** cosmetic · **Resource:** `/structure`, `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-41)

**What happens.** Constraint `timeRange` periods are naive timestamps of mixed precision (`2014-01-01T00:00:00.000` and `2014-01-01T00:00:00` on the same service), and an empty availability result pins the range to the 1970 epoch (`1970-01-01T00:00:00.000` … `.999`) instead of omitting it.

**What the standard requires.** `timeRange` periods are `xs:dateTime`-style instants; an empty cube region has no time range.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — naive timestamps of inconsistent precision*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,863 bytes · json path: data.contentConstraints=[{"role": "Actual", "type": "Actual", "id": "CC_A_TN1_MILLED_RICE_1_0_DSET_69934

  SDMX (recommended): time ranges are timezone-qualified — **fails**.

- *deviation — an empty result pins to the 1970 epoch*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A
  ```

  Observed: `200` · `application/json` · 1,185 bytes · json path: data.dataConstraints[0]={"role": "Actual", "type": "Actual", "id": "MILLED_RICE_CONSTRAINTS", "agencyID"

  SDMX (recommended): an empty availability result has no time range — holds.

**Impact.** Clients display 1970 as a real range, or mis-parse timezone-less values.

**Suggested fix.** Emit timezone-qualified instants consistently, and omit the range when there is no data.

<a id="d-42"></a>

### D-42 — `cubeRegions[]` carries a non-normative `isIncluded` alongside `include`

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-42)

**What happens.** `cubeRegions[]` carry `isIncluded`, which SDMX-JSON 2.0.0 defines only on `DataKeySetType`; the normative `include` is present on some constraints and absent on others.

**What the standard requires.** `CubeRegionType` defines `include` (default `true`).

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — isIncluded appears on cube regions*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,863 bytes · json path: data.contentConstraints=[{"role": "Actual", "type": "Actual", "id": "CC_A_TN1_MILLED_RICE_1_0_DSET_69934

  SDMX (recommended): cube regions use include, not isIncluded — **fails**.

**Impact.** Clients keyed on `include` need a fallback; 2.1 validation will reject `isIncluded`.

**Suggested fix.** Emit `include` on every cube region, and drop `isIncluded`.

<a id="d-43"></a>

### D-43 — `dataConstraints[].agencyID` is hardcoded to `"SDMX"`

**Severity:** cosmetic · **Resource:** `/availability` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-43)

**What happens.** The auto-generated availability constraint claims `agencyID: "SDMX"`, not the dataflow's owner (`TN1`); its `name` ("Autogenerated data constraints") disagrees with `names.en` ("Autogenerated content constraint"); and the observation count is a string annotation (`"97"`).

**What the standard requires.** `name` is the default-language rendering of `names`. (Which agency owns a generated constraint is a design choice, so that half is advice.)

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *deviation — the constraint claims agency SDMX, not TN1*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 1,486 bytes · json path: data.dataConstraints[0].agencyID="SDMX"

  SDMX (recommended): the generated constraint is owned by the dataflow's agency — **fails**.

**Impact.** Minor confusion when constraints are listed by agency or name.

**Suggested fix.** Use the dataflow's agency, make `name` match `names.en`.

<a id="d-44"></a>

### D-44 — `HEAD` is broken three ways

**Severity:** cosmetic · **Resource:** `/data`, `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-44)

**What happens.** `HEAD` does not mirror `GET`: `HEAD /data/…` returns `200` with no entity headers at all; `HEAD /structure/…` returns `400` where `GET` is `200`; and `HEAD` on a missing dataflow returns `200` where `GET` is `404`.

**What the standard requires.** "The HEAD method is identical to GET except that the server MUST NOT send content in the response"; the server SHOULD send the same header fields.

References: <https://www.rfc-editor.org/rfc/rfc9110#section-9.3.2>

**Reproduce.**

- *deviation — HEAD /data returns no entity headers*

  ```bash
  curl -g -i --head https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · 0 bytes

  SDMX (recommended): HEAD sends the same headers as GET — **fails**.

- *deviation — HEAD /structure 400s where GET returns 200*

  ```bash
  curl -g -i --head https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `400` · `application/json` · 0 bytes

  SDMX (normative): HEAD answers like GET — **fails**.

- *deviation — HEAD on a missing flow returns 200*

  ```bash
  curl -g -i --head https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/NOPE/1.0
  ```

  Observed: `200` · 0 bytes

  SDMX (normative): HEAD answers like GET — **fails**.

**Impact.** `HEAD` cannot be used as an existence or freshness check — it reports missing artefacts as present.

**Suggested fix.** Route `HEAD` through the `GET` handlers (Express does this unless a route intercepts it).

<a id="d-45"></a>

### D-45 — `OPTIONS` returns no `Allow` header

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-45)

**What happens.** `OPTIONS` returns `204` with no `Allow` header; the only method list is the CORS default `Access-Control-Allow-Methods: GET,HEAD,PUT,PATCH,POST,DELETE`, which advertises write methods on a read-only service.

**What the standard requires.** A successful `OPTIONS` response SHOULD describe the supported methods (`Allow`).

References: <https://www.rfc-editor.org/rfc/rfc9110#section-9.3.7> · <https://www.rfc-editor.org/rfc/rfc9110#section-10.2.1>

**Reproduce.**

- *deviation — OPTIONS advertises no Allow header*

  ```bash
  curl -g -i -X OPTIONS https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `204` · 0 bytes · header: Allow: absent

  SDMX (recommended): OPTIONS lists the allowed methods — **fails**.

**Impact.** Tooling cannot discover what the service supports.

**Suggested fix.** Send `Allow: GET, HEAD, OPTIONS`, and restrict the CORS methods to the same.

<a id="d-46"></a>

### D-46 — no `Vary: Accept` on any response

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-46)

**What happens.** No response varies on `Accept` in its `Vary` header, although `Accept` changes the `/data` body (D-47, and CSV). The only `Vary` values sent are `Accept-Encoding` and `Access-Control-Request-Headers`.

**What the standard requires.** An origin server SHOULD send `Vary` when the representation it selects depends on request headers.

References: <https://www.rfc-editor.org/rfc/rfc9110#section-12.5.5>

**Reproduce.**

- *deviation — no Vary: Accept despite content negotiation*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · header: Vary: Accept-Encoding

  SDMX (recommended): Vary lists Accept — **fails**.

**Impact.** A shared cache can serve CSV or SDMX-JSON 1.0 to a client that asked for 2.0.

**Suggested fix.** Add `Vary: Accept` to negotiated responses.

<a id="d-48"></a>

### D-48 — no service root or discovery document; the root leaks a JS `undefined`

**Severity:** cosmetic · **Resource:** `/` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-48)

**What happens.** `GET /` returns `400 {"message":"resource \"undefined\" is not an artefact name"}` — the first path segment is read as the JavaScript value `undefined`. There is no service root or discovery document.

**What the standard requires.** SDMX defines no root document, so this is a robustness defect; the leaked `undefined` shows an unchecked value.

**Reproduce.**

- *deviation — the service root leaks a JS undefined*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/
  ```

  Observed: `400` · `application/json` · 60 bytes · message matches: 'resource \\"undefined\\"'

  ```text
  {"message":"resource \"undefined\" is not an artefact name"}
  ```

  SDMX (recommended): the root does not leak an undefined segment — **fails**.

**Impact.** Nothing tells a new client what the service offers.

**Suggested fix.** Serve a small root document (links to the resources and docs), or a clean `404`.

<a id="d-58"></a>

### D-58 — data messages present every attribute at observation level

**Severity:** cosmetic · **Resource:** `/data` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-58)

**What happens.** Data messages present **every** attribute under `structures[].attributes.observation`, whatever its declared attachment, in flat and series packaging alike. On POPULATION, `EST_METHOD` (attached at dataflow level) and `UNIT_MULT` (attached to the dimensions `SEX` and `UNIT_MEASURE`) are repeated on each of the ~3.08 M observations; `attributes.dataSet`, `.series` and `.dimensionGroup` are always empty.

**What the standard requires.** SDMX-JSON places attribute values at the level the DSD attaches them: `dataSet`, `series`, `dimensionGroup` or `observation`.

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/data_message/2.0.0/sdmx-json-data-schema.json>

**Reproduce.**

- *control — the DSD attaches EST_METHOD to the dataflow*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/datastructure/WB.DEC/DS_WDI_POPULATION/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 4,684 bytes · json path: data.dataStructures[0].dataStructureComponents.attributeList.attributes[3].attributeRelationship.dataflow found=True

- *deviation — the series message puts them all at observation level*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP.F?lastNObservations=1&dimensionAtObservation=TIME_PERIOD'
  ```

  Observed: `200` · `application/json` · 16,393 bytes · observation attributes: ['UNIT_MULT', 'OBS_STATUS', 'DECIMALS', 'EST_METHOD']

  SDMX (normative): attributes are presented at their declared level — **fails**.

**Impact.** Payload bloat, and the message contradicts the DSD (the root of D-53's silent value loss in DSD-aware clients).

**Suggested fix.** Emit each attribute at its declared attachment level.

<a id="d-59"></a>

### D-59 — dimension `position` is 1-based on the WB.DEC DSDs, 0-based on TN1's

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-59)

**What happens.** Dimension `position` is numbered from 0 on MILLED_RICE's DSD and from **1** on both WB.DEC DSDs (`REF_AREA` is position 1 although it is the first dimension), and the WB.DEC time dimensions carry no position.

**What the standard requires.** SDMX-JSON 2.0.0: `position` "explicitly specifies the position of the dimension in the data structure, starting at 0 … if specified must be consistent with the position of the dimension in the key descriptor".

References: <https://github.com/sdmx-twg/sdmx-json/blob/2.0.x/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json>

**Reproduce.**

- *control — TN1 numbers from 0*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/datastructure/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 2,795 bytes · json path: data.dataStructures[0].dataStructureComponents.dimensionList.dimensions[0].position=0

  SDMX (normative): the first dimension has position 0 — holds.

- *deviation — WB.DEC numbers from 1*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/datastructure/WB.DEC/DS_WDI_LABOR/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 5,327 bytes · json path: data.dataStructures[0].dataStructureComponents.dimensionList.dimensions[0].position=1

  SDMX (normative): the first dimension has position 0 — **fails**.

**Impact.** A client using `position` as a key index builds wrong keys for WB.DEC flows.

**Suggested fix.** Number positions from 0 (or omit them), consistently across DSDs.

<a id="d-62"></a>

### D-62 — any `Authorization: Bearer` header is answered `500` instead of `401`, on reads and writes

**Severity:** cosmetic · **Resource:** `/data`, `/structure` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-62)

**What happens.** The service reads its API key from an `x-api-key` header (2026-11-11), and the key is not a bearer token. Yet every request with an `Authorization: Bearer …` header that reaches it is answered `500`, `text/plain`, `Internal Server Error`, on reads and writes alike and whatever follows the word: the valid key, a wrong one, or nothing (2026-11-09; re-checked on a read 2026-11-11, also with `x-api-key` alongside). (A bearer `DELETE` is stopped by the gateway first, D-63.) Without the header the same reads return `200`; another scheme, `Authorization: Token …`, is refused with `401` (control API-AUTH-02).

**What the standard requires.** Credentials the server cannot accept are refused with `401` and a challenge naming the schemes it supports (RFC 9110 §11.6.1, §15.5.2); a resource that needs no credentials can ignore them. A `500` means the server met an unexpected condition (RFC 9110 §15.6.1). The vendor documents bearer (OIDC) tokens as a scheme of the product, so this is its own token validation failing, not a foreign scheme.

References: <https://www.rfc-editor.org/rfc/rfc9110#section-11.6.1> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2> · <https://www.rfc-editor.org/rfc/rfc9110#section-15.6.1>

**Reproduce.**

- *deviation — a bearer header on a data read is 500*

  ```bash
  curl -g -i -H 'Authorization: Bearer pyxcore-probe-invalid-0000000000000000' https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `500` · `text/plain` · 21 bytes

  ```text
  Internal Server Error
  ```

  SDMX (recommended): a bearer token that cannot be validated is ignored or refused with 401, never a 500 (RFC 9110 §15.5.2, §15.6.1) — **fails**.

- *deviation — a bearer header on a structure read is 500*

  ```bash
  curl -g -i -H 'Authorization: Bearer pyxcore-probe-invalid-0000000000000000' https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow
  ```

  Observed: `500` · `text/plain` · 21 bytes

  ```text
  Internal Server Error
  ```

  SDMX (recommended): a bearer token that cannot be validated is ignored or refused with 401, never a 500 (RFC 9110 §15.5.2, §15.6.1) — **fails**.

**Impact.** Harmless once known: send the key as `x-api-key`, and no `Authorization` header. But a client configured with a bearer token — the usual way to attach a credential to every request — gets only `500`s, reads included, and nothing tells it why (D-64). It hid the real scheme until 2026-11-11.

**Suggested fix.** Refuse a bearer token that cannot be validated with `401` and a challenge, or ignore it on a public read, on every route. The responses carry `X-Powered-By: Express`, so the `500` comes from the application, not the edge: bearer handling probably throws, and the exception reaches Express's error handler. The `CF-RAY` ids in the register identify the requests.

<a id="d-64"></a>

### D-64 — the `401` for an unauthenticated write carries no `WWW-Authenticate` challenge

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** skipped — needs a token (`make api-probe-writes`) · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-64)

**What happens.** An anonymous `POST /structure` is refused with `401` and `{"message":"Unauthorized"}`, but without a `WWW-Authenticate` header, so the response does not say which scheme to use. Credentials in another scheme (`Authorization: Token …`) get the same response.

**What the standard requires.** "The server generating a 401 response MUST send a WWW-Authenticate header field containing at least one challenge applicable to the target resource" (RFC 9110 §15.5.2). No scheme is registered for API keys, so the challenge names the service's own, e.g. `ApiKey header="x-api-key"`.

References: <https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2>

**Reproduce.**

- *deviation — a write without a token gets 401 with no challenge*

  ```bash
  (not run)
  ```

**Impact.** Harmless once the scheme is known (it is an `x-api-key` header, or the raw key after `Authorization: Basic`), but the service does not say so: the `401` names no scheme, the vendor's documentation describes API keys sent as `Authorization: Basic` rather than this header, and a bearer token, what a generic client tries first, crashes the request (D-62). It took until 2026-11-11 to find.

**Suggested fix.** Send a challenge with every `401`, e.g. `WWW-Authenticate: ApiKey realm="xcore", header="x-api-key"`, and document the scheme.

<a id="d-66"></a>

### D-66 — a structure submission is answered with the service's own JSON summary, not a `SubmitStructureResponse`

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** skipped — needs a token (`make api-probe-writes`) · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-66)

**What happens.** With the API key, a successful structure submission is answered `201` with the service's own JSON: one array per structure type submitted, one `{id, agencyID, version, action, code}` entry per artefact, e.g. `{"codelists":[{"id":"WF_CODELIST","agencyID":"PYXCORE_TEST", "version":"1.0.0-draft","action":"Replace","code":201}]}` (2026-11-19). `action` is `Append` for an artefact the service did not hold and `Replace` for one it did. It is not a `SubmitStructureResponse`, and carries no status (`Success`/`Failure`/`Warning`) or message text.

**What the standard requires.** SDMX-REST v2.0.0: the server "MUST return a SubmitStructureResponse message with the result of the action(s), according to the Accept header, or the default, if the Accept type is not supported (currently available only in SDMX-ML format)", in every case (doc/maintenance.md, "Response" and ANNEX II). That message is part of the SDMX-ML RegistryInterface, `application/vnd.sdmx.registry+xml`.

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md>

**Reproduce.**

- *deviation — a successful submission is answered with the service's own JSON*

  ```bash
  (not run)
  ```

**Impact.** Harmless to a client that checks the status code. A client that reads the per-artefact results, which a partial success (`207`) would need, must parse this format for this service alone.

**Suggested fix.** Return a `SubmitStructureResponse`, in SDMX-ML by default. Until then, document the summary format.

<a id="d-67"></a>

### D-67 — a submission that replaces an artefact is answered `201 Created`, and reports the replacement as code `201`

**Severity:** cosmetic · **Resource:** `/structure` · **This run:** skipped — needs a token (`make api-probe-writes`) · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-67)

**What happens.** A second submission of an artefact replaces it, as SDMX-REST allows, and replaces it in full: codes the new definition omits are removed. But the replacement is answered `201 Created`, and the body reports it with `"action":"Replace","code":201` (2026-11-19). SDMX-REST answers an update with `200`.

**What the standard requires.** SDMX-REST v2.0.0: `POST` "may also be used" to replace artefacts, and the server "MUST respond with 200 in case of successful update"; `201` is for a creation (doc/maintenance.md, "Replace full Artefacts" and its response-code matrix).

References: <https://github.com/sdmx-twg/sdmx-rest/blob/v2.0.0/doc/maintenance.md>

**Reproduce.**

- *store workflow 4's codelist, so that the request below replaces it* — setup, expects `200 or 201`

  ```bash
  (not run)
  ```

- *deviation — submitting the same codelist again is answered 201*

  ```bash
  (not run)
  ```

**Impact.** A client cannot tell a creation from a replacement by the status, only by reading each artefact's `action` in the body (D-66).

**Suggested fix.** Answer a replacement with `200`, and give each artefact's `code` the same rule.

<a id="d-69"></a>

### D-69 — on the `/v3` prefix, the self link doubles the prefix and does not resolve

**Severity:** cosmetic · **Resource:** `/structure`, `/disseminate` · **This run:** reproduced · [register entry](https://github.com/tonyfujs/py-xcore/blob/main/docs/api/DEVIATIONS.md#d-69)

**What happens.** On the explicit v3 prefix, `/disseminate/v3/sdmx/…`, the self link doubles the prefix: `meta.links[0].href` is `https://idpms-qa.worldbank.org/disseminate/sdmx/disseminate/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0`, which answers `400 resource "disseminate" is not an artefact name`. `/data` does the same. On the default prefix the link is the request URL, and the payloads are otherwise identical.

**What the standard requires.** A `self` link identifies the link's context — here, the message's own URL (RFC 8288, the IANA link relations registry).

References: <https://www.rfc-editor.org/rfc/rfc8288>

**Reproduce.**

- *control — on the default prefix the self link is the request URL*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes · json path: meta.links[0].href="https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_R

  SDMX (recommended): the self link is the request URL (RFC 8288) — holds.

- *deviation — on the /v3 prefix the self link doubles the prefix*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 873 bytes · json path: meta.links[0].href="https://idpms-qa.worldbank.org/disseminate/sdmx/disseminate/v3/sdmx/structure/d

  SDMX (recommended): the self link is the request URL (RFC 8288) — **fails**.

- *deviation — the doubled self link does not resolve*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/disseminate/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `400` · `application/json` · 62 bytes · message matches: 'is not an artefact name'

  ```text
  {"message":"resource \"disseminate\" is not an artefact name"}
  ```

  SDMX (recommended): the self link resolves to the message — **fails**.

**Impact.** A client that follows `self` from the `/v3` prefix, to re-request or page, gets a `400`. A client of the default prefix is unaffected.

**Suggested fix.** Build the self link from the request URL, not from the configured root followed by the whole request path.

## Other observations

Problems outside SDMX and HTTP-semantics conformance. No register id, same evidence standard.

<a id="obs-01"></a>

### OBS-01 — /structure responses with the SDMX media type are not gzip-compressed (present)

With `Accept-Encoding: gzip` (or `gzip, deflate`, what Python's requests and httpx send by default), single-type `/structure` responses — the ones labelled `application/vnd.sdmx.structure+json` — come back uncompressed (90 KB for `references=all`, 778 KB for all codelists). They are compressed only when brotli (`br`) is offered. `/data`, `/availability` and the wildcard `/structure/*/*/*/*` — all labelled `application/json` — are gzipped. The register recorded gzip as working on `/structure` (~80 % saving) before the Cloudflare edge appeared.

**Suggested fix.** The compression decision appears to depend on the media type: add `application/vnd.sdmx.structure+json` (and the other SDMX types) to the compressible types of the edge or the compression middleware.

- *observation — gzip is ignored on /structure*

  ```bash
  curl -g -i -H 'Accept-Encoding: gzip, deflate' 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,863 bytes · header: Content-Encoding: absent

  SDMX (recommended): /structure is compressed on request — **fails**.

- *observation — brotli is applied*

  ```bash
  curl -g -i -H 'Accept-Encoding: br' 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 13,021 bytes · header: Content-Encoding: br

<a id="obs-02"></a>

### OBS-02 — X-Powered-By: Express on every response (present)

Every response carries `X-Powered-By: Express`, although the other helmet-style security headers are present (CSP, HSTS, `nosniff`, ...) — helmet's `hidePoweredBy` is evidently not in effect. A minor information disclosure.

**Suggested fix.** `app.disable('x-powered-by')`.

- *observation — the framework is named*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 853 bytes · header: X-Powered-By: Express

  SDMX (recommended): no framework banner — **fails**.

<a id="obs-auth-01"></a>

### OBS-AUTH-01 — The valid key sent as a bearer token fails every request (D-62) (skipped (needs token))

Sent as `Authorization: Bearer`, the valid key issued by the xcore team turns a data read, a structure read and a submit into `500`, `text/plain`, `Internal Server Error` (2026-11-09), exactly as a wrong token does (D-62). Without the header the reads return `200` and the submit `401`. The service reads the key from `x-api-key` (control API-AUTH-06): bearer is not its scheme.

**Suggested fix.** See D-62.

- *deviation — a data read with the valid token is 500*

  ```bash
  (not run)
  ```

- *deviation — a structure read with the valid token is 500*

  ```bash
  (not run)
  ```

- *deviation — a submit with the valid token is 500*

  ```bash
  (not run)
  ```

<a id="obs-auth-02"></a>

### OBS-AUTH-02 — A malformed or wrong bearer token on a write is 500, not 401 (D-62) (skipped (needs token))

`POST /structure` with `Authorization: Bearer` and no token, or with a wrong token, answers `500`, `text/plain`, `Internal Server Error` (2026-11-09). Neither is a valid credential, so both should be refused with `401` and a challenge (D-62). Neither needs the token, but both are writes, so only `make api-probe-writes` sends them.

**Suggested fix.** See D-62.

- *deviation — "Bearer" with no token is 500*

  ```bash
  (not run)
  ```

- *deviation — a wrong bearer token is 500*

  ```bash
  (not run)
  ```

## Integrity checks

Each check compares several responses that a correct service must make agree, decoding every response against its own `structures` block. None needs to know the true data, which is what makes them catch silent loss.

| Check | What is compared | Result | Detail |
|---|---|---|---|
| API-INTEG-01a | Pages of 10 reassemble MILLED_RICE exactly | holds | unpaged: 97 observations; pages: 97. Only in unpaged: 0; only in pages: 0; same key, different content: 0. Pages fetched: 10; duplicate rows: 0. |
| API-INTEG-01b | Pages of 2 000 reassemble LABOR exactly | holds | unpaged: 11805 observations; pages: 11805. Only in unpaged: 0; only in pages: 0; same key, different content: 0. Pages fetched: 6; duplicate rows: 0. |
| API-INTEG-02 | Decoded against their own structures, differently shaped responses agree | **violated** (D-24) | The positional key "0:0:0:0" decodes to 2 different observations across 3 responses. Decoded against their own structures, the responses disagree on 0 shared observations. |
| API-INTEG-03a | SDMX-CSV and SDMX-JSON carry the same MILLED_RICE observations | holds | JSON: 97 observations; CSV: 97. Only in JSON: 0; only in CSV: 0; same key, different content: 0. |
| API-INTEG-03b | SDMX-CSV and SDMX-JSON carry the same LABOR observations | holds | JSON: 11805 observations; CSV: 11805. Only in JSON: 0; only in CSV: 0; same key, different content: 0. |
| API-INTEG-04a | Flat and time-series packaging carry the same MILLED_RICE observations | holds | flat: 97 observations; series: 97. Only in flat: 0; only in series: 0; same key, different content: 0. |
| API-INTEG-04b | Flat and time-series packaging carry the same LABOR observations | holds | flat: 11805 observations; series: 11805. Only in flat: 0; only in series: 0; same key, different content: 0. |
| API-INTEG-05 | Each c[...] filter returns exactly the rows it selects | holds | 11 of 11 filters returned exactly the matching rows. |
| API-INTEG-06a | A full key and the equivalent c[...] filters return the same observations | holds | key: 3 observations; filters: 3. Only in key: 0; only in filters: 0; same key, different content: 0. |
| API-INTEG-06b | A key with a surplus time part equals the c[TIME_PERIOD] filter | **violated** (D-08) | key …A.2014: 4 observations; c[TIME_PERIOD] 2014: 1. Only in key …A.2014: 3; only in c[TIME_PERIOD] 2014: 0; same key, different content: 0. |
| API-INTEG-07a | MILLED_RICE availability obs_count equals the /data count | holds | availability obs_count = 97; /data returned 97 observations. |
| API-INTEG-07b | LABOR availability obs_count equals the /data count | holds | availability obs_count = 11805; /data returned 11805 observations. |
| API-INTEG-08 | attributes=all and attributes=dsd return the same observations | holds | Same observations: True. Observations where `all` lacks an attribute `dsd` has: 0. |
| API-INTEG-09 | lastNObservations=2 returns the two latest periods of every series | holds | Expected 52 observations (the last 2 of each of 26 series); got 52. Missing 0, unexpected 0. |
| API-INTEG-10a | Every data set of an agency-* query equals its dataflow queried alone | **violated** (D-54) | TN1:MILLED_RICE(1.0): 2 in the combined query, 4 alone; WB.DEC:DF_WDI_LABOR(1.0): 3 in the combined query, 3 alone; WB.DEC:DF_WDI_POPULATION(1.0): 11615 in the combined query, 11615 alone; PYXCORE_TEST:DF_WF(1.0.0-draft): 0 in the combined query, not queried alone; WB.DEC.DG:DF_PIP(1.0): 0 in the combined query, not queried alone; WB.DEC.DG:TEST_DF_IDS(1.0.0): 0 in the combined query, not queried alone. |
| API-INTEG-10b | Every data set of an agency-WB.DEC query equals its dataflow queried alone | **violated** (D-54) | WB.DEC:DF_WDI_LABOR(1.0): 53 in the combined query, 53 alone; WB.DEC:DF_WDI_POPULATION(1.0): 11805 in the combined query, 23230 alone. |
| API-HTTP-06 | An unchanged structure keeps its ETag, and If-None-Match gives 304 | **violated** (D-37) | ETag 1 = W/"355-W4LZv134Xyf+/jZTavxVfIscHdc"; ETag 2 = W/"355-P9Gm0oCiyNCqelVhDXUO89zYluw"; If-None-Match with ETag 1 -> 200. |

## Schema validation

Every distinct `2xx` JSON payload of the run was validated against the normative SDMX-JSON 2.0.0 schemas. These failed:

| Request | Violation | Count |
|---|---|---|
| `/availability/dataflow/WB.DEC/DF_WDI_LABOR/1.0` | `$/data/dataConstraints[0]/id`: 'WB.DEC_DF_WDI_LABOR(1.0)_CONSTRAINTS' does not match '^[A-Za-z0-9_@$-]+$' | 1 |
| `/structure` | `$/data/codelists[29]`: 'name' is a required property | 2 |
| `/structure` | `$/data/codelists[30]`: 'name' is a required property | 2 |
| `/structure` | `$/data/codelists[31]`: 'name' is a required property | 2 |
| `/structure` | `$/data/conceptSchemes[9]`: 'name' is a required property | 2 |
| `/structure` | `$/data/dataStructures[5]`: 'name' is a required property | 2 |
| `/structure` | `$/data/dataflows[4]`: 'name' is a required property | 2 |
| `/availability/dataflow/TN1/MILLED_RICE/1.0/*/NOSUCHCOMPONENT` | `$/data/dataConstraints[0]/cubeRegions[0]/keyValues`: [] should be non-empty | 1 |
| `/structure/*/*/*/*` | `$/data/codelists[31]`: 'name' is a required property | 2 |
| `/structure/*/*/*/*` | `$/data/codelists[32]`: 'name' is a required property | 2 |
| `/structure/*/*/*/*` | `$/data/codelists[33]`: 'name' is a required property | 2 |
| `/structure/*/*/*/*` | `$/data/conceptSchemes[9]`: 'name' is a required property | 2 |
| `/structure/*/*/*/*` | `$/data/dataStructures[5]`: 'name' is a required property | 2 |
| `/structure/*/*/*/*` | `$/data/dataflows[4]`: 'name' is a required property | 2 |
| `/structure/dataflow/*/*/*` | `$/data/dataflows[4]`: 'name' is a required property | 2 |
| `/availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A` | `$/data/dataConstraints[0]/cubeRegions[0]/keyValues[1]/values`: [] should be non-empty | 1 |
| `/availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A` | `$/data/dataConstraints[0]/cubeRegions[0]/keyValues[2]/values`: [] should be non-empty | 1 |
| `/availability/dataflow/TN1/MILLED_RICE/1.0/BOGUSCODE.TONES.A` | `$/data/dataConstraints[0]/cubeRegions[0]/keyValues[3]/values`: [] should be non-empty | 1 |
| `/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2020-01-01T00:00:00Z&limit=1` | `$/data/dataSets[0]/action`: 'Merge' is not one of ['Information', 'Append', 'Replace', 'Delete'] | 1 |
| `/availability/dataflow/WB.DEC/DF_WDI_POPULATION/1.0` | `$/data/dataConstraints[0]/id`: 'WDI POPULATION TEST_CONSTRAINTS' does not match '^[A-Za-z0-9_@$-]+$' | 1 |
| `/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z` | `$/data/structures[0]/dataSets`: [] should be non-empty | 1 |
| `/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2020-01-01T00:00:00Z` | `$/data/dataSets[0]/action`: 'Merge' is not one of ['Information', 'Append', 'Replace', 'Delete'] | 1 |

## Verified correct

Behaviours this service gets right, re-checked on this run so that a regression would show. Every assertion below should hold.

<a id="api-struct-02"></a>

### API-STRUCT-02 — Every detail value is accepted; an invalid one is a clean 400 (holds)

- *control — detail=allstubs*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?detail=allstubs&references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 2,896 bytes

  SDMX (normative): detail=allstubs is accepted — holds.

- *control — detail=allstubs stubs the artefact without references*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL1/1.0.0?detail=allstubs'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 652 bytes · json path: data.codelists[0].codes found=False; data.codelists[0].descriptions found=False

  SDMX (normative): allstubs applies to every returned artefact — holds.

- *control — detail=allcompletestubs keeps the descriptions*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/codelist/SDMX/CL1/1.0.0?detail=allcompletestubs'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 722 bytes · json path: data.codelists[0].codes found=False; data.codelists[0].descriptions found=True

  SDMX (normative): complete stubs carry the description — holds.

- *control — detail=referencecompletestubs*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?detail=referencecompletestubs&references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 43,970 bytes

  SDMX (normative): detail=referencecompletestubs is accepted — holds.

- *control — detail=referencepartial*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?detail=referencepartial&references=all'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 89,887 bytes

  SDMX (normative): detail=referencepartial is accepted — holds.

- *control — an invalid detail is a 400 with valid JSON*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?detail=bogus'
  ```

  Observed: `400` · `application/json` · 156 bytes · json valid: valid JSON

  ```text
  {"message":"detail must be included within '[full, allstubs, referencestubs, allcompletestubs, referencecompletestubs, referencepartial, raw, partialraw]'"}
  ```

  SDMX (normative): an invalid detail is a 400 — holds.

<a id="api-struct-03"></a>

### API-STRUCT-03 — references by artefact type and by relationship (holds)

- *control — references=codelist returns the codelists*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=codelist'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 6,933 bytes · json path: len(data.codelists)=3

  SDMX (normative): references=codelist returns the codelists — holds.

- *control — an invalid references is a 400*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0?references=bogus'
  ```

  Observed: `400` · `application/json` · 142 bytes · json valid: valid JSON

  ```text
  {"message":"references must be an artefact or be included within [all, none, parents, parentsandsiblings, ancestors, children, descendants]!"}
  ```

  SDMX (normative): an invalid references is a 400 — holds.

<a id="api-data-02"></a>

### API-DATA-02 — A comma in a key separates whole keys (holds)

- *control — a one-component key and a full key, unioned*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW,AFG.*.F.*.*.*.*?lastNObservations=1&dimensionAtObservation=TIME_PERIOD&attributes=none'
  ```

  Observed: `200` · `application/json` · 22,075 bytes · series: 164

  SDMX (normative): a comma-separated list of keys returns their union — holds.

<a id="api-data-04"></a>

### API-DATA-04 — c[...] operators on coded dimensions, a measure and an attribute (holds)

- *control — ne: on a coded dimension*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ne:ASIKHM001'
  ```

  Observed: `200` · `application/json` · 15,503 bytes · observations: 94

  SDMX (normative): ne: excludes the code — holds.

- *control — sw: on a coded dimension*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=sw:ASIKHM00'
  ```

  Observed: `200` · `application/json` · 8,887 bytes · observations: 32

  SDMX (normative): sw: matches prefixes — holds.

- *control — gt: on the measure*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[OBS_VALUE]=gt:1000000'
  ```

  Observed: `200` · `application/json` · 5,523 bytes · observations: 3

  SDMX (normative): c[] filters a measure — holds.

- *control — an attribute value*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c[SOURCE]=MAFF_Agricultural%20Statistics_2014'
  ```

  Observed: `200` · `application/json` · 11,370 bytes · observations: 25

  SDMX (normative): c[] filters an attribute — holds.

<a id="api-data-10"></a>

### API-DATA-10 — firstNObservations and lastNObservations apply per series (holds)

- *control — lastNObservations=1*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?lastNObservations=1'
  ```

  Observed: `200` · `application/json` · 11,606 bytes · observations: 26

  SDMX (normative): lastN applies per series — holds.

- *control — firstNObservations=1*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?firstNObservations=1'
  ```

  Observed: `200` · `application/json` · 11,724 bytes · observations: 26

  SDMX (normative): firstN applies per series — holds.

<a id="api-data-11"></a>

### API-DATA-11 — updatedAfter on /data (holds)

- *control — a past cut-off returns the data*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2020-01-01T00:00:00Z'
  ```

  Observed: `200` · `application/json` · 15,885 bytes · observations: 97

  SDMX (normative): updatedAfter in the past returns what changed since — holds.

- *control — a future cut-off returns nothing*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?updatedAfter=2030-01-01T00:00:00Z'
  ```

  Observed: `200` · `application/json` · 1,116 bytes · observations: 0

  SDMX (normative): updatedAfter in the future returns nothing — holds.

<a id="api-avail-01"></a>

### API-AVAIL-01 — availability modes (holds)

- *control — mode=exact narrows every dimension*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ASIKHM001&mode=exact'
  ```

  Observed: `200` · `application/json` · 1,225 bytes · json path: len(data.dataConstraints[0].cubeRegions[0].keyValues[1].values)=1

  SDMX (normative): mode=exact reports the selected values — holds.

- *control — mode=available keeps the other valid selections*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ASIKHM001&mode=available'
  ```

  Observed: `200` · `application/json` · 1,526 bytes · json path: len(data.dataConstraints[0].cubeRegions[0].keyValues[1].values)=26

  SDMX (normative): mode=available reports what remains selectable — holds.

- *control — an invalid mode is a 400*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0?mode=bogus'
  ```

  Observed: `400` · `application/json` · 78 bytes · json valid: valid JSON

  ```text
  {"message":"mode query parameter only supports values ['exact', 'available']"}
  ```

  SDMX (normative): an invalid mode is a 400 — holds.

<a id="api-avail-02"></a>

### API-AVAIL-02 — availability by key (holds)

- *control — a full key*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/ASIKHM001.TONES.A
  ```

  Observed: `200` · `application/json` · 1,206 bytes · json path: data.dataConstraints[0].annotations[0].title="3"

  SDMX (normative): availability by key counts that series — holds.

<a id="api-data-14"></a>

### API-DATA-14 — SDMX-CSV negotiation and its media-type parameters (holds)

- *control — the unversioned CSV media type*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+csv' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=2'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 297 bytes

  ```text
  STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,UNIT_MEASURE,FREQ,TIME_PERIOD,OBS_VALUE,SOURCE
dataflow,TN1:MILLED_RICE(1.0),I,"ASIKHM005","TONES","A","2014",198984,"MAFF_Agricultural Statistics_2014"
dataflow,TN1:MILLED_RICE(1.0),I,"ASIKHM016","TONES","A","2014",30908,"MAFF_Agricultural Statistics_2014"
  ```

  SDMX (normative): SDMX-CSV is negotiated — holds.

- *control — labels=both*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+csv;version=2.0.0;labels=both' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=2'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 451 bytes · message matches: 'REF_AREA: Reference area'

  SDMX (normative): labels=both adds labels — holds.

- *control — labels=name*

  ```bash
  curl -g -i -H 'Accept: application/vnd.sdmx.data+csv;version=2.0.0;labels=name' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=2'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 500 bytes · message matches: 'STRUCTURE_NAME'

  SDMX (normative): labels=name adds name columns — holds.

- *control — a French Accept-Language separates SDMX-CSV with semicolons*

  ```bash
  curl -g -i -H 'Accept-Language: fr-FR,fr;q=0.9,en;q=0.8' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&limit=2'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 297 bytes · message matches: 'STRUCTURE;STRUCTURE_ID;'

  ```text
  STRUCTURE;STRUCTURE_ID;ACTION;REF_AREA;UNIT_MEASURE;FREQ;TIME_PERIOD;OBS_VALUE;SOURCE
dataflow;TN1:MILLED_RICE(1.0);I;"ASIKHM005";"TONES";"A";"2014";198984;"MAFF_Agricultural Statistics_2014"
dataflow;TN1:MILLED_RICE(1.0);I;"ASIKHM016";"TONES";"A";"2014";30908;"MAFF_Agricultural Statistics_2014"
  ```

  SDMX (recommended): SDMX-CSV follows the user's locale (SDMX-CSV 2.0.0) — holds.

- *control — no Accept-Language keeps the comma*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?format=csv&limit=2'
  ```

  Observed: `200` · `application/vnd.sdmx.data+csv` · 297 bytes · message matches: 'STRUCTURE,STRUCTURE_ID,'

  ```text
  STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,UNIT_MEASURE,FREQ,TIME_PERIOD,OBS_VALUE,SOURCE
dataflow,TN1:MILLED_RICE(1.0),I,"ASIKHM005","TONES","A","2014",198984,"MAFF_Agricultural Statistics_2014"
dataflow,TN1:MILLED_RICE(1.0),I,"ASIKHM016","TONES","A","2014",30908,"MAFF_Agricultural Statistics_2014"
  ```

  SDMX (normative): comma is SDMX-CSV's default separator — holds.

<a id="api-http-08"></a>

### API-HTTP-08 — CORS (holds)

- *control — Access-Control-Allow-Origin on a GET*

  ```bash
  curl -g -i -H 'Origin: https://example.org' 'https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?limit=1'
  ```

  Observed: `200` · `application/json` · 5,184 bytes · header: Access-Control-Allow-Origin: *

  SDMX (recommended): cross-origin reads are allowed — holds.

- *control — a preflight is answered*

  ```bash
  curl -g -i -X OPTIONS -H 'Origin: https://example.org' -H 'Access-Control-Request-Method: GET' https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `204` · 0 bytes · header: Access-Control-Allow-Methods: GET,HEAD,PUT,PATCH,POST,DELETE

  SDMX (recommended): preflights are answered — holds.

<a id="api-http-09"></a>

### API-HTTP-09 — gzip content coding (holds)

- *control — /data is gzipped when asked*

  ```bash
  curl -g -i -H 'Accept-Encoding: gzip' https://idpms-qa.worldbank.org/disseminate/sdmx/data/dataflow/TN1/MILLED_RICE/1.0
  ```

  Observed: `200` · `application/json` · 3,041 bytes · header: Content-Encoding: gzip

  SDMX (recommended): /data is compressed on request — holds.

- *control — /availability is gzipped when asked*

  ```bash
  curl -g -i -H 'Accept-Encoding: gzip' https://idpms-qa.worldbank.org/disseminate/sdmx/availability/dataflow/WB.DEC/DF_WDI_LABOR/1.0
  ```

  Observed: `200` · `application/json` · 1,459 bytes · header: Content-Encoding: gzip

  SDMX (recommended): /availability is compressed on request — holds.

<a id="api-struct-05"></a>

### API-STRUCT-05 — version lists and the ~ operator (holds)

- *control — a comma list of versions*

  ```bash
  curl -g -i https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0,9.9
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 857 bytes · json path: len(data.dataflows)=1

  SDMX (normative): several versions may be requested — holds.

- *control — ~ resolves the latest version*

  ```bash
  curl -g -i 'https://idpms-qa.worldbank.org/disseminate/sdmx/structure/dataflow/TN1/MILLED_RICE/~'
  ```

  Observed: `200` · `application/vnd.sdmx.structure+json` · 851 bytes · json path: len(data.dataflows)=1

  SDMX (normative): ~ resolves the latest version — holds.

<a id="api-auth-02"></a>

### API-AUTH-02 — Credentials in another scheme are refused with 401 (skipped (needs token))

- *control — an unknown scheme is 401*

  ```bash
  (not run)
  ```

- *control — no probe has stored the codelist the write probes target*

  ```bash
  (not run)
  ```

<a id="api-auth-06"></a>

### API-AUTH-06 — The x-api-key header authenticates, and a submit labelled application/json is read (skipped (needs token))

- *control — a read with the API key is unchanged*

  ```bash
  (not run)
  ```

- *control — a keyed submit labelled application/json is read and refused as malformed*

  ```bash
  (not run)
  ```

- *control — the API key as Authorization Basic is read too*

  ```bash
  (not run)
  ```

- *control — a wrong API key on a write is 401*

  ```bash
  (not run)
  ```

## Not tested — and what would let us test it

- A `401` that names the scheme in a `WWW-Authenticate` challenge (D-64), and which credential forms this deployment accepts — `x-api-key` and `Authorization: Basic <key>` (the raw key) both work; the vendor also documents bearer tokens.
- A WAF exemption for `PUT` and `DELETE` under `/structure` (D-63), so that structure maintenance can be tested in the sandbox agency `PYXCORE_TEST`; with the key, an artefact can now be created there but not deleted.
- Submissions read under the SDMX media types, and `415` for a format that is not read (D-65).
- The supported way to load data into this deployment — `POST /data/dataflow/…` answers `400 "Malformed request, Unknown method: post for service: dataV3"` (2026-11-12), SDMX-REST defines no data write, and the vendor documents loading through its ingestion queue and message bus, not over REST.
- A bearer token that cannot be validated refused with `401`, or ignored on a public read, instead of answered `500` (D-62) — and whether this deployment accepts tokens at all.
- The sxs release QA runs, so the vendor's documentation can be read against the right version: `/healthcheck` reports an empty `gitHash`.
- A QA dataflow with revised observations (two or more disseminations), so `includeHistory` and `updatedAfter` revisions can be tested.
- A dataflow with a series-level attribute, so `attributes=series` can be tested.
- Access to a production or production-like instance — the QA data is test data, so D-53 and D-60 may be seed-data artefacts.
- Cloudflare firewall events for the `CF-RAY` ids quoted under D-55 and D-63.

## Appendix — run details

- Requests sent: 228, sequentially, with `User-Agent: py-xcore-api-probe (+https://github.com/tonyfujs/py-xcore)`.
- Empty replies retried (D-35): 0.
- Client: curl 8.22.0. Started 2026-11-27T10:28:01+00:00, finished 2026-11-27T10:31:35+00:00 (UTC).
- Every request, with its status, headers, size, SHA-256 and a body excerpt, is in the results file next to this report.

| Request | p50 (s) | max (s) | Samples |
|---|---|---|---|
| structure-dataflow | 0.44 | 0.72 | 0.38, 0.41, 0.44, 0.44, 0.72 |
| data-flat | 0.44 | 0.81 | 0.39, 0.44, 0.44, 0.44, 0.81 |
| data-csv | 0.42 | 0.47 | 0.39, 0.41, 0.42, 0.44, 0.47 |
| availability | 0.47 | 0.50 | 0.41, 0.44, 0.47, 0.47, 0.50 |
| structure-references-all | 0.47 | 0.50 | 0.45, 0.45, 0.47, 0.48, 0.50 |
