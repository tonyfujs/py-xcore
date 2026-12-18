# CLAUDE.md — Py xcore

## What This Project Is

`py-xcore` — Python client to the SDMX xcore API

Import name: `py_xcore`. Everything public is re-exported from the
top-level package and listed in `src/py_xcore/__init__.py`'s `__all__`.

<!-- These imports pull the conventions into context. Do not remove them: without
     them the rules files are documentation nobody reads. -->
@.claude/rules/python-conventions.md
@.claude/rules/testing-conventions.md
@.claude/rules/commit-conventions.md

## Python Environment

- Python 3.11 to 3.14, which is what CI tests. `requires-python` stops below
  3.15 because the runtime dependencies cannot be installed there yet (P-21 in
  `docs/upstream/pysdmx-issues.md`); `make python-next` says when that changes.
  Do not widen the range without that evidence. The `docs` group alone needs
  3.11.5 or newer — `pyproject.toml` says why.
- Package manager: **uv** — `uv sync --all-groups` installs everything
- Dependency groups (PEP 735): `dev`, `docs`, `release`, `security`, `spec`
  — `spec` carries the OpenAPI/SDMX tooling that `docs/api/` and
  `tests/test_openapi_contract.py` need. `make typecheck`, `test`, `cov`,
  `openapi` and `contract` all pass `--group spec`; omitting it makes test
  collection fail on a clean machine.

Always run project commands through `uv run` so they use the locked environment,
never a system Python — and as `uv run python -m <module>` wherever the tool
provides a module entry point, rather than by its console-script name. The docs
tools are the exception: `great-docs` and `quarto` have no module form, so the
`Makefile` calls them as scripts on purpose. `uv` itself must be on `PATH`;
there is no path override. See `CONTRIBUTING.md` for why.

## Key Commands

Defined once in the `Makefile` — prefer these over retyping the underlying
commands, and update the `Makefile` rather than inventing new invocations.

- `make check` — lint + typecheck + OpenAPI validation + tests with the coverage
  gate (what CI runs)
- `make lint` / `make fmt` — ruff check + format check / auto-fix both
- `make typecheck` — mypy in strict mode
- `make test` — unit tests, no coverage gate (so `-k` works)
- `make cov` — unit tests with coverage, gate enforced
- `make openapi` — validate `docs/api/openapi.yaml` (offline; part of `check`)
- `make contract` — replay every documented request against the live QA service
  (needs network; deliberately **not** part of `check`; never runs `writes` tests)
- `make contract-write` — replay the write contract against QA, inside the
  sandbox agency only (needs your API key in `XCORE_TOKEN`; not part of `check`)
- `make api-probe` — run every probe in `docs/api/probes.yaml` against QA through
  curl and write the developer issue report to `docs/testing/reports/` (needs
  network; not part of `check`)
- `make api-probe-writes` — the same, plus every write and authenticated probe,
  inside the sandbox agency only (needs `XCORE_TOKEN` in your shell; results get
  a `-writes` suffix)
- `make api-probe-cleanup` — delete anything write probes left under the
  sandbox agency (needs `XCORE_TOKEN`)
- `make insomnia` / `make postman` — regenerate the request collections in
  `docs/api/insomnia/` and `docs/api/postman/` from `probes.yaml`; `make insomnia`
  also builds the basic-workflows collection, as Insomnia v5 YAML, from
  `docs/api/workflows.yaml` (then
  `make api-manifest`)
- `make docs` / `make docs-preview` — build / live-preview the *client* docs site
- `make api-site` / `make api-site-preview` — build / preview the *API* site
  published to Posit Connect from `docs/api/`
- `make api-manifest` — regenerate `docs/api/manifest.json`; **required after
  any change under `docs/api/`**, because Connect redeploys only when that
  file changes
- `make api-manifest-files` — refresh only the manifest's file map, keeping
  rsconnect's metadata; use it on Windows, where rsconnect records the wrong
  environment, and after adding files under `docs/api/`
- `make api-sri` / `make api-sri-check` — write / verify the pinned Swagger UI
  subresource-integrity digests (both need network)
- `make audit` — pip-audit over the locked dependencies
- `make constraints` — write `constraints.txt`, the locked runtime dependencies
  in the form `pip install -c` reads; `release.yml` attaches it to every release
- `make constraints-check` — prove that the wheel installed with that file gets
  the locked versions (needs network; not part of `check`; CI's build job runs it)
- `make drift` — unit tests against the newest release of every runtime
  dependency `pyproject.toml` allows, instead of the locked ones, with a warning
  when `uv.lock` is behind pysdmx (needs network; not part of `check`;
  `upstream-drift.yml` runs it weekly)
- `make release-dry` — show what the next release would be, changing nothing
- `make python-next` — ask whether the CPython release `requires-python` stops
  below can be installed on yet; fails when the bound can move (needs network;
  not part of `check`; `upstream-drift.yml` runs it weekly)

Single test: `uv run python -m pytest -k test_name -v`

## Claude Code Commands

- `/test` — run the test suite (accepts pytest flags)
- `/lint` — ruff lint and format checks
- `/typecheck` — mypy strict, and help fixing what it finds
- `/review-pr` — review the current branch's changes against the PR base branch
- `/add-tests` — generate tests for new or changed functions
- `/commit` — stage and write a Conventional Commit
- `/docs` — build the docs and report what broke
- `/release` — walk the release runbook, dry run first

## Repository Layout

```
src/py_xcore/
├── __init__.py       — public API re-exports, __all__, __version__
├── client.py         — SdmxClient (generic) and XcoreClient (xcore profile):
│                       reads, structure writes, the API key
├── submission.py     — SubmissionReceipt, what a structure write returns
├── errors.py         — PyXcoreError, the base of QueryError (and its
│                       UnknownCodeError) and of the ServiceError hierarchy
│                       (each also subclasses pysdmx's errors)
├── _transport.py     — httpx session, retry on reads, one-shot writes,
│                       query encoding, status mapping, ApiKeyAuth
├── _queries.py       — argument checks, pysdmx query objects, write paths
├── _decode.py        — bytes → StructureMessage / Schema / PandasDataset /
│                       AvailabilityConstraint
├── _encode.py        — pysdmx artefacts → an SDMX-JSON structure submission
└── py.typed          — PEP 561 marker; this package ships its types

There is no dataset write: xcore is not yet configured to load data through its
API, so dataset create/update/delete helpers come later. Live structure writes
run only under `make contract-write`, inside the sandbox agency, through the
guard in `tests/fixtures/fxtr_live_writes.py`.

tests/
├── conftest.py           — shared fixtures (NOT pytest_plugins — see the rules)
├── fixtures/fxtr_*.py    — reusable test data, imported by conftest
└── test_*.py             — one file per source module

.github/workflows/  — ci, release, docs, security, upstream-drift, pr-review

docs/api/           — as-built description of the upstream xcore SDMX API,
                      and the Posit Connect site that publishes it
├── openapi.yaml    — OpenAPI 3.1, what the service actually does
├── DEVIATIONS.md   — 65 numbered deviations from SDMX 3.0, with evidence
├── examples/       — response payloads captured verbatim from the QA service
├── schemas/        — vendored normative SDMX-JSON 2.0.0 schemas (the baseline)
├── probes.yaml     — every deviation probe; source of the deviation collections
├── workflows.yaml  — five basic workflows; source of the workflows collection
├── index.qmd       — Swagger UI console; deviations.qmd renders the register
├── _profile.py     — per-environment profiling (server, title, banner, links)
├── _render.py      — page construction; every decision the .qmd files make
├── _sri.py         — fetch/verify the pinned Swagger UI integrity digests
└── manifest.json   — Connect deployment. REGENERATE IT AFTER ANY CHANGE HERE

docs/upstream/      — pysdmx issue register, workaround register, marker convention

docs/testing/       — test plans: the upstream API (conformance + drift lanes)
                      and the client (levels, known defects, roadmap);
                      reports/ holds the dated issue reports `make api-probe` writes

scripts/            — developer CLIs: the probe runner (run_api_probes.py), the
                      Insomnia/Postman builders, and their shared modules
                      (_probe_*.py, _collection_tree.py, _insomnia_export.py,
                      _workflow_manifest.py); report_pysdmx_drift.py, which
                      `make drift` runs to say when uv.lock is behind pysdmx;
                      report_python_cap.py, which `make python-next` runs to say
                      when the `requires-python` bound can move
docs/roadmap.md     — proposal: from client to analyst-level workflows, gap by gap

docs/openapi/, docs/sdmx-api/, docs/sdmx-json/
                    — vendored third-party agent skills; excluded from ruff

great-docs.yml    — docs site config; reference.sections lists the public API
index.qmd         — docs landing page
user_guide/*.qmd  — narrative documentation; 04-public-interface.qmd is the
                    list of what users may rely on
SKILL.md          — API summary published for AI agents consuming this package
```

## The Upstream API

`py_xcore` wraps the SDMX service at
`https://idpms-qa.worldbank.org/disseminate/sdmx`, a deployment of the **sxs**
server. That unprefixed URL is sxs's **v3 API** (SDMX 3.0);
`/disseminate/v3/sdmx` is the same API named explicitly, and
`/disseminate/v2/sdmx` is the SDMX 2.1 API. **Use v3 everywhere — never the v2
API, its paths or its formats.** The numbering is a trap: the vendor's "v3" is
SDMX-REST **v2.x**, so "v2.0.0" in this repository means the standard.

The vendor documents sxs at `https://sxs.dbmx.io/guide/` and publishes its
source at `https://gitlab.com/dbmx/sxs` — for its current release, which QA
does not match everywhere, so treat a vendor statement as a lead to probe, not
as an observation. Nothing describes how this deployment actually behaves.
`docs/api/` is that description, reconstructed by probing — and
it is published as a browsable site on Posit Connect, deployed straight from that
directory. See `docs/api/README.md` for how that works; the one rule you cannot
skip is that `manifest.json` must be regenerated in the same commit as any change
there, or the published site silently serves the previous revision.

**Read `docs/api/DEVIATIONS.md` before writing client code against it.** The
service is a partial SDMX 3.0 implementation with seven behaviours that return
wrong data with a `200` and no warning — notably a query spanning several
dataflows truncating every data set to the first dataflow's size,
`attributes`/`measures` failing open to discarding data, a typo'd `c[...]`
dimension silently broadening the query to everything, and `offset` without
`limit` returning nothing. Correct SDMX knowledge is not enough to avoid them.

The baseline for "deviation" is SDMX-REST **v2.0.0** and SDMX-JSON **2.0.0**, not
the 3.1 material bundled in `docs/sdmx-json/` — validating against 3.1 reports
3–9 spurious errors per payload. See `docs/api/schemas/PROVENANCE.md`.

## Understanding Dependencies

When you need to know how a dependency actually behaves, read its installed
source rather than guessing. Locate it with:

```bash
uv run python -c "import somepackage; print(somepackage.__file__)"
```

This is almost always faster and more reliable than inferring an API from its
name, and it is the difference between correct code and plausible code.

## Design Principles

- **Don't reimplement a dependency.** If an upstream library already does it,
  call it.
- **Type everything.** mypy runs `--strict` over `src/` and `tests/` (test
  bodies are exempt from the annotation requirements). The package ships
  `py.typed`, so annotations are part of the public contract — a wrong annotation
  is a bug in downstream users' type checking. Static checking is not input
  validation: untrusted values crossing the public API are narrowed at runtime —
  see `keep_structure_arrays` and `repair_availability` in `py_xcore/_decode.py`.
- **Pythonic API.** Names and signatures should read naturally to someone who has
  never seen this package's internals.
- **Google docstrings** on every public function, enforced by ruff's `D` rules.
  Accuracy of `Args`/`Returns`/`Raises` is on you, not the linter.
- **Specific exceptions.** `ValueError`/`TypeError`, never bare `Exception`.
- **Return new objects** instead of mutating arguments.

## CI/CD

- **`ci.yml`** — ruff lint + format, mypy strict, pytest across every supported
  Python, then a build that checks metadata and verifies the wheel is importable.
- **`release.yml`** — on push to `main`, python-semantic-release computes the
  version from commit messages, tags, and creates the GitHub Release; a separate
  job builds with `uv build`.
  **Never hand-edit the version in `pyproject.toml`** — it is generated. See
  `RELEASING.md`.
- **`docs.yml`** — builds the great-docs/Quarto site and deploys it to GitHub Pages from `main`.
- **`security.yml`** — pip-audit over the lockfile, plus zizmor on the workflows.
- **`upstream-drift.yml`** — weekly, the unit tests against the newest release
  of every runtime dependency rather than the locked ones. A failure means a
  dependency changed, most often pysdmx; a warning means `uv.lock` is behind,
  which Dependabot does not report for pysdmx. An upper bound goes into
  `pyproject.toml` only on the evidence of a red run here.

Actions are pinned to full commit SHAs. If you add a workflow step, pin it the
same way and add the `# vX.Y.Z` comment.

## What NOT to Do

- Do not hand-edit the version in `pyproject.toml` or write `CHANGELOG.md` by
  hand — both are generated from commit messages.
- Do not commit with a non-Conventional message; the `commit-msg` hook will
  reject it, and the release pipeline depends on it.
- Do not add `# type: ignore` or `# noqa` to silence a real problem. Fix it, or
  explain the exemption in a comment.
- Do not skip tests for new public functions.
- Do not change anything `user_guide/04-public-interface.qmd` lists without
  updating that page and `tests/test_public_interface.py`, and without marking
  the commit as breaking when code using the old interface can break.
- Do not add a workaround for a service or pysdmx defect without a register
  entry (`docs/api/DEVIATIONS.md` or `docs/upstream/pysdmx-issues.md`) and a
  `# WORKAROUND(<id>)` marker; `tests/test_workarounds.py` enforces both.
- Do not add `--cov` to pytest's `addopts`; it would make focused `-k` runs trip
  the coverage gate. Use `make cov`.
- Do not change anything under `docs/api/` without running `make api-manifest` in
  the same commit. Posit Connect triggers a redeploy on `manifest.json` alone, so
  skipping it publishes nothing and reports nothing. CI fails the PR.
- Do not add the Swagger UI `integrity` attributes by hand, or drop them to make a
  render succeed. Run `make api-sri`; the page fails closed on purpose.
- Do not replace the local hooks in `.pre-commit-config.yaml` with remote `repo:`
  entries, and do not call a tool by its console-script name where a module entry
  point exists. Both reintroduce pip-generated `.exe` launchers, which managed
  Windows fleets block outright. `great-docs` and `quarto` have no module form
  and are the documented exceptions — leave the docs targets alone.
