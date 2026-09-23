"""Guards for the generated Insomnia collection.

The collection is built from ``docs/api/probes.yaml`` and the headings in
``docs/api/DEVIATIONS.md``. These tests keep the three in step: a deviation
added to the register without a probe fails here, and so does a committed
collection that no longer matches what the generator produces.

Offline by design — nothing here touches the network, so it runs in CI's
default lane alongside the rest of the unit suite.
"""

from __future__ import annotations

import importlib.util
import json
import re
from types import ModuleType
from typing import Any

import pytest
import yaml

from tests.fixtures.fxtr_openapi import REPO_ROOT, SEVERITIES, deviation_entries
from tests.test_openapi_contract import LIVE_CASES

PROBES_PATH = REPO_ROOT / "docs" / "api" / "probes.yaml"
COLLECTION_PATH = (
    REPO_ROOT / "docs" / "api" / "insomnia" / "py-xcore-deviations.insomnia_v4.json"
)
BUILDER_PATH = REPO_ROOT / "scripts" / "build_insomnia.py"


def _load_builder() -> ModuleType:
    """Import scripts/build_insomnia.py by path.

    ``scripts/`` is not a package and is not on ``sys.path``; loading by path
    avoids depending on pytest's import-mode behaviour, which the testing
    conventions warn against relying on.
    """
    spec = importlib.util.spec_from_file_location("build_insomnia", BUILDER_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def builder() -> ModuleType:
    return _load_builder()


@pytest.fixture(scope="session")
def manifest() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(PROBES_PATH.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="session")
def collection() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(COLLECTION_PATH.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture(scope="session")
def requests(collection: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in collection["resources"] if r["_type"] == "request"]


class TestProbeCoverage:
    def test_every_documented_deviation_has_a_probe(
        self, manifest: dict[str, Any]
    ) -> None:
        probed = {str(probe["id"]) for probe in manifest["probes"]}
        assert probed == set(deviation_entries()), (
            "probes.yaml and DEVIATIONS.md disagree about which deviations exist"
        )

    def test_no_probe_invents_a_deviation(self, manifest: dict[str, Any]) -> None:
        documented = set(deviation_entries())
        extra = sorted(
            str(probe["id"])
            for probe in manifest["probes"]
            if str(probe["id"]) not in documented
        )
        assert not extra, f"probed but absent from the register: {extra}"

    def test_every_severity_has_a_folder(self, builder: ModuleType) -> None:
        assert set(builder.SEVERITY_FOLDERS) == set(SEVERITIES)

    def test_baseline_matches_the_contract_suite(
        self, manifest: dict[str, Any]
    ) -> None:
        expected = [case[0] for case in LIVE_CASES]
        actual = [str(entry["name"]) for entry in manifest["baseline"]]
        assert actual == expected, (
            "the baseline folder must stay in step with LIVE_CASES so the "
            "collection and `make contract` exercise the same known-good set"
        )


class TestGeneratedCollection:
    def test_committed_file_matches_a_fresh_build(self, builder: ModuleType) -> None:
        manifest = yaml.safe_load(PROBES_PATH.read_text(encoding="utf-8"))
        headings = builder.deviation_headings(
            (REPO_ROOT / "docs" / "api" / "DEVIATIONS.md").read_text(encoding="utf-8")
        )
        rendered = builder.render(builder.build_collection(manifest, headings))
        assert rendered == COLLECTION_PATH.read_text(encoding="utf-8"), (
            "docs/api/insomnia/ is stale — run `make insomnia`"
        )

    def test_export_declares_the_v4_format(self, collection: dict[str, Any]) -> None:
        assert collection["_type"] == "export"
        assert collection["__export_format"] == 4

    def test_resource_ids_are_unique(self, collection: dict[str, Any]) -> None:
        ids = [r["_id"] for r in collection["resources"]]
        assert len(ids) == len(set(ids))

    def test_every_resource_has_a_resolvable_parent(
        self, collection: dict[str, Any]
    ) -> None:
        ids = {r["_id"] for r in collection["resources"]}
        dangling = [
            r["_id"]
            for r in collection["resources"]
            if r.get("parentId") is not None and r["parentId"] not in ids
        ]
        assert not dangling


class TestRequestSettings:
    def test_url_encoding_is_disabled_everywhere(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # Load-bearing: the service validates path segments before decoding
        # (D-04), so an encoded `*` or `,` silently returns zero rows.
        offenders = [r["name"] for r in requests if r["settingEncodeUrl"] is not False]
        assert not offenders

    def test_every_template_variable_is_defined(
        self, collection: dict[str, Any], requests: list[dict[str, Any]]
    ) -> None:
        environment = next(
            r for r in collection["resources"] if r["_type"] == "environment"
        )["data"]
        used = {
            name
            for request in requests
            for name in re.findall(r"\{\{\s*_\.(\w+)\s*\}\}", request["url"])
        }
        assert used <= set(environment), (
            f"undefined environment variables: {sorted(used - set(environment))}"
        )

    def test_no_unexpanded_manifest_placeholder_survives(
        self, requests: list[dict[str, Any]]
    ) -> None:
        leftovers = [r["name"] for r in requests if re.search(r"\{\w+\}", r["url"])]
        assert not leftovers, f"unexpanded {{placeholder}} in: {leftovers}"

    def test_every_request_documents_its_expected_result(
        self, requests: list[dict[str, Any]]
    ) -> None:
        bare = [r["name"] for r in requests if not r["description"].strip()]
        assert not bare

    @pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
    def test_only_read_only_methods_are_used(
        self, requests: list[dict[str, Any]], method: str
    ) -> None:
        # The service is read-only; a write verb in here would be a mistake.
        assert {r["method"] for r in requests} <= {"GET", "HEAD", "OPTIONS"}
        assert method in {r["method"] for r in requests}


class TestBuilderErrorPaths:
    """The generator must fail loudly rather than emit a misleading collection."""

    def test_missing_probe_is_reported(self, builder: ModuleType) -> None:
        manifest = {"environment": {"base_url": "x"}, "baseline": [], "probes": []}
        with pytest.raises(ValueError, match="in the register but not probed"):
            builder.build_collection(manifest, {"D-01": ("title", "cosmetic")})

    def test_unknown_probe_is_reported(self, builder: ModuleType) -> None:
        manifest = {
            "environment": {"base_url": "x"},
            "baseline": [],
            "probes": [{"id": "D-99"}],
        }
        with pytest.raises(ValueError, match="probed but not in the register"):
            builder.build_collection(manifest, {})

    def test_unknown_severity_is_reported(self, builder: ModuleType) -> None:
        manifest = {
            "environment": {"base_url": "x"},
            "baseline": [],
            "probes": [{"id": "D-01"}],
        }
        with pytest.raises(ValueError, match="has no folder"):
            builder.build_collection(manifest, {"D-01": ("title", "invented")})

    def test_undefined_placeholder_is_reported(self, builder: ModuleType) -> None:
        with pytest.raises(ValueError, match="which the environment block"):
            builder._expand("/data/dataflow/{nope}", {"flow": "TN1/X/1.0"})

    def test_known_placeholder_expands(self, builder: ModuleType) -> None:
        assert builder._expand("/d/{flow}", {"flow": "x"}) == "/d/{{ _.flow }}"
