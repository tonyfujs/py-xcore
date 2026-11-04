"""Tests for scripts/run_api_probes.py — safety, verdicts and parsing.

Offline: nothing here starts curl or touches the network.
"""

from __future__ import annotations

from typing import Any

import pytest

from run_api_probes import _parse_headers, is_bounded, probe_verdict
from tests.fixtures.fxtr_probes import request_result

BASE = "https://idpms-qa.worldbank.org/disseminate/sdmx"


class TestIsBounded:
    @pytest.mark.parametrize(
        "path",
        [
            "/data",
            "/data/dataflow",
            "/data/dataflow/*/*",
            "/data/dataflow/WB.DEC",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/*.*",
            "/data/dataflow/TN1,WB.DEC/MILLED_RICE,DF_WDI_POPULATION/1.0",
        ],
    )
    def test_is_bounded_refuses_an_unbounded_population_query(self, path: str) -> None:
        assert not is_bounded(BASE + path)

    @pytest.mark.parametrize(
        "path",
        [
            "/data?limit=1",
            "/data/dataflow/*/*?c[REF_AREA]=ABW",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0?lastNObservations=1",
            "/data/dataflow/TN1/MILLED_RICE/1.0",
            "/data/dataflow/WB.DEC/DF_WDI_LABOR/1.0",
            "/structure/*/*/*/*",
        ],
    )
    def test_is_bounded_allows_a_bounded_or_small_query(self, path: str) -> None:
        assert is_bounded(BASE + path)


class TestParseHeaders:
    def test_parse_headers_reads_status_and_lowercases_names(self) -> None:
        status, headers = _parse_headers("HTTP/1.1 404 Not Found\r\nX-A: 1\r\n\r\n")
        assert (status, headers) == (404, {"x-a": "1"})

    def test_parse_headers_uses_the_last_block(self) -> None:
        raw = "HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nB: 2\r\n\r\n"
        assert _parse_headers(raw) == (200, {"b": "2"})

    def test_parse_headers_without_a_status_line(self) -> None:
        assert _parse_headers("") == (None, {})


class TestProbeVerdict:
    @pytest.mark.parametrize(
        ("results", "invariants", "verdict"),
        [
            ([request_result()], [], "reproduced"),
            ([request_result(observed_ok=False)], [], "changed"),
            ([request_result(standard_ok=True)], [], "not reproduced"),
            ([request_result(basis="none", standard_ok=None)], [], "not assessed"),
            ([request_result(basis="none", standard_ok=None)], [False], "reproduced"),
            (
                [request_result(status=None, error="curl: (52) Empty reply")],
                [],
                "error",
            ),
        ],
    )
    def test_probe_verdict_classifies(
        self, results: list[dict[str, Any]], invariants: list[bool], verdict: str
    ) -> None:
        assert probe_verdict(results, invariants) == verdict

    def test_probe_verdict_ignores_a_passing_control(self) -> None:
        results = [
            request_result(name="control — fine", standard_ok=True),
            request_result(standard_ok=True),
        ]
        assert probe_verdict(results, []) == "not reproduced"
