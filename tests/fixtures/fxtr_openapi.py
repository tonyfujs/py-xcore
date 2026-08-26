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

import yaml

#: Repository root, resolved from this file rather than the working directory so
#: the suite behaves the same under pytest, tox and an IDE runner.
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

API_DIR: Path = REPO_ROOT / "docs" / "api"
SPEC_PATH: Path = API_DIR / "openapi.yaml"
EXAMPLES_DIR: Path = API_DIR / "examples"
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
