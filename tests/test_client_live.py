"""Live tests against the xcore QA service and one conforming public service.

Marked ``integration``: CI's default lane skips them; ``make contract`` runs them.
Every assertion here was verified by hand against the live services while
docs/superpowers/plans/2026-09-04-sdmx-read-client.md was written. A failure
here means either a service changed or the client regressed, so check the
service before adjusting a number.
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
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

#: A QA dataflow with seven non-time dimensions and about three million
#: observations: never query it without a key and an observation count.
QA_POPULATION = ("WB.DEC", "DF_WDI_POPULATION", "1.0")

#: A QA dataflow whose measure has decimals (about 11 800 observations).
QA_LABOR = ("WB.DEC", "DF_WDI_LABOR", "1.0")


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
        # REF_AREA, UNIT_MEASURE, FREQ, TIME_PERIOD, OBS_VALUE, SOURCE.
        assert len(schema.components) == 6

    def test_unfiltered_data(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION)
        assert len(dataset.data) == QA_TOTAL_OBSERVATIONS

    def test_filter_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, filters={"REF_AREA": "ASIKHM001"}
        )
        # DEVIATIONS.md D-13: c[REF_AREA]=ASIKHM001 narrows 97 to 3.
        assert len(dataset.data) == 3

    def test_start_period_narrows(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, start_period="2016"
        )
        # DEVIATIONS.md D-13: c[TIME_PERIOD]=ge:2016 returns 46 of the 97.
        assert len(dataset.data) == 46

    def test_first_n_observations_is_per_series(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, first_n_observations=1
        )
        # Counted per series, so 1 observation from each of the 26 series.
        assert len(dataset.data) == 26

    def test_paging_moves_the_window(self, xcore: XcoreClient) -> None:
        key = ["REF_AREA", "UNIT_MEASURE", "FREQ", "TIME_PERIOD"]
        first = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3)
        second = xcore.get_data(QA_AGENCY, QA_DATAFLOW, QA_VERSION, limit=3, offset=3)
        assert len(first.data) == len(second.data) == 3
        first_keys = {tuple(row) for row in first.data[key].astype(str).to_numpy()}
        second_keys = {tuple(row) for row in second.data[key].astype(str).to_numpy()}
        assert len(first_keys) == len(second_keys) == 3
        assert first_keys.isdisjoint(second_keys)

    def test_a_comma_key_is_a_union_of_whole_keys(self, xcore: XcoreClient) -> None:
        def rows(key: str) -> int:
            dataset = xcore.get_data(*QA_POPULATION, key=key, last_n_observations=1)
            return len(dataset.data)

        # One series per row. An OR inside REF_AREA would return fewer rows
        # than the two keys do apart (verified 2026-11-27: 164 = 115 + 49).
        assert rows("ABW,AFG..F") == rows("ABW") + rows("AFG..F")

    def test_data_is_read_when_the_http_client_prefers_french(self) -> None:
        # Under a French Accept-Language QA writes SDMX-CSV with `;` fields
        # and `,` decimals (12,23906434), which pysdmx cannot read (P-20).
        with (
            httpx.Client(headers={"Accept-Language": "fr-FR,fr;q=0.9"}) as french,
            XcoreClient(QA_BASE_URL, http_client=french) as client,
        ):
            dataset = client.get_data(*QA_LABOR, limit=4)
        # QA's LABOR structure types its measure as a string, so the values
        # arrive as text: float() refuses a decimal comma.
        values = [float(value) for value in dataset.data["OBS_VALUE"]]
        assert len(values) == 4

    def test_as_of_after_publication_returns_the_data(self, xcore: XcoreClient) -> None:
        dataset = xcore.get_data(
            QA_AGENCY, QA_DATAFLOW, QA_VERSION, as_of=datetime(2026, 11, 1, tzinfo=UTC)
        )
        assert len(dataset.data) == QA_TOTAL_OBSERVATIONS

    def test_as_of_before_publication_is_not_found(self, xcore: XcoreClient) -> None:
        # DEVIATIONS.md D-33: the data set was first published in 2020.
        with pytest.raises(ServiceNotFoundError, match="Not Found"):
            xcore.get_data(
                QA_AGENCY,
                QA_DATAFLOW,
                QA_VERSION,
                as_of=datetime(2019, 1, 1, tzinfo=UTC),
            )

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
        assert result.obs_count == QA_TOTAL_OBSERVATIONS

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
