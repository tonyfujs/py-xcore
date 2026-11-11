"""Tests for scripts/_insomnia_export.py — the shared Insomnia v4 serialiser.

Both collections are built through it; the byte-identical rebuild of each
committed file is asserted in test_insomnia_collection.py and
test_insomnia_workflows.py. These tests pin what the two rely on.
"""

from __future__ import annotations

from typing import Any

import pytest

from _collection_tree import Folder, Leaf
from _insomnia_export import dotted_keys, export_document, request_resource, stable_id

READ: dict[str, Any] = {"name": "list", "path": "/structure/dataflow"}


def _export(key: str) -> dict[str, Any]:
    tree = [Folder("F", "", "f", [Leaf("list", "", READ, "", "f")])]
    return export_document(
        tree,
        {"base_url": "https://xcore.test/sdmx", "token": ""},
        workspace_key=key,
        environment_key=key,
        name="n",
        description="d",
        source="s",
    )


def _ids(document: dict[str, Any], kind: str) -> set[str]:
    return {r["_id"] for r in document["resources"] if r["_type"] == kind}


class TestStableId:
    def test_stable_id_is_deterministic(self) -> None:
        assert stable_id("req", "a", "b") == stable_id("req", "a", "b")

    def test_stable_id_separates_its_parts(self) -> None:
        # "a" + "bc" must not collide with "ab" + "c".
        assert stable_id("req", "a", "bc") != stable_id("req", "ab", "c")


class TestExportDocument:
    @pytest.mark.parametrize("kind", ["workspace", "environment"])
    def test_keys_give_each_collection_its_own_ids(self, kind: str) -> None:
        assert not _ids(_export("one"), kind) & _ids(_export("two"), kind)

    def test_the_environment_belongs_to_the_workspace(self) -> None:
        resources = _export("one")["resources"]
        workspace, environment = resources[0], resources[1]
        assert environment["parentId"] == workspace["_id"]

    def test_folders_and_requests_follow_in_order(self) -> None:
        types = [r["_type"] for r in _export("one")["resources"]]
        assert types == ["workspace", "environment", "request_group", "request"]


class TestRequestResource:
    def test_request_resource_emits_the_pre_request_script(self) -> None:
        leaf = Leaf("w", "", READ, "", "f", pre_script="throw new Error('no');")
        resource = request_resource(leaf, parent_id="p", sort_key=0, environment={})
        assert resource["preRequestScript"] == "throw new Error('no');"

    def test_a_leaf_without_one_has_an_empty_pre_request_script(self) -> None:
        leaf = Leaf("r", "", READ, "", "f")
        resource = request_resource(leaf, parent_id="p", sort_key=0, environment={})
        assert resource["preRequestScript"] == ""


class TestDottedKeys:
    def test_dotted_keys_is_empty_for_a_clean_export(self) -> None:
        assert dotted_keys(_export("one")) == []

    def test_dotted_keys_finds_a_variable_name_with_a_dot(self) -> None:
        document = _export("one")
        document["resources"][1]["data"]["flow.id"] = "X"
        assert dotted_keys(document) == ["flow.id"]

    def test_dotted_keys_looks_inside_lists(self) -> None:
        assert dotted_keys({"a": [{"b": [{"c.d": 1}]}]}) == ["c.d"]

    def test_dotted_keys_ignores_dots_in_values(self) -> None:
        assert dotted_keys({"url": "https://xcore.test/sdmx"}) == []
