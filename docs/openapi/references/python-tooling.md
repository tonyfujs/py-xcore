# Python Tooling for OpenAPI

Ecosystem versions and feature support move fast — especially OAS 3.2 support, which is still filling in across tools. Treat everything here as "the right tool to reach for", and verify current version support before promising a user that a specific feature works. Say so explicitly rather than asserting.

## Contents

- [Picking a tool](#picking-a-tool)
- [Generating a spec from code](#generating-a-spec-from-code)
- [FastAPI in depth](#fastapi-in-depth)
- [Other Python frameworks](#other-python-frameworks)
- [Validating and parsing](#validating-and-parsing)
- [Linting](#linting)
- [Generating code from a spec](#generating-code-from-a-spec)
- [Runtime request/response validation](#runtime-requestresponse-validation)
- [Contract and property testing](#contract-and-property-testing)
- [Mocking](#mocking)
- [Diffing for breaking changes](#diffing-for-breaking-changes)
- [Docs rendering](#docs-rendering)
- [A CI pipeline](#a-ci-pipeline)

---

## Picking a tool

| Task | Reach for |
|---|---|
| Spec from Python code | FastAPI (built in), Litestar, drf-spectacular (Django REST), APIFlask, flask-smorest |
| Validate a document | `openapi-spec-validator` |
| Parse / resolve `$ref`s | `prance`, `jsonref`, `openapi-core` |
| Lint against house rules | Spectral or vacuum (both non-Python; run via CLI/Docker) |
| Generate a typed client | `openapi-python-client` (3.0/3.1, modern, httpx+attrs), `openapi-generator` (JVM, every language) |
| Generate Pydantic models only | `datamodel-code-generator` |
| Server stubs | `openapi-generator` (`python-fastapi`), or Connexion (spec-first at runtime) |
| Request/response validation at runtime | `openapi-core`, Connexion |
| Property-based contract testing | Schemathesis |
| Mock server | Prism (Node), Schemathesis, `openapi-mock` |
| Breaking-change diff | `oasdiff` (Go) |
| Docs | Swagger UI, Redoc, Scalar, Elements |

Note how many of the best tools in this space are not Python. That's fine — they're CLI tools or Docker images and slot into a Python project's CI without friction. Don't contort a Python-only solution when `npx @redocly/cli` or a Go binary does the job better.

## Generating a spec from code

The recurring problem with code-first: the generated document is *accurate* and *useless*. It has no summaries, no examples, no error responses, `InlineResponse200` schema names, and internal model names leaking into the public contract. Fixing that is mostly a matter of a few habits, not a different tool.

## FastAPI in depth

FastAPI emits **OpenAPI 3.1** by default (since 0.99.0, on Pydantic v2). Its output is the starting point, not the deliverable.

```python
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

app = FastAPI(
    title="Pet Store",
    version="1.4.0",
    summary="Manage pets",                       # OAS 3.1 info.summary
    description="Longer **CommonMark** description.",
    servers=[{"url": "https://api.example.com/v1", "description": "Production"}],
    openapi_tags=[
        {"name": "pets", "description": "Pet lifecycle operations"},
    ],
)


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None


class Pet(BaseModel):
    model_config = {
        "json_schema_extra": {
            "examples": [{"id": "3f2a...", "name": "Rex", "tag": "dog"}]
        }
    }
    id: str = Field(description="Server-assigned identifier")
    name: str = Field(min_length=1, description="Display name")
    tag: str | None = Field(default=None, description="Free-form category")


@app.get(
    "/pets/{pet_id}",
    response_model=Pet,
    operation_id="getPet",                       # else FastAPI invents a long one
    summary="Fetch a pet by ID",
    description="Returns a single pet. 404 if it does not exist.",
    tags=["pets"],
    responses={
        404: {"model": Problem, "description": "Pet not found"},
        default := "default": {"model": Problem, "description": "Unexpected error"},
    },
)
async def get_pet(pet_id: str) -> Pet:
    ...
```

The habits that matter:

- **Set `operation_id` explicitly.** FastAPI's default is derived from the function name and path and produces client methods like `get_pet_pets__pet_id__get`. Either set it per-route or normalize globally:

```python
def use_route_names_as_operation_ids(app: FastAPI) -> None:
    for route in app.routes:
        if getattr(route, "operation_id", None) is None and hasattr(route, "name"):
            route.operation_id = route.name
```

- **Declare error responses** with `responses={...}`. FastAPI only knows about the 200 and its own 422.
- **Add examples** via Pydantic `json_schema_extra` (v2) — Pydantic v1's `schema_extra` and `Config` class are gone.
- **Name your models.** Anonymous or generic-parameterized models produce ugly component names that end up in every generated client.
- **`response_model_exclude_none`** and friends change what a response actually contains; make sure the schema reflects it.

Post-processing the document is legitimate and often the fastest route to a clean spec:

```python
from fastapi.openapi.utils import get_openapi

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    schema["info"]["x-logo"] = {"url": "https://example.com/logo.png"}
    schema.setdefault("security", [{"bearerAuth": []}])
    app.openapi_schema = schema
    return schema

app.openapi = custom_openapi
```

Dump it in CI so the document is a reviewable artifact, not a runtime surprise:

```python
import json, pathlib
pathlib.Path("openapi.json").write_text(json.dumps(app.openapi(), indent=2))
```

Then diff that file against the committed one and fail the build on unexpected drift.

**Pinning the version**: FastAPI's `openapi_version` parameter changes the version *string* but does not down-convert 3.1 constructs to 3.0. If a consumer's toolchain needs genuine 3.0, convert the output properly rather than relabelling it.

## Other Python frameworks

- **Litestar** — OpenAPI 3.1 built in, more configurable than FastAPI out of the box, first-class `Response` and error modelling.
- **drf-spectacular** — the maintained choice for Django REST Framework (`drf-yasg` is Swagger 2.0-era). Heavy use of `@extend_schema` is normal and expected.
- **APIFlask** / **flask-smorest** — Flask plus marshmallow or Pydantic; both emit OAS 3.
- **Connexion** — the spec-first option: you write the OpenAPI document, Connexion routes and validates against it and calls your handlers. The right choice when the contract genuinely leads.

## Validating and parsing

```bash
pip install openapi-spec-validator
openapi-spec-validator openapi.yaml
```

```python
from openapi_spec_validator import validate
from openapi_spec_validator.readers import read_from_filename

spec, base_uri = read_from_filename("openapi.yaml")
validate(spec)                      # raises OpenAPIValidationError
```

Resolving references before analysis:

```python
from prance import ResolvingParser
parser = ResolvingParser("openapi.yaml")
spec = parser.specification         # fully dereferenced dict
```

`prance` resolves external and relative refs, which is what you want before feeding a multi-file description to a tool that only understands single documents. Be aware that dereferencing expands recursive schemas — use `jsonref` with lazy proxies, or keep refs intact, if you have cycles.

## Linting

Spectral and vacuum are the standards, and neither is Python:

```bash
npx @stoplight/spectral-cli lint openapi.yaml --ruleset .spectral.yaml
npx @redocly/cli lint openapi.yaml
vacuum lint -d openapi.yaml
```

Rulesets and the reasoning behind them are in `design-and-governance.md`. This skill's `scripts/oas_lint.py` covers the semantic checks (dangling refs, unused components, path/parameter mismatches, version-inappropriate keywords) with no Node dependency — useful as a fast pre-check or in an environment without a JS toolchain, not as a replacement.

## Generating code from a spec

**Typed Python client:**
```bash
pip install openapi-python-client
openapi-python-client generate --path openapi.yaml
```
Produces httpx + attrs, one module per endpoint, fully typed. Config via `--config config.yaml` for class name overrides and post-processing hooks. Historically 3.0-focused with 3.1 support added over time — check its current version against your document's version.

**Models only:**
```bash
pip install datamodel-code-generator
datamodel-codegen --input openapi.yaml --input-file-type openapi \
  --output models.py --output-model-type pydantic_v2.BaseModel
```
The right tool when you want types but will write the HTTP layer yourself. Also reads JSON Schema and JSON samples.

**Anything else:**
```bash
docker run --rm -v "$PWD:/local" openapitools/openapi-generator-cli generate \
  -i /local/openapi.yaml -g python -o /local/client
docker run --rm -v "$PWD:/local" openapitools/openapi-generator-cli generate \
  -i /local/openapi.yaml -g python-fastapi -o /local/server
```
Broadest language coverage; JVM-based; historically slower to adopt 3.1+.

Codegen quality is a function of spec quality. Good `operationId`s, named schemas, and tagged unions with discriminators produce good clients. `oneOf` without a discriminator and inline anonymous schemas produce clients nobody wants to use — which is a reason to fix the spec, not the generator.

## Runtime request/response validation

```python
from openapi_core import OpenAPI

openapi = OpenAPI.from_file_path("openapi.yaml")
openapi.validate_request(request)
openapi.validate_response(request, response)
```

`openapi-core` has integrations for Flask, Django, Starlette/FastAPI, aiohttp and Falcon. Useful as a belt-and-braces layer in staging, or permanently in a gateway. In production it costs latency — measure before leaving it on.

Connexion inverts this: the spec drives routing and validation by construction, so drift is impossible rather than merely detected.

## Contract and property testing

Schemathesis generates test cases from the spec and checks that the server's real responses conform:

```bash
pip install schemathesis
schemathesis run openapi.yaml --url https://api.example.com
```

In pytest, against an ASGI app with no network:

```python
import schemathesis
from myapp import app

schema = schemathesis.openapi.from_asgi("/openapi.json", app)

@schema.parametrize()
def test_api(case):
    case.call_and_validate()
```

This finds the class of bug documentation review never does: undocumented 500s, responses that violate their own schema, and constraints the server doesn't enforce. It's the highest-value item on this page for anyone with an existing API and a spec they're not sure about.

## Mocking

```bash
npx @stoplight/prism mock openapi.yaml          # serves examples/generated data
npx @stoplight/prism proxy openapi.yaml https://api.example.com   # proxy + validate
```

`prism proxy` is underrated: it forwards real traffic and reports every place the live API diverges from the document.

## Diffing for breaking changes

```bash
oasdiff breaking old.yaml new.yaml
oasdiff changelog old.yaml new.yaml
oasdiff diff old.yaml new.yaml --format html
```

`oasdiff breaking` returns a non-zero exit code when it finds breaking changes, which makes it a one-line CI gate. It is far more reliable than reviewing a YAML diff by eye, where a moved `required` entry is invisible.

## Docs rendering

- **Swagger UI** — interactive "try it out"; FastAPI serves it at `/docs`.
- **Redoc** — three-panel reference; FastAPI serves it at `/redoc`.
- **Scalar** — modern, good defaults, built-in client.
- **Redocly / Stoplight Elements / Bump.sh** — hosted portals with versioning and changelogs.

Renderer support for OAS 3.2 features (tag `parent`/`kind`, `itemSchema`, `additionalOperations`) is uneven. If a user's docs look wrong after a 3.2 upgrade, that's the first thing to check — the document may be perfectly valid.

## A CI pipeline

```yaml
- run: python -c "import json,pathlib; from myapp import app; \
       pathlib.Path('openapi.json').write_text(json.dumps(app.openapi(), indent=2))"
- run: git diff --exit-code openapi.json          # fail on undeclared drift
- run: openapi-spec-validator openapi.json
- run: python scripts/oas_lint.py openapi.json --min-severity error
- run: npx @stoplight/spectral-cli lint openapi.json --ruleset .spectral.yaml
- run: oasdiff breaking published/openapi.json openapi.json
- run: schemathesis run openapi.json --url http://localhost:8000
```

The `git diff --exit-code` step is the one people skip and then regret: it turns "the spec silently changed when someone refactored a model" into a failed build with a visible diff.
