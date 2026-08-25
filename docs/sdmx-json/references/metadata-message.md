# SDMX-JSON Metadata Message (2.1.0, SDMX 3.1)

Standalone reference metadata (methodology, quality reports, contacts, free-text notes) exchanged as metadata sets. This is the format returned by SDMX-REST `/metadata/*` GET queries and submitted with PUT/POST. Sources: SDMX-JSON metadata field guide + normative `sdmx-json-metadata-schema.json`.

## 1. Envelope

Four facts cover the envelope; everything else matches the data message:

- Top level: `$schema` (URL of the validating schema - recommended, identifies the format version), `meta`, `data`, `errors`; all optional, and `data` and `errors` CAN coexist (partial success).
- `meta` = technical header: `id`, `prepared` (ISO 8601), `sender {id, name?, names?, contacts?}`; plus optional `test`, `contentLanguages` (recommended; first entry = main language), `name/names`, `receivers`, `links`. Any extra members are allowed here.
- `data` has a single property: `metadataSets` - an array of metadataSet objects; one message can carry many sets.
- `errors` = array of statusInformation `{code (HTTP status number), title/titles?, detail/details?, links?}`.

Localised text uses the standard pair convention: singular property (`name`, `description`, `text`, `title`) = one best-language-match string; plural (`names`, ...) = object keyed by RFC 5646 tags, e.g. `{"en": "...", "fr": "..."}`. The plural form must be present and complete when the client requested `Accept-Language: *`. Extension keys anywhere must be prefixed `x-`; anything else fails validation.

## 2. metadataSet

Required: `id`, `agencyID`, `name`, `targets`, `attributes`, plus exactly one of `metadataflow` | `metadataProvisionAgreement`. All other properties optional.

| Property | Type | Semantics |
|---|---|---|
| `id` | string | Identifier of the metadata set. |
| `agencyID` | string | Maintaining agency; dotted sub-agencies allowed (`ECB.DISS`). |
| `version` | string (semver) | Omitted => the set is NON-versioned (absence does not mean "1.0"). |
| `name` / `names` | string / object | Required best-match name / optional localised map. Same pair for `description(s)`. |
| `metadataflow` | URN string | `urn:sdmx:org.sdmx.infomodel.metadatastructure.Metadataflow=AGENCY:ID(1.0)` - set reported against a metadataflow. |
| `metadataProvisionAgreement` | URN string | `urn:sdmx:org.sdmx.infomodel.registry.MetadataProvisionAgreement=AGENCY:ID(1.0)` - reported against an MPA. Supply one of the two, never both. |
| `targets` | non-empty array of URN strings | What the metadata is ABOUT. Any identifiable artefact: official samples target a Category, a DataStructure, a Dataflow, a single Dimension (`...datastructure.Dimension=IMF:IFS_DSD(1.0).SOURCE`) and two Codes in one array - one set, many targets. |
| `attributes` | non-empty array | The reported metadata: recursive attribute objects (section 3). |
| `validFrom` / `validTo` | ISO 8601 date(-time) | Inclusive start/end of validity of the reported content. |
| `isPartialLanguage` | boolean, default false | true = the set does not carry all stored languages (see section 4 for update semantics). |
| `publicationPeriod` | SDMX time period | Period of publication under the provisioning agreement, e.g. `"2018-Q1"`. |
| `publicationYear` | gYear string | Four-digit publication year. |
| `reportingBegin` / `reportingEnd` | time period | Span covered by the message. |
| `isExternalReference` | boolean | true = the content of the set is held externally. |
| `annotations` | array | Standard annotations `{id?, title?, type?, value?, text/texts?, links?}`. |
| `links` | array | `{href and/or urn, rel, title?, type?, hreflang?}`; providing links to the underlying MSD / metadataflow / provision agreement is recommended (samples use rels `self`, `metadatastructure`). |
| `action` | string | DEPRECATED and ignored - see section 4. |

### Minimal valid message (condensed from constructed-sample2.json)

```json
{
  "$schema": "https://json.sdmx.org/2.1/sdmx-json-metadata-schema.json",
  "meta": {
    "id": "IFS_Metadata",
    "prepared": "2021-09-18T09:30:47-05:00",
    "contentLanguages": ["en"],
    "sender": {"id": "IMF", "name": "International Monetary Fund"}
  },
  "data": {
    "metadataSets": [{
      "id": "DATAFLOW_REPORT",
      "agencyID": "IMF",
      "version": "1.0.0",
      "name": "Dataflow report",
      "isPartialLanguage": false,
      "metadataProvisionAgreement": "urn:sdmx:org.sdmx.infomodel.registry.MetadataProvisionAgreement=IMF:MDPA(1.0)",
      "targets": ["urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=IMF:IFS_DF(1.0)"],
      "attributes": [{"id": "CLASS_SYSTEM",
        "value": "Here is some metadata about the classification systems used attached at the level of the DATAFLOW"}]
    }]
  }
}
```

The same sample's sibling sets show the `metadataflow` variant instead of `metadataProvisionAgreement`, and targets down to component granularity (a Dimension URN, two Code URNs).

## 3. attribute (recursive)

Reported values for the metadata attributes declared in the MSD. Only `id` is required - the field guide's "one of value, values, text or structuredText is required" sentence is vestigial pre-2.1 text; the schema enforces `id` alone, so a value-less node is a legal container for children.

- `id` - metadata attribute ID (matches the MSD definition).
- `value` - the reported value; shapes below.
- `format` - representation constraints; used only when the attribute is not codelist-enumerated.
- `attributes` - non-empty array of child attribute objects, nesting to any depth the MSD defines.
- `annotations` - optional.

### value shapes (as observed in the official samples)

```json
"value": "LU"                                   // string scalar
"value": 2721                                   // integer / number / boolean scalar
"value": {"en": "<div xmlns=\"http://www.w3.org/1999/xhtml\"><p>...</p></div>"}
                                                // localised object; XHTML strings allowed
"value": null                                   // or omit value entirely: pure container node
```

- Multi-valued attributes use a JSON array of the scalar type (`"value": ["A", "B"]`) per the data-type conversion rules; the schema's `value` union omits arrays, so expect validator friction with multi-values.
- Intentionally missing values: string `"NaN"` for numeric types, `"#N/A"` for all other types.
- A node MAY carry both `value` and child `attributes` (sample: `UPDATED` has a value and a child `NEXT`).

### Worked example (constructed-sample.json)

Two levels of nesting under `CONTACT`:

```json
{"id": "CONTACT", "attributes": [
  {"id": "ORGANISATION", "value": "Eurostat, the statistical office of the European Union"},
  {"id": "ORGANISATION_UNIT", "value": "Unit F1: Population"},
  {"id": "ADDRESS", "attributes": [
    {"id": "STREET", "value": "RUE ALPHONSE WEICKER 5"},
    {"id": "CITY", "value": "LUXEMBOURG"},
    {"id": "POSTAL_CODE", "value": 2721},
    {"id": "COUNTRY", "value": "LU"}]},
  {"id": "EMAIL", "value": "pop_unit@ec.europa.eu"}]}
```

Flattened to path:value pairs (the usual way consumers index a report):

```text
CONTACT.ORGANISATION        = "Eurostat, the statistical office of the European Union"
CONTACT.ORGANISATION_UNIT   = "Unit F1: Population"
CONTACT.ADDRESS.STREET      = "RUE ALPHONSE WEICKER 5"
CONTACT.ADDRESS.CITY        = "LUXEMBOURG"
CONTACT.ADDRESS.POSTAL_CODE = 2721
CONTACT.ADDRESS.COUNTRY     = "LU"
CONTACT.EMAIL               = "pop_unit@ec.europa.eu"
```

### format essentials

- `dataType` - default `"String"`; enumeration includes `"XHTML"`, numeric types, `"Boolean"`, `"URI"`, and all SDMX time-period types.
- Text facets: `minLength`, `maxLength`, `pattern` (regex). Numeric facets: `minValue`, `maxValue` (inclusive by default), `decimals`.
- Sequences: `isSequence: true` plus `interval`/`startValue`/`endValue` (numeric) or `timeInterval`/`startTime`/`endTime` (ISO 8601).
- `isMultiLingual` - for String/XHTML: true means the value may be a localised object; default false.
- `sentinelValues` - reserved in-domain values with meaning (e.g. -1 = non-applicable), each `{value, name/names?, description/descriptions?}`.

JSON typing of scalar values: Numeric/Long/Short/Float/Double -> number; Integer/Count -> integer; Boolean -> boolean; every other SDMX type -> string.

## 4. Actions

Metadata sets are MAINTAINABLE artefacts, so actions work like structural-metadata maintenance, not like dataset actions:

- The HTTP verb of the REST request IS the action: GET retrieves, PUT and POST create/update. One intent per request - different actions cannot be bundled into one message with transactional ACIDity.
- `DataSetAction` (former header property) and the `metadataSet.action` property are deprecated and IGNORED if present; never rely on them to signal replace/delete.
- Partial-language round trip: a GET constrained by `Accept-Language` may return only some languages, and such responses must set `isPartialLanguage: true`. Submitting a set marked partial updates ONLY the languages included in the message - all other stored languages are left untouched, which makes single-language edits safe to round-trip.

## 5. Metadata message vs reference metadata embedded in data messages

A data message can carry reference metadata inline: MSD-defined metadata attributes reported alongside ordinary data attributes at dataset/series/observation level, travelling with (and scoped to) that dataset. A metadata message is the standalone alternative: the metadataSet is a first-class maintainable artefact with its own identity (`agencyID:id(version)`), lifecycle (`validFrom`/`validTo`, publication fields), reporting chain (metadataflow or metadata provision agreement) and an explicit `targets` list of URNs - so one report can describe ANY identifiable artefact (a dataflow, a single dimension, two codes...) without touching any data message, and is retrieved and maintained independently via `/metadata/*`. Use embedded attributes for observation-grained footnotes that must ship with the numbers; use metadata sets for maintained methodology and quality reports with their own lifecycle.
