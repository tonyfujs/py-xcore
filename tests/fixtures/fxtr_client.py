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
