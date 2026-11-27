"""The shared model of ``docs/api/probes.yaml``.

Three tools read the probe manifest: the Insomnia and Postman builders, which
turn it into collections a developer can import, and the live runner, which
executes it and writes the issue report. This module holds what they share, so
the three can never disagree about what a request is or what it asserts:

- the manifest itself, and the register headings it is checked against;
- turning a manifest request into a URL **without percent-encoding it** — the
  service validates path segments before decoding them (D-04), so an encoded
  ``*`` or ``,`` silently changes what is being tested;
- the curl command for a request, which is both what the runner executes and
  what the report prints, so the two are the same command by construction;
- the closed predicate vocabulary of the ``observed:`` and ``standard:``
  blocks, implemented once in Python (evaluated by the runner) and once as
  JavaScript (emitted into the collections' test scripts).
"""

from __future__ import annotations

import csv
import io
import json
import re
import shlex
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

import yaml
from jsonschema import Draft202012Validator

from _sandbox import PROTECTED_AGENCIES, WRITE_METHODS, check_write

REPO_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
API_DIR: Final[Path] = REPO_ROOT / "docs" / "api"
SCHEMAS_DIR: Final[Path] = API_DIR / "schemas"
PROBES_PATH: Final[Path] = API_DIR / "probes.yaml"
DEVIATIONS_PATH: Final[Path] = API_DIR / "DEVIATIONS.md"

#: Where request bodies live: committed files, `{name}` placeholders unexpanded.
PUBLISH_DIR: Final[Path] = API_DIR / "examples" / "publish"

#: ``### D-nn — <title> · <severity>``. The same shape parsed by
#: tests/fixtures/fxtr_openapi.py, which is what makes the register
#: machine-readable in the first place.
HEADING_RE: Final[re.Pattern[str]] = re.compile(
    r"^### (D-\d{2}) — (.*?) · (\S+)\s*$", re.MULTILINE
)

#: How strongly a ``standard:`` block's expectation binds. ``none`` marks a
#: request that only feeds a comparison and asserts nothing on its own.
BASES: Final[frozenset[str]] = frozenset(
    {"normative", "extension", "recommended", "none"}
)

#: Keys of a ``standard:``/``observed:`` block that are not predicates.
BLOCK_META: Final[frozenset[str]] = frozenset({"basis", "rule"})

#: Request methods the manifest may use. Writes are sent only by
#: ``make api-probe-writes``, with the user's token, and only inside the sandbox
#: agency (scripts/_sandbox.py refuses anything else).
METHODS: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"}) | WRITE_METHODS

#: The header xcore reads its API key from. The service announces it nowhere,
#: and its ``401`` names no scheme (D-64); the user established it (2026-11-11).
API_KEY_HEADER: Final[str] = "x-api-key"

#: How each ``auth`` mode's header appears in every command the tools print or
#: commit. ``api_key`` is how xcore authenticates. ``basic`` is the other form
#: the vendor documents for an API key: the key itself, not base64, after the
#: word ``Basic`` (sxs reads ``authorization.slice(6)``). ``bearer`` sends the
#: key as a bearer token, which it is not, kept for the probes showing that any
#: bearer header crashes a request (D-62).
AUTH_DISPLAYS: Final[dict[str, str]] = {
    "api_key": f"{API_KEY_HEADER}: ***",
    "basic": "Authorization: Basic ***",
    "bearer": "Authorization: Bearer ***",
}

#: Values a request's ``auth`` key may take.
AUTH_MODES: Final[frozenset[str]] = frozenset(AUTH_DISPLAYS)

#: Headers that carry a credential when written out literally in a request.
CREDENTIAL_HEADERS: Final[frozenset[str]] = frozenset({"authorization", API_KEY_HEADER})

#: The verdict of a probe or group that needs a token, on a run without one.
SKIPPED: Final[str] = "skipped (needs token)"


def deviation_headings(text: str) -> dict[str, tuple[str, str]]:
    """Extract every deviation heading from the register.

    Args:
        text: Contents of ``DEVIATIONS.md``.

    Returns:
        Mapping of deviation id to ``(title, severity)``.
    """
    return {
        match.group(1): (match.group(2).strip(), match.group(3).strip())
        for match in HEADING_RE.finditer(text)
    }


def load_manifest(path: Path = PROBES_PATH) -> dict[str, Any]:
    """Parse the probe manifest.

    Args:
        path: Location of ``probes.yaml``.

    Returns:
        The manifest as a plain dict.

    Raises:
        ValueError: If the file does not hold a mapping.
    """
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"{path}: expected a mapping, found {type(loaded).__name__}")
    return loaded


def iter_requests(manifest: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield every request in the manifest with the group it belongs to.

    Args:
        manifest: Parsed ``probes.yaml``.

    Yields:
        ``(group, request)`` pairs, where ``group`` is ``"baseline"`` or the
        probe's ``D-nn`` id. Invariants reference these requests by name.
    """
    for entry in manifest.get("baseline") or []:
        yield "baseline", entry
    for probe in manifest.get("probes") or []:
        for entry in probe.get("requests") or []:
            yield str(probe["id"]), entry


def query_for(request: dict[str, Any]) -> dict[str, str]:
    """Build a request's query mapping, applying any padding directive.

    Args:
        request: A manifest request entry.

    Returns:
        Query parameter name to value, in manifest order.
    """
    query = {str(k): str(v) for k, v in (request.get("query") or {}).items()}
    padding = request.get("padding")
    if padding is not None:
        query[str(padding["param"])] = "A" * int(padding["length"])
    return query


def expand(path: str, environment: dict[str, str]) -> str:
    """Substitute ``{flow}``-style placeholders with environment values.

    Args:
        path: A manifest path, e.g. ``/data/dataflow/{flow}``.
        environment: The manifest's environment block.

    Returns:
        The path with every placeholder replaced by its value.

    Raises:
        ValueError: If the path references a name the environment lacks.
    """

    def substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in environment:
            raise ValueError(
                f"probes.yaml: path {path!r} uses {{{name}}}, which the "
                f"environment block does not define"
            )
        return environment[name]

    return re.sub(r"\{(\w+)\}", substitute, path)


#: The environment entry every request's path is appended to, unless the
#: request names another with ``base:``.
DEFAULT_BASE: Final[str] = "base_url"


def request_base(request: dict[str, Any]) -> str:
    """Return the environment entry a request's path is appended to.

    Args:
        request: A manifest request entry.

    Returns:
        Its ``base`` value, or :data:`DEFAULT_BASE` when it names none.
    """
    return str(request.get("base", DEFAULT_BASE))


def build_url(request: dict[str, Any], environment: dict[str, str]) -> str:
    """Build the exact URL a request is sent to, with nothing percent-encoded.

    Query values are joined verbatim. A value that must reach the service
    encoded (``%2B`` for a literal ``+``, D-23) is written encoded in the
    manifest, and survives as written.

    Args:
        request: A manifest request entry.
        environment: The manifest's environment block; ``base_url``, or the
            entry the request's ``base`` names, is the prefix.

    Returns:
        The absolute URL.
    """
    url = environment[request_base(request)] + expand(str(request["path"]), environment)
    query = query_for(request)
    if query:
        url += "?" + "&".join(f"{name}={value}" for name, value in query.items())
    return url


def request_headers(request: dict[str, Any]) -> dict[str, str]:
    """Return a request's headers as strings, in manifest order."""
    return {str(k): str(v) for k, v in (request.get("headers") or {}).items()}


def is_write(request: dict[str, Any]) -> bool:
    """Whether a manifest request changes state on the service."""
    return str(request.get("method", "GET")).upper() in WRITE_METHODS


def carries_credentials(request: dict[str, Any]) -> bool:
    """Whether a request sends a credential of any kind.

    Args:
        request: A manifest request entry.

    Returns:
        ``True`` for any ``auth`` mode, and for a literal ``Authorization`` or
        ``x-api-key`` header (a deliberately bad credential in an auth probe).
    """
    return request.get("auth") is not None or any(
        name.lower() in CREDENTIAL_HEADERS for name in request_headers(request)
    )


def credential_header(mode: str, token: str) -> str:
    """Return the header line that sends the user's token in an ``auth`` mode.

    Args:
        mode: One of :data:`AUTH_MODES`.
        token: The user's token, from ``XCORE_TOKEN``.

    Returns:
        The header, as ``name: value``.

    Raises:
        ValueError: If ``mode`` is not one of :data:`AUTH_MODES`.
    """
    if mode == "api_key":
        return f"{API_KEY_HEADER}: {token}"
    if mode == "basic":
        return f"Authorization: Basic {token}"
    if mode == "bearer":
        return f"Authorization: Bearer {token}"
    raise ValueError(f"unknown auth {mode!r}; expected one of {sorted(AUTH_MODES)}")


def needs_token(request: dict[str, Any]) -> bool:
    """Whether a request may be sent only with the user's token.

    Args:
        request: A manifest request entry.

    Returns:
        ``True`` for every write and every request with an ``auth`` mode. A
        literal bad credential needs no token, so it can run on a read-only
        pass.
    """
    return is_write(request) or request.get("auth") in AUTH_MODES


def is_cacheable(request: dict[str, Any]) -> bool:
    """Whether a response may be reused for an identical later request.

    Args:
        request: A manifest request entry.

    Returns:
        ``False`` for writes, which change state, and for any request carrying
        a credential: answered from the anonymous request's cache entry, "does
        a credential change reads?" would be answered without being asked.
    """
    return not is_write(request) and not carries_credentials(request)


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


def curl_argv(
    request: dict[str, Any],
    environment: dict[str, str],
    *,
    auth_header: str | None = None,
    body_path: str | None = None,
) -> list[str]:
    """Build the minimal curl command that reproduces a request.

    ``-g`` stops curl reading ``[`` and ``]`` in ``c[...]`` as a glob range;
    ``-i`` shows the status line and headers, which carry half the evidence.
    The defaults build the command as printed and committed: the credential
    header redacted, and the body read from its committed file. The runner
    passes the real header file and the expanded body file to build the command
    it sends, so the two differ only in those two arguments.

    Args:
        request: A manifest request entry.
        environment: The manifest's environment block.
        auth_header: The ``-H`` argument for a request with an ``auth`` mode:
            ``@file`` naming a file that holds the real header. When omitted,
            the mode's redacted header from :data:`AUTH_DISPLAYS`.
        body_path: The file to send as the body; the committed file when
            omitted.

    Returns:
        The command as an argument vector, starting with ``curl``.

    Raises:
        ValueError: If the request has a ``body`` but its method is not a
            write. curl would turn the body into a POST that the sandbox
            guard, the cache and the retry rule all take for a read; this is
            the one place every printed and every sent command passes through.
    """
    argv = ["curl", "-g", "-i"]
    method = str(request.get("method", "GET"))
    if request.get("body") is not None and method not in WRITE_METHODS:
        raise ValueError(
            f"request {request.get('name')!r}: a body needs POST, PUT, PATCH or "
            f"DELETE, not {method}"
        )
    if method == "HEAD":
        argv.append("--head")
    elif method != "GET":
        argv += ["-X", method]
    for name, value in request_headers(request).items():
        argv += ["-H", f"{name}: {value}"]
    auth = request.get("auth")
    if auth in AUTH_DISPLAYS:
        argv += ["-H", auth_header or AUTH_DISPLAYS[auth]]
    if request.get("body") is not None:
        argv += ["--data-binary", f"@{body_path or display_body_path(request)}"]
    argv.append(build_url(request, environment))
    return argv


def curl_display(argv: list[str]) -> str:
    """Render a curl argument vector as one pasteable command line.

    Single quotes keep every argument literal in bash, zsh and PowerShell alike
    (where the executable must be typed ``curl.exe``).

    Args:
        argv: A command built by :func:`curl_argv`.

    Returns:
        The command line.
    """
    return " ".join(shlex.quote(part) for part in argv)


# ----------------------------------------------------------------------
# Responses
# ----------------------------------------------------------------------


@dataclass
class Response:
    """One captured HTTP exchange, as the predicates see it.

    Attributes:
        status: The HTTP status, or ``None`` when no status line arrived.
        headers: Response headers keyed by lower-cased name.
        body: The raw body. Always empty for ``HEAD``.
        error: A transport failure (curl's message), or ``None``.
        url: The request URL; selects the schema for ``schema_valid``.
    """

    status: int | None
    headers: dict[str, str]
    body: bytes
    error: str | None = None
    url: str = ""
    _json: Any = field(default=None, init=False, repr=False)
    _json_parsed: bool = field(default=False, init=False, repr=False)

    @property
    def text(self) -> str:
        """The body decoded as UTF-8, with undecodable bytes replaced."""
        return self.body.decode("utf-8", "replace")

    @property
    def content_type(self) -> str | None:
        """The ``Content-Type`` header, or ``None`` when absent."""
        return self.headers.get("content-type")

    @property
    def is_csv(self) -> bool:
        """Whether the body is SDMX-CSV rather than JSON."""
        return "csv" in (self.content_type or "").lower() or self.text.startswith(
            "STRUCTURE,"
        )

    def json(self) -> Any:
        """Parse the body as JSON once.

        Returns:
            The decoded document, or ``None`` when the body is not valid JSON.
        """
        if not self._json_parsed:
            self._json_parsed = True
            try:
                self._json = json.loads(self.body)
            except ValueError:
                self._json = None
        return self._json

    def csv_rows(self) -> list[dict[str, str]]:
        """Parse an SDMX-CSV body into rows keyed by column name."""
        return list(csv.DictReader(io.StringIO(self.text)))


def _data(response: Response) -> dict[str, Any]:
    document = response.json()
    data = document.get("data") if isinstance(document, dict) else None
    return data if isinstance(data, dict) else {}


def _data_sets(response: Response) -> list[dict[str, Any]]:
    sets = _data(response).get("dataSets")
    return [s for s in sets if isinstance(s, dict)] if isinstance(sets, list) else []


def _set_observations(data_set: dict[str, Any]) -> int:
    total = len(data_set.get("observations") or {})
    for series in (data_set.get("series") or {}).values():
        total += len(series.get("observations") or {})
    return total


def observation_count(response: Response) -> int | None:
    """Count observations in a data response, JSON or SDMX-CSV.

    Args:
        response: A captured response.

    Returns:
        The number of observations, or ``None`` when the body is neither a
        data message nor SDMX-CSV.
    """
    if response.is_csv:
        return len(response.csv_rows())
    if not _data(response) or "dataSets" not in _data(response):
        return None
    return sum(_set_observations(s) for s in _data_sets(response))


def _component_ids(response: Response, kind: str, level: str) -> list[str] | None:
    structures = _data(response).get("structures")
    if not isinstance(structures, list) or not structures:
        return None
    block = structures[0].get(kind) or {}
    return [str(c.get("id")) for c in block.get(level) or []]


def resolve_path(document: Any, path: str) -> tuple[bool, Any]:
    """Follow a dotted path such as ``data.dataflows[0].isFinal``.

    Args:
        document: A decoded JSON document.
        path: Dot-separated keys, each optionally followed by ``[n]`` indices.

    Returns:
        ``(found, value)``; ``found`` is ``False`` when any step is missing.
    """
    current = document
    for part in path.split("."):
        name, _, rest = part.partition("[")
        if name:
            if not isinstance(current, dict) or name not in current:
                return False, None
            current = current[name]
        for index in re.findall(r"(\d+)\]", "[" + rest if rest else ""):
            if not isinstance(current, list) or int(index) >= len(current):
                return False, None
            current = current[int(index)]
    return True, current


# ----------------------------------------------------------------------
# Predicates — Python
# ----------------------------------------------------------------------

#: A predicate takes the block's expected value and a response, and returns
#: whether it held plus a short description of what was actually observed.
Predicate = Callable[[Any, Response], tuple[bool, str]]


def _in_range(expected: Any, actual: int | None) -> bool:
    if actual is None:
        return False
    if isinstance(expected, dict):
        return (
            int(expected.get("min", actual))
            <= actual
            <= int(expected.get("max", actual))
        )
    return actual == int(expected)


def _p_status(expected: Any, response: Response) -> tuple[bool, str]:
    allowed = expected if isinstance(expected, list) else [expected]
    return response.status in [int(s) for s in allowed], str(response.status)


def _p_content_type(expected: Any, response: Response) -> tuple[bool, str]:
    actual = response.content_type
    if expected == "absent":
        return actual is None, actual or "absent"
    return (actual or "").lower().startswith(str(expected).lower()), actual or "absent"


def _p_body_empty(expected: Any, response: Response) -> tuple[bool, str]:
    return (len(response.body) == 0) == bool(expected), f"{len(response.body)} bytes"


def _p_json_valid(expected: Any, response: Response) -> tuple[bool, str]:
    valid = response.json() is not None
    return valid == bool(expected), "valid JSON" if valid else "not valid JSON"


def _p_message_matches(expected: Any, response: Response) -> tuple[bool, str]:
    """Report the matched text when there is one, else the start of the body."""
    found = re.search(str(expected), response.text)
    if found and found.group(0).strip():
        return True, repr(found.group(0)[:120])
    return found is not None, response.text[:160].replace("\n", " ")


def _p_observations(expected: Any, response: Response) -> tuple[bool, str]:
    actual = observation_count(response)
    return _in_range(expected, actual), str(actual)


def _p_series(expected: Any, response: Response) -> tuple[bool, str]:
    sets = _data_sets(response)
    actual = sum(len(s.get("series") or {}) for s in sets) if sets else None
    return _in_range(expected, actual), str(actual)


def _p_datasets(expected: Any, response: Response) -> tuple[bool, str]:
    actual = len(_data_sets(response)) if _data(response) else None
    return _in_range(expected, actual), str(actual)


def _p_observations_per_dataset(expected: Any, response: Response) -> tuple[bool, str]:
    actual = [_set_observations(s) for s in _data_sets(response)]
    return actual == [int(n) for n in expected], str(actual)


def _p_observation_attributes(expected: Any, response: Response) -> tuple[bool, str]:
    actual = _component_ids(response, "attributes", "observation")
    return actual == list(expected), str(actual)


def _p_measures(expected: Any, response: Response) -> tuple[bool, str]:
    actual = _component_ids(response, "measures", "observation")
    return actual == list(expected), str(actual)


def _p_data_shape(expected: Any, response: Response) -> tuple[bool, str]:
    data = _data(response)
    actual = (
        "structures"
        if isinstance(data.get("structures"), list)
        else "structure"
        if isinstance(data.get("structure"), dict)
        else "neither"
    )
    return actual == expected, actual


def _p_action(expected: Any, response: Response) -> tuple[bool, str]:
    if response.is_csv:
        actual = sorted({row.get("ACTION", "") for row in response.csv_rows()})
    else:
        actual = sorted({str(s.get("action")) for s in _data_sets(response)})
    return actual == [str(expected)], ",".join(actual) or "none"


def _header_holds(expected: str, actual: str | None) -> bool:
    """``absent``, ``present``, ``~regex`` (searched), or a substring."""
    if expected == "absent":
        return actual is None
    if expected == "present":
        return actual is not None
    if expected.startswith("~"):
        return re.search(expected[1:], actual or "", re.IGNORECASE) is not None
    return actual is not None and expected.lower() in actual.lower()


def _p_header(expected: Any, response: Response) -> tuple[bool, str]:
    results = [
        (_header_holds(str(want), response.headers.get(name.lower())), name)
        for name, want in dict(expected).items()
    ]
    seen = "; ".join(
        f"{name}: {response.headers.get(name.lower(), 'absent')}"
        for name in dict(expected)
    )
    return all(ok for ok, _ in results), seen


def _path_holds(check: dict[str, Any], document: Any) -> tuple[bool, str]:
    found, value = resolve_path(document, str(check["path"]))
    if "exists" in check:
        return found == bool(check["exists"]), f"{check['path']} found={found}"
    if not found:
        return False, f"{check['path']} missing"
    shown = json.dumps(value, ensure_ascii=False)[:80]
    if "equals" in check:
        return value == check["equals"], f"{check['path']}={shown}"
    if "length" in check:
        size = len(value) if isinstance(value, list | dict | str) else -1
        return size == int(check["length"]), f"len({check['path']})={size}"
    if "matches" in check:
        hit = re.search(str(check["matches"]), str(value)) is not None
        return hit, f"{check['path']}={shown}"
    return str(check["contains"]) in json.dumps(value), f"{check['path']}={shown}"


def _p_json_path(expected: Any, response: Response) -> tuple[bool, str]:
    document = response.json()
    results = [_path_holds(dict(check), document) for check in expected]
    return all(ok for ok, _ in results), "; ".join(seen for _, seen in results)


#: Which normative SDMX-JSON 2.0.0 schema a resource's JSON payload must satisfy.
SCHEMA_BY_RESOURCE: Final[dict[str, str]] = {
    "data": "sdmx-json-data-schema-2.0.0.json",
    "structure": "sdmx-json-structure-schema-2.0.0.json",
    "availability": "sdmx-json-structure-schema-2.0.0.json",
    "metadata": "sdmx-json-structure-schema-2.0.0.json",
}


@cache
def schema_validator(name: str) -> Draft202012Validator:
    """Load one vendored normative schema, once per process."""
    return Draft202012Validator(json.loads((SCHEMAS_DIR / name).read_text("utf-8")))


def schema_for(url: str) -> str | None:
    """The schema file for a request URL's resource, or ``None``."""
    resource = url.split("/sdmx", 1)[-1].strip("/").split("/")[0].split("?")[0]
    return SCHEMA_BY_RESOURCE.get(resource)


def _p_schema_valid(expected: Any, response: Response) -> tuple[bool, str]:
    """An empty body (``204``) passes: there is no message to be invalid."""
    name, document = schema_for(response.url), response.json()
    if not response.body or name is None or not isinstance(document, dict):
        return bool(expected), "no SDMX-JSON message to validate"
    errors = list(schema_validator(name).iter_errors(document))
    seen = f"{len(errors)} violation(s)" + (
        f", e.g. {errors[0].json_path}: {errors[0].message[:80]}" if errors else ""
    )
    return (not errors) == bool(expected), seen


def _p_csv_distinct(expected: Any, response: Response) -> tuple[bool, str]:
    rows = response.csv_rows() if response.is_csv else []
    counts = {name: len({row.get(name) for row in rows}) for name in dict(expected)}
    return all(counts[k] == int(v) for k, v in dict(expected).items()), str(counts)


#: The closed vocabulary. Adding a predicate means adding it here AND to
#: :data:`JS_PREDICATES`; tests/test_api_probe_runner.py fails if the two keys
#: sets differ.
PREDICATES: Final[dict[str, Predicate]] = {
    "status": _p_status,
    "content_type": _p_content_type,
    "body_empty": _p_body_empty,
    "json_valid": _p_json_valid,
    "message_matches": _p_message_matches,
    "observations": _p_observations,
    "series": _p_series,
    "datasets": _p_datasets,
    "observations_per_dataset": _p_observations_per_dataset,
    "observation_attributes": _p_observation_attributes,
    "measures": _p_measures,
    "data_shape": _p_data_shape,
    "action": _p_action,
    "header": _p_header,
    "json_path": _p_json_path,
    "csv_distinct": _p_csv_distinct,
    "schema_valid": _p_schema_valid,
}

#: Predicates only the runner can evaluate (no JSON Schema validator in the
#: Insomnia/Postman sandbox). The collections leave them out of their tests.
RUNNER_ONLY: Final[frozenset[str]] = frozenset({"schema_valid"})


@dataclass(frozen=True)
class Check:
    """The outcome of one predicate against one response.

    Attributes:
        predicate: The predicate name, e.g. ``status``.
        expected: The block's expected value, as written in the manifest.
        actual: What the response actually showed.
        passed: Whether the predicate held.
    """

    predicate: str
    expected: Any
    actual: str
    passed: bool


def predicates_of(block: dict[str, Any] | None) -> dict[str, Any]:
    """Return a block's predicates, without ``basis``/``rule``."""
    return {k: v for k, v in (block or {}).items() if k not in BLOCK_META}


def evaluate(block: dict[str, Any] | None, response: Response) -> list[Check]:
    """Evaluate every predicate of an ``observed:`` or ``standard:`` block.

    Args:
        block: The block from the manifest; ``None`` evaluates to no checks.
        response: The captured response.

    Returns:
        One :class:`Check` per predicate, in block order.

    Raises:
        ValueError: If the block uses a predicate outside the vocabulary.
    """
    checks = []
    for name, expected in predicates_of(block).items():
        if name not in PREDICATES:
            raise ValueError(f"unknown predicate {name!r}")
        passed, actual = PREDICATES[name](expected, response)
        checks.append(Check(name, expected, actual, passed))
    return checks


def block_problems(where: str, block: Any, *, required: bool = True) -> list[str]:
    """Describe what is wrong with one ``observed:``/``standard:`` block.

    Args:
        where: A label for messages, e.g. ``D-14 / offset alone (standard)``.
        block: The block as parsed.
        required: Whether a missing block is itself a problem.

    Returns:
        Human-readable problems; empty when the block is sound.
    """
    if block is None:
        return [f"{where}: block missing"] if required else []
    if not isinstance(block, dict):
        return [f"{where}: block must be a mapping"]
    problems = [
        f"{where}: unknown predicate {name!r}"
        for name in predicates_of(block)
        if name not in PREDICATES
    ]
    basis = block.get("basis")
    if basis is not None and basis not in BASES:
        problems.append(f"{where}: unknown basis {basis!r}")
    return problems


def _method_problems(where: str, method: str, entry: dict[str, Any]) -> list[str]:
    """Describe what is wrong with an entry's method, given or defaulted."""
    problems = []
    if method not in METHODS:
        problems.append(f"{where}: unknown method {method!r}")
    if entry.get("body") is not None and method not in WRITE_METHODS:
        problems.append(f"{where}: a body needs a write method")
    if entry.get("body") is not None and content_type(entry) is None:
        problems.append(f"{where}: a body needs a Content-Type header")
    return problems


def _auth_problems(where: str, entry: dict[str, Any]) -> list[str]:
    """Describe what is wrong with an entry's ``auth`` value, if it has one."""
    auth = entry.get("auth")
    if auth is not None and auth not in AUTH_MODES:
        return [f"{where}: unknown auth {auth!r}"]
    return []


def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    return parts.scheme, parts.netloc


def _base_problems(
    where: str, entry: dict[str, Any], environment: dict[str, str]
) -> list[str]:
    """Describe what is wrong with an entry's ``base``, if it names one.

    Another base reaches another API prefix of the same instance (D-69), so it
    must name an environment entry on ``base_url``'s scheme and host, and only
    an anonymous read may use it: the sandbox guard and the credential rules
    are written for ``base_url``.
    """
    if "base" not in entry:
        return []
    base = str(entry["base"])
    if base not in environment:
        return [f"{where}: base {base!r} is not an environment entry"]
    if _origin(environment[base]) != _origin(environment.get(DEFAULT_BASE, "")):
        return [f"{where}: base {base!r} is not on {DEFAULT_BASE}'s host"]
    if is_write(entry) or carries_credentials(entry):
        return [f"{where}: only an anonymous read may name a base"]
    return []


def _is_status_value(value: Any) -> bool:
    """Whether ``value`` is an HTTP status: an int that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def expected_statuses(entry: dict[str, Any]) -> tuple[int, ...]:
    """Return the statuses a ``setup``/``teardown`` entry accepts.

    Args:
        entry: A scaffolding entry whose ``status`` is one int or a list.

    Returns:
        The accepted statuses, in the order given.
    """
    status = entry["status"]
    return tuple(int(s) for s in status) if isinstance(status, list) else (int(status),)


def status_text(entry: dict[str, Any]) -> str:
    """Return a scaffolding entry's statuses for people: ``200 or 404``.

    Args:
        entry: A scaffolding entry whose ``status`` is one int or a list.

    Returns:
        The accepted statuses joined with ``or``; a single status is just its number.
    """
    return " or ".join(str(s) for s in expected_statuses(entry))


def _status_problems(where: str, entry: dict[str, Any]) -> list[str]:
    """Describe what is wrong with an entry's ``status``, if it has one."""
    status = entry.get("status")
    valid = _is_status_value(status) or (
        isinstance(status, list)
        and bool(status)
        and all(_is_status_value(s) for s in status)
    )
    if "status" in entry and not valid:
        return [f"{where}: status must be an integer or a non-empty list of integers"]
    return []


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
        for key in ("name", "path", "method", "status")
        if key not in entry
    ]
    problems += _status_problems(where, entry)
    if "method" in entry:
        problems += _method_problems(where, str(entry["method"]), entry)
    problems += _auth_problems(where, entry)
    problems += [
        f"{where}: scaffolding carries no {lane} block"
        for lane in ("observed", "standard")
        if lane in entry
    ]
    return problems


# ----------------------------------------------------------------------
# Safety rules — checked before anything is sent
# ----------------------------------------------------------------------

#: How the safety rules see an entry: a request every pass sends (the gate,
#: the baseline and the invariants' requests), a request of a probe, control or
#: observation, or ``setup``/``teardown`` scaffolding.
ANONYMOUS: Final[str] = "anonymous"
REQUEST: Final[str] = "request"
SCAFFOLDING: Final[str] = "scaffolding"

#: The manifest sections whose groups carry setup, requests and teardown.
GROUP_SECTIONS: Final[tuple[str, ...]] = ("probes", "controls", "observations")


def group_ids(manifest: dict[str, Any]) -> set[str]:
    """Return the id of every probe, control and observation in the manifest."""
    return {
        str(group["id"])
        for section in GROUP_SECTIONS
        for group in manifest.get(section) or []
    }


def _entry_name(entry: Any) -> str:
    return str(entry.get("name")) if isinstance(entry, dict) else repr(entry)


def _anonymous_entries(manifest: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    """Yield the gate, the baseline and every invariant request, labelled."""
    if manifest.get("gate") is not None:
        yield "gate", manifest["gate"]
    for entry in manifest.get("baseline") or []:
        yield f"baseline / {_entry_name(entry)}", entry
    for spec in manifest.get("invariants") or []:
        for entry in spec.get("requests") or []:
            yield f"invariant {spec.get('id')} / {_entry_name(entry)}", entry


def _group_entries(manifest: dict[str, Any]) -> Iterator[tuple[str, str, Any]]:
    """Yield every setup, request and teardown entry of every group, labelled."""
    for section in GROUP_SECTIONS:
        for group in manifest.get(section) or []:
            for stage in ("setup", "requests", "teardown"):
                kind = REQUEST if stage == "requests" else SCAFFOLDING
                for entry in group.get(stage) or []:
                    where = f"{group.get('id')} / {stage} / {_entry_name(entry)}"
                    yield where, kind, entry


def _every_entry(manifest: dict[str, Any]) -> Iterator[tuple[str, str, Any]]:
    """Yield ``(where, kind, entry)`` for every request the manifest can send."""
    for where, entry in _anonymous_entries(manifest):
        yield where, ANONYMOUS, entry
    yield from _group_entries(manifest)


def _sandbox_problems(manifest: dict[str, Any]) -> list[str]:
    """Describe what is wrong with the environment's sandbox agency."""
    sandbox = (manifest.get("environment") or {}).get("sandbox")
    if not isinstance(sandbox, str) or not sandbox:
        return ["environment: defines no sandbox agency"]
    if sandbox.upper() in PROTECTED_AGENCIES:
        return [f"environment: the sandbox {sandbox!r} is a protected agency"]
    return []


def _write_problems(
    where: str, entry: dict[str, Any], environment: dict[str, str], root: Path
) -> list[str]:
    """Describe why the sandbox guard would refuse a write, as it will be sent."""
    if not is_write(entry):
        return []
    try:
        check_write(
            str(entry["method"]),
            expand(str(entry.get("path", "")), environment),
            request_body(entry, environment, root),
            environment.get("sandbox"),
        )
    except ValueError as error:  # SandboxViolationError included
        return [f"{where}: {error}"]
    return []


def sandbox_problems(manifest: dict[str, Any]) -> list[str]:
    """Describe what is wrong with a manifest's sandbox agency.

    Args:
        manifest: A parsed manifest with an ``environment`` block: probes.yaml,
            or docs/api/workflows.yaml.

    Returns:
        Human-readable problems; empty when the sandbox may be written to.
    """
    return _sandbox_problems(manifest)


def request_problems(
    where: str, entry: dict[str, Any], environment: dict[str, str], root: Path
) -> list[str]:
    """Describe every safety rule one request breaks, before it is sent.

    The rules are the ones :func:`manifest_problems` applies to a probe's
    request: a known method in upper case, a body only on a write and always
    with a ``Content-Type``, a known ``auth`` value, a ``base`` only on an
    anonymous read and on ``base_url``'s host, and the sandbox guard on every
    write, with its path and body expanded exactly as they will be sent.

    Args:
        where: A label for messages, e.g. ``WF-4 / create the codelist``.
        entry: A request entry with ``path`` and optional ``method``, ``body``,
            ``auth`` and ``headers``.
        environment: The manifest's environment block.
        root: The folder body files live in.

    Returns:
        Human-readable problems; empty when the request is safe to send.
    """
    problems = _method_problems(where, str(entry.get("method", "GET")), entry)
    problems += _auth_problems(where, entry)
    problems += _base_problems(where, entry, environment)
    return problems + _write_problems(where, entry, environment, root)


def _entry_problems(
    where: str, kind: str, entry: Any, environment: dict[str, str], root: Path
) -> list[str]:
    """Describe every safety rule one entry breaks."""
    if not isinstance(entry, dict):
        return [f"{where}: must be a mapping"]
    if kind == SCAFFOLDING:
        problems = scaffold_problems(where, entry)
    else:
        problems = _method_problems(where, str(entry.get("method", "GET")), entry)
        problems += _auth_problems(where, entry)
    problems += _base_problems(where, entry, environment)
    if kind == ANONYMOUS and needs_token(entry):
        problems.append(
            f"{where}: needs a token, but the gate, baseline and invariants run "
            "without one"
        )
    return problems + _write_problems(where, entry, environment, root)


def manifest_problems(manifest: dict[str, Any], root: Path = PUBLISH_DIR) -> list[str]:
    """Describe every safety rule the manifest breaks, before anything is sent.

    The runner calls this before it builds a fetcher, so a manifest that breaks
    any rule sends nothing. The rules:

    - every method is one of :data:`METHODS`, exactly (upper case), and only a
      write carries a ``body``;
    - a request with a ``body`` sets its ``Content-Type`` (curl, Postman and
      Insomnia default differently);
    - every ``auth`` value is one of :data:`AUTH_MODES`;
    - a ``base`` names an environment entry on ``base_url``'s host, and only
      an anonymous read names one;
    - every ``setup``/``teardown`` entry passes :func:`scaffold_problems`, so a
      teardown cannot fall back to an authenticated ``GET``;
    - the gate, the baseline and the invariants' requests need no token;
    - the environment defines a sandbox agency, and it is not protected;
    - every write, scaffolding included, passes the sandbox guard with its
      path and body expanded exactly as they will be sent.

    Args:
        manifest: Parsed ``probes.yaml``.
        root: The folder body files live in.

    Returns:
        Human-readable problems, each naming the entry it is about; empty when
        the manifest is safe to run.
    """
    environment = {
        str(k): str(v) for k, v in (manifest.get("environment") or {}).items()
    }
    problems = _sandbox_problems(manifest)
    for where, kind, entry in _every_entry(manifest):
        problems += _entry_problems(where, kind, entry, environment, root)
    return problems


# ----------------------------------------------------------------------
# Predicates — JavaScript (Insomnia after-response and Postman test scripts)
# ----------------------------------------------------------------------

#: Helpers every generated script starts with. ``api`` is ``pm`` in Postman and
#: ``insomnia`` in Insomnia; both expose the same chai-based ``test``/``expect``
#: and ``response.code``/``headers``/``text()`` surface, so one script runs in
#: either tool.
JS_PREAMBLE: Final[str] = """\
const api = typeof pm !== 'undefined' ? pm : insomnia;
const res = api.response;
const hdr = (n) => {
  const v = res.headers.get(n);
  return v == null ? null : String(v);
};
const body = () => { try { return res.text() || ''; } catch (e) { return ''; } };
const doc = () => { try { return JSON.parse(body()); } catch (e) { return null; } };
const isCsv = () => (hdr('Content-Type') || '').toLowerCase().includes('csv');
const cell = (c) => (c || '').replace(/,$/, '')
  .replace(/^"|"$/g, '').replace(/""/g, '"');
const csvRows = () => {
  const lines = body().split(/\\r?\\n/).filter((x) => x.length);
  const head = (lines[0] || '').split(',');
  return lines.slice(1).map((line) => {
    const cells = line.match(/("([^"]|"")*"|[^,]*)(,|$)/g) || [];
    const row = {};
    head.forEach((k, i) => { row[k] = cell(cells[i]); });
    return row;
  });
};
const data = () => (doc() || {}).data || {};
const sets = () => data().dataSets || [];
const setObs = (s) => Object.keys(s.observations || {}).length
  + Object.values(s.series || {})
    .reduce((n, x) => n + Object.keys(x.observations || {}).length, 0);
const obsCount = () => (isCsv()
  ? csvRows().length
  : sets().reduce((n, s) => n + setObs(s), 0));
const ids = (kind) => ((((data().structures || [])[0] || {})[kind] || {})
  .observation || []).map((c) => c.id);
const inRange = (v, lo, hi) => v >= lo && v <= hi;
const at = (o, p) => {
  let c = o;
  for (const part of p.split('.')) {
    const m = part.match(/^([^\\[]*)((\\[\\d+\\])*)$/);
    if (m[1]) {
      if (c == null || !(m[1] in c)) return undefined;
      c = c[m[1]];
    }
    for (const i of (m[2].match(/\\d+/g) || [])) {
      if (!Array.isArray(c)) return undefined;
      c = c[Number(i)];
    }
  }
  return c;
};
"""


def _js(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _js_count(expression: str, expected: Any) -> str:
    if isinstance(expected, dict):
        low = int(expected.get("min", 0))
        high = int(expected.get("max", 2**31))
        return f"api.expect(inRange({expression}, {low}, {high})).to.equal(true);"
    return f"api.expect({expression}).to.equal({int(expected)});"


def _js_status(expected: Any) -> str:
    allowed = expected if isinstance(expected, list) else [expected]
    return f"api.expect({_js([int(s) for s in allowed])}).to.include(res.code);"


def _js_content_type(expected: Any) -> str:
    if expected == "absent":
        return "api.expect(hdr('Content-Type')).to.equal(null);"
    return (
        "api.expect((hdr('Content-Type') || '').toLowerCase())"
        f".to.match(new RegExp('^' + {_js(re.escape(str(expected).lower()))}));"
    )


def _js_header(expected: Any) -> str:
    lines = []
    for name, want in dict(expected).items():
        if want == "absent":
            lines.append(f"api.expect(hdr({_js(name)})).to.equal(null);")
        elif want == "present":
            lines.append(f"api.expect(hdr({_js(name)})).to.not.equal(null);")
        elif str(want).startswith("~"):
            lines.append(
                f"api.expect(hdr({_js(name)}) || '').to.match("
                f"new RegExp({_js(str(want)[1:])}, 'i'));"
            )
        else:
            lines.append(
                f"api.expect((hdr({_js(name)}) || '').toLowerCase())"
                f".to.include({_js(str(want).lower())});"
            )
    return " ".join(lines)


def _js_json_path(expected: Any) -> str:
    lines = []
    for check in expected:
        target = f"at(doc(), {_js(check['path'])})"
        if "exists" in check:
            op = "not.equal" if check["exists"] else "equal"
            lines.append(f"api.expect({target}).to.{op}(undefined);")
        elif "equals" in check:
            lines.append(f"api.expect({target}).to.deep.equal({_js(check['equals'])});")
        elif "length" in check:
            lines.append(
                f"api.expect(({target} || []).length).to.equal({int(check['length'])});"
            )
        elif "matches" in check:
            lines.append(
                f"api.expect(String({target})).to.match("
                f"new RegExp({_js(str(check['matches']))}));"
            )
        else:
            lines.append(
                f"api.expect(JSON.stringify({target})).to.include("
                f"{_js(str(check['contains']))});"
            )
    return " ".join(lines)


def _js_action(expected: Any) -> str:
    return (
        "api.expect([...new Set(isCsv() ? csvRows().map((r) => r.ACTION) : "
        "sets().map((s) => String(s.action)))].sort())"
        f".to.deep.equal([{_js(str(expected))}]);"
    )


def _js_data_shape(expected: Any) -> str:
    return (
        "api.expect(Array.isArray(((doc() || {}).data || {}).structures) ? "
        "'structures' : (((doc() || {}).data || {}).structure ? 'structure' : "
        f"'neither')).to.equal({_js(expected)});"
    )


def _js_csv_distinct(expected: Any) -> str:
    return " ".join(
        f"api.expect(new Set(csvRows().map((r) => r[{_js(k)}])).size)"
        f".to.equal({int(v)});"
        for k, v in dict(expected).items()
    )


#: The same vocabulary, as JavaScript statements.
JS_PREDICATES: Final[dict[str, Callable[[Any], str]]] = {
    "status": _js_status,
    "content_type": _js_content_type,
    "body_empty": lambda e: (
        f"api.expect(body().length === 0).to.equal({_js(bool(e))});"
    ),
    "json_valid": lambda e: f"api.expect(doc() !== null).to.equal({_js(bool(e))});",
    "message_matches": lambda e: (
        f"api.expect(body()).to.match(new RegExp({_js(str(e))}));"
    ),
    "observations": lambda e: _js_count("obsCount()", e),
    "series": lambda e: _js_count(
        "sets().reduce((n, s) => n + Object.keys(s.series || {}).length, 0)", e
    ),
    "datasets": lambda e: _js_count("sets().length", e),
    "observations_per_dataset": lambda e: (
        f"api.expect(sets().map(setObs)).to.deep.equal({_js([int(n) for n in e])});"
    ),
    "observation_attributes": lambda e: (
        f"api.expect(ids('attributes')).to.deep.equal({_js(list(e))});"
    ),
    "measures": lambda e: f"api.expect(ids('measures')).to.deep.equal({_js(list(e))});",
    "data_shape": _js_data_shape,
    "action": _js_action,
    "header": _js_header,
    "json_path": _js_json_path,
    "csv_distinct": _js_csv_distinct,
    "schema_valid": lambda e: "",
}


def describe_block(block: dict[str, Any] | None) -> str:
    """Summarise a block's predicates in one line, for names and the report.

    Args:
        block: An ``observed:`` or ``standard:`` block.

    Returns:
        E.g. ``status 400; message matches 'unknown'``.
    """
    parts = []
    for name, expected in predicates_of(block).items():
        shown = expected if isinstance(expected, str) else _js(expected)
        parts.append(f"{name.replace('_', ' ')} {shown}")
    return "; ".join(parts)


def js_test(label: str, block: dict[str, Any] | None) -> str:
    """Emit one ``api.test(...)`` call asserting every predicate of a block.

    Args:
        label: The test name shown in Insomnia/Postman.
        block: An ``observed:`` or ``standard:`` block.

    Returns:
        A JavaScript statement; empty when the block has no predicates.
    """
    body = " ".join(
        JS_PREDICATES[name](value)
        for name, value in predicates_of(block).items()
        if name not in RUNNER_ONLY
    )
    if not body:
        return ""
    return f"api.test({_js(label)}, () => {{ {body} }});"
