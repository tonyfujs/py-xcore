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

## Method

Derived from ~285 read-only `GET` probes against the QA instance, plus a
first-hand re-verification pass of every entry published here. Each entry quotes
the exact URL and the exact response. Captured payloads are in
[`examples/`](./examples/).

Only one dataflow exists on the QA instance — `TN1:MILLED_RICE(1.0)`, 97
observations, annotated `NonProductionDataflow=true`. Conclusions that depend on
multiple artefacts existing are flagged as such.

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
| **data-loss** | 6 | D-08, D-11, D-12, D-13, D-14, D-24 |
| **breaking** | 17 | D-04, D-05, D-07, D-09, D-10, D-18, D-19, D-20, D-21, D-22, D-23, D-25, D-28, D-31, D-33, D-47, D-49 |
| **unimplemented** | 7 | D-01, D-02, D-03, D-15, D-16, D-17, D-30 |
| **cosmetic** | 19 | D-06, D-26, D-27, D-29, D-32, D-34, D-35, D-36, D-37, D-38, D-39, D-40, D-41, D-42, D-43, D-44, D-45, D-46, D-48 |

**Fix these six first.** They are the only ones that corrupt results silently:
`D-11`, `D-12` (parameters that fail open to discarding data), `D-13` (a typo'd
dimension broadens the query to everything), `D-14` (`offset` alone returns
nothing), `D-08` (key arity unvalidated), `D-24` (index instability across pages).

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
| `+` | `404` — the SDMX "latest stable" operator resolves to nothing |
| `~1.0.0` | `400 {"message":"Invalid SemVer Range: ~1.0.0"}` — node-semver accepts this |
| `1.0+` | `400 {"message":"Invalid SemVer Range: 1.0+"}` |
| `%2B` | `400 {"message":"Invalid SemVer Range: %2B"}` — the **encoded** form is echoed |

Two consequences: never percent-encode this segment, and use omission rather than
`+` to request the latest version. The full version-operator family
(`X+.Y.Z`, `X.Y+`, comma-OR of versions) is unavailable.

### D-05 — item-level structure queries resolve only parentless items · breaking
**SDMX 3.0:** `/structure/{itemSchemeType}/{agency}/{id}/{version}/{itemID}`
returns any item of the scheme.
**Observed:** child items `404`.
```
GET /structure/codelist/SDMX/CL1/1.0.0/A   -> 200   (code A, no parent)
GET /structure/codelist/SDMX/CL1/1.0.0/B   -> 404   (code B, parent = A)
GET /structure/codelist/SDMX/CL1/1.0.0?detail=full  -> proves B exists
```
Held on 5/5 attempts. Renders item queries useless on any hierarchical codelist —
25 of 26 codes in `CL_PROVINCES` are children. Workaround: fetch the scheme and
select client-side.

### D-07 — `+` is not the OR operator in a series key · breaking
**SDMX 3.0:** `+` is the OR/AND joiner in key and filter expressions and must be
sent unencoded.
**Observed:** `+` is taken literally and matches nothing; `,` is the OR operator.
```
GET /data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005+ASIKHM016.TONES.A
200  "observations": { }
GET /data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005,ASIKHM016.TONES.A
200  8 observations   (4 + 4 — verified arithmetically)
```
An SDMX-conformant client emitting `+` gets a silent empty result, not an error.

### D-08 — key arity is unvalidated in both directions · data-loss
**Observed:** too few components wildcard the remainder; too many are silently
discarded.
```
GET .../1.0/ASIKHM005.TONES       -> 200, 4 obs  (missing FREQ wildcarded)
GET .../1.0/ASIKHM005.TONES.A.2014 -> 200, 4 obs  (the "2014" silently dropped)
```
The second is the dangerous one. Appending a time value — the natural mistake,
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

### D-10 — `all` is not a wildcard; only `*` is · breaking
**SDMX 3.0:** `*` is the 3.x wildcard (`all` was the 2.1 idiom).
**Observed:** the service is stricter than the standard in one place and looser in
another.
```
GET /structure/all/*/*        -> 400 {"message":"resource \"all\" is not an artefact name"}
GET /availability/dataflow/TN1/MILLED_RICE/1.0/all  -> 200, obs_count "0"
```
The second is worse: on `/availability` `all` is treated as a **literal code**, so
it returns a successful-looking empty result rather than an error. Many SDMX
clients still emit `all`.

### D-06 — `dimensionAtObservation=AllDimensions` has four undocumented side effects · cosmetic
The default `/data` response is already flat with `AllDimensions`-style keys, so
the parameter looks cosmetic. It is not — passing it explicitly switches an
internal code path:

| | omitted | `=AllDimensions` |
|---|---|---|
| `sort` | `406` | honoured |
| `Content-Range` total | `undefined` | `97` |
| `limit=0` status | `200` | `206` |
| dimension value order | sorted | storage order |

Not a standards deviation in itself, but it silently changes results and explains
several otherwise-contradictory behaviours. Always send it explicitly.

---

## C. Query parameters

### D-11 — `attributes` fails open to discarding data · data-loss
**SDMX 3.0:** `attributes` ∈ `dsd | msd | dataset | series | obs | all | none`,
default `all`; each selects an attachment level.
**Observed:** binary, and any unrecognised value strips attributes silently.
```
GET .../1.0                  -> attributes.observation=['SOURCE'], obs arrays len 2
GET .../1.0?attributes=all   -> ['SOURCE'], len 2
GET .../1.0?attributes=dsd   -> ['SOURCE'], len 2
GET .../1.0?attributes=obs   -> [],         len [0,1]
GET .../1.0?attributes=TYPO  -> [],         len [0,1]     <- identical to 'obs'
```
Effective rule: `∈ {all, dsd}` includes, **everything else strips**. A misspelled
value therefore loses data with a `200` and no warning. `msd`, `series` and `obs`
— all standard values — behave as `none`.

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
Rule: `== 'all'` includes, everything else strips. When measures are stripped,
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
**SDMX 3.0:** an unknown component id should be rejected.
**Observed:** ignored entirely.
```
GET .../1.0?c[REF_AREA]=ASIKHM001  -> 200, 3 observations
GET .../1.0?c[NOSUCHDIM]=X         -> 200, 97 observations  (the full unfiltered set)
```
A typo'd dimension turns a narrow query into "everything" while still returning
`200`. Contrast `dimensionAtObservation`, the one parameter that does reject a bad
value. Validate ids against `/structure` before filtering.

Related, and also non-standard: **the operand grammar differs by component type.**
Coded dimensions take bare values with `,` for OR. The time dimension *requires* a
range operator and rejects `eq:`:
```
c[TIME_PERIOD]=2017      -> 400 { message: malformed start TIME_PERIOD condition, operator is required }
c[TIME_PERIOD]=eq:2017   -> 400 { message: wrong operator: eq is not accepted }
c[TIME_PERIOD]=ge:2016   -> 200, 46 observations
```
(Both of those `400` bodies are malformed JSON — see `D-21`.)

### D-14 — `offset` is inert without `limit`, and degenerate values succeed · data-loss
`limit`/`offset` are **not part of SDMX 3.0** (added in SDMX-REST 2.2.x). They are
vendor extensions, so this is an extension defect rather than a standards
deviation — but it silently returns empty results, which is worse in practice.
```
GET .../1.0?offset=5          -> 206, 0 observations
GET .../1.0?offset=0          -> 200, 0 observations
GET .../1.0?limit=5&offset=5  -> 200, 5 observations   (correct)
GET .../1.0?limit=-1          -> 200, exactly 1 observation
GET .../1.0?limit=abc         -> 200, 0 observations
GET .../1.0?limit=0           -> 200, 0 observations
```
Sending `offset` alone — the obvious way to skip a page — yields "no data" rather
than an error. An unvalidated client value (`limit=abc`) looks like an empty
dataflow.

`limit` also prunes `data.structures[].dimensions[].values[]` to the returned
page, which is what makes `D-24` fatal for pagination.

### D-23 — `sort` is single-component and requires an explicit `dimensionAtObservation` · breaking
`sort` is a vendor extension (not in SDMX-REST 2.0.0).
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

### D-16 — `includeHistory` and `formatVersion` are accepted and ignored · unimplemented
`includeHistory` **is** part of SDMX 3.0.
```
GET .../1.0?includeHistory=true
200  97 observations, ONE dataSet, no validTo, no vintages
     (differs from baseline only by the echoed query string in meta.links[0])
```
`formatVersion` is ignored both alone and with `format=csv`, where output is
byte-identical (10 302 bytes, same header row) whatever version is requested.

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
GET /availability/dataflow/TN1/MILLED_RICE/1.0/*.*.*/NOSUCHCOMPONENT
200  "keyValues": []
```
Indistinguishable from a component that genuinely has no values.

### D-30 — `/availability?references=` accepts only `none` · unimplemented
```
GET /availability/dataflow/TN1/MILLED_RICE/1.0?references=all
400  {"message":"references query parameter only supports values 'none'!"}
```
SDMX 3.0 defines eight values. Consequence: availability never returns the
referenced codelists, so resolving a code to a label needs a second `/structure`
call — exactly the round trip `references` exists to avoid.

### D-29 — `format=` is implemented for `csv` only · cosmetic
`format=`/`formatVersion=` are a documented non-normative SDMX extension.
```
?format=csv      -> 200, application/vnd.sdmx.data+csv, 10302 bytes
                   content-disposition: attachment; filename=TN1_MILLED_RICE_1_0.csv
?format=xml      -> 200, JSON   (silent fallback)
?format=jsondata -> 200, JSON   (silent fallback)
```
On `/structure`, `format=xml` returns `500` instead — see `D-31`.

---

## D. Status codes and the error model

### D-19 — empty results are `200`/`206`, never `204`; `206` does not mean truncation · breaking
**SDMX 3.0:** `204 No Content` for a query that matches nothing.
**Observed:** `204` was never produced by any probe. An empty result is `200` with
`"observations": {}` and a complete envelope.

`206` is worse than merely unused — it is inverted:

| Request | Status | Rows |
|---|---|---|
| `?limit=2` (genuinely truncating, 2 of 97) | **`200`** | 2 |
| `?offset=5` (degenerate, returns nothing) | **`206`** | 0 |
| `?limit=0&dimensionAtObservation=AllDimensions` | **`206`** | 0 |

Never use the status code to detect paging. The `Content-Range` header cannot
help either — it is unparseable, with literal JavaScript values and ends beyond
the total: `values undefined-NaN/undefined`, `values 0-969/97`, `values 0--1/97`,
`values 90-99/97` for 7 rows. No single formula fits. **Derive counts from the
payload.** It is deliberately not described in `openapi.yaml`.

### D-20 — `400` where SDMX specifies `404`, and the whole `/registration` family is unrouted · breaking
```
GET /registration/id/1              -> 400 {"message":"resource \"registration\" is not an artefact name"}
GET /registration/provider/TN1/all  -> 400 (identical)
GET /nosuchresource/dataflow/...    -> 400 (identical pattern)
```
The server never looks past segment 1, so it cannot distinguish "a resource I have
not implemented" (`501`) from "not a resource at all" (`400`) from "artefact does
not exist" (`404`).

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

Two further body shapes exist: **zero bytes with no `Content-Type`** (on `431`,
and on a `+`-key request under CSV negotiation).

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
GET .../1.0  with  Accept: application/pdf         -> 200, application/json
```
Exactly inverted from the HTTP meaning. Content negotiation is effectively absent
(`D-25`–`D-27`), so `406` was repurposed.

### D-33 — `404` is completely undifferentiated · breaking
Unknown agency, unknown dataflow, unknown version and the `asOf` parameter all
return the byte-identical 23-byte body:
```
{"message":"Not Found"}
```
A client cannot report which part of the request was wrong.

### D-31 — `/structure?format=xml` returns `500` with a mismatched `Content-Type` · breaking
```
GET /structure/dataflow/TN1/MILLED_RICE/1.0?format=xml
500  Content-Type: application/xml; charset=utf-8
{"message":"Cannot read properties of undefined (reading 'structure')"}
```
Two defects: a leaked Node `TypeError` from a partially wired XML path, and an
`application/xml` Content-Type on a JSON body. The only `500` observed.

### D-34 — `431` instead of `414` for an over-long URI · cosmetic
Zero-byte body, no `Content-Type`. Node's request-line limit rather than an
application check. Threshold between 4 000 characters (`200`) and 16 000 (`431`).

### D-35 — sporadic empty responses · cosmetic
One probe request returned 0 bytes with no status line; the identical retry
succeeded. Clients should retry once on an empty or short read.

---

## E. Media types and HTTP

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

### D-47 — `Accept: …data+json;version=1.0.0` silently changes the payload shape · breaking
The response `data` object switches from `structures` (an array, SDMX-JSON 2.x) to
`structure` (a single object, SDMX-JSON 1.0) — **with no change to any response
header.** Both are labelled `application/json`. A client must sniff
`data.structures` vs `data.structure` to know what it received.

This is the only Accept value besides `application/vnd.sdmx.data+csv;version=2.0.0`
that changes anything, out of 22 probed. Generic `text/csv` does **not** work; the
exact vendor string is required.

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

### D-36 — `Accept-Language` is cosmetic and misleading · cosmetic
`meta.contentLanguages` echoes whatever was requested — including a nonexistent
`zz` — while the payload stays English (`names={"en": "Milled rice"}` in every
case). No `406` for an unsatisfiable language.
**Read the keys of a `names` object; never trust `meta.contentLanguages`.**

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

### D-24 — observation-key indices are unstable across queries · data-loss
Observation keys such as `"0:0:0:0"` are indices into
`data.structures[].dimensions[].values[]`. That ordering is deterministic for a
fixed URL but **changes when the query changes**:

| Query | `REF_AREA` values[0:5] | `TIME_PERIOD` |
|---|---|---|
| `?limit=100` | `ASIKHM005, ASIKHM016, ASIKHM010, ASIKHM011, ASIKHM021` | `2014, 2015, 2016, 2017` |
| *(no params)* | `ASIKHM, ASIKHM001, ASIKHM002, ASIKHM003, ASIKHM004` | `2017, 2014, 2015, 2016` |
| `?limit=5` | `ASIKHM005, ASIKHM010, ASIKHM011, ASIKHM016, ASIKHM021` | `2014` only |

So `"0:0:0:0"` is `5541424` in one response and `198984` in another. Combined with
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
| `/data` | `json.sdmx.org/2.1/…` | `raw.githubusercontent.com/…/2.0.0/…` |
| `/structure` | `json.sdmx.org/2.1/…` | same, while the header says `version=2.0.0` |
| `/availability` | *(absent)* | names the **data**-message schema for a **constraint** body |

Two different versions are declared in one document, and **the URL `/data`
advertises is a 404** — that path does not exist on the `sdmx3.0.0` branch. No
schema declaration on this API is usable. Version-detect structurally instead
(`data.structures` array ⇒ 2.x; `data.structure` object ⇒ 1.0).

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

### D-42 — `cubeRegions[]` carries both `isIncluded` and `include` · cosmetic
Duplicated legacy and current spellings on the same object. Read `isIncluded`.

### D-43 — `dataConstraints[].agencyID` is hardcoded to `"SDMX"` · cosmetic
Not the owning agency of the dataflow (`TN1`). Also `name`
(`"Autogenerated data constraints"`) differs from `names.en`
(`"Autogenerated content constraint"`) on the same object.

Also note `annotations[].title` carries the observation count **as a string**
(`"97"`, not `97`).

---

## What is *not* a deviation

Recorded so the register can be trusted. Each of these looks like a defect and is
not, against the SDMX 3.0 baseline.

| Not a deviation | Why |
|---|---|
| `isSequence` / `isMultiLingual` on a time-dimension format | Legal in SDMX-JSON 2.0.0; removed in 2.1. |
| `type: "Dimension"` / `"TimeDimension"` on DSD components | Same — 2.0.0 only. |
| `position` on `timeDimension` | Same — 2.0.0 only. |
| `action: "Information"` on a dataSet | Legal in 2.0.0; deprecated in 2.1 in favour of `Merge`. |
| `asOf` returning `404` | **`asOf` does not exist in SDMX 3.0.** Introduced in SDMX-REST 2.2.x. Still a trap (it neither works nor is ignored), but not a deviation. |
| `limit`, `offset`, `sort` | Not in SDMX-REST 2.0.0 either — vendor extensions. Their defects are listed as extension defects (`D-14`, `D-23`). |
| `detail` having no effect under `references=none` | **Correct SDMX semantics.** `detail` controls artefact depth; `references` controls artefact set. A stub request with no references legitimately equals `full`. |
| `mode=exact` / `mode=available` | Correctly implemented, with a properly enforced enum. |
| `references` on `/structure` | Fully correct: `parentsandsiblings ⊃ parents`, `descendants ⊃ children`, `all = parentsandsiblings ∪ descendants`. |
| gzip / CORS | Correct end to end. |

The SDMX 3.0 `/data` parameter set is exactly
`{c}`, `{updatedAfter}`, `{firstNObservations}`, `{lastNObservations}`,
`{dimensionAtObservation}`, `{attributes}`, `{measures}`, `{includeHistory}` —
taken from the URL template in `sdmx-rest` v2.0.0 `doc/data.md`. Anything else on
`/data` is an extension, and is judged as one here.

---

## Unverified surface

**Structure maintenance verbs.** SDMX 3.0 defines `POST`, `PUT` and `DELETE` on
`/structure`. **They were never probed** — the exercise was deliberately read-only,
so no write request was ever sent. They are therefore absent from `openapi.yaml`
rather than documented as missing: describing an endpoint that was never exercised
would be fabrication.

`OPTIONS` advertises `PUT/PATCH/POST/DELETE`, but that is the Express `cors`
default and is not evidence of write support (`D-45`).

Probing them requires explicit authorization to write to the QA instance.

**Other gaps**, all consequences of the single-dataflow QA fixture:

- `detail=referencepartial`, `detail=partialraw`, `references=ancestors` — leaked
  by error messages, never sent.
- `reportingYearStartDay` — untested on `/data` and `/availability`.
- Whether `allcompletestubs` differs from `allstubs` — unfalsifiable on
  single-language data, since they differ only by carrying all language variants.
- Whether `attributes=series` is correctly honoured or merely falls through to the
  strip path — this dataflow has no series-level attributes.
- Any server-side maximum on `limit` — `limit=99999` is uncapped on a 97-row flow.
- Whether `*` genuinely unions across agencies — only one agency has data.

The QA instance's only dataflow is annotated `NonProductionDataflow=true` with the
description `"JUST TO LOAD..."`. Some findings may be artefacts of seed data and
should be re-checked against production before being reported as product defects.
