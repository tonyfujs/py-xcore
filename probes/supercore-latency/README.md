# supercore latency probe (phase 0)

Phase 0 of the indicator gateway plan asks two questions before any gateway code
is written:

1. Can the Posit Connect server reach supercore at all?
2. Is supercore fast enough to sit behind a fan-out? A ten-indicator comparison
   means ten supercore calls per gateway request.

Both have to be answered **from Connect**, because that is the network path the
gateway will use. This directory is a one-page Quarto project that Connect
renders on its own server: every request the page makes travels Connect's route
to supercore, and the page reports what happened.

## Deploy it

Create a Git-backed content item on Posit Connect pointing at this repository,
the branch, and the directory `probes/supercore-latency`. Connect renders
`index.qmd` on deploy. Re-render from the dashboard to measure again, or set a
schedule to watch latency over a few days.

Optional variables on the content item:

| Variable | Default | What it sets |
|---|---|---|
| `XCORE_BASE_URL` | `https://idpms-qa.worldbank.org/disseminate/sdmx` | supercore's SDMX root |
| `PROBE_DATA_QUERY` | `TN1/MILLED_RICE/1.0/*.*.*` | `agency/id/version/key` of the data request to time. **Set a small key on production.** Sent raw, never percent-encoded |
| `PROBE_REPEATS` | `20` (max 100) | Sequential requests per query, after one discarded warm-up |
| `PROBE_FAN_OUT` | `10` (max 20) | Concurrent data requests per round |
| `PROBE_ROUNDS` | `5` (max 20) | Concurrent rounds |
| `PROBE_TIMEOUT` | `30` (finite) | Seconds before one request counts as failed |

With the defaults, one render sends 114 requests: one connectivity check, three
queries times 21, and five rounds of ten. The caps keep a mistyped variable from
turning the probe into a load test.

A bad variable does not break the deployment: the page renders a configuration
error and sends nothing.

## Read it

- **Connectivity.** One of three outcomes: "Reached supercore" with the status
  and time; "supercore answered, but not successfully" with the HTTP status,
  which means the network path works and the problem is an access rule or an
  outage; or "could not be reached" with the exact network error (DNS, TLS,
  proxy, timeout). If it fails, nothing else runs.
- **Sequential requests.** min / p50 / p95 / max for the three calls the gateway
  makes: the dataflow list and one DSD (structure refresh), and one data query.
  An empty `200` counts as an error: that is supercore's sporadic empty
  response (D-35 in `docs/api/DEVIATIONS.md`).
- **Fan-out.** Wall time of each round of concurrent data requests, which is
  what one gateway request waits for.
- **Reading.** The ratio of a round to a single request. Near 1x, supercore
  serves concurrent requests in parallel. Near the fan-out width, it serves them
  one at a time and the query-time design in the plan does not work.

Caveat: every concurrent request is identical (QA has one dataflow), so
supercore's caching may flatter the fan-out numbers.

## Change it

```bash
make latency-render          # render locally; measures YOUR network, not Connect's
make latency-manifest        # REQUIRED after any change in this directory
make latency-manifest-check  # offline check that manifest.json is current
```

Connect redeploys only when `manifest.json` changes, exactly as for `docs/api/`.
The logic lives in `_latency.py` and is tested by `tests/test_latency.py`.

Delete the Connect content item once phase 0 is done; it is a probe, not a
service.
