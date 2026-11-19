# The dotstat ecosystem (shared by py-xcore and wb-dotstat-handbook)

This file is identical in both repositories. Change it in both, in the same
pair of PRs, or not at all.

## Terms

- **xcore**, **supercore** and **dotstat** (also written **.Stat**) name the same
  thing: the World Bank's SDMX-based data management application. It has two
  faces:
  - a **UI**, for people;
  - an **SDMX 3 REST API**, for code. The QA instance is
    `https://idpms-qa.worldbank.org/disseminate/sdmx`. It ships no documentation
    of its own, and it is only a partial SDMX 3.0 implementation.
- "dotstat" here does **not** mean an OECD .Stat Suite NSI web service. py-xcore
  cannot talk to one; it speaks the xcore API profile only.
- **D-nn** is a numbered deviation of the xcore API from SDMX-REST 2.0.0 /
  SDMX-JSON 2.0.0, registered in py-xcore's `docs/api/DEVIATIONS.md`. **P-nn** is
  a pysdmx defect, registered in py-xcore's `docs/upstream/pysdmx-issues.md`.
  Both repositories cite these ids, so an id is never renumbered or reused.
- **Sandbox agency**: `PYXCORE_TEST`, the only agency anything may write to.

## The units and how they depend on each other

| Unit | Where | What it is |
|---|---|---|
| xcore service | external | The application itself (UI + SDMX 3 REST API) |
| API spec | `tonyfujs/py-xcore`, under `docs/api/` | As-built OpenAPI 3.1 description of the xcore API, the deviation register, captured examples, probes, request collections, and the API site published to Posit Connect |
| py-xcore | `tonyfujs/py-xcore`, everything else | Python client to the xcore API (`import py_xcore`), built on pysdmx; released as git tags, not on PyPI |
| handbook | `WB-DECIS/wb-dotstat-handbook` | Quarto book of everyday .Stat workflows for statisticians and data scientists, through py-xcore and, in time, the dotstat UI; published to Posit Connect |

```
xcore service ◄── API spec       (probes it, documents what it actually does)
xcore service ◄── py-xcore       (calls it)
API spec      ◄── py-xcore       (D-nn ids in WORKAROUND markers; captured
                                  examples feed the offline test suite)
py-xcore      ◄── handbook       (pinned git tag in pyproject.toml)
xcore service ◄── handbook       (pages execute against QA at render time)
API spec      ◄── handbook       (prose cites D-nn ids)
```

Both repositories are private. py-xcore is a private git dependency of the
handbook, so anyone who renders the handbook needs read access to py-xcore and
network access to the QA service (World Bank network or VPN). Cloud sandboxes
have neither.

## The API spec is its own unit

The OpenAPI spec lives inside py-xcore today, but it will move to a repository
of its own. Treat it as a separate unit now, so that the move is a copy rather
than an untangling:

- It describes the **service**, not the client. Nothing in it may assume
  py-xcore exists. The spec's tooling (`scripts/`, the probe and collection
  builders) must not import `py_xcore`; `scripts/_probe_invariants.py` is
  independent of it on purpose.
- py-xcore's runtime code (`src/py_xcore/`) must not read anything under
  `docs/api/`.
- The couplings that do exist are known and must stay explicit: the D-nn ids
  that `# WORKAROUND(...)` markers cite and `tests/test_workarounds.py` checks,
  and the payloads in `docs/api/examples/` that the client's offline tests load.
  When the spec moves, the client will vendor or pin those, so do not add new
  ones without saying so in the PR.
- Change the spec in its own commits and PRs, typed and scoped to it (for
  example `docs(api): ...`), not mixed with client changes.

## Changes that cross repositories

- **A py-xcore release that the handbook should use**: in the handbook, bump the
  tag in `pyproject.toml` and in `_variables.yml` (`py_xcore_version`,
  `py_xcore_tag`), run `uv lock`, then re-render every page against QA.
- **A breaking change in py-xcore's public API** breaks the handbook's pages at
  the next bump. Say in the py-xcore PR which handbook chapters it affects.
- **A new or changed deviation** may make handbook prose wrong. Check the
  handbook's pitfalls appendix and any page that cites the id.
- One branch and one PR per repository. Never push to `main`, `master` or `DEV`.
  Both repositories use Conventional Commits.
