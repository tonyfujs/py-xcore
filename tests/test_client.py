"""Tests for py_xcore.client."""

import json
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import pytest
from pysdmx.api.qb import ApiVersion, DataFormat
from pysdmx.errors import Invalid, Unauthorized
from pysdmx.model import (
    AvailabilityConstraint,
    Codelist,
    Dataflow,
    DataStructureDefinition,
)

from py_xcore.client import SdmxClient, XcoreClient
from py_xcore.errors import (
    PyXcoreError,
    QueryError,
    ServiceConflictError,
    ServiceForbiddenError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServicePartialSuccessError,
    ServiceUnauthorizedError,
    UnknownCodeError,
)
from py_xcore.submission import SubmissionReceipt
from tests.fixtures.fxtr_client import (
    BASE_URL,
    FAKE_API_KEY,
    FakeService,
    availability_constraint,
    availability_message,
    descendants_message,
    example_bytes,
)
from tests.fixtures.fxtr_structures import (
    DRAFT,
    SANDBOX,
    workflow_codelist,
    workflow_structures,
)


class TestSdmxClientInit:
    def test_rejects_sdmx_json_data_formats(self) -> None:
        with pytest.raises(ValueError, match="cannot be read by pysdmx"):
            SdmxClient(BASE_URL, data_format=DataFormat.SDMX_JSON_2_0_0)

    def test_defaults_to_the_sdmx_3_0_baseline(self) -> None:
        with SdmxClient(BASE_URL) as client:
            assert client.api_version is ApiVersion.V2_0_0
            assert client.data_format is DataFormat.SDMX_CSV_2_0_0
            assert client.validate is False


class TestClose:
    def test_close_leaves_an_injected_client_open(
        self, fake_service: FakeService
    ) -> None:
        http_client = fake_service.client()
        SdmxClient(BASE_URL, http_client=http_client).close()
        assert not http_client.is_closed
        http_client.close()

    def test_close_leaves_a_client_on_an_injected_http_client_usable(
        self, fake_service: FakeService
    ) -> None:
        http_client = fake_service.client()
        client = SdmxClient(BASE_URL, http_client=http_client)
        client.close()
        assert len(client.get_dataflows()) == 1
        http_client.close()

    def test_close_stops_a_client_that_created_its_own_pool(self) -> None:
        client = SdmxClient(BASE_URL)
        client.close()
        with pytest.raises(RuntimeError, match="has been closed"):
            client.get_dataflows()


class TestGetDataflows:
    def test_get_dataflows_lists_every_agency_by_default(
        self, sdmx_client, fake_service
    ) -> None:
        dataflows = sdmx_client.get_dataflows()
        assert [flow.id for flow in dataflows] == ["MILLED_RICE"]
        assert fake_service.urls == [f"{BASE_URL}/structure/dataflow"]

    def test_get_dataflows_for_one_agency(self, sdmx_client, fake_service) -> None:
        sdmx_client.get_dataflows("TN1")
        assert fake_service.urls == [f"{BASE_URL}/structure/dataflow/TN1"]

    def test_get_dataflows_rejects_a_path_breaking_agency(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="cannot appear in a URL path segment"):
            sdmx_client.get_dataflows("TN1#x")


class TestGetDataflow:
    def test_get_dataflow_returns_the_artefact(self, sdmx_client, fake_service) -> None:
        dataflow = sdmx_client.get_dataflow("TN1", "MILLED_RICE", "1.0")
        assert isinstance(dataflow, Dataflow)
        assert dataflow.name == "Milled rice"
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE/1.0"
        ]

    def test_get_dataflow_rejects_wildcards(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.get_dataflow("*", "MILLED_RICE")

    def test_missing_artefact_is_a_not_found_error(self, sdmx_client) -> None:
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            sdmx_client.get_dataflow("TN1", "NOPE", "1.0")

    def test_empty_result_is_a_not_found_error(self, sdmx_client, fake_service) -> None:
        """A 200 whose message holds artefacts, but no dataflow, is a miss."""
        fake_service.structure_body = example_bytes("structure-datastructure.json")
        with pytest.raises(ServiceNotFoundError, match="no dataflow"):
            sdmx_client.get_dataflow("TN1", "MILLED_RICE", "1.0")


class TestGetDataStructure:
    def test_get_data_structure_returns_the_artefact(
        self, sdmx_client, fake_service
    ) -> None:
        dsd = sdmx_client.get_data_structure("TN1", "MILLED_RICE")
        assert isinstance(dsd, DataStructureDefinition)
        assert fake_service.urls == [
            f"{BASE_URL}/structure/datastructure/TN1/MILLED_RICE"
        ]


class TestGetCodelist:
    def test_get_codelist_returns_the_artefact(self, sdmx_client) -> None:
        codelist = sdmx_client.get_codelist("TN1", "CL_PROVINCES", "1.0")
        assert isinstance(codelist, Codelist)
        assert len(codelist.items) == 26


class TestGetStructures:
    def test_get_structures_passes_vocabulary_through(
        self, sdmx_client, fake_service
    ) -> None:
        message = sdmx_client.get_structures(
            "dataflow", "TN1", references="children", detail="allstubs"
        )
        assert len(message.get_dataflows()) == 1
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1?detail=allstubs&references=children"
        ]


class TestGetSchema:
    def test_get_schema_resolves_the_dataflow(self, sdmx_client, fake_service) -> None:
        schema = sdmx_client.get_schema("TN1", "MILLED_RICE")
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE?references=descendants"
        ]

    def test_get_schema_is_cached_per_client(self, sdmx_client, fake_service) -> None:
        first = sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        second = sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert first is second
        assert len(fake_service.requests) == 1

    def test_get_schema_caches_under_the_resolved_version(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE")
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert len(fake_service.requests) == 1

    def test_get_schema_caches_under_the_requested_version(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE")
        sdmx_client.get_schema("TN1", "MILLED_RICE")
        assert len(fake_service.requests) == 1

    def test_get_schema_does_not_filter_structure_arrays(
        self, sdmx_client, fake_service
    ) -> None:
        """The generic client passes the message to pysdmx untouched (P-04)."""
        fake_service.structure_body = example_bytes("structure-references-all.json")
        with pytest.raises(ServiceInternalError, match="could not be read") as info:
            sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert isinstance(info.value.__cause__, Invalid)
        assert info.value.url.endswith("?references=descendants")

    def test_get_schema_rejects_wildcards(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.get_schema("TN1", "*")

    def test_get_schema_wraps_a_non_json_body(self, xcore_client, fake_service) -> None:
        fake_service.structure_body = b"<html>proxy sign-in</html>"
        with pytest.raises(ServiceInternalError, match="Unusable response") as info:
            xcore_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert info.value.url.endswith("?references=descendants")


class TestGetData:
    def test_get_data_returns_a_typed_dataset(self, sdmx_client, fake_service) -> None:
        dataset = sdmx_client.get_data("TN1", "MILLED_RICE")
        assert dataset.data.shape == (97, 6)
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert "SOURCE" in dataset.data.columns  # varies per row, so kept (D-53)
        assert dataset.attributes == {"SOURCE": None}
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_get_data_resolves_the_schema_first_then_requests_csv(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data("TN1", "MILLED_RICE")
        assert fake_service.urls == [
            f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE?references=descendants",
            f"{BASE_URL}/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions",
        ]
        data_request = fake_service.requests[1]
        assert (
            data_request.headers["accept"]
            == "application/vnd.sdmx.data+csv;version=2.0.0"
        )

    def test_get_data_reuses_the_cached_schema(self, sdmx_client, fake_service) -> None:
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="ASIKHM005.TONES.A")
        paths = [request.url.path for request in fake_service.requests]
        assert paths.count("/sdmx/structure/dataflow/TN1/MILLED_RICE/1.0") == 1
        assert paths[-1] == "/sdmx/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES.A"

    def test_get_data_asks_for_english_whatever_the_http_client_prefers(
        self, fake_service
    ) -> None:
        http_client = httpx.Client(
            transport=httpx.MockTransport(fake_service),
            headers={"Accept-Language": "fr-FR,fr;q=0.9"},
        )
        with SdmxClient(BASE_URL, http_client=http_client) as client:
            client.get_data("TN1", "MILLED_RICE")
        http_client.close()
        structure_request, data_request = fake_service.requests
        # Only the data request is pinned (P-20): structures are JSON.
        assert data_request.headers["accept-language"] == "en"
        assert structure_request.headers["accept-language"] == "fr-FR,fr;q=0.9"

    def test_get_data_sends_as_of_with_its_offset_encoded(
        self, xcore_client, fake_service
    ) -> None:
        xcore_client.get_data(
            "TN1", "MILLED_RICE", "1.0", as_of=datetime(2026, 11, 1, tzinfo=UTC)
        )
        assert fake_service.requests[-1].url.query.endswith(
            b"asOf=2026-11-01T00:00:00%2B00:00"
        )

    def test_get_data_as_of_needs_api_version_2_2(self, sdmx_client) -> None:
        with pytest.raises(QueryError, match="as_of is not supported"):
            sdmx_client.get_data(
                "TN1", "MILLED_RICE", "1.0", as_of=datetime(2026, 11, 1, tzinfo=UTC)
            )

    def test_get_data_sends_a_union_of_whole_keys(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data(
            "TN1", "MILLED_RICE", "1.0", key="ASIKHM005.TONES.A,ASIKHM016.TONES.A"
        )
        assert fake_service.requests[-1].url.raw_path.startswith(
            b"/sdmx/data/dataflow/TN1/MILLED_RICE/1.0"
            b"/ASIKHM005.TONES.A,ASIKHM016.TONES.A"
        )

    def test_get_data_encodes_filters_in_the_query(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data(
            "TN1",
            "MILLED_RICE",
            "1.0",
            filters={"REF_AREA": ["ASIKHM001", "ASIKHM002"]},
            start_period="2015",
            end_period="2016",
        )
        assert fake_service.requests[-1].url.raw_path == (
            b"/sdmx/data/dataflow/TN1/MILLED_RICE/1.0?c%5BREF_AREA%5D=ASIKHM001,ASIKHM002"
            b"&c%5BTIME_PERIOD%5D=ge:2015%2Ble:2016&dimensionAtObservation=AllDimensions"
        )

    def test_get_data_returns_an_empty_typed_dataset(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.data_body = fake_service.data_body.split(b"\n", 1)[0] + b"\n"
        dataset = sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        assert dataset.data.shape == (0, 5)
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"

    def test_get_data_offset_needs_api_version_2_2(self, sdmx_client) -> None:
        with pytest.raises(QueryError, match="offset is not supported"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", limit=5, offset=5)

    def test_get_data_rejects_unknown_filter_components(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", filters={"NOPE": "X"})

    def test_get_data_wraps_an_unreadable_body(self, sdmx_client, fake_service) -> None:
        fake_service.data_body = example_bytes("data-flat.json")
        with pytest.raises(ServiceInternalError, match="Unusable response") as info:
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        assert info.value.url.endswith("dimensionAtObservation=AllDimensions")

    def test_get_data_propagates_not_found(self, sdmx_client) -> None:
        with pytest.raises(ServiceNotFoundError):
            sdmx_client.get_data("TN1", "NOPE", "1.0")

    def test_get_data_rejects_a_filter_value_that_would_change_the_query(
        self, sdmx_client
    ) -> None:
        with pytest.raises(ValueError, match="would change the request"):
            sdmx_client.get_data(
                "TN1", "MILLED_RICE", "1.0", filters={"REF_AREA": "A&limit=1"}
            )

    def test_get_data_encodes_a_hash_without_truncating_the_query(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_data(
            "TN1", "MILLED_RICE", "1.0", filters={"SOURCE": "survey#1"}
        )
        assert fake_service.requests[-1].url.raw_path == (
            b"/sdmx/data/dataflow/TN1/MILLED_RICE/1.0"
            b"?c%5BSOURCE%5D=survey%231&dimensionAtObservation=AllDimensions"
        )


def structure_with_area(code: str) -> bytes:
    """The captured structure message, with one more code in the area list."""
    message = json.loads(descendants_message())
    for codelist in message["data"]["codelists"]:
        if codelist["id"] == "CL_PROVINCES":
            codelist["codes"].append({"id": code, "name": code, "names": {"en": code}})
    return json.dumps(message).encode()


#: One refused ``get_data`` call per check, with a fragment of its message.
REFUSED_QUERIES = [
    ({"key": "A.B.C.D"}, "has 4 parts but the dataflow has 3"),
    ({"key": "XXX.TONES.A"}, "REF_AREA: 'XXX' is not a code"),
    ({"filters": {"FREQ": "M"}}, "FREQ: 'M' is not a code"),
    ({"filters": {"NOPE": "X"}}, "unknown component id"),
    ({"filters": {"REF_AREA": "A&limit=1"}}, "would change the request"),
    ({"limit": 0}, "limit must be >= 1"),
    ({"limit": 5, "offset": -1}, "offset must be >= 0"),
    ({"first_n_observations": 0}, "must be >= 1"),
    ({"updated_after": datetime(2026, 11, 1)}, "timezone"),
    ({"as_of": datetime(2026, 11, 1, tzinfo=UTC)}, "as_of is not supported"),
    ({"limit": 5, "offset": 5}, "offset is not supported"),
]


class TestExpectedFailures:
    """Every failure ``get_data`` is expected to end in is a ``PyXcoreError``."""

    @pytest.mark.parametrize(("arguments", "message"), REFUSED_QUERIES)
    def test_get_data_refuses_a_bad_query_with_a_query_error(
        self, sdmx_client, arguments, message
    ) -> None:
        with pytest.raises(QueryError, match=message):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", **arguments)

    @pytest.mark.parametrize(("arguments", "message"), REFUSED_QUERIES)
    def test_get_data_sends_nothing_for_a_refused_query(
        self, sdmx_client, fake_service, arguments, message
    ) -> None:
        with pytest.raises(QueryError, match=message):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", **arguments)
        assert not [url for url in fake_service.urls if "/data/" in url]

    def test_get_data_refuses_a_wildcard_dataflow_with_a_query_error(
        self, sdmx_client
    ) -> None:
        with pytest.raises(QueryError, match="must name one artefact"):
            sdmx_client.get_data("*", "MILLED_RICE")

    @pytest.mark.parametrize(
        ("arguments", "message"),
        [
            ({"attributes": "none"}, "attributes must be 'all' or 'dsd'"),
            ({"measures": "none"}, "measures must be 'all'"),
            ({"offset": 5}, "offset without limit"),
            ({"filters": {"TIME_PERIOD": "2020"}}, "operator on TIME_PERIOD"),
        ],
    )
    def test_xcore_get_data_refuses_what_the_service_mishandles(
        self, xcore_client, arguments, message
    ) -> None:
        with pytest.raises(QueryError, match=message):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", **arguments)

    def test_xcore_refuses_a_version_token_with_a_query_error(
        self, xcore_client
    ) -> None:
        with pytest.raises(QueryError, match=r"version '\+' is not resolvable"):
            xcore_client.get_data("TN1", "MILLED_RICE", "+")

    def test_xcore_refuses_updated_after_on_availability_with_a_query_error(
        self, xcore_client
    ) -> None:
        with pytest.raises(QueryError, match="ignores updatedAfter"):
            xcore_client.get_availability(
                "TN1",
                "MILLED_RICE",
                "1.0",
                updated_after=datetime(2026, 1, 1, tzinfo=UTC),
            )

    @pytest.mark.parametrize(
        "body",
        [
            b"STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA\ndataflow,X,I,KH\ndataflow,X,I,KH,a,b\n",
            b"\x00\xff not a message",
            b"<html><title>blocked</title></html>",
        ],
    )
    def test_get_data_raises_a_service_error_for_a_body_it_cannot_read(
        self, sdmx_client, fake_service, body
    ) -> None:
        fake_service.data_body = body
        with pytest.raises(ServiceInternalError, match="Unusable response"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")

    def test_get_data_reports_the_absolute_url_of_an_unreadable_answer(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.data_body = b"\x00\xff not a message"
        with pytest.raises(ServiceInternalError, match="Unusable response") as info:
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0")
        assert info.value.url == (
            f"{BASE_URL}/data/dataflow/TN1/MILLED_RICE/1.0"
            "?dimensionAtObservation=AllDimensions"
        )

    def test_get_dataflow_reports_the_absolute_url_of_an_empty_answer(
        self, sdmx_client, fake_service
    ) -> None:
        message = json.loads(descendants_message())
        message["data"]["dataflows"] = []
        fake_service.structure_body = json.dumps(message).encode()
        with pytest.raises(ServiceNotFoundError, match="returned no dataflow") as info:
            sdmx_client.get_dataflow("TN1", "MILLED_RICE", "1.0")
        assert info.value.url == f"{BASE_URL}/structure/dataflow/TN1/MILLED_RICE/1.0"

    def test_a_failed_request_is_a_py_xcore_error(self, sdmx_client) -> None:
        with pytest.raises(PyXcoreError, match="404"):
            sdmx_client.get_data("TN1", "NOPE", "1.0")


class TestUnknownCodes:
    """A code that does not exist is refused; a valid query with no data is not."""

    def test_get_data_names_the_dimension_and_the_code(self, sdmx_client) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA: 'XXX'") as info:
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="XXX.TONES.A")
        assert (info.value.component, info.value.codes) == ("REF_AREA", ("XXX",))

    def test_get_data_returns_an_empty_frame_for_a_valid_query_with_no_data(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.data_body = fake_service.data_body.split(b"\n", 1)[0] + b"\n"
        dataset = sdmx_client.get_data(
            "TN1", "MILLED_RICE", "1.0", key="ASIKHM005.TONES.A", start_period="1900"
        )
        assert dataset.data.empty

    def test_xcore_client_refuses_an_unknown_code(self, xcore_client) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA: 'XXX'"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", key="XXX.TONES.A")

    def test_get_availability_refuses_an_unknown_code(
        self, sdmx_client, fake_service
    ) -> None:
        with pytest.raises(UnknownCodeError, match="FREQ: 'M'"):
            sdmx_client.get_availability(
                "TN1", "MILLED_RICE", "1.0", filters={"FREQ": "M"}
            )
        assert not [url for url in fake_service.urls if "/availability/" in url]

    def test_an_unknown_code_does_not_reread_a_schema_just_read(
        self, sdmx_client, fake_service
    ) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="XXX.TONES.A")
        assert len(fake_service.urls) == 1

    def test_an_unknown_code_rereads_a_cached_schema_once(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        with pytest.raises(UnknownCodeError, match="REF_AREA"):
            sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="XXX.TONES.A")
        assert len([url for url in fake_service.urls if "/structure/" in url]) == 2

    def test_a_code_added_since_the_schema_was_cached_is_accepted(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        fake_service.structure_body = structure_with_area("ASIKHM999")
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="ASIKHM999.TONES.A")
        assert "/data/" in fake_service.urls[-1]

    def test_the_reread_schema_replaces_the_cached_one(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        fake_service.structure_body = structure_with_area("ASIKHM999")
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="ASIKHM999.TONES.A")
        sdmx_client.get_data("TN1", "MILLED_RICE", "1.0", key="ASIKHM999.TONES.A")
        assert len([url for url in fake_service.urls if "/structure/" in url]) == 2


class TestGetAvailability:
    def test_get_availability_returns_the_decoded_result(
        self, sdmx_client, fake_service
    ) -> None:
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert isinstance(result, AvailabilityConstraint)
        assert result.obs_count == 97
        assert (
            fake_service.urls[-1]
            == f"{BASE_URL}/availability/dataflow/TN1/MILLED_RICE/1.0"
        )

    def test_get_availability_lists_the_values_per_component(self, sdmx_client) -> None:
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        values = {kv.id: len(kv.values) for kv in result.cube_region.key_values}
        assert values == {
            "TIME_PERIOD": 0,
            "REF_AREA": 26,
            "UNIT_MEASURE": 1,
            "FREQ": 1,
        }

    def test_get_availability_sends_filters_mode_and_component(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_availability(
            "TN1",
            "MILLED_RICE",
            "1.0",
            filters={"FREQ": "A"},
            component_id="REF_AREA",
            mode="available",
        )
        assert fake_service.requests[-1].url.raw_path == (
            b"/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0/*/REF_AREA?c%5BFREQ%5D=A&mode=available"
        )

    def test_get_availability_returns_the_empty_result_as_served(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.availability_body = example_bytes("availability-empty.json")
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.obs_count == 0
        assert len(result.cube_region.key_values) == 4

    def test_get_availability_wraps_an_empty_body(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.availability_body = b""
        with pytest.raises(ServiceInternalError, match="Empty availability response"):
            sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")

    def test_get_availability_wraps_an_unreadable_body(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.availability_body = b"Internal Server Error"
        with pytest.raises(ServiceInternalError, match="Unusable response"):
            sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")

    def test_get_availability_rejects_an_unknown_component(self, sdmx_client) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            sdmx_client.get_availability(
                "TN1", "MILLED_RICE", "1.0", component_id="NOSUCH"
            )


WF_CODELIST_PATH = f"/structure/codelist/{SANDBOX}/WF_CODELIST/{DRAFT}"


class TestSubmitStructures:
    def test_submit_structures_posts_one_message(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.submit_structures(workflow_structures())
        (request,) = fake_service.writes
        assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/structure")

    def test_submit_structures_sends_every_artefact(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.submit_structures(workflow_structures())
        data = json.loads(fake_service.writes[0].content)["data"]
        assert sorted(data) == [
            "codelists",
            "conceptSchemes",
            "dataStructures",
            "dataflows",
        ]

    def test_submit_structures_labels_the_body_with_its_sdmx_media_type(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.submit_structures([workflow_codelist()])
        assert fake_service.writes[0].headers["content-type"] == (
            "application/vnd.sdmx.structure+json;version=2.0.0"
        )

    def test_submit_structures_sends_no_credential_on_a_generic_client(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.submit_structures([workflow_codelist()])
        assert "x-api-key" not in fake_service.writes[0].headers

    def test_submit_structures_returns_a_receipt(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_body = b'{"message":"stored"}'
        receipt = sdmx_client.submit_structures([workflow_codelist()])
        assert receipt == SubmissionReceipt(
            status_code=201, url=f"{BASE_URL}/structure", server_message="stored"
        )

    def test_submit_structures_receipt_has_no_message_for_an_empty_body(
        self, sdmx_client
    ) -> None:
        receipt = sdmx_client.submit_structures([workflow_codelist()])
        assert receipt.server_message is None

    def test_submit_structures_raises_on_partial_success(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 207
        with pytest.raises(ServicePartialSuccessError, match="only some"):
            sdmx_client.submit_structures(workflow_structures())

    def test_submit_structures_raises_on_a_conflict(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 409
        fake_service.write_body = b'{"message":"versioning rules"}'
        with pytest.raises(ServiceConflictError, match="versioning rules"):
            sdmx_client.submit_structures([workflow_codelist()])

    def test_submit_structures_sends_nothing_for_an_empty_list(
        self, sdmx_client, fake_service
    ) -> None:
        with pytest.raises(ValueError, match="at least one artefact"):
            sdmx_client.submit_structures([])
        assert fake_service.requests == []

    def test_submit_structures_forgets_cached_schemas(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        sdmx_client.submit_structures([workflow_codelist()])
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert [request.method for request in fake_service.requests] == [
            "GET",
            "POST",
            "GET",
        ]

    def test_submit_structures_forgets_cached_schemas_when_it_fails(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        fake_service.write_status = 500
        with pytest.raises(ServiceInternalError):
            sdmx_client.submit_structures([workflow_codelist()])
        sdmx_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert len(fake_service.requests) == 3


class TestReplaceStructure:
    def test_replace_structure_puts_the_artefact_on_its_own_path(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 200
        sdmx_client.replace_structure(workflow_codelist())
        (request,) = fake_service.writes
        assert (request.method, str(request.url)) == (
            "PUT",
            f"{BASE_URL}{WF_CODELIST_PATH}",
        )

    def test_replace_structure_sends_the_artefact(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.replace_structure(workflow_codelist())
        codelists = json.loads(fake_service.writes[0].content)["data"]["codelists"]
        assert [codelist["id"] for codelist in codelists] == ["WF_CODELIST"]

    def test_replace_structure_addresses_a_dsd_as_a_datastructure(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.replace_structure(workflow_structures()[0])
        assert fake_service.writes[0].url.path == (
            f"/sdmx/structure/datastructure/{SANDBOX}/DSD_WF/{DRAFT}"
        )

    def test_replace_structure_returns_a_receipt(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 200
        receipt = sdmx_client.replace_structure(workflow_codelist())
        assert (receipt.status_code, receipt.url) == (
            200,
            f"{BASE_URL}{WF_CODELIST_PATH}",
        )

    def test_replace_structure_sends_nothing_for_a_version_operator(
        self, sdmx_client, fake_service
    ) -> None:
        codelist = Codelist(id="CL_X", agency=SANDBOX, version="~", name="X")
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.replace_structure(codelist)
        assert fake_service.requests == []

    def test_replace_structure_surfaces_a_gateway_block_as_forbidden(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 403
        fake_service.write_content_type = "text/html"
        fake_service.write_body = (
            b"<!DOCTYPE html><html><head><title>Request Blocked by WAF</title>"
            b"</head><body>Client IP: 203.0.113.7</body></html>"
        )
        with pytest.raises(
            ServiceForbiddenError, match="Request Blocked by WAF"
        ) as info:
            sdmx_client.replace_structure(workflow_codelist())
        assert "203.0.113.7" not in str(info.value)


class TestDeleteStructure:
    def test_delete_structure_deletes_one_artefact(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.write_status = 200
        sdmx_client.delete_structure("codelist", SANDBOX, "WF_CODELIST", DRAFT)
        (request,) = fake_service.writes
        assert (request.method, str(request.url), request.content) == (
            "DELETE",
            f"{BASE_URL}{WF_CODELIST_PATH}",
            b"",
        )

    def test_delete_structure_sends_no_content_type(
        self, sdmx_client, fake_service
    ) -> None:
        sdmx_client.delete_structure("codelist", SANDBOX, "WF_CODELIST", DRAFT)
        assert "content-type" not in fake_service.writes[0].headers

    @pytest.mark.parametrize(
        ("agency", "resource_id", "version"),
        [("*", "WF_CODELIST", DRAFT), (SANDBOX, "*", DRAFT), (SANDBOX, "CL", "~")],
    )
    def test_delete_structure_sends_nothing_for_a_wildcard(
        self, sdmx_client, fake_service, agency, resource_id, version
    ) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            sdmx_client.delete_structure("codelist", agency, resource_id, version)
        assert fake_service.requests == []

    def test_delete_structure_raises_not_found(self, sdmx_client, fake_service) -> None:
        fake_service.write_status = 404
        fake_service.write_body = b'{"message":"Not Found"}'
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            sdmx_client.delete_structure("codelist", SANDBOX, "WF_CODELIST", DRAFT)


class TestXcoreClientInit:
    def test_defaults_to_api_version_2_2_2(self) -> None:
        with XcoreClient(BASE_URL) as client:
            assert client.api_version is ApiVersion.V2_2_2
            assert isinstance(client, SdmxClient)

    @pytest.mark.parametrize(
        "api_key",
        ["", f" {FAKE_API_KEY}", f"{FAKE_API_KEY}\n", f"{FAKE_API_KEY}\t", "clé-1"],
    )
    def test_rejects_a_malformed_api_key_without_echoing_it(self, api_key: str) -> None:
        with pytest.raises(ValueError, match="printable ASCII") as info:
            XcoreClient(BASE_URL, api_key=api_key)
        assert not api_key or api_key not in str(info.value)

    def test_rejects_an_api_key_over_plain_http(self) -> None:
        with pytest.raises(ValueError, match="only over https"):
            XcoreClient("http://xcore.test/sdmx", api_key=FAKE_API_KEY)

    @pytest.mark.parametrize(
        "base_url",
        ["http://localhost:8080/sdmx", "http://127.0.0.1/sdmx", "http://[::1]/sdmx"],
    )
    def test_accepts_an_api_key_over_http_to_this_machine(self, base_url: str) -> None:
        with XcoreClient(base_url, api_key=FAKE_API_KEY) as client:
            assert isinstance(client, XcoreClient)

    def test_keeps_the_api_key_out_of_its_representation(self) -> None:
        with XcoreClient(BASE_URL, api_key=FAKE_API_KEY) as client:
            shown = f"{client!r} {vars(client)!r}"
        assert FAKE_API_KEY not in shown


class TestXcoreWrites:
    def test_a_write_carries_the_api_key(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.submit_structures([workflow_codelist()])
        assert fake_service.writes[0].headers["x-api-key"] == FAKE_API_KEY

    def test_a_read_carries_no_api_key(self, keyed_xcore_client, fake_service) -> None:
        keyed_xcore_client.get_dataflows("TN1")
        assert "x-api-key" not in fake_service.requests[0].headers

    def test_a_read_after_a_write_carries_no_api_key(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.submit_structures([workflow_codelist()])
        keyed_xcore_client.get_codelist(SANDBOX, "CL_PROVINCES")
        assert "x-api-key" not in fake_service.requests[-1].headers

    def test_a_delete_carries_the_api_key(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.delete_structure("codelist", SANDBOX, "WF_CODELIST", DRAFT)
        assert fake_service.writes[0].headers["x-api-key"] == FAKE_API_KEY

    def test_a_submission_is_labelled_application_json(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.submit_structures([workflow_codelist()])
        assert fake_service.writes[0].headers["content-type"] == "application/json"

    def test_a_submission_carries_localised_names(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.replace_structure(workflow_codelist())
        codelist = json.loads(fake_service.writes[0].content)["data"]["codelists"][0]
        assert codelist["names"] == {
            "en": "py-xcore workflow: the codelist workflow 4 updates"
        }

    def test_a_replacement_is_submitted_by_post(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.replace_structure(workflow_codelist())
        (request,) = fake_service.writes
        assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/structure")

    def test_a_replacement_first_reads_the_artefact_anonymously(
        self, keyed_xcore_client, fake_service
    ) -> None:
        keyed_xcore_client.replace_structure(workflow_codelist())
        read = fake_service.requests[0]
        assert (read.method, str(read.url), "x-api-key" in read.headers) == (
            "GET",
            f"{BASE_URL}{WF_CODELIST_PATH}",
            False,
        )

    def test_a_replacement_of_an_absent_artefact_sends_no_write(
        self, keyed_xcore_client, fake_service
    ) -> None:
        absent = Codelist(id="CL_X", agency="NOPE", version=DRAFT, name="X")
        with pytest.raises(ServiceNotFoundError, match="nothing to replace"):
            keyed_xcore_client.replace_structure(absent)
        assert fake_service.writes == []

    def test_a_partial_item_scheme_is_refused(
        self, keyed_xcore_client, fake_service
    ) -> None:
        partial = Codelist(
            id="WF_CODELIST", agency=SANDBOX, version=DRAFT, name="X", is_partial=True
        )
        with pytest.raises(ValueError, match="partial"):
            keyed_xcore_client.submit_structures([partial])
        assert fake_service.requests == []

    def test_a_refused_artefact_is_not_a_query_error(self, keyed_xcore_client) -> None:
        """A write refused for what it holds stays a plain ``ValueError``."""
        partial = Codelist(
            id="WF_CODELIST", agency=SANDBOX, version=DRAFT, name="X", is_partial=True
        )
        with pytest.raises(ValueError, match="partial") as info:
            keyed_xcore_client.submit_structures([partial])
        assert not isinstance(info.value, PyXcoreError)

    @pytest.mark.parametrize(
        "write",
        [
            lambda client: client.submit_structures([workflow_codelist()]),
            lambda client: client.replace_structure(workflow_codelist()),
            lambda client: client.delete_structure(
                "codelist", SANDBOX, "WF_CODELIST", DRAFT
            ),
        ],
        ids=["submit", "replace", "delete"],
    )
    def test_a_client_without_a_key_sends_no_write(
        self, xcore_client, fake_service, write: Callable[[XcoreClient], object]
    ) -> None:
        with pytest.raises(Unauthorized, match="no API key"):
            write(xcore_client)
        assert fake_service.requests == []

    def test_a_refused_key_raises_unauthorized_without_echoing_it(
        self, keyed_xcore_client, fake_service
    ) -> None:
        fake_service.required_key = "another-key"
        with pytest.raises(ServiceUnauthorizedError, match="Unauthorized") as info:
            keyed_xcore_client.submit_structures([workflow_codelist()])
        assert FAKE_API_KEY not in str(info.value)


class TestXcorePrepareStructureMessage:
    @pytest.mark.parametrize("agency", ["*", "TN1"])
    def test_get_dataflows_keeps_named_and_unnamed_entries(
        self, xcore_client, fake_service, caplog, agency
    ) -> None:
        message = json.loads(example_bytes("structure-dataflow.json"))
        flows = message["data"]["dataflows"]
        flows.append(
            {
                key: value
                for key, value in flows[0].items()
                if key not in {"name", "names"}
            }
        )
        flows[1]["id"] = "UNNAMED"
        fake_service.structure_body = json.dumps(message).encode()

        result = xcore_client.get_dataflows(agency)

        assert [(flow.id, flow.name) for flow in result] == [
            ("MILLED_RICE", "Milled rice"),
            ("UNNAMED", "UNNAMED"),
        ]
        assert "TN1:UNNAMED(1.0)" in caplog.text

    def test_get_dataflows_still_rejects_a_missing_id(
        self, xcore_client, fake_service
    ) -> None:
        message = json.loads(example_bytes("structure-dataflow.json"))
        flow = message["data"]["dataflows"][0]
        for key in ("name", "names", "id"):
            del flow[key]
        fake_service.structure_body = json.dumps(message).encode()

        with pytest.raises(ServiceInternalError):
            xcore_client.get_dataflows()

    def test_filters_structure_arrays_pysdmx_cannot_decode(
        self, xcore_client, fake_service
    ) -> None:
        fake_service.structure_body = example_bytes("structure-references-all.json")
        schema = xcore_client.get_schema("TN1", "MILLED_RICE", "1.0")
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_get_structures_drops_the_unconsumed_arrays(
        self, xcore_client, fake_service
    ) -> None:
        fake_service.structure_body = example_bytes("structure-references-all.json")
        message = xcore_client.get_structures(
            "dataflow", "TN1", "MILLED_RICE", "1.0", references="all"
        )
        assert len(message.get_codelists()) == 3
        assert message.get_metadata_structures() == []


class TestXcoreCheckVersion:
    @pytest.mark.parametrize("version", ["+", "all"])
    def test_rejects_unresolvable_version_tokens(self, xcore_client, version) -> None:
        with pytest.raises(ValueError, match="use None for the latest version"):
            xcore_client.get_schema("TN1", "MILLED_RICE", version)

    @pytest.mark.parametrize("version", [None, "1.0", "*", "~"])
    def test_accepts_the_tokens_the_service_resolves(
        self, xcore_client, version
    ) -> None:
        xcore_client._check_version(version)


class TestXcoreCheckDataArguments:
    def test_accepts_limit_and_offset_together(
        self, xcore_client, fake_service
    ) -> None:
        xcore_client.get_data("TN1", "MILLED_RICE", "1.0", limit=3, offset=3)
        assert fake_service.urls[-1].endswith(
            "dimensionAtObservation=AllDimensions&offset=3&limit=3"
        )

    def test_rejects_offset_without_limit(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="offset without limit"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", offset=3)

    @pytest.mark.parametrize("attributes", ["none", "obs", "series", "TYPO"])
    def test_rejects_attribute_values_that_strip_data(
        self, xcore_client, attributes
    ) -> None:
        with pytest.raises(ValueError, match="attributes must be 'all' or 'dsd'"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", attributes=attributes)

    def test_rejects_measure_values_that_strip_data(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="measures must be 'all'"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", measures="none")

    def test_rejects_time_period_in_filters(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="start_period/end_period"):
            xcore_client.get_data(
                "TN1", "MILLED_RICE", "1.0", filters={"TIME_PERIOD": "2016"}
            )

    def test_generic_rules_still_apply(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="4 parts but the dataflow has 3"):
            xcore_client.get_data("TN1", "MILLED_RICE", "1.0", key="A.B.C.D")


class TestXcoreGetAvailability:
    def test_get_availability_reports_an_empty_result_without_key_values(
        self, xcore_client, fake_service
    ) -> None:
        fake_service.availability_body = example_bytes("availability-empty.json")
        result = xcore_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert (result.obs_count, result.cube_region.key_values) == (0, ())

    def test_get_availability_reads_is_included_when_include_is_absent(
        self, xcore_client, fake_service
    ) -> None:
        cube_region = {
            "isIncluded": False,
            "keyValues": [{"id": "FREQ", "values": ["A"]}],
        }
        fake_service.availability_body = availability_message(
            availability_constraint(cubeRegions=[cube_region])
        )
        result = xcore_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.cube_region.is_included is False

    def test_get_availability_keeps_a_populated_result(self, xcore_client) -> None:
        result = xcore_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert (result.obs_count, len(result.cube_region.key_values)) == (97, 4)


class TestXcoreCheckAvailabilityArguments:
    def test_rejects_updated_after_on_availability(self, xcore_client) -> None:
        with pytest.raises(ValueError, match="ignores updatedAfter on /availability"):
            xcore_client.get_availability(
                "TN1",
                "MILLED_RICE",
                "1.0",
                updated_after=datetime(2020, 1, 1, tzinfo=UTC),
            )
