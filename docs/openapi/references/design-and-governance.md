# API Design, Review and Governance

For designing a contract worth publishing, reviewing someone else's, and enforcing consistency across many.

## Contents

- [Design-first vs code-first](#design-first-vs-code-first)
- [Document layout](#document-layout)
- [Naming](#naming)
- [Resource and operation design](#resource-and-operation-design)
- [Errors](#errors)
- [Pagination](#pagination)
- [Filtering, sorting, partial responses](#filtering-sorting-partial-responses)
- [Versioning](#versioning)
- [Breaking changes](#breaking-changes)
- [Documentation quality](#documentation-quality)
- [Spec review checklist](#spec-review-checklist)
- [Governance and linting](#governance-and-linting)
- [Multi-file organization](#multi-file-organization)

---

## Design-first vs code-first

**Design-first**: the document is the source of truth; server stubs, clients, mocks and tests derive from it. Best when multiple teams or external consumers depend on the contract, or when frontend and backend need to work in parallel against a mock. Costs discipline — the document must not drift.

**Code-first**: the document is generated from annotated code (FastAPI, Litestar, drf-spectacular, springdoc). Best when one team owns both ends and speed matters. Cheap to keep in sync; hard to keep *clean* — generated documents leak internal model names, produce `InlineResponse200` schemas, and miss examples and error responses.

Both are legitimate. What matters is that the document in your repo matches what the server does — enforce it in CI with contract tests either way.

For code-first done well, see the customization guidance in `python-tooling.md`. The single highest-value habit: name your response models explicitly and declare error responses, or your generated spec will be technically accurate and useless to a consumer.

## Document layout

Order the document the way a reader meets it: `openapi`, `info`, `servers`, `tags`, `security`, `paths`, `webhooks`, `components`. Group `paths` by resource, not alphabetically.

Inside `components.schemas`, one schema per domain concept, plus explicit request/response variants where they genuinely differ (`PetCreate`, `PetUpdate`, `Pet`). Inline schemas are acceptable for one-off wrappers, but anything appearing twice should be a named component — generators name inline schemas badly and readers can't navigate them.

## Naming

Pick a convention and hold it. What matters is not which one:

- **Paths**: lowercase, hyphenated, plural nouns — `/purchase-orders/{orderId}/line-items`.
- **Path parameters**: `camelCase` or `snake_case`, consistently. `{orderId}` not `{order_id}` in one place and `{orderID}` in another.
- **Query parameters**: match the language of your body fields.
- **Body fields**: `camelCase` (JS/Java-facing) or `snake_case` (Python/Ruby-facing). Mixing them in one API is the single most-flagged issue in spec reviews.
- **Schema names**: `PascalCase`, singular, domain language — `PurchaseOrder`, not `PurchaseOrdersResponseDTO`.
- **`operationId`**: `verbNoun` camelCase — `listPets`, `getPet`, `createPet`, `updatePet`, `deletePet`. Generators turn these directly into method names, so `get_pet_by_id_v2_final` becomes a real client method somebody has to type.
- **Tags**: one per resource group, declared at the root with a `description`. **[3.2]** use `summary` for display and `parent` for hierarchy instead of `x-displayName`/`x-tagGroups`.

## Resource and operation design

- Nouns for resources, HTTP methods for verbs. `/getUsers` is an RPC call wearing a REST costume — if the API really is RPC, be honest about it rather than half-committing.
- `GET` safe and idempotent, `PUT`/`DELETE` idempotent, `POST` not. **[3.2]** `query` for safe, idempotent reads that need a request body — the honest replacement for `POST /search`.
- `POST` returning `201` with a `Location` header and the created resource body.
- `204 No Content` for deletes with nothing to say.
- `PATCH` needs a declared media type: `application/merge-patch+json` (RFC 7386) or `application/json-patch+json` (RFC 6902). "PATCH with a partial object" is `merge-patch`; say so.
- Nest at most one level (`/orders/{id}/items`). Deeper nesting encodes a hierarchy that will change.
- Model long-running work explicitly: `202 Accepted` plus a status resource, not a request that hangs.
- Idempotency for unsafe operations: an `Idempotency-Key` header, documented, with the retry semantics spelled out in `description`.

## Errors

Use **RFC 9457 Problem Details** (`application/problem+json`) unless you have a reason not to. It's a standard, it's extensible, and consumers already have parsers.

```yaml
components:
  schemas:
    Problem:
      type: object
      required: [type, title, status]
      properties:
        type:     { type: string, format: uri, default: about:blank }
        title:    { type: string }
        status:   { type: integer, minimum: 100, maximum: 599 }
        detail:   { type: string }
        instance: { type: string, format: uri }
  responses:
    Problem:
      description: Error
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/Problem' }
```

Then reference it, with a `default` catching the rest:

```yaml
responses:
  '200': { description: OK, content: { application/json: { schema: { $ref: '#/components/schemas/Pet' } } } }
  '404': { $ref: '#/components/responses/Problem' }
  default: { $ref: '#/components/responses/Problem' }
```

Document the error codes each operation can actually return — not a boilerplate 400/401/403/404/500 block copy-pasted everywhere, which teaches consumers to ignore it. Validation errors deserve a field-level extension with the offending pointers.

## Pagination

Pick one style per API and document it consistently.

**Cursor** — correct for large or mutating collections; no skipped or duplicated rows when data changes mid-scan.
```yaml
parameters:
  - { name: cursor, in: query, schema: { type: string }, description: Opaque cursor from a previous response }
  - { name: limit,  in: query, schema: { type: integer, minimum: 1, maximum: 100, default: 20 } }
```
Response envelope carrying `nextCursor` (null or absent at the end).

**Offset/limit** — simpler, fine for small stable datasets, wrong for anything that changes under the reader.

**Link header** (RFC 8288) — `Link: <...>; rel="next"`. Document it as a response header.

Whatever you choose: document the maximum `limit`, what happens when it's exceeded, and whether a total count is available (it often shouldn't be — counting is expensive).

## Filtering, sorting, partial responses

- Simple filters as query params: `?status=active&createdAfter=2026-01-01`.
- Complex filters — **[3.2]** `query` method with a body, or `in: querystring` with a documented grammar. Don't invent bracket syntax and leave it undescribed.
- Sorting: `?sort=-createdAt,name` with the convention stated and the sortable fields enumerated.
- Sparse fieldsets: `?fields=id,name`. Document which fields are always present regardless.

## Versioning

- **URL path** (`/v1/resources`) — most visible, easiest to route and cache, most common. Put it in `servers[].url`, not in every path.
- **Media type** (`application/vnd.example.v2+json`) — cleaner in theory, poor tooling support, confuses consumers.
- **Header** (`X-API-Version`) — invisible in a browser or a log; needs discipline.

`info.version` should be the document's semantic version and should move on every published change. It is not the API's major version, though many teams usefully tie them.

Prefer additive evolution over new major versions. Every major version you publish is a version you must run in production until every consumer migrates.

## Breaking changes

**Breaking for consumers**: removing an endpoint, field, or enum value; adding a required request field; narrowing a type or constraint; changing a status code; changing auth requirements; renaming anything; making an optional response field conditional.

**Usually safe**: adding an endpoint; adding an optional request field; adding a response field (unless clients validate strictly — many do); adding a new optional query parameter; loosening a constraint.

**The trap**: adding an enum value to a *response* breaks strictly-validating clients. If a field's value set will grow, model it as `type: string` with documented known values and say so, rather than as a closed `enum`.

Automate this. `oasdiff` classifies changes as breaking/non-breaking and belongs in CI — see `python-tooling.md`.

## Documentation quality

The technically-valid-but-useless document is the norm, not the exception. What lifts it:

- A `summary` on every operation. Renderers use it as the title; without it consumers see raw paths.
- A `description` explaining *when and why* to call the operation, not restating the summary.
- At least one realistic example per non-trivial request and response. **[3.2]** `dataValue`/`serializedValue` for parameters and non-JSON bodies.
- `description` on every non-obvious schema property, with units and formats (`Duration in milliseconds`, `ISO 4217 currency code`).
- Documented error cases with what a consumer should *do* about them.
- Auth documented well enough to make a first call: how to get a token, which scopes, what expiry.
- Rate limits, quotas, and their headers.
- `deprecated: true` plus a `description` saying what to use instead and when it goes away.

## Spec review checklist

Structural — run `scripts/oas_lint.py`, then read for these by hand:

- [ ] Version declared and consistent with the features used
- [ ] `servers` present and correct (no trailing slash, no `localhost` in a published spec)
- [ ] Every path template variable has a matching `required: true` path parameter
- [ ] `operationId` on every operation, unique, in a codegen-friendly convention
- [ ] No dangling `$ref`s; no unused components
- [ ] Every operation has at least one 2xx and a documented error path
- [ ] Response `description` present (still expected by tooling even where 3.2 makes it optional)
- [ ] Security schemes defined, referenced, scopes declared; public endpoints explicitly `security: []`
- [ ] Naming consistent across paths, parameters, fields and schemas
- [ ] Nullability, `required`, and `readOnly`/`writeOnly` say what the API actually does
- [ ] No `nullable:` in a 3.1+ document
- [ ] Examples present, realistic, and free of credentials or real personal data
- [ ] Pagination consistent and documented
- [ ] Errors use one schema, ideally RFC 9457
- [ ] Tags declared at root with descriptions; operations tagged
- [ ] No stray `x-` extensions duplicating a native 3.2 field

When reporting a review, lead with the handful of findings that would actually bite a consumer. A flat list of forty style nits buries the two real bugs.

## Governance and linting

**Spectral** (JS, the de-facto standard) and **vacuum** (Go, much faster, Spectral-ruleset-compatible) both run rulesets in CI. **Redocly CLI** has its own rules plus bundling and docs. Built-in rulesets to start from: `spectral:oas`, and opinionated ones from Redocly, Azure, and Adidas.

A house ruleset is worth writing once. Sketch:

```yaml
extends: [[spectral:oas, all]]
rules:
  operation-operationId: error
  operation-summary: error
  operation-tag-defined: error
  operation-4xx-response: warn
  no-$ref-siblings: off              # legal in 3.1+
  path-params-defined: error

  house-path-kebab-case:
    description: Paths must be lowercase kebab-case
    given: $.paths[*]~
    severity: error
    then:
      function: pattern
      functionOptions:
        match: "^(/[a-z0-9\\-{}]+)+$"

  house-schema-property-descriptions:
    description: Schema properties need descriptions
    given: $.components.schemas[*].properties[*]
    severity: warn
    then:
      field: description
      function: truthy

  house-no-nullable:
    description: Use type arrays, not nullable (3.1+)
    given: $..nullable
    severity: error
    then:
      function: falsy
```

Roll out at `warn` first. A ruleset that fails the build on day one gets disabled on day two.

Pipeline worth aiming for: **validate** (conformance) → **lint** (house rules) → **diff** (breaking-change gate against the published version) → **contract test** (does the server match?) → **publish** (docs + client SDKs).

## Multi-file organization

Splitting a large document keeps it reviewable:

```
openapi/
├── openapi.yaml            # root: info, servers, tags, security, $refs into paths/
├── paths/
│   ├── pets.yaml
│   └── pets_{petId}.yaml
└── components/
    ├── schemas/
    │   ├── Pet.yaml
    │   └── Problem.yaml
    ├── responses/
    └── parameters/
```

Root:
```yaml
openapi: 3.2.0
$self: https://api.example.com/openapi.yaml    # [3.2] makes relative refs deterministic
paths:
  /pets:
    $ref: './paths/pets.yaml'
components:
  schemas:
    Pet:
      $ref: './components/schemas/Pet.yaml'
```

Bundle to a single file for publication (`redocly bundle`, `openapi-spec-validator` after bundling, or `prance` in Python) — many consumers and generators still choke on multi-file references. Keep the split version as source, the bundle as a build artifact, and lint the bundle.

**[3.2]** `$self` is the fix for the classic multi-file failure mode where refs resolve differently depending on whether the file was fetched from a URL, read from disk, or embedded.
