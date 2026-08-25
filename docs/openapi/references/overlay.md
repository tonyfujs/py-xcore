# Overlay Specification

**Current: 1.1.0.** Previously 1.0.0.

An Overlay is a small JSON/YAML document containing an **ordered list of actions** applied to an OpenAPI description, producing a modified description. It exists so you can transform a spec **repeatably and deterministically** without hand-editing it — which matters whenever the spec is generated, vendored, or owned by someone else.

## What it's for

- **Adding what code-first generators can't produce** — summaries, descriptions, realistic examples, `x-` codegen hints — without touching application code or hand-patching a regenerated file.
- **Audience variants from one source** — public, partner and internal views of the same API, each an overlay over the canonical document, all guaranteed in sync because there's only one source.
- **Fixing a vendor's spec** you don't control, in a way that survives their next release.
- **Environment differences** — swapping `servers` for dev/staging/prod.
- **Localization** — one overlay per language, replacing `description` fields.

The alternative — three hand-maintained copies of the spec — always drifts. That's the whole argument for overlays in one sentence.

## Structure

```yaml
overlay: 1.1.0
info:
  title: Public-facing variant
  version: 1.0.0
extends: https://api.example.com/openapi.yaml    # optional: the intended target
actions:
  - target: $.info
    description: Consumer-facing framing
    update:
      title: Example Public API
      description: |
        Rich **CommonMark** description for the developer portal.

  - target: $.paths['/internal/debug']
    description: Not for public consumption
    remove: true
```

Root: `overlay` (version, required), `info` (`title` + `version`, required), `extends` (optional URL of the target document), `actions` (required, non-empty, ordered).

**Action Object**: `target` (required, a JSONPath expression), `description`, and one of `update`, `remove: true`, or `copy` **[1.1]**.

Actions apply **in document order**, and each sees the result of the previous ones — so an action can legitimately depend on a node an earlier action created. Within a *single* action, the fixed order is **copy → update → remove**.

## Targets

`target` is an RFC 9535 JSONPath expression evaluated against the target document. Its great advantage over JSON Pointer is that one expression can match **many** nodes.

```yaml
# Everything
- target: '$'
# One operation
- target: $.paths['/pets'].get
# Every GET
- target: $.paths.*.get
# Filter on an extension
- target: $.paths.*[?(@.x-internal == true)]
# A named parameter across all operations
- target: $.paths[*].get.parameters[?(@.name == 'debug')]
# Every schema property lacking a description
- target: $.components.schemas.*.properties.*
```

A `target` matching nothing is not an error — the action is simply a no-op. That is a real footgun: a typo'd JSONPath silently does nothing. Verify that overlays actually changed what you expected, either by diffing the output or by using a tool that reports match counts.

## update

`update` is **recursively merged** into each matched node: same-named properties are replaced, new properties added.

```yaml
- target: $.paths['/pets'].get
  update:
    summary: List pets
    description: Returns a paginated list of pets visible to the caller.
    x-codeSamples:
      - lang: Python
        source: |
          client.pets.list(limit=20)
```

Mirroring the document's shape in one action is more efficient than many small ones when you're changing a lot:

```yaml
- target: '$'
  update:
    info:
      x-overlay-applied: public-variant
    paths:
      /pets:
        get:
          summary: Retrieve a list of pets
          x-rate-limit: 100
```

**Arrays**: merging replaces the whole array. Primitive-valued array items cannot be replaced or removed individually — you replace the entire array. To modify one element, target it with a filter expression and act on it as a node.

The properties in `update` must be *compatible* with the target object — an overlay can produce an invalid OpenAPI document, so validate the result, not just the overlay.

## remove

```yaml
- target: $.paths['/admin']
  remove: true
- target: $.paths.*[?(@.x-customer-facing == false)]
  remove: true
- target: $.paths['/products'].post.responses['429']
  remove: true
```

Removing a path item removes every operation under it. Removing a schema that something still `$ref`s leaves a dangling reference — run a validator (or `scripts/oas_lint.py`) over the *result*, not just the source.

## copy [1.1]

`copy` sources values from elsewhere **in the document being transformed** rather than from the overlay, then merges them into the target like `update` does. The copy source is a JSONPath that must select **exactly one** node.

```yaml
# Copy all operations from /items onto /some-items
- target: $.paths['/some-items']
  copy: $.paths['/items']
```

Combined with `update` and `remove`, this gives you move and rename:

```yaml
actions:
  - target: $.paths          # 1. ensure the destination exists
    update:
      /new-items: {}
  - target: $.paths['/new-items']   # 2. copy the source onto it
    copy: $.paths['/items']
  - target: $.paths['/items']       # 3. delete the original
    remove: true
```

This was the main gap in 1.0 — restructuring a document previously meant regenerating it or editing by hand.

## Traits pattern

Annotate the source document with an extension, then let overlays target it. Control over *where* changes land moves into the spec itself, which is often the right place for it:

```yaml
# openapi.yaml
paths:
  /items:
    get:
      x-traits: [paged]
```

```yaml
# overlay
- target: $.paths[*].get[?contains(@.x-traits, 'paged')]
  update:
    parameters:
      - { name: limit,  in: query, schema: { type: integer } }
      - { name: cursor, in: query, schema: { type: string } }
```

Useful for applying cross-cutting concerns — pagination parameters, rate-limit headers, standard error responses — consistently without repeating them per operation.

## Multi-audience example

One canonical spec, one overlay per audience, applied in CI:

```yaml
overlay: 1.1.0
info:
  title: Products API — Partner Audience
  version: 1.0.0
extends: https://example.com/openapi/products.yaml
actions:
  - target: $.paths['/products/{id}/cancel']
    description: Experimental; hide from partners for now
    remove: true
  - target: $.paths['/products'].post.responses['429']
    description: Trim the internal rate-limit detail
    remove: true
  - target: $.info
    update:
      title: Products API (Partner)
```

```
openapi.yaml ──┬── + public.overlay.yaml   → dist/public.yaml
               ├── + partner.overlay.yaml  → dist/partner.yaml
               └── (unmodified)            → dist/internal.yaml
```

## Applying overlays

```bash
npx @redocly/cli bundle openapi.yaml --lint-config=off  # Redocly supports overlays in config
npx openapi-format openapi.yaml --overlayFile overlay.yaml -o out.yaml
```

Also implemented by Speakeasy, Bump.sh, libopenapi (Go, v0.31+, targeting Overlay 1.1) and others. Support for `copy` is newer than support for `update`/`remove` — check the tool version if a copy action appears to do nothing.

There is no widely used pure-Python overlay engine; the practical Python approach is either to call one of the above from CI, or to load the document with PyYAML, apply changes with a JSONPath library (`jsonpath-ng` implements RFC 9535-style queries), and write it back. If you roll your own, honour the ordering semantics — actions in order, and copy→update→remove within an action.

## Practical notes

- **Keep overlays small and named for intent.** `add-examples.overlay.yaml` beats one 400-line `fixes.overlay.yaml`.
- **Validate the output, always.** An overlay can produce a document that isn't valid OpenAPI, and nothing about the overlay itself will tell you.
- **Watch for silent no-ops.** The most common overlay bug is a JSONPath that matches nothing.
- **Version overlays alongside the spec.** An overlay targeting `$.paths['/pets']` becomes a silent no-op the day someone renames that path.
- **Prefer fixing the source** when you own it. Overlays are for the cases where you can't or shouldn't — generated documents, vendored specs, audience variants.
