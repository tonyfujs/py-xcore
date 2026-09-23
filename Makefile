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
.PHONY: help install lint fmt typecheck test cov openapi contract api-docs insomnia docs docs-preview audit release-dry check

# Port for `make api-docs`. Override when 8080 is taken: `make api-docs PORT=8090`.
PORT ?= 8080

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
	uv run --group spec python -m pytest -m integration -v

# Browse the as-built description and fire requests at the service from it.
# Swagger UI's dist is fetched on first run and cached under
# docs/api/viewer/vendor/ (gitignored) rather than committed: it is 1.7 MB of
# minified third-party JS, and the viewer needs a network regardless because
# the API it calls is remote. The version is pinned and every file is checked
# against a recorded SHA-256 in the script. A bare script, like oas_lint.py
# above — there is no module entry point to run instead.
api-docs: ## Browse docs/api/openapi.yaml in Swagger UI (fetches assets once)
	uv run python scripts/serve_api_docs.py --port $(PORT)

# Regenerates the Insomnia collection from docs/api/probes.yaml and the titles
# and severities in DEVIATIONS.md. Needs the `spec` group for pyyaml. The
# generated file is committed, and tests/test_insomnia_collection.py fails if
# it drifts from this output.
insomnia: ## Regenerate the Insomnia collection for the deviation register
	uv run --group spec python scripts/build_insomnia.py

# great-docs has no `python -m` entry point (its CLI is a bare click group with
# no __main__), and neither has quarto, which great-docs shells out to. Both
# therefore stay console scripts. This is a docs-only path — it never runs on
# the commit or push path, so it cannot block a commit.
docs: ## Build the documentation site
	uv run --group docs great-docs build

docs-preview: ## Serve the documentation site locally with live reload
	uv run --group docs great-docs preview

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

release-dry: ## Show the version the next release would produce, changing nothing
	uv run --group release python -m semantic_release -v --noop version

check: lint typecheck openapi cov ## Everything CI runs, in one command
