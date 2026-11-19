"""Guards for the generated Insomnia collection of basic workflows.

The collection is built from ``docs/api/workflows.yaml`` by
``scripts/build_insomnia_workflows.py``, as an Insomnia v5 YAML file. These
tests keep the two in step and hold the properties a user relies on when
importing it: every write stays in the sandbox, the token is never committed,
and nothing is URL-encoded.

Offline by design: nothing here touches the network.
"""

from __future__ import annotations

import importlib.util
import json
import re
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from _insomnia_export import dotted_keys
from _probe_manifest import PUBLISH_DIR, expand, load_manifest, request_body
from _sandbox import check_write
from _workflow_manifest import environment_of, environments_of, load_workflows
from tests.fixtures.fxtr_openapi import REPO_ROOT
from tests.fixtures.fxtr_workflows import workflow_manifest, write_step

INSOMNIA_DIR = REPO_ROOT / "docs" / "api" / "insomnia"
COLLECTION_PATH = INSOMNIA_DIR / "py-xcore-workflows.insomnia_v5.yaml"
DEVIATIONS_COLLECTION_PATH = INSOMNIA_DIR / "py-xcore-deviations.insomnia_v4.json"
BUILDER_PATH = REPO_ROOT / "scripts" / "build_insomnia_workflows.py"
PROBES_PATH = REPO_ROOT / "docs" / "api" / "probes.yaml"

TEMPLATE_RE = re.compile(r"\{\{\s*_\.(\w+)\s*\}\}")

#: How the service authenticates (2026-11-11): the key as `x-api-key`.
API_KEY_AUTH: dict[str, Any] = {
    "type": "apikey",
    "disabled": False,
    "key": "x-api-key",
    "value": "{{ _.token }}",
    "addTo": "header",
}


def _load_builder() -> ModuleType:
    """Import scripts/build_insomnia_workflows.py by path, like the other builder."""
    spec = importlib.util.spec_from_file_location(
        "build_insomnia_workflows", BUILDER_PATH
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _walk(nodes: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Every request under some folders, in order."""
    for node in nodes:
        if "children" in node:
            yield from _walk(node["children"])
        else:
            yield node


def _requests_of(document: dict[str, Any]) -> list[dict[str, Any]]:
    return list(_walk(document["collection"]))


def _ids(document: dict[str, Any]) -> list[str]:
    """The id of the collection, every environment, folder and request."""
    environments = document["environments"]
    ids = [document["meta"]["id"], environments["meta"]["id"]]
    ids += [sub["meta"]["id"] for sub in environments.get("subEnvironments", [])]

    def folders(nodes: list[dict[str, Any]]) -> Iterator[str]:
        for node in nodes:
            yield node["meta"]["id"]
            if "children" in node:
                yield from folders(node["children"])

    return ids + list(folders(document["collection"]))


@pytest.fixture(scope="session")
def builder() -> ModuleType:
    return _load_builder()


@pytest.fixture(scope="session")
def collection() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(COLLECTION_PATH.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="session")
def requests(collection: dict[str, Any]) -> list[dict[str, Any]]:
    return _requests_of(collection)


@pytest.fixture(scope="session")
def base_environment(collection: dict[str, Any]) -> dict[str, Any]:
    environments: dict[str, Any] = collection["environments"]
    return environments


@pytest.fixture(scope="session")
def instances(base_environment: dict[str, Any]) -> list[dict[str, Any]]:
    # In file order, which is not menu order: the active one comes first.
    subs: list[dict[str, Any]] = base_environment["subEnvironments"]
    return subs


def _instance(instances: list[dict[str, Any]], name: str) -> dict[str, str]:
    data: dict[str, str] = next(e for e in instances if e["name"] == name)["data"]
    return data


def _writes(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in requests if r["method"] in {"POST", "PUT", "PATCH", "DELETE"}]


def _reads(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in requests if r not in _writes(requests)]


class TestWorkflowManifest:
    def test_the_five_workflows_come_in_order(self) -> None:
        ids = [w["id"] for w in load_workflows()["workflows"]]
        assert ids == ["WF-1", "WF-2", "WF-3", "WF-4", "WF-5"]

    def test_the_sandbox_is_the_one_cleanup_sweeps(self) -> None:
        # `make api-probe-cleanup` reads probes.yaml's sandbox; the folders say it
        # removes what an interrupted workflow run leaves, so the two must agree.
        probes_sandbox = load_manifest(PROBES_PATH)["environment"]["sandbox"]
        assert load_workflows()["environment"]["sandbox"] == probes_sandbox

    def test_every_body_file_is_committed(self) -> None:
        bodies = [
            step["body"]
            for workflow in load_workflows()["workflows"]
            for step in workflow["steps"]
            if "body" in step
        ]
        assert bodies
        assert all((PUBLISH_DIR / body).is_file() for body in bodies)

    @pytest.mark.parametrize(
        "step",
        [
            pytest.param(step, id=f"{w['id']}-{step['name']}")
            for w in load_workflows()["workflows"]
            for step in w["steps"]
            if str(step.get("body", "")).endswith(".csv")
        ],
    )
    def test_every_csv_body_passes_the_sandbox_guard(
        self, step: dict[str, Any]
    ) -> None:
        # TestPublishFixtures in test_openapi_contract.py covers only .json/.xml.
        env = environment_of(load_workflows())
        body = request_body(step, env)
        check_write(step["method"], expand(step["path"], env), body, env["sandbox"])

    def test_the_instances_are_dev_qa_and_prod(self) -> None:
        assert list(environments_of(load_workflows())) == ["DEV", "QA", "PROD"]

    def test_qa_is_the_instance_the_probes_target(self) -> None:
        # docs/api/ was reconstructed against QA; its URL must not drift apart
        # in the two manifests.
        probes_url = load_manifest(PROBES_PATH)["environment"]["base_url"]
        assert environments_of(load_workflows())["QA"]["base_url"] == probes_url

    def test_wf3_sorts_and_keeps_every_attribute_and_measure(self) -> None:
        # The user's edit (2026-11-12): sort=* added, the baseline query kept.
        wf3 = next(w for w in load_workflows()["workflows"] if w["id"] == "WF-3")
        assert wf3["steps"][0]["query"] == {
            "attributes": "all",
            "measures": "all",
            "dimensionAtObservation": "AllDimensions",
            "limit": "1000",
            "sort": "*",
        }


class TestInstances:
    def test_menu_order_is_dev_qa_prod(self, instances: list[dict[str, Any]]) -> None:
        # Insomnia's environment menu sorts by the sort key.
        menu = sorted(instances, key=lambda e: e["meta"]["sortKey"])
        assert [e["name"] for e in menu] == ["DEV", "QA", "PROD"]

    def test_qa_is_selected_on_import(self, instances: list[dict[str, Any]]) -> None:
        # Insomnia 13.4.0 selects the first sub-environment of an imported file.
        assert instances[0]["name"] == "QA"

    @pytest.mark.parametrize("variable", ["base_url", "token"])
    def test_the_base_environment_holds_nothing_per_instance(
        self, base_environment: dict[str, Any], variable: str
    ) -> None:
        assert variable not in base_environment["data"]

    @pytest.mark.parametrize("instance", ["DEV", "QA", "PROD"])
    def test_every_instance_holds_its_own_url_and_token(
        self, instances: list[dict[str, Any]], instance: str
    ) -> None:
        assert list(_instance(instances, instance)) == ["base_url", "token"]

    def test_prod_has_no_url_until_one_is_known(
        self, instances: list[dict[str, Any]]
    ) -> None:
        # Nothing resolved for PROD on 2026-11-11.
        assert _instance(instances, "PROD")["base_url"] == ""

    def test_prod_is_coloured(self, instances: list[dict[str, Any]]) -> None:
        prod = next(e for e in instances if e["name"] == "PROD")
        assert prod["color"] == "#d32f2f"

    def test_only_prod_has_a_colour(self, instances: list[dict[str, Any]]) -> None:
        assert [e["name"] for e in instances if "color" in e] == ["PROD"]


class TestGeneratedCollection:
    def test_committed_file_matches_a_fresh_build(self, builder: ModuleType) -> None:
        rendered = builder.render(builder.build_collection(load_workflows()))
        assert rendered == COLLECTION_PATH.read_text(encoding="utf-8"), (
            "docs/api/insomnia/ is stale — run `make insomnia`"
        )

    def test_the_file_is_an_insomnia_v5_collection(
        self, collection: dict[str, Any]
    ) -> None:
        assert (collection["type"], collection["schema_version"]) == (
            "collection.insomnia.rest/5.0",
            "5.1",
        )

    def test_no_cookie_jar_is_committed(self, collection: dict[str, Any]) -> None:
        # Insomnia's own export carries its cookie jar; a committed file must not.
        assert "cookieJar" not in collection

    def test_no_key_would_make_insomnia_reject_the_file(
        self, collection: dict[str, Any]
    ) -> None:
        assert dotted_keys(collection) == []

    def test_ids_are_unique(self, collection: dict[str, Any]) -> None:
        ids = _ids(collection)
        assert len(ids) == len(set(ids))

    def test_no_id_is_shared_with_the_deviation_collection(
        self, collection: dict[str, Any]
    ) -> None:
        # Two collections must never derive the same id for different things.
        deviations = json.loads(DEVIATIONS_COLLECTION_PATH.read_text(encoding="utf-8"))
        assert not set(_ids(collection)) & {r["_id"] for r in deviations["resources"]}

    def test_there_is_one_folder_per_workflow(self, collection: dict[str, Any]) -> None:
        folders = [folder["name"] for folder in collection["collection"]]
        assert [name.split(" — ")[0] for name in folders] == [
            "WF-1",
            "WF-2",
            "WF-3",
            "WF-4",
            "WF-5",
        ]


class TestRequestSettings:
    def test_url_encoding_is_disabled_everywhere(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # Load-bearing: the service validates path segments before decoding
        # (D-04). Without a settings block Insomnia would default to encoding.
        assert all(r["settings"]["encodeUrl"] is False for r in requests)

    @pytest.mark.parametrize("instance", ["DEV", "QA", "PROD"])
    def test_every_template_variable_is_defined_in_every_instance(
        self,
        requests: list[dict[str, Any]],
        base_environment: dict[str, Any],
        instances: list[dict[str, Any]],
        instance: str,
    ) -> None:
        # Insomnia renders with the base merged under the selected instance,
        # so each variable must resolve whichever instance is selected.
        texts = [
            text
            for r in requests
            for text in (
                r["url"],
                r.get("body", {}).get("text", ""),
                r.get("authentication", {}).get("value", ""),
                *(p["value"] for p in r.get("parameters", [])),
                *(h["value"] for h in r.get("headers", [])),
            )
        ]
        used = {name for text in texts for name in TEMPLATE_RE.findall(text)}
        defined = set(base_environment["data"]) | set(_instance(instances, instance))
        assert used <= defined, sorted(used - defined)

    def test_no_manifest_placeholder_survives(
        self, requests: list[dict[str, Any]]
    ) -> None:
        texts = [
            (r["name"], r["url"] + r.get("body", {}).get("text", "")) for r in requests
        ]
        assert not [name for name, text in texts if re.search(r"\{\w+\}", text)]

    @pytest.mark.parametrize("instance", ["DEV", "QA", "PROD"])
    def test_every_instance_token_is_committed_empty(
        self, instances: list[dict[str, Any]], instance: str
    ) -> None:
        assert _instance(instances, instance)["token"] == ""

    def test_every_write_sends_the_token_template(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # The service reads its key from x-api-key (2026-11-11).
        assert all(r.get("authentication") == API_KEY_AUTH for r in _writes(requests))

    def test_no_read_carries_authentication(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # Reads are anonymous; a bearer header on one is a 500 (D-62).
        assert not [r["name"] for r in _reads(requests) if "authentication" in r]

    def test_no_request_runs_a_pre_request_script(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # The collection carries no runtime guard (reviewed, 5ca3bee).
        assert not [r["name"] for r in requests if "preRequest" in r["scripts"]]

    def test_every_request_carries_a_test(self, requests: list[dict[str, Any]]) -> None:
        assert all("api.test(" in r["scripts"]["afterResponse"] for r in requests)

    def test_every_request_carries_its_curl_command(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # Rendered for QA, the instance selected on import.
        assert all(
            "curl (QA): curl -g -i" in r["meta"]["description"] for r in requests
        )

    def test_the_sdmx_json_writes_are_labelled_application_json(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # D-65: under its SDMX media type the service does not read the body.
        labels = {
            r.get("body", {}).get("mimeType")
            for r in _writes(requests)
            if r.get("body", {}).get("text", "").lstrip().startswith("{")
        }
        assert labels == {"application/json"}


class TestBuilder:
    def test_a_write_body_uses_tool_variables(
        self, builder: ModuleType, publish_dir: Path
    ) -> None:
        built = builder.build_collection(workflow_manifest(), publish_dir=publish_dir)
        write = next(r for r in _requests_of(built) if r["method"] == "POST")
        assert 'agencyID="{{ _.sandbox }}"' in write["body"]["text"]

    def test_steps_are_numbered_in_order(
        self, builder: ModuleType, publish_dir: Path
    ) -> None:
        built = builder.build_collection(workflow_manifest(), publish_dir=publish_dir)
        assert [r["name"] for r in _requests_of(built)] == ["0. list", "0. create"]

    def test_a_write_outside_the_sandbox_fails_the_build(
        self, builder: ModuleType, publish_dir: Path
    ) -> None:
        manifest = workflow_manifest()
        write_step(manifest)["path"] = "/structure/codelist/TN1/X/1.0"
        with pytest.raises(ValueError, match="outside the sandbox agency"):
            builder.build_collection(manifest, publish_dir=publish_dir)

    def test_sub_environments_put_an_empty_token_after_the_url(
        self, builder: ModuleType
    ) -> None:
        qa = builder.sub_environments(workflow_manifest())[0]
        assert qa.data == {"base_url": "https://xcore.test/sdmx", "token": ""}

    def test_sub_environments_carry_the_colour(self, builder: ModuleType) -> None:
        colours = [e.color for e in builder.sub_environments(workflow_manifest())]
        assert colours == [None, "#d32f2f"]

    def test_a_broken_environment_fails_the_build(
        self, builder: ModuleType, publish_dir: Path
    ) -> None:
        manifest = workflow_manifest()
        manifest["environments"]["QA"]["base_url"] = "https://xcore.test/sdmx/"
        with pytest.raises(ValueError, match="base_url must be"):
            builder.build_collection(manifest, publish_dir=publish_dir)

    def test_the_render_reads_back_as_the_document(
        self, builder: ModuleType, publish_dir: Path
    ) -> None:
        built = builder.build_collection(workflow_manifest(), publish_dir=publish_dir)
        assert yaml.safe_load(builder.render(built)) == built
