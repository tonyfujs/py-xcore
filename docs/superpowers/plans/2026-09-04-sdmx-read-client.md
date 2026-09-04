# SDMX read client Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship `py_xcore` 0.2.0: a generic SDMX-REST client (`SdmxClient`) plus an xcore profile (`XcoreClient`) that pull dataflows, schemas, codelists, availability and data into pysdmx objects and pandas DataFrames, with every upstream workaround marked.

**Architecture:** pysdmx builds every URL (`DataQuery`, `StructureQuery`, `AvailabilityQuery`) and parses every payload (`read_sdmx`); a thin httpx transport sends raw path segments and maps failures to a `ServiceError` hierarchy; the client resolves a dataflow's schema first (one cached `references=descendants` call) and uses it to validate arguments and type the frame. Data travels as SDMX-CSV because pysdmx has no SDMX-JSON data reader. Availability is decoded by us because pysdmx cannot. Everything xcore-specific is a constructor default or an overridden hook in `XcoreClient`.

**Tech Stack:** Python 3.11–3.13, `pysdmx[data,json]>=1.19` (pandas 3, pyarrow, msgspec), `httpx>=0.28`, pytest + `httpx.MockTransport`, mypy `--strict`, ruff, uv.

Spec: `docs/superpowers/specs/2026-09-03-xcore-read-client-design.md`. Registers: `docs/api/DEVIATIONS.md` (`D-nn`), `docs/upstream/pysdmx-issues.md` (`P-nn`), `docs/upstream/workarounds.md`.

## Global Constraints

- `requires-python = ">=3.11,<3.14"`; CI matrix `["3.11", "3.12", "3.13"]`; local `.python-version` = `3.13`.
- Runtime dependencies exactly: `httpx>=0.28`, `pysdmx[data,json]>=1.19`. Dev group gains `pandas-stubs`. `httpx` leaves the `spec` group.
- Every workaround in `src/` carries `# WORKAROUND(<id>[, <id>]): <prose>` on the line above it; ids must exist in `docs/api/DEVIATIONS.md` or `docs/upstream/pysdmx-issues.md`.
- Exception class names end in `Error` (ruff `N818`): `ServiceError`, `ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`, `ServiceInternalError`, `ServiceUnavailableError`. (The spec wrote them without the suffix; Task 12 records the rename in the spec.)
- mypy `--strict` over `src/` and `tests/`; ruff rules from `pyproject.toml` (Google docstrings on every public function, no `print`, complexity ≤ 10, line length 88). `filterwarnings = ["error"]`: close every `httpx.Client` you open in tests; a client that made a request and is garbage-collected while open can surface as a `ResourceWarning`, which fails the run.
- Only `GET` is ever sent; path segments are never percent-encoded; `+`, `[`, `]` are encoded in the query string only.
- Public API is re-exported from `src/py_xcore/__init__.py` and listed in a sorted `__all__`; every name in `great-docs.yml` `reference.sections` must be importable from `py_xcore`.
- Conventional Commits; `docs`/`test`/`build`/`chore` never bump the version, `feat` does.
- Run tools through `uv run ... python -m <module>` as the Makefile does. `make` may be absent from Git Bash on Windows; the underlying commands are given in every step.

---

## File structure

| File | Responsibility |
|---|---|
| `src/py_xcore/errors.py` | `ServiceError` hierarchy (subclasses of pysdmx errors) |
| `src/py_xcore/_transport.py` | `encode_query`, `parse_server_message`, `error_for_status`, `Transport` (pooled httpx client, retry, status mapping) |
| `src/py_xcore/_decode.py` | bytes → `StructureMessage`, dataflow `Schema`, `PandasDataset` (incl. empty result) |
| `src/py_xcore/availability.py` | `Availability` dataclass + `parse_availability` |
| `src/py_xcore/_queries.py` | argument checks + pysdmx query objects + `render` |
| `src/py_xcore/client.py` | `SdmxClient`, `XcoreClient` |
| `src/py_xcore/__init__.py` | public re-exports |
| `tests/fixtures/fxtr_client.py` | captured payload loaders, `FakeService` (`httpx.MockTransport` handler) |
| `tests/conftest.py` | `schema`, `fake_service`, `sdmx_client`, `xcore_client` fixtures |
| `tests/test_errors.py`, `test_transport.py`, `test_decode.py`, `test_availability.py`, `test_queries.py`, `test_client.py`, `test_workarounds.py` | one test module per source module, plus the marker registry test |
| `tests/test_client_live.py` | `@pytest.mark.integration` tests against xcore QA and BIS |

Common commands (from the repository root):

```bash
uv run --group spec python -m pytest -m "not integration" -q          # offline lane
uv run --group spec python -m pytest tests/test_x.py -v               # one file
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests   # apply what ruff can fix
uv run --no-sync python -m ruff check src tests && uv run --no-sync python -m ruff format --check src tests  # what CI runs; must be clean
uv run --group spec python -m mypy                                    # strict, src + tests
```

Every "run the checks" step below formats and auto-fixes first, then requires a clean `ruff check`. The findings ruff cannot fix itself (a line over 88 characters, non-ASCII punctuation in a docstring) must be edited by hand; the code in this plan was written to avoid them.

The pre-commit hooks run ruff, ruff-format and mypy on `git commit`; a hook that reformats a file aborts the commit — re-run `git add` and commit again.

---

### Task 1: Dependencies, Python range and lockfile

**Files:**
- Modify: `pyproject.toml` (lines 7, 14–23, 47–60, 89–96)
- Create: `.python-version`
- Modify: `.github/workflows/ci.yml:69`
- Regenerate: `uv.lock`

**Interfaces:**
- Produces: an environment where `import pysdmx, pandas, pyarrow, httpx, jsonschema` works on Python 3.13 and `pandas-stubs` is available to mypy.

- [ ] **Step 1: Pin the interpreter**

```bash
uv python pin 3.13
cat .python-version
```
Expected: `3.13`.

- [ ] **Step 2: Edit `pyproject.toml`**

Replace line 7 `requires-python = ">=3.11"` with:

```toml
requires-python = ">=3.11,<3.14"
```

Replace lines 11–23 (`keywords` through `dependencies`) with:

```toml
keywords = ["sdmx", "sdmx-rest", "pysdmx", "pandas", "xcore"]
# Licence classifiers are deliberately absent: PEP 639 supersedes them with the
# SPDX `license` expression above.
classifiers = [
    "Development Status :: 3 - Alpha",
    "Intended Audience :: Developers",
    "Intended Audience :: Science/Research",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Topic :: Scientific/Engineering :: Information Analysis",
    "Topic :: Software Development :: Libraries :: Python Modules",
    "Typing :: Typed",
    "Operating System :: OS Independent",
]
# Python 3.14 is excluded on purpose: pysdmx's `data` extra pins numpy<2.3,
# which has no CPython 3.14 wheels (docs/upstream/pysdmx-issues.md, P-09).
# `json` is needed because pysdmx's SDMX-JSON structure reader imports
# jsonschema at module level even when validation is off (P-02).
dependencies = [
    "httpx>=0.28",
    "pysdmx[data,json]>=1.19",
]
```

In the `dev` group (line 47 onwards) add one entry after `"ruff>=0.16.3",`:

```toml
    # pandas ships no inline types; mypy --strict needs the stubs.
    "pandas-stubs>=2.2",
```

In the `spec` group remove the line `    "httpx>=0.28",` and the comment line `#   httpx                  — the live contract tests in \`make contract\``; httpx is now a runtime dependency.

- [ ] **Step 3: Edit the CI matrix**

In `.github/workflows/ci.yml` line 69 replace:

```yaml
        python-version: ["3.11", "3.12", "3.13", "3.14"]
```
with
```yaml
        python-version: ["3.11", "3.12", "3.13"]
```

- [ ] **Step 4: Re-lock and sync**

```bash
uv lock
uv sync --group spec
uv run python -c "import sys, pysdmx, pandas, pyarrow, httpx, jsonschema; print(sys.version.split()[0], pysdmx.__version__, pandas.__version__)"
```
Expected: a 3.13 interpreter, `1.19.x` (or newer) and `3.0.x` (or newer). If `uv sync` reports it is replacing the existing 3.14 virtual environment, that is intended.

- [ ] **Step 5: Confirm the existing suite still passes**

```bash
uv run --group spec python -m pytest -m "not integration" -q
uv run --group spec python -m mypy
```
Expected: `49 passed`, mypy `Success`.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock .python-version .github/workflows/ci.yml
git commit -m "build(deps): depend on pysdmx and httpx and support Python 3.11 to 3.13"
```

---

### Task 2: The error hierarchy

**Files:**
- Create: `src/py_xcore/errors.py`
- Test: `tests/test_errors.py`

**Interfaces:**
- Produces: `ServiceError(message: str, *, url: str, status_code: int | None = None, server_message: str | None = None)` with attributes `status_code`, `url`, `server_message`; subclasses `ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`, `ServiceInternalError`, `ServiceUnavailableError`, each also subclassing the matching `pysdmx.errors` class.

- [ ] **Step 1: Write the failing tests**

`tests/test_errors.py`:

```python
"""Tests for py_xcore.errors."""

import pytest
from pysdmx import errors as pysdmx_errors

from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnavailableError,
)


class TestServiceError:
    def test_service_error_carries_request_context(self) -> None:
        err = ServiceNotFoundError(
            "gone", url="https://x/data", status_code=404, server_message="Not Found"
        )
        assert (err.url, err.status_code, err.server_message) == (
            "https://x/data",
            404,
            "Not Found",
        )

    def test_service_error_message_includes_server_message(self) -> None:
        err = ServiceError("gone", url="https://x", server_message="Not Found")
        assert str(err) == "gone: Not Found"

    def test_service_error_message_without_server_message(self) -> None:
        err = ServiceUnavailableError("unreachable", url="https://x")
        assert str(err) == "unreachable"
        assert err.status_code is None

    @pytest.mark.parametrize(
        ("cls", "pysdmx_base"),
        [
            (ServiceNotFoundError, pysdmx_errors.NotFound),
            (ServiceBadRequestError, pysdmx_errors.Invalid),
            (ServiceNotImplementedError, pysdmx_errors.NotImplemented),
            (ServiceInternalError, pysdmx_errors.InternalError),
            (ServiceUnavailableError, pysdmx_errors.Unavailable),
        ],
    )
    def test_service_error_subclasses_both_hierarchies(self, cls, pysdmx_base) -> None:
        assert issubclass(cls, ServiceError)
        assert issubclass(cls, pysdmx_base)
        assert issubclass(cls, pysdmx_errors.PysdmxError)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_errors.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore.errors'`.

- [ ] **Step 3: Implement `src/py_xcore/errors.py`**

```python
"""Exceptions raised when an SDMX service fails a request.

Every class subclasses both :class:`ServiceError` and the matching
``pysdmx.errors`` class, so callers may catch either hierarchy.
"""

from __future__ import annotations

from pysdmx.errors import InternalError, Invalid, NotFound, PysdmxError, Unavailable
from pysdmx.errors import NotImplemented as PysdmxNotImplemented


class ServiceError(PysdmxError):
    """An HTTP-level failure reported by, or while reaching, an SDMX service.

    Attributes:
        status_code: HTTP status of the response, or ``None`` when no response
            arrived (connection errors, timeouts).
        url: The URL that was requested.
        server_message: The message the service sent, if any, as extracted by
            the tolerant parser in the transport.
    """

    def __init__(
        self,
        message: str,
        *,
        url: str,
        status_code: int | None = None,
        server_message: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.url = url
        self.server_message = server_message
        super().__init__(message, server_message)


class ServiceNotFoundError(ServiceError, NotFound):
    """The service answered ``404``."""


class ServiceBadRequestError(ServiceError, Invalid):
    """The service rejected the request (``400``, ``406``, ``431``, other 4xx)."""


class ServiceNotImplementedError(ServiceError, PysdmxNotImplemented):
    """The service answered ``501``, honestly or for an invalid enum value (D-22)."""


class ServiceInternalError(ServiceError, InternalError):
    """The service answered ``500``, an unmapped status, or an unusable success body."""


class ServiceUnavailableError(ServiceError, Unavailable):
    """The service is not reachable right now.

    Raised for connection errors and timeouts, for ``429``, ``502``, ``503``
    and ``504``, and when the retry after an empty read fails too.
    """
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_errors.py -v
uv run --no-sync python -m ruff check --fix src/py_xcore/errors.py tests/test_errors.py
uv run --group spec python -m mypy
```
Expected: 8 passed; no ruff findings; mypy `Success`.

- [ ] **Step 5: Commit**

```bash
git add src/py_xcore/errors.py tests/test_errors.py
git commit -m "feat(errors): add the ServiceError hierarchy"
```

---

### Task 3: The HTTP transport

**Files:**
- Create: `src/py_xcore/_transport.py`
- Test: `tests/test_transport.py`

**Interfaces:**
- Consumes: the `ServiceError` classes from Task 2.
- Produces: `encode_query(url: str) -> str`; `parse_server_message(body: bytes, status_code: int) -> str`; `error_for_status(status_code: int, url: str, body: bytes) -> ServiceError`; `class Transport(base_url: str, *, timeout: float = 60.0, http_client: httpx.Client | None = None)` with `.base_url`, `.get(query: str, *, accept: str | None = None) -> bytes` and `.close()`.

- [ ] **Step 1: Write the failing tests**

`tests/test_transport.py`:

```python
"""Tests for py_xcore._transport."""

from collections.abc import Callable

import httpx
import pytest

from py_xcore._transport import (
    Transport,
    encode_query,
    error_for_status,
    parse_server_message,
)
from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnavailableError,
)
from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

BASE_URL = "https://xcore.test/sdmx"

Handler = Callable[[httpx.Request], httpx.Response]


def make_transport(handler: Handler) -> tuple[Transport, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Transport(BASE_URL, http_client=client), client


class TestEncodeQuery:
    def test_encode_query_leaves_the_path_alone(self) -> None:
        url = "/data/dataflow/TN1/MILLED_RICE/~/*.*"
        assert encode_query(url) == url

    def test_encode_query_encodes_plus_and_brackets_in_the_query(self) -> None:
        url = (
            "/data/dataflow/TN1/X/1.0?c[TIME_PERIOD]=ge:2015+le:2016"
            "&updatedAfter=2020-01-01T00:00:00+00:00"
        )
        assert encode_query(url) == (
            "/data/dataflow/TN1/X/1.0?c%5BTIME_PERIOD%5D=ge:2015%2Ble:2016"
            "&updatedAfter=2020-01-01T00:00:00%2B00:00"
        )

    def test_encode_query_keeps_existing_escapes(self) -> None:
        assert encode_query("/x?a=%2B") == "/x?a=%2B"


class TestParseServerMessage:
    @pytest.mark.parametrize(
        ("example", "status", "expected"),
        [
            ("error-notfound.json", 404, "Not Found"),
            ("error-notimplemented.json", 501, "schema query not yet implemented!"),
            (
                "error-malformed.txt",
                406,
                'Unknown dimension at observation "NOPE" param!',
            ),
        ],
    )
    def test_parse_server_message_reads_captured_bodies(
        self, example, status, expected
    ) -> None:
        body = (EXAMPLES_DIR / example).read_bytes()
        assert parse_server_message(body, status) == expected

    def test_parse_server_message_reads_vocabulary_error(self) -> None:
        body = (EXAMPLES_DIR / "error-vocabulary.json").read_bytes()
        assert parse_server_message(body, 400).startswith("detail must be included")

    def test_parse_server_message_reads_sdmx_json_errors(self) -> None:
        body = b'{"errors":[{"code":404,"title":"Not found","detail":"No such flow"}]}'
        assert parse_server_message(body, 404) == "Not found: No such flow"

    def test_parse_server_message_falls_back_to_raw_text(self) -> None:
        assert parse_server_message(b"  boom \n", 500) == "boom"

    def test_parse_server_message_synthesises_from_an_empty_body(self) -> None:
        assert parse_server_message(b"", 431) == (
            "HTTP 431 Request Header Fields Too Large"
        )

    def test_parse_server_message_handles_unknown_status(self) -> None:
        assert parse_server_message(b"", 599) == "HTTP 599"


class TestErrorForStatus:
    @pytest.mark.parametrize(
        ("status", "cls"),
        [
            (404, ServiceNotFoundError),
            (400, ServiceBadRequestError),
            (406, ServiceBadRequestError),
            (431, ServiceBadRequestError),
            (418, ServiceBadRequestError),
            (501, ServiceNotImplementedError),
            (500, ServiceInternalError),
            (429, ServiceUnavailableError),
            (502, ServiceUnavailableError),
            (503, ServiceUnavailableError),
            (504, ServiceUnavailableError),
            (599, ServiceInternalError),
        ],
    )
    def test_error_for_status_picks_the_class(self, status, cls) -> None:
        err = error_for_status(status, "https://x/y", b'{"message":"nope"}')
        assert isinstance(err, cls)
        assert (err.status_code, err.url, err.server_message) == (
            status,
            "https://x/y",
            "nope",
        )


class TestTransportGet:
    def test_get_returns_the_body_and_sends_accept(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, content=b"STRUCTURE,STRUCTURE_ID\n")

        transport, client = make_transport(handler)
        try:
            body = transport.get("/data/dataflow/TN1/X/1.0?limit=1", accept="text/csv")
        finally:
            client.close()
        assert body == b"STRUCTURE,STRUCTURE_ID\n"
        assert str(seen[0].url) == f"{BASE_URL}/data/dataflow/TN1/X/1.0?limit=1"
        assert seen[0].headers["accept"] == "text/csv"

    def test_get_sends_the_encoded_query(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, content=b"ok")

        transport, client = make_transport(handler)
        try:
            transport.get("/data/dataflow/TN1/X/1.0/*.*?c[T]=ge:1+le:2")
        finally:
            client.close()
        assert (
            seen[0].url.raw_path
            == b"/sdmx/data/dataflow/TN1/X/1.0/*.*?c%5BT%5D=ge:1%2Ble:2"
        )

    def test_get_returns_empty_bytes_for_204(self) -> None:
        transport, client = make_transport(lambda _: httpx.Response(204))
        try:
            assert transport.get("/data/dataflow/TN1/X/1.0") == b""
        finally:
            client.close()

    def test_get_raises_a_typed_error_with_the_server_message(self) -> None:
        body = (EXAMPLES_DIR / "error-notfound.json").read_bytes()
        transport, client = make_transport(lambda _: httpx.Response(404, content=body))
        try:
            with pytest.raises(ServiceNotFoundError, match="Not Found") as info:
                transport.get("/data/dataflow/TN1/NOPE/1.0")
        finally:
            client.close()
        assert info.value.url == f"{BASE_URL}/data/dataflow/TN1/NOPE/1.0"
        assert info.value.status_code == 404

    def test_get_retries_once_after_an_empty_read(self) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise httpx.RemoteProtocolError("Server disconnected", request=request)
            return httpx.Response(200, content=b"ok")

        transport, client = make_transport(handler)
        try:
            assert transport.get("/structure/dataflow") == b"ok"
        finally:
            client.close()
        assert calls == 2

    def test_get_gives_up_after_the_second_empty_read(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadError("boom", request=request)

        transport, client = make_transport(handler)
        try:
            with pytest.raises(ServiceUnavailableError, match="Empty or interrupted"):
                transport.get("/structure/dataflow")
        finally:
            client.close()

    def test_get_does_not_retry_connection_errors(self) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            raise httpx.ConnectError("refused", request=request)

        transport, client = make_transport(handler)
        try:
            with pytest.raises(ServiceUnavailableError, match="Could not reach"):
                transport.get("/structure/dataflow")
        finally:
            client.close()
        assert calls == 1

    def test_close_leaves_an_injected_client_open(self) -> None:
        transport, client = make_transport(lambda _: httpx.Response(200))
        transport.close()
        assert not client.is_closed
        client.close()

    def test_close_closes_an_owned_client(self) -> None:
        transport = Transport(BASE_URL)
        transport.close()
        assert transport._client.is_closed
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_transport.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore._transport'`.

- [ ] **Step 3: Implement `src/py_xcore/_transport.py`**

```python
"""HTTP transport: one pooled client, standard-safe encoding, typed errors."""

from __future__ import annotations

import json
import logging
import re
import time
from http import HTTPStatus

import httpx

from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

#: Query-string characters percent-encoded before sending. ``+`` is the SDMX
#: AND joiner and is form-decoded to a space by some servers; the brackets are
#: reserved by RFC 3986. Nothing else needs encoding.
QUERY_ESCAPES: dict[str, str] = {"+": "%2B", "[": "%5B", "]": "%5D"}

#: Statuses that mean "try again later" (rate limiting, gateway failures);
#: every other 5xx is an internal error.
UNAVAILABLE_STATUSES: frozenset[int] = frozenset({429, 502, 503, 504})

#: Unquoted pseudo-JSON emitted by xcore's ``/data`` validation layer (D-21).
_PSEUDO_JSON = re.compile(r"^\s*\{\s*message\s*:\s*(?P<text>.*?)\s*\}\s*$", re.DOTALL)

#: Retried once: the service occasionally returns nothing at all (D-35).
_RETRIED_ERRORS = (httpx.RemoteProtocolError, httpx.ReadError)


def encode_query(url: str) -> str:
    """Percent-encode ``+``, ``[`` and ``]`` in the query part of ``url``.

    The path is left untouched on purpose: some services match path segments
    before percent-decoding, so an encoded wildcard silently matches nothing.

    Args:
        url: Path and query as produced by the pysdmx query builders.

    Returns:
        The same string with the query part encoded.
    """
    # WORKAROUND(D-04, D-23): path segments must travel raw, and a raw ``+`` in
    # a query value is form-decoded to a space by xcore.
    path, separator, query = url.partition("?")
    if not separator:
        return url
    for raw, escaped in QUERY_ESCAPES.items():
        query = query.replace(raw, escaped)
    return f"{path}?{query}"


def parse_server_message(body: bytes, status_code: int) -> str:
    """Extract a human-readable message from an error response body.

    Tries, in order: an SDMX-JSON ``errors[]`` array, a ``{"message": ...}``
    object, the unquoted pseudo-JSON some services emit, the raw text, and
    finally the HTTP reason phrase for an empty body.

    Args:
        body: The raw response body.
        status_code: The HTTP status, used for the fallback message.

    Returns:
        The best available description of the error.
    """
    # WORKAROUND(D-21): error bodies are not always JSON, and are sometimes
    # empty under CSV negotiation; never call ``response.json()`` on them.
    text = body.decode("utf-8", errors="replace").strip()
    if not text:
        return _reason_phrase(status_code)
    try:
        decoded: object = json.loads(text)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, dict):
        message = _message_from_json(decoded)
        if message is not None:
            return message
    match = _PSEUDO_JSON.match(text)
    if match:
        return match.group("text")
    return text


def _message_from_json(decoded: dict[str, object]) -> str | None:
    errors = decoded.get("errors")
    if isinstance(errors, list):
        parts = [_error_entry_text(entry) for entry in errors]
        joined = "; ".join(part for part in parts if part)
        if joined:
            return joined
    message = decoded.get("message")
    if isinstance(message, str) and message:
        return message
    return None


def _error_entry_text(entry: object) -> str:
    if not isinstance(entry, dict):
        return ""
    fields = (entry.get("title"), entry.get("detail"))
    return ": ".join(str(field) for field in fields if field)


def _reason_phrase(status_code: int) -> str:
    try:
        return f"HTTP {status_code} {HTTPStatus(status_code).phrase}"
    except ValueError:
        return f"HTTP {status_code}"


def _error_class(status_code: int) -> type[ServiceError]:
    if status_code == 404:
        return ServiceNotFoundError
    if status_code == 501:
        return ServiceNotImplementedError
    if status_code in UNAVAILABLE_STATUSES:
        return ServiceUnavailableError
    if 400 <= status_code < 500:
        return ServiceBadRequestError
    return ServiceInternalError


def error_for_status(status_code: int, url: str, body: bytes) -> ServiceError:
    """Build the exception matching a non-2xx status.

    Args:
        status_code: The HTTP status.
        url: The URL that was requested.
        body: The raw response body.

    Returns:
        A :class:`ServiceError` subclass instance, ready to be raised.
    """
    message = parse_server_message(body, status_code)
    return _error_class(status_code)(
        f"HTTP {status_code} from {url}",
        url=url,
        status_code=status_code,
        server_message=message,
    )


class Transport:
    """Sends ``GET`` requests to one service and maps failures to exceptions.

    Args:
        base_url: The service root, e.g. ``https://host/disseminate/sdmx``.
        timeout: Seconds to wait for a response when creating the client.
        http_client: An existing client to use instead of creating one. It is
            not closed by :meth:`close`; the caller owns it.
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        # WORKAROUND(P-08): pysdmx's RestService percent-encodes path segments,
        # opens a client per request and cannot take an injected client.
        self.base_url = base_url.rstrip("/")
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=timeout,
            headers={"Accept-Encoding": "gzip"},
            follow_redirects=True,
        )

    def close(self) -> None:
        """Close the underlying client if this transport created it."""
        if self._owns_client:
            self._client.close()

    def get(self, query: str, *, accept: str | None = None) -> bytes:
        """Fetch ``base_url + query`` and return the body.

        Args:
            query: Path and query string, e.g. ``/structure/dataflow/TN1``.
            accept: Value for the ``Accept`` header, if any.

        Returns:
            The response body; ``204 No Content`` yields ``b""``.

        Raises:
            ServiceError: A subclass matching the failure.
        """
        url = f"{self.base_url}{encode_query(query)}"
        headers = {"Accept": accept} if accept else None
        started = time.perf_counter()
        response = self._send(url, headers)
        body = response.content
        logger.debug(
            "GET %s -> %s (%d bytes, %.0f ms)",
            url,
            response.status_code,
            len(body),
            (time.perf_counter() - started) * 1000,
        )
        if response.is_success:
            return body
        raise error_for_status(response.status_code, url, body)

    def _send(self, url: str, headers: dict[str, str] | None) -> httpx.Response:
        attempts = 2
        for attempt in range(1, attempts + 1):
            try:
                return self._client.get(url, headers=headers)
            except _RETRIED_ERRORS as exc:
                # WORKAROUND(D-35): the service sporadically returns an empty
                # response; the identical retry succeeds.
                if attempt == attempts:
                    raise ServiceUnavailableError(
                        f"Empty or interrupted response from {url}", url=url
                    ) from exc
                logger.debug("Retrying %s after %s", url, type(exc).__name__)
            except httpx.RequestError as exc:
                raise ServiceUnavailableError(
                    f"Could not reach {url}: {exc}", url=url
                ) from exc
        raise ServiceUnavailableError(  # pragma: no cover - loop always returns
            f"Could not reach {url}", url=url
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_transport.py -v
uv run --no-sync python -m ruff check src tests && uv run --no-sync python -m ruff format --check src tests
uv run --group spec python -m mypy
```
Expected: all pass; no findings; mypy `Success`. If ruff format wants to rewrap a line, apply `uv run --no-sync python -m ruff format src tests` and re-run.

- [ ] **Step 5: Commit**

```bash
git add src/py_xcore/_transport.py tests/test_transport.py
git commit -m "feat(transport): add the HTTP transport with tolerant error handling"
```

---

### Task 4: Decoding structures, schemas and datasets

**Files:**
- Create: `src/py_xcore/_decode.py`
- Create: `tests/fixtures/fxtr_client.py` (payload loaders; `FakeService` is added in Task 7)
- Modify: `tests/conftest.py` (add the `schema` fixture)
- Test: `tests/test_decode.py`

**Interfaces:**
- Produces: `CONSUMED_STRUCTURE_ARRAYS: frozenset[str]`; `keep_structure_arrays(body: bytes, keep: frozenset[str] = CONSUMED_STRUCTURE_ARRAYS) -> bytes`; `read_structures(body: bytes, *, validate: bool) -> StructureMessage`; `dataflow_schema(message: StructureMessage) -> tuple[Dataflow, Schema]`; `is_empty_data(body: bytes) -> bool`; `empty_dataset(schema: Schema) -> PandasDataset`; `read_dataset(body: bytes, *, schema: Schema) -> PandasDataset` (attaches the schema and hoists constant dataset-level attributes into `.attributes`; a varying one stays as a column with a logged warning). All decode failures raise `pysdmx.errors.PysdmxError` subclasses (the client wraps them).
- Fixture module: `example_bytes(name: str) -> bytes`, `descendants_message() -> bytes`, `codelist_message() -> bytes`, `header_only_csv() -> bytes`, `BASE_URL`.

- [ ] **Step 1: Create `tests/fixtures/fxtr_client.py`**

```python
"""Canned responses for the client tests, built from the captured payloads.

Everything here derives from ``docs/api/examples/`` so the offline suite
exercises exactly the bytes the QA service emitted.
"""

from __future__ import annotations

import json
from typing import Any

from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

#: Base URL used by the fake service; nothing is ever sent to it.
BASE_URL: str = "https://xcore.test/sdmx"

#: The arrays a conforming service returns for ``references=descendants``.
DESCENDANT_ARRAYS: frozenset[str] = frozenset(
    {"dataflows", "dataStructures", "codelists", "conceptSchemes", "agencySchemes"}
)


def example_bytes(name: str) -> bytes:
    """The raw bytes of one captured payload."""
    return (EXAMPLES_DIR / name).read_bytes()


def _example_json(name: str) -> dict[str, Any]:
    decoded: dict[str, Any] = json.loads(example_bytes(name))
    return decoded


def descendants_message() -> bytes:
    """``structure-references-all.json`` trimmed to what ``descendants`` returns.

    The capture was taken with ``references=all`` and also carries
    ``categorySchemes``, ``categorisations``, ``contentConstraints`` and a
    ``metadataStructures`` entry that pysdmx cannot decode (P-04). Trimming it
    gives the generic client a payload a conforming service would send.
    """
    doc = _example_json("structure-references-all.json")
    doc["data"] = {k: v for k, v in doc["data"].items() if k in DESCENDANT_ARRAYS}
    return json.dumps(doc).encode("utf-8")


def codelist_message() -> bytes:
    """A structure message holding only the ``CL_PROVINCES`` codelist."""
    doc = _example_json("structure-references-all.json")
    codelists = [c for c in doc["data"]["codelists"] if c["id"] == "CL_PROVINCES"]
    doc["data"] = {"codelists": codelists}
    return json.dumps(doc).encode("utf-8")


def header_only_csv() -> bytes:
    """The SDMX-CSV header of ``data.csv`` alone: what an empty result looks like."""
    return example_bytes("data.csv").split(b"\n", 1)[0] + b"\n"
```

- [ ] **Step 2: Add the `schema` fixture to `tests/conftest.py`**

Replace the whole file with:

```python
"""Shared pytest fixtures.

Fixtures live here directly rather than being registered via ``pytest_plugins``.
pytest only permits ``pytest_plugins`` in the *top-level* (rootdir) conftest —
putting it in ``tests/conftest.py`` relies on confcutdir resolution and is
version-dependent. If this suite grows large enough to want separate fixture
modules, import them here (as below) or move ``pytest_plugins`` to a conftest.py
at the repository root.
"""

from typing import Any

import pytest
from pysdmx.model import Schema

from py_xcore import _decode
from tests.fixtures.fxtr_client import descendants_message
from tests.fixtures.fxtr_example import SAMPLE_WORDS
from tests.fixtures.fxtr_openapi import load_spec


@pytest.fixture
def sample_words() -> list[str]:
    """Small, mutable word list for tests that need one.

    Function-scoped on purpose: mutable test data must never be shared between
    tests, no matter how cheap it is to build.
    """
    return list(SAMPLE_WORDS)


@pytest.fixture(scope="session")
def openapi_spec() -> dict[str, Any]:
    """The as-built xcore OpenAPI description, parsed once.

    Session-scoped because it is genuinely expensive to parse and every consumer
    treats it as read-only. Nothing in the suite mutates it; if a test ever needs
    to, it must copy first.
    """
    return load_spec()


@pytest.fixture
def schema() -> Schema:
    """The dataflow-context schema of ``TN1:MILLED_RICE(1.0)``.

    Built from the captured ``references=all`` payload; cheap enough to rebuild
    per test.
    """
    message = _decode.read_structures(descendants_message(), validate=False)
    return _decode.dataflow_schema(message)[1]
```

- [ ] **Step 3: Write the failing tests**

`tests/test_decode.py`:

```python
"""Tests for py_xcore._decode."""

import json
import logging
import re

import pytest
from pysdmx.errors import Invalid, PysdmxError
from pysdmx.model.dataset import ActionType

from py_xcore import _decode
from tests.fixtures.fxtr_client import (
    descendants_message,
    example_bytes,
    header_only_csv,
)

EXPECTED_COLUMNS = ["REF_AREA", "UNIT_MEASURE", "FREQ", "TIME_PERIOD", "OBS_VALUE"]


class TestKeepStructureArrays:
    def test_keep_structure_arrays_drops_unconsumed_arrays(self) -> None:
        kept = json.loads(
            _decode.keep_structure_arrays(
                example_bytes("structure-references-all.json")
            )
        )
        assert set(kept["data"]) == {
            "dataflows",
            "dataStructures",
            "codelists",
            "conceptSchemes",
            "agencySchemes",
            "categorySchemes",
            "categorisations",
        }

    def test_keep_structure_arrays_honours_a_custom_allow_list(self) -> None:
        kept = json.loads(
            _decode.keep_structure_arrays(
                example_bytes("structure-references-all.json"), frozenset({"dataflows"})
            )
        )
        assert list(kept["data"]) == ["dataflows"]

    def test_keep_structure_arrays_rejects_non_json(self) -> None:
        with pytest.raises(Invalid, match="Not a JSON structure message"):
            _decode.keep_structure_arrays(b"STRUCTURE,STRUCTURE_ID\n")

    def test_keep_structure_arrays_leaves_other_shapes_alone(self) -> None:
        assert _decode.keep_structure_arrays(b'{"data": []}') == b'{"data": []}'


class TestReadStructures:
    def test_read_structures_parses_a_dataflow_message(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-dataflow.json"), validate=False
        )
        assert [flow.id for flow in message.get_dataflows()] == ["MILLED_RICE"]

    def test_read_structures_parses_the_trimmed_descendants_message(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        assert len(message.get_codelists()) == 3
        assert len(message.get_data_structure_definitions()) == 1

    def test_read_structures_rejects_the_raw_references_all_capture(self) -> None:
        """The pysdmx reader rejects xcore's metadataStructures (P-04).

        When this test starts failing, pysdmx has fixed P-04: retire the
        ``XcoreClient._prepare_structure_message`` workaround.
        """
        with pytest.raises(Invalid, match="could not be read"):
            _decode.read_structures(
                example_bytes("structure-references-all.json"), validate=False
            )

    def test_read_structures_rejects_an_empty_body(self) -> None:
        with pytest.raises(Invalid, match="Empty structure response"):
            _decode.read_structures(b"  ", validate=False)


class TestDataflowSchema:
    def test_dataflow_schema_uses_the_dataflow_context(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        dataflow, schema = _decode.dataflow_schema(message)
        assert dataflow.id == "MILLED_RICE"
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert schema.name == "Milled rice"

    def test_dataflow_schema_keeps_the_dsd_components_in_order(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        _, schema = _decode.dataflow_schema(message)
        assert [c.id for c in schema.components.dimensions] == [
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
            "TIME_PERIOD",
        ]
        assert [c.id for c in schema.components.measures] == ["OBS_VALUE"]
        assert [c.id for c in schema.components.attributes] == ["SOURCE"]

    def test_dataflow_schema_requires_the_data_structure(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-dataflow.json"), validate=False
        )
        with pytest.raises(Invalid, match="Data structure missing"):
            _decode.dataflow_schema(message)

    def test_dataflow_schema_requires_exactly_one_dataflow(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-datastructure.json"), validate=False
        )
        with pytest.raises(Invalid, match="exactly one dataflow"):
            _decode.dataflow_schema(message)


class TestIsEmptyData:
    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            (b"", True),
            (b"  \n", True),
            (header_only_csv(), True),
            (b"DATAFLOW,KEY,OBS_VALUE\n", True),
            (example_bytes("data.csv"), False),
            (b'{"data": {}}', False),
            (b"<message/>", False),
            (b"undefined", False),
            (b"Internal Server Error", False),
        ],
    )
    def test_is_empty_data(self, body, expected) -> None:
        assert _decode.is_empty_data(body) is expected


def constant_source_csv() -> bytes:
    """``data.csv`` with the same SOURCE value on every row."""
    return re.sub(rb"Statistics_\d{4}", b"Statistics", example_bytes("data.csv"))


class TestReadDataset:
    def test_read_dataset_returns_a_typed_dataset(self, schema) -> None:
        dataset = _decode.read_dataset(example_bytes("data.csv"), schema=schema)
        assert dataset.data.shape == (97, 6)
        assert list(dataset.data.columns) == [*EXPECTED_COLUMNS, "SOURCE"]
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert str(dataset.data["REF_AREA"].dtype) == "string[pyarrow]"
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert dataset.action is ActionType.Information

    def test_read_dataset_keeps_a_varying_dataset_level_attribute(
        self, schema, caplog
    ) -> None:
        """Four SOURCE values in the capture (D-53); pysdmx would keep one (P-11)."""
        with caplog.at_level(logging.WARNING, logger="py_xcore._decode"):
            dataset = _decode.read_dataset(example_bytes("data.csv"), schema=schema)
        assert dataset.attributes == {}
        assert dataset.data["SOURCE"].nunique() == 4
        assert "SOURCE" in caplog.text
        assert "4 distinct values" in caplog.text

    def test_read_dataset_hoists_a_constant_dataset_level_attribute(
        self, schema
    ) -> None:
        dataset = _decode.read_dataset(constant_source_csv(), schema=schema)
        assert dataset.attributes == {"SOURCE": "MAFF_Agricultural Statistics"}
        assert list(dataset.data.columns) == EXPECTED_COLUMNS
        assert dataset.data.shape == (97, 5)

    def test_read_dataset_treats_blank_dataset_level_cells_as_missing(
        self, schema
    ) -> None:
        blank = re.sub(
            rb'"MAFF_Agricultural Statistics_\d{4}"', b'""', example_bytes("data.csv")
        )
        dataset = _decode.read_dataset(blank, schema=schema)
        assert dataset.attributes == {"SOURCE": None}
        assert list(dataset.data.columns) == EXPECTED_COLUMNS

    def test_read_dataset_turns_a_header_only_body_into_an_empty_dataset(
        self, schema
    ) -> None:
        dataset = _decode.read_dataset(header_only_csv(), schema=schema)
        assert dataset.data.shape == (0, 5)
        assert list(dataset.data.columns) == EXPECTED_COLUMNS
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert dataset.attributes == {"SOURCE": None}
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_read_dataset_maps_the_merge_action_to_append(self, schema) -> None:
        body = example_bytes("data.csv").replace(b"(1.0),I,", b"(1.0),M,")
        assert _decode.read_dataset(body, schema=schema).action is ActionType.Append

    def test_read_dataset_rejects_sdmx_json(self, schema) -> None:
        with pytest.raises(PysdmxError):
            _decode.read_dataset(example_bytes("data-flat.json"), schema=schema)

    def test_read_dataset_rejects_a_stray_text_body(self, schema) -> None:
        with pytest.raises(PysdmxError):
            _decode.read_dataset(b"undefined", schema=schema)
```

- [ ] **Step 4: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_decode.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore._decode'` (raised while importing `conftest.py`).

- [ ] **Step 5: Implement `src/py_xcore/_decode.py`**

```python
"""Turn response bytes into pysdmx objects."""

from __future__ import annotations

import json
import logging
from io import BytesIO

import pandas as pd
from pysdmx.errors import Invalid
from pysdmx.io import read_sdmx
from pysdmx.io.pd import PandasDataset
from pysdmx.model import Dataflow, DataStructureDefinition, Schema
from pysdmx.model.dataset import ActionType
from pysdmx.model.message import StructureMessage

logger = logging.getLogger(__name__)

#: Top-level ``data`` arrays of a structure message that the client consumes.
CONSUMED_STRUCTURE_ARRAYS: frozenset[str] = frozenset(
    {
        "dataflows",
        "dataStructures",
        "codelists",
        "conceptSchemes",
        "agencySchemes",
        "categorySchemes",
        "categorisations",
        "dataConstraints",
    }
)

#: Attachment level pysdmx uses for dataset-level attributes.
_DATASET_LEVEL: str = "D"


def keep_structure_arrays(
    body: bytes, keep: frozenset[str] = CONSUMED_STRUCTURE_ARRAYS
) -> bytes:
    """Remove every ``data.*`` array of a structure message not named in ``keep``.

    Args:
        body: A raw SDMX-JSON structure message.
        keep: Names of the arrays to retain.

    Returns:
        The re-serialised message; unchanged if ``data`` is not an object.

    Raises:
        Invalid: If ``body`` is not JSON.
    """
    try:
        decoded: object = json.loads(body)
    except json.JSONDecodeError as exc:
        raise Invalid("Not a JSON structure message", str(exc)) from exc
    if not isinstance(decoded, dict):
        return body
    data = decoded.get("data")
    if not isinstance(data, dict):
        return body
    decoded["data"] = {name: value for name, value in data.items() if name in keep}
    return json.dumps(decoded).encode("utf-8")


def read_structures(body: bytes, *, validate: bool) -> StructureMessage:
    """Parse an SDMX-JSON structure message with pysdmx.

    Args:
        body: The raw message.
        validate: Run pysdmx's JSON-schema validation first.

    Returns:
        The parsed message; its ``get_*`` methods expose the artefacts.

    Raises:
        Invalid: If the body is empty or pysdmx cannot parse it.
    """
    if not body.strip():
        raise Invalid("Empty structure response")
    return read_sdmx(BytesIO(body), validate=validate)


def dataflow_schema(message: StructureMessage) -> tuple[Dataflow, Schema]:
    """Build the dataflow-context schema from a ``references=descendants`` message.

    Args:
        message: A structure message holding exactly one dataflow and the data
            structure it references.

    Returns:
        The dataflow and a schema whose ``context`` is ``"dataflow"``, so that
        ``short_urn`` reads ``Dataflow=AGENCY:ID(VERSION)``.

    Raises:
        Invalid: If the message holds no dataflow, several, or one whose data
            structure was not returned with it.
    """
    dataflows = message.get_dataflows()
    if len(dataflows) != 1:
        raise Invalid("Expected exactly one dataflow", f"Found {len(dataflows)}")
    dataflow = dataflows[0]
    structure = dataflow.structure
    if not isinstance(structure, DataStructureDefinition):
        raise Invalid(
            "Data structure missing from the message",
            f"{dataflow.short_urn} references {structure!r}, which was not returned",
        )
    agency = dataflow.agency if isinstance(dataflow.agency, str) else dataflow.agency.id
    base = structure.to_schema()
    schema = Schema(
        context="dataflow",
        agency=agency,
        id=dataflow.id,
        components=base.components,
        version=dataflow.version,
        artefacts=base.artefacts,
        name=dataflow.name,
    )
    return dataflow, schema


def is_empty_data(body: bytes) -> bool:
    """Whether a data response is nothing, or an SDMX-CSV header with no rows.

    Anything else, including a one-line body that is not a CSV header, is left
    to the readers, so a stray text body raises instead of becoming an empty
    dataset.

    Args:
        body: The raw data response.

    Returns:
        ``True`` when there is nothing to parse.
    """
    text = body.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return True
    lines = [line for line in text.splitlines() if line.strip()]
    header = lines[0]
    is_csv_header = header.startswith("DATAFLOW,") or (
        header.startswith("STRUCTURE,") and "STRUCTURE_ID" in header
    )
    return is_csv_header and len(lines) == 1


def empty_dataset(schema: Schema) -> PandasDataset:
    """An empty dataset typed by ``schema``, shaped like pysdmx's own output.

    Args:
        schema: The dataflow schema.

    Returns:
        A dataset with zero rows, one column per component except the
        dataset-level attributes, which sit in ``attributes`` with ``None``.
    """
    dataset_level = [
        c.id
        for c in schema.components.attributes
        if c.attachment_level == _DATASET_LEVEL
    ]
    columns = [c.id for c in schema.components if c.id not in dataset_level]
    frame = pd.DataFrame({name: pd.Series(dtype="object") for name in columns})
    return PandasDataset(
        structure=schema,
        data=frame,
        attributes=dict.fromkeys(dataset_level),
        action=ActionType.Information,
    )


def read_dataset(body: bytes, *, schema: Schema) -> PandasDataset:
    """Parse a data response into one schema-typed dataset.

    Setting the dataset's structure to ``schema`` casts every column to the
    schema's data type; dataset-level attributes then move into ``attributes``
    when their value is the same on every row.

    Args:
        body: The raw data message, in any format pysdmx reads.
        schema: The dataflow schema.

    Returns:
        The dataset; an empty response yields zero rows with the schema's columns.

    Raises:
        PysdmxError: If pysdmx cannot parse the body, or it holds several
            datasets.
    """
    # WORKAROUND(P-06): pysdmx rejects a header-only SDMX-CSV file.
    if is_empty_data(body):
        return empty_dataset(schema)
    datasets = read_sdmx(BytesIO(body)).data or []
    if len(datasets) != 1:
        raise Invalid("Expected exactly one dataset", f"Found {len(datasets)}")
    dataset = datasets[0]
    if not isinstance(dataset, PandasDataset):
        raise Invalid("Unexpected dataset type", type(dataset).__name__)
    dataset.structure = schema
    _hoist_dataset_attributes(dataset, schema)
    return dataset


def _hoist_dataset_attributes(dataset: PandasDataset, schema: Schema) -> None:
    """Move constant dataset-level attributes from columns into ``attributes``.

    pysdmx's ``get_datasets`` keeps the first value of such a column and drops
    the rest without checking that they agree. Here a column whose values vary
    stays in the frame and is logged.
    """
    # WORKAROUND(D-53, P-11): xcore declares SOURCE at dataflow level but sends
    # one value per year, and pysdmx would silently keep only the first.
    hoisted: dict[str, str | None] = {}
    for component in schema.components.attributes:
        if component.attachment_level != _DATASET_LEVEL:
            continue
        if component.id not in dataset.data.columns:
            hoisted[component.id] = None
            continue
        column = dataset.data[component.id]
        # SDMX-CSV blanks arrive as "" on string columns: treat them as missing.
        distinct = [value for value in column.dropna().unique() if value != ""]
        if len(distinct) > 1:
            logger.warning(
                "%s is declared at dataset level but has %d distinct values; "
                "keeping it as a column",
                component.id,
                len(distinct),
            )
            continue
        hoisted[component.id] = str(distinct[0]) if len(distinct) == 1 else None
        dataset.data = dataset.data.drop(columns=[component.id])
    dataset.attributes = hoisted
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_decode.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: all pass; mypy `Success`. If mypy reports `dataflow.agency` as always `str`, drop the `isinstance` branch (pysdmx annotates it `Union[str, Agency]` in 1.19; a later version may narrow it). Likewise, if mypy reports the `isinstance(dataset, PandasDataset)` branch in `read_dataset` as unreachable, pysdmx now types `Message.data` precisely: drop that check.

- [ ] **Step 7: Commit**

```bash
git add src/py_xcore/_decode.py tests/fixtures/fxtr_client.py tests/conftest.py tests/test_decode.py
git commit -m "feat(decode): parse structures, schemas and datasets with pysdmx"
```

---

### Task 5: Availability results

**Files:**
- Create: `src/py_xcore/availability.py`
- Test: `tests/test_availability.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Availability(dataflow_urn: str | None, values: dict[str, list[str]] = {}, time_range: tuple[str, str] | None = None, observation_count: int | None = None)`; `parse_availability(body: bytes) -> Availability` (raises `pysdmx.errors.Invalid` on an unusable body).

- [ ] **Step 1: Write the failing tests**

`tests/test_availability.py`:

```python
"""Tests for py_xcore.availability."""

import json

import pytest
from pysdmx.errors import Invalid

from py_xcore.availability import Availability, parse_availability
from tests.fixtures.fxtr_client import example_bytes


def constraint_message(**overrides: object) -> bytes:
    """A minimal availability message; ``overrides`` replace constraint keys."""
    constraint: dict[str, object] = {
        "id": "C",
        "agencyID": "SDMX",
        "version": "1.0",
        "annotations": [{"id": "obs_count", "title": "3", "type": "sdmx_metrics"}],
        "constraintAttachment": {
            "dataflows": [
                "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:F(1.0)"
            ]
        },
        "cubeRegions": [
            {
                "include": True,
                "keyValues": [
                    {"id": "REF_AREA", "values": ["A", "B"]},
                    {
                        "id": "TIME_PERIOD",
                        "timeRange": {
                            "startPeriod": {"period": "2014", "isInclusive": True},
                            "endPeriod": {"period": "2017", "isInclusive": True},
                        },
                    },
                ],
            }
        ],
    }
    constraint.update(overrides)
    return json.dumps({"meta": {}, "data": {"dataConstraints": [constraint]}}).encode()


class TestParseAvailability:
    def test_parse_availability_reads_the_captured_exact_result(self) -> None:
        result = parse_availability(example_bytes("availability-exact.json"))
        assert result.observation_count == 97
        assert result.dataflow_urn == (
            "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:MILLED_RICE(1.0)"
        )
        assert set(result.values) == {"REF_AREA", "UNIT_MEASURE", "FREQ"}
        assert len(result.values["REF_AREA"]) == 26
        assert result.values["FREQ"] == ["A"]
        assert result.time_range == (
            "2014-01-01T00:00:00.000",
            "2017-12-31T23:59:59.999",
        )

    def test_parse_availability_reads_the_captured_empty_result(self) -> None:
        result = parse_availability(example_bytes("availability-empty.json"))
        assert result.observation_count == 0
        assert result.time_range is None
        assert all(values == [] for values in result.values.values())

    def test_parse_availability_reads_the_metadata_alias(self) -> None:
        alias = parse_availability(example_bytes("metadata-alias.json"))
        exact = parse_availability(example_bytes("availability-exact.json"))
        assert alias.values == exact.values

    def test_parse_availability_accepts_object_values(self) -> None:
        body = constraint_message(
            cubeRegions=[{"keyValues": [{"id": "FREQ", "values": [{"value": "A"}]}]}]
        )
        assert parse_availability(body).values == {"FREQ": ["A"]}

    def test_parse_availability_reads_a_time_range(self) -> None:
        assert parse_availability(constraint_message()).time_range == ("2014", "2017")

    @pytest.mark.parametrize("flag", ["include", "isIncluded"])
    def test_parse_availability_skips_excluded_regions(self, flag) -> None:
        region = {flag: False, "keyValues": [{"id": "FREQ", "values": ["A"]}]}
        result = parse_availability(constraint_message(cubeRegions=[region]))
        assert result.values == {}

    def test_parse_availability_without_obs_count(self) -> None:
        result = parse_availability(constraint_message(annotations=[]))
        assert result.observation_count is None
        assert result.time_range == ("2014", "2017")

    def test_parse_availability_of_an_empty_body(self) -> None:
        assert parse_availability(b"") == Availability(
            dataflow_urn=None, observation_count=0
        )

    def test_parse_availability_rejects_non_json(self) -> None:
        with pytest.raises(Invalid, match="not JSON"):
            parse_availability(b"STRUCTURE,STRUCTURE_ID\n")

    def test_parse_availability_rejects_a_message_without_constraints(self) -> None:
        with pytest.raises(Invalid, match="dataConstraints"):
            parse_availability(b'{"data": {"dataflows": []}}')
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_availability.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore.availability'`.

- [ ] **Step 3: Implement `src/py_xcore/availability.py`**

```python
"""The result of an availability query, and its decoder.

Decoded here rather than by pysdmx because pysdmx rejects the string form of
cube-region values and drops ``timeRange`` (P-05), and cannot recognise the
message without a schema URL (P-03).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pysdmx.errors import Invalid


@dataclass(frozen=True)
class Availability:
    """What a dataflow can answer, per the SDMX ``/availability`` resource.

    Attributes:
        dataflow_urn: URN of the dataflow the constraint is attached to, if any.
        values: Coded component id to the values available, in service order.
        time_range: ``(start, end)`` periods as sent by the service, or ``None``
            when nothing matched.
        observation_count: The ``obs_count`` annotation, or ``None`` if absent.
    """

    dataflow_urn: str | None
    values: dict[str, list[str]] = field(default_factory=dict)
    time_range: tuple[str, str] | None = None
    observation_count: int | None = None


def parse_availability(body: bytes) -> Availability:
    """Decode an SDMX-JSON availability (data-constraint) message.

    Args:
        body: The raw response. An empty body means nothing matched.

    Returns:
        The decoded availability.

    Raises:
        Invalid: If the body is not a data-constraint message.
    """
    # WORKAROUND(P-05, P-03): pysdmx cannot decode a populated availability
    # message, nor detect one without a schema URL.
    if not body.strip():
        return Availability(dataflow_urn=None, observation_count=0)
    try:
        decoded: object = json.loads(body)
    except json.JSONDecodeError as exc:
        raise Invalid("Availability response is not JSON", str(exc)) from exc
    constraint = _first_constraint(decoded)
    values, time_range = _regions(constraint)
    count = _observation_count(constraint)
    # WORKAROUND(D-41, D-49): an empty result pins an epoch sentinel time range
    # and emits empty value arrays; report neither as real coverage.
    if count == 0:
        time_range = None
    return Availability(
        dataflow_urn=_dataflow_urn(constraint),
        values=values,
        time_range=time_range,
        observation_count=count,
    )


def _first_constraint(decoded: object) -> dict[str, Any]:
    data = _dict(decoded, "message").get("data")
    constraints = _dict(data, "data").get("dataConstraints")
    if not isinstance(constraints, list) or not constraints:
        raise Invalid("No dataConstraints in the availability response")
    return _dict(constraints[0], "dataConstraints[0]")


def _regions(
    constraint: dict[str, Any],
) -> tuple[dict[str, list[str]], tuple[str, str] | None]:
    values: dict[str, list[str]] = {}
    time_range: tuple[str, str] | None = None
    for raw_region in _list(constraint.get("cubeRegions"), "cubeRegions"):
        region = _dict(raw_region, "cubeRegions[]")
        # WORKAROUND(D-42): ``include`` is normative; xcore sometimes sends only
        # ``isIncluded``.
        if not region.get("include", region.get("isIncluded", True)):
            continue
        for raw_key_value in _list(region.get("keyValues"), "keyValues"):
            key_value = _dict(raw_key_value, "keyValues[]")
            component = _str(key_value.get("id"), "keyValues[].id")
            if "timeRange" in key_value:
                time_range = _time_range(key_value["timeRange"])
            else:
                values.setdefault(component, []).extend(
                    _values(key_value.get("values"))
                )
    return values, time_range


def _values(raw: object) -> list[str]:
    result: list[str] = []
    for item in _list(raw, "keyValues[].values"):
        if isinstance(item, str):
            result.append(item)
        else:
            result.append(_str(_dict(item, "values[]").get("value"), "values[].value"))
    return result


def _time_range(raw: object) -> tuple[str, str] | None:
    time_range = _dict(raw, "timeRange")
    start = _dict(time_range.get("startPeriod"), "startPeriod").get("period")
    end = _dict(time_range.get("endPeriod"), "endPeriod").get("period")
    if isinstance(start, str) and isinstance(end, str):
        return start, end
    return None


def _observation_count(constraint: dict[str, Any]) -> int | None:
    for raw in _list(constraint.get("annotations"), "annotations"):
        annotation = _dict(raw, "annotations[]")
        if annotation.get("id") != "obs_count":
            continue
        title = annotation.get("title")
        if isinstance(title, int):
            return title
        if isinstance(title, str) and title.strip().isdigit():
            return int(title)
    return None


def _dataflow_urn(constraint: dict[str, Any]) -> str | None:
    attachment = constraint.get("constraintAttachment")
    if not isinstance(attachment, dict):
        return None
    dataflows = attachment.get("dataflows")
    if isinstance(dataflows, list) and dataflows and isinstance(dataflows[0], str):
        return dataflows[0]
    return None


def _dict(value: object, where: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value


def _list(value: object, where: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_availability.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: 11 passed; no findings; mypy `Success`.

- [ ] **Step 5: Commit**

```bash
git add src/py_xcore/availability.py tests/test_availability.py
git commit -m "feat(availability): decode availability messages"
```

---

### Task 6: Query building and generic validation

**Files:**
- Create: `src/py_xcore/_queries.py`
- Test: `tests/test_queries.py`

**Interfaces:**
- Consumes: the `schema` fixture (Task 4).
- Produces: `TIME_DIMENSION = "TIME_PERIOD"`; `Filters = Mapping[str, str | Sequence[str]]`; checks `check_concrete(agency, resource_id)`, `check_paging(limit, offset)`, `check_observation_counts(first_n, last_n)`, `check_updated_after(updated_after)`, `check_key(key, schema)`, `check_filters(filters, schema)` (all raise `ValueError`); `non_time_dimensions(schema) -> list[str]`; `build_components(filters, start_period, end_period) -> MultiFilter | None`; builders `structure_query(...) -> StructureQuery`, `data_query(...) -> DataQuery`, `availability_query(...) -> AvailabilityQuery`; `render(query, api_version) -> str`.

- [ ] **Step 1: Write the failing tests**

`tests/test_queries.py`:

```python
"""Tests for py_xcore._queries."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pysdmx.api.qb import ApiVersion
from pysdmx.errors import Invalid

from py_xcore import _queries

FLOW: dict[str, Any] = {
    "agency": "TN1",
    "resource_id": "MILLED_RICE",
    "version": "1.0",
}


def data_url(schema, api_version=ApiVersion.V2_2_2, **kwargs) -> str:
    defaults: dict[str, Any] = {
        "key": None,
        "filters": None,
        "start_period": None,
        "end_period": None,
        "updated_after": None,
        "first_n_observations": None,
        "last_n_observations": None,
        "attributes": "dsd",
        "measures": "all",
        "limit": None,
        "offset": None,
    }
    defaults.update(kwargs)
    return _queries.render(_queries.data_query(schema, **FLOW, **defaults), api_version)


class TestChecks:
    @pytest.mark.parametrize(
        ("agency", "resource_id"), [("*", "X"), ("TN1", "*"), ("A,B", "X"), ("", "X")]
    )
    def test_check_concrete_rejects_wildcards_and_unions(
        self, agency, resource_id
    ) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            _queries.check_concrete(agency, resource_id)

    def test_check_concrete_accepts_plain_ids(self) -> None:
        _queries.check_concrete("TN1", "MILLED_RICE")

    @pytest.mark.parametrize(
        ("limit", "offset", "message"),
        [(0, None, "limit must be >= 1"), (5, -1, "offset must be >= 0")],
    )
    def test_check_paging_rejects_degenerate_values(
        self, limit, offset, message
    ) -> None:
        with pytest.raises(ValueError, match=message):
            _queries.check_paging(limit, offset)

    def test_check_observation_counts_rejects_zero(self) -> None:
        with pytest.raises(ValueError, match="first_n_observations must be >= 1"):
            _queries.check_observation_counts(0, None)

    def test_check_updated_after_rejects_naive_datetimes(self) -> None:
        with pytest.raises(ValueError, match="timezone-aware"):
            _queries.check_updated_after(datetime(2020, 1, 1))

    def test_non_time_dimensions_excludes_time_period(self, schema) -> None:
        assert _queries.non_time_dimensions(schema) == [
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
        ]

    def test_check_key_rejects_too_many_parts(self, schema) -> None:
        with pytest.raises(
            ValueError, match="4 parts but the dataflow has 3 non-time dimensions"
        ):
            _queries.check_key("ASIKHM005.TONES.A.2014", schema)

    def test_check_key_accepts_partial_keys(self, schema) -> None:
        _queries.check_key("ASIKHM005.TONES", schema)
        _queries.check_key(None, schema)

    def test_check_filters_rejects_unknown_components(self, schema) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            _queries.check_filters({"NOSUCHDIM": "X"}, schema)

    def test_check_filters_rejects_empty_value_lists(self, schema) -> None:
        with pytest.raises(ValueError, match="at least one value"):
            _queries.check_filters({"REF_AREA": []}, schema)

    def test_check_filters_accepts_measures_and_attributes(self, schema) -> None:
        _queries.check_filters({"OBS_VALUE": "1", "SOURCE": ["a", "b"]}, schema)


class TestBuildComponents:
    def test_build_components_returns_none_without_filters(self) -> None:
        assert _queries.build_components(None, None, None) is None


class TestStructureQuery:
    @pytest.mark.parametrize(
        ("args", "kwargs", "expected"),
        [
            (("dataflow", "*", "*", None), {}, "/structure/dataflow"),
            (("dataflow", "TN1", "*", None), {}, "/structure/dataflow/TN1"),
            (
                ("codelist", "TN1", "CL_PROVINCES", None),
                {},
                "/structure/codelist/TN1/CL_PROVINCES",
            ),
            (
                ("dataflow", "TN1", "MILLED_RICE", "1.0"),
                {"references": "descendants"},
                "/structure/dataflow/TN1/MILLED_RICE/1.0?references=descendants",
            ),
            (
                ("dataflow", "*", "*", None),
                {"detail": "allstubs"},
                "/structure/dataflow?detail=allstubs",
            ),
            (
                ("dataflow", "TN1", "MILLED_RICE", "1.0"),
                {"references": "codelist"},
                "/structure/dataflow/TN1/MILLED_RICE/1.0?references=codelist",
            ),
        ],
    )
    def test_structure_query_renders(self, args, kwargs, expected) -> None:
        options = {"references": "none", "detail": "full", **kwargs}
        query = _queries.structure_query(*args, **options)
        assert _queries.render(query, ApiVersion.V2_0_0) == expected

    def test_structure_query_rejects_unknown_artefact_type(self) -> None:
        with pytest.raises(ValueError, match="unknown artefact type"):
            _queries.structure_query(
                "nosuchtype", "*", "*", None, references="none", detail="full"
            )

    def test_structure_query_rejects_unknown_references(self) -> None:
        with pytest.raises(ValueError, match="unknown references value"):
            _queries.structure_query(
                "dataflow", "*", "*", None, references="everything", detail="full"
            )


class TestDataQuery:
    def test_data_query_minimal(self, schema) -> None:
        assert (
            data_url(schema)
            == "/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions"
        )

    def test_data_query_with_key_and_paging(self, schema) -> None:
        assert data_url(schema, key="ASIKHM005.TONES.A", limit=10, offset=3) == (
            "/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES.A"
            "?dimensionAtObservation=AllDimensions&offset=3&limit=10"
        )

    def test_data_query_with_filters_time_window_and_updated_after(
        self, schema
    ) -> None:
        url = data_url(
            schema,
            filters={"REF_AREA": ["ASIKHM001", "ASIKHM002"], "FREQ": "A"},
            start_period="2015",
            end_period="2016",
            updated_after=datetime(2020, 1, 1, tzinfo=UTC),
        )
        assert url == (
            "/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ASIKHM001,ASIKHM002&c[FREQ]=A"
            "&c[TIME_PERIOD]=ge:2015+le:2016&updatedAfter=2020-01-01T00:00:00+00:00"
            "&dimensionAtObservation=AllDimensions"
        )

    def test_data_query_with_observation_counts_and_attributes(self, schema) -> None:
        url = data_url(
            schema, first_n_observations=1, last_n_observations=2, attributes="all"
        )
        assert url == (
            "/data/dataflow/TN1/MILLED_RICE/1.0?firstNObservations=1&lastNObservations=2"
            "&dimensionAtObservation=AllDimensions&attributes=all"
        )

    def test_data_query_offset_needs_api_version_2_2(self, schema) -> None:
        with pytest.raises(Invalid, match="offset is not supported"):
            data_url(schema, ApiVersion.V2_0_0, limit=5, offset=5)

    def test_data_query_runs_the_generic_checks(self, schema) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            data_url(schema, filters={"NOPE": "X"})


class TestAvailabilityQuery:
    def test_availability_query_renders(self, schema) -> None:
        query = _queries.availability_query(
            schema,
            **FLOW,
            key=None,
            filters={"FREQ": "A"},
            start_period=None,
            end_period=None,
            updated_after=None,
            component_id=None,
            mode="available",
        )
        assert _queries.render(query, ApiVersion.V2_0_0) == (
            "/availability/dataflow/TN1/MILLED_RICE/1.0?c[FREQ]=A&mode=available"
        )

    def test_availability_query_with_key_and_component(self, schema) -> None:
        query = _queries.availability_query(
            schema,
            **FLOW,
            key="ASIKHM001.TONES.A",
            filters=None,
            start_period=None,
            end_period=None,
            updated_after=None,
            component_id="REF_AREA",
            mode="exact",
        )
        assert _queries.render(query, ApiVersion.V2_0_0) == (
            "/availability/dataflow/TN1/MILLED_RICE/1.0/ASIKHM001.TONES.A/REF_AREA"
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_queries.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore._queries'`.

- [ ] **Step 3: Implement `src/py_xcore/_queries.py`**

```python
"""Build pysdmx query objects from user arguments, with the generic checks.

Everything here is valid against any SDMX-REST 2.x service. Profile-specific
rules live in the client subclasses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Literal

from pysdmx.api.dc.query import LogicalOperator, MultiFilter, Operator, TextFilter
from pysdmx.api.qb import (
    ApiVersion,
    AvailabilityMode,
    AvailabilityQuery,
    DataContext,
    DataQuery,
    StructureDetail,
    StructureQuery,
    StructureReference,
    StructureType,
)
from pysdmx.model import Schema

#: SDMX 3.0 fixes the id of the time dimension.
TIME_DIMENSION: str = "TIME_PERIOD"

#: Packaging requested for every data query: one row per observation.
OBSERVATION_DIMENSION: str = "AllDimensions"

Filters = Mapping[str, str | Sequence[str]]
Query = DataQuery | StructureQuery | AvailabilityQuery


def check_concrete(agency: str, resource_id: str) -> None:
    """Reject wildcard or union ids where a single artefact is required.

    Args:
        agency: The agency id.
        resource_id: The artefact id.

    Raises:
        ValueError: If either is empty or contains ``*`` or ``,``.
    """
    for label, value in (("agency", agency), ("resource_id", resource_id)):
        if not value or "*" in value or "," in value:
            raise ValueError(f"{label} must name one artefact, got {value!r}")


def check_paging(limit: int | None, offset: int | None) -> None:
    """Reject degenerate paging values.

    Args:
        limit: Maximum number of observations, if any.
        offset: Number of observations to skip, if any.

    Raises:
        ValueError: If ``limit < 1`` or ``offset < 0``.
    """
    if limit is not None and limit < 1:
        raise ValueError(f"limit must be >= 1, got {limit}")
    if offset is not None and offset < 0:
        raise ValueError(f"offset must be >= 0, got {offset}")


def check_observation_counts(first_n: int | None, last_n: int | None) -> None:
    """Reject non-positive first/last-N counts.

    Args:
        first_n: ``firstNObservations``, if any.
        last_n: ``lastNObservations``, if any.

    Raises:
        ValueError: If either is below 1.
    """
    for label, value in (
        ("first_n_observations", first_n),
        ("last_n_observations", last_n),
    ):
        if value is not None and value < 1:
            raise ValueError(f"{label} must be >= 1, got {value}")


def check_updated_after(updated_after: datetime | None) -> None:
    """Require a timezone-aware ``updated_after``.

    Args:
        updated_after: The cutoff, if any.

    Raises:
        ValueError: If the datetime is naive.
    """
    if updated_after is not None and updated_after.tzinfo is None:
        raise ValueError(
            "updated_after must be timezone-aware, "
            "e.g. datetime(2024, 1, 1, tzinfo=UTC)"
        )


def non_time_dimensions(schema: Schema) -> list[str]:
    """The dimension ids a positional key covers, in DSD order.

    Args:
        schema: The dataflow schema.

    Returns:
        Every dimension id except ``TIME_PERIOD``.
    """
    return [c.id for c in schema.components.dimensions if c.id != TIME_DIMENSION]


def check_key(key: str | None, schema: Schema) -> None:
    """Reject a positional key with more parts than the dataflow has dimensions.

    Args:
        key: The dot-separated key, if any.
        schema: The dataflow schema.

    Raises:
        ValueError: If the key has too many parts.
    """
    if key is None:
        return
    allowed = non_time_dimensions(schema)
    parts = key.split(".")
    if len(parts) > len(allowed):
        raise ValueError(
            f"key {key!r} has {len(parts)} parts but the dataflow has {len(allowed)} "
            f"non-time dimensions ({', '.join(allowed)}); filter the time dimension "
            "with start_period/end_period"
        )


def check_filters(filters: Filters | None, schema: Schema) -> None:
    """Reject filters on components the dataflow does not have.

    Args:
        filters: Component id to value(s), if any.
        schema: The dataflow schema.

    Raises:
        ValueError: If a key is not a component id, or a value list is empty.
    """
    if not filters:
        return
    known = {c.id for c in schema.components}
    unknown = sorted(set(filters) - known)
    if unknown:
        raise ValueError(
            f"unknown component id(s) {', '.join(unknown)}; "
            f"the dataflow has {', '.join(sorted(known))}"
        )
    for component, value in filters.items():
        if not isinstance(value, str) and len(value) == 0:
            raise ValueError(f"filters[{component!r}] needs at least one value")


def build_components(
    filters: Filters | None, start_period: str | None, end_period: str | None
) -> MultiFilter | None:
    """Translate filters and the time window into a pysdmx filter tree.

    Args:
        filters: Component id to one value (equality) or several (OR).
        start_period: Inclusive lower bound on ``TIME_PERIOD``.
        end_period: Inclusive upper bound on ``TIME_PERIOD``.

    Returns:
        An AND of every condition, or ``None`` when there is none.
    """
    parts: list[TextFilter] = []
    for component, value in (filters or {}).items():
        if isinstance(value, str):
            parts.append(TextFilter(component, Operator.EQUALS, value))
        else:
            parts.append(TextFilter(component, Operator.IN, list(value)))
    if start_period is not None:
        parts.append(
            TextFilter(TIME_DIMENSION, Operator.GREATER_THAN_OR_EQUAL, start_period)
        )
    if end_period is not None:
        parts.append(
            TextFilter(TIME_DIMENSION, Operator.LESS_THAN_OR_EQUAL, end_period)
        )
    if not parts:
        return None
    return MultiFilter(parts, LogicalOperator.AND)


def structure_query(
    artefact_type: str,
    agency: str,
    resource_id: str,
    version: str | None,
    *,
    references: str,
    detail: str,
) -> StructureQuery:
    """Build a structure query.

    Args:
        artefact_type: SDMX artefact type, e.g. ``"dataflow"``, or ``"*"``.
        agency: Agency id or ``"*"``.
        resource_id: Artefact id or ``"*"``.
        version: Version token, or ``None`` to let the service pick the latest.
        references: ``references`` value: ``none``, ``parents``, ``children``,
            ``descendants``, ``all``, ... or an artefact type.
        detail: ``detail`` value: ``full``, ``allstubs``, ``referencestubs``, ...

    Returns:
        The query.

    Raises:
        ValueError: If a vocabulary value is unknown to pysdmx.
    """
    try:
        artefact = StructureType(artefact_type)
    except ValueError as exc:
        raise ValueError(f"unknown artefact type {artefact_type!r}") from exc
    try:
        references_value = StructureReference(references)
    except ValueError as exc:
        raise ValueError(f"unknown references value {references!r}") from exc
    try:
        detail_value = StructureDetail(detail)
    except ValueError as exc:
        raise ValueError(f"unknown detail value {detail!r}") from exc
    return StructureQuery(
        artefact_type=artefact,
        agency_id=agency,
        resource_id=resource_id,
        version=version if version is not None else "~",
        detail=detail_value,
        references=references_value,
    )


def data_query(
    schema: Schema,
    *,
    agency: str,
    resource_id: str,
    version: str,
    key: str | None,
    filters: Filters | None,
    start_period: str | None,
    end_period: str | None,
    updated_after: datetime | None,
    first_n_observations: int | None,
    last_n_observations: int | None,
    attributes: str | Sequence[str],
    measures: str | Sequence[str],
    limit: int | None,
    offset: int | None,
) -> DataQuery:
    """Build a data query after running every generic check.

    Args:
        schema: The dataflow schema, used to validate ``key`` and ``filters``.
        agency: Agency id.
        resource_id: Dataflow id.
        version: Resolved dataflow version.
        key: Positional key over the non-time dimensions, if any.
        filters: Component id to value(s), if any.
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff, if any.
        first_n_observations: ``firstNObservations``, if any.
        last_n_observations: ``lastNObservations``, if any.
        attributes: The ``attributes`` parameter (pysdmx default ``"dsd"``).
        measures: The ``measures`` parameter (pysdmx default ``"all"``).
        limit: Page size, if any.
        offset: Rows to skip, if any.

    Returns:
        The query.

    Raises:
        ValueError: From the generic checks.
    """
    check_key(key, schema)
    check_filters(filters, schema)
    check_paging(limit, offset)
    check_observation_counts(first_n_observations, last_n_observations)
    check_updated_after(updated_after)
    return DataQuery(
        context=DataContext.DATAFLOW,
        agency_id=agency,
        resource_id=resource_id,
        version=version,
        key=key if key is not None else "*",
        components=build_components(filters, start_period, end_period),
        updated_after=updated_after,
        first_n_obs=first_n_observations,
        last_n_obs=last_n_observations,
        obs_dimension=OBSERVATION_DIMENSION,
        attributes=attributes,
        measures=measures,
        offset=offset if offset is not None else 0,
        limit=limit,
    )


def availability_query(
    schema: Schema,
    *,
    agency: str,
    resource_id: str,
    version: str,
    key: str | None,
    filters: Filters | None,
    start_period: str | None,
    end_period: str | None,
    updated_after: datetime | None,
    component_id: str | None,
    mode: Literal["exact", "available"],
) -> AvailabilityQuery:
    """Build an availability query after running the generic checks.

    Args:
        schema: The dataflow schema, used to validate ``key`` and ``filters``.
        agency: Agency id.
        resource_id: Dataflow id.
        version: Resolved dataflow version.
        key: Positional key over the non-time dimensions, if any.
        filters: Component id to value(s), if any.
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff, if any.
        component_id: Restrict the answer to one component, if given.
        mode: ``"exact"`` or ``"available"``.

    Returns:
        The query.

    Raises:
        ValueError: From the generic checks.
    """
    check_key(key, schema)
    check_filters(filters, schema)
    check_updated_after(updated_after)
    return AvailabilityQuery(
        context=DataContext.DATAFLOW,
        agency_id=agency,
        resource_id=resource_id,
        version=version,
        key=key if key is not None else "*",
        component_id=component_id if component_id is not None else "*",
        components=build_components(filters, start_period, end_period),
        updated_after=updated_after,
        mode=AvailabilityMode(mode),
    )


def render(query: Query, api_version: ApiVersion) -> str:
    """The path-and-query string for ``query`` under ``api_version``.

    Args:
        query: A pysdmx query object.
        api_version: The SDMX-REST version whose grammar to use.

    Returns:
        A string starting with ``/``; defaults are omitted.

    Raises:
        pysdmx.errors.Invalid: If the query uses a parameter the version lacks.
    """
    return query.get_url(api_version, True)
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_queries.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: all pass; mypy `Success`. If a rendered URL differs only in parameter order, pysdmx changed its rendering: update the expected string, not the builder.

- [ ] **Step 5: Commit**

```bash
git add src/py_xcore/_queries.py tests/test_queries.py
git commit -m "feat(queries): build SDMX-REST queries with generic validation"
```

---

### Task 7: `SdmxClient` — structures and the schema cache

**Files:**
- Create: `src/py_xcore/client.py` (the `SdmxClient` class; `get_data`, `get_availability` and `XcoreClient` come in Tasks 8 and 9)
- Modify: `tests/fixtures/fxtr_client.py` (add `FakeService`)
- Modify: `tests/conftest.py` (add `fake_service`, `sdmx_client` fixtures)
- Test: `tests/test_client.py`

**Interfaces:**
- Consumes: `Transport` (Task 3), `_decode` (Task 4), `_queries` (Task 6).
- Produces: `class SdmxClient(base_url: str, *, api_version: ApiVersion = ApiVersion.V2_0_0, data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0, validate: bool = False, timeout: float = 60.0, http_client: httpx.Client | None = None)` with `get_structures`, `get_dataflows`, `get_dataflow`, `get_data_structure`, `get_codelist`, `get_schema`, `close`, context-manager support, and the hook methods `_prepare_structure_message(body) -> bytes`, `_check_version(version) -> None`, `_check_data_arguments(schema, *, filters, attributes, measures, limit, offset) -> None`, `_check_availability_arguments(*, updated_after) -> None`. Internally `_resolve(agency, resource_id, version) -> _ResolvedDataflow(dataflow, schema)`.
- Test fixture: `FakeService()` callable handler with `.requests`, `.urls`, `.structure_body`, `.data_body`, `.availability_body` and `.client() -> httpx.Client`.

- [ ] **Step 1: Add `FakeService` to `tests/fixtures/fxtr_client.py`**

Append to the file:

```python
class FakeService:
    """An ``httpx.MockTransport`` handler serving captured payloads.

    Routes on the request path: ``/structure/codelist/`` gets the codelist
    message, ``/structure/datastructure/`` the DSD capture, any other
    ``/structure/`` path ``structure_body``; ``/availability/`` gets
    ``availability_body``; ``/data/`` gets ``data_body``. A path containing
    ``/NOPE/`` answers ``404`` with the captured body. Every request is recorded.
    """

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.structure_body: bytes = descendants_message()
        self.data_body: bytes = example_bytes("data.csv")
        self.availability_body: bytes = example_bytes("availability-exact.json")

    @property
    def urls(self) -> list[str]:
        """Every URL requested so far, in order."""
        return [str(request.url) for request in self.requests]

    def client(self) -> httpx.Client:
        """A client whose transport is this fake; the caller closes it."""
        return httpx.Client(transport=httpx.MockTransport(self))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if "/NOPE/" in path:
            return _json_response(404, example_bytes("error-notfound.json"))
        if "/structure/codelist/" in path:
            return _structure_response(codelist_message())
        if "/structure/datastructure/" in path:
            return _structure_response(example_bytes("structure-datastructure.json"))
        if "/structure" in path:
            return _structure_response(self.structure_body)
        if "/availability/" in path:
            return _json_response(200, self.availability_body)
        if "/data/" in path:
            return httpx.Response(
                200,
                content=self.data_body,
                headers={"content-type": "application/vnd.sdmx.data+csv"},
            )
        return _json_response(400, b'{"message":"resource is not an artefact name"}')


def _structure_response(body: bytes) -> httpx.Response:
    return httpx.Response(
        200,
        content=body,
        headers={"content-type": "application/vnd.sdmx.structure+json;version=2.0.0"},
    )


def _json_response(status: int, body: bytes) -> httpx.Response:
    return httpx.Response(
        status, content=body, headers={"content-type": "application/json"}
    )
```

and add `import httpx` to the imports at the top of the file as its own third-party group: after the blank line that follows `from typing import Any`, and before the blank line that precedes `from tests.fixtures.fxtr_openapi import EXAMPLES_DIR`.

- [ ] **Step 2: Add the client fixtures to `tests/conftest.py`**

Add these imports next to the existing ones:

```python
from collections.abc import Iterator

from py_xcore.client import SdmxClient
from tests.fixtures.fxtr_client import BASE_URL, FakeService, descendants_message
```

(replace the existing `from tests.fixtures.fxtr_client import descendants_message` line) and append these fixtures at the end of the file:

```python
@pytest.fixture
def fake_service() -> FakeService:
    """A fresh fake service per test: it records requests, so never shared."""
    return FakeService()


@pytest.fixture
def sdmx_client(fake_service: FakeService) -> Iterator[SdmxClient]:
    """A generic client wired to the fake service, closed after the test."""
    http_client = fake_service.client()
    with SdmxClient(BASE_URL, http_client=http_client) as client:
        yield client
    http_client.close()
```

- [ ] **Step 3: Write the failing tests**

`tests/test_client.py`:

```python
"""Tests for py_xcore.client."""

import pytest
from pysdmx.api.qb import ApiVersion, DataFormat
from pysdmx.errors import Invalid
from pysdmx.model import Codelist, Dataflow, DataStructureDefinition

from py_xcore.client import SdmxClient
from py_xcore.errors import ServiceInternalError, ServiceNotFoundError
from tests.fixtures.fxtr_client import BASE_URL, FakeService, example_bytes


class TestSdmxClientConstruction:
    def test_rejects_sdmx_json_data_formats(self) -> None:
        with pytest.raises(ValueError, match="cannot be read by pysdmx"):
            SdmxClient(BASE_URL, data_format=DataFormat.SDMX_JSON_2_0_0)

    def test_defaults_to_the_sdmx_3_0_baseline(self) -> None:
        with SdmxClient(BASE_URL) as client:
            assert client.api_version is ApiVersion.V2_0_0
            assert client.data_format is DataFormat.SDMX_CSV_2_0_0
            assert client.validate is False

    def test_close_leaves_an_injected_client_open(
        self, fake_service: FakeService
    ) -> None:
        http_client = fake_service.client()
        SdmxClient(BASE_URL, http_client=http_client).close()
        assert not http_client.is_closed
        http_client.close()


class TestSdmxClientStructures:
    def test_get_dataflows_lists_every_agency_by_default(
        self, sdmx_client, fake_service
    ) -> None:
        dataflows = sdmx_client.get_dataflows()
        assert [flow.id for flow in dataflows] == ["MILLED_RICE"]
        assert fake_service.urls == [f"{BASE_URL}/structure/dataflow"]

    def test_get_dataflows_for_one_agency(self, sdmx_client, fake_service) -> None:
        sdmx_client.get_dataflows("TN1")
        assert fake_service.urls == [f"{BASE_URL}/structure/dataflow/TN1"]

    def test_get_dataflow_returns_the_artefact(self, sdmx_client, fake_service) -> None:
        dataflow = sdmx_client.get_dataflow("TN1", "MILLED_RICE", "1.0")
        assert isinstance(dataflow, Dataflow)
        assert dataflow.name == "Milled rice"
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE/1.0"
        ]

    def test_get_data_structure_returns_the_artefact(
        self, sdmx_client, fake_service
    ) -> None:
        dsd = sdmx_client.get_data_structure("TN1", "MILLED_RICE")
        assert isinstance(dsd, DataStructureDefinition)
        assert fake_service.urls == [
            f"{BASE_URL}/structure/datastructure/TN1/MILLED_RICE"
        ]

    def test_get_codelist_returns_the_artefact(self, sdmx_client) -> None:
        codelist = sdmx_client.get_codelist("TN1", "CL_PROVINCES", "1.0")
        assert isinstance(codelist, Codelist)
        assert len(codelist.items) == 26

    def test_get_structures_passes_vocabulary_through(
        self, sdmx_client, fake_service
    ) -> None:
        message = sdmx_client.get_structures(
            "dataflow", "TN1", references="children", detail="allstubs"
        )
        assert len(message.get_dataflows()) == 1
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1?detail=allstubs&references=children"
        ]

    def test_get_dataflow_rejects_wildcards(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.get_dataflow("*", "MILLED_RICE")

    def test_missing_artefact_is_a_not_found_error(self, sdmx_client) -> None:
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            sdmx_client.get_dataflow("TN1", "NOPE", "1.0")

    def test_empty_result_is_a_not_found_error(self, sdmx_client, fake_service) -> None:
        """A 200 whose message holds artefacts, but no dataflow, is a miss."""
        fake_service.structure_body = example_bytes("structure-datastructure.json")
        with pytest.raises(ServiceNotFoundError, match="no dataflow"):
            sdmx_client.get_dataflow("TN1", "MILLED_RICE", "1.0")


class TestSdmxClientSchema:
    def test_get_schema_resolves_the_dataflow(self, sdmx_client, fake_service) -> None:
        schema = sdmx_client.get_schema("TN1", "MILLED_RICE")
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE?references=descendants"
        ]

    def test_get_schema_is_cached_per_client(self, sdmx_client, fake_service) -> None:
        first = sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        second = sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert first is second
        assert len(fake_service.requests) == 1

    def test_get_schema_caches_under_the_resolved_version(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE")
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert len(fake_service.requests) == 1

    def test_get_schema_does_not_filter_structure_arrays(
        self, sdmx_client, fake_service
    ) -> None:
        """The generic client passes the message to pysdmx untouched (P-04)."""
        fake_service.structure_body = example_bytes("structure-references-all.json")
        with pytest.raises(ServiceInternalError, match="could not be read") as info:
            sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert isinstance(info.value.__cause__, Invalid)
        assert info.value.url.endswith("?references=descendants")

    def test_get_schema_rejects_wildcards(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.get_schema("TN1", "*")
```

- [ ] **Step 4: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_client.py -v
```
Expected: `ModuleNotFoundError: No module named 'py_xcore.client'`.

- [ ] **Step 5: Implement `src/py_xcore/client.py`**

```python
"""The generic SDMX-REST client and the xcore profile."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Literal, Self, TypeVar

import httpx
from pysdmx.api.qb import ApiVersion, DataFormat, StructureFormat, StructureQuery
from pysdmx.errors import PysdmxError
from pysdmx.io.pd import PandasDataset
from pysdmx.model import Codelist, Dataflow, DataStructureDefinition, Schema
from pysdmx.model.message import StructureMessage

from py_xcore import _decode, _queries
from py_xcore._queries import Filters
from py_xcore._transport import Transport
from py_xcore.availability import Availability, parse_availability
from py_xcore.errors import ServiceInternalError, ServiceNotFoundError

#: ``Accept`` header for structure and availability queries.
STRUCTURE_ACCEPT: str = StructureFormat.SDMX_JSON_2_0_0.value

T = TypeVar("T")


@dataclass(frozen=True)
class _ResolvedDataflow:
    """What one ``references=descendants`` call yields, cached per client."""

    dataflow: Dataflow
    schema: Schema


class SdmxClient:
    """A client for any SDMX-REST 2.x service.

    Structures come back as pysdmx model objects, data as a pysdmx
    ``PandasDataset`` typed by the dataflow's schema, availability as
    :class:`~py_xcore.availability.Availability`. Data and availability queries
    resolve the dataflow's schema first (one cached structure request), which is
    what validates keys and filters and settles the version sent.

    Args:
        base_url: The service root, e.g. ``https://stats.bis.org/api/v2``.
        api_version: The SDMX-REST version whose URL grammar to use. It also
            decides which parameters are legal; ``offset`` needs 2.2 or later.
        data_format: The format data is requested in. Must be one pysdmx can
            read: SDMX-CSV, or SDMX-ML with the ``pysdmx[xml]`` extra installed.
        validate: Run pysdmx's JSON-schema validation on structure messages.
            Off by default because real services declare versions they do not
            emit.
        timeout: Seconds to wait for a response.
        http_client: An existing ``httpx.Client`` to send through (proxies,
            certificates, tests). It is not closed by :meth:`close`.

    Raises:
        ValueError: If ``data_format`` is an SDMX-JSON format.
    """

    def __init__(
        self,
        base_url: str,
        *,
        api_version: ApiVersion = ApiVersion.V2_0_0,
        data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0,
        validate: bool = False,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        # WORKAROUND(P-01): pysdmx has no SDMX-JSON data reader.
        if "json" in data_format.value:
            raise ValueError(
                f"{data_format.name} cannot be read by pysdmx; "
                "choose an SDMX-CSV or SDMX-ML format"
            )
        # WORKAROUND(P-03, D-32, D-39): validation is off by default because
        # pysdmx validates against the version a message declares, and xcore
        # declares one it does not emit.
        self.api_version = api_version
        self.data_format = data_format
        self.validate = validate
        self._transport = Transport(base_url, timeout=timeout, http_client=http_client)
        self._cache: dict[tuple[str, str, str | None], _ResolvedDataflow] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Release the HTTP connection pool this client created."""
        self._transport.close()

    # -- structures ---------------------------------------------------------

    def get_structures(
        self,
        artefact_type: str,
        agency: str = "*",
        resource_id: str = "*",
        version: str | None = None,
        *,
        references: str = "none",
        detail: str = "full",
    ) -> StructureMessage:
        """Run a raw structure query.

        Args:
            artefact_type: Any artefact type the service accepts, e.g.
                ``"dataflow"``, ``"codelist"``, or ``"*"``.
            agency: Agency id, or ``"*"``.
            resource_id: Artefact id, or ``"*"``.
            version: Version token, or ``None`` for the service's latest.
            references: The SDMX ``references`` parameter.
            detail: The SDMX ``detail`` parameter.

        Returns:
            The parsed message; use its ``get_*`` methods.

        Raises:
            ValueError: If a vocabulary value is unknown.
            ServiceError: If the service fails the request.
        """
        query = _queries.structure_query(
            artefact_type,
            agency,
            resource_id,
            version,
            references=references,
            detail=detail,
        )
        return self._fetch_structures(query)[1]

    def get_dataflows(self, agency: str = "*") -> list[Dataflow]:
        """List the dataflows of one agency, or of all.

        Args:
            agency: Agency id, or ``"*"`` for every agency.

        Returns:
            The dataflows, possibly empty.

        Raises:
            ServiceError: If the service fails the request.
        """
        return self.get_structures("dataflow", agency).get_dataflows()

    def get_dataflow(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Dataflow:
        """Fetch one dataflow.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.

        Returns:
            The dataflow.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such dataflow.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "dataflow", agency, resource_id, version, references="none", detail="full"
        )
        url, message = self._fetch_structures(query)
        return self._single(message.get_dataflows(), "dataflow", url)

    def get_data_structure(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> DataStructureDefinition:
        """Fetch one data structure definition.

        Args:
            agency: Agency id.
            resource_id: DSD id.
            version: Version, or ``None`` for the latest.

        Returns:
            The data structure definition.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such DSD.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "datastructure",
            agency,
            resource_id,
            version,
            references="none",
            detail="full",
        )
        url, message = self._fetch_structures(query)
        return self._single(
            message.get_data_structure_definitions(), "data structure", url
        )

    def get_codelist(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Codelist:
        """Fetch one codelist with all its codes.

        Args:
            agency: Agency id.
            resource_id: Codelist id.
            version: Version, or ``None`` for the latest.

        Returns:
            The codelist.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such codelist.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "codelist", agency, resource_id, version, references="none", detail="full"
        )
        url, message = self._fetch_structures(query)
        return self._single(message.get_codelists(), "codelist", url)

    def get_schema(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Schema:
        """The dataflow's schema: components, codes and data types.

        One structure request per dataflow and client; the result is cached.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.

        Returns:
            A schema whose ``context`` is ``"dataflow"``.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceError: If the service fails the request or its answer is
                unusable.
        """
        return self._resolve(agency, resource_id, version).schema

    # -- hooks overridden by profiles ------------------------------------------

    def _prepare_structure_message(self, body: bytes) -> bytes:
        """Adjust a structure message before pysdmx decodes it. Identity here."""
        return body

    def _check_version(self, version: str | None) -> None:
        """Reject version tokens the service cannot resolve. Accepts all here."""

    def _check_data_arguments(
        self,
        schema: Schema,
        *,
        filters: Filters | None,
        attributes: str | Sequence[str],
        measures: str | Sequence[str],
        limit: int | None,
        offset: int | None,
    ) -> None:
        """Profile rules for ``get_data``; the generic checks run in ``_queries``."""

    def _check_availability_arguments(self, *, updated_after: datetime | None) -> None:
        """Profile rules for ``get_availability``."""

    # -- internals ----------------------------------------------------------

    def _fetch_structures(self, query: StructureQuery) -> tuple[str, StructureMessage]:
        url = _queries.render(query, self.api_version)
        body = self._prepare_structure_message(
            self._transport.get(url, accept=STRUCTURE_ACCEPT)
        )
        message = self._decode(
            url, lambda: _decode.read_structures(body, validate=self.validate)
        )
        return url, message

    def _resolve(
        self, agency: str, resource_id: str, version: str | None
    ) -> _ResolvedDataflow:
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        cache_key = (agency, resource_id, version)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        query = _queries.structure_query(
            "dataflow",
            agency,
            resource_id,
            version,
            references="descendants",
            detail="full",
        )
        url = _queries.render(query, self.api_version)
        body = self._prepare_structure_message(
            self._transport.get(url, accept=STRUCTURE_ACCEPT)
        )
        message = self._decode(
            url, lambda: _decode.read_structures(body, validate=self.validate)
        )
        dataflow, schema = self._decode(url, lambda: _decode.dataflow_schema(message))
        resolved = _ResolvedDataflow(dataflow=dataflow, schema=schema)
        self._cache[cache_key] = resolved
        self._cache[(agency, resource_id, dataflow.version)] = resolved
        return resolved

    def _decode(self, url: str, decode: Callable[[], T]) -> T:
        try:
            return decode()
        except PysdmxError as exc:
            raise ServiceInternalError(
                f"Unusable response from {url}: {exc}", url=url, status_code=200
            ) from exc

    def _single(self, items: list[T], kind: str, url: str) -> T:
        if not items:
            raise ServiceNotFoundError(
                f"The service returned no {kind} for {url}", url=url, status_code=200
            )
        if len(items) > 1:
            raise ServiceInternalError(
                f"Expected one {kind} from {url}, got {len(items)}",
                url=url,
                status_code=200,
            )
        return items[0]
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_client.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: 17 passed; mypy `Success`. The unused imports (`datetime`, `Literal`, `PandasDataset`, `Availability`, `parse_availability`) are used by Task 8; if ruff flags them now, keep the file as written and proceed to Task 8 before committing — or commit with the imports removed and re-add them in Task 8. Prefer the second: remove what ruff flags, commit, re-add in Task 8.

- [ ] **Step 7: Commit**

```bash
git add src/py_xcore/client.py tests/fixtures/fxtr_client.py tests/conftest.py tests/test_client.py
git commit -m "feat(client): add SdmxClient structure and schema queries"
```

---

### Task 8: `SdmxClient` — data and availability

**Files:**
- Modify: `src/py_xcore/client.py` (add `get_data`, `get_availability`)
- Test: `tests/test_client.py` (append two classes)

**Interfaces:**
- Consumes: `_resolve`, the hooks, `_decode.read_dataset`, `parse_availability`, `_queries.data_query` / `availability_query`.
- Produces: `SdmxClient.get_data(...) -> PandasDataset` and `SdmxClient.get_availability(...) -> Availability` with the signatures from spec §5.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_client.py`:

```python
class TestSdmxClientData:
    def test_get_data_returns_a_typed_dataset(self, sdmx_client, fake_service) -> None:
        dataset = sdmx_client.get_data("TN1", "MILLED_RICE")
        assert dataset.data.shape == (97, 6)
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert "SOURCE" in dataset.data.columns  # varies per row, so kept (D-53)
        assert dataset.attributes == {}
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_get_data_resolves_the_schema_first_then_requests_csv(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data("TN1", "MILLED_RICE")
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE?references=descendants",
            f"{BASE_URL}/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions",
        ]
        data_request = fake_service.requests[1]
        assert (
            data_request.headers["accept"]
            == "application/vnd.sdmx.data+csv;version=2.0.0"
        )

    def test_get_data_reuses_the_cached_schema(self, sdmx_client, fake_service) -> None:
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="ASIKHM005.TONES.A")
        paths = [request.url.path for request in fake_service.requests]
        assert paths.count("/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0") == 1
        assert paths[-1] == "/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES.A"

    def test_get_data_encodes_filters_in_the_query(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data(
            "TN1",
            "MILLED_RICE",
            "1.0",
            filters={"REF_AREA": ["ASIKHM001", "ASIKHM002"]},
            start_period="2015",
            end_period="2016",
        )
        assert fake_service.requests[-1].url.raw_path == (
            b"/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c%5BREF_AREA%5D=ASIKHM001,ASIKHM002"
            b"&c%5BTIME_PERIOD%5D=ge:2015%2Ble:2016&dimensionAtObservation=AllDimensions"
        )

    def test_get_data_returns_an_empty_typed_dataset(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.data_body = fake_service.data_body.split(b"\n", 1)[0] + b"\n"
        dataset = sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        assert dataset.data.shape == (0, 5)
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"

    def test_get_data_offset_needs_api_version_2_2(self, sdmx_client) -> None:
        with pytest.raises(Invalid, match="offset is not supported"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", limit=5, offset=5)

    def test_get_data_rejects_unknown_filter_components(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", filters={"NOPE": "X"})

    def test_get_data_wraps_an_unreadable_body(self, sdmx_client, fake_service) -> None:
        fake_service.data_body = example_bytes("data-flat.json")
        with pytest.raises(ServiceInternalError, match="Unusable response") as info:
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        assert info.value.url.endswith("dimensionAtObservation=AllDimensions")

    def test_get_data_propagates_not_found(self, sdmx_client) -> None:
        with pytest.raises(ServiceNotFoundError):
            sdmx_client.get_data("TN1", "NOPE", "1.0")


class TestSdmxClientAvailability:
    def test_get_availability_returns_the_decoded_result(
        self, sdmx_client, fake_service
    ) -> None:
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.observation_count == 97
        assert len(result.values["REF_AREA"]) == 26
        assert (
            fake_service.urls[-1]
            == f"{BASE_URL}/availability/dataflow/TN1/MILLED_RICE/1.0"
        )

    def test_get_availability_sends_filters_mode_and_component(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_availability(
            "TN1",
            "MILLED_RICE",
            "1.0",
            filters={"FREQ": "A"},
            component_id="REF_AREA",
            mode="available",
        )
        assert fake_service.requests[-1].url.raw_path == (
            b"/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*/REF_AREA?c%5BFREQ%5D=A&mode=available"
        )

    def test_get_availability_returns_the_empty_result(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.availability_body = example_bytes("availability-empty.json")
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.observation_count == 0
        assert result.time_range is None
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_client.py -v -k "Data or Availability"
```
Expected: `AttributeError: 'SdmxClient' object has no attribute 'get_data'`.

- [ ] **Step 3: Add the two methods to `SdmxClient`**

Insert after `get_schema` (before the hooks section) in `src/py_xcore/client.py`, and make sure `datetime`, `Literal`, `PandasDataset`, `Availability` and `parse_availability` are imported as listed in Task 7. The block is shown at module level so that it formats as a snippet: indent every line by four more spaces when pasting it inside the class (`ruff format` then normalises the blank lines):

```python
# -- availability -------------------------------------------------------


def get_availability(
    self,
    agency: str,
    resource_id: str,
    version: str | None = None,
    *,
    key: str | None = None,
    filters: Filters | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    updated_after: datetime | None = None,
    component_id: str | None = None,
    mode: Literal["exact", "available"] = "exact",
) -> Availability:
    """What the dataflow can answer for a query.

    Args:
        agency: Agency id.
        resource_id: Dataflow id.
        version: Version, or ``None`` for the latest.
        key: Positional key over the non-time dimensions.
        filters: Component id to one value, or several (OR).
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff.
        component_id: Restrict the answer to one component.
        mode: ``"exact"`` (values matching the query) or ``"available"``
            (values that would still match if the query were relaxed).

    Returns:
        The available values, time range and observation count.

    Raises:
        ValueError: If an argument fails validation.
        ServiceError: If the service fails the request or its answer is
            unusable.
    """
    resolved = self._resolve(agency, resource_id, version)
    self._check_availability_arguments(updated_after=updated_after)
    query = _queries.availability_query(
        resolved.schema,
        agency=agency,
        resource_id=resource_id,
        version=resolved.dataflow.version,
        key=key,
        filters=filters,
        start_period=start_period,
        end_period=end_period,
        updated_after=updated_after,
        component_id=component_id,
        mode=mode,
    )
    url = _queries.render(query, self.api_version)
    body = self._transport.get(url, accept=STRUCTURE_ACCEPT)
    return self._decode(url, lambda: parse_availability(body))


# -- data ---------------------------------------------------------------


def get_data(
    self,
    agency: str,
    resource_id: str,
    version: str | None = None,
    *,
    key: str | None = None,
    filters: Filters | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    updated_after: datetime | None = None,
    first_n_observations: int | None = None,
    last_n_observations: int | None = None,
    attributes: str | Sequence[str] = "dsd",
    measures: str | Sequence[str] = "all",
    limit: int | None = None,
    offset: int | None = None,
) -> PandasDataset:
    """Pull observations into a pandas-backed dataset.

    The dataflow's schema is resolved first (cached), so keys and filters
    are validated before anything is sent, the version in the URL is always
    explicit, and the frame's columns get the schema's data types.

    Args:
        agency: Agency id.
        resource_id: Dataflow id.
        version: Version, or ``None`` for the latest.
        key: Positional key over the non-time dimensions (``.`` separates,
            an empty part is a wildcard, ``,`` is OR).
        filters: Component id to one value, or several (OR); values are
            sent verbatim.
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff; only later changes are
            returned. The dataset's ``action`` is then informational.
        first_n_observations: Keep the first N observations per series.
        last_n_observations: Keep the last N observations per series.
        attributes: The SDMX ``attributes`` parameter.
        measures: The SDMX ``measures`` parameter.
        limit: Page size.
        offset: Rows to skip (needs ``api_version`` 2.2 or later).

    Returns:
        One dataset; ``.data`` is the DataFrame, ``.structure`` the dataflow
        schema. A dataset-level attribute whose value is constant moves into
        ``.attributes``; one whose value varies stays as a column and is
        logged (D-53). An empty result has zero rows and the schema's
        columns. Rows that carry only attributes (SDMX-CSV 2.0 group or
        series rows) come back as rows with an empty ``TIME_PERIOD`` and a
        measure that is ``""`` when the DSD types it as a string and null
        when it is numeric (P-12).

    Raises:
        ValueError: If an argument fails validation.
        pysdmx.errors.Invalid: If a parameter is not legal for
            ``api_version``.
        ServiceError: If the service fails the request or its answer is
            unusable.
    """
    resolved = self._resolve(agency, resource_id, version)
    self._check_data_arguments(
        resolved.schema,
        filters=filters,
        attributes=attributes,
        measures=measures,
        limit=limit,
        offset=offset,
    )
    query = _queries.data_query(
        resolved.schema,
        agency=agency,
        resource_id=resource_id,
        version=resolved.dataflow.version,
        key=key,
        filters=filters,
        start_period=start_period,
        end_period=end_period,
        updated_after=updated_after,
        first_n_observations=first_n_observations,
        last_n_observations=last_n_observations,
        attributes=attributes,
        measures=measures,
        limit=limit,
        offset=offset,
    )
    url = _queries.render(query, self.api_version)
    body = self._transport.get(url, accept=self.data_format.value)

    def decode() -> PandasDataset:
        return _decode.read_dataset(body, schema=resolved.schema)

    return self._decode(url, decode)
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_client.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: all pass; mypy `Success`.

- [ ] **Step 5: Commit**

```bash
git add src/py_xcore/client.py tests/test_client.py
git commit -m "feat(client): add data and availability queries"
```

---

### Task 9: `XcoreClient` — the xcore profile

**Files:**
- Modify: `src/py_xcore/client.py` (append `XcoreClient`)
- Modify: `tests/conftest.py` (add the `xcore_client` fixture)
- Test: `tests/test_client.py` (append one class)

**Interfaces:**
- Produces: `class XcoreClient(SdmxClient)` with the same constructor signature, `api_version` defaulting to `ApiVersion.V2_2_2`, and the four hooks overridden. Every override carries a `WORKAROUND(...)` marker.

- [ ] **Step 1: Add the `xcore_client` fixture**

In `tests/conftest.py`, change the client import to `from py_xcore.client import SdmxClient, XcoreClient` and append:

```python
@pytest.fixture
def xcore_client(fake_service: FakeService) -> Iterator[XcoreClient]:
    """An xcore-profile client wired to the fake service, closed after the test."""
    http_client = fake_service.client()
    with XcoreClient(BASE_URL, http_client=http_client) as client:
        yield client
    http_client.close()
```

- [ ] **Step 2: Write the failing tests**

Append to `tests/test_client.py` (add `from datetime import UTC, datetime` and `from py_xcore.client import SdmxClient, XcoreClient` to the imports):

```python
class TestXcoreClient:
    def test_defaults_to_api_version_2_2_2(self) -> None:
        with XcoreClient(BASE_URL) as client:
            assert client.api_version is ApiVersion.V2_2_2
            assert isinstance(client, SdmxClient)

    def test_filters_structure_arrays_pysdmx_cannot_decode(
        self, xcore_client, fake_service
    ) -> None:
        fake_service.structure_body = example_bytes("structure-references-all.json")
        schema = xcore_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_get_structures_drops_the_unconsumed_arrays(
        self, xcore_client, fake_service
    ) -> None:
        fake_service.structure_body = example_bytes("structure-references-all.json")
        message = xcore_client.get_structures(
            "dataflow", "TN1", "MILLED_RICE", "1.0", references="all"
        )
        assert len(message.get_codelists()) == 3
        assert message.get_metadata_structures() == []

    @pytest.mark.parametrize("version", ["+", "all"])
    def test_rejects_unresolvable_version_tokens(self, xcore_client, version) -> None:
        with pytest.raises(ValueError, match="use None for the latest version"):
            xcore_client.get_schema("TN1", "MILLED_RICE", version)

    def test_accepts_limit_and_offset_together(
        self, xcore_client, fake_service
    ) -> None:
        xcore_client.get_data("TN1", "MILLED_RICE", "1.0", limit=3, offset=3)
        assert fake_service.urls[-1].endswith(
            "dimensionAtObservation=AllDimensions&offset=3&limit=3"
        )

    def test_rejects_offset_without_limit(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="offset without limit"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", offset=3)

    @pytest.mark.parametrize("attributes", ["none", "obs", "series", "TYPO"])
    def test_rejects_attribute_values_that_strip_data(
        self, xcore_client, attributes
    ) -> None:
        with pytest.raises(ValueError, match="attributes must be 'all' or 'dsd'"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", attributes=attributes)

    def test_rejects_measure_values_that_strip_data(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="measures must be 'all'"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", measures="none")

    def test_rejects_time_period_in_filters(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="start_period/end_period"):
            xcore_client.get_data(
                "TN1", "MILLED_RICE", "1.0", filters={"TIME_PERIOD": "2016"}
            )

    def test_rejects_updated_after_on_availability(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="ignores updatedAfter on /availability"):
            xcore_client.get_availability(
                "TN1",
                "MILLED_RICE",
                "1.0",
                updated_after=datetime(2020, 1, 1, tzinfo=UTC),
            )

    def test_generic_rules_still_apply(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="4 parts but the dataflow has 3"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", key="A.B.C.D")
```

- [ ] **Step 3: Run the tests to verify they fail**

```bash
uv run --group spec python -m pytest tests/test_client.py -v -k Xcore
```
Expected: `ImportError: cannot import name 'XcoreClient'`.

- [ ] **Step 4: Append `XcoreClient` to `src/py_xcore/client.py`**

```python
class XcoreClient(SdmxClient):
    """`SdmxClient` configured for the xcore service.

    Every difference from the base class answers an entry in
    ``docs/api/DEVIATIONS.md`` or ``docs/upstream/pysdmx-issues.md`` and is
    listed in ``docs/upstream/workarounds.md`` with the condition for its
    removal. Arguments are those of :class:`SdmxClient`; ``api_version``
    defaults to SDMX-REST 2.2.2 because xcore implements the ``limit`` and
    ``offset`` parameters that arrived in that revision. ``get_structures``
    returns only the artefact arrays the client consumes; the others are
    dropped before decoding (P-04).
    """

    def __init__(
        self,
        base_url: str,
        *,
        api_version: ApiVersion = ApiVersion.V2_2_2,
        data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0,
        validate: bool = False,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        # WORKAROUND(D-14): limit/offset are SDMX-REST 2.2 surface that xcore
        # implements on an otherwise 2.0.0 service.
        super().__init__(
            base_url,
            api_version=api_version,
            data_format=data_format,
            validate=validate,
            timeout=timeout,
            http_client=http_client,
        )

    def _prepare_structure_message(self, body: bytes) -> bytes:
        """Keep only the artefact arrays the client consumes."""
        # WORKAROUND(P-04): pysdmx rejects xcore's metadataStructures, which
        # every descendants query carries.
        return _decode.keep_structure_arrays(body)

    def _check_version(self, version: str | None) -> None:
        """Reject the version tokens xcore cannot resolve."""
        # WORKAROUND(D-04): `+` resolves to nothing and `all` is refused.
        if version in {"+", "all"}:
            raise ValueError(
                f"version {version!r} is not resolvable by xcore; "
                "use None for the latest version"
            )

    def _check_data_arguments(
        self,
        schema: Schema,
        *,
        filters: Filters | None,
        attributes: str | Sequence[str],
        measures: str | Sequence[str],
        limit: int | None,
        offset: int | None,
    ) -> None:
        """Reject the parameter values on which xcore silently loses data."""
        # WORKAROUND(D-11): any attributes value other than all/dsd strips
        # every attribute with a 200.
        if attributes not in ("all", "dsd"):
            raise ValueError(
                f"attributes must be 'all' or 'dsd' on xcore, got {attributes!r}"
            )
        # WORKAROUND(D-12): any measures value other than all strips the measure
        # and shifts an attribute into its place.
        if measures != "all":
            raise ValueError(f"measures must be 'all' on xcore, got {measures!r}")
        # WORKAROUND(D-14): offset without limit returns nothing.
        if offset is not None and limit is None:
            raise ValueError(
                "offset without limit returns nothing on xcore; pass limit too"
            )
        # WORKAROUND(D-13): the time dimension needs a range operator, which
        # equality filters cannot express.
        if filters and _queries.TIME_DIMENSION in filters:
            raise ValueError(
                "xcore requires an operator on TIME_PERIOD; "
                "use start_period/end_period instead of filters"
            )

    def _check_availability_arguments(self, *, updated_after: datetime | None) -> None:
        """Reject the availability parameter xcore validates and then ignores."""
        # WORKAROUND(D-17): updatedAfter is format-checked then ignored.
        if updated_after is not None:
            raise ValueError(
                "xcore ignores updatedAfter on /availability; do not pass it"
            )
```

- [ ] **Step 5: Run the tests to verify they pass**

```bash
uv run --group spec python -m pytest tests/test_client.py -v
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
```
Expected: all pass; mypy `Success`.

- [ ] **Step 6: Commit**

```bash
git add src/py_xcore/client.py tests/conftest.py tests/test_client.py
git commit -m "feat(client): add the XcoreClient profile"
```

---

### Task 10: Public API, template removal and the workaround registry test

**Files:**
- Modify: `src/py_xcore/__init__.py`
- Delete: `src/py_xcore/example.py`, `tests/test_example.py`, `tests/fixtures/fxtr_example.py`
- Modify: `tests/conftest.py` (drop `sample_words`)
- Modify: `great-docs.yml:90-107`
- Modify: `docs/upstream/workarounds.md` (code locations)
- Test: `tests/test_workarounds.py`

**Interfaces:**
- Produces: `from py_xcore import SdmxClient, XcoreClient, Availability, ServiceError, ...` and the re-exported pysdmx types `ApiVersion`, `DataFormat`, `Codelist`, `Dataflow`, `DataStructureDefinition`, `PandasDataset`, `Schema`, `StructureMessage`.

- [ ] **Step 1: Write the failing registry test**

`tests/test_workarounds.py`:

```python
"""Every workaround in src/ names a registered upstream issue, and vice versa."""

import re
from pathlib import Path

from tests.fixtures.fxtr_openapi import REPO_ROOT, deviation_entries

SRC_DIR = REPO_ROOT / "src" / "py_xcore"
PYSDMX_ISSUES = REPO_ROOT / "docs" / "upstream" / "pysdmx-issues.md"
WORKAROUNDS = REPO_ROOT / "docs" / "upstream" / "workarounds.md"

MARKER = re.compile(r"WORKAROUND\(([^)]*)\)")
ISSUE_ID = re.compile(r"[DP]-\d{2}")
#: Location cells that legitimately carry no marker.
UNMARKED_LOCATIONS = ("no marker", "docstrings")


def registered_ids() -> set[str]:
    ids = set(deviation_entries())
    text = PYSDMX_ISSUES.read_text(encoding="utf-8")
    ids.update(re.findall(r"^### (P-\d{2}) — ", text, re.MULTILINE))
    return ids


def marker_ids() -> dict[str, set[Path]]:
    found: dict[str, set[Path]] = {}
    for path in sorted(SRC_DIR.glob("*.py")):
        for match in MARKER.finditer(path.read_text(encoding="utf-8")):
            for issue_id in ISSUE_ID.findall(match.group(1)):
                found.setdefault(issue_id, set()).add(path)
    return found


def active_rows() -> list[tuple[str, list[str], str]]:
    """(workaround, ids, location) for every row of the Active table."""
    text = WORKAROUNDS.read_text(encoding="utf-8")
    section = text.split("## Active", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[0] in ("Workaround", "") or set(cells[0]) <= {"-"}:
            continue
        rows.append((cells[0], ISSUE_ID.findall(cells[1]), cells[2]))
    return rows


def test_markers_exist() -> None:
    assert marker_ids(), "no WORKAROUND(...) markers found in src/"


def test_every_marker_names_a_registered_id() -> None:
    unknown = set(marker_ids()) - registered_ids()
    assert not unknown, f"markers name unregistered ids: {sorted(unknown)}"


def test_every_located_workaround_row_has_a_marker() -> None:
    markers = marker_ids()
    missing = [
        (workaround, issue_id)
        for workaround, ids, location in active_rows()
        if not any(hint in location for hint in UNMARKED_LOCATIONS)
        for issue_id in ids
        if issue_id not in markers
    ]
    assert not missing, f"rows without a marker in src/: {missing}"


def test_active_table_parses() -> None:
    assert len(active_rows()) >= 15
```

- [ ] **Step 2: Run it to see what is missing**

```bash
uv run --group spec python -m pytest tests/test_workarounds.py -v
```
Expected: 4 passed — every marker already exists after Task 9. If a row's ids lack a marker, add the marker in code; never edit the table to fit the code.

- [ ] **Step 3: Replace `src/py_xcore/__init__.py`**

```python
"""SDMX-REST clients: a generic one, and the profile for the xcore service.

Everything public is importable from here. The pysdmx types that the clients
return are re-exported for convenience.
"""

from importlib.metadata import PackageNotFoundError, version

from pysdmx.api.qb import ApiVersion, DataFormat
from pysdmx.io.pd import PandasDataset
from pysdmx.model import Codelist, Dataflow, DataStructureDefinition, Schema
from pysdmx.model.message import StructureMessage

from py_xcore.availability import Availability
from py_xcore.client import SdmxClient, XcoreClient
from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnavailableError,
)

try:
    __version__ = version("py-xcore")
except PackageNotFoundError:  # pragma: no cover - only hit in a non-installed tree
    __version__ = "0.0.0.dev0"

__all__ = [
    "ApiVersion",
    "Availability",
    "Codelist",
    "DataFormat",
    "DataStructureDefinition",
    "Dataflow",
    "PandasDataset",
    "Schema",
    "SdmxClient",
    "ServiceBadRequestError",
    "ServiceError",
    "ServiceInternalError",
    "ServiceNotFoundError",
    "ServiceNotImplementedError",
    "ServiceUnavailableError",
    "StructureMessage",
    "XcoreClient",
    "__version__",
]
```

- [ ] **Step 4: Remove the template example**

```bash
git rm src/py_xcore/example.py tests/test_example.py tests/fixtures/fxtr_example.py
```

In `tests/conftest.py` delete the line `from tests.fixtures.fxtr_example import SAMPLE_WORDS` and the whole `sample_words` fixture (the function and its docstring).

- [ ] **Step 5: Point the docs reference at the real API**

Replace lines 94–107 of `great-docs.yml` (from the `# DELETE-ME` comment to the end of the file; keep the "API reference structure" banner at lines 90–93) with:

```yaml
reference:
  desc: >-
    Public API of Py xcore. The pysdmx types the clients return (Dataflow,
    Schema, PandasDataset, ...) are documented by pysdmx.
  sections:
    - title: Clients
      desc: The generic SDMX-REST client and the profile for the xcore service.
      contents:
        - SdmxClient
        - XcoreClient
    - title: Results
      desc: Result types of this package's own.
      contents:
        - Availability
    - title: Errors
      desc: Raised when the service, or the network, fails a request.
      contents:
        - ServiceError
        - ServiceNotFoundError
        - ServiceBadRequestError
        - ServiceNotImplementedError
        - ServiceInternalError
        - ServiceUnavailableError
```

- [ ] **Step 6: Record the code locations in `docs/upstream/workarounds.md`**

The Active table already names the code locations this plan uses (`SdmxClient.__init__`, `XcoreClient._prepare_structure_message`, `availability.parse_availability`, `_decode.read_dataset`, `_decode._hoist_dataset_attributes`, `_transport.encode_query`, `_transport.Transport.__init__`, `_transport.Transport._send`, `_transport.parse_server_message`, `XcoreClient._check_data_arguments`, `XcoreClient._check_version`, `XcoreClient._check_availability_arguments`, `XcoreClient.__init__`). Check each `Location` cell against the code as committed and correct any name that moved; leave the "(no marker)" rows as they are.

- [ ] **Step 7: Run everything**

```bash
uv run --group spec python -m pytest -m "not integration" -q
uv run --no-sync python -m ruff format src tests && uv run --no-sync python -m ruff check --fix src tests && uv run --no-sync python -m ruff check src tests
uv run --group spec python -m mypy
uv run --group docs great-docs build
```
Expected: all tests pass (the registry test included); mypy `Success`; the docs build succeeds (it verifies every name in `reference.sections` is importable). `python -c "import py_xcore; print(py_xcore.__all__)"` lists 18 names.

- [ ] **Step 8: Commit**

```bash
git add -A src/py_xcore tests great-docs.yml docs/upstream/workarounds.md
git commit -m "feat: publish the client API and retire the template example"
```

---

### Task 11: Live contract tests

**Files:**
- Create: `tests/test_client_live.py`

**Interfaces:**
- Consumes: `XcoreClient`, `SdmxClient`, `QA_BASE_URL` from `tests/fixtures/fxtr_openapi.py`, `Transport`.

- [ ] **Step 1: Write the tests**

`tests/test_client_live.py`:

```python
"""Live tests against the xcore QA service and one conforming public service.

Marked ``integration``: CI's default lane skips them; ``make contract`` runs them.
Every assertion here was verified by hand during the design (see the spec).
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from py_xcore import SdmxClient, XcoreClient
from py_xcore._transport import Transport
from py_xcore.errors import ServiceBadRequestError, ServiceNotFoundError
from tests.fixtures.fxtr_openapi import (
    QA_AGENCY,
    QA_BASE_URL,
    QA_DATAFLOW,
    QA_TOTAL_OBSERVATIONS,
    QA_VERSION,
)

pytestmark = pytest.mark.integration

BIS_BASE_URL = "https://stats.bis.org/api/v2"


@pytest.fixture(scope="module")
def xcore() -> Iterator[XcoreClient]:
    with XcoreClient(QA_BASE_URL) as client:
        yield client


@pytest.fixture(scope="module")
def bis() -> Iterator[SdmxClient]:
    with SdmxClient(BIS_BASE_URL) as client:
        yield client


class TestXcore:
    def test_lists_the_dataflow(self, xcore: XcoreClient) -> None:
        assert [flow.id for flow in xcore.get_dataflows(QA_AGENCY)] == [QA_DATAFLOW]

    def test_schema_has_six_components(self, xcore: XcoreClient) -> None:
        schema = xcore.get_schema(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert len(schema.components) == 6

    def test_unfiltered_data(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert len(dataset.data) == QA_TOTAL_OBSERVATIONS

    def test_filter_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, filters={"REF_AREA": "ASIKHM001"}
        )
        assert len(dataset.data) == 3

    def test_start_period_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, start_period="2016"
        )
        assert len(dataset.data) == 46

    def test_first_n_observations_is_per_series(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, first_n_observations=1
        )
        assert len(dataset.data) == 26

    def test_paging_moves_the_window(self, xcore: XcoreClient) -> None:
        first = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3)
        second = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3, offset=3)
        assert len(first.data) == len(second.data) == 3
        assert not first.data.equals(second.data)

    def test_future_cutoff_gives_an_empty_typed_frame(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY,
            QA_DATAFLOW,
            QA_VERSION,
            updated_after=datetime(2100, 1, 1, tzinfo=UTC),
        )
        assert len(dataset.data) == 0
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"

    def test_availability_counts_every_observation(self, xcore: XcoreClient) -> None:
        result = xcore.get_availability(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert result.observation_count == QA_TOTAL_OBSERVATIONS

    def test_unknown_dataflow_is_not_found(self, xcore: XcoreClient) -> None:
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            xcore.get_data(QA_AGENCY, "NOPE", QA_VERSION)

    def test_malformed_error_body_is_preserved(self) -> None:
        transport = Transport(QA_BASE_URL)
        try:
            with pytest.raises(ServiceBadRequestError, match="HTTP 406") as info:
                transport.get(
                    f"/data/dataflow/{QA_AGENCY}/{QA_DATAFLOW}/{QA_VERSION}"
                    "?dimensionAtObservation=NOPE"
                )
        finally:
            transport.close()
        assert info.value.status_code == 406
        assert "Unknown dimension at observation" in (info.value.server_message or "")


class TestConformingService:
    """The generic client against BIS, a public SDMX-REST 2.x service.

    BIS emits the time dimension under a non-normative ``timeDimensions`` key,
    which pysdmx does not read, so its schema has no ``TIME_PERIOD`` component;
    the twelve components are four dimensions, one measure and seven attributes.
    """

    def test_schema_from_a_public_service(self, bis: SdmxClient) -> None:
        schema = bis.get_schema("BIS", "WS_EER", "1.0")
        assert len(schema.components) == 12

    def test_data_from_a_public_service(self, bis: SdmxClient) -> None:
        dataset = bis.get_data(
            "BIS", "WS_EER", "1.0", key="D.N.B.AT", last_n_observations=2
        )
        # Two observations plus one attribute-only row that pysdmx keeps (P-12).
        # BIS types OBS_VALUE as a string, so the blank measure is "" not null;
        # the empty TIME_PERIOD is the portable marker of such a row.
        assert len(dataset.data) == 3
        assert dataset.data["TIME_PERIOD"].ne("").sum() == 2
        assert dataset.short_urn == "Dataflow=BIS:WS_EER(1.0)"
```

- [ ] **Step 2: Run them (needs network)**

```bash
uv run --group spec python -m pytest tests/test_client_live.py -v
```
Expected: 13 passed. If BIS is unreachable from your network (the corporate proxy blocks some hosts), the two `TestConformingService` tests fail with `ServiceUnavailableError`; note it in the commit body and move on — the xcore tests are the contract.

- [ ] **Step 3: Confirm the offline lane still skips them**

```bash
uv run --group spec python -m pytest -m "not integration" -q
```
Expected: the live tests appear as `deselected`.

- [ ] **Step 4: Commit**

```bash
git add tests/test_client_live.py
git commit -m "test: add live contract tests for the clients"
```

---

### Task 12: Documentation, metadata and the coverage gate

**Files:**
- Modify: `index.qmd:16-21`, `user_guide/02-quick-start.qmd` (rewrite), `SKILL.md` (rewrite), `README.md:9-27`, `CLAUDE.md` (layout, principles, "What NOT to Do"), `CONTRIBUTING.md:125`, `.claude/rules/python-conventions.md:36`, `TEMPLATE-NEXT-STEPS.md` §2–3, `docs/superpowers/specs/2026-09-03-xcore-read-client-design.md` §7, `pyproject.toml` (`fail_under`)

- [ ] **Step 1: Rewrite `user_guide/02-quick-start.qmd`**

```markdown
---
title: "Quick start"
description: "Pull structures and data from an SDMX-REST service into pandas."
tags: [Getting Started, Workflow]
---

# Quick start

`py_xcore` ships two clients. `XcoreClient` is tuned for the xcore service and
refuses the requests on which that service silently loses data; `SdmxClient` is
the generic base for any conforming SDMX-REST 2.x service. Both return pysdmx
model objects for structures and a pysdmx `PandasDataset` for data.

The chunks below are not executed when the site is built: they need the network.

## Connect

```{python}
#| eval: false
from py_xcore import XcoreClient

client = XcoreClient("https://idpms-qa.worldbank.org/disseminate/sdmx")
```

Use the client as a context manager in pipelines, so its connection pool is
released:

```{python}
#| eval: false
with XcoreClient("https://idpms-qa.worldbank.org/disseminate/sdmx") as client:
    dataflows = client.get_dataflows("TN1")
```

## Discover

```{python}
#| eval: false
for flow in client.get_dataflows("TN1"):
    print(flow.id, flow.version, flow.name)

schema = client.get_schema("TN1", "MILLED_RICE", "1.0")
[(c.id, c.role.name, c.dtype.name) for c in schema.components]
```

`get_schema()` is cached per client: every data query of the same dataflow
reuses it.

## Pull data

```{python}
#| eval: false
dataset = client.get_data(
    "TN1",
    "MILLED_RICE",
    "1.0",
    filters={"REF_AREA": ["ASIKHM001", "ASIKHM002"]},
    start_period="2015",
    end_period="2016",
)
dataset.data.head()  # a pandas DataFrame with Arrow-backed dtypes
dataset.attributes  # dataset-level attributes, e.g. {"SOURCE": ...}
dataset.short_urn  # "Dataflow=TN1:MILLED_RICE(1.0)"
```

`key` takes the positional SDMX key over the non-time dimensions
(`"ASIKHM005.TONES.A"`, an empty part is a wildcard); `filters` addresses any
component by id. Time is always a window, `start_period` / `end_period`,
inclusive. An empty result is an empty frame with the right columns, never an
exception.

## Incremental loads

```{python}
#| eval: false
from datetime import UTC, datetime

since = datetime(2024, 1, 1, tzinfo=UTC)
changes = client.get_data("TN1", "MILLED_RICE", "1.0", updated_after=since)
```

`updated_after` must be timezone-aware.

## What is available

```{python}
#| eval: false
availability = client.get_availability(
    "TN1", "MILLED_RICE", "1.0", filters={"FREQ": "A"}
)
availability.values["REF_AREA"]  # codes that have data
availability.time_range  # ("2014-01-01T00:00:00.000", "2017-12-31T23:59:59.999")
availability.observation_count
```

## Errors

Client-side validation raises `ValueError` before anything is sent. Failures
reported by the service are `ServiceError` subclasses carrying `status_code`,
`url` and the server's message; they also subclass the matching `pysdmx.errors`
class.

```{python}
#| eval: false
from py_xcore import ServiceNotFoundError

try:
    client.get_data("TN1", "NO_SUCH_FLOW")
except ServiceNotFoundError as err:
    print(err.status_code, err.url, err.server_message)
```

## Another service

```{python}
#| eval: false
from py_xcore import ApiVersion, SdmxClient

bis = SdmxClient("https://stats.bis.org/api/v2", api_version=ApiVersion.V2_0_0)
eer = bis.get_data("BIS", "WS_EER", "1.0", key="D.N.B.AT", last_n_observations=12)
```

`api_version` selects the SDMX-REST grammar; `data_format` selects any format
pysdmx can read (SDMX-CSV by default); `validate=True` turns on pysdmx's schema
validation of structure messages.

## Where to next

- The [API reference](../reference/index.html) documents every public name.
- `docs/api/DEVIATIONS.md` in the repository lists what the xcore service does
  differently from SDMX 3.0, and `docs/upstream/` what the client works around.
```

- [ ] **Step 2: Rewrite `SKILL.md`**

```markdown
---
name: py-xcore
description: >-
  Python client for SDMX-REST services, with a profile for the xcore service at
  idpms-qa.worldbank.org. Use when pulling SDMX structures or data into pandas,
  or writing code against this package.
---

# py-xcore

`py_xcore` exposes two clients:

| Class | Use it for |
|---|---|
| `XcoreClient(base_url)` | the xcore service; refuses requests on which the service silently loses data |
| `SdmxClient(base_url, api_version=..., data_format=..., validate=...)` | any conforming SDMX-REST 2.x service |

Both are context managers. Methods, all synchronous:

| Method | Returns |
|---|---|
| `get_dataflows(agency="*")` | `list[pysdmx.model.Dataflow]` |
| `get_dataflow(agency, resource_id, version=None)` | `Dataflow` |
| `get_data_structure(agency, resource_id, version=None)` | `DataStructureDefinition` |
| `get_codelist(agency, resource_id, version=None)` | `Codelist` |
| `get_schema(agency, resource_id, version=None)` | `Schema` (dataflow context, cached) |
| `get_structures(artefact_type, agency="*", resource_id="*", version=None, *, references="none", detail="full")` | `StructureMessage` |
| `get_availability(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, component_id, mode)` | `Availability` |
| `get_data(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, first_n_observations, last_n_observations, attributes, measures, limit, offset)` | `pysdmx.io.pd.PandasDataset` (`.data` is the DataFrame) |

Rules that hold on every call: `version=None` means the service's latest;
`filters` keys must be component ids of the dataflow; `key` covers the non-time
dimensions only; time is filtered with `start_period` / `end_period`;
`updated_after` must be timezone-aware; `limit >= 1`, `offset >= 0`. Validation
failures are `ValueError`; service failures are `ServiceError` subclasses
(`ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`,
`ServiceInternalError`, `ServiceUnavailableError`) carrying `status_code`,
`url` and `server_message`, and also subclassing `pysdmx.errors`.

`XcoreClient` additionally rejects: version `+` and `all`; `offset` without
`limit`; `attributes` other than `all`/`dsd`; `measures` other than `all`;
`TIME_PERIOD` inside `filters`; `updated_after` on `get_availability`. Each rule
answers an entry in `docs/api/DEVIATIONS.md`.

## The upstream API and the registers

- `docs/api/openapi.yaml`, `docs/api/DEVIATIONS.md`, `docs/api/examples/`:
  the as-built description of the xcore service and its 51 deviations.
  **Read `DEVIATIONS.md` before extending the client.**
- `docs/upstream/pysdmx-issues.md`: pysdmx defects the client works around.
- `docs/upstream/workarounds.md`: every workaround, where it lives, and what
  retires it. Markers in code read `# WORKAROUND(<id>): ...`.

## Conventions worth knowing

- The package ships `py.typed`; pysdmx types are re-exported from `py_xcore`.
- `py_xcore.__version__` reports the installed version.
- Data travels as SDMX-CSV because pysdmx has no SDMX-JSON data reader (P-01).
```

- [ ] **Step 3: Update the smaller pages**

`index.qmd` lines 16–21, replace the snippet with:

```python
from py_xcore import XcoreClient

with XcoreClient("https://idpms-qa.worldbank.org/disseminate/sdmx") as client:
    dataset = client.get_data("TN1", "MILLED_RICE", "1.0")

dataset.data.head()
```

`README.md`: keep the `> [!NOTE]` block (the GitHub settings in `TEMPLATE-NEXT-STEPS.md` §1 may still be pending) and replace the Usage snippet (lines 20–26) with the same six lines as above, followed by one sentence: "`XcoreClient` is the profile for the xcore service; `SdmxClient` targets any conforming SDMX-REST 2.x service. See the [quick start](https://wb-decis.github.io/py-xcore/user-guide/quick-start.html)."

`CLAUDE.md`: in "Repository Layout" replace the `src/py_xcore/` block with

```
src/py_xcore/
├── __init__.py       — public API re-exports, __all__, __version__
├── client.py         — SdmxClient (generic) and XcoreClient (xcore profile)
├── availability.py   — Availability result type and its decoder
├── errors.py         — ServiceError hierarchy (subclasses pysdmx's errors)
├── _transport.py     — httpx session, retry, query encoding, status mapping
├── _queries.py       — argument checks and pysdmx query objects
├── _decode.py        — bytes → StructureMessage / Schema / PandasDataset
└── py.typed          — PEP 561 marker; this package ships its types
```

and add under `docs/api/` an entry `docs/upstream/ — pysdmx issue register, workaround register, marker convention`. In "Design Principles" replace "see `parse_names()` in the example module" with "see the `_dict`/`_list`/`_str` helpers in `py_xcore/availability.py`". In "What NOT to Do" replace the `example.py` bullet with: "Do not add a workaround for a service or pysdmx defect without a register entry (`docs/api/DEVIATIONS.md` or `docs/upstream/pysdmx-issues.md`) and a `# WORKAROUND(<id>)` marker; `tests/test_workarounds.py` enforces both." Same replacement of the `parse_names()` reference in `CONTRIBUTING.md` line 125 and `.claude/rules/python-conventions.md` line 36.

`TEMPLATE-NEXT-STEPS.md`: tick every box in §2 and the three in §3 (`- [x]`); leave §1 (GitHub settings) for the repository owner and keep the file.

Spec `docs/superpowers/specs/2026-09-03-xcore-read-client-design.md`: add an "Implementation notes" list under §7's code block: ruff's `N818` requires the `Error` suffix, so the shipped names are `ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`, `ServiceInternalError`, `ServiceUnavailableError`; `429` maps to `ServiceUnavailableError`; `check_concrete` also guards `get_dataflow`, `get_data_structure` and `get_codelist`; the owned client follows redirects. Under §3 D3 add: "`read_dataset` reads with `read_sdmx` and attaches the schema itself instead of calling `get_datasets`, which drops the values of a dataset-level attribute that varies (P-11, D-53)." In §9 change "ten entries `P-01`…`P-10`" to "twelve entries `P-01`…`P-12`".

- [ ] **Step 4: Raise the coverage gate**

```bash
uv run --group spec python -m pytest -m "not integration" --cov --cov-report=term-missing
```
Read the `TOTAL` line. Set `fail_under` in `pyproject.toml` to `90` if the total is at least 92%; otherwise set it to the integer two points below the measured total. Re-run the same command to confirm the gate passes.

- [ ] **Step 5: Run everything CI runs, and the docs build**

```bash
uv run --no-sync python -m ruff check src tests && uv run --no-sync python -m ruff format --check src tests
uv run --group spec python -m mypy
uv run --group spec python -m openapi_spec_validator docs/api/openapi.yaml
uv run --group spec python docs/openapi/scripts/oas_lint.py docs/api/openapi.yaml --min-severity error
uv run --group spec python -m pytest -m "not integration" --cov --cov-report=term-missing
uv run --group docs great-docs build
```
Expected: no findings, `Success`, `OK`, no lint findings, all tests pass above the gate, docs build green.

- [ ] **Step 6: Commit**

```bash
git add index.qmd user_guide/02-quick-start.qmd SKILL.md README.md CLAUDE.md CONTRIBUTING.md .claude/rules/python-conventions.md TEMPLATE-NEXT-STEPS.md docs/superpowers/specs/2026-09-03-xcore-read-client-design.md
git commit -m "docs: document the SDMX clients and the workaround convention"
git add pyproject.toml
git commit -m "build: raise the coverage gate to match the client suite"
```

---

## Done when

- `uv run --group spec python -m pytest -m "not integration" --cov` passes above the gate on Python 3.11, 3.12 and 3.13 (CI matrix).
- `uv run --group spec python -m pytest -m integration` passes against QA (and BIS where reachable).
- `grep -rn "WORKAROUND(" src/` lists every row of `docs/upstream/workarounds.md` that names a code location, and nothing else.
- The docs site builds and its reference lists `SdmxClient`, `XcoreClient`, `Availability` and the six error classes.
- Merging to `main` releases 0.2.0 (the `feat` commits) with a changelog listing the client, transport, decode, availability and queries features.
