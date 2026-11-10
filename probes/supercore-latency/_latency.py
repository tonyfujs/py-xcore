"""Phase 0 probe: can this server reach supercore, and how fast does it answer?

``index.qmd`` renders this on Posit Connect, so every request travels the network
path the indicator gateway will use. That is the point: a measurement taken from a
laptop says nothing about Connect's route to supercore.

Nothing here raises on a network failure. A probe that cannot reach supercore
must still publish a page that says so, and why.
"""

import json
import math
import statistics
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

#: The QA instance documented in docs/api/.
DEFAULT_BASE_URL: str = "https://idpms-qa.worldbank.org/disseminate/sdmx"
#: QA's only dataflow, all of it (97 observations). Override it on production:
#: the probe measures latency, not volume, so point it at a small key.
DEFAULT_DATA_QUERY: str = "TN1/MILLED_RICE/1.0/*.*.*"
DEFAULT_REPEATS: int = 20
#: Ten concurrent calls: the plan's example of a ten-indicator comparison.
DEFAULT_FAN_OUT: int = 10
DEFAULT_ROUNDS: int = 5
DEFAULT_TIMEOUT: float = 30.0

#: Upper bounds, so a mistyped variable cannot turn the probe into a load test.
MAX_REPEATS: int = 100
MAX_FAN_OUT: int = 20
MAX_ROUNDS: int = 20

#: The media types py_xcore requests, so the probe times the same responses.
STRUCTURE_ACCEPT: str = "application/vnd.sdmx.structure+json;version=2.0.0"
DATA_ACCEPT: str = "application/vnd.sdmx.data+csv;version=2.0.0"

#: Path of the structure query that lists every dataflow.
DATAFLOW_LIST_PATH: str = "structure/dataflow/*/*/*"


@dataclass(frozen=True)
class ProbeConfig:
    """What to probe, and how hard.

    Attributes:
        base_url: supercore's SDMX root, without a trailing slash.
        data_query: ``agency/id/version/key`` of the data request to time. The
            key travels raw, exactly as the gateway will send it.
        repeats: Sequential requests per query, after one discarded warm-up.
        fan_out: Concurrent data requests per round.
        rounds: Number of concurrent rounds.
        timeout: Seconds to wait for any single response.
    """

    base_url: str = DEFAULT_BASE_URL
    data_query: str = DEFAULT_DATA_QUERY
    repeats: int = DEFAULT_REPEATS
    fan_out: int = DEFAULT_FAN_OUT
    rounds: int = DEFAULT_ROUNDS
    timeout: float = DEFAULT_TIMEOUT

    def __post_init__(self) -> None:
        """Reject a configuration that would probe the wrong thing.

        Raises:
            ValueError: If any field is out of range or malformed.
        """
        if not self.base_url.startswith(("https://", "http://")):
            raise ValueError(
                f"XCORE_BASE_URL must start with https:// or http://, "
                f"got {self.base_url!r}"
            )
        _check_data_query(self.data_query)
        _check_range("PROBE_REPEATS", self.repeats, MAX_REPEATS)
        _check_range("PROBE_FAN_OUT", self.fan_out, MAX_FAN_OUT)
        _check_range("PROBE_ROUNDS", self.rounds, MAX_ROUNDS)
        # `not > 0` alone lets inf through, which httpx takes as no timeout.
        if not (math.isfinite(self.timeout) and self.timeout > 0):
            raise ValueError(
                f"PROBE_TIMEOUT must be positive and finite, got {self.timeout}"
            )

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "ProbeConfig":
        """Build a configuration from environment variables.

        Unset or blank variables keep their defaults. The variable names are the
        ones set on the Posit Connect content item.

        Args:
            env: Usually ``os.environ``.

        Returns:
            The validated configuration.

        Raises:
            ValueError: If a variable is not a number where one is expected, or
                the resulting configuration is invalid.
        """
        return cls(
            base_url=_text(env, "XCORE_BASE_URL", DEFAULT_BASE_URL).rstrip("/"),
            data_query=_text(env, "PROBE_DATA_QUERY", DEFAULT_DATA_QUERY),
            repeats=_integer(env, "PROBE_REPEATS", DEFAULT_REPEATS),
            fan_out=_integer(env, "PROBE_FAN_OUT", DEFAULT_FAN_OUT),
            rounds=_integer(env, "PROBE_ROUNDS", DEFAULT_ROUNDS),
            timeout=_real(env, "PROBE_TIMEOUT", DEFAULT_TIMEOUT),
        )

    def url(self, path: str) -> str:
        """Return the absolute URL of ``path`` under :attr:`base_url`."""
        return f"{self.base_url}/{path}"

    def timed_queries(self) -> tuple[tuple[str, str, str], ...]:
        """Return ``(label, url, accept)`` for each sequentially timed query."""
        agency, resource, version, _ = self.data_query.split("/")
        dataflow = f"{agency}/{resource}/{version}"
        return (
            (
                "Dataflow list (structure refresh)",
                self.url(DATAFLOW_LIST_PATH),
                STRUCTURE_ACCEPT,
            ),
            (
                f"`{dataflow}` with its DSD and codelists (structure refresh)",
                self.url(f"structure/dataflow/{dataflow}?references=descendants"),
                STRUCTURE_ACCEPT,
            ),
            (
                f"Data: `{self.data_query}`",
                self.url(f"data/dataflow/{self.data_query}"),
                DATA_ACCEPT,
            ),
        )


def _text(env: Mapping[str, str], name: str, default: str) -> str:
    value = env.get(name, "").strip()
    return value or default


def _integer(env: Mapping[str, str], name: str, default: int) -> int:
    value = env.get(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {value!r}") from None


def _real(env: Mapping[str, str], name: str, default: float) -> float:
    value = env.get(name, "").strip()
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {value!r}") from None


def _check_range(name: str, value: int, maximum: int) -> None:
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}, got {value}")


def _check_data_query(query: str) -> None:
    segments = query.split("/")
    if len(segments) != 4 or not all(segments):
        raise ValueError(
            "PROBE_DATA_QUERY must be agency/id/version/key, "
            f"e.g. {DEFAULT_DATA_QUERY!r}, got {query!r}"
        )
    if "%" in query or "?" in query:
        raise ValueError(
            "PROBE_DATA_QUERY must be raw, with no percent-encoding and no query "
            f"string; supercore matches encoded keys to nothing (D-04), got {query!r}"
        )
    if "#" in query or any(c.isspace() or not c.isprintable() for c in query):
        raise ValueError(
            "PROBE_DATA_QUERY must not contain '#', whitespace or control "
            f"characters; they cut or alter the request path, got {query!r}"
        )


@dataclass(frozen=True)
class Sample:
    """One timed request, or one timed round of concurrent requests.

    Attributes:
        seconds: Wall-clock time from sending to having the whole body.
        status: HTTP status, when a response arrived.
        error: Why the request counts as failed; ``None`` when it succeeded.
    """

    seconds: float
    status: int | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Whether the request succeeded."""
        return self.error is None


def fetch(client: httpx.Client, url: str, accept: str) -> tuple[Sample, bytes]:
    """Time one GET, reading the whole body.

    A non-2xx status and an empty body both count as failures: the second is
    supercore's sporadic empty response (D-35), which a gateway must retry.

    Args:
        client: The client to send through.
        url: Absolute URL.
        accept: ``Accept`` header value.

    Returns:
        The sample, and the body (empty when the request failed).
    """
    started = time.perf_counter()
    try:
        response = client.get(url, headers={"Accept": accept})
    except httpx.HTTPError as exc:
        detail = str(exc) or "no detail"
        error = f"{type(exc).__name__}: {detail}"
        return Sample(time.perf_counter() - started, error=error), b""
    elapsed = time.perf_counter() - started
    status = response.status_code
    if not response.is_success:
        return Sample(elapsed, status, f"HTTP {status}"), b""
    if not response.content:
        return Sample(elapsed, status, "empty body (D-35)"), b""
    return Sample(elapsed, status), response.content


def count_dataflows(body: bytes) -> int | None:
    """Return how many dataflows an SDMX-JSON structure message lists.

    Args:
        body: The response body of the dataflow list query.

    Returns:
        The count, or ``None`` when the body is not the expected shape. The
        count is informative only, so a surprise shape is not an error.
    """
    try:
        decoded: object = json.loads(body)
    except ValueError:
        return None
    data = decoded.get("data") if isinstance(decoded, dict) else None
    flows = data.get("dataflows") if isinstance(data, dict) else None
    return len(flows) if isinstance(flows, list) else None


def time_sequentially(
    client: httpx.Client, url: str, accept: str, repeats: int
) -> list[Sample]:
    """Time ``repeats`` requests one after another, after one warm-up.

    The warm-up is discarded so connection set-up does not count: the gateway
    keeps its connections open between requests.

    Args:
        client: The client to send through.
        url: Absolute URL.
        accept: ``Accept`` header value.
        repeats: Number of timed requests.

    Returns:
        One sample per timed request.
    """
    fetch(client, url, accept)
    return [fetch(client, url, accept)[0] for _ in range(repeats)]


def time_round(
    client: httpx.Client, pool: ThreadPoolExecutor, url: str, accept: str, width: int
) -> Sample:
    """Time ``width`` identical requests sent at once, as one gateway request would.

    Args:
        client: The client to send through; httpx clients are thread-safe.
        pool: Executor with at least ``width`` workers.
        url: Absolute URL.
        accept: ``Accept`` header value.
        width: Number of concurrent requests.

    Returns:
        One sample for the whole round, failed if any request in it failed.
    """
    started = time.perf_counter()
    futures = [pool.submit(fetch, client, url, accept) for _ in range(width)]
    samples = [future.result()[0] for future in futures]
    elapsed = time.perf_counter() - started
    failures = [sample.error for sample in samples if sample.error is not None]
    if failures:
        error = f"{len(failures)} of {width} failed, first: {failures[0]}"
        return Sample(elapsed, error=error)
    return Sample(elapsed)


@dataclass(frozen=True)
class Summary:
    """Distribution of one set of samples, in seconds.

    Attributes:
        label: What was timed.
        samples: Number of samples taken.
        errors: Number that failed.
        minimum: Fastest success, or ``None`` if none succeeded.
        p50: Median success.
        p95: 95th percentile success (nearest rank).
        maximum: Slowest success.
        first_error: The first failure's reason, if any.
    """

    label: str
    samples: int
    errors: int
    minimum: float | None
    p50: float | None
    p95: float | None
    maximum: float | None
    first_error: str | None


def percentile(sorted_values: Sequence[float], fraction: float) -> float:
    """Return the nearest-rank percentile of already sorted values.

    Args:
        sorted_values: At least one value, ascending.
        fraction: Between 0 (exclusive) and 1 (inclusive), e.g. ``0.95``.

    Returns:
        The smallest value with at least ``fraction`` of the values at or below it.

    Raises:
        ValueError: If ``sorted_values`` is empty or ``fraction`` out of range.
    """
    if not sorted_values:
        raise ValueError("percentile() needs at least one value")
    if not 0 < fraction <= 1:
        raise ValueError(f"fraction must be in (0, 1], got {fraction}")
    rank = math.ceil(fraction * len(sorted_values))
    return sorted_values[rank - 1]


def summarise(label: str, samples: Sequence[Sample]) -> Summary:
    """Summarise samples, counting failures separately from timings.

    Args:
        label: What was timed.
        samples: The samples.

    Returns:
        The summary; timing fields are ``None`` when nothing succeeded.
    """
    good = sorted(sample.seconds for sample in samples if sample.ok)
    errors = [sample.error for sample in samples if sample.error is not None]
    return Summary(
        label=label,
        samples=len(samples),
        errors=len(errors),
        minimum=good[0] if good else None,
        p50=statistics.median(good) if good else None,
        p95=percentile(good, 0.95) if good else None,
        maximum=good[-1] if good else None,
        first_error=errors[0] if errors else None,
    )


@dataclass(frozen=True)
class ProbeReport:
    """Everything the probe found.

    Attributes:
        config: What was probed.
        started_at: When the probe started, in UTC.
        connectivity: The first request, which includes connection set-up.
        dataflows: How many dataflows supercore listed, if that could be read.
        sequential: One summary per sequentially timed query; empty when the
            first request failed.
        fan_out: The concurrent rounds; ``None`` when the first request
            failed.
    """

    config: ProbeConfig
    started_at: datetime
    connectivity: Sample
    dataflows: int | None
    sequential: tuple[Summary, ...]
    fan_out: Summary | None


def run_probe(
    config: ProbeConfig, transport: httpx.BaseTransport | None = None
) -> ProbeReport:
    """Run every check in order, stopping early only if the first request fails.

    Args:
        config: What to probe.
        transport: Replaces the network, for tests.

    Returns:
        The report. Network failures are recorded in it, never raised.
    """
    started_at = datetime.now(UTC)
    limits = httpx.Limits(
        max_connections=config.fan_out, max_keepalive_connections=config.fan_out
    )
    with httpx.Client(
        timeout=config.timeout,
        limits=limits,
        transport=transport,
        follow_redirects=True,
        headers={"Accept-Encoding": "gzip"},
    ) as client:
        connectivity, body = fetch(
            client, config.url(DATAFLOW_LIST_PATH), STRUCTURE_ACCEPT
        )
        if not connectivity.ok:
            return ProbeReport(config, started_at, connectivity, None, (), None)
        sequential = tuple(
            summarise(label, time_sequentially(client, url, accept, config.repeats))
            for label, url, accept in config.timed_queries()
        )
        _, data_url, data_accept = config.timed_queries()[-1]
        with ThreadPoolExecutor(max_workers=config.fan_out) as pool:
            rounds = [
                time_round(client, pool, data_url, data_accept, config.fan_out)
                for _ in range(config.rounds)
            ]
    fan_out = summarise(f"{config.fan_out} concurrent data requests", rounds)
    return ProbeReport(
        config, started_at, connectivity, count_dataflows(body), sequential, fan_out
    )


def _seconds(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


def _table(summaries: Sequence[Summary]) -> list[str]:
    lines = [
        "| What | Samples | Errors | Min (s) | p50 (s) | p95 (s) | Max (s) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    lines += [
        f"| {s.label} | {s.samples} | {s.errors} | {_seconds(s.minimum)} | "
        f"{_seconds(s.p50)} | {_seconds(s.p95)} | {_seconds(s.maximum)} |"
        for s in summaries
    ]
    errors = [s for s in summaries if s.first_error is not None]
    lines += ["", *[f"- {s.label}: first error was `{s.first_error}`" for s in errors]]
    return lines


def _reading(report: ProbeReport) -> list[str]:
    fan_out = report.fan_out
    single = report.sequential[-1].p50 if report.sequential else None
    if fan_out is None or fan_out.p95 is None or fan_out.p50 is None or not single:
        return ["No successful concurrent round, so no reading is possible."]
    width = report.config.fan_out
    ratio = fan_out.p50 / single
    return [
        f"- A {width}-indicator comparison would wait about "
        f"**{fan_out.p95:.2f} s** (p95) on supercore alone, before any gateway work.",
        f"- A round of {width} concurrent requests takes **{ratio:.1f}x** one "
        f"request (p50). Near 1x, supercore serves them in parallel; near "
        f"{width}x, it serves them one at a time and fan-out buys nothing.",
        "- Every concurrent request is identical, so supercore's caching may "
        "flatter these numbers. Real comparisons hit different dataflows.",
    ]


def _failed_connectivity(first: Sample) -> list[str]:
    if first.status is None:
        return [
            f"**supercore could not be reached** after {first.seconds:.2f} s: "
            f"`{first.error}`.",
            "",
            "Nothing else was measured. Check the server's outbound network "
            "access to supercore, then re-render this page.",
        ]
    # A response arrived, so the network path works: a 401, 403 or 500 here is
    # an access rule or an outage, and calling it unreachable would send the
    # operator to the wrong team.
    return [
        f"**supercore answered, but not successfully**: HTTP {first.status} "
        f"after {first.seconds:.2f} s (`{first.error}`).",
        "",
        "The network path from this server works. Nothing else was measured: "
        "fix what the response points to (an access rule, an outage, or the "
        "sporadic empty body of D-35), then re-render this page.",
    ]


def render_markdown(report: ProbeReport) -> str:
    """Render the report as the page's Markdown.

    Args:
        report: What :func:`run_probe` returned.

    Returns:
        Markdown, with headings from level 2.
    """
    config = report.config
    lines = [
        f"Probed `{config.base_url}` at "
        f"{report.started_at:%Y-%m-%d %H:%M} UTC from this server.",
        "",
        "## Connectivity",
        "",
    ]
    first = report.connectivity
    if not first.ok:
        return "\n".join(lines + _failed_connectivity(first))
    count = report.dataflows
    plural = "" if count == 1 else "s"
    flows = "" if count is None else f", listing {count} dataflow{plural}"
    lines += [
        f"**Reached supercore**: HTTP {first.status} in {first.seconds:.2f} s"
        f"{flows}. This first request includes connection set-up.",
        "",
        f"## Sequential requests ({config.repeats} each, after one warm-up)",
        "",
        *_table(report.sequential),
        "",
        f"## Fan-out ({config.rounds} rounds of {config.fan_out} concurrent "
        "data requests)",
        "",
        *_table([report.fan_out] if report.fan_out else []),
        "",
        "## Reading",
        "",
        *_reading(report),
    ]
    return "\n".join(lines)


def render_config_error(error: ValueError) -> str:
    """Render a configuration problem as the page's Markdown.

    Args:
        error: What :meth:`ProbeConfig.from_env` raised.

    Returns:
        Markdown naming the problem; nothing was sent to supercore.
    """
    return (
        "## Configuration error\n\n"
        f"Nothing was sent to supercore. {error}\n\n"
        "Fix the variable on the Posit Connect content item and re-render."
    )
