"""Tests for py_xcore.client."""

import pytest
from pysdmx.api.qb import ApiVersion, DataFormat
from pysdmx.errors import Invalid
from pysdmx.model import Codelist, Dataflow, DataStructureDefinition

from py_xcore.client import SdmxClient
from py_xcore.errors import ServiceInternalError, ServiceNotFoundError
from tests.fixtures.fxtr_client import BASE_URL, FakeService, example_bytes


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


class TestGetData:
    def test_get_data_returns_a_typed_dataset(self, sdmx_client, fake_service) -> None:
        dataset = sdmx_client.get_data("TN1", "MILLED_RICE")
        assert dataset.data.shape == (97, 6)
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert "SOURCE" in dataset.data.columns  # varies per row, so kept (D-53)
        assert dataset.attributes == {}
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
        with pytest.raises(Invalid, match="offset is not supported"):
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


class TestGetAvailability:
    def test_get_availability_returns_the_decoded_result(
        self, sdmx_client, fake_service
    ) -> None:
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.observation_count == 97
        assert len(result.values["REF_AREA"]) == 26
        assert (
            fake_service.urls[-1]
            == f"{BASE_URL}/availability/dataflow/TN1/MILLED_RICE/1.0"
        )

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

    def test_get_availability_returns_the_empty_result(
        self, sdmx_client, fake_service
    ) -> None:
        fake_service.availability_body = example_bytes("availability-empty.json")
        result = sdmx_client.get_availability("TN1", "MILLED_RICE", "1.0")
        assert result.observation_count == 0
        assert result.time_range is None
