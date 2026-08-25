# Schema Objects

The Schema Object is where most of the modelling work happens and where most of the subtle breakage lives.

## Contents

- [What a Schema Object is, per version](#what-a-schema-object-is-per-version)
- [Types, formats and the data model](#types-formats-and-the-data-model)
- [Nullability](#nullability)
- [Objects and required](#objects-and-required)
- [Composition: allOf, oneOf, anyOf, not](#composition-allof-oneof-anyof-not)
- [Discriminator](#discriminator)
- [readOnly and writeOnly](#readonly-and-writeonly)
- [Binary and file content](#binary-and-file-content)
- [Recursion and references](#recursion-and-references)
- [Generics and dynamic references](#generics-and-dynamic-references)
- [Enums and annotated enums](#enums-and-annotated-enums)
- [XML Object](#xml-object)
- [Common modelling mistakes](#common-modelling-mistakes)

---

## What a Schema Object is, per version

- **3.1 / 3.2**: full **JSON Schema draft 2020-12**, plus the OAS additions `discriminator`, `xml`, `externalDocs`, and `example` (deprecated in favour of the JSON Schema `examples` array).
- **3.0**: a modified subset of an older JSON Schema draft, with `nullable`, boolean `exclusiveMinimum`/`exclusiveMaximum`, and singular `example`.

Practical consequence: in 3.1+ you can lift schemas straight out of a JSON Schema repository and use them, and vice versa. In 3.0 you cannot.

Available in 3.1+ but **not** 3.0: `$defs`, `$anchor`, `$dynamicRef`/`$dynamicAnchor`, `const`, `if`/`then`/`else`, `dependentSchemas`, `dependentRequired`, `prefixItems`, `patternProperties`, `propertyNames`, `unevaluatedProperties`, `unevaluatedItems`, `contains`/`minContains`/`maxContains`, `contentMediaType`, `contentEncoding`, `contentSchema`.

## Types, formats and the data model

Types: `null`, `boolean`, `object`, `array`, `number`, `integer`, `string`. In 3.1+, `type` may be an array of these.

`format` is an **annotation, not an assertion**. A conforming validator is not required to reject `"not-an-email"` for `format: email`. If the constraint matters — and it usually does — back it with `pattern`, `maxLength`, `minimum`, or an explicit `enum`.

Commonly used formats (OAS-registered or conventional): `int32`, `int64`, `float`, `double`, `date`, `date-time`, `duration`, `time`, `password`, `uuid`, `uri`, `uri-reference`, `email`, `hostname`, `ipv4`, `ipv6`, `byte` (3.0), `binary` (3.0), `regex`, `json-pointer`, `decimal` / `decimal128`. The OAI maintains a Format registry at spec.openapis.org — check it before inventing one, and prefer a registered format so generators recognise it.

`format: int64` matters in practice: many languages' JSON parsers lose precision above 2^53, so large IDs are often better modelled as `type: string` with a `pattern`.

## Nullability

```yaml
# 3.1 / 3.2
middleName: { type: [string, "null"] }

# 3.0
middleName: { type: string, nullable: true }
```

Note `"null"` must be **quoted** in YAML — bare `null` is the null value, not the string.

Making a `$ref` nullable in 3.1+:
```yaml
address:
  oneOf:
    - { $ref: '#/components/schemas/Address' }
    - { type: "null" }
```

An optional property and a nullable property are different things. `required: [middleName]` with `type: [string, "null"]` means "the key must be present, and may be null". Omitting it from `required` means "the key may be absent". Decide which your API actually does — clients behave differently for `{"middleName": null}` versus `{}`.

## Objects and required

```yaml
type: object
required: [id, name]        # array of property names, on the PARENT
properties:
  id:   { type: string, format: uuid }
  name: { type: string, minLength: 1 }
  tags: { type: array, items: { type: string } }
additionalProperties: false
```

`required: true` **inside a property is a no-op.** This mistake is extremely common — it looks right, validates fine, and enforces nothing.

`additionalProperties` may be `false`, `true`, or a schema (`additionalProperties: { type: string }` for a map of strings). Note it interacts badly with `allOf` — see below.

Free-form objects: `type: object` with no `properties` and no `additionalProperties` constraint. Generators typically map this to `Dict[str, Any]`.

## Composition: allOf, oneOf, anyOf, not

- **`allOf`** — must satisfy *all* subschemas. Use for extension/mixin ("a Dog is an Animal plus these fields").
- **`oneOf`** — must satisfy *exactly one*. Use for genuinely disjoint alternatives.
- **`anyOf`** — must satisfy *at least one*. Use when overlap is acceptable.
- **`not`** — must not satisfy.

```yaml
Dog:
  allOf:
    - $ref: '#/components/schemas/Pet'
    - type: object
      required: [breed]
      properties:
        breed: { type: string }
```

### The allOf + additionalProperties trap

Subschemas in `allOf` are evaluated **independently against the whole instance**. So:

```yaml
Pet:
  type: object
  properties: { name: { type: string } }
  additionalProperties: false      # ← poison
Dog:
  allOf:
    - $ref: '#/components/schemas/Pet'
    - type: object
      properties: { breed: { type: string } }
```

`{"name": "Rex", "breed": "Corgi"}` **fails** — the `Pet` subschema sees `breed` as an unknown extra property. `additionalProperties` has no idea the sibling subschema declared it.

Fixes: drop `additionalProperties: false` from the base; or in 3.1+ use `unevaluatedProperties: false` on the composed schema, which *does* account for what sibling subschemas evaluated:

```yaml
Dog:
  allOf:
    - $ref: '#/components/schemas/Pet'     # Pet without additionalProperties
    - type: object
      properties: { breed: { type: string } }
  unevaluatedProperties: false             # 3.1+
```

### oneOf vs anyOf in practice

`oneOf` requires *exactly* one match, so if two branches can both validate the same payload it fails. Two object schemas with all-optional properties will both match `{}`. Either make the branches genuinely disjoint (distinct `required` sets, or a `const` tag field) or use `anyOf`.

Codegen note: `oneOf`/`anyOf` translate poorly into many languages. `oneOf` with a discriminator produces clean tagged unions; without one, generators fall back to `Any`, untagged unions, or generated wrapper classes. If you care about the generated client, tag your unions.

## Discriminator

An **optimization hint**, not a validator. It tells tooling which `oneOf`/`anyOf` branch to select without trial-and-error, and drives sensible class hierarchies in generated code. The branches must still be independently valid on their own.

```yaml
Pet:
  oneOf:
    - $ref: '#/components/schemas/Dog'
    - $ref: '#/components/schemas/Cat'
  discriminator:
    propertyName: petType
    mapping:
      dog: '#/components/schemas/Dog'
      cat: '#/components/schemas/Cat'
      lizard: 'https://example.com/schemas/Lizard.json'
```

Fields: `propertyName` (required), `mapping` (value → schema name or URI), `defaultMapping` **[3.2]**.

Rules:
- `propertyName` must be a property that actually exists on each branch. Through 3.1 it must also be `required`; **[3.2]** allows it to be optional, in which case `defaultMapping` supplies the fallback.
- Without `mapping`, the property value is matched against the *component name* (so a value of `Dog` selects `#/components/schemas/Dog`).
- `mapping` values that look like a name are resolved as component names; values containing `/` or `#` are treated as references.
- `defaultMapping` **[3.2]** points at the schema to use when the value matches nothing — previously an unmatched value was simply an error.

The `allOf` inheritance idiom (branches point *up* at the parent rather than the parent listing them):

```yaml
Pet:
  type: object
  required: [petType]
  properties:
    petType: { type: string }
  discriminator:
    propertyName: petType
Dog:
  allOf:
    - $ref: '#/components/schemas/Pet'
    - type: object
      properties: { breed: { type: string } }
```
This is what most generators expect for class inheritance. It's less precise as validation (nothing stops a payload from claiming `petType: dog` while missing `breed`) but produces far better code.

## readOnly and writeOnly

`readOnly: true` — appears in responses, must not be sent in requests. `writeOnly: true` — the reverse.

They let one schema serve both directions:

```yaml
User:
  type: object
  required: [id, email, password]
  properties:
    id:       { type: string, readOnly: true }
    email:    { type: string }
    password: { type: string, writeOnly: true }
```

A `readOnly` property listed in `required` is required in *responses only*; `writeOnly` likewise in requests only. This is the specified behaviour, but tool support varies — validators, mock servers and generators disagree about it often enough that for anything high-stakes, separate `UserCreate` / `UserResponse` schemas are the more predictable choice.

## Binary and file content

```yaml
# 3.0
avatar: { type: string, format: binary }
blob:   { type: string, format: byte }        # base64

# 3.1 / 3.2
avatar: { contentMediaType: image/png }
blob:   { type: string, contentEncoding: base64 }
```

A whole-body binary upload:
```yaml
requestBody:
  content:
    application/octet-stream: {}    # no schema needed — any bytes
```

Multipart with a file:
```yaml
requestBody:
  content:
    multipart/form-data:
      schema:
        type: object
        properties:
          file:     { contentMediaType: application/octet-stream }
          metadata: { $ref: '#/components/schemas/Meta' }
      encoding:
        metadata: { contentType: application/json }
```

## Recursion and references

Self-referential schemas are fine and widely supported:

```yaml
TreeNode:
  type: object
  properties:
    value:    { type: string }
    children:
      type: array
      items: { $ref: '#/components/schemas/TreeNode' }
```

Mutual recursion works the same way. What varies is *tooling*: renderers may expand a fixed number of levels, and generators may or may not handle cycles cleanly. Depth-limit the data itself where you can.

`$ref` inside a Schema Object resolves as a JSON Schema `$ref`, using the schema's base URI (`$id`, or the document's `$self`/retrieval URI). Escaping in JSON Pointers: `/` → `~1`, `~` → `~0`.

## Generics and dynamic references

**[3.1+]** `$dynamicRef`/`$dynamicAnchor` express generic containers — a paginated envelope whose item type is filled in by the referencing schema:

```yaml
components:
  schemas:
    PaginatedList:
      type: object
      required: [items, total]
      properties:
        total: { type: integer }
        items:
          type: array
          items:
            $dynamicRef: '#itemType'
    PetList:
      $ref: '#/components/schemas/PaginatedList'
      $defs:
        itemType:
          $dynamicAnchor: itemType
          $ref: '#/components/schemas/Pet'
```

Powerful and correct, but **tooling support is thin**. Most generators do not implement dynamic references. Unless you've verified your toolchain handles them, write the envelope out per type — verbose, but it works everywhere. Flag the tradeoff rather than silently choosing for the user.

## Enums and annotated enums

```yaml
status:
  type: string
  enum: [available, pending, sold]
```

`enum` carries no per-value documentation. To annotate values, `oneOf` with `const` **[3.1+]**:

```yaml
status:
  oneOf:
    - { const: available, title: Available, description: In stock now }
    - { const: pending,   title: Pending,   description: Reserved, awaiting payment }
    - { const: sold,      title: Sold,      description: No longer available }
```

Generators vary in how well they render this; the widely-supported fallback is a plain `enum` plus a Markdown table in `description`.

Adding a value to a response enum is a **breaking change** for strict clients. Consider whether the field should be an open `type: string` with documented known values instead.

## XML Object

Fields: `name`, `namespace`, `prefix`, `attribute` **[dep in 3.2]**, `wrapped` **[dep in 3.2]**, `nodeType` **[3.2]**.

**[3.2]** replaces the two booleans with an explicit `nodeType` (`element`, `attribute`, `text`, and related values), adds ordered elements and mixed content via `prefixItems`, and specifies `null` serialization as `xsi:nil="true"`.

```yaml
# 3.0 / 3.1
Pet:
  type: object
  xml: { name: pet, namespace: 'http://example.com/schema', prefix: p }
  properties:
    id:   { type: integer, xml: { attribute: true } }
    tags:
      type: array
      xml: { wrapped: true, name: tags }
      items: { type: string, xml: { name: tag } }
```

XML support across tooling is uneven. If XML is a first-class output for your API, test the renderers and generators you actually use rather than trusting the document.

## Common modelling mistakes

- `required: true` inside a property instead of `required: [...]` on the parent.
- `nullable: true` in a 3.1+ document — silently ignored.
- `additionalProperties: false` on an `allOf` base, breaking every subtype.
- `oneOf` branches that can both match the same payload.
- Relying on `format` for validation.
- `int64` IDs that lose precision in JavaScript clients.
- Discriminator `propertyName` that isn't `required` on the branches (through 3.1).
- One schema doing double duty for create/update/response with a thicket of `readOnly`/`writeOnly` — usually clearer as separate schemas.
- Deeply nested inline schemas instead of named components: unreadable, unreusable, and generators emit anonymous class names like `InlineResponse200`.
