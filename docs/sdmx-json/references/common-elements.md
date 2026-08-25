# SDMX-JSON Common Elements

Objects shared (near-identically) by all three SDMX-JSON 2.1.0 message types - data, structure, metadata (aligned with SDMX 3.1). Sources: the three field guides in this repo plus the normative `sdmx-json-*-schema.json` files. Section 8 covers legacy SDMX-JSON 1.0, which is OUTSIDE this repo's normative 2.1.0 scope.

## 1. Envelope and meta header

Every message is `{$schema?, meta, data?, errors?}`:

| Property | Type | Semantics |
|---|---|---|
| `$schema` | string, optional | URL of the validating JSON schema (e.g. `https://json.sdmx.org/2.1/sdmx-json-data-schema.json`); identifies the format version. Recommended but NOT required - never rely on it alone (section 7). |
| `meta` | object | Technical header, below. Required by all three schemas' root (`required: [meta]` in data schema). |
| `data` | object, optional | The payload. Its keys identify the message type (section 7). |
| `errors` | array, optional | statusInformation objects (section 5). `data` and `errors` CAN coexist. |

`meta` - schemas require `id`, `prepared`, `sender`; ANY extra members are allowed here without the `x-` prefix (e.g. `copyright`):

| Property | Type | Semantics |
|---|---|---|
| `schema` | string | DEPRECATED - replaced by root-level `$schema` (which enables automated validation). |
| `id` | string, required | Unique message id for later reference. |
| `prepared` | string, required | ISO 8601 date or date-time incl. time zone. |
| `test` | boolean | `true` = test transmission; false for normal messages. |
| `contentLanguages` | array | RFC 5646 tags of ALL languages used anywhere in the message for localised elements = languages of the intended audience (array form of HTTP `Content-Language`). First element = main language. Recommended - it is the only way to know which language singular strings are in. |
| `name` / `names` | localised pair | Name of the transmission (section 2). |
| `sender` | object, required | `{id (required), name?/names?, contacts?}`. |
| `receivers` | array | Same shape as `sender`. Useful when the service authenticates. The structure-message field guide prose says singular `receiver` object, but all three normative schemas define `receivers` (array) - accept either when reading. |
| `links` | array | link objects (section 3). |

`contact` (inside sender/receivers): `id`, localised `name/names`, `department/departments`, `role/roles`, plus string arrays `telephones`, `faxes`, `uris`, `emails`, `x400s`.

Parsing ground rules (stated in every guide): property order is undefined; a nulled property equals an absent one; later versions may add fields, so tolerate unknown properties (section 6).

## 2. Localised text

One convention everywhere: a SINGULAR property carries one best-language-match string; its PLURAL twin carries a `{languageTag: string}` map keyed by RFC 5646 (IETF) tags.

- Pairs: `name/names`, `description/descriptions`, `text/texts` (annotations), `title/titles` + `detail/details` (links, statusInformation), `department/departments`, `role/roles`.
- Singular = first best match for the client's `Accept-Language` (RFC 4647 "Lookup"), else a system-default language. The message does NOT tag which language a singular value is in - infer from `meta.contentLanguages[0]`.
- Plural = all available matches for the requested languages (RFC 4647 "Filtering"), e.g. `{"en": "Frequency", "fr": "Frequence"}`. Tags may be region-qualified (`en-GB`); the schemas validate keys against the full RFC 5646 pattern.
- `Accept-Language: *` obliges the server to return plural objects present and COMPLETE (every available language) - the mechanism for full multilingual exports.
- No language match: the server may return a system-default language or omit the element (optionally linking to localised resources instead).
- Structure artefacts and metadata sets carry `isPartialLanguage` (boolean, default `false`). `true` = the object holds only the requested languages, not all that exist; submitting it back to a registry updates ONLY the included languages. Never treat a partial-language export as the complete content.

## 3. Link objects

`links` arrays hang off nearly everything: meta, structures, artefacts, dataSets, components, annotations, statusInformation.

| Property | Type | Semantics |
|---|---|---|
| `rel` | string, required | Relationship semantic - open vocabulary, registry below. |
| `href` | URL | Absolute or relative URL. Schema constraint: `anyOf {href,rel} / {urn,rel}` - i.e. at least one of `href`/`urn` must accompany `rel` (both allowed together). |
| `urn` | string | SDMX Registry URN of the target artefact. |
| `uri` | URI | NOT an SDMX resource - side link to additional information such as a web page. Legacy: 1.0-era `uri` properties on header/structure were replaced by `links` arrays; prefer `href` + a proper `rel`. |
| `title` / `titles` | localised pair | Human-friendly description of the target. |
| `type` | string | Hint at the representation returned (IANA media type). |
| `hreflang` | string | Natural language of the target, same syntax as `Accept-Language`. |

`rel` registry (extensible; guides' predefined list + schema enum; samples use all-lowercase):

- `self` - the object itself; recommended FIRST link on every structure artefact, carrying its URL and URN.
- SDMX artefacts: `structure` (the DSD/MSD, context-dependent), `datastructure`, `metadatastructure`, `dataflow`, `metadataflow`, `provisionagreement`, `codelist`, `conceptscheme`, `categoryscheme`, `agencyscheme`, `dataproviderscheme`, `dataconsumerscheme`, `organisationunitscheme`, `hierarchicalcodelist`, `structureset`, `reportingtaxonomy`, `categorisation`, `constraint`, `process`, plus item-level rels (`code`, `concept`, `category`, ...).
- RFC 5988 generic: `alternate`, `copyright`, `glossary`, `help`, `index`, `describedby`, `latest-version`, `predecessor-version`, `successor-version`, ...
- Miscellaneous: `calendar` (release calendar), `source` (data source info), `request` (the SDMX-REST query that produced this response).

Data-message rule: `structure.links[0]` MUST identify what the data was requested for (`dataflow`, `datastructure` or `provisionagreement`) and MUST include the `urn` - the structure object has no id/agency/version properties of its own.

Relative `href` resolution: the message defines no base URI, so resolve against the URL the message was retrieved from; the spec recommends absolute URLs precisely because archived messages lose that base.

## 4. Annotations

Annotation object - all properties optional:

| Property | Semantics |
|---|---|
| `id` | Non-standard identification; disambiguates annotations. |
| `title` | Non-localised title. |
| `type` | Free-form discriminator (not enumerated; producer-documented), e.g. `NonProductionDataflow`. |
| `value` | Non-localised value text. |
| `text` / `texts` | Localised body (section 2). |
| `links` | External resources containing/supplementing the annotation. |

Referencing in DATA messages - annotations are defined once in `structure.annotations[]`; everything else points BY ZERO-BASED INDEX into that array:

- `structure`, `component`, `component value`, `dataSet`, `series` each carry `annotations: [int, ...]`.
- Observation arrays: trailing integers AFTER all measure values and all observation-level attribute slots are annotation indexes. Consequence: if an observation has annotations, every observation-level attribute slot must be filled (only annotation-free observations may truncate trailing attributes).

In STRUCTURE and METADATA messages, artefact/metadataSet `annotations` arrays contain the annotation objects inline - no index indirection.

## 5. statusInformation (`errors`)

`errors` = array of statusInformation objects refining the HTTP status of a REST response:

- `code` - number, required. An HTTP status code number per sdmx-rest `status.md`. Severity follows the HTTP class: 4xx = client-side error, 5xx = server-side error; non-error codes can accompany warnings on otherwise successful responses.
- `title/titles` - short localised summary; stable across occurrences of the same status.
- `detail/details` - localised explanation specific to THIS occurrence; provider-customizable.
- `links` - further documentation.
- Providers may extend, e.g. `"x-CustomErrorCode": 39272` (section 6).

`data` and `errors` CAN coexist in one 2.x message (partial/degraded responses). ALWAYS check `errors` before trusting `data` to be complete - a 200-looking payload can still carry warnings. The transport-level HTTP status remains authoritative; statusInformation adds detail. (In 1.0 data and errors were mutually exclusive - section 8.)

## 6. Extension properties and unknown fields

- All SDMX-JSON objects are OPEN. Implementers may add properties, but every extension key MUST be prefixed `x-` (`"x-CustomErrorCode": 39272`). The schemas enforce this via a `specificationExtensions` patternProperty `^x-` plus `unevaluatedProperties: false` - a non-standard key without `x-` fails validation.
- Exception: `meta` explicitly allows arbitrary extra members (e.g. `copyright`).
- When READING, be more lenient than a validator: the guides state new standard fields may appear in later versions and consumers "should tolerate the addition of new fields with ease". Skip unknown keys; never hard-fail on them.

## 7. Version and message-type detection

`$schema` is optional (merely recommended), so detect structurally; use `$schema` only as confirmation:

| Observation | Conclusion |
|---|---|
| `data.structures` is an ARRAY (+ `data.dataSets`) | 2.x data message. `dataSet.structure` (int, default 0) indexes into `structures`. |
| `data.structure` is a single OBJECT | SDMX-JSON 1.0 data message - decode per section 8, not this repo's guides. |
| `structure(s)[i].measures` present | 2.x only; 1.0 has no measures object. |
| `data` keyed by plural artefact types (`dataStructures`, `codelists`, `conceptSchemes`, `dataflows`, `agencySchemes`, ...) | Structure message. |
| `data.metadataSets` | Metadata message. |
| Top-level `header` object instead of `meta` | Pre-1.0 draft dialect - neither 2.x nor the v1.0 spec; fetch that provider's docs. |
| `errors` present | Check first (section 5); in 2.x data may legitimately coexist. |

When `$schema` is present, `.../2.1/sdmx-json-{data|structure|metadata}-schema.json` under `json.sdmx.org` names both format version and message type. The deprecated `meta.schema` may appear in older 2.x messages.

## 8. Recognising SDMX-JSON 1.0 (legacy - outside this repo's 2.1.0 scope)

Source: the 1.0 data-message field guide fetched from the upstream repo at tag `v1.0` (`raw.githubusercontent.com/sdmx-twg/sdmx-json/v1.0/data-message/docs/1-sdmx-json-field-guide.md`, retrieved 2026-08-24). It documents the DATA message; this is the JSON that SDMX 2.1 REST services return.

Layout per that guide:

- Top level `{meta?, data?, errors?}` - `$schema` DOES NOT EXIST in 1.0. `data` and `errors` MUST NOT coexist (strict, unlike 2.x). The v1.0 spec already names the header `meta`, same required content as 2.x (`id`, `prepared`, `sender`, `contentLanguages`...); a top-level `header` is an even older pre-1.0 draft.
- `data.structure` - one single object: `{links?, dimensions, attributes, annotations?}`. NO `measures` object; the observation value is implicit (one measure only).
- `structure.dimensions` and `structure.attributes` each split their components across `dataSet` / `series` / `observation` arrays by attachment level. Presenting every single-valued dimension at `dataSet` level is highly recommended (and common in the wild).
- `data.dataSets[]` - `action` defaults to `Information` (values: `Append`, `Replace`, `Delete`, `Information`), plus reportingBegin/End, valid*, publication*, `links`, and dataSet-level `attributes`/`annotations`.
- `series` object keyed by colon-joined INDEXES into the `values` arrays of `structure.dimensions.series` components, e.g. `"0:0"`; series value = `{annotations?, attributes?, observations?}`.
- `observations` keyed likewise against `structure.dimensions.observation` (a single index like `"2"` for time series; multi-part when flat).
- Observation arrays: `[obsValue, attrIndex..., annotationIndex...]` - position 0 is THE value (number, string, or null when missing); then indexes of observation-level attribute values, then annotation indexes. Trailing-omission rule as in 2.x.
- `errors[]` of `error` objects `{code, title/titles?, detail/details?, links?}` where `code` is an SDMX 2.1 Web Services Guidelines code (e.g. `150`), NOT an HTTP status.

Key decode deltas vs 2.x:

| Aspect | 1.0 | 2.x (this repo) |
|---|---|---|
| Structure ref | `data.structure` object | `data.structures[]` + `dataSet.structure` index |
| Measures | none; `obs[0]` = the single value | `structure.measures.observation[]`; obs array starts with ALL measure values |
| Values in dataSets | ALWAYS indexes into component `values` | literal values, unless the component declares `values` (then indexes) |
| Attribute levels | dataSet / series / observation | + `dimensionGroup` level (`dimensionGroupAttributes`, partial keys like `"::4:0:"`) |
| Missing values | `null` | `null` = not reported; `"NaN"` / `"#N/A"` = intentionally missing |
| errors vs data | mutually exclusive; SDMX WS codes | can coexist; HTTP status codes |
| `action` values | Append / Replace / Delete / Information (default) | Merge (default) / Replace / Delete (Append, Information deprecated) |
| `$schema` | never present | optional, recommended |

Localised text, links (minus `urn` support nuances) and annotations follow the same conventions as sections 2-4.

Live services: any service still on the SDMX 2.1 REST API serves this format for JSON data - negotiate/recognise it via media type `application/vnd.sdmx.data+json;version=1.0.0`, which the sdmx skill's rest-api.md (lines 533-534) maps to "SDMX 2.1 JSON". Before decoding a 1.0 message beyond these tells, fetch the full v1.0 field guide from the URL above - do not extrapolate from the 2.1.0 guides.
