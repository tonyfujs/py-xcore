# xcore SDMX API — as-built documentation

The service at `https://idpms-qa.worldbank.org/disseminate/sdmx` describes
itself nowhere: no OpenAPI description, no service root, no discovery endpoint.
Its vendor documents the product it runs, but not how this deployment behaves.
This directory is that description, reconstructed by probing.

## Which API, and whose documentation

xcore is a deployment of the **sxs** SDMX server (`meta.server: "sXs"` on every
response), which answers two REST APIs. **Everything here is the v3 API, and
only the v3 API is to be used:**

| Path | sxs API | Standard |
|---|---|---|
| `/disseminate/sdmx/…` | v3, the default | SDMX-REST v2.x (SDMX 3.0) |
| `/disseminate/v3/sdmx/…` | v3, named explicitly | the same |
| `/disseminate/v2/sdmx/…` | v2 | SDMX-REST v1.x (SDMX 2.1) |

Every URL in this directory uses the first form. Mind the numbering: the
vendor's "v3" is SDMX-REST **v2.x**, so the "v2.0.0" that appears throughout is
the standard, never the v2 API.

The vendor's documentation is at <https://sxs.dbmx.io/guide/> — the
[API](https://sxs.dbmx.io/guide/API/index.html),
[output formats](https://sxs.dbmx.io/guide/Formats/index.html) and
[authorization](https://sxs.dbmx.io/guide/Authorisation/index.html) pages are
the relevant ones — and the source is published at
<https://gitlab.com/dbmx/sxs>. Read them with two cautions:

- **They describe the vendor's current release, not QA's.** QA differs in places
  (the vendor documents that `limit` counts series on a series request; QA
  counts observations), so a vendor statement is a lead to probe, not an
  observation. What was observed is in `openapi.yaml`; what the vendor documents
  and nobody has probed is listed under "Unverified surface" in
  `DEVIATIONS.md`. Most of the leads were settled against QA on 2026-11-27.
- **They are not the baseline.** The deviation register measures the service
  against SDMX. A behaviour the vendor documents is still a deviation when SDMX
  says otherwise.

| File | What it is |
|---|---|
| [`openapi.yaml`](./openapi.yaml) | OpenAPI 3.1 description of what the service **actually does** |
| [`DEVIATIONS.md`](./DEVIATIONS.md) | Numbered deviations from SDMX 3.0, with evidence and severity |
| [`examples/`](./examples/) | Response payloads captured verbatim from the live service |
| [`examples/publish/`](./examples/publish/) | Request bodies the write probes and workflows send (`workflow-*` for the latter; the generated collections hold them, so these files are not for importing into Insomnia), and write-side responses captured verbatim (`*-response.*`) |
| [`schemas/`](./schemas/) | Vendored normative SDMX-JSON **2.0.0** schemas — the baseline |
| `index.qmd`, `deviations.qmd`, `_quarto.yml` | The published site — see *Published documentation* |
| `_profile.py`, `_render.py` | What the published pages are built from |
| `_sri.py`, `cdn.json` | The pinned Swagger UI build and its integrity digests |
| [`probes.yaml`](./probes.yaml) | Every probe request, what it shows today and what SDMX requires — the source of the collections and of `make api-probe` |
| [`workflows.yaml`](./workflows.yaml) | Five basic workflows (list dataflows, a dataflow with its references, its data, a codelist update, a dataset update) and what a working service returns at each step, plus one environment per xcore instance (DEV, QA, PROD) — the source of the workflows collection |
| [`insomnia/`](./insomnia/), [`postman/`](./postman/) | Generated request collections, one test per request (`make insomnia`, `make postman`): the deviation register's (Insomnia v4 JSON), and in `insomnia/` also the basic workflows' (Insomnia v5 YAML, what Insomnia 13 exports) |
| `manifest.json`, `requirements.txt`, `.python-version` | Posit Connect deployment config |

## Start here

If you are about to write code against this API, read
**"Read this before writing a client"** in `openapi.yaml`'s `info.description`,
or the seven `data-loss` entries in `DEVIATIONS.md`. They cover the ways this
service returns wrong results with a `200` and no warning — which no amount of
careful SDMX knowledge will protect you from.

## Published documentation

This directory is also a **Posit Connect deployment**. Connect targets a
repository, a branch and a directory, and runs `git archive` over that
directory — so everything the render needs lives here, including
`.python-version` and `requirements.txt`, which the repository root's copies do
not cover.

`index.qmd` renders `openapi.yaml` as a Swagger UI console; `deviations.qmd`
renders `DEVIATIONS.md` with a stable `#d-nn` anchor per entry, and every
`` `D-nn` `` citation in the description links to it. That cross-link is the
main reason this is worth publishing rather than pointing people at the raw
file: the backlog entry is one click from the operation that suffers it.

Nothing environment-specific is committed. One repository, N content items:

| Variable | Example | If unset |
|---|---|---|
| `XCORE_BASE_URL` | `https://idpms-qa.worldbank.org/disseminate/sdmx` | the server declared in `openapi.yaml` is kept |
| `XCORE_ENV_LABEL` | `QA` | omitted from the title and the banner |
| `XCORE_TRY_IT_OUT` | `true` | the "Try it out" control is not offered |
| `XCORE_TRY_IT_OUT_WRITES` | `true` | write operations have no Execute button (needs `XCORE_TRY_IT_OUT` as well) |

Every page carries a banner naming the environment and stating that only the QA
instance was ever verified — see *Caveats* below for why that matters.

### Publishing a change — read this before editing anything here

**Connect redeploys only when `manifest.json` changes.** A content edit that
leaves it alone publishes nothing: the site keeps serving the previous revision,
and nothing anywhere reports an error. So any commit that touches this directory
must also refresh the manifest:

```bash
make api-manifest   # regenerate manifest.json — ALWAYS, after any change here
```

`.github/workflows/docs.yml` fails a pull request that changes this directory
without it, because the failure mode is otherwise invisible.

### Rendering it locally

```bash
make api-site           # renders into docs/api/_site
make api-site-preview   # live preview
XCORE_ENV_LABEL=QA XCORE_BASE_URL=https://example.org/sdmx make api-site
```

### The renderer

Swagger UI is loaded from jsDelivr at a pinned version, with a
[subresource-integrity](https://developer.mozilla.org/docs/Web/Security/Subresource_Integrity)
digest committed in `cdn.json`. Without `integrity`, a tampered CDN response
would execute in every reader's browser; with it, a tampered file simply fails
to load. The page **refuses to render** when a digest is missing, rather than
quietly dropping the attribute.

```bash
make api-sri         # fetch the pinned assets and write the digests
make api-sri-check   # verify the committed digests, changing nothing
```

This is a deliberate divergence from the sibling `fmr-openapi` repository, which
vendors the Swagger UI bundle instead. That repository must work for readers who
cannot reach a CDN; this one is published where they can. It is a decision, not
drift.

**"Try it out" is off by default.** The 15 `GET`s are anonymous, so executing
them is harmless; the one `POST`, one `PUT` and one `DELETE` (structure
maintenance) have their own switch, below. The QA service does send
`Access-Control-Allow-Origin: *` and answers CORS preflights (verified
2026-10-19), but another instance may not — and without that header every
request from the published page fails with an opaque *Failed to fetch*. Check
before enabling `XCORE_TRY_IT_OUT`:

```bash
BASE="${XCORE_BASE_URL:-https://idpms-qa.worldbank.org/disseminate/sdmx}"
curl -sS -o /dev/null -D - -H "Origin: https://example.org" \
  "$BASE/structure/dataflow/TN1/MILLED_RICE/1.0" | grep -i access-control
```

**This has to be a `GET`.** `curl -I` sends `HEAD`, and `D-44` records that
`HEAD /structure/...` returns `400` on this service where `GET` returns `200` —
so a `HEAD` probe reports no CORS headers whether or not they exist, and would
talk you out of enabling a console that works. `-o /dev/null -D -` discards the
body and keeps the headers.

**Writes have their own switch.** With `XCORE_TRY_IT_OUT_WRITES=true` as well,
POST, PUT and DELETE get an Execute button, and every page's banner says that
the page changes data. QA's CORS preflight allows them (verified 2026-11-06).
But the browser has none of the sandbox guard, so set this only on a QA content
item whose readers hold write keys. The API key typed into Authorize is never
persisted. Every write's example targets the sandbox agency `PYXCORE_TEST`, so
an untouched Execute never aims at real data (`TestTryItOut` checks it).

**Every `GET` runs as it loads.** Press "Try it out", then "Execute", with
no field typed in, and you get a working response: data, structures or
availability for `TN1:MILLED_RICE(1.0)`, or the documented status where the
operation is unimplemented. That works only because each path parameter's sample
value sits in the parameter's own `example`. Swagger UI 5.32.15 fills fields
from `example`, `examples` (the named map) and `schema.default`, but never from
a JSON Schema `examples` array; a value kept only there leaves the field blank,
and Swagger UI refuses to send. `TestTryItOut` in
`tests/test_openapi_contract.py` guards both halves: offline, that every
required field is prefilled; under `make contract`, that each untouched request
works on QA.

## What "as-built" means

The document describes observed behaviour, not intended behaviour. Where the two
differ, the spec documents reality and `DEVIATIONS.md` records the gap, with the
affected operation carrying an `x-sdmx-deviation` extension pointing back at the
entry.

That choice makes the spec directly usable: it validates against the live server
today, so contract tests fail on a *regression* rather than failing permanently on
known gaps. The deviation register is the backlog for the API team.

Two extensions carry the metadata:

- `x-implementation-status` — `implemented` | `partial` | `not-implemented`, on
  every operation.
- `x-sdmx-deviation` — list of `D-nn` ids, **on operations**. Parameters and
  schema properties cite ids in their prose instead; a test asserts every
  registered id is cited somewhere in the spec or listed as deliberately uncited.
- `x-sdmx-vendor-extension: true` — on schema properties SDMX-JSON does not
  define.

## The baseline is SDMX 3.0, deliberately

SDMX-REST **v2.0.0** for the wire protocol, SDMX-JSON **2.0.0** for the payloads.
See [`schemas/PROVENANCE.md`](./schemas/PROVENANCE.md) for why this matters — the
2.1.0 schemas that ship with this repo's `sdmx-json` agent skill report 3–9 errors
per payload, and every one of them is SDMX 3.1 drift rather than a real defect.

Against the correct baseline, every captured payload validates cleanly **except
one**: the empty availability result emits `values: []` where 2.0.0 requires a
non-empty array (`D-49`). That is the service's only outright schema violation —
and against the 2.1.0 schemas it was indistinguishable from four spurious errors
on the same payload. The other payload-level entries in `DEVIATIONS.md` are
undefined keys that 2.0.0 *tolerates* because its objects are open; each becomes a
hard error if the service ever moves to SDMX 3.1.

## Scope

All five SDMX 3.0 read resources are described, and `/registration` besides —
which is **not** SDMX 3.0 surface (it arrives in SDMX-REST v2.1.0) but is
documented because the service answers the path. Three work:

| Resource | Status |
|---|---|
| `/data` | implemented, plus `limit` / `offset` / `sort`, which arrive in SDMX-REST v2.2.0 |
| `/structure` | implemented for 8 of the 34 documented artefact types, plus the SDMX 2.1 `contentconstraint` |
| `/availability` | implemented for the `dataflow` context only |
| `/schema` | `501` |
| `/metadata` | normative shapes unroutable; a vendor shape aliases `/availability` |
| `/registration` | unrouted, `400` |

**Structure maintenance** was probed on 2026-11-09: `POST /structure`,
and `PUT` and `DELETE` on an artefact, are documented with exactly the responses
observed. Writes authenticate with an `x-api-key` header (2026-11-11), and a
submission is read only when labelled `application/json` (`D-65`). With both, a
`POST /structure` creates, and replaces an artefact submitted again, answered
`201` with the service's own JSON (2026-11-19, `D-66`, `D-67`). A bearer token
makes the service answer `500` (`D-62`), and the gateway blocks `PUT` and
`DELETE`, with the key too (`D-63`). What was not exercised is not documented —
see "Unverified surface" in `DEVIATIONS.md`.

## How schema depth was chosen

The envelope, the `structures` block, components and the error shape are modelled
closely — that is where a client spends its time.

The constraint schemas (`DataConstraint`, `CubeRegion`, `KeyValue`, `TimeRange`)
are **reduced to what this service emits**: `releaseCalendar`, `dataKeySets` and
`components` are omitted, and `TimeRange` models the observed
`startPeriod`/`endPeriod` branch as optional siblings rather than reproducing the
normative three-branch `oneOf`. That is the right call for an as-built document,
but it means they are not a substitute for the normative schema.

The `observations` map is deliberately loose:

```yaml
additionalProperties:
  type: array
  minItems: 0
  items:
    anyOf: [{type: number}, {type: string}, {type: 'null'}]
```

Each value is a positional array of `[measures…] ++ [attributes…] ++
[annotation indexes…]` whose **arity is controlled by the caller** (`measures=`,
`attributes=`) and which may be shorter than that, or empty. No static type
expresses it; a tuple schema would be wrong for most parameter combinations. This
generates `dict[str, list[float | str | None]]`, which is what a hand-written
decoder wants anyway.

Structure artefact arrays use a shared `MaintainableArtefact` with
`additionalProperties: true` rather than 35 per-type schemas. Transcribing the
full normative structure schema would produce 200+ models, five self-recursive
types, and no benefit to a client that consumes nine artefact types.

## Validating

```bash
make openapi     # openapi-spec-validator + oas_lint.py, offline
make test        # includes example-vs-schema conformance, offline
make contract    # replays every documented request against the live QA service
make insomnia    # regenerates insomnia/ from probes.yaml + DEVIATIONS.md and workflows.yaml, offline
```

`make openapi` is wired into `make check`, so CI covers it. `make contract` is
not — it needs network, and the default test lane is offline by contract.

## Re-deriving from scratch

Examples were captured with plain `GET`s and saved byte-verbatim, including
`meta.server` and the internal `_id`s, because the document is as-built. To
refresh:

```bash
B=https://idpms-qa.worldbank.org/disseminate/sdmx
curl -s "$B/data/dataflow/TN1/MILLED_RICE/1.0?attributes=all&measures=all&dimensionAtObservation=AllDimensions&limit=100" \
  -o examples/data-flat.json
# ... see tests/test_openapi_contract.py::LIVE_CASES for the full request list
```

`examples/error-malformed.txt` is **not** a `.json` file on purpose: it is the
literal body of a `406`, and it is not valid JSON (`D-21`). Do not run it through
a formatter — proving that it fails to parse is the point of keeping it.

## Caveats

The QA instance holds three dataflows (2026-10-19): `TN1:MILLED_RICE(1.0)` (97
observations, backed by a dataset described `"JUST TO LOAD..."`),
`WB.DEC:DF_WDI_LABOR(1.0)` (11 805) and `WB.DEC:DF_WDI_POPULATION(1.0)` (~3.08 M —
never query it without a key, a filter or a limit). Multi-version resolution and
series-level attributes still cannot be verified; those gaps are listed under
"Unverified surface" in `DEVIATIONS.md`. The data is test data: re-check
seed-dependent findings against production before reporting them as product
defects.

The service is now behind a Cloudflare edge whose WAF blocks some valid SDMX
wildcard URLs (`D-55`). `make api-probe` replays every probe in
[`probes.yaml`](./probes.yaml) and writes a dated issue report to
[`docs/testing/reports/`](../testing/reports/); the same requests are in the
Insomnia and Postman collections under [`insomnia/`](./insomnia/) and
[`postman/`](./postman/).
