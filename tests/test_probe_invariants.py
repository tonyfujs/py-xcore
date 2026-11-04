"""Tests for scripts/_probe_invariants.py — the decoder and the comparisons.

Offline: the "service" is a dict of canned responses keyed by request name.
"""

from __future__ import annotations

from typing import Any

import pytest

from _probe_invariants import (
    KINDS,
    _selected,
    check_csv_json_parity,
    check_equal,
    check_filter_subset,
    check_multi_flow,
    decode_csv,
    decode_json,
    dimension_ids,
)
from _probe_manifest import Response
from tests.fixtures.fxtr_probes import bare_response


def _fetcher(responses: dict[str, Response]) -> Any:
    def fetch(request: dict[str, Any]) -> Response:
        return responses[str(request["name"])]

    return fetch


class TestDecode:
    def test_decode_json_reads_every_flat_observation(
        self, flat_response: Response
    ) -> None:
        assert len(decode_json(flat_response.json())[0]) == 97

    def test_decode_json_reads_every_series_observation(
        self, series_response: Response
    ) -> None:
        assert len(decode_json(series_response.json())[0]) == 97

    def test_decode_json_resolves_codes_and_inline_attributes(
        self, flat_response: Response
    ) -> None:
        decoded = decode_json(flat_response.json())[0]
        key = (
            ("FREQ", "A"),
            ("REF_AREA", "ASIKHM005"),
            ("TIME_PERIOD", "2014"),
            ("UNIT_MEASURE", "TONES"),
        )
        assert dict(decoded[key]) == {
            "OBS_VALUE": 198984.0,
            "SOURCE": "MAFF_Agricultural Statistics_2014",
        }

    def test_decode_json_rejects_a_non_data_message(self) -> None:
        with pytest.raises(ValueError, match="not an SDMX-JSON data message"):
            decode_json({"data": {}})

    def test_decode_csv_matches_the_json_rendering(
        self, flat_response: Response, csv_response: Response
    ) -> None:
        dims = dimension_ids(flat_response.json())
        assert (
            decode_csv(csv_response.csv_rows(), dims)
            == decode_json(flat_response.json())[0]
        )

    def test_dimension_ids_lists_time_last(self, flat_response: Response) -> None:
        assert dimension_ids(flat_response.json()) == [
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
            "TIME_PERIOD",
        ]


class TestChecks:
    def test_check_equal_holds_for_two_packagings(
        self, flat_response: Response, series_response: Response
    ) -> None:
        spec = {"requests": [{"name": "flat"}, {"name": "series"}]}
        fetch = _fetcher({"flat": flat_response, "series": series_response})
        assert check_equal(spec, fetch).holds

    def test_check_equal_reports_missing_observations(
        self, flat_response: Response
    ) -> None:
        empty = bare_response(200, b'{"data": {"dataSets": [], "structures": []}}')
        spec = {"requests": [{"name": "flat"}, {"name": "empty"}]}
        outcome = check_equal(spec, _fetcher({"flat": flat_response, "empty": empty}))
        assert "Only in flat: 97" in outcome.detail

    def test_check_csv_json_parity_holds_for_the_captures(
        self, flat_response: Response, csv_response: Response
    ) -> None:
        spec = {"requests": [{"name": "json"}, {"name": "csv"}]}
        fetch = _fetcher({"json": flat_response, "csv": csv_response})
        assert check_csv_json_parity(spec, fetch).holds

    @pytest.mark.parametrize(
        ("op", "values"),
        [("eq", ["ASIKHM001"]), ("ne", ["ASIKHM001"]), ("sw", ["ASIKHM00"])],
    )
    def test_check_filter_subset_detects_a_filter_that_was_ignored(
        self, flat_response: Response, op: str, values: list[str]
    ) -> None:
        # The "filtered" response is the unfiltered one, as D-13 would return.
        spec = {
            "requests": [
                {"name": "unfiltered"},
                {
                    "name": "filtered",
                    "component": "REF_AREA",
                    "op": op,
                    "values": values,
                },
            ]
        }
        fetch = _fetcher({"unfiltered": flat_response, "filtered": flat_response})
        assert not check_filter_subset(spec, fetch).holds

    @pytest.mark.parametrize(
        ("value", "op", "operand", "selected"),
        [
            (94.0, "gt", "1000000", False),  # "94.0" > "1000000" as text
            (5541424.0, "gt", "1000000", True),
            ("ASIKHM001", "lt", "ASIKHM002", True),
            ("ASIKHM001", "sw", "ASIKHM00", True),
            (None, "ne", "x", False),  # an absent value is never selected
        ],
    )
    def test_selected_compares_numbers_as_numbers_and_codes_as_text(
        self, value: Any, op: str, operand: str, selected: bool
    ) -> None:
        content = (("OBS_VALUE", value),) if value is not None else ()
        request = {"component": "OBS_VALUE", "op": op, "values": [operand]}
        assert _selected((), content, request) is selected

    def test_check_multi_flow_detects_a_truncated_data_set(self) -> None:
        combined = bare_response(
            200,
            b'{"data": {"dataSets": [{"observations": {"0": [1]}, "links": '
            b'[{"rel": "dataflow", "urn": "urn:x=A:B(1.0)"}]}]}}',
        )
        alone = bare_response(
            200,
            b'{"data": {"dataSets": [{"observations": {"0": [1], "1": [2]}}]}}',
        )
        spec = {
            "requests": [
                {"name": "combined"},
                {"name": "alone", "dataflow": "A:B(1.0)"},
            ]
        }
        outcome = check_multi_flow(
            spec, _fetcher({"combined": combined, "alone": alone})
        )
        assert outcome.evidence == ["A:B(1.0): 1 in the combined query, 2 alone"]

    def test_every_manifest_kind_is_implemented(self) -> None:
        assert set(KINDS) >= {
            "paging",
            "index_stability",
            "csv_json_parity",
            "equal",
            "filter_subset",
            "availability_count",
            "attributes_superset",
            "last_n",
            "multi_flow",
            "etag",
        }
