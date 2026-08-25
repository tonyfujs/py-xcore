# SDMX-JSON Data Message 2.1.0 — field reference

Distilled from the normative field guide (`data-message/docs/1-sdmx-json-field-guide.md`
in sdmx-twg/sdmx-json, "FG" below) and verified against the normative samples. The
envelope (`meta`, localised text, links, annotations, statusInformation) is in
`common-elements.md`; worked recipes in `cookbook.md`.

## Contents

1. [Message and data objects](#1-message-and-data-objects)
2. [structure](#2-structure)
3. [component](#3-component)
4. [Component values](#4-component-values)
5. [dataSet](#5-dataset)
6. [series and observations](#6-series-and-observations)
7. [dimensionGroupAttributes](#7-dimensiongroupattributes)
8. [Actions and transactional semantics](#8-actions-and-transactional-semantics)
9. [updatedAfter, includeHistory, asOf and detail responses](#9-updatedafter-includehistory-asof-and-detail-responses)
10. [Type mapping and missing values](#10-type-mapping-and-missing-values)
11. [Known spec gaps and sample inconsistencies](#11-known-spec-gaps-and-sample-inconsistencies)

## 1. Message and data objects

Top level: `$schema` (string, optional but recommended — identifies the format
version), `meta` (required), `data` (optional), `errors` (optional array of
statusInformation). `data` and `errors` CAN coexist (partial response; FG L57).

`data`:
- `structures` — array of [structure](#2-structure) objects. Since SDMX 3.0 a query
  can span several structures; each gets its own entry and its own dataSets.
- `dataSets` — array of [dataSet](#5-dataset) objects. **Order matters**: the message
  is one ACID transaction processed in dataSet order (FG L215, L711).

## 2. structure

Structural metadata needed to interpret the data. Properties:

| Property | Type | Notes |
|---|---|---|
| `links` | array | **The first link must identify what was queried** — dataflow, DSD, or provision agreement — and must include the URN (FG L236, bolded norm). Consumers key on it (e.g. for SDMX-CSV STRUCTURE columns). |
| `name`/`names`, `description`/`descriptions` | string/object | Localised text (common-elements.md). |
| `dimensions` | object | Levels `dataSet` / `series` / `observation`, each an array of [components](#3-component). |
| `measures` | object | Level `observation` only. **Absent key = one implicit `OBS_VALUE`** whose values are written literally into dataSets (2.x backward-compat, FG L242). **Present but empty = zero measures** (legal for SDMX 3.x DSDs). SDMX 3+ writers should always include it. |
| `attributes` | object | Levels `dataSet` / `dimensionGroup` / `series` / `observation`. Includes reference-metadata attributes. |
| `annotations` | array | Referenced *by index* from structure, components, component values, dataSets, series and observations. |
| `dataSets` | array of int | Indexes of the dataSets this structure describes (reverse of `dataSet.structure`). Omitted = describes all. |

Level placement is per-message: it mirrors the query (`dimensionAtObservation=D` puts
dimension D at `observation`; single-valued dimensions go to `dataSet` level — FG
L280 recommends presenting every single-valued dimension/attribute there).

## 3. component

One dimension, measure, or attribute as used in this message (FG L334-L362):

| Property | Applies to | Notes |
|---|---|---|
| `id` | all | Component ID. |
| `name`/`names`, `description`/`descriptions` | all | Localised. |
| `keyPosition` | dimensions (mandatory) | Position in the **DSD**, 0-based, consistent with the REST key order (`D.USD.EUR.SP00.A`). A **sort key, possibly non-contiguous** (agri.json declares 0,2,3) — never an array index, never a slot count. |
| `roles` | all, optional | Concept IDs from the SDMX cross-domain concepts (FREQ, TITLE, UNIT_MEASURE, DECIMALS, REF_AREA...). Strongly recommended for visualisation-relevant components. |
| `isMandatory` | measures/attributes | Default false. |
| `relationship` | data attributes (mandatory), reference-metadata attributes (optional) | Attachment as defined in the DSD: `{"dimensions": [ids]}`, `{"observation": {}}`, `{"dataflow": {}}`, or legacy `{"primaryMeasure": "OBS_VALUE"}` (deprecated alias for observation-level; FG L443). Physical placement in the message may be lower than the DSD attachment. |
| `format` | non-enumerated components | Representation facets: `dataType`, `minOccurs`, `maxOccurs`, `isMultiLingual`, min/max, pattern, `isSequence`... Determines value shape (below). |
| `default` | attributes only | Applies when **no value is provided** for the component (FG L355). See omission-vs-null in section 6. |
| `minOccurs`/`maxOccurs` | measures/attributes | May appear **at component level or inside `format`** — both occur in the wild (agri's SOURCE has them inside `format`). Effective value: component-level, else format-level, else 1. `maxOccurs` may be `"unbounded"`. maxOccurs > 1 = multi-valued (array values). |
| `values` | see below | Array of [component values](#4-component-values). |
| `links`, `annotations` | all, optional | Annotations by index. |

**`values` presence decides the encoding** (FG L338-L340, L360):
- **Dimensions**: always required (dataSets reference them by index) — except
  dimensions used solely for `dimensionGroup`-level attribute keys.
- **Measures**: include when coded; otherwise measure values are written literally
  into dataSets.
- **Attributes**: include when coded, or whenever presented at dataSet/dimensionGroup/
  series level to avoid repetition; non-coded observation-level attributes may write
  literals directly.
- Components at `dataSet` level can carry **exactly one** value (index always 0).

## 4. Component values

A component-value object is **polymorphic** — resolve in this order:

| Shape | When | Example |
|---|---|---|
| `{id, name, names, ...}` | coded (codelist) values | `{"id": "A", "name": "Normal value"}` |
| `{value}` | non-coded, maxOccurs = 1 | exr TITLE: `{"value": "New Zealand dollar (NZD)"}`; `value` may itself be a localized `{lang: text}` object when `isMultiLingual` |
| `{values: [...]}` | non-coded, maxOccurs > 1 | array, possibly of localized objects |
| `{name, names}` only | labels without ids (seen in FG examples) | resolve to the best-language name |

Time-period values add `start`/`end` (ISO instants bounding the period).
A `values` array **may contain `null` entries**: referencing that index encodes "no
value reported" (constructed-sample-full's OBS_STATUS = `[null, {"id": "A"}]`, with an
x-comment explaining index 0 shortens the message).

Reported (data-side) values are, per component: an index (int), an array of indexes,
a literal scalar, a literal array (multi-valued), or a localized object — decided by
the component's `values` presence (section 3), never by inspecting the value itself.

## 5. dataSet

Where the observations live. Properties (FG L666-L703):

| Property | Notes |
|---|---|
| `structure` | Index into `data.structures`; **default 0** when omitted. |
| `action` | `Merge` (default) / `Replace` / `Delete`; `Append`/`Information` deprecated (= Merge). Section 8. |
| `reportingBegin`/`reportingEnd`, `publicationYear`/`publicationPeriod` | Reporting/publication scope. |
| `validFrom`/`validTo` | Validity window — essential in includeHistory responses. |
| `links`, `annotations` | Annotations as indexes into `structure.annotations`. |
| `attributes` | Positional array over `structure.attributes.dataSet`: value or index per component. Indexes here are **always 0** (dataSet-level components have one value). `null` = no value. |
| `dimensionGroupAttributes` | Section 7. |
| `series` XOR `observations` | Grouped vs flat presentation — **never both** in one dataSet (FG L701-702). |

Note there is no dataSet entry for dataSet-level *dimensions*: they are single-valued
by construction, so the value is `structure.dimensions.dataSet[i].values[0]`.

## 6. series and observations

**Series** (`dataSet.series`): keys are colon-joined indexes over
`structure.dimensions.series` **in array order** (`"0"`, `"0:4"`, ...), pattern
`^[0-9]+(:[0-9]+)*$` — no empty slots, no `~` (wildcarding is by omission; section 8).
Each value object has:
- `annotations` — indexes into `structure.annotations`;
- `attributes` — positional over `structure.attributes.series` (index or literal per
  component; `null` = no value; trailing omission rules below);
- `observations` — as follows.

**Observations**: keys are colon-joined indexes over
`structure.dimensions.observation` in array order. (A flat dataSet reusing a
structure that declares dimensions at series level spans series ++ observation dims
combined — constructed-sample-full dataSets 1-4 do this.) Each value is an array:

```
[ all measures ..., all observation-level attributes ..., annotation indexes ... ]
```

in declaration order (FG L1157-L1171). Arity is variable:

- **Trailing attributes may be omitted** when the attribute is unset **or equals its
  declared `default`** (FG L1163-65). The guide's own worked example decodes an
  omitted attribute *to* its default (FG L1018-21).
- **If any annotation index is present, every attribute position must be filled**
  (`null` as placeholder).
- **Explicit `null`** = value not reported for this observation (FG L1167) — under
  this skill's policy that is *not* the same as omission for a defaulted component;
  the spec does not settle null-with-default (section 11).
- Entries beyond measures + attributes are **annotation indexes** (ints into
  `structure.annotations`).

Measure and literal-attribute entries are typed: number/integer/string/boolean,
localized object, or array of those (multi-valued); `null` for a not-reported value.

## 7. dimensionGroupAttributes

Attribute values attached to a *partial* dimension combination (between dataSet and
series level), `{key: array}` pairs (FG L774-L795).

**Key**: one slot per dimension **presented in the message**, colon-separated, in
**presentation order** `structure.dimensions.dataSet ++ series ++ observation` (array
order within each level). Empty slot = dimension not part of the partial key; `~` =
dimension switched off for a higher-level reference-metadata attribute. Slot count =
total presented dimensions — never keyPosition-derived (keyPositions have gaps).

> Evidence note: FG L782 prose ("well-defined position ... independently from the
> level") reads as DSD order, but both normative samples decode **only** in
> presentation order — constructed-sample-full's `"0::0::0:"` (dims at
> dataSet=[FREQ,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX], series=[CURRENCY],
> obs=[TIME_PERIOD]) marks {FREQ, EXR_TYPE, CURRENCY}, exactly matching UNIT_MEAS's
> `relationship.dimensions`; keyPosition order would over-index the single-valued
> EXR_SUFFIX. agri.json (keyPositions 0,2,3; three-slot keys `"::1"`, `"0:0:"`)
> confirms the width rule. Follow the samples.

**Value array**: `[all dimensionGroup attributes ...] + [annotation indexes ...]`,
with the section-6 omission/null rules. A `null` attribute entry means the attribute
is not attached at this particular combination (each key carries positions for *all*
dimensionGroup attributes, even those with different relationships — agri keys
`"::N"` carry SOURCE (rel: TIME_PERIOD) with SERIES_COMMENT null, keys `"0:N:"`
carry SERIES_COMMENT (rel: FREQ, REF_AREA) with SOURCE null).

The name/value pair exists only when at least one attribute or annotation applies.

## 8. Actions and transactional semantics

Per dataSet; the message is one ACID transaction, dataSets processed in order
(FG L684-L720). "Delete"/"Replace" address logical content — services supporting
`updatedAfter`/`includeHistory`/`asOf` retain history rather than physically deleting.

- **`Merge`** — update/insert. Non-dimensional components may be omitted or null
  (only provided values merge); multi-valued values are replaced whole; no deletions.
  All impacted observations get a new timestamp.
- **`Replace`** — full replacement at fixed "replacement levels": whole observations,
  and whole attribute sets at specific dimension combinations. Within a level,
  omitted values are **deleted**, provided ones inserted/updated. Values above
  observation level merge. Replacing something non-existent is not an error.
- **`Delete`** — deletion at the **lowest level of detail provided**. Any component
  including dimensions may be omitted (dimensions: empty/absent, others: null or
  absent) — that is how wildcarding works. Delete a whole series by presenting only
  its series-key dimensions and omitting time/observations; delete a whole dataSet
  with a fully wildcarded (empty) key. For non-dimensional components any valid value
  suffices to target that component's value. Empty observation arrays are legal.
  Series/observation **keys themselves never contain empty slots** — omission happens
  at the structure/message level, not inside a key.
- "Replace all" = a `Delete` dataSet with a wildcarded key + a `Merge`/`Replace`
  dataSet, bundled in one message (exr-action-delete.json bundles Replace+Delete).

## 9. updatedAfter, includeHistory, asOf and detail responses

Recommended response shapes for GET queries (FG L713-L721):

| Query | Response dataSets |
|---|---|
| plain | one `Replace` dataSet |
| with `detail`/`attributes`/`measures` params | one `Merge` dataSet |
| `updatedAfter` | `Delete` dataSet (removals) + `Replace` or `Merge` dataSet (changes) — enough to replicate the source exactly |
| `includeHistory` | several Delete/Replace/Merge dataSets, each bounded by `validFrom`/`validTo` |
| `asOf` | as plain/detail, validity bounded to the requested instant |

Flattening such responses **must keep ACTION (and validity) per row** or deletions
become indistinguishable from data — `flatten_data_message.py` prepends
DATASET/ACTION/VALID_FROM/VALID_TO columns by default.

`detail=` reshapes observation arrays with **no in-band marker**:
`serieskeysonly` -> empty arrays; `dataonly` -> measures only (decodes naturally via
trailing omission); `nodata` -> **measures dropped from the front**, so positional
decode misreads the first attribute as the measure. constructed-sample-full dataSets
2-4 exhibit all three (marked only by `x-comment` extension keys). The FG never
documents this; treat it as a known gap and use `--detail nodata` when flattening.

## 10. Type mapping and missing values

| SDMX data type | JSON type |
|---|---|
| Numeric, Long, Short, Float, Double | number |
| Integer, Count | integer |
| Boolean | boolean |
| everything else (strings, periods, URIs...) | string |

Multi-valued -> JSON array of the above; localized -> `{lang: text}` object;
no value -> `null`. **Intentionally missing** (even when mandatory): `"NaN"` for
numeric types, `"#N/A"` for everything else — as strings (FG L1328-L1353).

## 11. Known spec gaps and sample inconsistencies

Established while building this skill; decide policy consciously when they bite:

1. **DGA slot order**: FG prose implies DSD order; normative samples require
   presentation order (section 7). This skill follows the samples.
2. **Null-with-default**: FG defines omission -> default and null -> no value, but
   never says whether an explicit null on a defaulted component means "default" or
   "nothing". This skill decodes it as "no value reported"; say so when it matters.
3. **`detail=` shapes** (section 9) are entirely undocumented in the FG.
4. **exr-action-delete.json is internally inconsistent**: it declares
   `attributes.observation = [TITLE, OBS_STATUS]` but its arrays were authored for
   `[OBS_STATUS, TITLE]` (as exr-cross-section declares) — index 1 lands out of range
   on the 1-value OBS_STATUS. Real-world messages have such bugs too: decode
   resiliently (warn, keep raw), validate loudly.
5. **generated-sample.json is schema-fuzz output**: schema-valid, semantically
   random (out-of-range indexes, series+observations mixed, wrong DGA widths). It is
   a ready-made negative fixture for semantic validators — never a decode target.
6. **`minOccurs`/`maxOccurs` live in two places** (component and `format`) — both
   occur in normative samples; take component-level first, then format, then 1.
