"""Tests for scripts/_insomnia_v5.py — the Insomnia v5 YAML serialiser.

The workflows collection is built through it, and its committed file is held to
a fresh build in test_insomnia_workflows.py. These tests pin the shape
Insomnia 13.4.0 writes and reads, and the YAML it is written as.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from _collection_tree import Folder, Leaf
from _insomnia_export import SubEnvironment
from _insomnia_v5 import REQUEST_SETTINGS, export_v5, render_v5, request_item

READ: dict[str, Any] = {"name": "list", "path": "/structure/{flow}"}
WRITE: dict[str, Any] = {
    "name": "create",
    "path": "/structure",
    "method": "POST",
    "auth": "api_key",
    "headers": {"Content-Type": "application/json"},
}
ENVIRONMENT: dict[str, str] = {"flow": "TN1/MILLED_RICE/1.0", "sandbox": "S"}
INSTANCES: tuple[SubEnvironment, ...] = (
    SubEnvironment("DEV", {"base_url": "https://dev.test/sdmx", "token": ""}),
    SubEnvironment("QA", {"base_url": "https://qa.test/sdmx", "token": ""}),
    SubEnvironment("PROD", {"base_url": "", "token": ""}, "#d32f2f"),
)


def _leaf(request: dict[str, Any], **kwargs: Any) -> Leaf:
    return Leaf(
        request["name"], "line one\nline two", request, "test();\n", "f", **kwargs
    )


def _export(active: str | None = "QA") -> dict[str, Any]:
    tree = [
        Folder(
            "F",
            "a folder",
            "f",
            [_leaf(READ), _leaf(WRITE, body='{"id": "{sandbox}"}')],
        )
    ]
    return export_v5(
        tree,
        ENVIRONMENT,
        workspace_key="w",
        environment_key="w",
        name="n",
        description="d\n",
        sub_environments=INSTANCES,
        active_environment=active,
    )


class TestExportV5:
    def test_the_document_is_a_v5_collection(self) -> None:
        document = _export()
        assert (document["type"], document["schema_version"]) == (
            "collection.insomnia.rest/5.0",
            "5.1",
        )

    def test_no_cookie_jar_is_written(self) -> None:
        assert "cookieJar" not in _export()

    def test_folders_nest_their_requests(self) -> None:
        folder = _export()["collection"][0]
        assert [child["name"] for child in folder["children"]] == ["list", "create"]

    def test_the_active_environment_comes_first(self) -> None:
        # Insomnia 13.4.0 selects the first sub-environment on import.
        subs = _export()["environments"]["subEnvironments"]
        assert [s["name"] for s in subs] == ["QA", "DEV", "PROD"]

    def test_sort_keys_keep_the_menu_order(self) -> None:
        subs = _export()["environments"]["subEnvironments"]
        menu = sorted(subs, key=lambda s: s["meta"]["sortKey"])
        assert [s["name"] for s in menu] == ["DEV", "QA", "PROD"]

    def test_only_a_set_colour_is_written(self) -> None:
        subs = _export()["environments"]["subEnvironments"]
        assert [s["name"] for s in subs if "color" in s] == ["PROD"]

    def test_ids_are_stable(self) -> None:
        assert _export() == _export()

    def test_an_unknown_active_environment_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="'STAGING' is not a sub-environment"):
            _export("STAGING")


class TestRequestItem:
    def test_a_read_has_no_body_headers_or_authentication(self) -> None:
        item = request_item(_leaf(READ), sort_key=0, environment=ENVIRONMENT)
        assert not {"body", "headers", "authentication"} & set(item)

    def test_the_url_turns_placeholders_into_variables(self) -> None:
        item = request_item(_leaf(READ), sort_key=0, environment=ENVIRONMENT)
        assert item["url"] == "{{ _.base_url }}/structure/{{ _.flow }}"

    def test_a_write_sends_the_api_key_as_x_api_key(self) -> None:
        item = request_item(
            _leaf(WRITE, body="{}"), sort_key=0, environment=ENVIRONMENT
        )
        assert item["authentication"]["key"] == "x-api-key"

    def test_the_body_keeps_its_label_and_variables(self) -> None:
        item = request_item(
            _leaf(WRITE, body='{"id": "{sandbox}"}'),
            sort_key=0,
            environment=ENVIRONMENT,
        )
        assert item["body"] == {
            "mimeType": "application/json",
            "text": '{"id": "{{ _.sandbox }}"}',
        }

    def test_url_encoding_is_off(self) -> None:
        item = request_item(_leaf(READ), sort_key=0, environment=ENVIRONMENT)
        assert item["settings"]["encodeUrl"] is False

    def test_settings_are_a_fresh_copy(self) -> None:
        # A shared object would be written as a YAML anchor and alias.
        item = request_item(_leaf(READ), sort_key=0, environment=ENVIRONMENT)
        assert item["settings"] == REQUEST_SETTINGS
        assert item["settings"]["cookies"] is not REQUEST_SETTINGS["cookies"]


class TestRenderV5:
    def test_the_text_reads_back_as_the_document(self) -> None:
        document = _export()
        assert yaml.safe_load(render_v5(document)) == document

    def test_multi_line_strings_are_literal_blocks(self) -> None:
        assert "description: |-\n" in render_v5(_export())

    def test_no_anchor_or_alias_is_written(self) -> None:
        text = render_v5(_export())
        assert "&id" not in text
        assert "*id" not in text

    def test_a_long_line_is_not_folded(self) -> None:
        long_name = "x" * 300
        document = {**_export(), "name": long_name}
        assert f"name: {long_name}\n" in render_v5(document)
