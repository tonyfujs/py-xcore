# Write-capable probe tooling (Stage 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Teach the probe tooling (`probes.yaml`, the curl runner, the report, the Insomnia/Postman builders) to describe and send write requests: opt-in, confined to a sandbox agency by a fail-closed guard, and never storing the token. No write is sent to QA in this stage.

**Architecture:** A new standalone module `scripts/_sandbox.py` holds the one rule every write passes. `scripts/_probe_manifest.py` learns the new manifest keys (`body`, `auth`, `setup`, `teardown`, write methods) and builds the redacted curl command. `scripts/run_api_probes.py` sends writes only with a token, never caches authenticated or write requests, runs each probe as setup → requests → teardown, and gains a `cleanup` command. The report and both collections learn the new verdict, bodies, bearer auth and scaffolding.

**Tech Stack:** Python 3.11+, curl, PyYAML, jsonschema, pytest, mypy `--strict`, ruff, uv.

**Spec:** `docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md` — this plan implements §4.1, the marker and `make contract` parts of §4.3, the Stage 1 row of §6 and the Stage 1 checks of §8. Read §4.1 before starting.

## Global Constraints

- Work on branch `docs/write-api-design` (it carries the spec). Never commit to `main`.
- Run every tool through `uv run`. `make` may not be on `PATH` in this shell: each step gives the raw command the Makefile target runs.
- mypy runs `--strict` over `src/`, `tests/`, `docs/api/` and `scripts/`: `uv run --group spec python -m mypy`. Every function in `scripts/` has full annotations and a Google docstring (ruff `D`, with `Args:`/`Returns:`/`Raises:` complete).
- ruff selects `S` (bandit) everywhere, including tests: `S105`/`S106` flag a string literal assigned to, compared with or passed as a name containing `token`, `secret` or `password`. In tests use the constant `CREDENTIAL` from `tests/fixtures/fxtr_probes.py`, and in code name things `credential`/`CREDENTIAL_*`. Never write `/tmp/...` literals (`S108`).
- mccabe complexity is capped at 10 per function: keep functions small, as the code below does.
- Unit tests never touch the network and never start curl: use `FakeFetcher` (Task 3).
- **No write request is sent to QA in this stage**, and no task needs `XCORE_TOKEN`.
- The token environment variable is `XCORE_TOKEN`. The sandbox agency is `PYXCORE_TEST`. The protected agencies are `TN1`, `WB.DEC`, `SDMX`.
- Generated files are written with `newline="\n"`. `Path.write_text` otherwise writes CRLF on Windows, git commits LF, and the Connect manifest's checksums stop matching what is deployed.
- Any change under `docs/api/` needs `docs/api/manifest.json` refreshed in the same commit (Task 5 has the exact procedure, and explains why it is not `make api-manifest` on this machine).
- Commits: Conventional Commits, imperative, lower case; let the hooks run, never `--no-verify`. End every message with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Before each commit run `uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests`.
- Don't add `# noqa` or `# type: ignore` to silence a real problem. This plan needs no new ones.
- ruff enforces `E501` (88 columns) on string literals too, and `ruff format` does not split strings: if `E501` fires on a string, split it into adjacent literals inside parentheses.

## File map

| File | Responsibility | Task |
|---|---|---|
| `scripts/_sandbox.py` (new) | Decide whether a write may be sent: targets from path and body, fail closed | 1 |
| `tests/test_sandbox.py` (new) | The guard's tests | 1 |
| `scripts/_probe_manifest.py` | Write methods, body files, bearer auth, token/cache rules, redacted curl command, scaffolding validation | 2 |
| `tests/test_probe_manifest.py` | Tests for the above | 2 |
| `tests/fixtures/fxtr_probes.py` | `ENVIRONMENT` gains `sandbox`; `CREDENTIAL`, `CODELIST_BODY`; later `write_manifest()`, `FakeFetcher` | 2, 3 |
| `tests/conftest.py` | `publish_dir` fixture (a temp folder holding the codelist body) | 2 |
| `scripts/run_api_probes.py` | Token gating, sandbox guard, cache rules, setup/teardown cycle, redaction, `cleanup`, `--writes` | 3 |
| `tests/test_run_api_probes.py` | Tests for the above | 3 |
| `scripts/_probe_report.py` | `skipped (needs token)` verdict; reproduction text | 4 |
| `tests/test_probe_report.py` | Test for the above | 4 |
| `scripts/_collection_tree.py`, `scripts/build_insomnia.py`, `scripts/build_postman.py` | Scaffolding leaves, bodies, bearer auth, empty `token` variable, LF output | 5 |
| `tests/test_insomnia_collection.py`, `tests/test_postman_collection.py` | Tests for the above, plus manifest-structure rules | 5 |
| `docs/api/probes.yaml`, `docs/api/insomnia/…`, `docs/api/postman/…`, `docs/api/manifest.json` | Header docs, `sandbox` in the environment, regenerated collections, refreshed checksums | 5 |
| `Makefile`, `pyproject.toml`, `CLAUDE.md`, `docs/testing/api-test-plan.md`, the spec | Targets, `writes` marker, docs | 6 |

---

### Task 1: The sandbox guard

**Files:**
- Create: `scripts/_sandbox.py`
- Test: `tests/test_sandbox.py`

**Interfaces:**
- Consumes: nothing (standalone, imports only the standard library).
- Produces:
  - `WRITE_METHODS: frozenset[str]` (`POST`, `PUT`, `PATCH`, `DELETE`)
  - `PROTECTED_AGENCIES: frozenset[str]` (`TN1`, `WB.DEC`, `SDMX`)
  - `class SandboxViolationError(ValueError)`
  - `is_write_method(method: str) -> bool`
  - `path_agency(path: str) -> str | None`
  - `body_agencies(body: bytes) -> set[str]`
  - `write_targets(path: str, body: bytes | None) -> set[str]`
  - `check_write(method: str, path: str, body: bytes | None, sandbox: str | None) -> None` (raises `SandboxViolationError`)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_sandbox.py`:

```python
"""Tests for scripts/_sandbox.py — the one rule every write passes.

Offline: the guard only reads a method, a path and a body.
"""

from __future__ import annotations

import pytest

from _sandbox import (
    PROTECTED_AGENCIES,
    SandboxViolationError,
    check_write,
    path_agency,
    write_targets,
)

SANDBOX = "PYXCORE_TEST"

CODELIST_XML = (
    b'<str:Codelist agencyID="PYXCORE_TEST" id="PROBE_CL" version="1.0.0-draft"/>'
)


class TestPathAgency:
    @pytest.mark.parametrize(
        ("path", "agency"),
        [
            ("/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0", "PYXCORE_TEST"),
            ("/data/dataflow/TN1/MILLED_RICE/1.0", "TN1"),
            ("/structure/codelist/*/*/*", "*"),
            ("/structure/codelist/PYXCORE_TEST?detail=full", "PYXCORE_TEST"),
            ("/structure", None),
            ("/structure/codelist", None),
            ("/vendor/upload", None),
        ],
    )
    def test_path_agency_reads_the_third_segment(
        self, path: str, agency: str | None
    ) -> None:
        assert path_agency(path) == agency


class TestWriteTargets:
    def test_write_targets_reads_xml_agency_ids(self) -> None:
        assert write_targets("/structure", CODELIST_XML) == {SANDBOX}

    def test_write_targets_reads_json_agency_ids(self) -> None:
        body = b'{"data": {"codelists": [{"agencyID": "PYXCORE_TEST", "id": "X"}]}}'
        assert write_targets("/structure/codelist", body) == {SANDBOX}

    def test_write_targets_reads_csv_structure_ids(self) -> None:
        body = (
            b"STRUCTURE,STRUCTURE_ID,ACTION,OBS_VALUE\n"
            b"dataflow,TN1:MILLED_RICE(1.0),I,1\n"
        )
        assert write_targets("/vendor/upload", body) == {"TN1"}

    def test_write_targets_reads_urns(self) -> None:
        body = (
            b'{"data": {"structure": "urn:sdmx:org.sdmx.infomodel.datastructure.'
            b'Dataflow=WB.DEC:DF_WDI_LABOR(1.0)"}}'
        )
        assert write_targets("/vendor/upload", body) == {"WB.DEC"}

    def test_write_targets_combines_path_and_body(self) -> None:
        assert write_targets("/structure/codelist/TN1/X/1.0", CODELIST_XML) == {
            "TN1",
            SANDBOX,
        }


class TestCheckWrite:
    def test_check_write_allows_a_sandbox_write(self) -> None:
        check_write(
            "PUT",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft",
            CODELIST_XML,
            SANDBOX,
        )

    def test_check_write_allows_a_sandbox_bulk_submit(self) -> None:
        check_write("POST", "/structure", CODELIST_XML, SANDBOX)

    def test_check_write_ignores_reads(self) -> None:
        check_write("GET", "/data/dataflow/TN1/MILLED_RICE/1.0", None, SANDBOX)

    def test_check_write_refuses_a_real_dataflow(self) -> None:
        with pytest.raises(SandboxViolationError, match="outside the sandbox"):
            check_write(
                "DELETE", "/structure/dataflow/TN1/MILLED_RICE/1.0", None, SANDBOX
            )

    def test_check_write_refuses_a_bulk_submit_naming_another_agency(self) -> None:
        body = CODELIST_XML.replace(b"PYXCORE_TEST", b"WB.DEC")
        with pytest.raises(SandboxViolationError, match="WB.DEC"):
            check_write("POST", "/structure", body, SANDBOX)

    def test_check_write_refuses_a_mixed_bulk_submit(self) -> None:
        body = CODELIST_XML + b'<str:Codelist agencyID="TN1" id="X" version="1.0"/>'
        with pytest.raises(SandboxViolationError, match="TN1"):
            check_write("POST", "/structure", body, SANDBOX)

    def test_check_write_refuses_csv_data_for_a_real_dataflow(self) -> None:
        body = b"STRUCTURE,STRUCTURE_ID,ACTION\ndataflow,TN1:MILLED_RICE(1.0),I\n"
        with pytest.raises(SandboxViolationError, match="TN1"):
            check_write("POST", "/vendor/upload", body, SANDBOX)

    def test_check_write_refuses_a_write_with_no_target(self) -> None:
        with pytest.raises(SandboxViolationError, match="cannot tell"):
            check_write("DELETE", "/vendor/reset", None, SANDBOX)

    def test_check_write_refuses_a_wildcard_agency(self) -> None:
        with pytest.raises(SandboxViolationError, match="outside the sandbox"):
            check_write("DELETE", "/structure/codelist/*/*/*", None, SANDBOX)

    def test_check_write_refuses_without_a_sandbox(self) -> None:
        with pytest.raises(SandboxViolationError, match="no sandbox"):
            check_write("POST", "/structure", CODELIST_XML, None)

    @pytest.mark.parametrize("agency", sorted(PROTECTED_AGENCIES))
    def test_check_write_refuses_a_protected_sandbox(self, agency: str) -> None:
        with pytest.raises(SandboxViolationError, match="protected"):
            check_write("POST", f"/structure/codelist/{agency}/X/1.0", None, agency)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --group spec python -m pytest tests/test_sandbox.py -v`
Expected: collection error, `ModuleNotFoundError: No module named '_sandbox'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/_sandbox.py`:

```python
"""Decide whether a write may be sent to the shared QA service.

Write probes (``scripts/run_api_probes.py``) and the live write contract tests
send ``POST``, ``PUT``, ``PATCH`` and ``DELETE`` requests to the QA instance
that every read probe depends on. Both call :func:`check_write` before
sending, so there is one rule, enforced in one place:

A write may be sent only when it names at least one target, and every target
it names is the sandbox agency. Targets are read from the path (the agency
segment of ``/structure``, ``/data`` and similar paths) and from the body
(``agencyID`` attributes and fields, SDMX-CSV ``STRUCTURE_ID`` values, SDMX
URNs). A write whose target cannot be determined is refused. The guard fails
closed, so a mistyped probe can never reach real data.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Final

#: The methods that change state on the service.
WRITE_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Agencies whose artefacts the read evidence depends on. The sandbox may never
#: be one of them, whatever the manifest's environment block says.
PROTECTED_AGENCIES: Final[frozenset[str]] = frozenset({"TN1", "WB.DEC", "SDMX"})

#: Resources whose path carries an agency id as its third segment, as in
#: ``/structure/{type}/{agency}/…`` and ``/data/{context}/{agency}/…``.
AGENCY_SEGMENT_RESOURCES: Final[frozenset[str]] = frozenset(
    {"structure", "data", "availability", "schema", "metadata"}
)

#: ``agencyID="X"`` (SDMX-ML) and ``"agencyID": "X"`` (SDMX-JSON).
AGENCY_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"""agencyID["']?\s*[:=]\s*["']([^"']*)["']"""
)

#: The byte-order mark some tools prepend to a CSV file.
BOM: Final[str] = chr(0xFEFF)

#: The agency of an SDMX URN, e.g. ``…Dataflow=WB.DEC:DF_WDI_LABOR(1.0)``.
URN_RE: Final[re.Pattern[str]] = re.compile(
    r"urn:sdmx:org\.sdmx\.infomodel\.[\w.]+=([^:\s\"'<>]+):"
)


class SandboxViolationError(ValueError):
    """A write would touch something outside the sandbox agency."""


def is_write_method(method: str) -> bool:
    """Whether an HTTP method changes state on the service.

    Args:
        method: The HTTP method, in any case.

    Returns:
        ``True`` for ``POST``, ``PUT``, ``PATCH`` and ``DELETE``.
    """
    return method.upper() in WRITE_METHODS


def path_agency(path: str) -> str | None:
    """Return the agency a path names in its agency segment.

    Args:
        path: A request path relative to the service root, e.g.
            ``/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0``. A query string
            is ignored.

    Returns:
        The third segment of a ``/structure``, ``/data``, ``/availability``,
        ``/schema`` or ``/metadata`` path, verbatim (so a wildcard comes back
        as ``*``), or ``None`` when the path has no agency segment.
    """
    segments = path.split("?", 1)[0].strip("/").split("/")
    if segments[0] in AGENCY_SEGMENT_RESOURCES and len(segments) > 2:
        return segments[2]
    return None


def _csv_agencies(text: str) -> set[str]:
    rows = list(csv.reader(io.StringIO(text.lstrip(BOM))))
    if not rows or "STRUCTURE_ID" not in rows[0]:
        return set()
    column = rows[0].index("STRUCTURE_ID")
    return {row[column].split(":", 1)[0] for row in rows[1:] if len(row) > column}


def body_agencies(body: bytes) -> set[str]:
    """Return every agency a request body names.

    Args:
        body: The body exactly as it will be sent.

    Returns:
        Agencies from ``agencyID`` attributes and fields, from SDMX URNs, and
        from the ``STRUCTURE_ID`` column of an SDMX-CSV body.
    """
    text = body.decode("utf-8", "replace")
    return (
        set(AGENCY_ID_RE.findall(text))
        | set(URN_RE.findall(text))
        | _csv_agencies(text)
    )


def write_targets(path: str, body: bytes | None) -> set[str]:
    """Return every agency a write names, in its path or its body.

    Args:
        path: The request path relative to the service root.
        body: The body as it will be sent, or ``None``.

    Returns:
        The agencies named. Empty when the target cannot be determined.
    """
    targets = body_agencies(body) if body else set()
    agency = path_agency(path)
    if agency is not None:
        targets.add(agency)
    return targets


def check_write(
    method: str, path: str, body: bytes | None, sandbox: str | None
) -> None:
    """Refuse a write that could touch anything outside the sandbox agency.

    Reads pass unchecked. A write passes only if it names at least one target
    and every target is the sandbox agency.

    Args:
        method: The HTTP method.
        path: The request path relative to the service root, placeholders
            already expanded.
        body: The body as it will be sent, placeholders already expanded, or
            ``None``.
        sandbox: The sandbox agency from the manifest's environment block.

    Raises:
        SandboxViolationError: If no sandbox is configured, the sandbox is a
            protected agency, the write's target cannot be determined, or the
            write names any agency other than the sandbox.
    """
    if not is_write_method(method):
        return
    if not sandbox:
        raise SandboxViolationError(
            "no sandbox agency is configured; refusing every write"
        )
    if sandbox in PROTECTED_AGENCIES:
        raise SandboxViolationError(
            f"the sandbox {sandbox!r} is a protected agency; "
            "the read evidence depends on it"
        )
    targets = write_targets(path, body)
    if not targets:
        raise SandboxViolationError(
            f"{method} {path}: cannot tell what this write targets; refusing it"
        )
    outside = sorted(target for target in targets if target != sandbox)
    if outside:
        raise SandboxViolationError(
            f"{method} {path}: targets {outside}, "
            f"outside the sandbox agency {sandbox!r}"
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --group spec python -m pytest tests/test_sandbox.py -v`
Expected: all 25 pass.

- [ ] **Step 5: Lint, type-check, commit**

```bash
uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests
uv run --group spec python -m mypy
git add scripts/_sandbox.py tests/test_sandbox.py
git commit -F - <<'EOF'
chore(probes): add the sandbox guard every write passes

A write may be sent only when it names a target and every target is the
sandbox agency. Targets come from the path and from the body (agencyID,
SDMX-CSV STRUCTURE_ID, URNs); an undeterminable target is refused, and the
sandbox may never be TN1, WB.DEC or SDMX.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 2: Write requests in the manifest model

**Files:**
- Modify: `scripts/_probe_manifest.py` (imports; constants at lines 35-59; after `request_headers` at line 178; `curl_argv` at lines 181-203; after `block_problems` at line 631)
- Modify: `tests/fixtures/fxtr_probes.py` (`ENVIRONMENT`, new constants)
- Modify: `tests/conftest.py` (new `publish_dir` fixture)
- Test: `tests/test_probe_manifest.py`

**Interfaces:**
- Consumes: `WRITE_METHODS` from `_sandbox` (Task 1).
- Produces (all in `_probe_manifest`):
  - `PUBLISH_DIR: Path` (`docs/api/examples/publish`)
  - `METHODS: frozenset[str]` (read methods plus `WRITE_METHODS`)
  - `AUTH_DISPLAY: str` (`"Authorization: Bearer ***"`)
  - `AUTH_MODES: frozenset[str]` (`{"bearer"}`)
  - `SKIPPED: str` (`"skipped (needs token)"`)
  - `is_write(request: dict[str, Any]) -> bool`
  - `carries_authorization(request: dict[str, Any]) -> bool`
  - `needs_token(request: dict[str, Any]) -> bool`
  - `is_cacheable(request: dict[str, Any]) -> bool`
  - `group_requests(group: dict[str, Any]) -> list[dict[str, Any]]` (setup, then requests, then teardown)
  - `group_needs_token(group: dict[str, Any]) -> bool`
  - `content_type(request: dict[str, Any]) -> str | None`
  - `body_file(request: dict[str, Any], root: Path = PUBLISH_DIR) -> Path | None`
  - `body_text(request: dict[str, Any], root: Path = PUBLISH_DIR) -> str | None`
  - `request_body(request: dict[str, Any], environment: dict[str, str], root: Path = PUBLISH_DIR) -> bytes | None`
  - `display_body_path(request: dict[str, Any]) -> str`
  - `curl_argv(request, environment, *, auth_header: str = AUTH_DISPLAY, body_path: str | None = None) -> list[str]`
  - `scaffold_problems(where: str, entry: Any) -> list[str]`
- Fixtures (in `tests/fixtures/fxtr_probes.py`):
  - `ENVIRONMENT` gains `"sandbox": "PYXCORE_TEST"`
  - `CREDENTIAL: str`
  - `CODELIST_BODY: str`
  - `CODELIST_FILE: str` (`"codelist.xml"`)
- Fixture (in `tests/conftest.py`): `publish_dir(tmp_path) -> Path`

- [ ] **Step 1: Add the shared test data**

In `tests/fixtures/fxtr_probes.py`, replace the `ENVIRONMENT` block with:

```python
#: A manifest environment for URL-building tests.
ENVIRONMENT: dict[str, str] = {
    "base_url": "https://xcore.test/sdmx",
    "agency": "TN1",
    "flow": "TN1/MILLED_RICE/1.0",
    "population": "WB.DEC/DF_WDI_POPULATION/1.0",
    "sandbox": "PYXCORE_TEST",
}

#: A stand-in for the user's token. Named so that ruff's S105/S106 (which flag
#: literals bound to names containing "token") stay quiet: it is not a secret.
CREDENTIAL: str = "probe-credential-0123456789"

#: The body file every write test sends, as committed: `{sandbox}` unexpanded.
CODELIST_FILE: str = "codelist.xml"
CODELIST_BODY: str = (
    '<str:Codelist agencyID="{sandbox}" id="PROBE_CL" version="1.0.0-draft"/>\n'
)
```

In `tests/conftest.py`, add `from pathlib import Path` to the stdlib imports. Extend the `tests.fixtures.fxtr_probes` import to `from tests.fixtures.fxtr_probes import AVAILABILITY_URL, CODELIST_BODY, CODELIST_FILE, CSV, example_response`. Then append:

```python
@pytest.fixture
def publish_dir(tmp_path: Path) -> Path:
    """A stand-in for docs/api/examples/publish holding the codelist body.

    Function-scoped: tests may add files to it.
    """
    (tmp_path / CODELIST_FILE).write_text(CODELIST_BODY, encoding="utf-8", newline="\n")
    return tmp_path
```

- [ ] **Step 2: Write the failing tests**

In `tests/test_probe_manifest.py`, add `from pathlib import Path` and `from typing import Any` to the imports. Extend the `_probe_manifest` import with `AUTH_DISPLAY`, `body_file`, `group_needs_token`, `is_cacheable`, `needs_token`, `request_body` and `scaffold_problems`. Change the fixtures import to `from tests.fixtures.fxtr_probes import CODELIST_FILE, ENVIRONMENT, bare_response`. Append:

```python
WRITE: dict[str, Any] = {
    "name": "create the codelist",
    "path": "/structure",
    "method": "POST",
    "auth": "bearer",
    "body": CODELIST_FILE,
}


class TestCurlArgvWrites:
    def test_curl_argv_shows_a_redacted_bearer_header(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT)
        assert argv[3:7] == ["-X", "POST", "-H", AUTH_DISPLAY]

    def test_curl_argv_takes_the_real_header_from_a_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT, auth_header="@header-file")
        assert argv[5:7] == ["-H", "@header-file"]

    def test_curl_argv_shows_the_committed_body_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT)
        assert argv[-3:-1] == [
            "--data-binary",
            "@docs/api/examples/publish/codelist.xml",
        ]

    def test_curl_argv_sends_the_expanded_body_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT, body_path="expanded-body")
        assert argv[-2] == "@expanded-body"

    def test_curl_argv_without_auth_or_body_is_unchanged(self) -> None:
        argv = curl_argv({"path": "/structure"}, ENVIRONMENT)
        assert argv == ["curl", "-g", "-i", "https://xcore.test/sdmx/structure"]


class TestRequestBody:
    def test_request_body_expands_the_environment(self, publish_dir: Path) -> None:
        body = request_body(WRITE, ENVIRONMENT, publish_dir)
        assert body == (
            b'<str:Codelist agencyID="PYXCORE_TEST" id="PROBE_CL" '
            b'version="1.0.0-draft"/>\n'
        )

    def test_request_body_is_none_without_a_body(self) -> None:
        assert request_body({"path": "/structure"}, ENVIRONMENT) is None

    def test_body_file_refuses_a_path_outside_the_folder(
        self, publish_dir: Path
    ) -> None:
        with pytest.raises(ValueError, match="must be a file inside"):
            body_file({"body": "../outside.txt"}, publish_dir)

    def test_body_file_reports_a_missing_file(self, publish_dir: Path) -> None:
        with pytest.raises(ValueError, match="does not exist"):
            body_file({"body": "absent.xml"}, publish_dir)


class TestTokenRules:
    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({"method": "GET"}, False),
            ({"method": "HEAD"}, False),
            ({"method": "POST"}, True),
            ({"method": "delete"}, True),
            ({"method": "GET", "auth": "bearer"}, True),
            ({"method": "GET", "headers": {"Authorization": "Bearer nope"}}, False),
        ],
    )
    def test_needs_token(self, entry: dict[str, Any], expected: bool) -> None:
        assert needs_token(entry) is expected

    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({"method": "GET"}, True),
            ({"method": "GET", "auth": "bearer"}, False),
            ({"method": "GET", "headers": {"authorization": "Bearer nope"}}, False),
            ({"method": "PUT"}, False),
        ],
    )
    def test_is_cacheable(self, entry: dict[str, Any], expected: bool) -> None:
        assert is_cacheable(entry) is expected

    def test_group_needs_token_looks_at_scaffolding(self) -> None:
        group = {"requests": [{"method": "GET"}], "teardown": [{"method": "DELETE"}]}
        assert group_needs_token(group)

    def test_group_needs_token_is_false_for_anonymous_reads(self) -> None:
        assert not group_needs_token({"requests": [{"method": "GET"}]})


class TestScaffoldProblems:
    def test_scaffold_problems_accepts_a_sound_entry(self) -> None:
        assert scaffold_problems("D-99 / setup", {**WRITE, "status": 201}) == []

    def test_scaffold_problems_reports_missing_keys(self) -> None:
        problems = scaffold_problems("D-99 / setup", {"method": "POST"})
        assert problems == [
            "D-99 / setup: missing 'name'",
            "D-99 / setup: missing 'path'",
            "D-99 / setup: missing 'status'",
        ]

    def test_scaffold_problems_rejects_evidence_blocks(self) -> None:
        entry = {**WRITE, "status": 201, "standard": {"status": 201}}
        assert scaffold_problems("w", entry) == [
            "w: scaffolding carries no standard block"
        ]

    def test_scaffold_problems_rejects_an_unknown_auth(self) -> None:
        entry = {**WRITE, "status": 201, "auth": "basic"}
        assert scaffold_problems("w", entry) == ["w: unknown auth 'basic'"]

    def test_scaffold_problems_rejects_a_non_integer_status(self) -> None:
        entry = {**WRITE, "status": "201"}
        assert scaffold_problems("w", entry) == ["w: status must be an integer"]
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run --group spec python -m pytest tests/test_probe_manifest.py -v`
Expected: collection error, `ImportError: cannot import name 'AUTH_DISPLAY' from '_probe_manifest'`.

- [ ] **Step 4: Implement**

In `scripts/_probe_manifest.py`:

(a) After `from jsonschema import Draft202012Validator`, add a blank line and `from _sandbox import WRITE_METHODS`.

(b) After `DEVIATIONS_PATH: Final[Path] = API_DIR / "DEVIATIONS.md"`, add:

```python
#: Where request bodies live: committed files, `{name}` placeholders unexpanded.
PUBLISH_DIR: Final[Path] = API_DIR / "examples" / "publish"
```

(c) Replace the `METHODS` comment and constant (lines 57-59) with:

```python
#: Request methods the manifest may use. Writes are sent only by
#: ``make api-probe-writes``, with the user's token, and only inside the sandbox
#: agency (scripts/_sandbox.py refuses anything else).
METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"}) | WRITE_METHODS

#: How a bearer header appears in every command the tools print or commit.
AUTH_DISPLAY: Final[str] = "Authorization: Bearer ***"

#: Values a request's ``auth`` key may take.
AUTH_MODES: Final[frozenset[str]] = frozenset({"bearer"})

#: The verdict of a probe or group that needs a token, on a run without one.
SKIPPED: Final[str] = "skipped (needs token)"
```

(d) After `request_headers`, add:

```python
def is_write(request: dict[str, Any]) -> bool:
    """Whether a manifest request changes state on the service."""
    return str(request.get("method", "GET")).upper() in WRITE_METHODS


def carries_authorization(request: dict[str, Any]) -> bool:
    """Whether a request sends an ``Authorization`` header of any kind.

    Args:
        request: A manifest request entry.

    Returns:
        ``True`` for ``auth: bearer`` and for a literal ``Authorization``
        header (a deliberately bad credential in an auth probe).
    """
    return request.get("auth") is not None or any(
        name.lower() == "authorization" for name in request_headers(request)
    )


def needs_token(request: dict[str, Any]) -> bool:
    """Whether a request may be sent only with the user's token.

    Args:
        request: A manifest request entry.

    Returns:
        ``True`` for every write and every ``auth: bearer`` request. A literal
        bad credential needs no token, so it can run on a read-only pass.
    """
    return is_write(request) or request.get("auth") == "bearer"


def is_cacheable(request: dict[str, Any]) -> bool:
    """Whether a response may be reused for an identical later request.

    Args:
        request: A manifest request entry.

    Returns:
        ``False`` for writes, which change state, and for any request carrying
        ``Authorization``: answered from the anonymous request's cache entry,
        "does a token change reads?" would be answered without being asked.
    """
    return not is_write(request) and not carries_authorization(request)


def group_requests(group: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a group's setup, requests and teardown, in the order they run."""
    return [
        *(group.get("setup") or []),
        *(group.get("requests") or []),
        *(group.get("teardown") or []),
    ]


def group_needs_token(group: dict[str, Any]) -> bool:
    """Whether any request of a group, scaffolding included, needs a token."""
    return any(needs_token(request) for request in group_requests(group))


def content_type(request: dict[str, Any]) -> str | None:
    """Return a request's ``Content-Type`` header, whatever its case."""
    return next(
        (v for k, v in request_headers(request).items() if k.lower() == "content-type"),
        None,
    )


def body_file(request: dict[str, Any], root: Path = PUBLISH_DIR) -> Path | None:
    """Locate a request's body file.

    Args:
        request: A manifest request entry.
        root: The folder body files live in.

    Returns:
        The file, or ``None`` when the request has no ``body``.

    Raises:
        ValueError: If the body names a file outside ``root`` or a file that
            does not exist.
    """
    name = request.get("body")
    if name is None:
        return None
    path = (root / str(name)).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"probes.yaml: body {name!r} must be a file inside {root}")
    if not path.is_file():
        raise ValueError(f"probes.yaml: body file {path} does not exist")
    return path


def body_text(request: dict[str, Any], root: Path = PUBLISH_DIR) -> str | None:
    """Return a request's body as committed, placeholders unexpanded.

    Args:
        request: A manifest request entry.
        root: The folder body files live in.

    Returns:
        The file's text, or ``None`` when the request has no ``body``.
    """
    path = body_file(request, root)
    return None if path is None else path.read_text(encoding="utf-8")


def request_body(
    request: dict[str, Any], environment: dict[str, str], root: Path = PUBLISH_DIR
) -> bytes | None:
    """Return a request's body exactly as it is sent.

    Args:
        request: A manifest request entry.
        environment: The manifest's environment block; ``{name}`` placeholders
            in the body expand from it, as they do in paths.
        root: The folder body files live in.

    Returns:
        The expanded body as UTF-8, or ``None`` when the request has no body.
    """
    text = body_text(request, root)
    return None if text is None else expand(text, environment).encode("utf-8")


def display_body_path(request: dict[str, Any]) -> str:
    """Return the repository path a printed command reads the body from."""
    return f"docs/api/examples/publish/{request['body']}"
```

(e) Replace `curl_argv` with:

```python
def curl_argv(
    request: dict[str, Any],
    environment: dict[str, str],
    *,
    auth_header: str = AUTH_DISPLAY,
    body_path: str | None = None,
) -> list[str]:
    """Build the minimal curl command that reproduces a request.

    ``-g`` stops curl reading ``[`` and ``]`` in ``c[...]`` as a glob range;
    ``-i`` shows the status line and headers, which carry half the evidence.
    The defaults build the command as printed and committed: the bearer header
    redacted, and the body read from its committed file. The runner passes the
    real header file and the expanded body file to build the command it sends,
    so the two differ only in those two arguments.

    Args:
        request: A manifest request entry.
        environment: The manifest's environment block.
        auth_header: The ``-H`` argument for ``auth: bearer``: the redacted
            header, or ``@file`` naming a file that holds the real one.
        body_path: The file to send as the body; the committed file when
            omitted.

    Returns:
        The command as an argument vector, starting with ``curl``.
    """
    argv = ["curl", "-g", "-i"]
    method = str(request.get("method", "GET"))
    if method == "HEAD":
        argv.append("--head")
    elif method != "GET":
        argv += ["-X", method]
    for name, value in request_headers(request).items():
        argv += ["-H", f"{name}: {value}"]
    if request.get("auth") == "bearer":
        argv += ["-H", auth_header]
    if request.get("body") is not None:
        argv += ["--data-binary", f"@{body_path or display_body_path(request)}"]
    argv.append(build_url(request, environment))
    return argv
```

(f) After `block_problems`, add:

```python
def scaffold_problems(where: str, entry: Any) -> list[str]:
    """Describe what is wrong with one ``setup:``/``teardown:`` entry.

    Args:
        where: A label for messages, e.g. ``D-62 / setup / create``.
        entry: The entry as parsed.

    Returns:
        Human-readable problems; empty when the entry is sound.
    """
    if not isinstance(entry, dict):
        return [f"{where}: must be a mapping"]
    problems = [
        f"{where}: missing {key!r}"
        for key in ("name", "path", "status")
        if key not in entry
    ]
    if "status" in entry and not isinstance(entry["status"], int):
        problems.append(f"{where}: status must be an integer")
    method = str(entry.get("method", "GET"))
    if method not in METHODS:
        problems.append(f"{where}: unknown method {method!r}")
    auth = entry.get("auth")
    if auth is not None and auth not in AUTH_MODES:
        problems.append(f"{where}: unknown auth {auth!r}")
    problems += [
        f"{where}: scaffolding carries no {lane} block"
        for lane in ("observed", "standard")
        if lane in entry
    ]
    return problems
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run --group spec python -m pytest tests/test_probe_manifest.py tests/test_run_api_probes.py tests/test_insomnia_collection.py tests/test_postman_collection.py -v`
Expected: all pass. The collection tests still pass, because nothing reads the new keys yet.

- [ ] **Step 6: Lint, type-check, commit**

```bash
uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests
uv run --group spec python -m mypy
git add scripts/_probe_manifest.py tests/test_probe_manifest.py tests/fixtures/fxtr_probes.py tests/conftest.py
git commit -F - <<'EOF'
chore(probes): model write requests, bodies and bearer auth in the manifest

Requests may now use POST/PUT/PATCH/DELETE, a body file from
docs/api/examples/publish/ (placeholders expanded like paths), and
`auth: bearer`, shown redacted in every printed command. Writes and
authenticated requests need the token and are never cacheable.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 3: The runner sends gated, sandboxed writes

**Files:**
- Modify: `scripts/run_api_probes.py` (docstring; imports; constants; new exception and redaction helpers; `Fetcher`; `_probe_results`/`_confirm`; `probe_verdict`; `run`; new `cleanup`; `results_path`/`report_path`; `main`)
- Modify: `tests/fixtures/fxtr_probes.py` (add `WRITE_HEADINGS`, `write_manifest()`, `FakeFetcher`)
- Test: `tests/test_run_api_probes.py`

**Interfaces:**
- Consumes: from `_sandbox`, `check_write` and `SandboxViolationError`. From `_probe_manifest`, `AUTH_DISPLAY`, `PUBLISH_DIR`, `SKIPPED`, `expand`, `group_needs_token`, `is_cacheable`, `is_write`, `needs_token`, `request_body` and `curl_argv(..., auth_header=, body_path=)` (Task 2).
- Produces (in `run_api_probes`):
  - `CREDENTIAL_ENV: str` (`"XCORE_TOKEN"`)
  - `REDACTED: str` (`"***"`)
  - `CLEANUP_ORDER: tuple[tuple[str, str], ...]`
  - `class MissingTokenError(RuntimeError)`
  - `redact(text: str, token: str | None) -> str`
  - `redact_bytes(body: bytes, token: str | None) -> bytes`
  - `Fetcher(environment, evidence, *, token: str | None = None, curl: str | None = None, publish_dir: Path = PUBLISH_DIR)` with `.capture(request)`, `._send(request, display_argv, body)`, `._execute(display_argv: list[str], transfer: list[str]) -> Captured`, `.curl_version() -> str`, `.token`, `.teardown_failures: list[str]`
  - `_probe_results(probe, fetcher, *, fresh=False)` (runs setup → requests → teardown)
  - `run(manifest, *, only=None, token=None, fetcher=None) -> dict[str, Any]`
  - `cleanup(fetcher: Fetcher) -> list[str]`
  - `results_path(date: str, *, writes: bool = False) -> Path`
  - `report_path(date: str, *, writes: bool = False) -> Path`
  - `main(argv)` with commands `run | report | cleanup` and the flag `--writes`
- Fixtures (in `tests/fixtures/fxtr_probes.py`):
  - `WRITE_HEADINGS: dict[str, tuple[str, str]]`
  - `write_manifest() -> dict[str, Any]`
  - `FakeFetcher(environment, *, token=None, publish_dir=..., statuses=None, bodies=None)` with `.sent_requests`, `.methods_sent`, `.header_files`, `.bodies_sent`

- [ ] **Step 1: Add the fake fetcher and the write manifest to the fixtures**

Append to `tests/fixtures/fxtr_probes.py`. Add `import itertools` and `from pathlib import Path` to its imports, and `from run_api_probes import Captured, Fetcher` and `curl_display` from `_probe_manifest`:

```python
#: A register heading for the synthetic write probe.
WRITE_HEADINGS: dict[str, tuple[str, str]] = {"D-01": ("a write breaks", "breaking")}

STRUCTURE_URL: str = "https://xcore.test/sdmx/structure"
CODELIST_URL: str = (
    "https://xcore.test/sdmx/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft"
)


def write_manifest() -> dict[str, Any]:
    """A minimal manifest holding one write probe with setup and teardown.

    Returns:
        A fresh manifest; callers may mutate it.
    """
    headers = {"Content-Type": "application/vnd.sdmx.structure+xml;version=3.0.0"}
    return {
        "environment": dict(ENVIRONMENT),
        "gate": {"name": "gate", "path": "/structure", "contains": "{"},
        "baseline": [],
        "probes": [
            {
                "id": "D-01",
                "report": {"summary": "A write breaks."},
                "setup": [
                    {
                        "name": "create the codelist",
                        "path": "/structure",
                        "method": "POST",
                        "auth": "bearer",
                        "body": CODELIST_FILE,
                        "headers": headers,
                        "status": 201,
                    }
                ],
                "requests": [
                    {
                        "name": "deviation — replace it",
                        "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
                        "method": "PUT",
                        "auth": "bearer",
                        "body": CODELIST_FILE,
                        "headers": headers,
                        "expect": "200",
                        "observed": {"status": 200},
                        "standard": {"basis": "normative", "status": 200},
                    }
                ],
                "teardown": [
                    {
                        "name": "delete the codelist",
                        "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
                        "method": "DELETE",
                        "auth": "bearer",
                        "status": 200,
                    }
                ],
            }
        ],
        "controls": [],
        "observations": [],
        "invariants": [],
    }


def _method(display_argv: list[str]) -> str:
    if display_argv[3] == "-X":
        return display_argv[4]
    return "HEAD" if display_argv[3] == "--head" else "GET"


class FakeFetcher(Fetcher):
    """A fetcher that records what it would send instead of starting curl.

    Responses default to ``200`` with body ``{}``; ``statuses`` and ``bodies``
    override them per ``(method, url)``.
    """

    def __init__(
        self,
        environment: dict[str, str],
        *,
        token: str | None = None,
        publish_dir: Path | None = None,
        statuses: dict[tuple[str, str], int] | None = None,
        bodies: dict[tuple[str, str], bytes] | None = None,
    ) -> None:
        super().__init__(
            environment,
            Path("unused-evidence"),
            token=token,
            curl="curl",
            publish_dir=publish_dir or Path("unused-publish"),
        )
        self.statuses = dict(statuses or {})
        self.bodies = dict(bodies or {})
        self.sent_requests: list[tuple[list[str], list[str]]] = []
        self.header_files: list[str] = []
        self.bodies_sent: list[bytes] = []

    @property
    def methods_sent(self) -> list[str]:
        """The method of every request sent, in order."""
        return [_method(display) for display, _ in self.sent_requests]

    def curl_version(self) -> str:
        """Never start curl."""
        return "curl (fake)"

    def _execute(self, display_argv: list[str], transfer: list[str]) -> Captured:
        self.sent += 1
        self.sent_requests.append((display_argv, transfer))
        for flag, value in itertools.pairwise(transfer):
            if flag == "-H" and value.startswith("@"):
                self.header_files.append(Path(value[1:]).read_text(encoding="utf-8"))
            if flag == "--data-binary":
                self.bodies_sent.append(Path(value[1:]).read_bytes())
        key = (_method(display_argv), display_argv[-1])
        response = Response(
            self.statuses.get(key, 200),
            {},
            self.bodies.get(key, b"{}"),
            url=display_argv[-1],
        )
        return Captured(
            response,
            display_argv[-1],
            curl_display(display_argv),
            0.0,
            0,
            retried=False,
        )
```

- [ ] **Step 2: Write the failing tests**

Replace the imports of `tests/test_run_api_probes.py` with the block below, then append the new classes. Keep the existing classes as they are.

```python
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from _probe_manifest import AUTH_DISPLAY, SKIPPED
from _sandbox import SandboxViolationError
from run_api_probes import (
    MissingTokenError,
    _confirm,
    _parse_headers,
    _probe_results,
    cleanup,
    is_bounded,
    main,
    probe_verdict,
    redact,
    redact_bytes,
    results_path,
    run,
)
from tests.fixtures.fxtr_probes import (
    CODELIST_URL,
    CREDENTIAL,
    ENVIRONMENT,
    STRUCTURE_URL,
    FakeFetcher,
    request_result,
    write_manifest,
)
```

```python
def _write_probe() -> dict[str, Any]:
    probe: dict[str, Any] = write_manifest()["probes"][0]
    return probe


def _setup_request() -> dict[str, Any]:
    request: dict[str, Any] = _write_probe()["setup"][0]
    return request


class TestRedact:
    def test_redact_replaces_every_occurrence(self) -> None:
        text = f"a {CREDENTIAL} b {CREDENTIAL}"
        assert redact(text, CREDENTIAL) == "a *** b ***"

    def test_redact_without_a_credential_is_identity(self) -> None:
        assert redact("unchanged", None) == "unchanged"

    def test_redact_bytes_replaces_every_occurrence(self) -> None:
        assert redact_bytes(f"x{CREDENTIAL}".encode(), CREDENTIAL) == b"x***"


class TestFetcherCredential:
    def test_capture_refuses_a_write_without_a_credential(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, publish_dir=publish_dir)
        with pytest.raises(MissingTokenError, match="XCORE_TOKEN"):
            fetcher.capture(_setup_request())
        assert fetcher.sent_requests == []

    def test_capture_keeps_the_credential_off_the_command_line(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        display, transfer = fetcher.sent_requests[0]
        assert CREDENTIAL not in " ".join(display + transfer)

    def test_capture_sends_the_credential_through_a_header_file(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        assert fetcher.header_files == [f"Authorization: Bearer {CREDENTIAL}\n"]

    def test_capture_sends_the_expanded_body(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        assert b'agencyID="PYXCORE_TEST"' in fetcher.bodies_sent[0]

    def test_capture_records_the_redacted_command(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        captured = fetcher.capture(_setup_request())
        assert AUTH_DISPLAY in captured.curl


READ: dict[str, Any] = {"name": "read", "path": "/structure/dataflow/{flow}"}


class TestFetcherCache:
    def test_an_anonymous_read_is_cached(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT)
        fetcher.capture(READ)
        fetcher.capture(READ)
        assert len(fetcher.sent_requests) == 1

    def test_an_authenticated_read_never_hits_the_anonymous_entry(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        fetcher.capture(READ)
        fetcher.capture({**READ, "auth": "bearer"})
        assert len(fetcher.sent_requests) == 2

    def test_a_write_is_never_cached(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        fetcher.capture(_setup_request())
        assert len(fetcher.sent_requests) == 2


class TestFetcherSandbox:
    def test_capture_refuses_a_write_to_a_real_dataflow(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        request = {
            "name": "escape",
            "path": "/structure/dataflow/{flow}",
            "method": "DELETE",
            "auth": "bearer",
        }
        with pytest.raises(SandboxViolationError, match="TN1"):
            fetcher.capture(request)
        assert fetcher.sent_requests == []


class TestProbeCycle:
    def _fetcher(self, publish_dir: Path, **statuses: int) -> FakeFetcher:
        mapping = {("POST", STRUCTURE_URL): statuses.get("post", 201)}
        if "delete" in statuses:
            mapping[("DELETE", CODELIST_URL)] = statuses["delete"]
        return FakeFetcher(
            ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir, statuses=mapping
        )

    def test_probe_results_runs_setup_then_requests_then_teardown(
        self, publish_dir: Path
    ) -> None:
        fetcher = self._fetcher(publish_dir)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == ["POST", "PUT", "DELETE"]

    def test_a_failed_setup_skips_the_requests_but_tears_down(
        self, publish_dir: Path
    ) -> None:
        fetcher = self._fetcher(publish_dir, post=409)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_a_failed_setup_makes_the_verdict_an_error(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir, post=409)
        assert probe_verdict(_probe_results(_write_probe(), fetcher), []) == "error"

    def test_a_confirmation_reruns_the_whole_cycle(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        _confirm(_write_probe(), fetcher, [], "changed")
        assert fetcher.methods_sent == ["POST", "PUT", "DELETE"] * 2

    def test_teardown_runs_when_a_request_raises(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        probe = _write_probe()
        probe["requests"] = [
            {
                "name": "deviation — escape",
                "path": "/structure/dataflow/{flow}",
                "method": "DELETE",
                "auth": "bearer",
            }
        ]
        with pytest.raises(SandboxViolationError):
            _probe_results(probe, fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_a_failed_teardown_is_recorded(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir, delete=500)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.teardown_failures == ["D-01 / delete the codelist: 500"]


class TestRunWithoutCredential:
    def test_run_reports_a_credential_probe_as_skipped(self) -> None:
        results = run(write_manifest(), fetcher=FakeFetcher(ENVIRONMENT))
        assert results["probes"]["D-01"]["verdict"] == SKIPPED

    def test_run_sends_only_the_gate_for_a_skipped_probe(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT)
        run(write_manifest(), fetcher=fetcher)
        assert fetcher.methods_sent == ["GET"]

    def test_run_records_whether_writes_were_sent(self) -> None:
        results = run(write_manifest(), fetcher=FakeFetcher(ENVIRONMENT))
        assert results["run"]["writes"] is False


class TestCleanup:
    def _listing(self, artefacts: list[dict[str, str]], key: str) -> bytes:
        return json.dumps({"data": {key: artefacts}}).encode()

    def test_cleanup_deletes_in_reference_order(self) -> None:
        base = "https://xcore.test/sdmx/structure"
        bodies = {
            ("GET", f"{base}/dataflow/PYXCORE_TEST"): self._listing(
                [
                    {
                        "agencyID": "PYXCORE_TEST",
                        "id": "PROBE_DF",
                        "version": "1.0.0-draft",
                    }
                ],
                "dataflows",
            ),
            ("GET", f"{base}/codelist/PYXCORE_TEST"): self._listing(
                [
                    {
                        "agencyID": "PYXCORE_TEST",
                        "id": "PROBE_CL",
                        "version": "1.0.0-draft",
                    }
                ],
                "codelists",
            ),
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == [
            "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft -> 200",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft -> 200",
        ]

    def test_cleanup_ignores_other_agencies(self) -> None:
        listing = self._listing(
            [{"agencyID": "TN1", "id": "MILLED_RICE", "version": "1.0"}], "dataflows"
        )
        bodies = {
            ("GET", "https://xcore.test/sdmx/structure/dataflow/PYXCORE_TEST"): listing
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == []

    def test_cleanup_with_nothing_left_deletes_nothing(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        assert cleanup(fetcher) == []
        assert set(fetcher.methods_sent) == {"GET"}

    def test_cleanup_needs_a_credential(self) -> None:
        with pytest.raises(MissingTokenError):
            cleanup(FakeFetcher(ENVIRONMENT))


class TestMain:
    def test_main_refuses_writes_without_a_credential(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("XCORE_TOKEN", raising=False)
        assert main(["run", "--writes"]) == 2
        assert "XCORE_TOKEN" in capsys.readouterr().err

    def test_main_refuses_cleanup_without_a_credential(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("XCORE_TOKEN", raising=False)
        assert main(["cleanup"]) == 2

    def test_results_path_marks_a_writes_run(self) -> None:
        assert results_path("2026-11-05", writes=True).name == (
            "xcore-api-results-2026-11-05-writes.json"
        )

    def test_results_path_of_a_read_only_run_is_unchanged(self) -> None:
        assert results_path("2026-11-05").name == "xcore-api-results-2026-11-05.json"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run --group spec python -m pytest tests/test_run_api_probes.py -v`
Expected: collection error, `ImportError: cannot import name 'Captured'` from the fixture module or `cannot import name 'MissingTokenError'` (the first missing name).

- [ ] **Step 4: Implement — imports, constants, helpers**

In `scripts/run_api_probes.py`:

Replace the module docstring's last two paragraphs (from "Requests go through **curl**" to the end) with:

```
Requests go through **curl**, not an HTTP library. httpx and requests both
normalise URLs (``[`` -> ``%5B``, ``%2B`` -> ``%252B``), and this service
answers an encoded request differently from a raw one (D-04, D-23). Using curl
also means the command printed in the report is the command that ran, with two
exceptions. A bearer header is printed as ``Bearer ***``: the real one is passed
to curl in a temporary file, so the token is never on a command line or in a
process listing. And a body is printed as its committed file, before
``{sandbox}`` is expanded.

QA is a shared instance, so the runner is polite by construction: requests are
sequential with a delay, identical anonymous reads are served from a per-run
cache, the run stops at a request budget, and any ``/data`` request that could
stream the ~3 M-row population flow unbounded is refused before it is sent.

Writes are opt-in. ``run`` alone never sends a write or an authenticated
request: every probe that needs a token is reported ``skipped (needs token)``.
``run --writes`` (``make api-probe-writes``) reads the token from
``XCORE_TOKEN`` and sends them. Every write first passes the sandbox guard
(``scripts/_sandbox.py``), each probe runs setup → requests → teardown, and the
token is replaced by ``***`` in everything recorded. ``cleanup``
(``make api-probe-cleanup``) deletes anything left under the sandbox agency.
```

Add `import os` to the stdlib imports and `from collections.abc import Callable`. Replace the `_probe_manifest` import with:

```python
from _probe_manifest import (
    AUTH_DISPLAY,
    DEVIATIONS_PATH,
    PUBLISH_DIR,
    REPO_ROOT,
    SKIPPED,
    Check,
    Response,
    build_url,
    curl_argv,
    curl_display,
    deviation_headings,
    evaluate,
    expand,
    group_needs_token,
    is_cacheable,
    is_write,
    load_manifest,
    needs_token,
    request_body,
    request_headers,
    schema_for,
    schema_validator,
)
from _sandbox import check_write
```

After `CONFIRMATIONS: Final[int] = 2`, add:

```python
#: Where the user's token comes from. Only ever an environment variable.
CREDENTIAL_ENV: Final[str] = "XCORE_TOKEN"

#: What the token is replaced with in everything the runner records.
REDACTED: Final[str] = "***"

#: Structure types the cleanup sweep visits, in deletion order (a dataflow
#: references a DSD, which references codelists and concept schemes), each with
#: the key its list sits under in an SDMX-JSON structure message.
CLEANUP_ORDER: Final[tuple[tuple[str, str], ...]] = (
    ("dataflow", "dataflows"),
    ("datastructure", "dataStructures"),
    ("codelist", "codelists"),
    ("conceptscheme", "conceptSchemes"),
)
```

After `class BudgetExceededError`, add:

```python
class MissingTokenError(RuntimeError):
    """A request needs the user's token and the run has none."""


def redact(text: str, token: str | None) -> str:
    """Replace every occurrence of the token with ``***``.

    Args:
        text: Anything about to be recorded.
        token: The token, or ``None`` on a run without one.

    Returns:
        The text with the token removed.
    """
    return text.replace(token, REDACTED) if token else text


def redact_bytes(body: bytes, token: str | None) -> bytes:
    """Replace every occurrence of the token in a body with ``***``.

    Args:
        body: A response body.
        token: The token, or ``None`` on a run without one.

    Returns:
        The body with the token removed.
    """
    return body.replace(token.encode(), REDACTED.encode()) if token else body
```

- [ ] **Step 5: Implement — the Fetcher**

Replace the whole `class Fetcher` with:

```python
class Fetcher:
    """Sends manifest requests through curl, politely, with a per-run cache."""

    def __init__(
        self,
        environment: dict[str, str],
        evidence: Path,
        *,
        token: str | None = None,
        curl: str | None = None,
        publish_dir: Path = PUBLISH_DIR,
    ) -> None:
        found = curl or shutil.which("curl")
        if found is None:
            raise FileNotFoundError("curl is not on PATH; the runner needs it")
        self.curl = found
        self.environment = environment
        self.evidence = evidence
        self.token = token
        self.publish_dir = publish_dir
        self.cache: dict[tuple[str, str, str], Captured] = {}
        self.sent = 0
        self.retries = 0
        self.teardown_failures: list[str] = []

    def __call__(self, request: dict[str, Any]) -> Response:
        """Fetch a request and return just its response (the invariants' view)."""
        return self.capture(request).response

    def capture(self, request: dict[str, Any]) -> Captured:
        """Fetch a request, from the cache when that is safe.

        Only anonymous reads are cached, and only unless marked ``fresh``.

        Args:
            request: A manifest request entry.

        Returns:
            The captured exchange.

        Raises:
            MissingTokenError: If the request needs a token and the run has none.
            SandboxViolationError: If a write could touch anything outside the
                sandbox agency.
            UnsafeRequestError: If the request could stream an unbounded result.
            BudgetExceededError: If the run has used its request budget.
        """
        if needs_token(request) and self.token is None:
            raise MissingTokenError(
                f"{request.get('name')}: needs {CREDENTIAL_ENV}; "
                "run `make api-probe-writes`"
            )
        argv = curl_argv(request, self.environment)
        key = (
            str(request.get("method", "GET")),
            argv[-1],
            json.dumps(request_headers(request), sort_keys=True),
        )
        cacheable = is_cacheable(request)
        if cacheable and key in self.cache and not request.get("fresh"):
            return self.cache[key]
        if not is_bounded(argv[-1]):
            raise UnsafeRequestError(f"refusing an unbounded /data request: {argv[-1]}")
        body = request_body(request, self.environment, self.publish_dir)
        check_write(
            str(request.get("method", "GET")),
            expand(str(request["path"]), self.environment),
            body,
            self.environment.get("sandbox"),
        )
        captured = self._send(request, argv, body)
        # Never retry a write: an empty reply does not prove it was not applied.
        if (
            not is_write(request)
            and captured.response.status is None
            and captured.curl_exit in (0, 52, 56)
        ):
            self.retries += 1
            time.sleep(1.0)
            captured = self._send(request, argv, body)
            captured.retried = True
        if cacheable:
            self.cache[key] = captured
        return captured

    def _send(
        self, request: dict[str, Any], display_argv: list[str], body: bytes | None
    ) -> Captured:
        """Send one request, keeping the token and the expanded body in files.

        The temporary directory is private to this user (``mkdtemp`` creates it
        mode 0700) and is deleted as soon as curl returns.
        """
        with tempfile.TemporaryDirectory() as tmp:
            auth_header = AUTH_DISPLAY
            if request.get("auth") == "bearer":
                header_file = Path(tmp) / "auth-header"
                header_file.write_text(
                    f"Authorization: Bearer {self.token}\n", encoding="utf-8"
                )
                auth_header = f"@{header_file}"
            body_path = None
            if body is not None:
                body_path = Path(tmp) / "body"
                body_path.write_bytes(body)
            transfer = curl_argv(
                request,
                self.environment,
                auth_header=auth_header,
                body_path=None if body_path is None else str(body_path),
            )[3:]
            return self._execute(display_argv, transfer)

    def _execute(self, display_argv: list[str], transfer: list[str]) -> Captured:
        if self.sent >= BUDGET:
            raise BudgetExceededError(f"request budget of {BUDGET} reached")
        self.sent += 1
        with tempfile.TemporaryDirectory() as tmp:
            head, out = Path(tmp) / "headers", Path(tmp) / "body"
            argv = [
                self.curl, "-sS", "-g", "--path-as-is", "-D", str(head), "-o",
                str(out), "-w", "%{json}", "--max-time", str(TIMEOUT), "-A",
                USER_AGENT, *transfer,
            ]  # fmt: skip
            started = time.monotonic()
            # argv is a list (no shell), and every URL comes from the committed
            # manifest; see the S603 note in pyproject.toml.
            done = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
            elapsed = time.monotonic() - started
            status, headers = _parse_headers(
                head.read_text(encoding="latin-1") if head.exists() else ""
            )
            body = out.read_bytes() if out.exists() else b""
        if "--head" in display_argv:
            body = b""  # curl writes the header block to -o for HEAD
        body = redact_bytes(body, self.token)
        self._keep(body)
        time.sleep(DELAY)
        error = (
            (redact(done.stderr.strip(), self.token) or None)
            if done.returncode
            else None
        )
        return Captured(
            Response(
                status,
                {k: redact(v, self.token) for k, v in headers.items()},
                body,
                error,
                url=display_argv[-1],
            ),
            display_argv[-1],
            redact(curl_display(display_argv), self.token),
            elapsed,
            done.returncode,
            retried=False,
        )

    def _keep(self, body: bytes) -> None:
        self.evidence.mkdir(parents=True, exist_ok=True)
        target = self.evidence / f"{hashlib.sha256(body).hexdigest()[:20]}.body"
        if not target.exists():
            target.write_bytes(body)

    def curl_version(self) -> str:
        """Return the curl version line, e.g. ``curl 8.4.0``."""
        done = subprocess.run(  # noqa: S603 -- fixed argv, no shell
            [self.curl, "--version"], capture_output=True, text=True, check=False
        )
        lines = [line for line in done.stdout.splitlines() if line.startswith("curl ")]
        return lines[0].split(" (")[0] if lines else "unknown"
```

Delete the module-level `_curl_version` function: `curl_version` replaces it.

- [ ] **Step 6: Implement — the setup/teardown cycle and the verdict**

Replace `_probe_results` with the two functions below. `_confirm` stays unchanged: it calls `_probe_results`, so each confirmation now re-runs the whole cycle.

```python
def _probe_results(
    probe: dict[str, Any], fetcher: Fetcher, *, fresh: bool = False
) -> list[dict[str, Any]]:
    """Run one group: setup, then its requests, then teardown.

    Teardown runs even when setup or a request fails, or raises. A setup step
    that does not return its expected status stops the group before its
    requests are sent. It becomes a result flagged ``setup_failed``, which
    makes the probe's verdict ``error``.
    """
    group = str(probe["id"])
    try:
        for entry in probe.get("setup") or []:
            captured = fetcher.capture({**entry, "fresh": True})
            if captured.response.status != int(entry["status"]):
                failed = request_result(group, entry, captured)
                failed["setup_failed"] = True
                failed["error"] = (
                    f"setup step {entry['name']!r} returned "
                    f"{captured.response.status}, expected {entry['status']}"
                )
                return [failed]
        return [
            request_result(
                group, r, fetcher.capture({**r, "fresh": fresh or r.get("fresh")})
            )
            for r in probe.get("requests") or []
        ]
    finally:
        _teardown(probe, fetcher)


def _teardown(probe: dict[str, Any], fetcher: Fetcher) -> None:
    for entry in probe.get("teardown") or []:
        captured = fetcher.capture({**entry, "fresh": True})
        if captured.response.status != int(entry["status"]):
            fetcher.teardown_failures.append(
                f"{probe['id']} / {entry['name']}: {captured.response.status}"
            )
```

In `probe_verdict`, make the first lines of the body:

```python
    if any(r.get("setup_failed") for r in results):
        return "error"
    if any(r["error"] and r["status"] is None for r in results):
        return "error"
```

Add to its `Returns:` docstring: `` ``error`` — a request failed at the transport level, or a setup step did not return its expected status. ``

- [ ] **Step 7: Implement — `run` and `cleanup`**

Replace `run` with the following. Splitting out `_run_probes` and `_run_groups` keeps every function under the complexity cap.

```python
def _run_probes(
    manifest: dict[str, Any],
    fetcher: Fetcher,
    invariants: list[dict[str, Any]],
    only: set[str] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    probes: dict[str, dict[str, Any]] = {}
    requests: list[dict[str, Any]] = []
    for probe in manifest.get("probes") or []:
        probe_id = str(probe["id"])
        if only is not None and probe_id not in only:
            continue
        if fetcher.token is None and group_needs_token(probe):
            probes[probe_id] = {"verdict": SKIPPED, "confirmations": []}
            continue
        results = _probe_results(probe, fetcher)
        linked = [i["holds"] for i in invariants if i["deviation"] == probe_id]
        verdict = probe_verdict(results, linked)
        confirmations = (
            _confirm(probe, fetcher, linked, verdict) if verdict in UNSETTLED else []
        )
        probes[probe_id] = {"verdict": verdict, "confirmations": confirmations}
        requests += results
    return probes, requests


def _run_groups(
    groups: list[dict[str, Any]],
    fetcher: Fetcher,
    judge: Callable[[list[dict[str, Any]]], str],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    states: dict[str, dict[str, Any]] = {}
    requests: list[dict[str, Any]] = []
    for group in groups:
        group_id, title = str(group["id"]), str(group.get("title", ""))
        if fetcher.token is None and group_needs_token(group):
            states[group_id] = {"title": title, "verdict": SKIPPED}
            continue
        results = _probe_results(group, fetcher)
        states[group_id] = {"title": title, "verdict": judge(results)}
        requests += results
    return states, requests


def _control_verdict(results: list[dict[str, Any]]) -> str:
    holds = all(r["observed_ok"] and r["standard_ok"] is not False for r in results)
    return "holds" if holds else "regressed"


def _observation_verdict(results: list[dict[str, Any]]) -> str:
    return "present" if all(r["observed_ok"] for r in results) else "changed"


def run(
    manifest: dict[str, Any],
    *,
    only: set[str] | None = None,
    token: str | None = None,
    fetcher: Fetcher | None = None,
) -> dict[str, Any]:
    """Execute the manifest against the live service.

    Args:
        manifest: Parsed ``probes.yaml``.
        only: Restrict to these ``D-nn`` ids (baseline and gate still run).
        token: The user's token. Without one, every probe, control and
            observation that needs it is reported ``skipped (needs token)``
            and none of its requests is sent.
        fetcher: The fetcher to send through; built from the manifest when
            omitted. Tests pass a fake.

    Returns:
        The results document written to the results file.
    """
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    fetcher = fetcher or Fetcher(environment, EVIDENCE_DIR, token=token)
    started = dt.datetime.now(dt.UTC)
    _gate(fetcher, manifest["gate"])

    baseline_requests = [
        request_result("baseline", r, fetcher.capture(r))
        for r in manifest.get("baseline") or []
    ]
    invariants = [
        _run_invariant(spec, fetcher)
        for spec in manifest.get("invariants") or []
        if only is None or spec.get("deviation") in only
    ]
    probes, probe_requests = _run_probes(manifest, fetcher, invariants, only)
    controls, control_requests = _run_groups(
        (manifest.get("controls") or []) if only is None else [],
        fetcher,
        _control_verdict,
    )
    observations, observation_requests = _run_groups(
        (manifest.get("observations") or []) if only is None else [],
        fetcher,
        _observation_verdict,
    )

    baseline = {str(r["name"]): r for r in manifest.get("baseline") or []}
    return {
        "run": {
            "started": started.isoformat(timespec="seconds"),
            "finished": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "base_url": environment["base_url"],
            "git_commit": _git_commit(),
            "curl_version": fetcher.curl_version(),
            "user_agent": USER_AGENT,
            "requests_sent": fetcher.sent,
            "empty_reply_retries": fetcher.retries,
            "writes": fetcher.token is not None,
            "teardown_failures": fetcher.teardown_failures,
        },
        "requests": [
            *baseline_requests,
            *probe_requests,
            *control_requests,
            *observation_requests,
        ],
        "probes": probes,
        "controls": controls,
        "observations": observations,
        "invariants": invariants,
        "schema": validate_payloads(list(fetcher.cache.values())),
        "latency": sample_latency(fetcher, baseline),
    }


def _artefacts(document: object, key: str) -> list[dict[str, Any]]:
    """Narrow a decoded structure listing to its artefacts of one type."""
    data = document.get("data") if isinstance(document, dict) else None
    listed = data.get(key) if isinstance(data, dict) else None
    if not isinstance(listed, list):
        return []
    return [
        a
        for a in listed
        if isinstance(a, dict)
        and isinstance(a.get("id"), str)
        and isinstance(a.get("version"), str)
    ]


def cleanup(fetcher: Fetcher) -> list[str]:
    """Delete every structure left under the sandbox agency.

    Visits :data:`CLEANUP_ORDER`, so nothing is deleted while something else
    still references it. Each listing names the agency, because a full
    wildcard can be blocked by the gateway (D-55). Running it twice is safe:
    the second run finds nothing.

    Args:
        fetcher: A fetcher holding the user's token.

    Returns:
        One ``path -> status`` line per DELETE sent.

    Raises:
        ValueError: If the environment defines no ``sandbox``.
        MissingTokenError: If the fetcher holds no token.
    """
    sandbox = fetcher.environment.get("sandbox")
    if not sandbox:
        raise ValueError("probes.yaml: the environment block defines no sandbox")
    deleted: list[str] = []
    for artefact_type, key in CLEANUP_ORDER:
        listing = fetcher.capture(
            {
                "name": f"cleanup — list {artefact_type}",
                "path": f"/structure/{artefact_type}/{sandbox}",
                "auth": "bearer",
            }
        )
        if listing.response.status != 200:
            continue
        for artefact in _artefacts(listing.response.json(), key):
            if artefact.get("agencyID") != sandbox:
                continue
            path = (
                f"/structure/{artefact_type}/{sandbox}/"
                f"{artefact['id']}/{artefact['version']}"
            )
            done = fetcher.capture(
                {
                    "name": f"cleanup — delete {path}",
                    "path": path,
                    "method": "DELETE",
                    "auth": "bearer",
                }
            )
            deleted.append(f"{path} -> {done.response.status}")
    return deleted
```

- [ ] **Step 8: Implement — paths and `main`**

Replace `results_path`, `report_path` and `main` with:

```python
def results_path(date: str, *, writes: bool = False) -> Path:
    """Where the results file for a run date lives.

    A writes run gets a ``-writes`` suffix, so a read-only run on the same day
    does not overwrite its evidence.
    """
    suffix = "-writes" if writes else ""
    return REPORTS_DIR / f"xcore-api-results-{date}{suffix}.json"


def report_path(date: str, *, writes: bool = False) -> Path:
    """Where the issue report for a run date lives."""
    suffix = "-writes" if writes else ""
    return REPORTS_DIR / f"xcore-api-issues-{date}{suffix}.md"


def _run(date: str, only: str | None, token: str | None, *, writes: bool) -> int:
    results = run(
        load_manifest(), only=set(only.split(",")) if only else None, token=token
    )
    target = results_path(date, writes=writes)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(results, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    verdicts = [p["verdict"] for p in results["probes"].values()]
    summary = {v: verdicts.count(v) for v in sorted(set(verdicts))}
    print(
        f"Wrote {target.relative_to(REPO_ROOT)}: "
        f"{results['run']['requests_sent']} requests; verdicts {summary}"
    )
    if results["run"]["teardown_failures"]:
        print(
            "warning: teardown failed for "
            + "; ".join(results["run"]["teardown_failures"])
            + ". Run `make api-probe-cleanup`.",
            file=sys.stderr,
        )
    return 0


def _report(date: str, *, writes: bool) -> int:
    from _probe_report import render  # deferred: only `report` needs it

    results = json.loads(results_path(date, writes=writes).read_text(encoding="utf-8"))
    headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))
    target = report_path(date, writes=writes)
    target.write_text(
        render(results, load_manifest(), headings), encoding="utf-8", newline="\n"
    )
    print(f"Wrote {target.relative_to(REPO_ROOT)}")
    return 0


def _cleanup(token: str | None) -> int:
    environment = {str(k): str(v) for k, v in load_manifest()["environment"].items()}
    lines = cleanup(Fetcher(environment, EVIDENCE_DIR, token=token))
    for line in lines:
        print(line)
    sandbox = environment["sandbox"]
    print(f"cleanup: {len(lines)} DELETE requests sent under {sandbox}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``api-probe`` make targets.

    Args:
        argv: Command-line arguments; ``sys.argv[1:]`` when omitted.

    Returns:
        A process exit status: ``2`` when a token is needed and absent.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "report", "cleanup"))
    parser.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument("--only", help="comma-separated D-nn ids to run")
    parser.add_argument(
        "--writes",
        action="store_true",
        help=f"also send writes and authenticated requests (needs {CREDENTIAL_ENV})",
    )
    args = parser.parse_args(argv)
    if args.command == "report":
        return _report(args.date, writes=args.writes)
    needs_credential = args.writes or args.command == "cleanup"
    credential = (
        (os.environ.get(CREDENTIAL_ENV, "").strip() or None)
        if needs_credential
        else None
    )
    if needs_credential and credential is None:
        print(
            f"error: `{args.command}{' --writes' if args.writes else ''}` needs a "
            f"token. Set {CREDENTIAL_ENV} in your shell; never write it to a file "
            "in this repository.",
            file=sys.stderr,
        )
        return 2
    if args.command == "cleanup":
        return _cleanup(credential)
    return _run(args.date, args.only, credential, writes=args.writes)
```

- [ ] **Step 9: Run the tests to verify they pass**

Run: `uv run --group spec python -m pytest tests/test_run_api_probes.py tests/test_probe_invariants.py tests/test_probe_report.py -v`
Expected: all pass.

- [ ] **Step 10: Lint, type-check, commit**

```bash
uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests
uv run --group spec python -m mypy
git add scripts/run_api_probes.py tests/test_run_api_probes.py tests/fixtures/fxtr_probes.py
git commit -F - <<'EOF'
chore(probes): send gated, sandboxed writes from the probe runner

Without --writes the runner sends no write and no authenticated request,
and reports those probes "skipped (needs token)". With it, the token comes
from XCORE_TOKEN and reaches curl only through a temporary header file;
every write passes the sandbox guard; a probe runs setup, requests and
teardown (teardown always), and a confirmation re-runs the whole cycle.
Authenticated requests are never cached, writes are never retried, and the
token is redacted from everything recorded. `cleanup` deletes what a broken
run leaves under the sandbox agency.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 4: The report knows about skipped probes

**Files:**
- Modify: `scripts/_probe_report.py` (import; `VERDICTS`; `HOW_TO_REPRODUCE` first paragraph; `_summary`)
- Test: `tests/test_probe_report.py`

**Interfaces:**
- Consumes: `SKIPPED` from `_probe_manifest` (Task 2).
- Produces: report text containing `Not run without a token: N (`make api-probe-writes`).` A skipped probe is excluded from the "N of M reproduced" count.

- [ ] **Step 1: Write the failing test**

Append to `class TestRender` in `tests/test_probe_report.py`, and add `from _probe_manifest import SKIPPED` to the imports:

```python
    def test_render_counts_skipped_probes_apart(self) -> None:
        results = _results()
        results["probes"]["D-02"] = {"verdict": SKIPPED, "confirmations": []}
        manifest = {
            **MANIFEST,
            "probes": [
                *MANIFEST["probes"],
                {
                    "id": "D-02",
                    "report": {"summary": "A write breaks."},
                    "requests": [
                        {
                            "name": "deviation — write",
                            "path": "/structure",
                            "method": "POST",
                            "standard": {"basis": "normative", "rule": "it conforms"},
                        }
                    ],
                },
            ],
        }
        headings = {**HEADINGS, "D-02": ("a write breaks", "breaking")}
        report = render(results, manifest, headings)
        assert "1 of 1 registered issues reproduced on this run." in report
        assert "Not run without a token: 1 (`make api-probe-writes`)." in report
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --group spec python -m pytest tests/test_probe_report.py -v`
Expected: `test_render_counts_skipped_probes_apart` FAILS. The first assertion fails because the summary counts D-02 as an unreproduced issue.

- [ ] **Step 3: Implement**

In `scripts/_probe_report.py`:

- Change the import to `from _probe_manifest import SKIPPED, describe_block`.
- Add to `VERDICTS`: `SKIPPED: "skipped — needs a token (`make api-probe-writes`)",`
- Replace the first paragraph of `HOW_TO_REPRODUCE` (from "Every request is a plain" up to the first blank line) with:

```
Read requests are plain, anonymous `GET`s (or `HEAD`/`OPTIONS`) — no
credentials. Write probes (`POST`, `PUT`, `PATCH`, `DELETE`) need a bearer token,
run only with `make api-probe-writes`, and touch nothing outside the sandbox
agency. Their commands show the token as `***` and read the body from the
committed file under `docs/api/examples/publish/`, where `{sandbox}` stands for
the sandbox agency id. The service is reachable only from the World Bank
network; off it, every path answers `404`.
```

- In `_summary`, replace the lines from `total = len(verdicts)` through the end of the `lines += [...]` sentence (up to `"further passes before it is reported.",`) with:

```python
    skipped = sum(1 for v in verdicts.values() if v == SKIPPED)
    assessed = {k: v for k, v in verdicts.items() if v != SKIPPED}
    total = len(assessed)
    reproduced = sum(1 for v in assessed.values() if v in ("reproduced", "changed"))
    lines += [
        "",
        f"{reproduced} of {total} registered issues reproduced on this run"
        + (
            "; "
            + ", ".join(
                f"{k} {v}"
                for k, v in sorted(assessed.items())
                if v not in ("reproduced", "changed")
            )
            if reproduced < total
            else ""
        )
        + "."
        + (
            f" Not run without a token: {skipped} (`make api-probe-writes`)."
            if skipped
            else ""
        )
        + " Any verdict other than a plain reproduction is re-checked on two "
        "further passes before it is reported.",
```

Keep the lines that follow (`"",`, `"### Where to start",`, …) unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --group spec python -m pytest tests/test_probe_report.py -v`
Expected: all pass.

- [ ] **Step 5: Lint, type-check, commit**

```bash
uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests
uv run --group spec python -m mypy
git add scripts/_probe_report.py tests/test_probe_report.py
git commit -F - <<'EOF'
chore(probes): report probes skipped for want of a token

A read-only run lists write probes as skipped rather than counting them as
unreproduced issues, and the reproduction notes say how write commands
show the token and the body.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 5: Collections carry bodies, bearer auth and scaffolding

**Files:**
- Modify: `scripts/_collection_tree.py`, `scripts/build_insomnia.py`, `scripts/build_postman.py`
- Modify: `docs/api/probes.yaml` (header comment lines 16-43; `environment` block)
- Regenerate: `docs/api/insomnia/py-xcore-deviations.insomnia_v4.json`, `docs/api/postman/py-xcore-deviations.postman_collection.json`
- Refresh: `docs/api/manifest.json`
- Test: `tests/test_insomnia_collection.py`, `tests/test_postman_collection.py`

**Interfaces:**
- Consumes: `PUBLISH_DIR`, `METHODS`, `AUTH_MODES`, `body_text`, `content_type`, `group_requests`, `is_write`, `needs_token`, `request_body`, `expand`, `scaffold_problems` (Task 2); `check_write`, `PROTECTED_AGENCIES` (Task 1); `write_manifest`, `WRITE_HEADINGS` (Task 3); the `publish_dir` fixture (Task 2).
- Produces:
  - `_collection_tree.CREDENTIAL_VARIABLE: str` (`"token"`)
  - `_collection_tree.SCAFFOLD_NOTE: str`
  - `_collection_tree.tool_environment(manifest) -> dict[str, str]`
  - `Leaf.body: str | None`
  - `build_tree(manifest, headings, *, publish_dir: Path = PUBLISH_DIR)`
  - `build_insomnia.build_collection(manifest, headings, *, publish_dir=PUBLISH_DIR)`
  - `build_postman.build_collection(manifest, headings, *, publish_dir=PUBLISH_DIR)`

- [ ] **Step 1: Write the failing tests — Insomnia**

In `tests/test_insomnia_collection.py`:

Add the imports:

```python
from pathlib import Path

from _probe_manifest import (
    AUTH_MODES,
    METHODS,
    block_problems,
    expand,
    group_requests,
    is_write,
    needs_token,
    request_body,
    scaffold_problems,
)
from _sandbox import PROTECTED_AGENCIES, check_write
from tests.fixtures.fxtr_probes import WRITE_HEADINGS, write_manifest
```

They replace the existing `from _probe_manifest import METHODS, block_problems`.

In `class TestManifestStructure`, replace `test_every_manifest_method_is_read_only` with:

```python
def _every_group(self, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        *manifest["probes"],
        *manifest["controls"],
        *manifest["observations"],
    ]


def test_every_manifest_method_is_known(self, manifest: dict[str, Any]) -> None:
    methods = {
        str(r.get("method", "GET"))
        for group in self._every_group(manifest)
        for r in group_requests(group)
    }
    assert methods <= METHODS


def test_every_auth_value_is_known(self, manifest: dict[str, Any]) -> None:
    unknown = [
        r["name"]
        for group in self._every_group(manifest)
        for r in group_requests(group)
        if r.get("auth") is not None and r["auth"] not in AUTH_MODES
    ]
    assert not unknown


def test_baseline_and_gate_are_anonymous_reads(self, manifest: dict[str, Any]) -> None:
    # They mirror `make contract` (LIVE_CASES) and run on every pass.
    entries = [manifest["gate"], *manifest["baseline"]]
    assert not [e["name"] for e in entries if needs_token(e)]


def test_no_invariant_needs_a_token(self, manifest: dict[str, Any]) -> None:
    # Token-needing invariants are not supported yet (spec §4.2, slice 1).
    offenders = [
        spec["id"]
        for spec in manifest["invariants"]
        if any(needs_token(r) for r in spec.get("requests") or [])
    ]
    assert not offenders


def test_every_setup_and_teardown_entry_is_sound(
    self, manifest: dict[str, Any]
) -> None:
    problems = [
        problem
        for group in self._every_group(manifest)
        for stage in ("setup", "teardown")
        for entry in group.get(stage) or []
        for problem in scaffold_problems(f"{group['id']} / {stage}", entry)
    ]
    assert not problems, "\n".join(problems)


def test_the_sandbox_is_not_a_protected_agency(self, manifest: dict[str, Any]) -> None:
    sandbox = manifest["environment"]["sandbox"]
    assert sandbox and sandbox not in PROTECTED_AGENCIES


def test_every_write_stays_inside_the_sandbox(self, manifest: dict[str, Any]) -> None:
    # The runner refuses these at send time; this refuses them offline.
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    for group in self._every_group(manifest):
        for request in filter(is_write, group_requests(group)):
            check_write(
                str(request["method"]),
                expand(str(request["path"]), environment),
                request_body(request, environment),
                environment["sandbox"],
            )
```

In `class TestRequestSettings`, replace `test_only_read_only_methods_are_used` with:

```python
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_only_known_methods_are_used(
    self, requests: list[dict[str, Any]], method: str
) -> None:
    assert {r["method"] for r in requests} <= METHODS
    assert method in {r["method"] for r in requests}


def test_the_token_variable_is_committed_empty(
    self, collection: dict[str, Any]
) -> None:
    environment = next(
        r for r in collection["resources"] if r["_type"] == "environment"
    )["data"]
    assert "token" in environment
    assert not environment["token"]
```

Append a new class:

```python
class TestWriteRequests:
    @pytest.fixture
    def write_collection(
        self, builder: ModuleType, publish_dir: Path
    ) -> list[dict[str, Any]]:
        built: dict[str, Any] = builder.build_collection(
            write_manifest(), WRITE_HEADINGS, publish_dir=publish_dir
        )
        return built["resources"]

    def _requests(self, resources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # The synthetic manifest carries a gate, which leads the baseline folder.
        return [r for r in resources if r["_type"] == "request" and r["name"] != "gate"]

    def test_scaffolding_surrounds_the_probe_requests(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        names = [r["name"] for r in self._requests(write_collection)]
        assert names == [
            "setup — create the codelist",
            "deviation — replace it",
            "teardown — delete the codelist",
        ]

    def test_a_body_is_sent_with_tool_variables(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        body = self._requests(write_collection)[1]["body"]
        assert body == {
            "mimeType": "application/vnd.sdmx.structure+xml;version=3.0.0",
            "text": '<str:Codelist agencyID="{{ _.sandbox }}" id="PROBE_CL" '
            'version="1.0.0-draft"/>\n',
        }

    def test_bearer_auth_reads_the_token_variable(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        auth = self._requests(write_collection)[1]["authentication"]
        assert (auth["type"], auth["token"]) == ("bearer", "{{ _.token }}")

    def test_a_read_carries_no_authentication(
        self, requests: list[dict[str, Any]]
    ) -> None:
        assert all(r["authentication"] == {} for r in requests)

    def test_the_probe_folder_says_how_to_clean_up(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        folder = next(r for r in write_collection if r["name"].startswith("D-01"))
        assert "make api-probe-cleanup" in folder["description"]
```

- [ ] **Step 2: Write the failing tests — Postman**

In `tests/test_postman_collection.py`:

Add `from pathlib import Path`. Add `from _probe_manifest import METHODS` beside the existing `_probe_manifest` import, and `from tests.fixtures.fxtr_probes import WRITE_HEADINGS, write_manifest`. Replace `test_only_read_only_methods_are_used` with:

```python
def test_only_known_methods_are_used(self, items: list[dict[str, Any]]) -> None:
    assert {i["request"]["method"] for i in items} <= METHODS


def test_the_token_variable_is_committed_empty(
    self, collection: dict[str, Any]
) -> None:
    variables = {v["key"]: v["value"] for v in collection["variable"]}
    assert "token" in variables
    assert not variables["token"]
```

Append:

```python
class TestWriteRequests:
    @pytest.fixture
    def write_items(self, publish_dir: Path) -> list[dict[str, Any]]:
        built = build_postman.build_collection(
            write_manifest(), WRITE_HEADINGS, publish_dir=publish_dir
        )
        # The synthetic manifest carries a gate, which leads the baseline folder.
        return [i for i in _items(built["item"]) if i["name"] != "gate"]

    def test_scaffolding_surrounds_the_probe_requests(
        self, write_items: list[dict[str, Any]]
    ) -> None:
        assert [i["name"] for i in write_items] == [
            "setup — create the codelist",
            "deviation — replace it",
            "teardown — delete the codelist",
        ]

    def test_a_body_is_sent_raw_with_tool_variables(
        self, write_items: list[dict[str, Any]]
    ) -> None:
        body = write_items[1]["request"]["body"]
        assert body["mode"] == "raw"
        assert body["raw"] == (
            '<str:Codelist agencyID="{{sandbox}}" id="PROBE_CL" '
            'version="1.0.0-draft"/>\n'
        )
        assert body["options"] == {"raw": {"language": "xml"}}

    def test_bearer_auth_reads_the_token_variable(
        self, write_items: list[dict[str, Any]]
    ) -> None:
        assert write_items[1]["request"]["auth"] == {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}],
        }
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run --group spec python -m pytest tests/test_insomnia_collection.py tests/test_postman_collection.py -v`
Expected: FAIL. `TestWriteRequests` fails with `TypeError: build_collection() got an unexpected keyword argument 'publish_dir'`; the token-variable tests and `test_the_sandbox_is_not_a_protected_agency` fail with `KeyError`.

- [ ] **Step 4: Implement — the tree**

In `scripts/_collection_tree.py`:

Extend the imports:

```python
from pathlib import Path

from _probe_manifest import (
    JS_PREAMBLE,
    PUBLISH_DIR,
    body_text,
    curl_argv,
    curl_display,
    describe_block,
    js_test,
)
```

Replace the sentence `The service needs no authentication.` in `COLLECTION_DESCRIPTION` with:

```
Read requests need no authentication. Write probes -- the folders with setup
and teardown requests -- need a bearer token: put yours in the `token`
environment variable. Never commit it, and never share an exported environment
that holds it. They only ever touch the sandbox agency (the `sandbox`
variable).
```

After `COLLECTION_DESCRIPTION`, add:

```python
#: The collection variable bearer auth reads. Committed empty: each user sets
#: their own token locally.
CREDENTIAL_VARIABLE: Final[str] = "token"

SCAFFOLD_NOTE: Final[str] = """\
Run this folder in order. The setup requests create fixtures in the sandbox
agency and the teardown requests remove them; all of them need your token in
the `token` variable. If a run stops part-way, `make api-probe-cleanup` deletes
anything left under the sandbox agency."""


def tool_environment(manifest: dict[str, Any]) -> dict[str, str]:
    """The variables a collection declares: the manifest's, plus an empty token.

    Args:
        manifest: Parsed ``probes.yaml``.

    Returns:
        Variable name to committed value.
    """
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    return {**environment, CREDENTIAL_VARIABLE: ""}
```

Add a field to `Leaf`, after `scope: str`, and document it in the class docstring (`body: The request body as committed, placeholders unexpanded, or None.`):

```python
    body: str | None = None
```

Replace `_leaf` with the following and add the two helpers after it:

```python
def _leaf(
    request: dict[str, Any],
    owner: str,
    scope: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> Leaf:
    standard = request.get("standard") or {}
    lines = [f"Expected: {request.get('expect', '')}"]
    if standard.get("basis") not in (None, "none"):
        rule = standard.get("rule") or describe_block(standard)
        lines.append(f"SDMX requires ({standard['basis']}): {rule}")
    lines.append(f"curl: {curl_display(curl_argv(request, environment))}")
    test = js_test(_label(owner, request), standard)
    return Leaf(
        name=str(request["name"]),
        description="\n\n".join(lines),
        request=request,
        script=JS_PREAMBLE + test if test else "",
        scope=scope,
        body=body_text(request, publish_dir),
    )


def _scaffold_leaf(
    entry: dict[str, Any],
    stage: str,
    scope: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> Leaf:
    test = js_test(f"[{stage}] returns {entry['status']}", {"status": entry["status"]})
    description = (
        f"Scaffolding ({stage}): expected status {entry['status']}.\n\n"
        f"curl: {curl_display(curl_argv(entry, environment))}"
    )
    return Leaf(
        name=f"{stage} — {entry['name']}",
        description=description,
        request=entry,
        script=JS_PREAMBLE + test,
        scope=scope,
        body=body_text(entry, publish_dir),
    )


def _group_leaves(
    group: dict[str, Any],
    owner: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> list[Folder | Leaf]:
    scope = str(group["id"])
    return [
        *(
            _scaffold_leaf(e, "setup", scope, environment, publish_dir)
            for e in group.get("setup") or []
        ),
        *(
            _leaf(r, owner, scope, environment, publish_dir)
            for r in group.get("requests") or []
        ),
        *(
            _scaffold_leaf(e, "teardown", scope, environment, publish_dir)
            for e in group.get("teardown") or []
        ),
    ]
```

In `_probe_description`, before the `return`, add:

```python
    if probe.get("setup") or probe.get("teardown"):
        parts.append(SCAFFOLD_NOTE)
```

Thread `publish_dir: Path` through the builders of the tree:

- `_baseline(manifest, environment, publish_dir)`: pass `publish_dir` as the last argument of both `_leaf(...)` calls.
- `_severities(probes, headings, environment, publish_dir)`: replace `child.children = [_leaf(...) ...]` with `child.children = _group_leaves(probe, owner, environment, publish_dir)`.
- `_groups(groups, name, description, environment, publish_dir)`: replace its `child.children = [...]` with `child.children = _group_leaves(group, group_id, environment, publish_dir)`. After building `text`, add `if group.get("setup") or group.get("teardown"): text += f"\n\n{SCAFFOLD_NOTE}"`.
- `_invariants(manifest, environment, publish_dir)`: pass `publish_dir` to `_leaf`.
- `build_tree(manifest, headings, *, publish_dir: Path = PUBLISH_DIR)`: pass `publish_dir` to all four, and add `publish_dir: The folder request bodies are read from.` to its `Args:`.

- [ ] **Step 5: Implement — Insomnia**

In `scripts/build_insomnia.py`:

- Import `tool_environment` from `_collection_tree`, and `PUBLISH_DIR` and `content_type` from `_probe_manifest` (`Path` is already imported).
- After `EXPORT_DATE`, add the template bearer auth reads. It is named without "token" so ruff's `S105` stays quiet: it is a template variable, not a secret.

```python
#: What bearer auth sends: Insomnia fills it from the environment's `token`
#: variable, which is committed empty.
CREDENTIAL_TEMPLATE: Final[str] = "{{ _.token }}"
```

- In `_request_resource`, before `return {`, add:

```python
    body: dict[str, Any] = {}
    if leaf.body is not None:
        body = {
            "mimeType": content_type(request) or "text/plain",
            "text": _expand(leaf.body, environment),
        }
    authentication: dict[str, Any] = {}
    if request.get("auth") == "bearer":
        authentication = {
            "type": "bearer",
            "token": CREDENTIAL_TEMPLATE,
            "prefix": "",
            "disabled": False,
        }
```

  Then change `"body": {},` to `"body": body,` and `"authentication": {},` to `"authentication": authentication,`.
- In `build_collection`, add `*, publish_dir: Path = PUBLISH_DIR` to the signature and document it. Replace the `environment = ...` line with `environment = tool_environment(manifest)`, and call `build_tree(manifest, headings, publish_dir=publish_dir)`.
- In `main`, write with `OUTPUT_PATH.write_text(render(collection), encoding="utf-8", newline="\n")`.

- [ ] **Step 6: Implement — Postman**

In `scripts/build_postman.py`:

- Import `tool_environment` from `_collection_tree`, and `PUBLISH_DIR` and `content_type` from `_probe_manifest`.
- Add:

```python
def _language(media_type: str | None) -> str:
    lowered = (media_type or "").lower()
    if "json" in lowered:
        return "json"
    return "xml" if "xml" in lowered else "text"
```

- In `_item`, after the `item` dict is built and before `if leaf.script:`, add:

```python
    if leaf.body is not None:
        item["request"]["body"] = {
            "mode": "raw",
            "raw": _expand(leaf.body, environment),
            "options": {"raw": {"language": _language(content_type(request))}},
        }
    if request.get("auth") == "bearer":
        item["request"]["auth"] = {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}],
        }
```

- In `build_collection`, add `*, publish_dir: Path = PUBLISH_DIR`, use `environment = tool_environment(manifest)`, and pass `publish_dir=publish_dir` to `build_tree`.
- In `main`, write with `newline="\n"`.

- [ ] **Step 7: Document the keys and add the sandbox to `probes.yaml`**

In `docs/api/probes.yaml`, replace the `#   method …` line (line 22) with:

```
#   method    optional, default GET. GET, HEAD, OPTIONS, and the writes POST,
#             PUT, PATCH, DELETE. A write is sent only by `make
#             api-probe-writes`, with XCORE_TOKEN, and only when every agency
#             it names is {sandbox} (scripts/_sandbox.py refuses anything else).
#   body      optional; a file in docs/api/examples/publish/, sent as the body.
#             {name} placeholders inside it expand like the path's. Set its
#             Content-Type in `headers`. Printed commands read the committed
#             file, so {sandbox} must be replaced by hand there.
#   auth      optional; `bearer` sends Authorization: Bearer <XCORE_TOKEN>,
#             shown as `Bearer ***` everywhere it is printed or committed.
```

Replace the line `# Probe keys: \`id\`, \`report\` (what the developer report says: summary,` and the line after it with:

```
# Probe keys: `id`, `report` (what the developer report says: summary,
# requires, refs, impact, fix), `requests`, optional `note`, and optional
# `setup` / `teardown`: request lists run before and after `requests`
# (teardown always, even after a failure). Each entry needs `name`, `path` and
# the expected `status`, takes `method`, `body`, `auth` and `headers`, and
# carries no observed/standard block -- it is scaffolding, not evidence. A probe
# that needs a token is reported "skipped (needs token)" by `make api-probe`.
```

At the end of the `environment:` block (after `population: …`), add:

```yaml
  # The agency write probes create, change and delete artefacts under. Every
  # write must name it and nothing else, and it may never be TN1, WB.DEC or
  # SDMX. `make api-probe-cleanup` deletes anything left under it.
  sandbox: PYXCORE_TEST
```

- [ ] **Step 8: Run the tests to verify they pass, except the stale-collection checks**

Run: `uv run --group spec python -m pytest tests/test_insomnia_collection.py tests/test_postman_collection.py -v`
Expected: everything passes except `test_committed_file_matches_a_fresh_build` (both files) and the two `test_the_token_variable_is_committed_empty`. Those read the committed collections, which Step 9 regenerates.

- [ ] **Step 9: Regenerate the collections**

```bash
uv run --group spec python scripts/build_insomnia.py
uv run --group spec python scripts/build_postman.py
uv run --group spec python -m pytest tests/test_insomnia_collection.py tests/test_postman_collection.py -v
```

Expected: both builds print `Wrote …`, and all tests pass.

- [ ] **Step 10: Refresh the Connect manifest checksums**

Don't run `make api-manifest` on this machine. On 2026-11-04, rsconnect run here recorded the root virtualenv's Python 3.13.12, a Windows locale and a wrong `requirements.txt` checksum, instead of the committed Python 3.11.9 and `en_US.UTF-8`; that would change the Python Connect deploys with. This task changes only existing files under `docs/api/`, so refreshing their checksums is exactly what a correct regeneration would produce:

```bash
uv run python docs/api/_manifest.py | sed -n 's/.*checksum is stale: .* (\([0-9a-f]\{32\}\) != \([0-9a-f]\{32\}\))$/\1 \2/p' | while read old new; do sed -i "s/$old/$new/" docs/api/manifest.json; done
uv run python docs/api/_manifest.py
git diff --stat docs/api/manifest.json
```

Expected: the last check prints `OK - …manifest.json matches 34 deployed files`, and the diff touches only checksum lines (3 or so). If `_manifest.py` reports `not listed` or `listed but missing`, stop: a file was added or removed under `docs/api/`, which this procedure does not handle. Report it rather than editing the file list by hand.

- [ ] **Step 11: Lint, type-check, full suite, commit**

```bash
uv run python -m ruff check --fix scripts tests && uv run python -m ruff format scripts tests
uv run --group spec python -m mypy
uv run --group spec python -m pytest -m "not integration" -q
git add scripts/_collection_tree.py scripts/build_insomnia.py scripts/build_postman.py tests/test_insomnia_collection.py tests/test_postman_collection.py docs/api/probes.yaml docs/api/insomnia docs/api/postman docs/api/manifest.json
git commit -F - <<'EOF'
chore(probes): carry bodies, bearer auth and scaffolding into the collections

Write probes appear in Insomnia and Postman with their body (placeholders
as tool variables), bearer auth reading a `token` variable committed
empty, and their setup and teardown requests around them. probes.yaml
documents the new keys and declares the sandbox agency, and new manifest
rules refuse an unknown method or auth, a token-needing baseline or
invariant, unsound scaffolding, and any write outside the sandbox.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

### Task 6: Make targets, the `writes` marker and the docs

**Files:**
- Modify: `Makefile` (`.PHONY`; `contract`; new `api-probe-writes`, `api-probe-cleanup`)
- Modify: `pyproject.toml` (`markers`)
- Modify: `CLAUDE.md` (Key Commands)
- Modify: `docs/testing/api-test-plan.md` (new §5 K; §8.2)
- Modify: `docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md` (cleanup command name; `contract-write` timing)

**Interfaces:**
- Consumes: `run_api_probes.py run --writes | report --writes | cleanup` (Task 3).
- Produces: `make api-probe-writes`, `make api-probe-cleanup`, the `writes` pytest marker, and `make contract` excluding `writes`.

- [ ] **Step 1: Register the marker and confirm `--strict-markers` accepts it**

In `pyproject.toml`, add to `markers` after the `integration` line:

```toml
    "writes: tests that change the live QA service; need XCORE_TOKEN, never run by `make contract`",
```

Run: `uv run --group spec python -m pytest -m "integration and not writes" --collect-only -q | tail -3`
Expected: the integration tests collect with no `PytestUnknownMarkWarning` and no error. The count matches `-m integration`, because no test carries `writes` yet.

- [ ] **Step 2: Add the make targets**

In `Makefile`, add `api-probe-writes api-probe-cleanup` to `.PHONY` after `api-probe`. Change the `contract` recipe line to:

```make
	uv run --group spec python -m pytest -m "integration and not writes" -v
```

After the `api-probe` target, add:

```make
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
```

Recipe lines must start with a tab. Check with `grep -nP "^\t" Makefile | grep api-probe`.

- [ ] **Step 3: Verify the commands refuse to start without a token**

```bash
env -u XCORE_TOKEN uv run --group spec python scripts/run_api_probes.py run --writes; echo "exit=$?"
env -u XCORE_TOKEN uv run --group spec python scripts/run_api_probes.py cleanup; echo "exit=$?"
```

Expected: both print `error: … needs a token. Set XCORE_TOKEN …` and `exit=2`. Neither sends a request.

- [ ] **Step 4: Update CLAUDE.md**

In `CLAUDE.md` → Key Commands, change the `make contract` bullet's parenthesis to `(needs network; deliberately **not** part of \`check\`; never runs \`writes\` tests)`. After the `make api-probe` bullet, add:

```markdown
- `make api-probe-writes` — the same, plus every write and authenticated probe,
  inside the sandbox agency only (needs `XCORE_TOKEN` in your shell; results get
  a `-writes` suffix)
- `make api-probe-cleanup` — delete anything write probes left under the
  sandbox agency (needs `XCORE_TOKEN`)
```

- [ ] **Step 5: Add the write surface to the test plan**

In `docs/testing/api-test-plan.md`, insert before the `---` that precedes `## 6. Deviation coverage`:

```markdown
### K. Write surface (Stage 2 of the write design — open)

Probed only by `make api-probe-writes` (needs `XCORE_TOKEN`), inside the
sandbox agency (`sandbox` in `probes.yaml`'s environment: `PYXCORE_TEST`). Each
group below is one slice of
`docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md` §4.2, and
lands in one commit with its probes, examples, register entries and spec.

| ID | Check | D | Lanes | Status |
|---|---|---|---|---|
| API-WSAFE-01 | Write tooling: sandbox guard, token gating, teardown, redaction | — | runner | done — `tests/test_sandbox.py`, `tests/test_run_api_probes.py` |
| API-AUTH-01 | A write with no token | — | C, D | open |
| API-AUTH-02 | A write with a malformed token | — | C, D | open |
| API-AUTH-03 | A write with a wrong token | — | C, D | open |
| API-AUTH-04 | A read with a valid token, compared with the anonymous read | — | C, D | open |
| API-AUTH-05 | A read with a bad token | — | C, D | open |
| API-SMAINT-01 | Bulk `POST /structure`: status and submit-result shape | — | C, D | open |
| API-SMAINT-02 | `POST /structure/{artefactType}` | — | C, D | open |
| API-SMAINT-03 | Accepted structure formats | — | C, D | open |
| API-SMAINT-04 | Missing references → `409` | — | C, D | open |
| API-SMAINT-05 | `PUT` replaces an artefact in full | — | C, D | open |
| API-SMAINT-06 | `isPartial` item-scheme update | — | C, D | open |
| API-SMAINT-07 | Versioning violation → `409` | — | C, D | open |
| API-SMAINT-08 | Resource type that does not match the body → `422` | — | C, D | open |
| API-SMAINT-09 | `PATCH` | D-45 | C, D | open |
| API-SMAINT-10 | `DELETE` an artefact | — | C, D | open |
| API-SMAINT-11 | `DELETE` an item | — | C, D | open |
| API-SMAINT-12 | `DELETE` a referenced artefact → `409` | — | C, D | open |
| API-SMAINT-13 | `DELETE` a stable artefact | — | C, D | open |
| API-DMAINT-01 | Where data is written; first load | — | C, D | open |
| API-DMAINT-02 | Accepted data formats | — | C, D | open |
| API-DMAINT-03 | Append | — | C, D | open |
| API-DMAINT-04 | Replace | — | C, D | open |
| API-DMAINT-05 | Delete | — | C, D | open |
| API-WEFFECT-01 | A structure write shows in `/structure` | — | C, D | open |
| API-WEFFECT-02 | A data write shows in `/data` and `/availability` | — | C, D | open |
| API-WEFFECT-03 | `updatedAfter` sees a write | — | C, D | open |
| API-WEFFECT-04 | How quickly a write becomes visible | — | D | open |
```

At the end of §8.2 "Markers and make targets — still open", add:

```markdown
The `writes` marker (2026-11-05) marks live tests that change QA. `make
contract` runs `-m "integration and not writes"`, so it never writes; `make
contract-write` arrives with the first such test (write design §4.3, slice 1).
```

- [ ] **Step 6: Align the spec with what was built**

In `docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md`:

- In §4.1 "Teardown that can succeed", change `` `--cleanup` deletes in reference order `` to `` `make api-probe-cleanup` (`run_api_probes.py cleanup`) deletes in reference order ``.
- In §4.1 "Collections", change `` `make api-probe-writes --cleanup` `` to `` `make api-probe-cleanup` ``.
- In §8, change `` `--cleanup` is idempotent `` to `` `make api-probe-cleanup` is idempotent ``.
- In §4.3, after the `make contract` bullet, add: `` - The `writes` marker and the `make contract` change land in Stage 1; `make contract-write` lands with the first write test in slice 1, since pytest exits non-zero when it collects nothing. ``

Verify nothing was missed: `grep -n -- "--cleanup" docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md` prints nothing.

- [ ] **Step 7: Full verification (what `make check` runs)**

```bash
uv run python -m ruff check . && uv run python -m ruff format --check .
uv run --group spec python -m mypy
uv run --group spec python -m openapi_spec_validator docs/api/openapi.yaml
uv run --group spec python docs/openapi/scripts/oas_lint.py docs/api/openapi.yaml --min-severity error
uv run --group spec python -m pytest -m "not integration" --cov --cov-report=term-missing -q
uv run python docs/api/_manifest.py
```

Expected: ruff `All checks passed!`; mypy `Success: no issues found`; `openapi.yaml: OK`; oas_lint `no findings`; pytest all pass with total coverage ≥ 90%; manifest `OK`.

Also prove that the read-only run still sends no write. This is offline: the gate fails first off-network, so just confirm no write is attempted. Run `uv run --group spec python -m pytest tests/test_run_api_probes.py -k "skipped or only_the_gate" -v`. Expected: pass.

- [ ] **Step 8: Commit**

```bash
git add Makefile pyproject.toml CLAUDE.md docs/testing/api-test-plan.md docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md
git commit -F - <<'EOF'
chore(probes): wire write probing into make, pytest and the test plan

`make api-probe-writes` and `make api-probe-cleanup` front the runner's
--writes and cleanup; `make contract` now excludes the new `writes` marker
so it can never change QA. The test plan lists the write surface slice by
slice, and CLAUDE.md lists the new targets.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
EOF
```

---

## Out of scope for this plan (Stage 2)

- Any request actually sent to QA with a token. Slice 1 is the first, and only with the user's go-ahead at the time.
- `tests/test_openapi_write_contract.py`, `make contract-write`, and routing its writes through `check_write`.
- `bearerAuth` in `openapi.yaml`, the security tests, `supportedSubmitMethods = ["get"]` in `_render.py`.
- New `D-nn` entries, `examples/publish/` files, the Publishing report theme, `docs/api/README.md`.
- Extending `CLEANUP_ORDER` for data, once slice 5 finds where data is written.
