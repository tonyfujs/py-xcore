"""Guards for the generated Postman collection.

Built from ``docs/api/probes.yaml`` and ``docs/api/DEVIATIONS.md`` by
``scripts/build_postman.py``, from the same folder tree as the Insomnia
collection. Offline.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest

import build_postman
from _probe_manifest import deviation_headings, load_manifest
from tests.fixtures.fxtr_openapi import DEVIATIONS_PATH, REPO_ROOT

COLLECTION_PATH = (
    REPO_ROOT
    / "docs"
    / "api"
    / "postman"
    / "py-xcore-deviations.postman_collection.json"
)


def _items(items: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for item in items:
        if "item" in item:
            yield from _items(item["item"])
        else:
            yield item


@pytest.fixture(scope="session")
def collection() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(COLLECTION_PATH.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="session")
def items(collection: dict[str, Any]) -> list[dict[str, Any]]:
    return list(_items(collection["item"]))


class TestGeneratedCollection:
    def test_committed_file_matches_a_fresh_build(self) -> None:
        headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))
        rendered = build_postman.render(
            build_postman.build_collection(load_manifest(), headings)
        )
        assert rendered == COLLECTION_PATH.read_text(encoding="utf-8"), (
            "docs/api/postman/ is stale — run `make postman`"
        )

    def test_collection_declares_the_v2_1_schema(
        self, collection: dict[str, Any]
    ) -> None:
        assert collection["info"]["schema"].endswith("/v2.1.0/collection.json")

    def test_url_encoding_is_disabled_everywhere(
        self, items: list[dict[str, Any]]
    ) -> None:
        # Load-bearing: the service validates path segments before decoding
        # (D-04), so an encoded `*` or `,` silently returns zero rows.
        offenders = [
            i["name"]
            for i in items
            if i.get("protocolProfileBehavior", {}).get("disableUrlEncoding")
            is not True
        ]
        assert not offenders

    def test_only_read_only_methods_are_used(self, items: list[dict[str, Any]]) -> None:
        assert {i["request"]["method"] for i in items} <= {"GET", "HEAD", "OPTIONS"}

    def test_every_variable_used_is_defined(
        self, collection: dict[str, Any], items: list[dict[str, Any]]
    ) -> None:
        defined = {v["key"] for v in collection["variable"]}
        used = {
            name
            for i in items
            for name in re.findall(r"\{\{(\w+)\}\}", i["request"]["url"])
        }
        assert used <= defined

    def test_every_deviation_folder_has_scripted_requests(
        self, collection: dict[str, Any]
    ) -> None:
        severity_folders = collection["item"][1:5]
        unscripted = [
            folder["name"]
            for severity in severity_folders
            for folder in severity["item"]
            if not any("event" in i for i in folder["item"])
        ]
        # D-35 is sporadic and has no single-call assertion; D-24 and D-37 are
        # comparisons, asserted by the runner's invariants.
        assert {name.split(" ")[0] for name in unscripted} == {"D-24", "D-35", "D-37"}


class TestBuilderErrorPaths:
    def test_unknown_placeholder_is_reported(self) -> None:
        with pytest.raises(ValueError, match="which the environment block"):
            build_postman._expand("/data/{nope}", {"flow": "x"})

    def test_known_placeholder_expands(self) -> None:
        assert build_postman._expand("/d/{flow}", {"flow": "x"}) == "/d/{{flow}}"
