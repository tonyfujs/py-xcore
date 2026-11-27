"""Guards for the generated Postman collection.

Built from ``docs/api/probes.yaml`` and ``docs/api/DEVIATIONS.md`` by
``scripts/build_postman.py``, from the same folder tree as the Insomnia
collection. Offline.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import build_postman
from _collection_tree import _scaffold_leaf
from _probe_manifest import METHODS, deviation_headings, load_manifest
from tests.fixtures.fxtr_openapi import DEVIATIONS_PATH, REPO_ROOT
from tests.fixtures.fxtr_probes import ENVIRONMENT, WRITE_HEADINGS, write_manifest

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

    def test_only_known_methods_are_used(self, items: list[dict[str, Any]]) -> None:
        assert {i["request"]["method"] for i in items} <= METHODS

    def test_the_token_variable_is_committed_empty(
        self, collection: dict[str, Any]
    ) -> None:
        variables = {v["key"]: v["value"] for v in collection["variable"]}
        assert "token" in variables
        assert not variables["token"]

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

    def test_api_key_auth_sends_the_token_variable_as_x_api_key(
        self, write_items: list[dict[str, Any]]
    ) -> None:
        assert write_items[1]["request"]["auth"] == {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": "x-api-key", "type": "string"},
                {"key": "value", "value": "{{token}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"},
            ],
        }

    def test_bearer_auth_is_kept_for_the_d62_evidence(self) -> None:
        assert build_postman._auth("bearer") == {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}],
        }

    def test_basic_auth_sends_the_key_itself_after_the_word_basic(self) -> None:
        # Postman's own basic auth would base64 user:password; sxs reads the
        # raw key after "Basic ".
        assert build_postman._auth("basic") == {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": "Authorization", "type": "string"},
                {"key": "value", "value": "Basic {{token}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"},
            ],
        }

    def test_an_unknown_auth_mode_is_refused(self) -> None:
        with pytest.raises(ValueError, match="unknown auth 'digest'"):
            build_postman._auth("digest")


class TestBuilderErrorPaths:
    def test_unknown_placeholder_is_reported(self) -> None:
        with pytest.raises(ValueError, match="which the environment block"):
            build_postman._expand("/data/{nope}", {"flow": "x"})

    def test_known_placeholder_expands(self) -> None:
        assert build_postman._expand("/d/{flow}", {"flow": "x"}) == "/d/{{flow}}"

    def test_url_starts_with_the_base_url_variable(self) -> None:
        url = build_postman._url({"path": "/d/{flow}"}, {"flow": "x"})
        assert url == "{{base_url}}/d/{{flow}}"

    def test_url_starts_with_the_variable_its_base_names(self) -> None:
        request = {"path": "/d/{flow}", "base": "v3_base_url"}
        assert (
            build_postman._url(request, {"flow": "x"}) == "{{v3_base_url}}/d/{{flow}}"
        )


class TestScaffoldLeafStatuses:
    def test_a_status_list_is_named_and_tested_as_a_list(
        self, publish_dir: Path
    ) -> None:
        entry = {
            "name": "delete it",
            "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
            "method": "DELETE",
            "auth": "bearer",
            "status": [200, 404],
        }
        leaf = _scaffold_leaf(entry, "teardown", "D-01", ENVIRONMENT, publish_dir)
        assert "[teardown] returns 200 or 404" in leaf.script
        assert "[200,404]" in leaf.script.replace(" ", "")
