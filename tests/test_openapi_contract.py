"""Contract tests for the as-built xcore OpenAPI description.

Five concerns, in order of how often they should fail:

``TestSpecValidity``
    The description is a valid OpenAPI 3.1 document and lints clean. Offline.

``TestTryItOut``
    Every GET on the published Swagger UI page can be executed as it loads, with
    no field typed in: offline, every required parameter is prefilled; live, the
    prefilled request works against QA (integration).

``TestCapturedExamples``
    Every payload in ``docs/api/examples`` validates against both the schema the
    description assigns it and the normative SDMX-JSON 2.0.0 schema. Offline, so
    this is the coverage CI gets without network.

``TestLiveResponses``
    Every documented request, replayed against the QA service. Integration.

``TestDocumentedDeviations``
    Guards on the *known-broken* behaviours recorded in ``docs/api/DEVIATIONS.md``.
    These are the most valuable tests here: when the API team fixes something,
    one of them fails and tells you the documentation is now stale. A failure is
    good news — update ``DEVIATIONS.md`` and ``openapi.yaml``, then the test.
    Integration.

They are ordinary assertions rather than ``xfail``: nothing is broken about the
tests, and ``xfail_strict`` would report a fix as an error without saying which
behaviour changed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator

from tests.fixtures.fxtr_openapi import (
    EXAMPLE_SCHEMA_MAP,
    EXAMPLE_SDMX_SCHEMA_MAP,
    KNOWN_SCHEMA_VIOLATION,
    MALFORMED_ERROR_PATH,
    OAS_LINT_SCRIPT,
    QA_AGENCY,
    QA_BASE_URL,
    QA_DATAFLOW,
    QA_TOTAL_OBSERVATIONS,
    QA_VERSION,
    SEVERITIES,
    SPEC_PATH,
    UNCITED_BY_DESIGN,
    cited_deviations,
    deviation_entries,
    deviation_summary_table,
    load_example,
    load_sdmx_schema,
    load_spec,
    observation_attribute_ids,
    observation_count,
    resolved_parameters,
    swagger_ui_prefill,
    try_it_out_request,
)

#: The path of every GET (the method the published console sends), as a pytest
#: parameter named by its operationId.
GET_PATHS: list[Any] = [
    pytest.param(path, id=item["get"]["operationId"])
    for path, item in load_spec()["paths"].items()
    if "get" in item
]

FLOW = f"{QA_AGENCY}/{QA_DATAFLOW}/{QA_VERSION}"
DATA_PATH = f"/data/dataflow/{FLOW}"
TIMEOUT = httpx.Timeout(60.0)


def _validator_for(spec: dict[str, Any], schema_name: str) -> Draft202012Validator:
    """Build a validator for one ``components.schemas`` entry.

    The whole ``components`` block is carried along as the schema resource root
    so internal ``#/components/schemas/...`` pointers resolve without a registry.

    Args:
        spec: The parsed OpenAPI description.
        schema_name: Key within ``components.schemas``.

    Returns:
        A validator bound to that schema.
    """
    return Draft202012Validator(
        {
            "$ref": f"#/components/schemas/{schema_name}",
            "components": spec["components"],
        }
    )


def _errors(validator: Draft202012Validator, payload: Any) -> list[str]:
    """Collect validation errors as readable ``path: message`` strings."""
    return [
        f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
        for e in sorted(
            validator.iter_errors(payload), key=lambda e: list(e.absolute_path)
        )
    ]


def _get(
    path: str, params: dict[str, Any] | None = None, **kwargs: Any
) -> httpx.Response:
    """GET against the QA service, retrying once on an empty read.

    A probe observed a single request return zero bytes with no status line while
    the identical retry succeeded (D-35), so one retry is part of the documented
    contract rather than defensive padding.

    Args:
        path: Path relative to the declared server URL.
        params: Query parameters.
        **kwargs: Passed through to ``httpx.get`` (e.g. ``headers``).

    Returns:
        The response.
    """
    url = f"{QA_BASE_URL}{path}"
    try:
        return httpx.get(url, params=params, timeout=TIMEOUT, **kwargs)
    except (httpx.RemoteProtocolError, httpx.ReadError):
        return httpx.get(url, params=params, timeout=TIMEOUT, **kwargs)


class TestSpecValidity:
    def test_spec_is_valid_openapi(self) -> None:
        from openapi_spec_validator import validate
        from openapi_spec_validator.readers import read_from_filename

        spec_dict, _ = read_from_filename(str(SPEC_PATH))
        validate(spec_dict)  # raises OpenAPIValidationError on failure

    def test_spec_lints_without_errors(self) -> None:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [
                sys.executable,
                str(OAS_LINT_SCRIPT),
                str(SPEC_PATH),
                "--min-severity",
                "error",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"oas_lint reported errors:\n{result.stdout}"

    def test_spec_declares_the_qa_server(self, openapi_spec: dict[str, Any]) -> None:
        assert openapi_spec["servers"][0]["url"] == QA_BASE_URL

    def test_spec_declares_no_security_schemes(
        self, openapi_spec: dict[str, Any]
    ) -> None:
        # The service is genuinely anonymous; an unreferenced scheme would be a lie.
        assert "securitySchemes" not in openapi_spec["components"]

    def test_every_operation_declares_implementation_status(
        self, openapi_spec: dict[str, Any]
    ) -> None:
        allowed = {"implemented", "partial", "not-implemented"}
        missing = [
            operation["operationId"]
            for path_item in openapi_spec["paths"].values()
            for method, operation in path_item.items()
            if method == "get"
            and operation.get("x-implementation-status") not in allowed
        ]
        assert not missing, f"operations without a valid status: {missing}"


class TestTryItOut:
    """The published page is a console: "Execute" must work without typing.

    Swagger UI prefills a field only from the places :func:`swagger_ui_prefill`
    reads. A sample value kept only in a JSON Schema ``examples`` array leaves a
    required field blank, and Swagger UI then refuses to send the request.
    """

    @pytest.mark.parametrize(
        ("parameter", "expected"),
        [
            ({"name": "id", "in": "path", "example": "A"}, "A"),
            ({"name": "id", "in": "path", "schema": {"default": "A"}}, "A"),
            ({"name": "id", "in": "path", "schema": {"examples": ["A"]}}, None),
        ],
        ids=["parameter-example", "schema-default", "schema-examples-array"],
    )
    def test_swagger_ui_prefill_reads_only_what_swagger_ui_reads(
        self, parameter: dict[str, Any], expected: str | None
    ) -> None:
        assert swagger_ui_prefill(parameter) == expected

    @pytest.mark.parametrize("path", GET_PATHS)
    def test_every_required_parameter_is_prefilled(
        self, openapi_spec: dict[str, Any], path: str
    ) -> None:
        blank = [
            parameter["name"]
            for parameter in resolved_parameters(openapi_spec, path)
            if parameter.get("required") and swagger_ui_prefill(parameter) is None
        ]
        assert not blank, f"GET {path}: Swagger UI leaves {blank} blank"

    @pytest.mark.integration
    @pytest.mark.parametrize("path", GET_PATHS)
    def test_untouched_execute_returns_a_working_response(
        self, openapi_spec: dict[str, Any], path: str
    ) -> None:
        # An implemented operation must answer its defaults with data, not merely
        # with a documented error; an unimplemented one with its documented status.
        operation = openapi_spec["paths"][path]["get"]
        expected = {int(code) for code in operation["responses"] if code != "default"}
        if operation["x-implementation-status"] != "not-implemented":
            expected = {code for code in expected if 200 <= code < 300}
        url, query = try_it_out_request(openapi_spec, path)

        status = _get(url, query).status_code

        assert status in expected, (
            f"GET {url} {query} returned {status}, expected one of {sorted(expected)}"
        )


class TestCapturedExamples:
    @pytest.mark.parametrize(
        ("name", "schema_name"), sorted(EXAMPLE_SCHEMA_MAP.items())
    )
    def test_example_matches_spec_schema(
        self, openapi_spec: dict[str, Any], name: str, schema_name: str
    ) -> None:
        errors = _errors(_validator_for(openapi_spec, schema_name), load_example(name))
        assert not errors, f"{name} does not match {schema_name}:\n" + "\n".join(errors)

    @pytest.mark.parametrize(
        ("name", "schema_file"), sorted(EXAMPLE_SDMX_SCHEMA_MAP.items())
    )
    def test_example_matches_normative_sdmx_schema(
        self, name: str, schema_file: str
    ) -> None:
        # The whole point of the SDMX 3.0 baseline: against 2.0.0 these are clean.
        # See docs/api/schemas/PROVENANCE.md.
        validator = Draft202012Validator(load_sdmx_schema(schema_file))
        errors = _errors(validator, load_example(name))
        assert not errors, f"{name} violates {schema_file}:\n" + "\n".join(errors)

    def test_empty_availability_violates_the_normative_schema(self) -> None:
        # D-49, the service's only outright schema violation. Asserted rather
        # than excluded so that fixing it fails here and prompts an update.
        name, schema_file, expected = KNOWN_SCHEMA_VIOLATION
        validator = Draft202012Validator(load_sdmx_schema(schema_file))
        errors = _errors(validator, load_example(name))

        assert len(errors) == expected, (
            f"{name} produced {len(errors)} errors, expected {expected}. "
            f"If the service was fixed, update D-49 and this test:\n"
            + "\n".join(errors)
        )
        assert all("should be non-empty" in error for error in errors)

    def test_malformed_error_capture_is_not_valid_json(self) -> None:
        # D-21. Keeping a body that cannot be parsed is the point of this file;
        # if it ever starts parsing, the service was fixed.
        raw = MALFORMED_ERROR_PATH.read_text(encoding="utf-8")
        with pytest.raises(json.JSONDecodeError, match="property name enclosed"):
            json.loads(raw)


class TestDeviationRegister:
    """Keeps DEVIATIONS.md and openapi.yaml honest about each other.

    The register's counts used to be hand-maintained and its ids hand-cited, so
    both went stale the moment an entry moved. These assertions recompute from
    the documents themselves.
    """

    def test_every_deviation_is_cited_or_explicitly_exempt(self) -> None:
        registered = set(deviation_entries())
        orphans = registered - cited_deviations() - UNCITED_BY_DESIGN
        assert not orphans, (
            f"registered but never cited in openapi.yaml: {sorted(orphans)}. "
            "Cite them, or add them to UNCITED_BY_DESIGN with a reason."
        )

    def test_spec_cites_no_unregistered_deviation(self) -> None:
        dangling = cited_deviations() - set(deviation_entries())
        assert not dangling, (
            f"openapi.yaml cites ids the register does not define: {sorted(dangling)}. "
            "An entry was renumbered, relocated or withdrawn."
        )

    def test_exemptions_are_all_real_entries(self) -> None:
        # A stale exemption would silently suppress a genuine orphan.
        registered = set(deviation_entries())
        assert registered >= UNCITED_BY_DESIGN, sorted(UNCITED_BY_DESIGN - registered)

    def test_every_entry_uses_a_defined_severity(self) -> None:
        bad = {d: s for d, s in deviation_entries().items() if s not in SEVERITIES}
        assert not bad, f"entries with an unknown severity label: {bad}"

    @pytest.mark.parametrize("severity", SEVERITIES)
    def test_summary_table_matches_the_entries(self, severity: str) -> None:
        actual = sorted(d for d, s in deviation_entries().items() if s == severity)
        table = deviation_summary_table()
        assert severity in table, f"summary table has no {severity} row"
        claimed_count, claimed_ids = table[severity]

        assert sorted(claimed_ids) == actual, (
            f"{severity}: table lists {sorted(claimed_ids)}, entries say {actual}"
        )
        assert claimed_count == len(actual), (
            f"{severity}: table claims {claimed_count}, entries say {len(actual)}"
        )


#: ``(id, path, params, allowed statuses, expected Content-Type prefix, schema)``
LIVE_CASES: list[tuple[str, str, dict[str, Any], tuple[int, ...], str, str | None]] = [
    (
        "data-flat",
        DATA_PATH,
        {
            "attributes": "all",
            "measures": "all",
            "dimensionAtObservation": "AllDimensions",
            "limit": 100,
        },
        (200, 206),
        "application/json",
        "DataMessage",
    ),
    (
        "data-series",
        DATA_PATH,
        {"dimensionAtObservation": "TIME_PERIOD"},
        (200, 206),
        "application/json",
        "DataMessage",
    ),
    (
        "data-empty",
        f"{DATA_PATH}/BOGUSCODE.TONES.A",
        {},
        (200, 206),
        "application/json",
        "DataMessage",
    ),
    (
        "data-csv",
        DATA_PATH,
        {"format": "csv"},
        (200,),
        "application/vnd.sdmx.data+csv",
        None,
    ),
    (
        "structure-dataflow",
        f"/structure/dataflow/{FLOW}",
        {},
        (200,),
        "application/vnd.sdmx.structure+json",
        "StructureMessage",
    ),
    (
        "structure-datastructure",
        f"/structure/datastructure/{FLOW}",
        {},
        (200,),
        "application/vnd.sdmx.structure+json",
        "StructureMessage",
    ),
    (
        "structure-references-all",
        f"/structure/dataflow/{FLOW}",
        {"references": "all"},
        (200,),
        "application/vnd.sdmx.structure+json",
        "StructureMessage",
    ),
    (
        "availability",
        f"/availability/dataflow/{FLOW}",
        {},
        (200,),
        "application/json",
        "AvailabilityMessage",
    ),
    (
        "availability-by-component",
        f"/availability/dataflow/{FLOW}/*.*.*/REF_AREA",
        {},
        (200,),
        "application/json",
        "AvailabilityMessage",
    ),
    (
        "metadata-alias",
        f"/metadata/dataflow/{FLOW}",
        {},
        (200,),
        "application/json",
        "AvailabilityMessage",
    ),
    ("schema-501", f"/schema/dataflow/{FLOW}", {}, (501,), "application/json", "Error"),
    (
        "not-found",
        f"/data/dataflow/{QA_AGENCY}/NOPE/1.0",
        {},
        (404,),
        "application/json",
        "Error",
    ),
    ("registration-400", "/registration/id/1", {}, (400,), "application/json", "Error"),
]


@pytest.mark.integration
class TestLiveResponses:
    @pytest.mark.parametrize(
        ("path", "params", "statuses", "content_type", "schema_name"),
        [case[1:] for case in LIVE_CASES],
        ids=[case[0] for case in LIVE_CASES],
    )
    def test_live_response_matches_spec(
        self,
        openapi_spec: dict[str, Any],
        path: str,
        params: dict[str, Any],
        statuses: tuple[int, ...],
        content_type: str,
        schema_name: str | None,
    ) -> None:
        response = _get(path, params)

        assert response.status_code in statuses, (
            f"{path} returned {response.status_code}, spec documents {statuses}"
        )
        assert response.headers["content-type"].startswith(content_type), (
            f"{path} returned {response.headers['content-type']!r}, "
            f"spec documents {content_type!r}"
        )

        if schema_name is None:
            return
        errors = _errors(_validator_for(openapi_spec, schema_name), response.json())
        assert not errors, f"{path} does not match {schema_name}:\n" + "\n".join(errors)

    def test_service_requires_no_authentication(self) -> None:
        # No securitySchemes are declared, so this must hold.
        assert _get(DATA_PATH, {"limit": 1}).status_code in (200, 206)

    def test_empty_result_is_200_not_204(self) -> None:
        # D-19.
        response = _get(f"{DATA_PATH}/BOGUSCODE.TONES.A")
        assert response.status_code == 200
        assert observation_count(response.json()) == 0


@pytest.mark.integration
class TestDocumentedDeviations:
    """Guards on known-broken behaviour. A failure here means the API was fixed."""

    def test_attributes_obs_drops_observation_attributes(self) -> None:
        # D-11. SOURCE is presented at observation level yet excluded by
        # attributes=obs, because the DSD declares it against the dataflow.
        baseline = _get(DATA_PATH).json()
        assert observation_attribute_ids(baseline) == ["SOURCE"]

        stripped = _get(DATA_PATH, {"attributes": "obs"}).json()
        assert observation_attribute_ids(stripped) == []

    def test_unrecognised_attributes_value_silently_strips(self) -> None:
        # D-11. A typo must behave exactly like the documented strip path.
        typo = _get(DATA_PATH, {"attributes": "NOT_A_REAL_VALUE"})
        assert typo.status_code == 200
        assert observation_attribute_ids(typo.json()) == []

    def test_unrecognised_measures_value_silently_strips(self) -> None:
        # D-12. Note the shape: `measures` keeps its `observation` key and empties
        # the array rather than becoming {}. SDMX-JSON gives an *absent* measures
        # key a different meaning, so the distinction matters to a decoder.
        baseline = _get(DATA_PATH).json()
        assert baseline["data"]["structures"][0]["measures"]["observation"] != []

        typo = _get(DATA_PATH, {"measures": "NOT_A_REAL_VALUE"})
        assert typo.status_code == 200
        assert typo.json()["data"]["structures"][0]["measures"]["observation"] == []

    def test_unknown_component_filter_broadens_the_query(self) -> None:
        # D-13. The dangerous one: a typo'd dimension returns everything.
        filtered = _get(DATA_PATH, {"c[REF_AREA]": "ASIKHM001"})
        assert observation_count(filtered.json()) < QA_TOTAL_OBSERVATIONS

        typo = _get(DATA_PATH, {"c[NOSUCHDIM]": "ASIKHM001"})
        assert typo.status_code == 200
        assert observation_count(typo.json()) == QA_TOTAL_OBSERVATIONS

    def test_offset_without_limit_returns_nothing(self) -> None:
        # D-14.
        alone = _get(DATA_PATH, {"offset": 5})
        assert observation_count(alone.json()) == 0

        paired = _get(DATA_PATH, {"limit": 5, "offset": 5})
        assert observation_count(paired.json()) == 5

    def test_degenerate_limit_values_succeed(self) -> None:
        # D-14. Each of these should arguably be a 400.
        assert observation_count(_get(DATA_PATH, {"limit": -1}).json()) == 1
        assert observation_count(_get(DATA_PATH, {"limit": "abc"}).json()) == 0

    def test_sort_requires_explicit_dimension_at_observation(self) -> None:
        # D-23.
        assert _get(DATA_PATH, {"sort": "REF_AREA"}).status_code == 406

        with_dim = _get(
            DATA_PATH,
            {"sort": "REF_AREA", "dimensionAtObservation": "AllDimensions"},
        )
        assert with_dim.status_code == 200

    def test_some_error_bodies_are_not_valid_json(self) -> None:
        # D-21. The single most important thing a client author must know.
        response = _get(DATA_PATH, {"dimensionAtObservation": "NOPE"})
        assert response.status_code == 406
        assert response.headers["content-type"].startswith("application/json")
        with pytest.raises(json.JSONDecodeError, match="property name enclosed"):
            json.loads(response.text)

    def test_as_of_returns_404(self) -> None:
        # D-04 / "not a deviation": asOf is not in SDMX 3.0, but it breaks the
        # request rather than being ignored like every other unknown parameter.
        assert _get(DATA_PATH, {"asOf": "2019-01-01T00:00:00Z"}).status_code == 404

    def test_unknown_query_parameters_are_ignored(self) -> None:
        # D-29 corollary: a 200 is never evidence that a parameter is supported.
        response = _get(DATA_PATH, {"thisParameterDoesNotExist": "1"})
        assert response.status_code == 200
        assert observation_count(response.json()) == QA_TOTAL_OBSERVATIONS

    def test_accept_header_is_not_negotiated(self) -> None:
        # D-28. An unsatisfiable Accept returns 200 JSON, not 406.
        response = _get(DATA_PATH, {"limit": 1}, headers={"Accept": "application/pdf"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")

    def test_data_never_returns_an_sdmx_media_type(self) -> None:
        # D-25. Content-Type is a property of the handler, not the request.
        response = _get(
            DATA_PATH,
            {"limit": 1},
            headers={"Accept": "application/vnd.sdmx.data+json;version=2.0.0"},
        )
        assert response.headers["content-type"].startswith("application/json")

    def test_metadata_endpoint_is_an_availability_alias(self) -> None:
        # D-02. Identical once the per-request meta block is removed.
        metadata = _get(f"/metadata/dataflow/{FLOW}").json()
        availability = _get(f"/availability/dataflow/{FLOW}").json()
        assert metadata["data"] == availability["data"]

    def test_structure_item_query_fails_for_child_items(self) -> None:
        # D-05. Only parentless items resolve.
        scheme = _get("/structure/codelist/SDMX/CL1/1.0.0", {"detail": "full"})
        if scheme.status_code != 200:
            pytest.skip("codelist SDMX:CL1(1.0.0) is not present on this instance")

        codes = scheme.json()["data"]["codelists"][0]["codes"]
        parentless = [c["id"] for c in codes if "parent" not in c]
        children = [c["id"] for c in codes if "parent" in c]
        if not parentless or not children:
            pytest.skip("codelist has no parent/child pair to compare")

        assert (
            _get(f"/structure/codelist/SDMX/CL1/1.0.0/{parentless[0]}").status_code
            == 200
        )
        assert (
            _get(f"/structure/codelist/SDMX/CL1/1.0.0/{children[0]}").status_code == 404
        )

    def test_structure_format_xml_returns_500(self) -> None:
        # D-31. A leaked Node TypeError, plus an XML Content-Type on a JSON body.
        response = _get(f"/structure/dataflow/{FLOW}", {"format": "xml"})
        assert response.status_code == 500
        assert response.headers["content-type"].startswith("application/xml")
        assert "message" in response.json()

    def test_data_defaults_to_flat_packaging(self) -> None:
        # D-51. SDMX 3.0 expects the time dimension to be at observation level by
        # default when the DSD has one; this service packages flat instead.
        default = _get(DATA_PATH).json()
        data_set = default["data"]["dataSets"][0]

        assert observation_count(default) == QA_TOTAL_OBSERVATIONS
        assert "observations" in data_set, "default response is no longer flat"
        assert "series" not in data_set, (
            "the service now groups by default — D-51 may be fixed; re-check it"
        )

        grouped = _get(DATA_PATH, {"dimensionAtObservation": "TIME_PERIOD"}).json()
        assert "series" in grouped["data"]["dataSets"][0]

    def test_availability_rejects_trailing_segment_omission(self) -> None:
        # D-50. Trailing path segments are omissible per the standard, and this
        # service honours that on /data and /structure but not on /availability.
        assert _get("/data").status_code == 200
        assert _get("/structure").status_code == 200
        assert _get("/availability").status_code == 501
