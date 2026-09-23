# xcore SDMX API — as-built documentation

The service at `https://idpms-qa.worldbank.org/disseminate/sdmx` ships no
documentation of any kind: no OpenAPI description, no service root, no discovery
endpoint. This directory is that documentation, reconstructed by probing.

| File | What it is |
|---|---|
| [`openapi.yaml`](./openapi.yaml) | OpenAPI 3.1 description of what the service **actually does** |
| [`DEVIATIONS.md`](./DEVIATIONS.md) | Numbered deviations from SDMX 3.0, with evidence and severity |
| [`examples/`](./examples/) | Response payloads captured verbatim from the live service |
| [`schemas/`](./schemas/) | Vendored normative SDMX-JSON **2.0.0** schemas — the baseline |
| [`probes.yaml`](./probes.yaml) | Executable probe per deviation — the source of the Insomnia collection |
| [`insomnia/`](./insomnia/) | Generated Insomnia collection for testing the deviations by hand |
| [`viewer/`](./viewer/) | Swagger UI shell for `make api-docs` |

## Start here

If you are about to write code against this API, read
**"Read this before writing a client"** in `openapi.yaml`'s `info.description`,
or the six `data-loss` entries in `DEVIATIONS.md`. They cover the ways this
service returns wrong results with a `200` and no warning — which no amount of
careful SDMX knowledge will protect you from.

To read the description in a browser rather than as YAML, and to fire requests
at the service from it:

```bash
make api-docs    # Swagger UI on http://127.0.0.1:8080/viewer/
```

To step through the deviations by hand, import
[`insomnia/py-xcore-deviations.insomnia_v4.json`](./insomnia/) into Insomnia.
Most deviations are a control/deviation pair, so you can see the correct
response and the wrong one side by side. Run the `0 — baseline` folder first:
those are the same 13 requests `make contract` replays, and if they fail you
cannot reach the service.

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
| `/data` | implemented, plus non-SDMX-3.0 `limit` / `offset` / `sort` |
| `/structure` | implemented for 9 of ~35 artefact types |
| `/availability` | implemented for the `dataflow` context only |
| `/schema` | `501` |
| `/metadata` | normative shapes unroutable; a vendor shape aliases `/availability` |
| `/registration` | unrouted, `400` |

**Structure maintenance verbs (`POST`/`PUT`/`DELETE`) are deliberately absent.**
The probing was read-only, so they were never exercised, and documenting an
untested endpoint would be fabrication. See "Unverified surface" in
`DEVIATIONS.md`.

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
make insomnia    # regenerates insomnia/ from probes.yaml + DEVIATIONS.md, offline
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

The QA instance holds exactly one dataflow, `TN1:MILLED_RICE(1.0)` (97
observations), annotated `NonProductionDataflow=true` with the description
`"JUST TO LOAD..."`. Anything depending on multiple artefacts existing —
cross-agency wildcards, multi-version resolution, series-level attributes — could
not be verified. Those gaps are listed under "Unverified surface" in
`DEVIATIONS.md`. Re-check against production before reporting any of this as a
product defect.
