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
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from _insomnia_export import dotted_keys
from _probe_invariants import KINDS
from _probe_manifest import METHODS, block_problems, group_requests, manifest_problems
from tests.fixtures.fxtr_openapi import REPO_ROOT, SEVERITIES, deviation_entries
from tests.fixtures.fxtr_probes import WRITE_HEADINGS, write_manifest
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


def _all_groups(
    manifest: dict[str, Any], *, scaffolding: bool = True
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Every request-bearing group: baseline, probes, controls, observations.

    A group's list holds its setup and teardown too: the report keys evidence
    by ``(group, name)``, so scaffolding names must not collide with requests'.
    Pass ``scaffolding=False`` for the requests alone, the only entries that
    are evidence and so the only ones that carry an observed and a standard block.
    """
    groups = [("baseline", list(manifest.get("baseline") or []))]
    for section in ("probes", "controls", "observations"):
        groups += [
            (
                str(g["id"]),
                group_requests(g) if scaffolding else list(g.get("requests") or []),
            )
            for g in manifest[section]
        ]
    return groups


class TestManifestStructure:
    """The structured blocks the runner and both collections depend on."""

    def test_every_request_has_both_blocks(self, manifest: dict[str, Any]) -> None:
        problems = [
            problem
            # Scaffolding is not evidence: scaffold_problems forbids a block on it.
            for group, requests in _all_groups(manifest, scaffolding=False)
            for request in requests
            for lane in ("observed", "standard")
            for problem in block_problems(
                f"{group} / {request['name']} ({lane})", request.get(lane)
            )
        ]
        assert not problems, "\n".join(problems)

    def test_request_names_are_unique_within_a_group(
        self, manifest: dict[str, Any]
    ) -> None:
        # Stable resource ids are derived from (group, name).
        duplicated = [
            group
            for group, requests in _all_groups(manifest)
            if len({r["name"] for r in requests}) != len(requests)
        ]
        assert not duplicated

    @pytest.mark.parametrize("field", ["summary", "requires", "impact", "fix"])
    def test_every_probe_has_a_developer_report(
        self, manifest: dict[str, Any], field: str
    ) -> None:
        missing = [
            str(p["id"])
            for p in manifest["probes"]
            if not (p.get("report") or {}).get(field)
        ]
        assert not missing, f"probes without report.{field}: {missing}"

    def test_every_invariant_kind_is_implemented(
        self, manifest: dict[str, Any]
    ) -> None:
        unknown = [i["id"] for i in manifest["invariants"] if i["kind"] not in KINDS]
        assert not unknown

    def test_every_linked_deviation_exists(self, manifest: dict[str, Any]) -> None:
        documented = set(deviation_entries())
        dangling = [
            i["id"]
            for i in manifest["invariants"]
            if i.get("deviation") and i["deviation"] not in documented
        ]
        assert not dangling

    def test_the_manifest_breaks_no_safety_rule(self, manifest: dict[str, Any]) -> None:
        # Methods, auth values, scaffolding, anonymous gate/baseline/invariants,
        # the sandbox, and every write through the guard. The runner refuses
        # to start on any of these; this refuses them in CI.
        problems = manifest_problems(manifest)
        assert problems == [], "\n".join(problems)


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

    def test_no_key_would_make_insomnia_reject_the_file(
        self, collection: dict[str, Any]
    ) -> None:
        assert dotted_keys(collection) == []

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

    def test_every_request_carries_its_curl_command(
        self, requests: list[dict[str, Any]]
    ) -> None:
        missing = [
            r["name"] for r in requests if "curl: curl -g -i" not in r["description"]
        ]
        assert not missing

    def test_asserting_requests_carry_an_after_response_test(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # Every deviation request whose standard block asserts something in the
        # browser sandbox gets a test; schema_valid alone is runner-only.
        scripted = [r for r in requests if r["afterResponseScript"]]
        assert all("api.test(" in r["afterResponseScript"] for r in scripted)
        assert len(scripted) > 150

    @pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
    def test_only_known_methods_are_used(
        self, requests: list[dict[str, Any]], method: str
    ) -> None:
        assert {r["method"] for r in requests} <= METHODS
        assert method in {r["method"] for r in requests}

    def test_the_token_variable_is_committed_empty(
        self, collection: dict[str, Any]
    ) -> None:
        environment = next(
            r for r in collection["resources"] if r["_type"] == "environment"
        )["data"]
        assert "token" in environment
        assert not environment["token"]

    def test_authentication_is_absent_or_the_token_template(
        self, builder: ModuleType, requests: list[dict[str, Any]]
    ) -> None:
        # The lasting invariant: no other auth kind, and no committed credential.
        api_key = {
            "type": "apikey",
            "disabled": False,
            "key": "x-api-key",
            "value": builder.CREDENTIAL_TEMPLATE,
            "addTo": "header",
        }
        basic = {
            "type": "apikey",
            "disabled": False,
            "key": "Authorization",
            "value": f"Basic {builder.CREDENTIAL_TEMPLATE}",
            "addTo": "header",
        }
        bearer = {
            "type": "bearer",
            "token": builder.CREDENTIAL_TEMPLATE,
            "prefix": "",
            "disabled": False,
        }
        offenders = [
            r["name"]
            for r in requests
            if r["authentication"] not in ({}, api_key, basic, bearer)
        ]
        assert not offenders

    def test_only_the_d62_evidence_sends_a_bearer_token(
        self, requests: list[dict[str, Any]]
    ) -> None:
        # The service reads its key from x-api-key; bearer is kept only for the
        # requests showing that it is answered 500 (OBS-AUTH-01).
        bearer = [
            r["name"] for r in requests if r["authentication"].get("type") == "bearer"
        ]
        assert bearer
        assert all("valid token" in name for name in bearer)


class TestWriteRequests:
    @pytest.fixture
    def write_collection(
        self, builder: ModuleType, publish_dir: Path
    ) -> list[dict[str, Any]]:
        built: dict[str, Any] = builder.build_collection(
            write_manifest(), WRITE_HEADINGS, publish_dir=publish_dir
        )
        resources: list[dict[str, Any]] = built["resources"]
        return resources

    def _requests(self, resources: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # The synthetic manifest carries a gate, which leads the baseline folder.
        return [r for r in resources if r["_type"] == "request" and r["name"] != "gate"]

    def test_scaffolding_surrounds_the_probe_requests(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        names = [r["name"] for r in self._requests(write_collection)]
        assert names == [
            "setup — create the codelist",
            "deviation — replace it",
            "teardown — delete the codelist",
        ]

    def test_a_body_is_sent_with_tool_variables(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        body = self._requests(write_collection)[1]["body"]
        assert body == {
            "mimeType": "application/vnd.sdmx.structure+xml;version=3.0.0",
            "text": '<str:Codelist agencyID="{{ _.sandbox }}" id="PROBE_CL" '
            'version="1.0.0-draft"/>\n',
        }

    def test_api_key_auth_sends_the_token_variable_as_x_api_key(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        auth = self._requests(write_collection)[1]["authentication"]
        assert (auth["type"], auth["key"], auth["value"], auth["addTo"]) == (
            "apikey",
            "x-api-key",
            "{{ _.token }}",
            "header",
        )

    def test_an_anonymous_request_carries_no_authentication(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        gate = next(r for r in write_collection if r["name"] == "gate")
        assert gate["authentication"] == {}

    def test_the_probe_folder_says_how_to_clean_up(
        self, write_collection: list[dict[str, Any]]
    ) -> None:
        folder = next(r for r in write_collection if r["name"].startswith("D-01"))
        assert "make api-probe-cleanup" in folder["description"]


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
            builder.to_template("/data/dataflow/{nope}", {"flow": "TN1/X/1.0"})

    def test_known_placeholder_expands(self, builder: ModuleType) -> None:
        assert builder.to_template("/d/{flow}", {"flow": "x"}) == "/d/{{ _.flow }}"
