# OAS Versions, Differences and Migration

## The landscape

| Version | Released | Status |
|---|---|---|
| Swagger 2.0 | 2014 | Legacy but widespread. Different object model. |
| 3.0.0 – **3.0.4** | 2017 – Oct 2024 | Mature, maximum tool support. 3.0.4 is the current patch. |
| 3.1.0 / 3.1.1 / **3.1.2** | Feb 2021 / Oct 2024 / **19 Sep 2025** | JSON Schema 2020-12 alignment. The safe modern default. |
| **3.2.0** | **19 Sep 2025** | Current. Feature release, no breaking changes from 3.1. |

Patch versions address errata only — tooling should treat 3.1.0, 3.1.1 and 3.1.2 identically. There is **no 4.0**; "Moonwalk" is an in-design future major version with no stable spec and no production tooling.

## Which version to target

- **3.1** — default recommendation. JSON Schema 2020-12 means your schemas are portable to and from the wider JSON Schema ecosystem. Tooling support is now broad.
- **3.2** — right for new work if you control the toolchain, and specifically worth it if you have streaming endpoints, non-standard HTTP methods, a large tag taxonomy, OAuth device flow, or multi-document descriptions. The upgrade itself is a one-line version bump.
- **3.0.4** — when a gateway, generator or vendor platform pins you there. Still the widest-support option.
- **2.0** — only when maintaining an existing estate. Convert forward when you can.

Verify tool support before recommending 3.2 features — support for `additionalOperations`, `itemSchema` and `in: querystring` varies and is still filling in across the ecosystem.

---

## 3.1 → 3.2: additions only

**Every valid 3.1 document is a valid 3.2 document after changing the version string.** Nothing is removed; nothing changes meaning.

### Documents and references
- `$self` on the root — the document's self-assigned URI and base URI. Makes reference resolution independent of where the file was fetched from, which is the fix for multi-document descriptions that break when moved.

### HTTP methods
- `query` as a Path Item fixed field — the QUERY method (safe, idempotent, takes a body). The correct home for complex search previously shoehorned into POST.
- `additionalOperations` map — any other method (`COPY`, `PURGE`, `LOCK`). Key is the method name with the capitalization to send. Must not duplicate a fixed-field method.

### Parameters
- `in: querystring` — treat the whole query string as one value, defined via `content`. For GraphQL-in-query-string, JSONPath selectors, or framework-specific bracket syntaxes that `deepObject` can't express. Must not coexist with any `in: query` parameter in the same operation.
- `style: cookie` — RFC 6265 cookie syntax (`n1=v1; n2=v2`, no percent-encoding), replacing the `style: form` compromise.

### Streaming
- Sequential media types formally defined: `application/jsonl`, `application/x-ndjson`, `application/json-seq`, `application/geo+json-seq`, `text/event-stream`, `multipart/mixed`.
- `itemSchema` on Media Type — per-item schema, applied independently as items arrive.
- `itemEncoding`, `prefixEncoding` — positional/streaming multipart encoding.
- Dedicated guidance for modelling SSE `event`/`data`/`id`/`retry` fields.

### Documentation
- Tag Object: `summary`, `parent`, `kind`. Replaces `x-displayName` and `x-tagGroups`.
- Server Object: `name`.
- Response Object: `summary`; `description` becomes optional.
- Example Object: `dataValue` (structured, schema-valid) and `serializedValue` (the wire string).
- Components: `mediaTypes` for reusable Media Type Objects.

### Security
- `deviceAuthorization` OAuth flow (RFC 8628) — CLIs, smart TVs, kiosks.
- `oauth2MetadataUrl` on OAuth2 schemes (RFC 8414) — lets tooling discover endpoints.
- `deprecated` on Security Scheme Objects.

### Schemas and XML
- Discriminator: `defaultMapping` (fallback schema when no mapping matches) and support for an *optional* discriminating property.
- XML Object: `nodeType` (element / attribute / text); `attribute: true` and `wrapped: true` deprecated in its favour; ordered elements via `prefixItems`; `null` via `xsi:nil`.

### Migration checklist
1. `openapi: 3.2.0`.
2. Re-validate with a 3.2-aware validator.
3. Optionally: `x-displayName` → `summary`, `x-tagGroups` → `parent`, add `kind`; `name` on servers; `$self` if multi-document; `deviceAuthorization` if applicable; `itemSchema` for streams.

---

## 3.0 → 3.1: the one that actually breaks

3.1 realigned Schema Objects with **JSON Schema draft 2020-12**. In 3.0 they were a modified subset of an older draft with OAS-specific keywords bolted on. This is where nearly all cross-version pain lives.

### Nullability
```yaml
# 3.0
name: { type: string, nullable: true }
# 3.1 / 3.2
name: { type: [string, "null"] }
```
`nullable` is not an error in 3.1 — it's an unrecognised keyword, silently ignored. The field just stops being nullable. Grep for it whenever you touch a migrated document.

With `$ref`, 3.1 lets you write siblings directly:
```yaml
# 3.1: nullable reference
pet: { $ref: '#/components/schemas/Pet' }   # not nullable
petOrNull:
  oneOf:
    - { $ref: '#/components/schemas/Pet' }
    - { type: "null" }
```

### Exclusive bounds
```yaml
# 3.0 — boolean modifier on minimum
minimum: 0
exclusiveMinimum: true
# 3.1 — a number in its own right
exclusiveMinimum: 0
```

### Examples
- 3.0 Schema Object: `example` (singular, one value).
- 3.1 Schema Object: `examples` — a JSON Schema keyword, an **array** of values. Singular `example` is deprecated.
- In **Media Type / Parameter / Header** Objects, `examples` remains a **map** of Example Objects in all versions.

Two different `examples`, two different types, in adjacent parts of the same document. This is the most common OpenAPI mistake there is.

### Binary and file content
```yaml
# 3.0
photo: { type: string, format: binary }
blob:  { type: string, format: byte }      # base64
# 3.1 / 3.2
photo: { contentMediaType: image/png }
blob:  { type: string, contentEncoding: base64 }
```
`type: file` (a Swagger 2.0 construct) never existed in 3.x.

### `$ref` siblings
3.0: everything beside `$ref` is ignored. 3.1: Reference Objects accept `summary`/`description` overrides, and in Schema Objects `$ref` is an ordinary keyword that composes with everything else.

### Structural additions in 3.1
- `webhooks` at the root.
- `paths` no longer required (one of `paths` / `components` / `webhooks`).
- `components.pathItems`.
- `jsonSchemaDialect`; `$schema` permitted in Schema Objects.
- `info.summary`; `license.identifier` (SPDX).
- `requestBody` permitted on GET/DELETE — permitted, undefined semantics, still avoid.
- Full JSON Schema vocabulary available: `if`/`then`/`else`, `const`, `prefixItems`, `dependentSchemas`, `patternProperties`, `unevaluatedProperties`, `$defs`, `$anchor`, `$dynamicRef`.

### Migration checklist
1. `openapi: 3.1.0` (or `3.1.2`).
2. `nullable: true` → `type: [x, "null"]`.
3. Boolean `exclusiveMinimum`/`exclusiveMaximum` → numeric form.
4. Schema `example:` → `examples: [...]`.
5. `format: binary` / `format: byte` → `contentMediaType` / `contentEncoding`.
6. Confirm every generator, linter and renderer in the pipeline handles 3.1 — this, not the document edits, is usually the blocker.

---

## Swagger 2.0 → OAS 3.x

Not a version bump; a restructure.

| Swagger 2.0 | OAS 3.x |
|---|---|
| `swagger: "2.0"` | `openapi: 3.x.y` |
| `host` + `basePath` + `schemes` | `servers[].url` |
| `consumes` / `produces` (global or per-op) | `content` maps on request bodies and responses |
| `in: body` parameter | `requestBody` |
| `in: formData` parameter | `requestBody` with `application/x-www-form-urlencoded` or `multipart/form-data` |
| `definitions` | `components.schemas` |
| `parameters` / `responses` (root) | `components.parameters` / `components.responses` |
| `securityDefinitions` | `components.securitySchemes` |
| `type: file` | `type: string, format: binary` (3.0) → `contentMediaType` (3.1+) |
| `collectionFormat: csv/ssv/pipes/multi` | `style` + `explode` |
| — | `links`, `callbacks`, `oneOf`/`anyOf`/`not`, `webhooks` (3.1+) |

`collectionFormat` mapping: `csv` → `style: form, explode: false` (query) or `style: simple` (path/header); `multi` → `style: form, explode: true`; `ssv` → `spaceDelimited`; `pipes` → `pipeDelimited`.

Converters exist (`swagger2openapi`, Redocly CLI) and handle the mechanical parts. Always review the output — security definitions, form parameters, and `collectionFormat` are where conversions go wrong.

---

## Quick "which version is this?" heuristics

Seeing any of these tells you the version without reading the header:

- `swagger: "2.0"`, `definitions:`, `securityDefinitions:`, `in: body` → **2.0**
- `nullable:`, boolean `exclusiveMinimum:`, `format: binary` → **3.0** (or a badly migrated 3.1)
- `webhooks:`, `type: [x, "null"]`, `contentMediaType:`, `$defs:` → **3.1+**
- `$self:`, `additionalOperations:`, `itemSchema:`, tag `parent:`/`kind:`, `in: querystring` → **3.2**

If the header says one thing and the body says another, trust neither and say so — a mislabelled document is a real bug and worth flagging before answering the user's actual question.
