"""The phase 0 supercore latency probe rendered on Posit Connect."""

import json
import math
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import httpx
import pytest

from _latency import (
    DEFAULT_BASE_URL,
    DEFAULT_DATA_QUERY,
    MAX_FAN_OUT,
    ProbeConfig,
    ProbeReport,
    Sample,
    count_dataflows,
    fetch,
    percentile,
    render_config_error,
    render_markdown,
    run_probe,
    summarise,
    time_round,
)

DATAFLOW_LIST = json.dumps({"data": {"dataflows": [{"id": "A"}, {"id": "B"}]}})
SMALL = ProbeConfig(repeats=2, fan_out=3, rounds=2)


def healthy(request: httpx.Request) -> httpx.Response:
    """A supercore that answers every request."""
    if "structure/dataflow/*/*/*" in request.url.raw_path.decode():
        return httpx.Response(200, content=DATAFLOW_LIST.encode())
    return httpx.Response(200, content=b"STRUCTURE,STRUCTURE_ID\n")


def unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("Name or service not known", request=request)


def forbidden(request: httpx.Request) -> httpx.Response:
    """A supercore that is reachable but refuses every request."""
    return httpx.Response(403, content=b"Forbidden")


def client_for(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


class TestProbeConfigFromEnv:
    def test_from_env_uses_defaults_when_unset(self) -> None:
        assert ProbeConfig.from_env({}) == ProbeConfig()

    def test_from_env_treats_blank_as_unset(self) -> None:
        assert ProbeConfig.from_env({"PROBE_REPEATS": "  "}).repeats == 20

    def test_from_env_strips_trailing_slash(self) -> None:
        config = ProbeConfig.from_env({"XCORE_BASE_URL": "https://example.org/sdmx/"})
        assert config.base_url == "https://example.org/sdmx"

    def test_from_env_parses_numbers(self) -> None:
        config = ProbeConfig.from_env(
            {"PROBE_FAN_OUT": "4", "PROBE_ROUNDS": "3", "PROBE_TIMEOUT": "2.5"}
        )
        assert (config.fan_out, config.rounds, config.timeout) == (4, 3, 2.5)

    def test_from_env_rejects_non_integer(self) -> None:
        with pytest.raises(ValueError, match="PROBE_REPEATS must be an integer"):
            ProbeConfig.from_env({"PROBE_REPEATS": "ten"})

    def test_from_env_rejects_non_number_timeout(self) -> None:
        with pytest.raises(ValueError, match="PROBE_TIMEOUT must be a number"):
            ProbeConfig.from_env({"PROBE_TIMEOUT": "soon"})

    def test_from_env_rejects_infinite_timeout(self) -> None:
        # float("inf") parses, and httpx would take it as no timeout at all.
        with pytest.raises(ValueError, match="positive and finite"):
            ProbeConfig.from_env({"PROBE_TIMEOUT": "inf"})


class TestProbeConfigValidation:
    @pytest.mark.parametrize(
        ("build", "message"),
        [
            (lambda: ProbeConfig(base_url="example.org/sdmx"), "start with https://"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0"), "agency/id/version/key"),
            (lambda: ProbeConfig(data_query="TN1//1.0/A"), "agency/id/version/key"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0/%2A"), "no percent-encoding"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0/A?limit=5"), "no query"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0/#"), "must not contain '#'"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0/A B"), "whitespace"),
            (lambda: ProbeConfig(data_query="TN1/M/1.0/A\x00"), "control"),
            (lambda: ProbeConfig(repeats=0), "PROBE_REPEATS must be between 1"),
            (
                lambda: ProbeConfig(fan_out=MAX_FAN_OUT + 1),
                "PROBE_FAN_OUT must be between 1",
            ),
            (lambda: ProbeConfig(rounds=-1), "PROBE_ROUNDS must be between 1"),
            (lambda: ProbeConfig(timeout=0.0), "PROBE_TIMEOUT must be positive"),
            (lambda: ProbeConfig(timeout=math.inf), "PROBE_TIMEOUT must be positive"),
            (lambda: ProbeConfig(timeout=math.nan), "PROBE_TIMEOUT must be positive"),
        ],
    )
    def test_config_rejects_invalid_values(
        self, build: Callable[[], ProbeConfig], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            build()


class TestTimedQueries:
    def test_timed_queries_cover_list_dsd_and_data(self) -> None:
        urls = [url for _, url, _ in ProbeConfig().timed_queries()]
        assert urls == [
            f"{DEFAULT_BASE_URL}/structure/dataflow/*/*/*",
            f"{DEFAULT_BASE_URL}/structure/dataflow/TN1/MILLED_RICE/1.0"
            "?references=descendants",
            f"{DEFAULT_BASE_URL}/data/dataflow/{DEFAULT_DATA_QUERY}",
        ]

    def test_data_key_travels_raw(self) -> None:
        paths: list[bytes] = []

        def record(request: httpx.Request) -> httpx.Response:
            paths.append(request.url.raw_path)
            return healthy(request)

        run_probe(SMALL, transport=httpx.MockTransport(record))
        assert b"/data/dataflow/TN1/MILLED_RICE/1.0/*.*.*" in paths[-1]


class TestFetch:
    def test_fetch_returns_status_and_body(self) -> None:
        with client_for(httpx.MockTransport(healthy)) as client:
            sample, body = fetch(client, f"{DEFAULT_BASE_URL}/data/x", "text/csv")
        assert (sample.ok, sample.status, body) == (
            True,
            200,
            b"STRUCTURE,STRUCTURE_ID\n",
        )

    def test_fetch_counts_error_status_as_failure(self) -> None:
        transport = httpx.MockTransport(lambda request: httpx.Response(404))
        with client_for(transport) as client:
            sample, _ = fetch(client, f"{DEFAULT_BASE_URL}/x", "text/csv")
        assert (sample.status, sample.error) == (404, "HTTP 404")

    def test_fetch_counts_empty_body_as_failure(self) -> None:
        transport = httpx.MockTransport(lambda request: httpx.Response(200))
        with client_for(transport) as client:
            sample, _ = fetch(client, f"{DEFAULT_BASE_URL}/x", "text/csv")
        assert sample.error == "empty body (D-35)"

    def test_fetch_records_network_error_without_raising(self) -> None:
        with client_for(httpx.MockTransport(unreachable)) as client:
            sample, body = fetch(client, f"{DEFAULT_BASE_URL}/x", "text/csv")
        assert (sample.error, body) == (
            "ConnectError: Name or service not known",
            b"",
        )


class TestCountDataflows:
    def test_count_dataflows_reads_structure_message(self) -> None:
        assert count_dataflows(DATAFLOW_LIST.encode()) == 2

    @pytest.mark.parametrize(
        "body", [b"not json", b"[]", b'{"data": []}', b'{"data": {"dataflows": 3}}']
    )
    def test_count_dataflows_returns_none_for_other_shapes(self, body: bytes) -> None:
        assert count_dataflows(body) is None


class TestPercentile:
    @pytest.mark.parametrize(
        ("values", "fraction", "expected"),
        [
            ([1.0], 0.95, 1.0),
            ([1.0, 2.0, 3.0, 4.0], 0.5, 2.0),
            ([float(n) for n in range(1, 21)], 0.95, 19.0),
            ([1.0, 2.0], 1.0, 2.0),
        ],
    )
    def test_percentile_is_nearest_rank(
        self, values: list[float], fraction: float, expected: float
    ) -> None:
        assert percentile(values, fraction) == expected

    def test_percentile_rejects_empty_values(self) -> None:
        with pytest.raises(ValueError, match="at least one value"):
            percentile([], 0.5)

    @pytest.mark.parametrize("fraction", [0.0, 1.5])
    def test_percentile_rejects_fraction_out_of_range(self, fraction: float) -> None:
        with pytest.raises(ValueError, match="fraction must be in"):
            percentile([1.0], fraction)


class TestSummarise:
    def test_summarise_times_successes_only(self) -> None:
        samples = [Sample(0.3), Sample(0.1), Sample(9.0, 500, "HTTP 500")]
        summary = summarise("x", samples)
        assert (summary.minimum, summary.maximum, summary.errors) == (0.1, 0.3, 1)

    def test_summarise_keeps_first_error(self) -> None:
        samples = [Sample(1.0, error="first"), Sample(1.0, error="second")]
        assert summarise("x", samples).first_error == "first"

    def test_summarise_without_successes_has_no_timings(self) -> None:
        summary = summarise("x", [Sample(1.0, error="boom")])
        assert (summary.p50, summary.p95) == (None, None)


class TestTimeRound:
    def test_time_round_fails_when_any_request_fails(self) -> None:
        calls: list[int] = []

        def one_bad(request: httpx.Request) -> httpx.Response:
            calls.append(1)
            return httpx.Response(503 if len(calls) == 1 else 200, content=b"x")

        with (
            client_for(httpx.MockTransport(one_bad)) as client,
            ThreadPoolExecutor(max_workers=3) as pool,
        ):
            sample = time_round(client, pool, f"{DEFAULT_BASE_URL}/x", "text/csv", 3)
        assert sample.error == "1 of 3 failed, first: HTTP 503"


class TestRunProbe:
    def test_run_probe_sends_expected_number_of_requests(self) -> None:
        calls: list[int] = []

        def count(request: httpx.Request) -> httpx.Response:
            calls.append(1)
            return healthy(request)

        run_probe(SMALL, transport=httpx.MockTransport(count))
        # connectivity + 3 queries x (warm-up + repeats) + rounds x fan-out
        assert len(calls) == 1 + 3 * (1 + 2) + 2 * 3

    def test_run_probe_summarises_every_query(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(healthy))
        assert [s.samples for s in report.sequential] == [2, 2, 2]

    def test_run_probe_counts_dataflows(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(healthy))
        assert report.dataflows == 2

    def test_run_probe_times_each_round(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(healthy))
        assert report.fan_out is not None
        assert (report.fan_out.samples, report.fan_out.errors) == (2, 0)

    def test_run_probe_stops_when_unreachable(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(unreachable))
        assert (report.sequential, report.fan_out) == ((), None)

    def test_run_probe_stops_on_http_error(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(forbidden))
        assert (report.sequential, report.fan_out) == ((), None)


class TestRenderMarkdown:
    def test_render_reports_reachable_supercore(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(healthy))
        assert "**Reached supercore**: HTTP 200" in render_markdown(report)

    def test_render_reports_dataflow_count(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(healthy))
        assert "listing 2 dataflows" in render_markdown(report)

    def test_render_reports_unreachable_supercore(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(unreachable))
        assert "**supercore could not be reached**" in render_markdown(report)

    def test_render_reports_http_error_as_reachable(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(forbidden))
        text = render_markdown(report)
        assert "**supercore answered, but not successfully**: HTTP 403" in text

    def test_render_does_not_call_http_error_unreachable(self) -> None:
        report = run_probe(SMALL, transport=httpx.MockTransport(forbidden))
        assert "could not be reached" not in render_markdown(report)

    def test_render_reads_parallelism_ratio(self) -> None:
        report = ProbeReport(
            config=SMALL,
            started_at=datetime(2026, 11, 9, tzinfo=UTC),
            connectivity=Sample(0.5, 200),
            dataflows=None,
            sequential=(summarise("data", [Sample(0.2)]),),
            fan_out=summarise("rounds", [Sample(0.6)]),
        )
        assert "takes **3.0x** one request" in render_markdown(report)

    def test_render_lists_first_error(self) -> None:
        report = ProbeReport(
            config=SMALL,
            started_at=datetime(2026, 11, 9, tzinfo=UTC),
            connectivity=Sample(0.5, 200),
            dataflows=None,
            sequential=(summarise("data", [Sample(0.2, 500, "HTTP 500")]),),
            fan_out=summarise("rounds", [Sample(0.6, error="HTTP 500")]),
        )
        assert "- data: first error was `HTTP 500`" in render_markdown(report)

    def test_render_config_error_says_nothing_was_sent(self) -> None:
        text = render_config_error(ValueError("PROBE_REPEATS must be an integer"))
        assert "Nothing was sent to supercore. PROBE_REPEATS" in text
