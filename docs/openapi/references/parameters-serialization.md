# Parameters and Serialization

How values actually reach the wire. This is the area where confident guesses are most often wrong, because the `style`/`explode` matrix is not intuitive and the defaults differ by location.

## Parameter Object

**Common fields**: `name` (req), `in` (req), `description`, `required`, `deprecated`, `allowEmptyValue` **[dep]**, `example`, `examples`.

A Parameter Object must have **either `schema` or `content`, never both.**

**With `schema`**: `style`, `explode`, `allowReserved`, `schema`.
**With `content`**: `content` — a map that must contain **exactly one** media type.

Uniqueness is by (`name`, `in`). `in: path` requires `required: true`.

Parameters named `Accept`, `Content-Type` or `Authorization` with `in: header` are **ignored** — those are described by `content` maps and `securitySchemes` respectively. Writing them is a common and harmless-looking error that produces documentation nobody can rely on.

## Locations

| `in` | Meaning |
|---|---|
| `path` | Part of the URL path; must correspond to a `{template}` expression. `required: true`. |
| `query` | A single query parameter. |
| `querystring` | **[3.2]** The *entire* query string as one value. Must use `content`. At most one per operation, and must not coexist with any `in: query` parameter in the same operation or its path item. |
| `header` | A request header. |
| `cookie` | A cookie value. |

## The style/explode matrix

Defaults: `query` → `form`, `path` → `simple`, `header` → `simple`, `cookie` → `form` (legacy; **[3.2]** prefer `style: cookie`). `explode` defaults to `true` when style is `form` or `cookie`, `false` otherwise.

Given `color` = `"blue"` / `["blue","black","brown"]` / `{"R":100,"G":200,"B":150}`:

| style | explode | string | array | object |
|---|---|---|---|---|
| `matrix` (path) | false | `;color=blue` | `;color=blue,black,brown` | `;color=R,100,G,200,B,150` |
| `matrix` | true | `;color=blue` | `;color=blue;color=black;color=brown` | `;R=100;G=200;B=150` |
| `label` (path) | false | `.blue` | `.blue,black,brown` | `.R,100,G,200,B,150` |
| `label` | true | `.blue` | `.blue.black.brown` | `.R=100.G=200.B=150` |
| `simple` (path, header) | false | `blue` | `blue,black,brown` | `R,100,G,200,B,150` |
| `simple` | true | `blue` | `blue,black,brown` | `R=100,G=200,B=150` |
| `form` (query, cookie) | false | `color=blue` | `color=blue,black,brown` | `color=R,100,G,200,B,150` |
| `form` | true | `color=blue` | `color=blue&color=black&color=brown` | `R=100&G=200&B=150` |
| `spaceDelimited` (query) | false | n/a | `color=blue%20black%20brown` | `color=R%20100%20G%20200%20B%20150` |
| `pipeDelimited` (query) | false | n/a | `color=blue%7Cblack%7Cbrown` | `color=R%7C100%7CG%7C200%7CB%7C150` |
| `deepObject` (query) | n/a | n/a | n/a | `color%5BR%5D=100&color%5BG%5D=200&color%5BB%5D=150` |
| `cookie` **[3.2]** | false | `color=blue` | `color=blue,black,brown` | `color=R,100,G,200,B,150` |
| `cookie` **[3.2]** | true | `color=blue` | `color=blue; color=black; color=brown` | `R=100; G=200; B=150` |

Combinations absent from the table are not permitted. `spaceDelimited`/`pipeDelimited` with `explode: true` and `deepObject` for arrays are undefined.

Two things worth internalizing:

- **`form` + `explode: true` on an object drops the parameter name entirely** (`R=100&G=200&B=150`). That is almost never what someone means by "an object query parameter". If you want `color[R]=100`, that is `deepObject`.
- **The everyday case is repeated query params**: `?tag=a&tag=b` is `style: form, explode: true` on an array — which is the default, so you can omit both fields.

```yaml
- name: tag
  in: query
  schema: { type: array, items: { type: string } }
  # style: form, explode: true are the defaults → ?tag=a&tag=b
```

## schema vs content

`schema` + `style` covers primitives, flat arrays, and shallow objects. Use `content` when the value is a serialized document — JSON in a query parameter, a JSONPath expression, anything with its own media type:

```yaml
- name: filter
  in: query
  content:
    application/json:
      schema:
        type: object
        properties:
          from: { type: string, format: date }
          to:   { type: string, format: date }
```

`deepObject` only handles objects with *scalar* properties. Nested objects and arrays inside a `deepObject` are undefined behaviour — if you need them, use `content`, or **[3.2]** `in: querystring`.

## in: querystring [3.2]

For query strings that aren't key-value pairs at all, or that use a framework-specific bracket syntax OpenAPI can't express:

```yaml
parameters:
  - in: querystring
    name: selector
    content:
      application/jsonpath:
        schema: { type: string }
        example: $.a.b[1:1]
```

```yaml
parameters:
  - in: querystring
    content:
      application/x-www-form-urlencoded:
        schema:
          type: object
          properties:
            foo: { type: string }
            bar: { type: boolean }
```

The escape hatch for a non-standard format is `content` with `text/plain` and `type: string`, documenting the grammar in `description` — OpenAPI treats it as an opaque string, which is honest.

Remember: no `in: query` parameters may coexist with it in the same operation.

## Percent-encoding

- `allowReserved: true` lets RFC 3986 reserved characters through unencoded (RFC 6570 reserved expansion). Only applies where encoding happens automatically.
- **Header and cookie values are never percent-encoded** on serialization and must never be percent-decoded on parsing. If you're using an RFC 6570 library that does it automatically, undo it. Quoting and escaping conventions vary too much across headers to automate.
- For `form-urlencoded`, space may be `+` or `%20`; both parse correctly. The spec's own examples prefer `%20` for RFC 6570 form expansion and `+` otherwise.
- Reserved characters used *as delimiters* (`&`, `=` in form data, `,` between non-exploded array items) must not be encoded — encoding them destroys the structure.
- Path parameter values must not contain unescaped `/`, `?` or `#`.

## Examples for parameters [3.2]

`dataValue` and `serializedValue` exist precisely because parameter examples have two useful forms:

```yaml
- name: X-Token
  in: header
  required: true
  schema: { type: array, items: { type: integer, format: int64 } }
  style: simple
  examples:
    Tokens:
      dataValue: [12345678, 90099]
      serializedValue: "12345678,90099"
```

Rules for what goes in `serializedValue`: include delimiters produced by `style`/`explode`; include the `name=` prefix when the style produces one (`form`, `simple` + `explode: true`); include the leading `;` or `.` for `matrix`/`label`; **exclude** the leading `?`/`&` for `form` (it depends on position in the query string); exclude the header name for headers.

## Encoding Object

For `multipart/*` and `application/x-www-form-urlencoded` request bodies. Keyed by property name.

Fields: `contentType`, `headers` (multipart only), `style`, `explode`, `allowReserved`.
**[3.2]** adds `prefixEncoding` (positional, for ordered unnamed parts) and `itemEncoding` (per-item, for streaming multipart) on the Media Type Object.

```yaml
requestBody:
  content:
    multipart/form-data:
      schema:
        type: object
        properties:
          id:       { type: string, format: uuid }
          profile:  { $ref: '#/components/schemas/Profile' }
          avatar:   { contentMediaType: image/png }
      encoding:
        profile:
          contentType: application/json
        avatar:
          contentType: image/png
          headers:
            X-Checksum:
              schema: { type: string }
```

Default `contentType` per property: `application/octet-stream` for binary; `text/plain` for primitives; `application/json` for objects and arrays.

## Debugging checklist

When a request "doesn't match the spec", walk this in order:

1. Is the parameter `in` the location you think? `query` vs `querystring` vs `header` change everything.
2. Are `style` and `explode` explicit, or are you assuming a default? Write them down and check the table.
3. For an object in a query string — did you want `deepObject`, or did you get `form`+`explode` and lose the name?
4. For arrays — is the server expecting repeated params (`explode: true`) or a comma-joined value (`explode: false`)?
5. Is the parameter declared at both path-item and operation level with conflicting definitions? The operation wins.
6. Is it `Accept`/`Content-Type`/`Authorization` as a header parameter? Those are ignored.
7. Is it a path parameter without a matching `{template}` in the path, or a template with no matching parameter? Both are errors.
