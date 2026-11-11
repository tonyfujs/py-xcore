"""Tests for scripts/_workflow_manifest.py — validation, predicates and scripts.

Offline: the Python predicates are held against payloads captured from the QA
service in docs/api/examples/, using the checks committed in
docs/api/workflows.yaml. That proves the read workflows' assertions hold on what
the service really sends; the JavaScript twins are what Insomnia runs.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from _probe_manifest import Response
from _sandbox import PROTECTED_AGENCIES, SANDBOX_RE
from _workflow_manifest import (
    WORKFLOW_PREDICATES,
    build_environment,
    environment_colors,
    environment_of,
    environments_of,
    evaluate_check,
    js_check,
    js_request_guard,
    load_workflows,
    workflow_problems,
)
from tests.fixtures.fxtr_probes import CREDENTIAL, CSV, bare_response, example_response
from tests.fixtures.fxtr_workflows import (
    READ_WHERE,
    STRUCTURE_JSON,
    WORKFLOW_ENVIRONMENT,
    WORKFLOW_INSTANCES,
    WRITE_WHERE,
    read_step,
    workflow_manifest,
    write_step,
)

# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------


def _check(manifest: dict[str, Any], **block: Any) -> None:
    read_step(manifest)["checks"] = [{"basis": "none", "rule": "r", **block}]


def _qa(manifest: dict[str, Any]) -> dict[str, Any]:
    instance: dict[str, Any] = manifest["environments"]["QA"]
    return instance


MUTATIONS: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
    (
        "unknown predicate",
        lambda m: _check(m, nope=1),
        f"{READ_WHERE} / check 0: unknown predicate 'nope'",
    ),
    (
        "undefined path placeholder",
        lambda m: read_step(m).update(path="/data/dataflow/{nope}"),
        f"{READ_WHERE} (path): {{nope}} is not defined in the environment block",
    ),
    (
        "placeholder in a query value",
        lambda m: read_step(m).update(query={"limit": "{flow_id}"}),
        f"{READ_WHERE}: query 'limit' holds a placeholder",
    ),
    (
        "write outside the sandbox",
        lambda m: write_step(m).update(path="/structure/codelist/TN1/X/1.0"),
        "targets ['TN1'], outside the sandbox agency 'PYXCORE_TEST'",
    ),
    (
        "body without a Content-Type",
        lambda m: write_step(m).pop("headers"),
        f"{WRITE_WHERE}: a body needs a Content-Type header",
    ),
    (
        "write without the token",
        lambda m: write_step(m).pop("auth"),
        f"{WRITE_WHERE}: a write needs auth: bearer",
    ),
    (
        "read with the token",
        lambda m: read_step(m).update(auth="bearer"),
        f"{READ_WHERE}: a read must not carry auth",
    ),
    (
        "check without a rule",
        lambda m: read_step(m).update(checks=[{"basis": "none", "status": 200}]),
        f"{READ_WHERE} / check 0: missing 'rule'",
    ),
    (
        "check that asserts nothing",
        lambda m: _check(m),
        f"{READ_WHERE} / check 0: asserts nothing",
    ),
    (
        "runner-only predicate",
        lambda m: _check(m, schema_valid=True),
        "schema_valid needs the probe runner",
    ),
    (
        "undefined json_some template",
        lambda m: _check(m, json_some=[{"path": "data.x", "match": {"id": "{nope}"}}]),
        "{nope} is not defined in the environment block",
    ),
    (
        "json_some without a match",
        lambda m: _check(m, json_some=[{"path": "data.x"}]),
        "json_some entries need a path and a match",
    ),
    (
        "includes_dsd other than true",
        lambda m: _check(m, includes_dsd=False),
        "includes_dsd takes only the value true",
    ),
    (
        "csv_some that is not a list",
        lambda m: _check(m, csv_some={"A": "1"}),
        "csv_some must be a non-empty list",
    ),
    (
        "duplicate step names",
        lambda m: m["workflows"][0]["steps"].append(dict(read_step(m))),
        "WF-1: step name 'list' is used twice",
    ),
    (
        "duplicate workflow ids",
        lambda m: m["workflows"][1].update(id="WF-1"),
        "workflows.yaml: workflow id 'WF-1' is used twice",
    ),
    (
        "protected sandbox",
        lambda m: m["environment"].update(sandbox="TN1"),
        "environment: the sandbox 'TN1' is a protected agency",
    ),
    (
        "unknown step key",
        lambda m: read_step(m).update(standard={}),
        f"{READ_WHERE}: unknown key 'standard'",
    ),
    (
        "missing body file",
        lambda m: write_step(m).update(body="absent.json"),
        "absent.json does not exist",
    ),
    (
        "unknown environment key",
        lambda m: _qa(m).update(region="eu"),
        "environments / QA: unknown key 'region'",
    ),
    (
        "token committed in an environment",
        lambda m: _qa(m).update(token=CREDENTIAL),
        "environments / QA: never commit a token",
    ),
    (
        "bare yes for allow_writes",
        lambda m: _qa(m).update(allow_writes=True),
        'environments / QA: allow_writes must be "yes" or "no"',
    ),
    (
        "missing allow_writes",
        lambda m: _qa(m).pop("allow_writes"),
        "environments / QA: missing 'allow_writes'",
    ),
    (
        "base_url with a trailing slash",
        lambda m: _qa(m).update(base_url="https://xcore.test/sdmx/"),
        "environments / QA: base_url must be",
    ),
    (
        "base_url over plain http",
        lambda m: _qa(m).update(base_url="http://xcore.test/sdmx"),
        "environments / QA: base_url must be",
    ),
    (
        "color that is not #rrggbb",
        lambda m: m["environments"]["PROD"].update(color="red"),
        "environments / PROD: color must be #rrggbb",
    ),
    (
        "unknown active environment",
        lambda m: m.update(active_environment="STAGING"),
        "active_environment 'STAGING' names no environment",
    ),
    (
        "active environment without a URL",
        lambda m: m.update(active_environment="PROD"),
        "environments / PROD: the active environment needs a base_url",
    ),
    (
        "base_url in the shared block",
        lambda m: m["environment"].update(base_url="https://xcore.test/sdmx"),
        "environment: 'base_url' differs per instance",
    ),
    (
        "token in the shared block",
        lambda m: m["environment"].update(token=CREDENTIAL),
        "environment: 'token' differs per instance",
    ),
    (
        "environments that are not a mapping",
        lambda m: m.update(environments=["QA"]),
        "workflows.yaml: environments must be a mapping",
    ),
]


class TestWorkflowProblems:
    def test_workflow_problems_accepts_a_sound_manifest(
        self, publish_dir: Path
    ) -> None:
        assert workflow_problems(workflow_manifest(), publish_dir) == []

    @pytest.mark.parametrize(
        ("mutate", "problem"),
        [pytest.param(m, p, id=i) for i, m, p in MUTATIONS],
    )
    def test_workflow_problems_reports_each_broken_rule(
        self,
        publish_dir: Path,
        mutate: Callable[[dict[str, Any]], None],
        problem: str,
    ) -> None:
        manifest = workflow_manifest()
        mutate(manifest)
        problems = workflow_problems(manifest, publish_dir)
        assert any(problem in p for p in problems), "\n".join(problems)

    @pytest.mark.parametrize(
        "key", ["description", "environments", "active_environment"]
    )
    def test_workflow_problems_reports_a_missing_top_level_key(
        self, publish_dir: Path, key: str
    ) -> None:
        manifest = workflow_manifest()
        del manifest[key]
        assert f"workflows.yaml: missing {key!r}" in workflow_problems(
            manifest, publish_dir
        )

    def test_the_committed_manifest_breaks_no_rule(self) -> None:
        problems = workflow_problems(load_workflows())
        assert problems == [], "\n".join(problems)


# ----------------------------------------------------------------------
# The committed checks, against captured QA responses
# ----------------------------------------------------------------------


def _checks(workflow_id: str) -> list[Any]:
    """Every check block of a workflow's first step, as test parameters."""
    workflow = next(w for w in load_workflows()["workflows"] if w["id"] == workflow_id)
    return [
        pytest.param(block, id=str(block["rule"]))
        for block in workflow["steps"][0]["checks"]
    ]


def _structure_response(name: str) -> Response:
    return example_response(name, content_type=STRUCTURE_JSON)


def _holds(block: dict[str, Any], response: Response, **overrides: str) -> bool:
    environment = {**environment_of(load_workflows()), **overrides}
    return all(check.passed for check in evaluate_check(block, response, environment))


class TestCommittedReadChecks:
    @pytest.mark.parametrize("block", _checks("WF-1"))
    def test_wf1_check_holds_on_the_dataflow_capture(
        self, block: dict[str, Any]
    ) -> None:
        # No allstubs list is captured; the single-dataflow message has the same
        # data.dataflows[] shape with agencyID, id and version.
        assert _holds(block, _structure_response("structure-dataflow.json"))

    @pytest.mark.parametrize("block", _checks("WF-2"))
    def test_wf2_check_holds_on_the_references_all_capture(
        self, block: dict[str, Any]
    ) -> None:
        assert _holds(block, _structure_response("structure-references-all.json"))

    @pytest.mark.parametrize("block", _checks("WF-3"))
    def test_wf3_check_holds_on_the_flat_data_capture(
        self, block: dict[str, Any]
    ) -> None:
        assert _holds(block, example_response("data-flat.json"))

    @pytest.mark.parametrize(
        ("workflow_id", "capture"),
        [
            ("WF-1", "structure-dataflow.json"),
            ("WF-2", "structure-references-all.json"),
            ("WF-3", "data-flat.json"),
        ],
    )
    def test_another_flow_id_fails_the_chosen_dataflow_check(
        self, workflow_id: str, capture: str
    ) -> None:
        # The checks follow the environment, so a different flow_id must fail.
        blocks = [
            b.values[0] for b in _checks(workflow_id) if "json_some" in b.values[0]
        ]
        response = _structure_response(capture)
        assert not any(_holds(b, response, flow_id="NOPE") for b in blocks)


# ----------------------------------------------------------------------
# The workflow predicates in Python
# ----------------------------------------------------------------------


def _json(document: dict[str, Any]) -> Response:
    return bare_response(200, json.dumps(document).encode())


DSD_URN = "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=WB.DEC:DS_X(1.0)"


class TestWorkflowPredicates:
    def test_includes_dsd_follows_the_urn_not_the_dataflow_id(self) -> None:
        response = _json(
            {
                "data": {
                    "dataflows": [{"id": "DF_X", "structure": DSD_URN}],
                    "dataStructures": [
                        {"agencyID": "WB.DEC", "id": "DS_X", "version": "1.0"}
                    ],
                }
            }
        )
        assert _holds({"includes_dsd": True}, response)

    def test_includes_dsd_fails_without_the_named_dsd(self) -> None:
        response = _json(
            {"data": {"dataflows": [{"structure": DSD_URN}], "dataStructures": []}}
        )
        assert not _holds({"includes_dsd": True}, response)

    def test_csv_some_compares_numbers_as_numbers(self) -> None:
        response = example_response("data.csv", content_type=CSV)
        row = {"REF_AREA": "ASIKHM", "TIME_PERIOD": "2017", "OBS_VALUE": "5541424.0"}
        assert _holds({"csv_some": [row]}, response)

    def test_csv_some_fails_on_a_missing_row(self) -> None:
        response = example_response("data.csv", content_type=CSV)
        row = {"REF_AREA": "ASIKHM", "TIME_PERIOD": "2017", "OBS_VALUE": "1"}
        assert not _holds({"csv_some": [row]}, response)

    def test_csv_some_expands_placeholders(self) -> None:
        response = example_response("data.csv", content_type=CSV)
        row = {"STRUCTURE_ID": "{flow_agency}:{flow_id}({flow_version})"}
        assert _holds({"csv_some": [row]}, response)

    def test_evaluate_check_rejects_an_unknown_predicate(self) -> None:
        with pytest.raises(ValueError, match="unknown predicate 'nope'"):
            evaluate_check({"nope": 1}, _json({}), {})


# ----------------------------------------------------------------------
# JavaScript
# ----------------------------------------------------------------------


class TestJsCheck:
    def test_js_check_is_one_named_test(self) -> None:
        script = js_check("[WF-1 · none] listed", {"rule": "x", "status": 200})
        assert script.startswith('api.test("[WF-1 · none] listed", () => {')
        assert script.count("api.test(") == 1

    def test_js_check_combines_shared_and_workflow_predicates(self) -> None:
        script = js_check(
            "t",
            {"status": 200, "json_some": [{"path": "data.x", "match": {"id": "{a}"}}]},
        )
        assert "res.code" in script
        assert 'someItem("data.x", {"id": "{a}"})' in script

    def test_js_check_leaves_out_runner_only_predicates(self) -> None:
        assert "schema" not in js_check("t", {"status": 200, "schema_valid": True})

    def test_js_check_rejects_an_unknown_predicate(self) -> None:
        with pytest.raises(ValueError, match="unknown predicate 'nope'"):
            js_check("t", {"nope": 1})

    @pytest.mark.parametrize("name", sorted(WORKFLOW_PREDICATES))
    def test_every_workflow_predicate_has_javascript(self, name: str) -> None:
        values: dict[str, Any] = {
            "json_some": [{"path": "p", "match": {"k": "v"}}],
            "includes_dsd": True,
            "csv_some": [{"k": "v"}],
        }
        assert "api.expect(" in js_check("t", {name: values[name]})


class TestJsRequestGuard:
    @pytest.mark.parametrize("write", [False, True])
    def test_every_guard_requires_a_base_url(self, write: bool) -> None:
        assert "setting('base_url') === null" in js_request_guard(write=write)

    @pytest.mark.parametrize("write", [False, True])
    def test_every_guard_skips_the_request_and_throws(self, write: bool) -> None:
        guard = js_request_guard(write=write)
        assert "api.execution.skipRequest()" in guard
        assert "throw new Error(" in guard

    @pytest.mark.parametrize("rule", ["allow_writes", "sandbox"])
    def test_the_read_guard_applies_no_write_rule(self, rule: str) -> None:
        assert rule not in js_request_guard(write=False)

    def test_the_write_guard_requires_allow_writes_to_be_yes(self) -> None:
        assert "setting('allow_writes') !== 'yes'" in js_request_guard(write=True)

    @pytest.mark.parametrize("agency", sorted(PROTECTED_AGENCIES))
    def test_the_write_guard_refuses_every_protected_agency(self, agency: str) -> None:
        assert f'"{agency}"' in js_request_guard(write=True)

    def test_the_write_guard_uses_the_sandbox_pattern(self) -> None:
        assert json.dumps(SANDBOX_RE.pattern) in js_request_guard(write=True)


class TestEnvironments:
    def test_environments_of_keeps_the_menu_order(self) -> None:
        assert list(environments_of(workflow_manifest())) == ["QA", "PROD"]

    def test_environments_of_leaves_out_the_color(self) -> None:
        assert "color" not in environments_of(workflow_manifest())["PROD"]

    def test_environment_colors_lists_only_the_instances_that_set_one(self) -> None:
        assert environment_colors(workflow_manifest()) == {"PROD": "#d32f2f"}

    def test_build_environment_adds_the_active_instance_to_the_shared_block(
        self,
    ) -> None:
        assert build_environment(workflow_manifest()) == {
            **WORKFLOW_ENVIRONMENT,
            **WORKFLOW_INSTANCES["QA"],
        }

    def test_environment_of_is_the_shared_block_only(self) -> None:
        assert "base_url" not in environment_of(workflow_manifest())
