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
