"""Tests for scripts/_probe_manifest.py — URLs, curl commands and predicates.

Offline: every response is a payload captured in docs/api/examples/.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import pytest

from _probe_manifest import (
    AUTH_DISPLAYS,
    JS_PREDICATES,
    PREDICATES,
    RUNNER_ONLY,
    Response,
    block_problems,
    body_file,
    build_url,
    carries_credentials,
    credential_header,
    curl_argv,
    curl_display,
    deviation_headings,
    evaluate,
    expand,
    expected_statuses,
    group_ids,
    group_needs_token,
    is_cacheable,
    iter_requests,
    js_test,
    manifest_problems,
    needs_token,
    observation_count,
    query_for,
    request_base,
    request_body,
    request_problems,
    resolve_path,
    sandbox_problems,
    scaffold_problems,
    schema_for,
    status_text,
)
from tests.fixtures.fxtr_probes import (
    CODELIST_FILE,
    ENVIRONMENT,
    bare_response,
    write_manifest,
)


def _holds(block: dict[str, object], response: Response) -> bool:
    return all(check.passed for check in evaluate(block, response))


class TestDeviationHeadings:
    def test_deviation_headings_reads_title_and_severity(self) -> None:
        text = "### D-07 — something odd · cosmetic\n"
        assert deviation_headings(text) == {"D-07": ("something odd", "cosmetic")}


class TestExpand:
    def test_expand_substitutes_placeholders(self) -> None:
        assert expand("/data/dataflow/{flow}", ENVIRONMENT) == (
            "/data/dataflow/TN1/MILLED_RICE/1.0"
        )

    def test_expand_rejects_an_undefined_placeholder(self) -> None:
        with pytest.raises(ValueError, match="does not define"):
            expand("/data/dataflow/{nope}", ENVIRONMENT)


class TestQueryFor:
    def test_query_for_stringifies_values(self) -> None:
        assert query_for({"query": {"limit": 5}}) == {"limit": "5"}

    def test_query_for_applies_padding(self) -> None:
        query = query_for({"padding": {"param": "c[REF_AREA]", "length": 3}})
        assert query == {"c[REF_AREA]": "AAA"}


class TestBuildUrl:
    def test_build_url_never_percent_encodes(self) -> None:
        request = {
            "path": "/data/dataflow/{flow}/*.*.*",
            "query": {"c[TIME_PERIOD]": "ge:2015%2Ble:2016"},
        }
        assert build_url(request, ENVIRONMENT) == (
            "https://xcore.test/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/*.*.*"
            "?c[TIME_PERIOD]=ge:2015%2Ble:2016"
        )

    def test_build_url_keeps_query_order(self) -> None:
        request = {"path": "/data", "query": {"b": "2", "a": "1"}}
        assert build_url(request, ENVIRONMENT).endswith("/data?b=2&a=1")

    def test_build_url_without_query_has_no_question_mark(self) -> None:
        assert "?" not in build_url({"path": "/structure"}, ENVIRONMENT)

    def test_build_url_uses_the_base_a_request_names(self) -> None:
        environment = {**ENVIRONMENT, "v3_base_url": "https://xcore.test/v3/sdmx"}
        request = {"path": "/structure/dataflow/{flow}", "base": "v3_base_url"}
        assert build_url(request, environment) == (
            "https://xcore.test/v3/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0"
        )


class TestRequestBase:
    def test_request_base_defaults_to_base_url(self) -> None:
        assert request_base({"path": "/structure"}) == "base_url"

    def test_request_base_returns_the_named_entry(self) -> None:
        assert request_base({"path": "/structure", "base": "v3_base_url"}) == (
            "v3_base_url"
        )


class TestCurlArgv:
    def test_curl_argv_get_is_minimal(self) -> None:
        argv = curl_argv({"path": "/structure"}, ENVIRONMENT)
        assert argv == ["curl", "-g", "-i", "https://xcore.test/sdmx/structure"]

    def test_curl_argv_head_uses_head_flag(self) -> None:
        assert "--head" in curl_argv({"path": "/data", "method": "HEAD"}, ENVIRONMENT)

    def test_curl_argv_options_uses_x(self) -> None:
        argv = curl_argv({"path": "/data", "method": "OPTIONS"}, ENVIRONMENT)
        assert argv[3:5] == ["-X", "OPTIONS"]

    def test_curl_argv_adds_headers(self) -> None:
        argv = curl_argv({"path": "/data", "headers": {"Accept": "a/b"}}, ENVIRONMENT)
        assert argv[3:5] == ["-H", "Accept: a/b"]

    def test_curl_display_quotes_shell_metacharacters(self) -> None:
        argv = curl_argv({"path": "/data", "query": {"a": "1", "b": "2"}}, ENVIRONMENT)
        assert curl_display(argv).endswith("'https://xcore.test/sdmx/data?a=1&b=2'")


class TestIterRequests:
    def test_iter_requests_labels_each_group(self) -> None:
        manifest = {
            "baseline": [{"name": "b"}],
            "probes": [{"id": "D-01", "requests": [{"name": "r"}]}],
        }
        assert [(g, r["name"]) for g, r in iter_requests(manifest)] == [
            ("baseline", "b"),
            ("D-01", "r"),
        ]


class TestResponse:
    def test_response_json_is_none_for_invalid_json(
        self, malformed_response: Response
    ) -> None:
        assert malformed_response.json() is None

    def test_response_detects_csv(self, csv_response: Response) -> None:
        assert csv_response.is_csv

    def test_observation_count_counts_flat_messages(
        self, flat_response: Response
    ) -> None:
        assert observation_count(flat_response) == 97

    def test_observation_count_counts_series_messages(
        self, series_response: Response
    ) -> None:
        assert observation_count(series_response) == 97

    def test_observation_count_counts_csv_rows(self, csv_response: Response) -> None:
        assert observation_count(csv_response) == 97

    def test_observation_count_is_none_for_non_data(
        self, malformed_response: Response
    ) -> None:
        assert observation_count(malformed_response) is None


class TestResolvePath:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("a.b[1].c", (True, 3)),
            ("a.b[5].c", (False, None)),
            ("a.x", (False, None)),
        ],
    )
    def test_resolve_path_follows_keys_and_indices(
        self, path: str, expected: tuple[bool, object]
    ) -> None:
        document = {"a": {"b": [{"c": 2}, {"c": 3}]}}
        assert resolve_path(document, path) == expected


class TestPredicates:
    @pytest.mark.parametrize(
        ("block", "holds"),
        [
            ({"status": 200}, True),
            ({"status": [404, 500]}, False),
            ({"content_type": "application/json"}, True),
            ({"content_type": "absent"}, False),
            ({"json_valid": True}, True),
            ({"body_empty": True}, False),
            ({"observations": 97}, True),
            ({"observations": {"min": 1, "max": 10}}, False),
            ({"series": 0}, True),
            ({"datasets": 1}, True),
            ({"observations_per_dataset": [97]}, True),
            ({"observation_attributes": ["SOURCE"]}, True),
            ({"measures": ["OBS_VALUE"]}, True),
            ({"measures": []}, False),
            ({"data_shape": "structures"}, True),
            ({"action": "Information"}, True),
            ({"action": "Merge"}, False),
            ({"message_matches": "MAFF_Agricultural"}, True),
            ({"json_path": [{"path": "data.dataSets", "length": 1}]}, True),
            ({"json_path": [{"path": "data.structure", "exists": True}]}, False),
            ({"schema_valid": True}, True),
        ],
    )
    def test_predicates_on_the_flat_capture(
        self, flat_response: Response, block: dict[str, object], holds: bool
    ) -> None:
        assert _holds(block, flat_response) is holds

    def test_series_predicate_counts_series(self, series_response: Response) -> None:
        assert _holds({"series": 26}, series_response)

    def test_csv_distinct_counts_column_values(self, csv_response: Response) -> None:
        assert _holds({"csv_distinct": {"SOURCE": 4}}, csv_response)

    def test_csv_action_reads_the_action_column(self, csv_response: Response) -> None:
        assert _holds({"action": "I"}, csv_response)

    def test_json_valid_is_false_for_the_malformed_capture(
        self, malformed_response: Response
    ) -> None:
        assert _holds({"json_valid": False}, malformed_response)

    def test_schema_valid_detects_the_d49_violation(
        self, empty_availability_response: Response
    ) -> None:
        assert _holds({"schema_valid": False}, empty_availability_response)

    def test_schema_valid_passes_an_empty_body(self) -> None:
        assert _holds({"schema_valid": True}, bare_response(204))

    @pytest.mark.parametrize(
        ("expected", "holds"),
        [
            ("absent", False),
            ("present", True),
            ("~^Accept-Encoding$", True),
            ("~(^|,)\\s*Accept\\s*(,|$)", False),
            ("encoding", True),
        ],
    )
    def test_header_forms(self, expected: str, holds: bool) -> None:
        response = bare_response(200, headers={"vary": "Accept-Encoding"})
        assert _holds({"header": {"Vary": expected}}, response) is holds

    def test_message_matches_reports_the_matched_text(self) -> None:
        check = evaluate(
            {"message_matches": "Not Found"}, bare_response(404, b"x Not Found")
        )
        assert check[0].actual == "'Not Found'"

    def test_evaluate_rejects_an_unknown_predicate(
        self, flat_response: Response
    ) -> None:
        with pytest.raises(ValueError, match="unknown predicate"):
            evaluate({"nonsense": 1}, flat_response)

    def test_evaluate_skips_basis_and_rule(self, flat_response: Response) -> None:
        assert evaluate({"basis": "none", "rule": "x"}, flat_response) == []


class TestVocabulary:
    def test_every_predicate_has_a_javascript_twin(self) -> None:
        assert set(PREDICATES) == set(JS_PREDICATES)

    def test_runner_only_predicates_are_in_the_vocabulary(self) -> None:
        assert set(PREDICATES) >= RUNNER_ONLY


class TestBlockProblems:
    def test_block_problems_accepts_a_sound_block(self) -> None:
        assert block_problems("x", {"basis": "normative", "status": 200}) == []

    def test_block_problems_reports_a_missing_block(self) -> None:
        assert block_problems("x", None) == ["x: block missing"]

    def test_block_problems_reports_an_unknown_predicate(self) -> None:
        assert block_problems("x", {"nonsense": 1}) == [
            "x: unknown predicate 'nonsense'"
        ]

    def test_block_problems_reports_an_unknown_basis(self) -> None:
        assert block_problems("x", {"basis": "vibes"}) == ["x: unknown basis 'vibes'"]


class TestJsTest:
    def test_js_test_names_the_assertion(self) -> None:
        script = js_test("[D-01 · cosmetic · normative] it works", {"status": 200})
        assert script.startswith('api.test("[D-01 · cosmetic · normative] it works"')

    def test_js_test_is_empty_without_predicates(self) -> None:
        assert js_test("x", {"basis": "none"}) == ""

    def test_js_test_leaves_out_runner_only_predicates(self) -> None:
        assert js_test("x", {"schema_valid": True}) == ""


class TestSchemaFor:
    @pytest.mark.parametrize(
        ("url", "schema"),
        [
            (
                "https://x/sdmx/data/dataflow/A/B/1.0",
                "sdmx-json-data-schema-2.0.0.json",
            ),
            (
                "https://x/sdmx/availability/dataflow",
                "sdmx-json-structure-schema-2.0.0.json",
            ),
            ("https://x/sdmx/schema/dataflow", None),
        ],
    )
    def test_schema_for_picks_by_resource(self, url: str, schema: str | None) -> None:
        assert schema_for(url) == schema


WRITE: dict[str, Any] = {
    "name": "create the codelist",
    "path": "/structure",
    "method": "POST",
    "auth": "api_key",
    "body": CODELIST_FILE,
}
#: A write with a body and the Content-Type a body needs, for scaffolding tests.
TYPED_WRITE: dict[str, Any] = {
    **WRITE,
    "headers": {"Content-Type": "application/vnd.sdmx.structure+xml;version=3.0.0"},
}


class TestCurlArgvWrites:
    def test_curl_argv_shows_a_redacted_api_key_header(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT)
        assert argv[3:7] == ["-X", "POST", "-H", "x-api-key: ***"]

    def test_curl_argv_shows_a_redacted_bearer_header(self) -> None:
        # The D-62 evidence still sends a bearer token on purpose.
        argv = curl_argv({**WRITE, "auth": "bearer"}, ENVIRONMENT)
        assert argv[3:7] == ["-X", "POST", "-H", "Authorization: Bearer ***"]

    def test_curl_argv_takes_the_real_header_from_a_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT, auth_header="@header-file")
        assert argv[5:7] == ["-H", "@header-file"]

    def test_curl_argv_shows_the_committed_body_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT)
        assert argv[-3:-1] == [
            "--data-binary",
            "@docs/api/examples/publish/codelist.xml",
        ]

    def test_curl_argv_sends_the_expanded_body_file(self) -> None:
        argv = curl_argv(WRITE, ENVIRONMENT, body_path="expanded-body")
        assert argv[-2] == "@expanded-body"

    def test_curl_argv_without_auth_or_body_is_unchanged(self) -> None:
        argv = curl_argv({"path": "/structure"}, ENVIRONMENT)
        assert argv == ["curl", "-g", "-i", "https://xcore.test/sdmx/structure"]

    def test_curl_argv_refuses_a_body_without_a_method(self) -> None:
        request = {"name": "forgot the method", "path": "/structure", "body": "x.xml"}
        with pytest.raises(ValueError, match=r"'forgot the method'.*a body needs POST"):
            curl_argv(request, ENVIRONMENT)

    def test_curl_argv_refuses_a_body_on_a_get(self) -> None:
        request = {**WRITE, "method": "GET"}
        with pytest.raises(ValueError, match="a body needs POST, PUT, PATCH or DELETE"):
            curl_argv(request, ENVIRONMENT)


class TestRequestBody:
    def test_request_body_expands_the_environment(self, publish_dir: Path) -> None:
        body = request_body(WRITE, ENVIRONMENT, publish_dir)
        assert body == (
            b'<str:Codelist agencyID="PYXCORE_TEST" id="PROBE_CL" '
            b'version="1.0.0-draft"/>\n'
        )

    def test_request_body_is_none_without_a_body(self) -> None:
        assert request_body({"path": "/structure"}, ENVIRONMENT) is None

    def test_body_file_refuses_a_path_outside_the_folder(
        self, publish_dir: Path
    ) -> None:
        with pytest.raises(ValueError, match="must be a file inside"):
            body_file({"body": "../outside.txt"}, publish_dir)

    def test_body_file_reports_a_missing_file(self, publish_dir: Path) -> None:
        with pytest.raises(ValueError, match="does not exist"):
            body_file({"body": "absent.xml"}, publish_dir)


class TestTokenRules:
    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({"method": "GET"}, False),
            ({"method": "HEAD"}, False),
            ({"method": "POST"}, True),
            ({"method": "delete"}, True),
            ({"method": "GET", "auth": "bearer"}, True),
            ({"method": "GET", "auth": "api_key"}, True),
            ({"method": "GET", "auth": "basic"}, True),
            ({"method": "GET", "headers": {"Authorization": "Bearer nope"}}, False),
            ({"method": "GET", "headers": {"x-api-key": "nope"}}, False),
        ],
    )
    def test_needs_token(self, entry: dict[str, Any], expected: bool) -> None:
        assert needs_token(entry) is expected

    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({"method": "GET"}, True),
            ({"method": "GET", "auth": "bearer"}, False),
            ({"method": "GET", "auth": "api_key"}, False),
            ({"method": "GET", "headers": {"authorization": "Bearer nope"}}, False),
            ({"method": "GET", "headers": {"X-API-Key": "nope"}}, False),
            ({"method": "PUT"}, False),
        ],
    )
    def test_is_cacheable(self, entry: dict[str, Any], expected: bool) -> None:
        assert is_cacheable(entry) is expected

    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({"method": "GET"}, False),
            ({"method": "GET", "headers": {"Accept": "application/json"}}, False),
            ({"auth": "api_key"}, True),
            ({"auth": "bearer"}, True),
            ({"headers": {"Authorization": "Token nope"}}, True),
            ({"headers": {"x-api-key": "nope"}}, True),
        ],
    )
    def test_carries_credentials(self, entry: dict[str, Any], expected: bool) -> None:
        assert carries_credentials(entry) is expected

    def test_group_needs_token_looks_at_scaffolding(self) -> None:
        group = {"requests": [{"method": "GET"}], "teardown": [{"method": "DELETE"}]}
        assert group_needs_token(group)

    def test_group_needs_token_is_false_for_anonymous_reads(self) -> None:
        assert not group_needs_token({"requests": [{"method": "GET"}]})


class TestCredentialHeader:
    def test_credential_header_sends_the_api_key_as_x_api_key(self) -> None:
        assert credential_header("api_key", "k") == "x-api-key: k"

    def test_credential_header_keeps_the_bearer_scheme(self) -> None:
        assert credential_header("bearer", "k") == "Authorization: Bearer k"

    def test_credential_header_sends_the_raw_key_after_basic(self) -> None:
        # sxs reads authorization.slice(6): the key itself, never base64.
        assert credential_header("basic", "k") == "Authorization: Basic k"

    def test_credential_header_rejects_an_unknown_mode(self) -> None:
        with pytest.raises(ValueError, match="unknown auth 'digest'"):
            credential_header("digest", "k")

    @pytest.mark.parametrize("mode", sorted(AUTH_DISPLAYS))
    def test_every_mode_displays_its_header_redacted(self, mode: str) -> None:
        name = credential_header(mode, "k").split(":", 1)[0]
        assert AUTH_DISPLAYS[mode].startswith(f"{name}: ")
        assert AUTH_DISPLAYS[mode].endswith("***")


class TestScaffoldProblems:
    def test_scaffold_problems_accepts_a_sound_entry(self) -> None:
        assert scaffold_problems("D-99 / setup", {**TYPED_WRITE, "status": 201}) == []

    def test_scaffold_problems_reports_missing_keys(self) -> None:
        problems = scaffold_problems("D-99 / setup", {"auth": "bearer"})
        assert problems == [
            "D-99 / setup: missing 'name'",
            "D-99 / setup: missing 'path'",
            "D-99 / setup: missing 'method'",
            "D-99 / setup: missing 'status'",
        ]

    def test_scaffold_problems_reports_a_missing_method_once(self) -> None:
        entry = {"name": "n", "path": "/structure", "status": 200, "body": "x.xml"}
        assert scaffold_problems("w", entry) == ["w: missing 'method'"]

    def test_scaffold_problems_rejects_a_body_without_a_write_method(self) -> None:
        entry = {**TYPED_WRITE, "status": 200, "method": "GET"}
        assert scaffold_problems("w", entry) == ["w: a body needs a write method"]

    def test_scaffold_problems_rejects_evidence_blocks(self) -> None:
        entry = {**TYPED_WRITE, "status": 201, "standard": {"status": 201}}
        assert scaffold_problems("w", entry) == [
            "w: scaffolding carries no standard block"
        ]

    def test_scaffold_problems_rejects_an_unknown_auth(self) -> None:
        entry = {**TYPED_WRITE, "status": 201, "auth": "digest"}
        assert scaffold_problems("w", entry) == ["w: unknown auth 'digest'"]


class TestScaffoldStatuses:
    ENTRY: ClassVar[dict[str, Any]] = {
        "name": "x",
        "path": "/structure",
        "method": "DELETE",
    }

    @pytest.mark.parametrize("status", [200, [200, 404]])
    def test_an_int_or_a_list_is_accepted(self, status: Any) -> None:
        assert scaffold_problems("w", {**self.ENTRY, "status": status}) == []

    @pytest.mark.parametrize("status", [[], ["200"], "200", True, [True]])
    def test_anything_else_is_refused(self, status: Any) -> None:
        assert scaffold_problems("w", {**self.ENTRY, "status": status}) == [
            "w: status must be an integer or a non-empty list of integers"
        ]

    def test_expected_statuses_of_an_int(self) -> None:
        assert expected_statuses({"status": 200}) == (200,)

    def test_expected_statuses_of_a_list(self) -> None:
        assert expected_statuses({"status": [200, 404]}) == (200, 404)

    def test_status_text_joins_with_or(self) -> None:
        assert status_text({"status": [200, 404]}) == "200 or 404"


def _drop_teardown_method(manifest: dict[str, Any]) -> None:
    del manifest["probes"][0]["teardown"][0]["method"]


def _lower_teardown_method(manifest: dict[str, Any]) -> None:
    manifest["probes"][0]["teardown"][0]["method"] = "delete"


def _lower_request_method(manifest: dict[str, Any]) -> None:
    manifest["probes"][0]["requests"][0]["method"] = "put"


def _capitalise_request_auth(manifest: dict[str, Any]) -> None:
    manifest["probes"][0]["requests"][0]["auth"] = "Bearer"


def _send_a_body_with_a_read(manifest: dict[str, Any]) -> None:
    manifest["probes"][0]["requests"][0]["method"] = "GET"


def _authenticate_the_baseline(manifest: dict[str, Any]) -> None:
    manifest["baseline"] = [
        {"name": "structure", "path": "/structure", "auth": "bearer"}
    ]


def _authenticate_the_gate(manifest: dict[str, Any]) -> None:
    manifest["gate"]["auth"] = "bearer"


def _authenticate_an_invariant(manifest: dict[str, Any]) -> None:
    manifest["invariants"] = [
        {
            "id": "API-X",
            "kind": "paging",
            "requests": [{"name": "page", "path": "/structure", "auth": "bearer"}],
        }
    ]


def _write_to_tn1(manifest: dict[str, Any]) -> None:
    manifest["probes"][0]["teardown"][0]["path"] = (
        "/structure/codelist/TN1/PROBE_CL/1.0.0-draft"
    )


def _protect_the_sandbox(manifest: dict[str, Any]) -> None:
    manifest["environment"]["sandbox"] = "TN1"


def _drop_the_sandbox(manifest: dict[str, Any]) -> None:
    del manifest["environment"]["sandbox"]


TEARDOWN = "D-01 / teardown / delete the codelist"
REQUEST = "D-01 / requests / deviation — replace it"
ANONYMOUS = "needs a token, but the gate, baseline and invariants run without one"


class TestManifestProblems:
    def test_manifest_problems_accepts_the_write_manifest(
        self, publish_dir: Path
    ) -> None:
        assert manifest_problems(write_manifest(), publish_dir) == []

    @pytest.mark.parametrize(
        ("mutate", "problem"),
        [
            (_drop_teardown_method, f"{TEARDOWN}: missing 'method'"),
            (_lower_teardown_method, f"{TEARDOWN}: unknown method 'delete'"),
            (_lower_request_method, f"{REQUEST}: unknown method 'put'"),
            (_capitalise_request_auth, f"{REQUEST}: unknown auth 'Bearer'"),
            (_send_a_body_with_a_read, f"{REQUEST}: a body needs a write method"),
            (_authenticate_the_baseline, f"baseline / structure: {ANONYMOUS}"),
            (_authenticate_the_gate, f"gate: {ANONYMOUS}"),
            (_authenticate_an_invariant, f"invariant API-X / page: {ANONYMOUS}"),
            (
                _write_to_tn1,
                f"{TEARDOWN}: DELETE /structure/codelist/TN1/PROBE_CL/1.0.0-draft: "
                "targets ['TN1'], outside the sandbox agency 'PYXCORE_TEST'",
            ),
            (
                _protect_the_sandbox,
                "environment: the sandbox 'TN1' is a protected agency",
            ),
            (_drop_the_sandbox, "environment: defines no sandbox agency"),
        ],
    )
    def test_manifest_problems_reports_each_broken_rule(
        self,
        publish_dir: Path,
        mutate: Callable[[dict[str, Any]], None],
        problem: str,
    ) -> None:
        manifest = write_manifest()
        mutate(manifest)
        assert problem in manifest_problems(manifest, publish_dir)

    def test_manifest_problems_reports_a_body_referencing_another_agency(
        self, publish_dir: Path
    ) -> None:
        # Sandbox fixtures must be self-contained: no reference to SDMX:CL_FREQ.
        (publish_dir / CODELIST_FILE).write_text(
            '<str:Codelist agencyID="{sandbox}"/><Ref agencyID="SDMX" id="CL_FREQ"/>',
            encoding="utf-8",
        )
        problems = manifest_problems(write_manifest(), publish_dir)
        assert (
            "D-01 / setup / create the codelist: POST /structure: targets "
            "['SDMX'], outside the sandbox agency 'PYXCORE_TEST'"
        ) in problems

    def test_manifest_problems_reports_an_undecodable_write_body(
        self, publish_dir: Path
    ) -> None:
        (publish_dir / CODELIST_FILE).write_bytes(
            '<str:Codelist agencyID="{sandbox}"/>'.encode("utf-16")
        )
        problems = manifest_problems(write_manifest(), publish_dir)
        assert any(
            p.startswith("D-01 / setup / create the codelist: 'utf-8' codec")
            for p in problems
        )

    def test_manifest_problems_reports_a_missing_body_file(
        self, publish_dir: Path
    ) -> None:
        (publish_dir / CODELIST_FILE).unlink()
        problems = manifest_problems(write_manifest(), publish_dir)
        assert any(p.endswith("codelist.xml does not exist") for p in problems)


class TestGroupIds:
    def test_every_section_contributes_its_ids(self) -> None:
        manifest = write_manifest()
        manifest["controls"] = [{"id": "API-W-01", "requests": []}]
        manifest["observations"] = [{"id": "OBS-01", "requests": []}]
        assert group_ids(manifest) == {"D-01", "API-W-01", "OBS-01"}

    def test_a_manifest_without_groups_has_no_ids(self) -> None:
        assert group_ids({"environment": {}}) == set()


class TestBodyNeedsContentType:
    def test_a_body_without_content_type_is_refused(self, publish_dir: Path) -> None:
        manifest = write_manifest()
        del manifest["probes"][0]["requests"][0]["headers"]
        assert manifest_problems(manifest, publish_dir) == [
            "D-01 / requests / deviation — replace it: "
            "a body needs a Content-Type header"
        ]

    def test_the_header_name_is_matched_in_any_case(self, publish_dir: Path) -> None:
        manifest = write_manifest()
        manifest["probes"][0]["requests"][0]["headers"] = {
            "content-type": "application/vnd.sdmx.structure+xml;version=3.0.0"
        }
        assert manifest_problems(manifest, publish_dir) == []


def _codelist_put() -> dict[str, Any]:
    return dict(write_manifest()["probes"][0]["requests"][0])


class TestRequestProblems:
    def test_request_problems_accepts_a_sandbox_write(self, publish_dir: Path) -> None:
        assert request_problems("w", _codelist_put(), ENVIRONMENT, publish_dir) == []

    def test_request_problems_accepts_a_plain_read(self, publish_dir: Path) -> None:
        read = {"name": "r", "path": "/structure/dataflow"}
        assert request_problems("r", read, ENVIRONMENT, publish_dir) == []

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            ({"method": "put"}, "w: unknown method 'put'"),
            ({"auth": "Bearer"}, "w: unknown auth 'Bearer'"),
            ({"headers": {}}, "w: a body needs a Content-Type header"),
            (
                {"path": "/structure/codelist/TN1/PROBE_CL/1.0.0-draft"},
                "w: PUT /structure/codelist/TN1/PROBE_CL/1.0.0-draft: targets "
                "['TN1'], outside the sandbox agency 'PYXCORE_TEST'",
            ),
        ],
    )
    def test_request_problems_reports_each_broken_rule(
        self, publish_dir: Path, change: dict[str, Any], problem: str
    ) -> None:
        entry = {**_codelist_put(), **change}
        assert problem in request_problems("w", entry, ENVIRONMENT, publish_dir)


#: The test environment plus a second prefix of the same instance, and one of
#: another host.
BASES: dict[str, str] = {
    **ENVIRONMENT,
    "v3_base_url": "https://xcore.test/v3/sdmx",
    "elsewhere": "https://elsewhere.test/sdmx",
}


class TestBaseProblems:
    def test_request_problems_accepts_an_anonymous_read_on_another_base(
        self, publish_dir: Path
    ) -> None:
        read = {"name": "r", "path": "/structure", "base": "v3_base_url"}
        assert request_problems("r", read, BASES, publish_dir) == []

    @pytest.mark.parametrize(
        ("change", "problem"),
        [
            ({"base": "nope"}, "r: base 'nope' is not an environment entry"),
            ({"base": "elsewhere"}, "r: base 'elsewhere' is not on base_url's host"),
            (
                {"base": "v3_base_url", "auth": "api_key"},
                "r: only an anonymous read may name a base",
            ),
            (
                {"base": "v3_base_url", "headers": {"x-api-key": "nope"}},
                "r: only an anonymous read may name a base",
            ),
        ],
    )
    def test_request_problems_reports_each_broken_base_rule(
        self, publish_dir: Path, change: dict[str, Any], problem: str
    ) -> None:
        entry = {"name": "r", "path": "/structure", **change}
        assert problem in request_problems("r", entry, BASES, publish_dir)

    def test_request_problems_refuses_a_base_on_a_write(
        self, publish_dir: Path
    ) -> None:
        entry = {**_codelist_put(), "base": "v3_base_url"}
        assert "w: only an anonymous read may name a base" in request_problems(
            "w", entry, BASES, publish_dir
        )

    def test_manifest_problems_checks_the_base_of_a_probe_request(
        self, publish_dir: Path
    ) -> None:
        manifest = write_manifest()
        manifest["probes"][0]["requests"].append(
            {"name": "v3 read", "path": "/structure", "base": "nope"}
        )
        assert (
            "D-01 / requests / v3 read: base 'nope' is not an environment entry"
        ) in manifest_problems(manifest, publish_dir)


class TestSandboxProblems:
    def test_sandbox_problems_accepts_the_sandbox(self) -> None:
        assert sandbox_problems({"environment": {"sandbox": "PYXCORE_TEST"}}) == []

    @pytest.mark.parametrize(
        ("environment", "problem"),
        [
            ({}, "environment: defines no sandbox agency"),
            (
                {"sandbox": "tn1"},
                "environment: the sandbox 'tn1' is a protected agency",
            ),
        ],
    )
    def test_sandbox_problems_reports_an_unusable_sandbox(
        self, environment: dict[str, str], problem: str
    ) -> None:
        assert sandbox_problems({"environment": environment}) == [problem]
