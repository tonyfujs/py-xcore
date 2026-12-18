# Single source of truth for project commands.
#
# CI, CLAUDE.md and the .claude/commands/* slash commands all call these targets,
# so each command is defined once instead of drifting across four places.
# Windows contributors without `make` can read the recipes below and run the
# `uv run ...` line directly; CONTRIBUTING.md lists the equivalents.
#
# `uv` must be on PATH — see CONTRIBUTING.md. Every tool that lives in the
# project environment is invoked as `python -m`, so no pip-generated `.exe`
# launcher is ever executed; .pre-commit-config.yaml explains why that matters.
# The exceptions are the docs tools: neither `great-docs` nor `quarto` ships a
# module entry point, so those two keep their console scripts.

.DEFAULT_GOAL := help
.PHONY: help install lint fmt typecheck test cov openapi contract contract-write \
        docs docs-preview api-site api-site-preview api-manifest api-manifest-check \
        api-manifest-files api-sri api-sri-check api-docs insomnia postman api-probe \
        api-probe-writes api-probe-cleanup latency-render latency-manifest \
        latency-manifest-check \
        audit constraints constraints-check drift release-dry check

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install all dependency groups and the pre-commit hooks
	uv sync --all-groups
	uv run python -m pre_commit install --install-hooks

lint: ## Check lint rules and formatting (no changes)
	uv run python -m ruff check .
	uv run python -m ruff format --check .

fmt: ## Auto-fix lint violations and format
	uv run python -m ruff check --fix .
	uv run python -m ruff format .

# typecheck/test/cov all need the `spec` group: tests/test_openapi_contract.py
# imports httpx, jsonschema and openapi-spec-validator at module scope, so
# without it collection dies and mypy cannot resolve them. `uv run`'s sync is
# inexact and never removes packages, so omitting this fails only on a clean
# machine — which is exactly what CI is.
typecheck: ## Run mypy in strict mode
	uv run --group spec python -m mypy

test: ## Run unit tests (no coverage gate, so -k works as expected)
	uv run --group spec python -m pytest -m "not integration"

cov: ## Run unit tests with coverage and enforce the gate
	uv run --group spec python -m pytest -m "not integration" --cov --cov-report=term-missing --cov-report=xml

# Validates the as-built API description in docs/api/. Offline and fast, so it is
# part of `check` and therefore runs in CI. oas_lint.py is the checker bundled
# with the `openapi` agent skill in docs/openapi/ — it catches the semantic
# problems (dangling refs, unused components, path/parameter mismatches) that a
# conformance validator does not. It is a bare script with no module entry point.
openapi: ## Validate the OpenAPI description in docs/api (offline)
	uv run --group spec python -m openapi_spec_validator docs/api/openapi.yaml
	uv run --group spec python docs/openapi/scripts/oas_lint.py docs/api/openapi.yaml --min-severity error

# Deliberately NOT part of `check`: it needs the network, and the default test
# lane is offline by contract (see .claude/rules/testing-conventions.md).
contract: ## Replay every documented request against the live QA service (needs network)
	uv run --group spec python -m pytest -m "integration and not writes" -v

# Not part of `check` either, and never run by `contract`: it sends writes to QA,
# in the sandbox agency only, and skips unless XCORE_TOKEN (your API key, sent as
# x-api-key) is set in your shell.
contract-write: ## Replay the write contract against QA, in the sandbox agency only (needs XCORE_TOKEN)
	uv run --group spec python -m pytest -m "integration and writes" -v

# Browse the as-built description and fire requests at the service from it.
# Swagger UI's dist is fetched on first run and cached under
# docs/api/viewer/vendor/ (gitignored) rather than committed: it is 1.7 MB of
# minified third-party JS, and the viewer needs a network regardless because
# the API it calls is remote. The version is pinned and every file is checked
# against a recorded SHA-256 in the script. A bare script, like oas_lint.py
# above — there is no module entry point to run instead.
api-docs: ## Browse docs/api/openapi.yaml in Swagger UI (fetches assets once)
	uv run python scripts/serve_api_docs.py --port $(PORT)

# Regenerates both Insomnia collections: the deviation register's, from
# docs/api/probes.yaml and the titles and severities in DEVIATIONS.md, and the
# basic workflows', from docs/api/workflows.yaml. Needs the `spec` group for
# pyyaml. The generated files are committed, and tests/test_insomnia_collection.py
# and tests/test_insomnia_workflows.py fail if either drifts from this output.
insomnia: ## Regenerate the Insomnia collections (deviation register, basic workflows)
	uv run --group spec python scripts/build_insomnia.py
	uv run --group spec python scripts/build_insomnia_workflows.py

# The same requests and test scripts as a Postman Collection v2.1 file, for
# whoever uses Postman. Offline; tests/test_postman_collection.py fails if the
# committed file drifts from this output.
postman: ## Regenerate the Postman collection for the deviation register
	uv run --group spec python scripts/build_postman.py

# Replays every request in docs/api/probes.yaml against the live QA service
# through curl, then renders the developer issue report from the results:
#   docs/testing/reports/xcore-api-results-<date>.json   (the evidence)
#   docs/testing/reports/xcore-api-issues-<date>.md      (the report)
# Needs the network and about four minutes, so it is deliberately NOT part of
# `check`. Full response bodies land in .probe-evidence/ (gitignored).
api-probe: ## Probe the live QA service and write the developer issue report (needs network)
	uv run --group spec python scripts/run_api_probes.py run
	uv run --group spec python scripts/run_api_probes.py report

# The same run, plus every write and authenticated probe. Needs XCORE_TOKEN in
# your shell (never in a file here). Writes go only to the sandbox agency in
# probes.yaml's environment, each probe tears down after itself, and the token
# is redacted from everything written. Files get a -writes suffix, so a
# read-only run the same day keeps its own.
api-probe-writes: ## Probe QA including writes in the sandbox agency (needs XCORE_TOKEN, network)
	uv run --group spec python scripts/run_api_probes.py run --writes
	uv run --group spec python scripts/run_api_probes.py report --writes

# Deletes every structure left under the sandbox agency, in reference order --
# for when a writes run was interrupted before its teardown. Safe to repeat.
api-probe-cleanup: ## Delete anything write probes left in the sandbox agency (needs XCORE_TOKEN)
	uv run --group spec python scripts/run_api_probes.py cleanup

# great-docs has no `python -m` entry point (its CLI is a bare click group with
# no __main__), and neither has quarto, which great-docs shells out to. Both
# therefore stay console scripts. This is a docs-only path — it never runs on
# the commit or push path, so it cannot block a commit.
docs: ## Build the documentation site
	uv run --group docs great-docs build

docs-preview: ## Serve the documentation site locally with live reload
	uv run --group docs great-docs preview

# The as-built description in docs/api/ is also a Posit Connect deployment.
# Connect targets that directory and runs `git archive` over it, so the whole
# render lives there. These targets are deliberately named apart from `docs` /
# `docs-preview`, which build the *client* documentation site from the
# repository root — the two share nothing but the Quarto binary.
api-site: ## Render the Connect API site into docs/api/_site
	cd docs/api && uv run --group docs quarto render

api-site-preview: ## Live-preview the Connect API site
	cd docs/api && uv run --group docs quarto preview

# Connect redeploys only when manifest.json changes. A spec edit that leaves it
# alone publishes nothing: the site keeps serving the previous revision, with no
# error anywhere. Run this in the same commit as any change under docs/api/ —
# .github/workflows/docs.yml fails a PR that does not.
api-manifest: ## Regenerate docs/api/manifest.json — required after ANY docs/api change
	cd docs/api && uv run --group docs python -m rsconnect.main \
		write-manifest quarto . -o -x _site/ -x .quarto/ -x viewer/vendor/

# Verifies the committed manifest against the files actually in docs/api/,
# using the md5 map rsconnect records. Catches all three ways it goes stale: a
# file whose content changed, one added without regenerating, and an entry left
# behind after a removal. Offline, so it runs on every pull request.
api-manifest-check: ## Check docs/api/manifest.json is current (offline)
	uv run python docs/api/_manifest.py

# Reconciles manifest.json's file map with docs/api/ without rsconnect, keeping
# the deployment metadata rsconnect recorded. Use it where rsconnect records the
# wrong Python or locale (see CLAUDE.md). Refuses a CRLF working copy.
api-manifest-files: ## Refresh only docs/api/manifest.json's file map (no rsconnect)
	uv run python docs/api/_manifest.py --update

# The published console loads Swagger UI from a CDN, pinned by version and
# verified by a committed subresource-integrity digest. Both targets need
# outbound access to cdn.jsdelivr.net; neither runs at render time, and the page
# refuses to render if the digests are missing.
api-sri: ## Fetch the pinned Swagger UI assets and rewrite docs/api/cdn.json
	uv run python docs/api/_sri.py

api-sri-check: ## Verify the committed Swagger UI digests, changing nothing
	uv run python docs/api/_sri.py --check

# Phase 0 of the indicator gateway: a page Posit Connect renders on its own
# server, timing supercore over Connect's network path. Rendering locally works
# too, but measures your own network instead. Same manifest rule as docs/api:
# Connect redeploys only when manifest.json changes.
latency-render: ## Render the supercore latency probe locally (measures YOUR network)
	cd probes/supercore-latency && uv run --group docs quarto render

# Run under Python 3.11 rather than the project environment, so the manifest
# records the interpreter .python-version declares; the quarto-cli pin matches
# the `docs` group's.
latency-manifest: ## Regenerate probes/supercore-latency/manifest.json after ANY change there
	cd probes/supercore-latency && uv run --no-project --python 3.11 \
		--with "rsconnect-python>=1.25" --with "quarto-cli==1.10.18" \
		python -m rsconnect.main write-manifest quarto . -o -x _site/ -x .quarto/

latency-manifest-check: ## Check probes/supercore-latency/manifest.json is current (offline)
	uv run python docs/api/_manifest.py probes/supercore-latency

# --locked so this audits the committed uv.lock rather than a fresh resolution.
# The export goes to a real file rather than a pipe: /dev/stdin does not exist
# on native Windows. --no-hashes because pip-audit rejects a requirements set
# that mixes hashed and unhashed entries, and --strict so a dependency that
# cannot be audited fails instead of being skipped silently. security.yml runs
# this same target, so the local and CI audits cannot drift.
audit: ## Audit locked dependencies for known vulnerabilities
	uv export --locked --format requirements-txt --no-emit-project --all-groups \
		--no-hashes --output-file requirements-audit.txt
	uv run --group security python -m pip_audit --requirement requirements-audit.txt --strict

# constraints.txt is what a wrapper passes to `pip install -c` or `uv pip
# install -c` to get the dependency versions a release was tested with: the
# runtime dependencies only, at the versions uv.lock names, with their
# environment markers. It is generated, never committed. release.yml writes it
# from the release tag and attaches it to the GitHub Release, always under this
# one name, so its address follows from the tag (RELEASING.md).
# --no-default-groups keeps the dev tools out and --no-emit-project the package
# itself. --no-hashes because one hashed line switches pip to hash-checking
# mode, which then refuses the package being installed, as it carries no hash.
constraints: ## Write constraints.txt, the locked runtime dependencies, for `pip install -c`
	uv export --locked --format requirements-txt --no-default-groups \
		--no-emit-project --no-hashes --output-file constraints.txt

# Proves what the file promises: the wheel installed with it gets exactly the
# runtime versions that `uv sync --locked` installs. Both environments are
# throwaway ones under .constraints-check/ (gitignored), so the project's own
# .venv is left alone; --clear makes a second run start clean. Needs the
# network, or a warm uv cache. The build job in ci.yml runs this target.
constraints-check: constraints ## Check that installing with constraints.txt gives the locked versions
	uv build --wheel --clear --out-dir .constraints-check/dist
	UV_PROJECT_ENVIRONMENT=.constraints-check/locked \
		uv sync --locked --no-default-groups --no-install-project
	uv venv --clear .constraints-check/constrained
	uv pip install --python .constraints-check/constrained \
		--constraint constraints.txt .constraints-check/dist/*.whl
	uv pip freeze --python .constraints-check/locked > .constraints-check/locked.txt
	uv pip freeze --python .constraints-check/constrained \
		| grep -v '^py-xcore' > .constraints-check/constrained.txt
	diff .constraints-check/locked.txt .constraints-check/constrained.txt

# CI installs with --locked, so the suite only ever meets the versions the lock
# names, while the ranges in pyproject.toml (`pysdmx[data,json]>=...`,
# `httpx>=...`) let newer ones reach whoever installs the package. This runs the
# unit tests against the newest release of every runtime dependency those ranges
# allow, which is what a plain `pip install` of the package gets today: pysdmx,
# and pandas, pyarrow, numpy, msgspec and httpx with it. So the canaries in
# tests/ report an upstream change (a fixed defect, a new one) before a user
# does, and a release that breaks the client shows up here as the evidence for
# an upper bound. The upgrade lands in the environment only: uv.lock is
# untouched, and the next `uv sync` or `uv run` restores the locked versions.
# upstream-drift.yml runs this same target weekly.
#
# report_pysdmx_drift.py says whether uv.lock is behind the release under test,
# as a warning on the workflow run. That stands in for the pull request
# Dependabot never opens for pysdmx: it reads a dependency declared with extras
# as having no current version (dependabot/dependabot-core#16431). The report
# runs before the tests, so a red run still says which release it was red on.
#
# The upgrade installs the project itself, not a re-typed copy of its
# dependencies, so it resolves the ranges pyproject.toml declares: an upper
# bound added there is honoured here, and a new direct dependency is covered
# without touching this recipe.
drift: ## Run the unit tests against the newest runtime dependencies (needs network)
	uv sync --locked --group spec
	uv pip install --upgrade --editable .
	uv run --no-sync python scripts/report_pysdmx_drift.py
	uv run --no-sync python -m pytest -m "not integration"

release-dry: ## Show the version the next release would produce, changing nothing
	uv run --group release python -m semantic_release -v --noop version

# requires-python in pyproject.toml stops below the first CPython release the
# runtime dependencies cannot be installed on (P-21 in
# docs/upstream/pysdmx-issues.md). This asks whether that is still so: it
# resolves them, from wheels alone, for that release and for the newest one the
# range admits, and fails when the bound can move or when the declared range no
# longer installs. Neither interpreter has to be present, and nothing is
# installed. upstream-drift.yml runs it weekly, as its own job, so a red unit
# test there cannot hide it.
.PHONY: python-next
python-next: ## Ask whether the next CPython release can be installed on yet (needs network)
	uv run --no-sync python scripts/report_python_cap.py

check: lint typecheck openapi cov ## Everything CI runs, in one command
