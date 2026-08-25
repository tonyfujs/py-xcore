---
name: sdmx-json
description: Deep reference for SDMX-JSON, the JSON transmission format of the SDMX standard - reading, writing, decoding, validating and converting SDMX-JSON data, structure and metadata messages (2.0/2.1 in depth; 1.0 recognised). Use whenever an actual SDMX-JSON payload is in play - a response from ECB, Eurostat, OECD, IMF, BIS, World Bank, .Stat or an FMR/registry containing data.structures, dataSets or dimensionAtObservation; flattening observations to CSV or a DataFrame; resolving series/observation keys or index-encoded values; explaining why an observation array is shorter or longer than the attribute list; building or debugging Merge/Replace/Delete messages; validating against the SDMX-JSON schemas. Goes deeper on the wire format than general SDMX skills - prefer it when the question is about the JSON itself, and never decode the index encoding from memory. Not for REST URL grammar, pysdmx API usage, SDMX-CSV/SDMX-ML files, or information-model questions without a JSON payload.
compatibility: Bundled scripts need Python 3.11 or newer and run on the standard library alone; full JSON Schema validation additionally needs jsonschema[format] 4.18 or newer.
metadata:
  format-version: "SDMX-JSON 2.1.0 (SDMX 3.1)"
  source: "https://github.com/sdmx-twg/sdmx-json"
  provenance: "Distilled from the SDMX-TWG sdmx-json repository (copyright SDMX, sdmx.org); see assets/schemas/PROVENANCE.md"
---

# SDMX-JSON

SDMX-JSON is the JSON transmission format of the SDMX standard (ISO 17369). It is not
"just JSON": the data message uses an index-based encoding whose rules are strict,
partly counter-intuitive, and in two places underspecified. Do not decode or author it
from memory - use the algorithm below, the bundled scripts, and the reference files.

## The three message types, and telling them apart

One envelope (`$schema`?, `meta`, `data`?, `errors`?), three payloads. Look at the keys
of the `data` object:

| `data` contains | Message type | Normative schema (bundled) |
|---|---|---|
| `structures` (array) + `dataSets` | **data** | `assets/schemas/sdmx-json-data-schema.json` |
| artefact arrays (`dataStructures`, `codelists`, `dataflows`, ...) | **structure** | `assets/schemas/sdmx-json-structure-schema.json` |
| `metadataSets` | **metadata** | `assets/schemas/sdmx-json-metadata-schema.json` |

**Version detection is structural, never `$schema`-based** - `$schema` is optional
(only recommended) and 1.0 messages predate it:

- `data.structures` is an **array** -> SDMX-JSON 2.x (this skill's depth; 2.1.0 documented here, 2.0.0 near-identical).
- `data.structure` is a single **object** -> SDMX-JSON 1.0 (SDMX 2.1) - still served
  live as `application/vnd.sdmx.data+json;version=1.0.0`. Different layout; see
  `references/common-elements.md`, section "Recognising SDMX-JSON 1.0". The bundled
  scripts detect it and refuse with a pointer rather than misdecoding.

**Check `errors` first.** `data` and `errors` can coexist in a 2.x message (partial
responses); each entry is a `statusInformation` object. The scripts print them to
stderr before any output.

## Core mental model

- `data.structures[n]` **describes**; `data.dataSets[m]` **references**. A dataSet
  points to its structure via `dataSets[m].structure` (an index, default 0);
  `structures[n].dataSets` is the reverse index.
- Components live at four levels: `dataSet`, `dimensionGroup`, `series`,
  `observation`. Dimensions and attributes may sit at any level; measures are always
  at `observation`. A level placement is per-message (it reflects the query, e.g.
  `dimensionAtObservation`), not the DSD.
- A dataSet is either **grouped** (`series` object) or **flat** (`observations`
  object) - never both.
- The whole message is one **ACID transaction**: dataSets are processed in order, and
  a message may bundle e.g. a `Delete` dataSet with a `Replace` one.

## The decode algorithm

Follow these steps in order for any 2.x data message. Every step is load-bearing;
each has a sample in `assets/samples/` that breaks a shortcut.

1. **Resolve the structure** for each dataSet: `structures[dataSet.structure or 0]`.

2. **Establish the measures.** If the structure has **no `measures` key at all**, there
   is exactly one implicit measure, `OBS_VALUE`, in position 0 of every observation
   array (backward-compatibility rule; ECB-style messages do this - see
   `exr-time-series.json`). If `measures` is **present but empty**, there are zero
   measures (a legal SDMX 3.x DSD). Never test the key with falsiness.

3. **Know each component's encoding: index or literal.** A component whose definition
   carries a `values` array is referenced from dataSets **by index into that array**;
   a component without one carries **literal values** in place. Both occur in one
   observation: `[1.5931, "2013-03-18T11:00:00", 0]` is a literal measure, a literal
   EMBARGO_TIME, and an indexed OBS_STATUS (`constructed-sample-full.json`).
   Dimensions always have `values`; measures and attributes vary per component.

4. **Resolve a component-value object polymorphically**: it may be `{id, name, names}`
   (coded), `{value}` (non-coded - exr's TITLE and TIME_PERIOD), `{values: [...]}`
   (when maxOccurs is greater than 1), or name/names-only. Resolution order:
   `id` -> `value` -> `values` -> `name`. A `values` array **may contain null
   entries** - referencing that index means "no value reported" (the fixture's
   OBS_STATUS does exactly this). Data values themselves may be scalars, arrays
   (multi-valued), or localized `{lang: text}` objects.

5. **Decode keys.** Series keys are colon-joined indexes over
   `structure.dimensions.series` *in array order*; observation keys over
   `structure.dimensions.observation`. Pattern `^[0-9]+(:[0-9]+)*$` - no empty slots,
   no `~`. A flat dataSet may reuse a structure that declares dimensions at series
   level; its observation keys then span series ++ observation dims combined.
   `keyPosition` is the DSD sort order for building the REST key
   (`D.USD.EUR.SP00.A`) - it can be non-contiguous (agri.json has 0,2,3) and is
   **never** an index into anything.

6. **Parse observation arrays** as `[all measures] + [all observation-level
   attributes] + [annotation indexes]`, in declaration order. The arity is variable:
   - trailing attributes may be **omitted** when unset or equal to their `default`;
   - if **any annotation index is present, all attribute positions must be filled**;
   - entries beyond measures+attributes are indexes into `structure.annotations`.

7. **Apply the null-vs-omission policy.** An *omitted* trailing attribute resolves to
   the component's declared `default`. An *explicit null* means "no value reported"
   and is NOT the default. (Null-with-default is genuinely underspecified in the
   spec; this skill's policy - document which reading you used when it matters.)
   Intentionally-missing values are the strings `"NaN"` (numeric) and `"#N/A"`.

8. **Decode `dimensionGroupAttributes` keys in presentation order.** One slot per
   dimension *presented in the message*, ordered `dimensions.dataSet ++ series ++
   observation`. Empty slot = dimension outside the partial key; `~` = switched off.
   Width = count of presented dimensions, never derived from keyPosition. (The field
   guide's prose suggests DSD order, but the normative samples decode only in
   presentation order - `references/data-message.md` documents the tension.) The
   value array is `[all dimensionGroup attributes] + [annotation indexes]`, rules of
   steps 6-7; null entries mean the attribute is not attached at this combination.

9. **Respect dataSet-level and series-level values**: dataSet-level dimensions and
   attributes carry exactly one value (their index is always 0, or the value is
   literal); series-level attributes are positional over `attributes.series` with the
   same omission rules; `action` (default `Merge`) plus `validFrom`/`validTo` scope
   the whole dataSet - keep them attached to every row you emit.

10. **Watch for `detail=` responses**: `detail=serieskeysonly` gives empty observation
    arrays, `dataonly` measure-only ones, and `nodata` arrays with the measure
    **dropped from the front** with no in-band signal - naive positional decode reads
    an attribute as the measure. There is no marker; infer from context or the shape.

## Reach for the scripts first

Both are stdlib-only, Python 3.11+, and implement every rule above. Run them instead
of hand-decoding; hand-decode only to explain.

```bash
# tidy rows (CSV default; NOT normative SDMX-CSV - see cookbook)
python3 scripts/flatten_data_message.py MSG.json -o out.csv
python3 scripts/flatten_data_message.py MSG.json --format jsonl --labels --lang fr
python3 scripts/flatten_data_message.py MSG.json --dataset 4 --detail nodata
python3 scripts/flatten_data_message.py --self-test   # golden-fixture regression

# tier 1: stdlib semantic checks (index ranges, key arity, array layout...)
python3 scripts/validate_message.py MSG.json
# tier 1 + tier 2 (normative JSON Schema; formats are oneOf discriminators)
uv run --with 'jsonschema[format]>=4.18' scripts/validate_message.py MSG.json
```

Flatten defaults: all dataSets with `DATASET`/`ACTION` (and `VALID_FROM`/`VALID_TO`)
columns prepended, attributes on (`--no-attributes` to drop), annotation tails
consumed (`--annotations` to surface), omitted attributes resolved to defaults
(`--raw` to disable). It warns on suspected `nodata` shapes and on out-of-range
indexes (resilient; the validator errors on them instead).

## Where to look things up

| Question is about... | Read |
|---|---|
| Data-message fields in full: component objects, `format`/maxOccurs, attribute relationships, action semantics (Merge/Replace/Delete), updatedAfter/includeHistory responses, the DGA ordering evidence, type mapping | `references/data-message.md` |
| Structure messages: the 37 artefact arrays, maintainable/ItemScheme properties, DSD anatomy, constraints, links | `references/structure-message.md` |
| Metadata messages: metadataSet, targets, recursive attributes, HTTP-verb actions | `references/metadata-message.md` |
| The envelope: meta/header, localised text, link objects, annotations, statusInformation, version detection, **SDMX-JSON 1.0** | `references/common-elements.md` |
| Worked end-to-end recipes: decode to CSV, author Replace/Delete messages, extract codelists, walk a metadata set, SDMX-CSV lead columns | `references/cookbook.md` |

Route away what is out of scope here: REST URL grammar and Accept headers belong to a
general SDMX reference (the `sdmx` skill if installed); pysdmx API questions to
`pysdmx`; VTL to `vtl-expert`. This skill is the wire format itself.

## Traps

- **Absent vs empty `measures`** (step 2) - falsiness tests misread one or the other.
- **`keyPosition` is a sort key** with possible gaps - indexing an array with it, or
  sizing DGA keys as max(keyPosition)+1, breaks on real messages (agri.json).
- **DGA slots are presentation-ordered** (step 8) - keyPosition-ordered decoding
  passes some messages and silently corrupts others.
- **The annotation tail** (step 6) - a decoder unaware of it emits annotation indexes
  as attribute values; one that requires fixed arity rejects valid messages.
- **`values` entries can be null** - "no value" encoded by index (step 4).
- **Wildcarded deletes are encoded by omission**, not empty key slots (the schema
  forbids `::` in series/observation keys): delete a whole series by presenting only
  the series-key dimensions and omitting the rest. Deletion applies at the lowest
  level of detail provided.
- **Real-world messages can be internally inconsistent** - the SDMX-TWG's own
  exr-action-delete sample flips its attribute declaration order relative to its
  arrays. Decode resiliently, validate loudly.
- **Authoring tip**: writers may omit `values` arrays for attributes and measures and
  write literals, sidestepping index bookkeeping entirely (dimensions still need
  `values`). Cheapest correct way to produce a message - see the cookbook.
- **The first link must identify the queried artefact** (dataflow/DSD/provision
  agreement) by URN in `structure.links` - consumers rely on it.
