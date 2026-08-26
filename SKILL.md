---
name: py-xcore
description: >-
  Python client to the SDMX xcore API. Use when calling the xcore SDMX service at
  idpms-qa.worldbank.org, or writing code against this package.
---

# py-xcore

Python client to the SDMX xcore API.

## Status

**The client is not written yet.** `py_xcore` currently exports only the
placeholder functions the project template shipped with (`greet`,
`summarise_lengths`, `parse_names`); they are scaffolding, they have nothing to do
with SDMX, and nothing should be built against them.

What exists today is the **documentation of the upstream API**, in `docs/api/`.
That is the useful part of this repository, and it is what the client will be
written against.

## The upstream API

`docs/api/` is an as-built description of the SDMX service at
`https://idpms-qa.worldbank.org/disseminate/sdmx`, reconstructed by probing
because the service ships no documentation of its own.

| File | What it is |
|---|---|
| `docs/api/openapi.yaml` | OpenAPI 3.1 description of what the service actually does |
| `docs/api/DEVIATIONS.md` | Numbered deviations from SDMX 3.0, with evidence and severity |
| `docs/api/examples/` | Response payloads captured verbatim from the live service |
| `docs/api/schemas/` | Vendored normative SDMX-JSON 2.0.0 schemas — the baseline |

**Read `DEVIATIONS.md` before writing any code against this service.** It is a
partial SDMX 3.0 implementation with six behaviours that return wrong data with a
`200` and no warning — `attributes` and `measures` fail open to discarding data, a
typo'd dimension in `c[…]` silently broadens the query to everything, `offset`
without `limit` returns nothing, and observation-key indices shift between
queries. Correct SDMX knowledge is not enough to avoid them.

The baseline for "deviation" is SDMX-REST **v2.0.0** and SDMX-JSON **2.0.0** — not
the 3.1 material in `docs/sdmx-json/`, which reports 3–9 spurious errors per
payload. See `docs/api/schemas/PROVENANCE.md`.

## Conventions worth knowing

- The package ships `py.typed`, so type checkers use its annotations directly.
- `py_xcore.__version__` reports the installed version.
- Errors are raised as specific built-in exceptions (`ValueError`, `TypeError`),
  never bare `Exception`.
