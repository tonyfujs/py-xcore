"""Live tests against the xcore QA service and one conforming public service.

Marked ``integration``: CI's default lane skips them; ``make contract`` runs them.
Every assertion here was verified by hand during the design (see the spec).
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from py_xcore import SdmxClient, XcoreClient
from py_xcore._transport import Transport
from py_xcore.errors import ServiceBadRequestError, ServiceNotFoundError
from tests.fixtures.fxtr_openapi import (
    QA_AGENCY,
    QA_BASE_URL,
    QA_DATAFLOW,
    QA_TOTAL_OBSERVATIONS,
    QA_VERSION,
)

pytestmark = pytest.mark.integration

BIS_BASE_URL = "https://stats.bis.org/api/v2"


@pytest.fixture(scope="module")
def xcore() -> Iterator[XcoreClient]:
    with XcoreClient(QA_BASE_URL) as client:
        yield client


@pytest.fixture(scope="module")
def bis() -> Iterator[SdmxClient]:
    with SdmxClient(BIS_BASE_URL) as client:
        yield client


class TestXcore:
    def test_lists_the_dataflow(self, xcore: XcoreClient) -> None:
        assert [flow.id for flow in xcore.get_dataflows(QA_AGENCY)] == [QA_DATAFLOW]

    def test_schema_has_six_components(self, xcore: XcoreClient) -> None:
        schema = xcore.get_schema(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert len(schema.components) == 6

    def test_unfiltered_data(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert len(dataset.data) == QA_TOTAL_OBSERVATIONS

    def test_filter_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, filters={"REF_AREA": "ASIKHM001"}
        )
        assert len(dataset.data) == 3

    def test_start_period_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, start_period="2016"
        )
        assert len(dataset.data) == 46

    def test_first_n_observations_is_per_series(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, first_n_observations=1
        )
        assert len(dataset.data) == 26

    def test_paging_moves_the_window(self, xcore: XcoreClient) -> None:
        first = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3)
        second = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3, offset=3)
        assert len(first.data) == len(second.data) == 3
        assert not first.data.equals(second.data)

    def test_future_cutoff_gives_an_empty_typed_frame(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY,
            QA_DATAFLOW,
            QA_VERSION,
            updated_after=datetime(2100, 1, 1, tzinfo=UTC),
        )
        assert len(dataset.data) == 0
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"

    def test_availability_counts_every_observation(self, xcore: XcoreClient) -> None:
        result = xcore.get_availability(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert result.observation_count == QA_TOTAL_OBSERVATIONS

    def test_unknown_dataflow_is_not_found(self, xcore: XcoreClient) -> None:
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            xcore.get_data(QA_AGENCY, "NOPE", QA_VERSION)

    def test_malformed_error_body_is_preserved(self) -> None:
        transport = Transport(QA_BASE_URL)
        try:
            with pytest.raises(ServiceBadRequestError, match="HTTP 406") as info:
                transport.get(
                    f"/data/dataflow/{QA_AGENCY}/{QA_DATAFLOW}/{QA_VERSION}"
                    "?dimensionAtObservation=NOPE"
                )
        finally:
            transport.close()
        assert info.value.status_code == 406
        assert "Unknown dimension at observation" in (info.value.server_message or "")


class TestConformingService:
    """The generic client against BIS, a public SDMX-REST 2.x service.

    BIS emits the time dimension under a non-normative ``timeDimensions`` key,
    which pysdmx does not read, so its schema has no ``TIME_PERIOD`` component;
    the twelve components are four dimensions, one measure and seven attributes.
    """

    def test_schema_from_a_public_service(self, bis: SdmxClient) -> None:
        schema = bis.get_schema("BIS", "WS_EER", "1.0")
        assert len(schema.components) == 12

    def test_data_from_a_public_service(self, bis: SdmxClient) -> None:
        dataset = bis.get_data(
            "BIS", "WS_EER", "1.0", key="D.N.B.AT", last_n_observations=2
        )
        # Two observations plus one attribute-only row that pysdmx keeps (P-12).
        # BIS types OBS_VALUE as a string, so the blank measure is "" not null;
        # the empty TIME_PERIOD is the portable marker of such a row.
        assert len(dataset.data) == 3
        assert dataset.data["TIME_PERIOD"].ne("").sum() == 2
        assert dataset.short_urn == "Dataflow=BIS:WS_EER(1.0)"
