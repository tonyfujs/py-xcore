"""Test data for the xcore OpenAPI contract suite.

Loaders for the as-built description in ``docs/api/`` and the payloads captured
verbatim from the live QA service. See ``docs/api/README.md`` for how those were
derived.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import yaml

#: Repository root, resolved from this file rather than the working directory so
#: the suite behaves the same under pytest, tox and an IDE runner.
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

API_DIR: Path = REPO_ROOT / "docs" / "api"
SPEC_PATH: Path = API_DIR / "openapi.yaml"
EXAMPLES_DIR: Path = API_DIR / "examples"

#: Request bodies the write probes send, one per fixture (see ``probes.yaml``),
#: and the write-side responses captured verbatim, named ``*-response.*``.
PUBLISH_DIR: Path = EXAMPLES_DIR / "publish"
SCHEMAS_DIR: Path = API_DIR / "schemas"
DEVIATIONS_PATH: Path = API_DIR / "DEVIATIONS.md"

#: The linter bundled with the ``openapi`` agent skill, reused rather than
#: reimplemented. Run as a module-free script because it has no entry point.
OAS_LINT_SCRIPT: Path = REPO_ROOT / "docs" / "openapi" / "scripts" / "oas_lint.py"

#: Base URL the description declares. Live tests read it from the spec rather
#: than hardcoding it, so the two cannot drift.
QA_BASE_URL: str = "https://idpms-qa.worldbank.org/disseminate/sdmx"

#: The only dataflow published by the QA instance.
QA_AGENCY: str = "TN1"
QA_DATAFLOW: str = "MILLED_RICE"
QA_VERSION: str = "1.0"

#: Observation count of that dataflow. Several deviation guards compare against
#: it to prove a parameter broadened or narrowed a query.
QA_TOTAL_OBSERVATIONS: int = 97

#: Captured payload -> the ``components.schemas`` entry the description assigns
#: it. Drives the offline conformance test.
EXAMPLE_SCHEMA_MAP: dict[str, str] = {
    "data-flat.json": "DataMessage",
    "data-series.json": "DataMessage",
    "data-empty.json": "DataMessage",
    "structure-dataflow.json": "StructureMessage",
    "structure-datastructure.json": "StructureMessage",
    "structure-references-all.json": "StructureMessage",
    "availability-exact.json": "AvailabilityMessage",
    "availability-empty.json": "AvailabilityMessage",
    "metadata-alias.json": "AvailabilityMessage",
    "error-notfound.json": "Error",
    "error-vocabulary.json": "Error",
    "error-notimplemented.json": "Error",
    "publish/write-unauthorized-response.json": "Error",
    "publish/workflow-dataset-structures-response.json": "SubmissionSummary",
    "publish/workflow-codelist-resubmit-response.json": "SubmissionSummary",
    "publish/workflow-codelist-create-response.json": "SubmissionSummary",
}

#: Captured payload -> the normative SDMX-JSON 2.0.0 schema it must satisfy.
#: ``error-*`` files are vendor shapes with no SDMX equivalent, so they are absent.
#: ``availability-empty.json`` is absent because it genuinely violates the schema —
#: see :data:`KNOWN_SCHEMA_VIOLATION` and D-49.
EXAMPLE_SDMX_SCHEMA_MAP: dict[str, str] = {
    "data-flat.json": "sdmx-json-data-schema-2.0.0.json",
    "data-series.json": "sdmx-json-data-schema-2.0.0.json",
    "data-empty.json": "sdmx-json-data-schema-2.0.0.json",
    "structure-dataflow.json": "sdmx-json-structure-schema-2.0.0.json",
    "structure-datastructure.json": "sdmx-json-structure-schema-2.0.0.json",
    "structure-references-all.json": "sdmx-json-structure-schema-2.0.0.json",
    "availability-exact.json": "sdmx-json-structure-schema-2.0.0.json",
}

#: The service's one outright SDMX-JSON 2.0.0 violation (D-49): an empty
#: availability result emits ``values: []`` for every coded dimension, where
#: ``CubeRegionKeyType`` requires ``minItems: 1``. Asserted rather than ignored,
#: so that fixing the service fails the test instead of passing silently.
KNOWN_SCHEMA_VIOLATION: tuple[str, str, int] = (
    "availability-empty.json",
    "sdmx-json-structure-schema-2.0.0.json",
    3,
)

#: Deliberately not a ``.json`` file: it is the literal body of a 406 and it does
#: not parse. See D-21.
MALFORMED_ERROR_PATH: Path = EXAMPLES_DIR / "error-malformed.txt"

#: Deviations that ``openapi.yaml`` deliberately does not cite, because each is
#: about a verb or path the description does not model at all: ``HEAD`` (D-44),
#: ``OPTIONS`` (D-45) and the bare service root (D-48). Anything else missing is a
#: gap — that is what :class:`TestDeviationRegister` guards.
UNCITED_BY_DESIGN: frozenset[str] = frozenset({"D-44", "D-45", "D-48"})

#: Severity labels the register's legend defines. Any other value on an entry
#: heading is a typo, and the summary table would silently omit it.
SEVERITIES: tuple[str, ...] = ("data-loss", "breaking", "unimplemented", "cosmetic")

#: Lower-case HTTP methods an OpenAPI path item can hold.
HTTP_METHODS: tuple[str, ...] = (
    "get", "put", "post", "delete", "options", "head", "patch", "trace",
)  # fmt: skip

#: OpenAPI's lower-case names for the methods that change state. Distinct from
#: scripts/_sandbox.py's upper-case WRITE_METHODS, which reads HTTP requests.
OAS_WRITE_METHODS: tuple[str, ...] = ("post", "put", "patch", "delete")

#: Tags every write operation carries one of (spec §3.3).
MAINTENANCE_TAGS: frozenset[str] = frozenset(
    {"Structure maintenance", "Data maintenance"}
)


def deviation_entries() -> dict[str, str]:
    """Parse the deviation register's entry headings.

    Each heading has the shape ``### D-nn — summary · severity``.

    Returns:
        Mapping of deviation id to its severity label, in document order.
    """
    text = DEVIATIONS_PATH.read_text(encoding="utf-8")
    return dict(re.findall(r"^### (D-\d{2}) — .*?· (\S+)\s*$", text, re.MULTILINE))


def deviation_summary_table() -> dict[str, tuple[int, list[str]]]:
    """Parse the register's summary table.

    Returns:
        Mapping of severity label to its claimed count and claimed member ids.
    """
    text = DEVIATIONS_PATH.read_text(encoding="utf-8")
    rows = re.findall(
        r"^\|\s*\*\*(" + "|".join(SEVERITIES) + r")\*\*\s*\|\s*(\d+)\s*\|([^|]*)\|",
        text,
        re.MULTILINE,
    )
    return {sev: (int(count), re.findall(r"D-\d{2}", ids)) for sev, count, ids in rows}


def cited_deviations() -> set[str]:
    """Deviation ids referenced anywhere in the OpenAPI description."""
    return set(re.findall(r"D-\d{2}", SPEC_PATH.read_text(encoding="utf-8")))


def load_spec() -> dict[str, Any]:
    """Parse the as-built OpenAPI description.

    Returns:
        The description as a plain dict.
    """
    with SPEC_PATH.open(encoding="utf-8") as handle:
        parsed: dict[str, Any] = yaml.safe_load(handle)
    return parsed


def operations(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """Return ``(path, method, operation)`` for every operation in the spec."""
    return [
        (path, method, operation)
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if method in HTTP_METHODS
    ]


def load_example(name: str) -> Any:
    """Parse one captured payload from ``docs/api/examples``.

    Args:
        name: File name within the examples directory.

    Returns:
        The decoded JSON payload.
    """
    with (EXAMPLES_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def load_sdmx_schema(name: str) -> dict[str, Any]:
    """Parse one vendored normative SDMX-JSON 2.0.0 schema.

    Args:
        name: File name within the schemas directory.

    Returns:
        The schema as a plain dict.
    """
    with (SCHEMAS_DIR / name).open(encoding="utf-8") as handle:
        parsed: dict[str, Any] = json.load(handle)
    return parsed


def observation_count(payload: dict[str, Any]) -> int:
    """Count observations in a data message, across all data sets.

    Handles both presentations: flat (``dataSets[].observations``) and grouped
    (``dataSets[].series[].observations``).

    Args:
        payload: A decoded SDMX-JSON data message.

    Returns:
        Total number of observations present.
    """
    total = 0
    for data_set in payload.get("data", {}).get("dataSets", []):
        total += len(data_set.get("observations", {}))
        for series in data_set.get("series", {}).values():
            total += len(series.get("observations", {}))
    return total


def observation_attribute_ids(payload: dict[str, Any]) -> list[str]:
    """List the observation-level attribute ids a data message declares.

    Args:
        payload: A decoded SDMX-JSON data message.

    Returns:
        Attribute ids, in declaration order; empty if none are present.
    """
    structures = payload.get("data", {}).get("structures", [])
    if not structures:
        return []
    attributes = structures[0].get("attributes", {})
    return [component["id"] for component in attributes.get("observation", [])]


def resolved_parameters(
    spec: dict[str, Any], path: str, method: str = "get"
) -> list[dict[str, Any]]:
    """Return one operation's parameters with every ``$ref`` resolved.

    An operation-level parameter replaces a path-level one with the same ``name``
    and ``in``, as OpenAPI 3.1 specifies.

    Args:
        spec: The parsed OpenAPI description.
        path: Key within ``paths``.
        method: Lower-case HTTP method of the operation.

    Returns:
        Path-level parameters first, then operation-level ones.
    """
    path_item = spec["paths"][path]
    components = spec["components"]["parameters"]
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    declared = path_item.get("parameters", []) + path_item[method].get("parameters", [])
    for raw in declared:
        ref = raw.get("$ref")
        parameter = components[ref.rsplit("/", 1)[-1]] if ref else raw
        merged[(parameter["name"], parameter["in"])] = parameter
    return list(merged.values())


def swagger_ui_prefill(parameter: dict[str, Any]) -> Any:
    """Return the value Swagger UI puts in a parameter's "Try it out" field.

    Mirrors ``setDefaultValue`` in ``src/core/components/parameter-row.jsx`` of
    Swagger UI 5.32.15, the version ``docs/api/cdn.json`` pins. For OpenAPI 3 it
    takes the first of: the first named ``examples`` entry, the first media
    type's ``example``, ``example``, ``schema.example``, ``schema.default``. It
    never reads a JSON Schema ``examples`` array, so a value given only there
    leaves the field blank.

    Args:
        parameter: A resolved Parameter Object.

    Returns:
        The prefilled value, or ``None`` when the field starts blank.
    """
    named = parameter.get("examples")
    if named:
        return next(iter(named.values())).get("value")
    content = parameter.get("content")
    if content and "example" in next(iter(content.values())):
        return next(iter(content.values()))["example"]
    if "example" in parameter:
        return parameter["example"]
    schema = parameter.get("schema", {})
    if "example" in schema:
        return schema["example"]
    return schema.get("default")


def try_it_out_request(
    spec: dict[str, Any], path: str, method: str = "get"
) -> tuple[str, dict[str, str]]:
    """Return the request Swagger UI sends when "Execute" is pressed untouched.

    Path segments are percent-encoded as ``encodeURIComponent`` does, which
    leaves the sample values here unchanged. Optional query parameters are sent
    only when prefilled; non-strings are JSON-encoded, as Swagger UI's
    ``stringify`` does (``false``, not ``False``).

    Args:
        spec: The parsed OpenAPI description.
        path: Key within ``paths``.
        method: Lower-case HTTP method of the operation.

    Returns:
        The path relative to the server URL, and the query parameters.

    Raises:
        ValueError: If a required parameter starts blank, in which case Swagger
            UI refuses to send anything.
    """
    url, query = path, {}
    for parameter in resolved_parameters(spec, path, method):
        value = swagger_ui_prefill(parameter)
        if value is None:
            if parameter.get("required"):
                raise ValueError(
                    f"{method.upper()} {path}: required {parameter['in']} parameter "
                    f"{parameter['name']!r} starts blank in Swagger UI"
                )
            continue
        text = value if isinstance(value, str) else json.dumps(value)
        if parameter["in"] == "path":
            url = url.replace(f"{{{parameter['name']}}}", quote(text, safe="!'()*"))
        elif parameter["in"] == "query":
            query[parameter["name"]] = text
    return url, query
