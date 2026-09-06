# Provenance

The two JSON Schemas in this directory are **verbatim, unmodified copies** of the
normative artefacts maintained by the SDMX Technical Working Group in
<https://github.com/sdmx-twg/sdmx-json> (© SDMX, <https://www.sdmx.org/>).

- Copied from branch `2.0.x`, commit `7b6924abc5695a85dd3c0e84df3a8dbaa20f55a1`
  (2026-05-20)
- Format version: **SDMX-JSON 2.0.0 (SDMX 3.0 Information Model)**

| File | Upstream path |
|---|---|
| `sdmx-json-data-schema-2.0.0.json` | `schemas/data_message/2.0.0/sdmx-json-data-schema.json` |
| `sdmx-json-structure-schema-2.0.0.json` | `schemas/structure_message/2.0.0/sdmx-json-structure-schema.json` |

## Why these are here rather than the ones in `docs/sdmx-json/`

`docs/sdmx-json/assets/schemas/` ships **SDMX-JSON 2.1.0 (SDMX 3.1)**. The xcore
service targets **SDMX 3.0** and advertises `version=2.0.0` in its own media type,
so 2.1.0 is the wrong yardstick for it.

The difference is not academic. Validating a captured payload against each:

| Payload | vs 2.0.0 | vs 2.1.0 |
|---|---|---|
| `examples/data-flat.json` | **0 errors** | 6 errors |
| `examples/structure-dataflow.json` | **0 errors** | 3 errors |
| `examples/structure-datastructure.json` | **0 errors** | 9 errors |
| `examples/availability-exact.json` | **0 errors** | 4 errors |
| `examples/availability-empty.json` | **3 errors** | 7 errors |

Every 2.1.0 error is 3.1-only drift, and the mechanism is **object closure, not
vocabulary removal**: `unevaluatedProperties: false` was introduced in 2.1 (counted:
0 occurrences in the 2.0.0 pair, 23 and 134 in the 2.1 pair), closing objects that
2.0.0 leaves open.

The keys involved were never defined where the service emits them, at either
version — `isSequence`/`isMultiLingual` exist on four text-format definitions in
both, but never on `TimeTextFormatType`; a component `type` property exists in
neither; `position` is on `DimensionType` in both and on `TimeDimensionType` in
neither. 2.0.0 tolerates them because the objects are open; 2.1 rejects them.

Using the 2.1.0 schemas would have produced a deviation register in which roughly
half the entries were wrong.

The three errors on `availability-empty.json` are **real** — empty `values` arrays
where 2.0.0 requires `minItems: 1`. They are the service's only outright schema
violation (`D-49` in [`../DEVIATIONS.md`](../DEVIATIONS.md)), and against the
2.1.0 schemas they were indistinguishable from the four spurious ones.

## Refreshing

```bash
BR=2.0.x
curl -sL -o sdmx-json-data-schema-2.0.0.json \
  "https://raw.githubusercontent.com/sdmx-twg/sdmx-json/$BR/schemas/data_message/2.0.0/sdmx-json-data-schema.json"
curl -sL -o sdmx-json-structure-schema-2.0.0.json \
  "https://raw.githubusercontent.com/sdmx-twg/sdmx-json/$BR/schemas/structure_message/2.0.0/sdmx-json-structure-schema.json"
```

Then update the commit hash above and re-run `make test`.

> **Note.** The URL the service itself advertises in `meta.schema`
> (`raw.githubusercontent.com/sdmx-twg/sdmx-json/sdmx3.0.0/data-message/tools/schemas/2.0.0/…`)
> is a **404** — that branch and path do not exist. See `D-32` in
> [`../DEVIATIONS.md`](../DEVIATIONS.md).
