# OpenAPI Object Model

Field-by-field reference for every OAS object. Version markers: **[3.2]** = added in 3.2.0, **[3.1]** = added in 3.1.0, **[3.0 only]** = removed later, **[dep]** = deprecated. Unmarked fields exist in 3.0, 3.1 and 3.2.

Everything below applies to OAS 3.x. Swagger 2.0 is a different model — see `versions.md`.

## Contents

- [OpenAPI Object (root)](#openapi-object-root)
- [Info, Contact, License](#info-contact-license)
- [Server, Server Variable](#server-server-variable)
- [Components](#components)
- [Paths, Path Item](#paths-path-item)
- [Operation](#operation)
- [Request Body](#request-body)
- [Media Type](#media-type)
- [Encoding](#encoding)
- [Responses, Response](#responses-response)
- [Header](#header)
- [Example](#example)
- [Link](#link)
- [Callback](#callback)
- [Webhooks](#webhooks)
- [Tag](#tag)
- [Reference](#reference)
- [External Documentation](#external-documentation)
- [Specification Extensions](#specification-extensions)
- [Where $ref is legal](#where-ref-is-legal)

Parameter, Schema, Discriminator, XML, Security Scheme, OAuth Flows and Security Requirement objects live in the sibling reference files (`parameters-serialization.md`, `schema-objects.md`, `security.md`) because they need more space than a field table.

---

## OpenAPI Object (root)

| Field | Type | Notes |
|---|---|---|
| `openapi` | string | **Required.** e.g. `3.2.0`. Tooling reads `major.minor` and should ignore the patch. |
| `$self` | string | **[3.2]** URI reference giving the document its own identity and base URI. Solves reference resolution in multi-document descriptions that get moved or served locally. |
| `info` | Info Object | **Required.** |
| `jsonSchemaDialect` | string | **[3.1]** Default `$schema` for Schema Objects in this document. Rarely needed — the default is correct. Don't invent the URI; copy it from spec.openapis.org if you truly need it. |
| `servers` | [Server] | Defaults to a single server with `url: /`. |
| `paths` | Paths Object | Optional since **[3.1]**, but at least one of `paths`, `components`, `webhooks` must be present. |
| `webhooks` | Map[string, Path Item] | **[3.1]** Requests the *provider* initiates toward the consumer. Key is a free-choice name, not a path. |
| `components` | Components Object | |
| `security` | [Security Requirement] | Default for all operations. See `security.md`. |
| `tags` | [Tag Object] | Tag names must be unique. |
| `externalDocs` | External Docs Object | |

```yaml
openapi: 3.2.0
$self: https://api.example.com/openapi.yaml
info:
  title: Pet Store
  version: 1.4.0
servers:
  - url: https://api.example.com/v1
    name: prod          # [3.2]
paths: {}
```

`info.version` is the version of *your API document*. `openapi` is the version of *the specification*. They are unrelated and confusing them in a changelog is a classic error.

## Info, Contact, License

**Info**: `title` (req), `version` (req), `summary` **[3.1]**, `description` (CommonMark), `termsOfService`, `contact`, `license`.

**Contact**: `name`, `url`, `email`.

**License**: `name` (req), `identifier` **[3.1]** (an SPDX expression), `url`. `identifier` and `url` are mutually exclusive — prefer `identifier` in 3.1+ because it's machine-readable.

## Server, Server Variable

**Server**: `url` (req), `description`, `name` **[3.2]**, `variables`.

- `url` may be relative (resolved against where the document is served) and may contain `{variable}` templates. Query and fragment are forbidden.
- The server URL is **concatenated** with the path — no URL resolution. `https://x.com/v1` + `/pets` → `https://x.com/v1/pets`. A trailing slash yields `//pets`.
- `name` **[3.2]** gives tooling a stable handle for a specific server entry (`prod`, `sandbox`) instead of matching on URL strings.

**Server Variable**: `default` (req), `enum` (must be non-empty if present, and `default` must be in it), `description`.

```yaml
servers:
  - url: https://{tenant}.example.com/{version}
    name: prod
    variables:
      tenant:
        default: demo
        description: Tenant subdomain
      version:
        enum: ["v1", "v2"]
        default: v2
```

Note the Server Variable `default` means "substitute this value", unlike the Schema Object's `default`, which merely documents receiver behaviour and is not inserted into data.

## Components

Reusable objects, inert until `$ref`'d. Keys must match `^[a-zA-Z0-9\.\-_]+$`.

`schemas`, `responses`, `parameters`, `examples`, `requestBodies`, `headers`, `securitySchemes`, `links`, `callbacks`, `pathItems` **[3.1]**, `mediaTypes` **[3.2]**.

Note `components.schemas` values are Schema Objects (never wrapped in a Reference Object at that level in 3.1+, where `$ref` is a normal schema keyword), while the others may be either the object or a Reference Object.

## Paths, Path Item

**Paths Object** — keys are paths beginning with `/`. Path templating uses `{name}`. In 3.2 the grammar is formally defined in ABNF; each template expression must appear at most once per path.

Matching: concrete paths beat templated ones (`/pets/mine` wins over `/pets/{petId}`). Two paths differing only in variable *name* are identical and therefore invalid.

**Path Item Object**:

| Field | Type | Notes |
|---|---|---|
| `$ref` | string | Legacy form even in 3.2 — behaviour with adjacent fields is undefined. |
| `summary`, `description` | string | Apply to all operations on the path. |
| `get` `put` `post` `delete` `options` `head` `patch` `trace` | Operation | |
| `query` | Operation | **[3.2]** The QUERY method: safe and idempotent like GET, but takes a request body. The right home for complex search that people previously forced through POST. |
| `additionalOperations` | Map[string, Operation] | **[3.2]** Any other method (`COPY`, `PURGE`, `LOCK`…). Key is the method name with the exact capitalization to send. Must **not** contain a method that has a fixed field (no `POST` key). |
| `servers` | [Server] | Overrides root `servers` for this path. |
| `parameters` | [Parameter \| Reference] | Apply to every operation here. Unique by (`name`, `in`). Operations may override but not remove. |

```yaml
paths:
  /search:
    query:                       # [3.2]
      operationId: searchItems
      requestBody:
        content:
          application/json:
            schema: { $ref: '#/components/schemas/SearchCriteria' }
      responses:
        '200': { description: Results }
  /cache/{key}:
    additionalOperations:        # [3.2]
      PURGE:
        operationId: purgeCacheKey
        responses:
          '204': { description: Purged }
```

## Operation

| Field | Type | Notes |
|---|---|---|
| `tags` | [string] | Grouping. Referencing an undeclared tag is legal but sloppy. |
| `summary` | string | One line. Renderers use it as the operation title. |
| `description` | string | CommonMark. |
| `externalDocs` | External Docs | |
| `operationId` | string | **Unique across the entire description.** Case-sensitive. Codegen turns it into a method name, so use a programming-friendly convention. |
| `parameters` | [Parameter \| Reference] | Merged with the Path Item's. |
| `requestBody` | Request Body \| Reference | Permitted on GET/DELETE since 3.1 but semantics are undefined per RFC 9110 — avoid. Use `query` **[3.2]** instead. |
| `responses` | Responses Object | |
| `callbacks` | Map[string, Callback \| Reference] | |
| `deprecated` | boolean | Default `false`. |
| `security` | [Security Requirement] | Overrides root. `[]` removes all security. |
| `servers` | [Server] | Overrides path and root. |

## Request Body

`content` (req, map of media type → Media Type Object), `description`, `required` (default `false`).

Media type keys may be ranges (`text/*`, `*/*`); the most specific match wins.

## Media Type

| Field | Type | Notes |
|---|---|---|
| `schema` | Schema Object | The **complete** content. |
| `itemSchema` | Schema Object | **[3.2]** Applied to **each item** in a sequential/streaming media type, independently. |
| `example` | any | Mutually exclusive with `examples`. |
| `examples` | Map[string, Example \| Reference] | Named examples. |
| `encoding` | Map[string, Encoding] | Per-property encoding, keyed by property name. `multipart/*` and `application/x-www-form-urlencoded` only. |
| `prefixEncoding` | [Encoding] | **[3.2]** Positional encoding for ordered, unnamed multipart parts. |
| `itemEncoding` | Encoding | **[3.2]** Encoding for each item of a streaming positional multipart. |

**Sequential media types [3.2]** are formats made of a repeating structure with no envelope: `application/jsonl`, `application/x-ndjson`, `application/json-seq`, `application/geo+json-seq`, `text/event-stream`, `multipart/mixed`. Implementations map them into the JSON Schema data model as if the items were an array.

`schema` describes the whole stream-as-array; `itemSchema` describes one item and is what you want for anything genuinely streamed, because a consumer can validate each item as it arrives instead of waiting for the connection to close. Both may appear, but using both rarely beats putting `items` inside `schema`.

```yaml
responses:
  '200':
    description: Live event stream
    content:
      text/event-stream:
        itemSchema:                    # [3.2]
          type: object
          properties:
            event: { type: string, enum: [token, done] }
            data:  { type: string }
      application/jsonl:
        itemSchema:
          $ref: '#/components/schemas/LogLine'
```

For SSE, each event is modelled as if it were a JSON object with the SSE fields (`event`, `data`, `id`, `retry`); comments are ignored.

`prefixEncoding` / `itemEncoding` require either `itemSchema` or an array `schema` to be present.

## Encoding

Common: `contentType`, `headers` (map, `multipart` only). RFC6570-style: `style`, `explode`, `allowReserved`.

Used to say how a form or multipart property is serialized — e.g. a JSON-valued field inside `multipart/form-data`:

```yaml
requestBody:
  content:
    multipart/form-data:
      schema:
        type: object
        properties:
          metadata: { $ref: '#/components/schemas/Meta' }
          file: { type: string, format: binary }
      encoding:
        metadata: { contentType: application/json }
        file: { contentType: image/png }
```

## Responses, Response

**Responses Object** — keys are HTTP status codes as **quoted strings** (`'200'`, unquoted `200` is an integer in YAML and breaks some parsers), wildcard ranges `'1XX'`–`'5XX'`, or `default`. Specific codes beat ranges.

**Response Object**: `description` (**required** through 3.1, optional **[3.2]**), `summary` **[3.2]**, `headers` (map, name → Header \| Reference), `content`, `links`.

Header keys are case-insensitive per HTTP. `Content-Type` as a header key is ignored — it comes from the `content` map keys.

```yaml
responses:
  '200':
    description: The pet
    headers:
      X-Rate-Limit-Remaining:
        schema: { type: integer }
    content:
      application/json:
        schema: { $ref: '#/components/schemas/Pet' }
  '404':
    $ref: '#/components/responses/NotFound'
  default:
    $ref: '#/components/responses/Problem'
```

Write `description` even in 3.2 — most renderers still expect it.

## Header

Same fields as a Parameter Object minus `name` and `in` (the map key supplies the name). Serialization defaults to `style: simple`, `explode: false`.

Header values are **not** percent-encoded on serialization and must not be percent-decoded on parsing. `Set-Cookie` is special — it may legitimately appear multiple times with values that don't follow normal multi-value rules; see the spec's Header Object section.

## Example

| Field | Notes |
|---|---|
| `summary`, `description` | Human text. |
| `value` | The example, embedded. |
| `dataValue` | **[3.2]** The example as a *data structure* that must validate against the Schema Object. Mutually exclusive with `value`. |
| `serializedValue` | **[3.2]** The example as the *string that goes on the wire*, with all encoding applied. |
| `externalValue` | URI of the example content. Mutually exclusive with `value`. |

The `dataValue`/`serializedValue` split exists because a single field couldn't express both "here is the object" and "here is `color=blue&color=black`". For query parameters, headers and non-JSON media types this distinction is what makes examples actually correct.

```yaml
examples:
  Tokens:
    dataValue: [12345678, 90099]
    serializedValue: "12345678,90099"
```

## Link

`operationRef` **or** `operationId` (not both), `parameters` (map of parameter name → value or runtime expression), `requestBody`, `description`, `server`.

Links describe *design-time* relationships between operations — "the `id` in this response can be used as the `petId` path parameter of `getPet`". They are not HATEOAS and impose no runtime behaviour.

Runtime expression grammar: `$url`, `$method`, `$statusCode`, `$request.<source>`, `$response.<source>` where source is `header.<name>`, `query.<name>`, `path.<name>`, or `body#<json-pointer>`.

```yaml
links:
  GetPetById:
    operationId: getPet
    parameters:
      petId: $response.body#/id
```

## Callback

A map of runtime-expression keys → Path Item Objects, describing requests the API will make *back to a URL supplied in the original request*. The key expression is evaluated against the incoming request.

```yaml
callbacks:
  onEvent:
    '{$request.body#/callbackUrl}':
      post:
        requestBody:
          content:
            application/json:
              schema: { $ref: '#/components/schemas/Event' }
        responses:
          '204': { description: Acknowledged }
```

**Callbacks vs webhooks**: a callback's target URL is supplied per-request by the caller; a webhook **[3.1]** is registered out-of-band and lives at the document root. If the consumer told you where to POST in the request body, it's a callback. If they configured it in a dashboard, it's a webhook.

## Webhooks

**[3.1]** Root-level `webhooks` map: free-form name → Path Item Object.

```yaml
webhooks:
  newPet:
    post:
      requestBody:
        content:
          application/json:
            schema: { $ref: '#/components/schemas/Pet' }
      responses:
        '200': { description: Consumer acknowledged }
```

## Tag

| Field | Notes |
|---|---|
| `name` | **Required**, unique, the identifier operations reference. |
| `summary` | **[3.2]** Short display name. Replaces the `x-displayName` extension. |
| `description` | CommonMark. |
| `parent` | **[3.2]** `name` of a parent tag, giving a hierarchy. Replaces `x-tagGroups`. Must not form a cycle. |
| `kind` | **[3.2]** What sort of tag this is, so tooling can include or ignore it. Registered values include `nav`, `badge`, `audience` — see the Tag Kind registry at spec.openapis.org. |
| `externalDocs` | |

```yaml
tags:
  - name: products
    summary: Products
    kind: nav
  - name: books
    summary: Books & Literature
    parent: products
    kind: nav
  - name: digital-delivery
    summary: Digital Delivery
    kind: badge
paths:
  /giftcards:
    get:
      tags: [books, digital-delivery]   # one nav tag, one badge
```

Before 3.2, hierarchies and display names required vendor extensions, which is why so many existing documents carry `x-tagGroups` and `x-displayName`. Migrating them is one of the cleanest wins in a 3.2 upgrade.

## Reference

`$ref` (req), plus `summary` and `description` **[3.1]** which override the target's. In 3.0, siblings are ignored entirely.

Reference resolution:
- `#/components/schemas/Pet` — JSON Pointer within the current document.
- `./common.yaml#/components/schemas/Error` — relative to the current document's base URI.
- `https://example.com/schemas/pet.json` — absolute.
- Fragments in JSON/YAML documents are JSON Pointers (RFC 6901). Escape `/` as `~1` and `~` as `~0`.

The base URI comes from `$self` **[3.2]** if present, else the retrieval URI. This is exactly why `$self` was added: without it, moving a file changes what its relative refs mean.

## External Documentation

`url` (req), `description`.

## Specification Extensions

Any field beginning `x-` may be added to most objects. `x-oai-` and `x-oas-` are reserved for the OpenAPI Initiative. The OAI maintains an Extensions registry and a Namespace registry at spec.openapis.org — check there before inventing an extension, and prefer a native 3.2 field over an extension where one now exists (`summary`/`parent`/`kind` over `x-displayName`/`x-tagGroups`).

Extensions are ignored by conforming tools that don't know them, which cuts both ways: harmless, but also silently non-functional.

## Where `$ref` is legal

Roughly: anywhere the spec types a field as `X | Reference Object`. Practically:

**Yes** — schemas, parameters, request bodies, responses (individual, and `default`), headers, examples, links, callbacks, security schemes, path items (**[3.1]** in `components.pathItems`, and the Path Item `$ref` field), media types (**[3.2]**, via `components.mediaTypes`).

**No** — the `paths` map values are Path Item Objects using the legacy `$ref` field rather than a Reference Object; `info`, `servers`, `tags`, and Discriminator `mapping` targets are not references (mapping values are schema names or URIs, resolved differently). You cannot `$ref` an individual Operation.

When a target isn't referenceable, the tool for reuse is **Overlay** (see `overlay.md`) or a build-time bundling step, not `$ref`.
