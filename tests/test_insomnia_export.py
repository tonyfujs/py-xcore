"""Tests for scripts/_insomnia_export.py — the shared Insomnia v4 serialiser.

Both collections are built through it; the byte-identical rebuild of each
committed file is asserted in test_insomnia_collection.py and
test_insomnia_workflows.py. These tests pin what the two rely on.
"""

from __future__ import annotations

from typing import Any

import pytest

from _collection_tree import Folder, Leaf
from _insomnia_export import (
    CREDENTIAL_TEMPLATE,
    SubEnvironment,
    authentication,
    dotted_keys,
    export_document,
    request_resource,
    request_url,
    stable_id,
)

READ: dict[str, Any] = {"name": "list", "path": "/structure/dataflow"}

#: Three instances in menu order, as the workflows collection has them.
INSTANCES: tuple[SubEnvironment, ...] = (
    SubEnvironment("DEV", {"base_url": "https://dev.test/sdmx", "token": ""}),
    SubEnvironment("QA", {"base_url": "https://qa.test/sdmx", "token": ""}),
    SubEnvironment("PROD", {"base_url": "", "token": ""}, "#d32f2f"),
)


def _export(
    key: str,
    sub_environments: tuple[SubEnvironment, ...] = (),
    active: str | None = None,
) -> dict[str, Any]:
    tree = [Folder("F", "", "f", [Leaf("list", "", READ, "", "f")])]
    return export_document(
        tree,
        {"base_url": "https://xcore.test/sdmx", "token": ""},
        workspace_key=key,
        environment_key=key,
        name="n",
        description="d",
        source="s",
        sub_environments=sub_environments,
        active_environment=active,
    )


def _sub_environments(document: dict[str, Any]) -> list[dict[str, Any]]:
    base = document["resources"][1]
    return [r for r in document["resources"] if r.get("parentId") == base["_id"]]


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


class TestSubEnvironments:
    def test_sub_environments_follow_the_base_environment(self) -> None:
        types = [r["_type"] for r in _export("one", INSTANCES)["resources"]]
        assert types[:5] == ["workspace"] + ["environment"] * 4

    def test_the_active_one_comes_first(self) -> None:
        # Insomnia selects the first sub-environment of an imported file.
        names = [e["name"] for e in _sub_environments(_export("one", INSTANCES, "QA"))]
        assert names == ["QA", "DEV", "PROD"]

    def test_meta_sort_key_keeps_the_given_menu_order(self) -> None:
        menu = sorted(
            _sub_environments(_export("one", INSTANCES, "QA")),
            key=lambda e: e["metaSortKey"],
        )
        assert [e["name"] for e in menu] == ["DEV", "QA", "PROD"]

    def test_without_an_active_one_the_given_order_is_kept(self) -> None:
        names = [e["name"] for e in _sub_environments(_export("one", INSTANCES))]
        assert names == ["DEV", "QA", "PROD"]

    def test_the_colour_is_carried(self) -> None:
        colours = [e["color"] for e in _sub_environments(_export("one", INSTANCES))]
        assert colours == [None, None, "#d32f2f"]

    def test_the_variables_are_carried_in_order(self) -> None:
        prod = _sub_environments(_export("one", INSTANCES))[2]
        assert prod["dataPropertyOrder"] == {"&": ["base_url", "token"]}

    def test_keys_give_each_collection_its_own_sub_environment_ids(self) -> None:
        one = {e["_id"] for e in _sub_environments(_export("one", INSTANCES))}
        two = {e["_id"] for e in _sub_environments(_export("two", INSTANCES))}
        assert not one & two

    def test_an_unknown_active_environment_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="'STAGING' is not a sub-environment"):
            _export("one", INSTANCES, "STAGING")

    def test_a_name_used_twice_is_rejected(self) -> None:
        twice = (*INSTANCES, SubEnvironment("QA", {}))
        with pytest.raises(ValueError, match=r"names used twice: \['QA'\]"):
            _export("one", twice)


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


class TestAuthentication:
    def test_api_key_is_insomnias_api_key_auth_on_the_x_api_key_header(self) -> None:
        # Insomnia 13.4.0 sends apikey + addTo header as the header key: value.
        assert authentication("api_key") == {
            "type": "apikey",
            "disabled": False,
            "key": "x-api-key",
            "value": CREDENTIAL_TEMPLATE,
            "addTo": "header",
        }

    def test_basic_sends_the_key_itself_after_the_word_basic(self) -> None:
        # Insomnia's own basic auth would base64 user:password; sxs reads the
        # raw key after "Basic ".
        assert authentication("basic") == {
            "type": "apikey",
            "disabled": False,
            "key": "Authorization",
            "value": f"Basic {CREDENTIAL_TEMPLATE}",
            "addTo": "header",
        }

    def test_bearer_is_kept_for_the_d62_evidence(self) -> None:
        assert authentication("bearer")["type"] == "bearer"

    def test_no_mode_is_no_authentication(self) -> None:
        assert authentication(None) == {}

    def test_an_unknown_mode_is_refused(self) -> None:
        with pytest.raises(ValueError, match="unknown auth 'digest'"):
            authentication("digest")

    def test_request_resource_carries_the_mode_s_authentication(self) -> None:
        leaf = Leaf("w", "", {**READ, "method": "POST", "auth": "api_key"}, "", "f")
        resource = request_resource(leaf, parent_id="p", sort_key=0, environment={})
        assert resource["authentication"] == authentication("api_key")


class TestRequestUrl:
    def test_request_url_starts_with_the_base_url_variable(self) -> None:
        leaf = Leaf("list", "", READ, "", "f")
        assert request_url(leaf, {}) == "{{ _.base_url }}/structure/dataflow"

    def test_request_url_starts_with_the_variable_its_base_names(self) -> None:
        leaf = Leaf("list", "", {**READ, "base": "v3_base_url"}, "", "f")
        assert request_url(leaf, {}) == "{{ _.v3_base_url }}/structure/dataflow"
