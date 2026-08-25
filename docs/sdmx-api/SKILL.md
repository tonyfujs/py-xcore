---
name: sdmx-api
description: The normative SDMX REST API reference (OpenAPI 2.2.2 / SDMX 3.1) for building, debugging and validating SDMX web-service requests. Covers all six resources - data, structure, schema, availability, metadata, registration - the path grammar and version operators (+, ~, *), the c[COMPONENT] filter and its comparison operators, detail vs references, media types, status codes, and structure maintenance via POST/PUT/DELETE. Use whenever someone writes, reviews or debugs an SDMX query URL against ECB, BIS, Eurostat, IMF, OECD, an SDMX Registry or FMR; asks why a query returns 400, 404, 406, 409 or 422; asks how to filter, page, sort, diff (updatedAfter) or time-travel (asOf, includeHistory) over SDMX data; or asks how to create, update or delete structures over the API. Trigger on casual phrasing too - "why is my dataflow query failing", "which codes actually have data". Not for the SDMX information model, file formats or pysdmx - use the sdmx skill. Do not write SDMX URLs from memory; the grammar is exact.
compatibility: Bundled linter needs Python 3.9+ and the standard library only; no network access required. Regenerating the grammar or references additionally needs PyYAML and a checkout of the sdmx-rest repository.
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/validate_query.py *)
metadata:
  source-repo: sdmx-twg/sdmx-rest
  openapi-version: 2.2.2
  sdmx-version: "3.1"
  grammar-generated-from: api/sdmx-rest.yaml
---

# SDMX REST API

This skill is the **wire protocol**: the URLs, parameters, headers, status codes and
maintenance verbs of the SDMX RESTful API, taken from the normative OpenAPI definition
and developer documentation of `sdmx-twg/sdmx-rest` (OpenAPI 2.2.2, for SDMX 3.1).

For the SDMX **information model** (what a DSD or a provision agreement *is*), the
**file formats** (SDMX-ML, SDMX-JSON, SDMX-CSV), or the **pysdmx** Python library, use
the `sdmx` skill instead. This one answers "what exactly do I send over HTTP, and why did
the server reject it".

The grammar is unforgiving and the error messages services return are usually opaque —
a bare `400` with no explanation. So the habit that pays off is: **look up the syntax,
then lint the URL, then answer.** Guessing a separator costs a round trip and a confused user.

## Which reference file to read

Read the relevant file before answering. These are a 1:1 mirror of the upstream
documentation, so they are authoritative rather than a summary.

| Question | Read |
|---|---|
| Retrieving observations; `key` vs `c[…]`; `updatedAfter`, `asOf`, `includeHistory`; `firstNObservations`/`lastNObservations`; `offset`/`limit`/`sort`; `attributes`/`measures`; `dimensionAtObservation` | `references/data.md` |
| Retrieving DSDs, dataflows, codelists, concept schemes …; the 35 artefact types; `detail` and `references` semantics; item-level (`{itemID}`) queries | `references/structures.md` |
| Validation rules for a context; `deletion`; schema-vs-structure response formats | `references/schema.md` |
| Which values actually have data; `mode=exact` vs `mode=available`; building cascading data-query forms | `references/availability.md` |
| Reference metadata — by metadataset, by metadataflow, or by structure | `references/metadata.md` |
| Data registrations — by id, by provider, or by context | `references/registration.md` |
| The version grammar in depth: `+`, `~`, `*`, minimum-version forms, what is *not* supported | `references/querying_versions.md` |
| `Accept`, `Accept-Language`, `Accept-Encoding`, `Vary`, media-type versioning | `references/content_negotiation.md` |
| Status codes in full | `references/status.md` |
| Creating, updating and deleting structures; `SubmitStructureResponse`; the response-code matrix; nested items | `references/maintenance.md` |
| Vendor extensions: `format=`/`formatVersion=` as an alternative to content negotiation, conflict resolution | `references/extend.md` |
| Security, caching, compression, CORS, API versioning advice for providers and consumers | `references/tips.md` |

## Path grammar at a glance

```
/data/{context}/{agencyID}/{resourceID}/{version}/{key}
/availability/{context}/{agencyID}/{resourceID}/{version}/{key}/{componentID}
/schema/{context}/{agencyID}/{resourceID}/{version}
/structure/{structureType}/{agencyID}/{resourceID}/{version}
/structure/{itemSchemeType}/{agencyID}/{resourceID}/{version}/{itemID}
/metadata/structure/{structureType}/{agencyID}/{resourceID}/{version}
/metadata/metadataflow/{agencyID}/{resourceID}/{version}/{providerID}
/metadata/metadataset/{providerID}/{resourceID}/{version}
/registration/id/{registrationID}
/registration/provider/{agencyID}/{providerID}
/registration/{context}/{agencyID}/{resourceID}/{version}
```

Those eleven are the whole API surface. There is **no** `/dataflows`, `/codelists` or
`/series` endpoint — to list dataflows you query `/structure/dataflow/*/*/*?detail=allstubs`.
Inventing an endpoint is the single most common mistake, because it is what most other
REST APIs would look like.

`{context}` is not one vocabulary. For `data` and `registration` it is
`datastructure | dataflow | provisionagreement | *`; for `availability` the same minus `*`;
for `schema` it is those three **plus** `metadatastructure`, `metadataflow` and
`metadataprovisionagreement`.

## HTTP methods

| Resource | GET | POST / PUT / DELETE |
|---|---|---|
| `data`, `availability`, `schema`, `metadata`, `registration` | yes | — |
| `structure` | yes | yes — see `references/maintenance.md` |

The OpenAPI definition models **GET only**; all eleven operations above are `get`. The
maintenance verbs are normative through the documentation, not the YAML, which is why the
bundled linter deliberately refuses to reason about them. When someone is creating or
updating structures, read `references/maintenance.md` — the response-code matrix there
(ANNEX IV) answers most "why did I get a 409" questions in one table.

## Core mental model

- Every maintainable artefact is identified by the triple **`(agencyID, id, version)`**.
  Most path segments are exactly that triple plus a type.
- **Trailing segments with a default may be omitted.** `/data/dataflow/ECB/EXR` is complete;
  so is `/data/` on its own with a `c[…]` filter. Only `/schema/`'s context, agency and id
  are genuinely mandatory.
- Operators: `*` = all, `+` = latest **stable** version, `~` = latest version of any status,
  `,` = OR between values, `.` = subpart separator inside a key.
- **`key` is positional, `c[…]` is not.** `M.USD.EUR.SP00.A` relies on the dimension order
  in the DSD; `c[FREQ]=M&c[CURRENCY]=USD` names components explicitly and also reaches
  attributes and measures. They can be combined.
- Multi-value path segments take `,`: `/structure/codelist/BIS,ECB/CL_FREQ`.
- **Format is chosen with the `Accept` header, never in the URL** — unless the service
  implements the documented `format=` extension (`references/extend.md`).
- `detail` and `references` do different jobs on `/structure/`: `detail` controls how much
  of the *matching* artefact comes back, `references` controls which *other* artefacts come
  with it. Reaching for the wrong one is a very common source of "why is the codelist empty".

## Lint the URL before you hand it over

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/validate_query.py "https://ws-entry-point/data/dataflow/ECB/EXR/+/M.USD.EUR.SP00.A"
```

It checks the path against the grammar generated from the OpenAPI definition and reports
`ERROR` (contradicts the specification) or `WARN` (unusual but legal). Pass `--accept` to
check a media type too.

Know what it does **not** tell you, so you do not oversell it:

- It lints **GET URLs only**. It cannot validate a maintenance request.
- "No known violations" means the shape is legal, **not** that the query will return data.
  It has no knowledge of a service's dataflows, dimension count or codes, so a well-formed
  key for a series that does not exist lints clean and still returns `204`.
- Services may add their own parameters, so an unknown parameter is a `WARN`, not a verdict.
- If it disagrees with a URL that demonstrably works against a real service, believe the
  service — then say so, rather than "fixing" working code.

## Traps worth checking every time

- **`+` means three different things.** Latest-stable version in a path (`/EXR/+/`); a
  literal AND inside `c[…]` and `sort` (`c[TIME_PERIOD]=ge:2020-01+le:2020-12`), where it
  must stay unencoded; and in a *timestamp* it is part of the UTC offset and **must** be
  percent-encoded as `%2B` (`updatedAfter=2009-05-15T14%3A15%3A00%2B01%3A00`). Getting the
  third wrong silently shifts the query by an hour or fails outright.
- **Square brackets.** Some servers reject `[`/`]` in a URL; encode them as `%5B`/`%5D`.
- **`204`, not `404`, for an empty result.** A query that matches nothing is healthy. A
  `404` means the *artefact* does not exist. Treat them differently when debugging.
- **`/metadata/structure/…` needs the `structure` segment.** Several upstream examples —
  and therefore a good deal of material on the internet — write `/metadata/datastructure/…`.
  The OpenAPI definition requires `/metadata/structure/datastructure/…`. The corrected forms
  are in `references/metadata.md`, with the discrepancy noted.
- **`all` is not the SDMX 3.x wildcard.** It was the SDMX 2.1 idiom; 3.x uses `*`.
- **Context changes the answer, not just the address.** Querying `dataflow` applies the
  dataflow's constraints; querying `datastructure` does not. Same data, different result.
- **`updatedAfter` must be earlier than `asOf`** when both are used, or the service should
  reject the request.
- **SDMX 2.1 data-message flavours (Generic, Compact, Utility, Cross-Sectional) are
  deprecated in 3.0.** Do not offer them as current options.

## Default `Accept` per resource

| Resource | Default media type |
|---|---|
| `data` | `application/vnd.sdmx.data+json;version=2.1.0` |
| `structure`, `availability` | `application/vnd.sdmx.structure+json;version=2.1.0` |
| `schema` | `application/vnd.sdmx.schema+json;version=2.1.0` |
| `metadata` | `application/vnd.sdmx.metadata+json;version=2.1.0` |
| `registration` | `application/vnd.sdmx.registry+xml;version=3.1.0` |

SDMX-CSV additionally accepts `labels`, `timeFormat` and `keys` parameters on the media
type. Full catalogues per resource are in the matching reference file.

## Status codes worth knowing by heart

| Code | Meaning in this API |
|---|---|
| `200` / `204` | Success / matched nothing (healthy, not an error) |
| `304` | Unchanged since `If-Modified-Since` / `If-None-Match` — serve your cache |
| `400` | The query does not comply with the API grammar — lint it |
| `401` / `403` | Not authenticated / authenticated but not permitted |
| `404` | The artefact itself does not exist |
| `406` | The service cannot produce the requested `Accept` type |
| `409` | Maintenance conflict — versioning violated, references missing or would break |
| `413` / `414` | Response too large / URL too long — narrow the query or use POST where offered |
| `422` | Syntactically valid but semantically wrong |
| `501` | A standard endpoint this service has not implemented |

## Working through a request

1. **Discover** what exists: `/structure/dataflow/*/*/*?detail=allstubs`.
2. **Learn the shape**: `/schema/dataflow/{agency}/{id}/{version}` for validation rules, or
   `/availability/…` with `mode=available` to find which codes actually have data — that is
   what makes a cascading query form work without dead ends.
3. **Fetch the data**, narrowing with `key` and/or `c[…]`, and use `updatedAfter` for
   incremental pulls rather than re-downloading everything.
4. **Maintain** structures with POST/PUT/DELETE per `references/maintenance.md`.

State which SDMX version an answer assumes when it matters — 2.1 is still widely deployed
and behaves differently from 3.0/3.1. And when you produce a URL, lint it first.
