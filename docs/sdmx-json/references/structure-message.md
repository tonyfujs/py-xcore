# SDMX-JSON Structure Message Reference

Format: SDMX-JSON Structure Message 2.1.0, aligned with SDMX 3.1. Sources: the field guide
`structure-message/docs/1-sdmx-json-field-guide.md` (cited as FG L<n>) and the schema
`structure-message/tools/schemas/sdmx-json-structure-schema.json`. Envelope internals (meta, sender,
localised text, statusInformation, link object anatomy) are detailed in `common-elements.md`;
this file covers the `data` payload of a structure message.

## Table of contents

1. Message envelope recap
2. The data object: 37 artefact arrays
3. Common maintainable-artefact properties
4. Item schemes and items
5. dataStructure in depth
6. Codelist family, value lists, hierarchies
7. Constraints
8. Categorisation and categoryScheme wiring
9. Links and HATEOAS in structure messages

---

## 1. Message envelope recap

Top level has exactly four properties: `$schema` (URL of the validating schema; identifies the
format version), `meta` (message id, prepared, sender, contentLanguages, ...), `data` (the payload,
this file's subject), and `errors` (array of statusInformation: code/title/detail plus localised
variants). `data` and `errors` CAN coexist in one message. Tolerate unknown fields, never rely on
property order, and treat a null property as absent (FG L9-24). Details: `common-elements.md`.

## 2. The data object: 37 artefact arrays

`data` is a bag of optional arrays, one per artefact type; each key appears at most once and, when
present, holds one or more artefact objects, given in full or as external references (stubs).
The 37 keys below are derived from `data.properties` in the JSON schema, which is authoritative.
Beware: the field guide's prose list (FG L182) is buggy -- it lists *dataProviderScheme* twice and
omits *dataConsumerScheme* and *availabilityConstraint*; its linked bullet list (FG L187-223) is correct.

| Kind | Key | Purpose |
|---|---|---|
| Item schemes | `agencySchemes` | Maintenance agencies. Fixed id/version, never final, flat (no item hierarchy) |
| | `dataProviderSchemes` | Organisations that report data. Flat, never final |
| | `dataConsumerSchemes` | Organisations that consume data. Flat, never final |
| | `metadataProviderSchemes` | Organisations that report reference metadata. Flat, never final |
| | `organisationUnitSchemes` | Role-free organisations; parent/child allowed |
| | `conceptSchemes` | Concepts; items add coreRepresentation, isoConceptReference, parent |
| | `codelists` | Codes; intra-list `parent` hierarchy, extensions (sec 6) |
| | `geographicCodelists` | GeoFeatureSetCodes: code values encode a geo feature set (sec 6) |
| | `geoGridCodelists` | GeoGridCodes: regular squared grid cells of the Earth (sec 6) |
| | `valueLists` | Closed value sets whose items need not be SDMX-identifiable (sec 6) |
| | `categorySchemes` | Hierarchical categories for data discovery (sec 8) |
| | `reportingTaxonomies` | Composition structure of a data report/publication |
| Structures | `dataStructures` | DSDs: dimensions, measures, attributes, groups (sec 5) |
| | `metadataStructures` | MSDs: hierarchical metadataAttributeList for reference metadata |
| Flows | `dataflows` | Data streams; `structure` URN to DSD + optional `dimensionConstraint` |
| | `metadataflows` | Reference-metadata streams; reference an MSD |
| | `provisionAgreements` | Data provider <-> dataflow reporting agreement |
| | `metadataProvisionAgreements` | Metadata provider <-> metadataflow agreement |
| Maps | `structureMaps` | DSD/dataflow-to-DSD/dataflow mapping: componentMaps, fixedValueMaps, datePatternMaps, epochMaps, frequencyFormatMappings |
| | `representationMaps` | Value-level source->target lookup, reused by componentMaps |
| | `conceptSchemeMaps` | Concept-to-concept mapping across schemes |
| | `categorySchemeMaps` | Category-to-category mapping across schemes |
| | `organisationSchemeMaps` | Organisation-to-organisation mapping across schemes |
| | `reportingTaxonomyMaps` | Reporting-category mapping across taxonomies |
| Constraints | `dataConstraints` | Allowed content: cubeRegions + dataKeySets (sec 7) |
| | `availabilityConstraints` | Actual data present; output of REST availability queries (sec 7) |
| | `metadataConstraints` | Allowed metadata content: metadataTargetRegions (sec 7) |
| VTL | `transformationSchemes` | VTL transformations executed as one program |
| | `rulesetSchemes` | VTL validation rulesets |
| | `userDefinedOperatorSchemes` | Custom VTL operators |
| | `vtlMappingSchemes` | VTL name <-> SDMX artefact mappings |
| | `namePersonalisationSchemes` | Local VTL name aliases |
| | `customTypeSchemes` | Custom VTL type conversions |
| Other | `hierarchies` | Cross-codelist n-level code hierarchies (sec 6) |
| | `hierarchyAssociations` | Bind a hierarchy to an object in a context (sec 6) |
| | `categorisations` | Category <-> artefact links for discovery (sec 8) |
| | `processes` | Ordered process steps documenting operations on data |

VTL scheme detail beyond common properties is in the schema only; the guide defers (FG L1959-2005).

## 3. Common maintainable-artefact properties

Every artefact object in section 2 shares these (FG L240-294):

| Property | Notes |
|---|---|
| `id` | Required identifier |
| `agencyID` | Maintaining agency (dotted sub-agencies allowed, e.g. `ECB.DISS`) |
| `version` | Legacy: 1-2 numeric parts, e.g. `1.0`, for fully mutable artefacts. Semver: 3 numeric parts `1.0.0` for immutable artefacts, or 4 parts `1.0.0-draft` (the `-extension`) for artefacts allowed to change within a scope. Schema `VersionType` accepts exactly these two patterns |
| `urn` | Not a top-level property: the artefact URN is carried by its `rel="self"` link (sec 9) |
| `name` / `names` | Best-language-match string / localised `{lang: text}` object. Same pattern for every localisable property in the message |
| `description` / `descriptions` | Longer free text, same localisation pattern |
| `annotations` | Array of `{id, title, type, value, text, texts, links}`; `type` is free-form, defined by the creator (FG L296-327) |
| `isExternalReference` | `true` = content held externally; the object is a stub to be resolved elsewhere |
| `isPartialLanguage` | `true` = localised objects were filtered by Accept-Language; submitting such a message updates only the included languages (FG L2124) |
| `validFrom` / `validTo` | ISO 8601 timestamps bounding version validity |
| `links` | Array of link objects; first SHOULD be the self link (sec 9) |

Maintenance uses HTTP GET/PUT/POST per request -- actions cannot be bundled transactionally (FG L260-262).

## 4. Item schemes and items

All artefacts of base type ItemScheme (the 12 item-scheme rows plus the VTL and reporting-taxonomy
schemes) add two properties (FG L329-349):

- `isPartial` -- `true` = the message carries only a subset of items.
- An items array whose NAME depends on the scheme type: `categories`, `concepts`, `codes`,
  `geoFeatureSetCodes`, `geoGridCodes`, `agencies`, `dataProviders`, `dataConsumers`,
  `metadataProviders`, `organisationUnits`, `reportingCategories`, `customTypes`, `vtlMappings`,
  `namePersonalisations`, `rulesets`, `transformations`, `userDefinedOperators`.

Item order is significant: a partial submission must include the preceding and succeeding items so
the receiver can position the new ones (FG L337).

Item properties (FG L351-398): `id` (required), `name`/`names`, `description`/`descriptions`,
`parent` (ID or URN of another item in the same scheme -- prohibited where the scheme is flat, e.g.
agency/provider/consumer schemes), `annotations`, `links`, and optionally a nested child-items array
of the same name (recursive). Two hierarchy encodings coexist: the IM models codelist hierarchy only
via `parent`, but retrieval responses may instead resolve parent/child into recursively nested
`codes` (FG L1086) -- consumers should handle both. Concept items add `coreRepresentation`
(same shape as localRepresentation, sec 5.6) and `isoConceptReference`
`{conceptAgency, conceptID, conceptSchemeID}`; organisation items add `contacts`.

## 5. dataStructure in depth

### 5.1 Top level (FG L400-421)

- `dataStructureComponents` -- the component containers (below).
- `metadata` -- URN of an MSD whose metadata attributes can accompany the data (nested metadata
  attributes are not supported in data).
- `evolvingStructure` -- `true` = new dimensions may be added in a MINOR version bump; a dataflow
  referencing such a DSD with a wildcarded minor version MUST declare `dimensionConstraint`
  (a fixed list of dimension IDs, never the time dimension) to pin its dimensionality (FG L1273).

Component/group ids must be unique across the whole DSD, including ids inherited from
`conceptIdentity` -- schema validation cannot catch inherited clashes, so check them yourself.
Reserved ids: `TIME_PERIOD` (time dimension only), `REPORTING_PERIOD_START_DAY`,
`REPORTING_PERIOD_END_DAY` (their special attributes only) (FG L406).

### 5.2 Containers (FG L423-449)

`dataStructureComponents` holds `dimensionList` (id fixed `DimensionDescriptor`; at least one
dimension required), `measureList` (`MeasureDescriptor`), `attributeList` (`AttributeDescriptor`),
and `groups` (array).

### 5.3 dimensionList (FG L705-795)

- `dimensions` -- ordered array, EXCLUDING the time dimension. Order defines the series-key order in
  data messages; declare a frequency dimension first by convention when time is used. Optional
  `position` (0-based) must agree with array order.
- Each dimension: `id` (defaults from the identifying concept), `conceptIdentity` (URN of a concept,
  e.g. `urn:sdmx:org.sdmx.infomodel.conceptscheme.Concept=ECB:ECB_CONCEPTS(1.0).FREQ`),
  `conceptRoles` (array of concept URNs stating roles served), `localRepresentation` (sec 5.6;
  `maxOccurs` fixed to 1, `isMultiLingual` forbidden).
- `timeDimension` -- id fixed `TIME_PERIOD`; its `localRepresentation.format` allows only time
  dataTypes (default `ObservationalTimePeriod`) plus optional `startTime`/`endTime` bounds and
  `sentinelValues`. If standard reporting periods are expected, also add the
  REPORTING_YEAR_START_DAY attribute, else periods are assumed to start January 1 (FG L757).

### 5.4 measureList (FG L816-860)

`measures` array; for a unique measure use id `OBS_VALUE` by convention. Each measure:
`conceptIdentity`, `conceptRoles`, `localRepresentation` (maxOccurs > 1 permits array-valued
measures), `usage` = `mandatory` | `optional` (default `optional`).

### 5.5 attributeList (FG L451-703)

`attributes` plus `metadataAttributeUsages`. Each attribute:

- `usage` -- `mandatory` | `optional`; default `optional`, but `mandatory` for the special
  REPORTING_YEAR_START_DAY/END_DAY attributes. (This replaces the 1.x assignmentStatus.)
- `attributeRelationship` -- required; determines attachment level in data messages:

| Variant | Value | Meaning |
|---|---|---|
| `dataflow` | `{}` | Depends on no dimension; one value per dataflow (dataset level). Modeller must keep dataflows non-overlapping |
| `dimensions` | array of dim IDs | Varies with that partial key (series/group/section level); optional parallel `areDimensionsOptional` booleans |
| `group` | group id | Convenience reference to all dimensions of a group; presented at group level where the format supports it |
| `observation` | `{}` | Depends on all dimensions; varies per observation |

- `measureRelationship` -- optional array of measure IDs the attribute applies to (informational;
  absent = applies to all measures).
- `conceptIdentity`, `conceptRoles`, `localRepresentation` as for dimensions.

`metadataAttributeUsage` (FG L687-703) wires the DSD-linked MSD into the data: a
`metadataAttributeReference` (nested-ID path into the MSD, e.g. `ATTR1.ATTR1-1`) plus an
`attributeRelationship` restricting where that metadata attribute may be reported.

`group` (FG L797-814): `id` plus `groupDimensions` (local dimension IDs) -- a named partial key for
attribute attachment; every group's partial key must be unique.

### 5.6 localRepresentation (FG L567-685)

Exclusive alternatives:

- `enumeration` -- URN of a codelist or value list (dimensions cannot reference value lists), with
  optional `enumerationFormat` (facet subset valid for codes: dataType, pattern, length/value
  bounds, sequence facets -- no time values).
- `format` -- non-enumerated: `dataType` (default `String`; enum of ~40 types incl. numeric, time,
  `XHTML` -- forbidden on dimensions -- and `GeospatialInformation`), `minLength`/`maxLength`,
  `minValue`/`maxValue` (inclusive by default), `decimals`, `pattern` (regex), `isMultiLingual`
  (String/XHTML measures and attributes only).
- Sequences, 1 line: `isSequence: true` plus `interval`+`startValue` (+`endValue`) for numeric, or
  `timeInterval`+`startTime` (+`endTime`, ISO 8601 duration) for time-ordered value ranges.
- `sentinelValues` -- reserved in-domain values with localisable name/description, e.g. `-1` =
  "not applicable" (FG L663-685).
- `minOccurs`/`maxOccurs` (default 1; `"unbounded"` allowed) -- array-valued components.

## 6. Codelist family, value lists, hierarchies

The guide defers most of these to the schema (FG L1127-1168); properties below come from the schema.

- **codelist** -- `codes` with `parent`-based intra-list hierarchy; `codelistExtensions` import
  codes from other codelists (`codelist` URN, optional `prefix`, `inclusiveCodeSelection`/
  `exclusiveCodeSelection`); constraint value sets can strip prefixes via `removePrefix` (sec 7).
- **valueList** -- `valueItems`: a closed set of values for a dimension, measure, or attribute;
  items may be bare values or values with names/descriptions, exempt from SDMX id rules.
- **geographicCodelist** -- `geoType` plus `geoFeatureSetCodes`: codes whose value follows a
  pattern representing a geo feature set; supports `isPartial` and `codelistExtensions`.
- **geoGridCodelist** -- `gridDefinition` plus `geoGridCodes` defining a geographical grid of
  regular squared cells of the Earth.
- **hierarchy** -- `hasFormalLevels`, `level` definitions, and `hierarchicalCodes`: nodes that
  reference codes (URN) and nest recursively with per-node `level` and `validFrom`/`validTo`;
  codes can appear in many parent/child relationships across codelists.
- **hierarchyAssociation** -- `linkedHierarchy` (URN) attached to `linkedObject` (URN) within
  `contextObject` (URN), e.g. a hierarchy for one dimension in the context of one dataflow.

## 7. Constraints

Three artefacts share the region machinery (FG L1420-1615):

- **dataConstraint** -- ALLOWED content, for validation or partial codelists: `constraintAttachment`
  + `cubeRegions` + `dataKeySets`.
- **availabilityConstraint** -- ACTUAL data present; generated by REST availability queries; do not
  semantically version it. Divergence: the guide shows maintainable props with `cubeRegions` (FG
  L1468-1508), while the schema types it annotable-only with a singular `cubeRegion` plus
  `seriesCount`/`obsCount` from the availability query -- accept both shapes.
- **metadataConstraint** -- allowed metadata-set content: `constraintAttachment` + `metadataTargetRegions`.

`constraintAttachment` (FG L1552-1615): for data, one of `dataProvider` (URN) or URN arrays
`dataStructures` / `dataflows` / `provisionAgreements`; metadata mirrors with `metadataProvider`,
`metadataStructures`, `metadataflows`, `metadataProvisionAgreements`. A constraint attached to
several structures may only use component ids common to all of them.

`cubeRegion` (FG L1618-1778):

- `include` (default `true`) -- `false` means the region's content is absent/excluded.
- `keyValues` -- array of CubeRegionKey, one per dimension: `id`, `include`, and either `values`
  (strings or SimpleComponentValue objects) or `timeRange`. Unlisted dimensions are WILDCARDED
  (all values included); a listed dimension subsets its values by inclusion or exclusion.
- `components` -- ComponentValueSet per data/metadata attribute or measure: same shape plus `lang`
  on values. Opposite default: NOTHING is assumed about unstated components; an id with no values
  asserts pure presence (`include: true`) or absence (`include: false`).
- Value objects support `cascadeValues` (`true` | `false` | `"excluderoot"`, pull in child codes),
  `removePrefix` (codelist-extension prefixes), and `validFrom`/`validTo` windows.
- `timeRange` (TimeRangeValue): `beforePeriod` | `afterPeriod`, or `startPeriod` + `endPeriod`;
  each a TimePeriodRange `{period, isInclusive}`.

`dataKeySets` (FG L1780-1851): `{isIncluded, keys[]}`; each key's `keyValues` give one value per
dimension (`values: ["..."]`; single deprecated `value` also seen); unlisted dimensions are
wildcarded, so partial keys are legal.

## 8. Categorisation and categoryScheme wiring

`categorisation` is a standalone maintainable link (FG L1386-1418): `source` = URN of the object
being categorised (typically a dataflow), `target` = ITEM URN of a category, e.g.
`urn:sdmx:org.sdmx.infomodel.categoryscheme.CategoryScheme=ECB:MOBILE_NAVI(1.0).07` (scheme URN +
`.categoryID`). To build a discovery tree: fetch categorySchemes plus categorisations, join
`target` to categories (nested `categories` arrays), then `source` to dataflows. categoryScheme
itself is a plain item scheme; its items use nesting, not `parent`.

## 9. Links and HATEOAS in structure messages

Link objects (FG L2031-2089): `href` (URL, may be relative -- absolute recommended for archiving),
`rel` (required semantic), `urn` (SDMX Registry URN), `uri` (non-SDMX info page), `title`/`titles`,
`type` (media-type hint), `hreflang`. At least one of `href`/`urn` must be present.

- Self links: every artefact SHOULD carry, as its FIRST link, `{"rel": "self", "href": ..., "urn":
  ...}` -- this is the only place the artefact's URN appears, so resolve identity from it (FG L256).
- Predefined `rel` values: artefact-type names (dataStructure, dataflow, codelist, conceptScheme,
  provisionagreement, categorisation, ...; also item-level: category, concept, code, agency, ...),
  RFC5988 terms (alternate, copyright, glossary, help, index), and misc: `calendar` (release
  calendar), `source` (data source info), `request` (the REST query that produced this response).
  Implementers may extend the list.
- Extensions anywhere in the message must use `x-` prefixed property names; any other non-standard
  property should fail validation (FG L2133-2137).
