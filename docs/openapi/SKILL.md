---
name: openapi
description: Expert reference for the OpenAPI Specification (OAS 3.2/3.1/3.0, Swagger 2.0) plus Arazzo (workflows) and Overlay (patching) — object model, JSON Schema, serialization, security. Use whenever the user writes, reviews, lints, bundles, migrates or generates code from an OpenAPI or Swagger description — openapi.yaml, swagger.json, FastAPI or Pydantic schema output, $ref and components, allOf/oneOf/discriminator modelling, style/explode serialization, securitySchemes and OAuth flows, webhooks, callbacks, API design review, governance rulesets, Spectral or Redocly linting, client and server codegen, contract testing, spec diffing. Trigger on casual phrasings too, like "document this endpoint", "is my API spec any good", "convert this to 3.1", or a pasted YAML blob of paths and components. Never answer field names, version differences or serialization rules from memory — they differ materially across 3.0/3.1/3.2 and mistakes silently break tooling instead of erroring. Not for AsyncAPI, GraphQL or gRPC.
---

# OpenAPI Skill

The **OpenAPI Specification (OAS)** is a language-agnostic description format for HTTP APIs, governed by the OpenAPI Initiative under the Linux Foundation. An **OpenAPI Description (OAD)** — one or more JSON/YAML documents — is the machine-readable contract that documentation renderers, code generators, mock servers, gateways, and contract-test tools all consume.

The OAI publishes three specifications:

| Spec | Latest | What it describes |
|---|---|---|
| **OpenAPI Specification (OAS)** | **3.2.0** (19 Sep 2025) | The shape of a single HTTP API |
| **Arazzo** | **1.1.0** | Sequences of API calls — workflows spanning one or more APIs |
| **Overlay** | **1.1.0** | Declarative patches applied *to* an OpenAPI document |

Also current: **OAS 3.1.2** (latest 3.1 patch), **OAS 3.0.4** (latest 3.0 patch), and **Swagger 2.0** — still very much alive in older estates.

There is **no OpenAPI 4.0**. "Moonwalk" is a design effort for a future major version with no stable spec and no production tooling. If a user mentions it, say so plainly rather than speculating about its contents.

## When to consult which reference file

This skill is a router. Read the relevant file(s) before answering — do not reconstruct field names or serialization rules from memory. Reading a reference file is cheap; a wrong field name produces a document that *validates in one tool and silently renders wrong in another*, which is far more expensive to debug.

| If the task involves… | Read |
|---|---|
| Any object's fields — OpenAPI, Info, Server, Path Item, Operation, Response, Media Type, Header, Tag, Link, Callback, Example, Reference, Components; what's required; where `$ref` is legal; webhooks and callbacks | `references/object-model.md` |
| Which version to target; 3.0 → 3.1 or 3.1 → 3.2 migration; "why does this work in 3.0 but not 3.1"; Swagger 2.0 conversion; what a given version supports | `references/versions.md` |
| Schema Objects — `allOf`/`oneOf`/`anyOf`, `discriminator`, nullability, `format` values, binary/file content, `readOnly`/`writeOnly`, recursion, generics, JSON Schema 2020-12 keywords | `references/schema-objects.md` |
| Parameters and how values hit the wire — `style`/`explode`, `content` vs `schema`, `in: querystring`, arrays and objects in query strings, headers, cookies, multipart, `Encoding` | `references/parameters-serialization.md` |
| `securitySchemes`, OAuth2 flows, API keys, bearer/JWT, mTLS, OIDC, scopes, AND/OR semantics of `security`, making auth optional | `references/security.md` |
| Designing a *good* API contract; review or governance; naming, versioning, pagination, error formats, idempotency; writing Spectral/Redocly rules; what to flag in a spec review | `references/design-and-governance.md` |
| Any Python work — FastAPI/Pydantic/Litestar/Connexion, validating, bundling, linting, generating clients or models, mocking, contract testing, diffing | `references/python-tooling.md` |
| Arazzo — workflows, steps, `criteria`, runtime expressions, `successActions`/`failureActions`, chaining calls across APIs | `references/arazzo.md` |
| Overlay — patching a spec you don't own, `actions`, JSONPath `target`, `update`/`remove`, per-audience variants | `references/overlay.md` |

For multi-part questions, read several. A "review my spec" request typically needs `design-and-governance.md` plus whichever of `schema-objects.md` / `security.md` / `parameters-serialization.md` the document actually exercises.

## Core mental model

Internalize this before touching a document. Most OpenAPI confusion traces back to one of these five points.

1. **The document describes HTTP messages, not your code.** Every construct answers "what bytes go over the wire, and what do they mean?" When a modelling question feels hard, re-ask it as "what does the request/response actually look like?" — the answer usually falls out.

2. **`paths` → Path Item → Operation → (parameters, requestBody, responses).** A Path Item is keyed by a templated URL path and holds one Operation per HTTP method. Parameters declared on the Path Item apply to every Operation under it; an Operation can *override* an inherited parameter (same `name` + `in`) but can never remove it.

3. **`components` is inert.** Nothing under `components` affects the API unless something `$ref`s it. Unused components are dead weight — they bloat generated clients and confuse readers. Component keys must match `^[a-zA-Z0-9\.\-_]+$`.

4. **Schema Objects are JSON Schema (2020-12 since OAS 3.1), with OAS extensions.** In 3.0 they are a modified subset of an older draft. This single fact drives most cross-version breakage — `nullable`, `exclusiveMinimum`, `example` vs `examples`, and binary handling all differ. See `references/versions.md`.

5. **Uniqueness rules are load-bearing.** `operationId` must be unique across the whole description. A parameter is unique by (`name`, `in`). Tag `name` must be unique. Two paths that differ only in the *name* of a template variable (`/pets/{petId}` vs `/pets/{name}`) are the *same path* and therefore invalid.

## Traps that bite repeatedly

These are the errors that appear over and over in real documents. Check for them by reflex.

- **`example` vs `examples` — different objects, different types.** In a **Media Type / Parameter / Header** Object, `examples` is a *map* of named Example Objects and `example` is a single raw value; they are mutually exclusive. Inside a **Schema Object** (3.1+), `examples` is a JSON Schema keyword and is an *array* of raw values, while the singular `example` is deprecated. Mixing these up is the single most common OpenAPI mistake.

- **`$ref` siblings.** In OAS 3.0, any key alongside `$ref` is ignored. In 3.1+, a Reference Object may carry `summary` and `description` overrides, and inside Schema Objects `$ref` sits alongside any keyword normally. Never rely on sibling keys in a 3.0 document. Note the Path Item Object's `$ref` is still the legacy form even in 3.2.

- **`nullable` does not exist outside 3.0.** In 3.1/3.2 write `type: [string, "null"]`. Writing `nullable: true` in a 3.1 document is not an error — it's an ignored unknown keyword, so the field silently stops being nullable.

- **`required` lives on the parent object, not the property.** `required` is an array of property names on the enclosing `type: object` schema. Putting `required: true` inside a property is a no-op. (The *Parameter* Object's `required` is a different, boolean field — and for `in: path` it must be `true`.)

- **Response `description` was required through 3.1** and is only optional in 3.2. Most renderers still expect it. Always write one.

- **`security: []` vs `security: [{}]`.** An empty *array* removes all security. An array containing an empty *object* makes security optional (anonymous access allowed alongside the other alternatives). These are not the same, and confusing them changes who can call the endpoint.

- **Top-level `security` is OR across entries, AND within an entry.** `[{a: []}, {b: []}]` means "a or b". `[{a: [], b: []}]` means "a and b, both".

- **Servers `url` is concatenated with the path, not URL-resolved.** `url: https://x.com/v1` plus path `/pets` gives `https://x.com/v1/pets`. A trailing slash on the server URL produces `//pets`.

- **`format` is an annotation, not validation.** `format: email` or `format: uuid` does not make a conforming validator reject bad values unless it opts into format assertion. Add `pattern`/`maxLength` when the constraint actually matters.

- **`additionalProperties: false` plus `allOf` does not do what people expect.** The subschemas in `allOf` are evaluated independently, so a parent that forbids extra properties will reject the child's properties. See `references/schema-objects.md`.

- **A `discriminator` does not perform validation.** It is an optimization hint telling tooling which `oneOf`/`anyOf` branch to pick. The branches must still be independently valid.

## Workflow

1. **Establish the version first.** Read the `openapi` (or `swagger`) field before saying anything about field legality. If the user hasn't got a document yet, ask what their tooling supports — 3.1 is the safe modern default; 3.2 is correct for new work if the toolchain handles it; 3.0.4 if a gateway or generator forces it.

2. **Read the relevant reference file(s).** Especially before writing serialization, security, or schema composition — those are the three areas where plausible-looking guesses are wrong.

3. **Prefer showing the smallest correct YAML fragment** over a whole document, unless the user asked for a full spec. Use YAML (the spec's own examples do) unless they're working in JSON.

4. **Validate what you produce.** For anything non-trivial, run `scripts/oas_lint.py` (below) and, when the environment allows, a real validator — see `references/python-tooling.md`. Do not claim a document is valid without checking.

5. **Be explicit about which version an answer assumes.** "In 3.1 you'd write X; in 3.0 it was Y" is almost always more useful than an unqualified answer.

6. **Don't assert current tool support from memory.** Whether a given linter or generator handles OAS 3.2 features (`additionalOperations`, `itemSchema`, `querystring`) changes month to month. Say what the spec permits, then flag that tool support should be verified — or check it, if search is available.

## Bundled script

`scripts/oas_lint.py` — a dependency-light structural checker for the mistakes above. It is not a replacement for a conformance validator (`openapi-spec-validator`) or a style linter (Spectral, Redocly, vacuum); it catches the *semantic* problems those tools often miss.

```bash
python scripts/oas_lint.py openapi.yaml            # human-readable findings
python scripts/oas_lint.py openapi.yaml --format json
python scripts/oas_lint.py openapi.yaml --min-severity error
```

Checks: dangling and unresolvable `$ref`s; unused components; path-template variables without matching parameters (and vice versa); missing, duplicated, or non-conventional `operationId`s; operations lacking success or error responses; version-inappropriate keywords (`nullable` in 3.1+, `webhooks` in 3.0, boolean `exclusiveMinimum`, Schema-Object `example`); security requirements naming undefined schemes or undeclared scopes; operation tags not declared at the root; `additionalOperations` misuse and `query`/`querystring` conflicts (3.2); duplicate parameters. Reads JSON natively; YAML needs `pyyaml`.

Run it, then read the findings and explain the ones that matter — the point is to give the user a prioritized fix list, not to paste raw output.

## Authoritative sources

- https://spec.openapis.org — all published specs and the extension registries (extension fields, namespaces, formats, tag kinds, media types)
- https://spec.openapis.org/oas/latest.html — the current OAS, normative
- https://learn.openapis.org — the OAI's own tutorials, migration guides, and worked examples
- https://tools.openapis.org — community-maintained tooling index
- https://github.com/OAI/OpenAPI-Specification — issues, discussions, release notes
