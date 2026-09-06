"""Tests for py_xcore.availability."""

import json

import pytest
from pysdmx.errors import Invalid

from py_xcore.availability import Availability, parse_availability
from tests.fixtures.fxtr_client import example_bytes


def constraint_message(**overrides: object) -> bytes:
    """A minimal availability message; ``overrides`` replace constraint keys."""
    constraint: dict[str, object] = {
        "id": "C",
        "agencyID": "SDMX",
        "version": "1.0",
        "annotations": [{"id": "obs_count", "title": "3", "type": "sdmx_metrics"}],
        "constraintAttachment": {
            "dataflows": [
                "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:F(1.0)"
            ]
        },
        "cubeRegions": [
            {
                "include": True,
                "keyValues": [
                    {"id": "REF_AREA", "values": ["A", "B"]},
                    {
                        "id": "TIME_PERIOD",
                        "timeRange": {
                            "startPeriod": {"period": "2014", "isInclusive": True},
                            "endPeriod": {"period": "2017", "isInclusive": True},
                        },
                    },
                ],
            }
        ],
    }
    constraint.update(overrides)
    return json.dumps({"meta": {}, "data": {"dataConstraints": [constraint]}}).encode()


class TestParseAvailability:
    def test_parse_availability_reads_the_captured_exact_result(self) -> None:
        result = parse_availability(example_bytes("availability-exact.json"))
        assert result.observation_count == 97
        assert result.dataflow_urn == (
            "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:MILLED_RICE(1.0)"
        )
        assert set(result.values) == {"REF_AREA", "UNIT_MEASURE", "FREQ"}
        assert len(result.values["REF_AREA"]) == 26
        assert result.values["FREQ"] == ["A"]
        assert result.time_range == (
            "2014-01-01T00:00:00.000",
            "2017-12-31T23:59:59.999",
        )

    def test_parse_availability_reads_the_captured_empty_result(self) -> None:
        result = parse_availability(example_bytes("availability-empty.json"))
        assert result.observation_count == 0
        assert result.time_range is None
        assert all(values == [] for values in result.values.values())

    def test_parse_availability_reads_the_metadata_alias(self) -> None:
        alias = parse_availability(example_bytes("metadata-alias.json"))
        exact = parse_availability(example_bytes("availability-exact.json"))
        assert alias.values == exact.values

    def test_parse_availability_accepts_object_values(self) -> None:
        body = constraint_message(
            cubeRegions=[{"keyValues": [{"id": "FREQ", "values": [{"value": "A"}]}]}]
        )
        assert parse_availability(body).values == {"FREQ": ["A"]}

    def test_parse_availability_reads_a_time_range(self) -> None:
        assert parse_availability(constraint_message()).time_range == ("2014", "2017")

    @pytest.mark.parametrize("flag", ["include", "isIncluded"])
    def test_parse_availability_skips_excluded_regions(self, flag) -> None:
        region = {flag: False, "keyValues": [{"id": "FREQ", "values": ["A"]}]}
        result = parse_availability(constraint_message(cubeRegions=[region]))
        assert result.values == {}

    def test_parse_availability_treats_a_null_include_as_included(self) -> None:
        body = constraint_message(
            cubeRegions=[
                {"include": None, "keyValues": [{"id": "FREQ", "values": ["A"]}]}
            ]
        )
        assert parse_availability(body).values == {"FREQ": ["A"]}

    def test_parse_availability_unions_values_across_included_regions(self) -> None:
        body = constraint_message(
            cubeRegions=[
                {"keyValues": [{"id": "REF_AREA", "values": ["A", "B"]}]},
                {"keyValues": [{"id": "REF_AREA", "values": ["B", "C"]}]},
            ]
        )
        assert parse_availability(body).values == {"REF_AREA": ["A", "B", "C"]}

    def test_parse_availability_ignores_values_from_an_excluded_region(self) -> None:
        body = constraint_message(
            cubeRegions=[
                {"keyValues": [{"id": "REF_AREA", "values": ["A"]}]},
                {"include": False, "keyValues": [{"id": "REF_AREA", "values": ["Z"]}]},
            ]
        )
        assert parse_availability(body).values == {"REF_AREA": ["A"]}

    def test_parse_availability_keeps_the_first_time_range(self) -> None:
        def region(start: str, end: str) -> dict[str, object]:
            return {
                "keyValues": [
                    {
                        "id": "TIME_PERIOD",
                        "timeRange": {
                            "startPeriod": {"period": start, "isInclusive": True},
                            "endPeriod": {"period": end, "isInclusive": True},
                        },
                    }
                ]
            }

        body = constraint_message(
            cubeRegions=[region("2014", "2015"), region("2016", "2017")]
        )
        assert parse_availability(body).time_range == ("2014", "2015")

    def test_parse_availability_without_obs_count(self) -> None:
        result = parse_availability(constraint_message(annotations=[]))
        assert result.observation_count is None
        assert result.time_range == ("2014", "2017")

    def test_parse_availability_of_an_empty_body(self) -> None:
        assert parse_availability(b"") == Availability(
            dataflow_urn=None, observation_count=0
        )

    def test_parse_availability_rejects_non_json(self) -> None:
        with pytest.raises(Invalid, match="not JSON"):
            parse_availability(b"STRUCTURE,STRUCTURE_ID\n")

    def test_parse_availability_rejects_a_message_without_constraints(self) -> None:
        with pytest.raises(Invalid, match="dataConstraints"):
            parse_availability(b'{"data": {"dataflows": []}}')
