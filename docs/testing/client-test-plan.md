# Test plan — the py_xcore client

Date: 2026-09-25. Status: draft for review.
Companion: [`api-test-plan.md`](./api-test-plan.md) (the upstream xcore service).

For py_xcore maintainers and contributors. It says how the client is tested at
each level, which known defects to pin with a failing test first, where the
suite has gaps, and in what order to close them. The conventions it builds on
are in [`.claude/rules/testing-conventions.md`](../../.claude/rules/testing-conventions.md);
the design it tests is
[`docs/superpowers/specs/2026-09-03-xcore-read-client-design.md`](../superpowers/specs/2026-09-03-xcore-read-client-design.md)
(§10 of which sketched the suite that now exists).

---

## 1. Scope

**In scope.** The public API: the 23 names in `__all__`
(`src/py_xcore/__init__.py`), chiefly `SdmxClient` (generic SDMX-REST) and
`XcoreClient` (the xcore profile) in `client.py`, the `SubmissionReceipt`
result type, and the `ServiceError` hierarchy — plus the private modules behind
them (`_transport`, `_queries`, `_decode`, `_encode`). Since 2026-11-19 that includes the structure writes
(`submit_structures`, `replace_structure`, `delete_structure`) and the API key;
§5.8 lists their tests.

**Out of scope.**

- **Dataset writes.** The client has none: xcore is not yet configured to load
  or update data through its API, so dataset create, update and delete helpers
  come later, with their tests.

- **The service itself.** Whether xcore behaves as documented is the API plan's
  job. This plan assumes `docs/api/` is accurate and tests the client against
  captured payloads; the API plan's drift lane is what keeps that assumption
  honest.
- **pysdmx internals.** pysdmx is tested only where py_xcore depends on a
  specific behaviour of it, through the *canaries* in §5.7.

---

## 2. Current state

**Offline suite.** 206 tests across seven files, all green, run in CI on every
pull request on Python 3.11–3.14 (`ci.yml`, `ubuntu-latest` only):

| File | Tests | Classes |
|---|---|---|
| `tests/test_queries.py` | 58 | one per checker or builder, 14 in all |
| `tests/test_client.py` | 54 | `TestSdmxClientInit` … `TestGetAvailability`, then `TestXcore*` |
| `tests/test_transport.py` | 34 | `TestEncodeQuery`, `TestParseServerMessage`, `TestErrorForStatus`, `TestTransportGet` |
| `tests/test_decode.py` | 32 | `TestKeepStructureArrays`, `TestReadStructures`, `TestDataflowSchema`, `TestIsEmptyData`, `TestReadDataset` |
| `tests/test_availability.py` | — | removed: `get_availability` returns pysdmx's `AvailabilityConstraint`, and the cases live in `tests/test_decode.py` as `TestReadAvailability` and `TestRepairAvailability` |
| `tests/test_errors.py` | 8 | `TestServiceError` |
| `tests/test_workarounds.py` | 5 | module-level: marker ↔ register consistency |

**How HTTP is faked.** `httpx.MockTransport` everywhere — no `respx`, no
recorded cassettes. `FakeService` (`tests/fixtures/fxtr_client.py:61-105`)
records every request and routes by path to captured payloads from
`docs/api/examples/`; bodies are mutable per test, and the fixture is
function-scoped.

**Coverage.** 96.4 % of lines (557 of 578) from the last `make cov`
(`coverage.xml`, 2026-09-24). **Branch coverage is off**, so the number
overstates how much of the decision logic is exercised. The gate is
`fail_under = 90` (`pyproject.toml:289`).

| Module | Lines | Never executed |
|---|---|---|
| `__init__.py`, `errors.py` | 100 % | — |
| `client.py` | 99.3 % | 498 — `_single` receiving more than one item |
| `_queries.py` | 98.4 % | 323-324 — an unknown `detail` value |
| `_transport.py` | 98.0 % | 106 — a JSON body with neither `errors` nor `message`; 111 — an `errors[]` entry that is not an object |
| `_decode.py` | 93.1 % | 58 — a top-level JSON value that is not an object; 204 — several datasets; 207 — a non-`PandasDataset`; 230 — a non-dataset-level attribute; 232-233 — a dataset-level attribute absent from the columns |

**Live suite.** `tests/test_client_live.py` (13 tests, `integration`): 11
against xcore QA — the counts 97 / 3 / 46 / 26, paging, a future
`updated_after`, availability, a `404`, a malformed error body — and 2 against
BIS (`stats.bis.org`) as the generic-service check. **Nothing runs it
automatically**; only `make contract`, by hand.

**Never run at all.** The documentation examples. All nine code chunks in
`user_guide/02-quick-start.qmd` are `eval: false`, and the README and
`index.qmd` examples are plain fenced blocks. Every claim they make is
untested unless a unit test happens to cover it (§8).

---

## 3. Test levels and where they run

| Level | What it proves | Where | When |
|---|---|---|---|
| **Unit** | each module's contract, one function at a time | GitHub Actions `ci.yml`, Python 3.11–3.14 | every pull request |
| **Client end-to-end, offline** | the public methods over `FakeService` and captured payloads, including the URL sent and the object returned | GitHub Actions | every pull request |
| **pysdmx canaries** | each pysdmx defect we work around is still present | GitHub Actions | every pull request, and against pysdmx's newest release (§6.4) |
| **Live** | the client against the real service, and the documentation examples executed | scheduled Quarto report on Posit Connect (§7) | on a schedule; `make live` on demand |

The offline levels are the PR gate and must never touch the network (§6.3). The
live level is informative: it is how we learn that the service or a public
dependency moved, not a merge condition.

---

## 4. Known defects — pin these first

Each was confirmed by reading the source. For each, write the failing test
first, then fix the code or correct the document, whichever is wrong.

| ID | Defect | Evidence | Test to write | Likely resolution |
|---|---|---|---|---|
| CL-DEF-01 | Fixed. `close()` said any later request raises `RuntimeError`, but with an injected `http_client` the transport never closes it, so requests keep working | — | `tests/test_client.py::TestClose`: a client on an injected `httpx.Client` still sends after `close()`, and one that created its own pool raises | the docstring now says so: not closing a client we do not own is deliberate (design §8) |
| CL-DEF-02 | `XcoreClient.get_structures` never calls `_check_version`, so it sends version `+`, which `SKILL.md:40` says is rejected "on every call". (`get_dataflows` passes no version, so it is not affected) | `client.py:110-146` | `xcore.get_structures("dataflow", "TN1", "MILLED_RICE", "+")` raises `ValueError` and sends nothing | call `_check_version` in `get_structures` |
| CL-DEF-03 | The profile checks run only after the schema request, so an invalid call can send a request before raising — the quick start says validation raises "before anything is sent" | `client.py:308-309,391-399`; `user_guide/02-quick-start.qmd:127` | an invalid `attributes`, `measures`, offset-without-limit or availability `updated_after` sends **no** request | run the checks that need no schema before `_resolve`; key and filter checks need the schema and stay after, so reword the quick start to "before any data is requested" |
| CL-DEF-04 | The `TIME_PERIOD`-in-`filters` guard (D-13) exists for `get_data` but not `get_availability` | `client.py:571-603,605-611` | blocked until the API plan's API-AVAIL-09 confirms that `/availability` shares D-13 | add the guard to `_check_availability_arguments` if it does |
| CL-DEF-05 | Fixed. `parse_availability` caught only `JSONDecodeError`, so a non-UTF-8 body escaped as a bare `UnicodeDecodeError` | — | `tests/test_decode.py::TestReadAvailability::test_read_availability_rejects_undecodable_bytes` | `_decode.read_availability`, which replaced it, raises `Invalid` |
| CL-DEF-06 | `SdmxClient._decode` wraps only `PysdmxError`, so an `ImportError` (SDMX-ML without `pysdmx[xml]`) or an Arrow cast error escapes unwrapped, without the URL | `client.py:484-490` | an SDMX-ML `data_format` without the extra, and a body whose values fail the schema's dtypes | fail at construction, with a message naming the missing extra, when the reader for `data_format` is not installed; decide whether cast errors become `ServiceInternalError` |
| CL-DEF-07 | Documentation drift | coverage floor: 80 in `.claude/rules/testing-conventions.md:61`, 90 in `pyproject.toml:289`; dataflow count: two in `user_guide/02-quick-start.qmd:31-32`, one in `README.md:59` | — | correct the rule to match `pyproject.toml`; settle the dataflow count by re-probe (API plan C-7) |

---

## 5. Test inventory by module

Columns: **ID** · the test to add · **Pri** (roadmap phase, §9). Existing
coverage is summarised above each table. Every error-path test uses
`pytest.raises(…, match=…)`; every test follows `test_<function>_<scenario>`.

### 5.1 `_transport`

Existing: `TestEncodeQuery` (4), `TestParseServerMessage` (8 cases, over the
four captured error bodies), `TestErrorForStatus` (12 statuses),
`TestTransportGet` (10), including the new closed-client test.

| ID | Test | Pri |
|---|---|---|
| CL-TR-01 | Retry matrix: `ReadError` then success returns the body; `RemoteProtocolError` twice raises `ServiceUnavailableError` with `status_code=None` | P1 |
| CL-TR-02 | Not retried: `ReadTimeout`, `ConnectError`, `TooManyRedirects` — each raises `ServiceUnavailableError` after exactly one request | P1 |
| CL-TR-03 | `429` and `503` are not retried and `Retry-After` is ignored — asserted, so a change to that policy is deliberate | P1 |
| CL-TR-04 | A `206` is a success and returns the body | P1 |
| CL-TR-05 | A `3xx` from an injected client that does not follow redirects becomes `ServiceInternalError` | P1 |
| CL-TR-06 | `parse_server_message`: a JSON object with neither `errors` nor `message` (line 106); an `errors[]` entry that is not an object (line 111) | P1 |
| CL-TR-07 | The client the transport creates: `Accept-Encoding: gzip`, `follow_redirects=True`, the given timeout, a trailing `/` stripped from `base_url` | P1 |

### 5.2 `_queries`

Existing: 14 classes, one per checker or builder; exact URL strings for a few
calls (`tests/test_queries.py:219,255,317,333`).

| ID | Test | Pri |
|---|---|---|
| CL-QRY-01 | A table-driven **golden URL** set: every parameter of `data_query`, `structure_query` and `availability_query`, at both 2.0.0 and 2.2.2. The URL is the contract with the service, so it is asserted whole | P1 |
| CL-QRY-02 | An unknown `detail` value (lines 323-324) | P1 |
| CL-QRY-03 | `attributes`/`measures` given as sequences render as comma lists | P1 |

### 5.3 `_decode`

Existing: `TestKeepStructureArrays` (6), `TestReadStructures` (4),
`TestDataflowSchema` (4), `TestIsEmptyData` (9 cases), `TestReadDataset` (9).
Every test uses the one captured DSD, `TN1:MILLED_RICE`, which has a single
dataset-level attribute and one measure.

| ID | Test | Pri |
|---|---|---|
| CL-DEC-01 | A **synthetic, richer DSD fixture** in `tests/fixtures/`: observation- and series-level attributes, two measures, a coded and an uncoded dimension. Reused by CL-DEC-02 to 05 | P1 |
| CL-DEC-02 | SDMX-CSV with a UTF-8 BOM, and with CRLF line endings | P1 |
| CL-DEC-03 | `is_empty_data` on a `STRUCTURE,` header without `STRUCTURE_ID` | P1 |
| CL-DEC-04 | `read_dataset`: several datasets (line 204); a non-`PandasDataset` (207) | P1 |
| CL-DEC-05 | `_hoist_dataset_attributes`: a non-dataset-level attribute is left alone (230); a dataset-level attribute absent from the columns becomes `None` (232-233) | P1 |
| CL-DEC-06 | `keep_structure_arrays` on a top-level JSON value that is not an object (58) | P1 |

### 5.4 `availability`

pysdmx decodes the message since `get_availability` returns its
`AvailabilityConstraint`; the client only chooses the reader
(`_decode.read_availability`) and, on xcore, repairs the message first
(`_decode.repair_availability`). Existing: `TestReadAvailability` and
`TestRepairAvailability` in `tests/test_decode.py`, over
`availability-exact.json`, `availability-empty.json` and `metadata-alias.json`.
CL-AV-01 to CL-AV-03 below described the client's own decoder and no longer
apply; CL-AV-04 is done.

| ID | Test | Pri |
|---|---|---|
| CL-AV-01 | Every shape error: a wrong type where `_dict`, `_list` or `_str` expects one (161, 171, 179), each raising `Invalid` naming the location | P1 |
| CL-AV-02 | An integer `obs_count` title (141); a non-`obs_count` annotation (138); a time range with a non-string period (131) | P1 |
| CL-AV-03 | No `constraintAttachment`, and one without `dataflows` (150, 154) | P1 |
| CL-AV-04 | Invalid UTF-8 — see CL-DEF-05 | P0 |

### 5.5 `client` — `SdmxClient` and `XcoreClient`

Existing: 15 classes over `FakeService`; `get_schema` caching, empty results,
error propagation and the profile checks are covered.

| ID | Test | Pri |
|---|---|---|
| CL-CLI-01 | `_single`: a wildcard query that returns no artefact (`ServiceNotFoundError`) and several (`ServiceInternalError`, line 498), for `get_dataflow`, `get_data_structure` and `get_codelist` | P1 |
| CL-CLI-02 | `get_dataflows` returning an empty list | P1 |
| CL-CLI-03 | `get_structures` with an unknown `references` or `detail` | P1 |
| CL-CLI-04 | `get_data` with `updated_after`, `first_n_observations`, `last_n_observations`, and `limit` without `offset` — asserting the URL sent and the frame returned | P1 |
| CL-CLI-05 | `get_availability` with `key`, `start_period`/`end_period`, and (on `SdmxClient`) `updated_after` | P1 |
| CL-CLI-06 | Construction: every SDMX-JSON `data_format` refused (P-01); SDMX-ML (CL-DEF-06); `validate=True` reaches the reader; the `timeout` is passed through | P1 |
| CL-CLI-07 | Version `*` on `SdmxClient.get_schema` resolving several dataflows | P1 |
| CL-CLI-08 | A client used after its `with` block raises `RuntimeError`, tested through a public method rather than the transport | P1 |
| CL-XC-01 | Every `XcoreClient` rule, on **every** method it applies to (CL-DEF-02 is one gap of this kind): version `+`/`all`, attributes, measures, offset-without-limit, `TIME_PERIOD` in filters, availability `updated_after` | P0 |

### 5.6 Public surface

| ID | Test | Pri |
|---|---|---|
| CL-PUB-01 | `__all__` equals the documented list — `great-docs.yml`'s `reference.sections` (the package's own 14 names) plus the 8 pysdmx re-exports and `__version__` — is sorted, and every name imports | P1 |
| CL-PUB-02 | `__version__` is a non-empty string | P1 |
| CL-PUB-03 | The built wheel contains `py_xcore/py.typed` (added to the CI build job that already imports the wheel) | P2 |
| CL-PUB-04 | `typing.assert_type` on the return type of every public method, in a test module mypy checks — the annotations are part of the public contract (`py.typed`) | P2 |

### 5.7 Workarounds and pysdmx canaries

Every workaround is registered in
[`docs/upstream/workarounds.md`](../upstream/workarounds.md), and
`tests/test_workarounds.py` enforces that markers and register agree. It does
**not** require a test that exercises the workaround, and only P-04 has an explicit
*canary* — a test that fails when pysdmx fixes the defect, naming the
workaround to retire (`tests/test_decode.py:77-86`).

| ID | Test | Pri |
|---|---|---|
| CL-WA-01 | Register a `workaround(id)` pytest marker; tag each test that exercises a workaround | P2 |
| CL-WA-02 | Extend `tests/test_workarounds.py`: every id in the Active table has at least one tagged test | P2 |
| CL-WA-03 | A canary for each pysdmx issue the client works around, calling pysdmx directly on the captured payload that triggers it, with a docstring naming the workaround to retire. Missing today: P-03, P-05, P-06, P-11 (P-02 needs none: pysdmx 1.22 fixed it). Implicit today, to make explicit: P-01 (`tests/test_decode.py:212`, which also lacks a `match=`) and P-07 (`tests/test_decode.py:208`, which fails once pysdmx models `Merge`) | P2 |
| CL-WA-04 | The "Kept regardless" rules: reads send only `GET`, and only the three structure writes send anything else; a write is never retried or redirected; the API key travels on writes only; nothing dispatches on `Content-Type`; no conditional request headers; `dimensionAtObservation=AllDimensions` is always sent | P2 |

The service-side counterpart — a drift test that fails when *xcore* fixes a
`D-nn` — is the API plan's retirement map (API plan §5-I). The canaries for
P-13, P-16 and P-17 exist (`tests/test_encode.py`, `TestPysdmxCanaries`). Those
for P-14 and for the tuple half of P-15 fired on pysdmx 1.23 and were removed
with the workarounds they guarded; the open half of P-15 is pinned by
`test_structure_message_rejects_an_artefact_pysdmx_does_not_write`.

### 5.8 Structure writes and the API key

Existing (2026-11-19): every write path is unit-tested offline against
`FakeService`, which records writes and answers them with a configurable status
and body, and can require a key.

| Where | What it covers |
|---|---|
| `tests/test_transport.py` (`TestTransportSend`, `TestApiKeyAuth`) | one attempt; no redirect followed; "nothing was sent" vs "outcome unknown"; the key absent from logs, errors and tracebacks |
| `tests/test_encode.py` | the message validates against SDMX-JSON 2.0.0; parity with the workflow 4 and 5 bodies proven on QA, as an enumerated difference set; the P-13 to P-17 guards and canaries |
| `tests/test_queries.py` (`TestStructurePath`) | a write path names exactly one artefact |
| `tests/test_client.py` (`TestSubmitStructures`, `TestReplaceStructure`, `TestDeleteStructure`, `TestXcoreWrites`) | request shape per method; `207` raises; nothing is sent on a local failure; the cache is cleared on success and failure; the key on writes only; `application/json` (D-65); `names` filled in (P-16); partial item schemes refused |
| `tests/test_fxtr_live_writes.py` | the sandbox guard the live tests send through, offline |
| `tests/test_client_write_live.py` | live, `integration` and `writes`, run only by `make contract-write` with `XCORE_TOKEN` set; a resubmission replaces (it drops omitted codes), replace goes by `POST` and refuses an absent artefact, delete is a strict xfail citing D-63 |

| ID | Test | Pri |
|---|---|---|
| CL-WR-01 | Record the success body of `POST /structure` from the first live run, add it to `docs/api/examples/publish/`, and parse per-artefact results from it into the receipt | P1 |
| CL-WR-02 | When D-63 is fixed (`tests/test_openapi_write_contract.py`'s raw `PUT` and `DELETE` checks fail, and the delete xfail flips): retire `XcoreClient._replace_target` if the service implements `PUT` | P1 |

---

## 6. Techniques and tooling

### 6.1 Property-based tests

**Decision needed:** this adds Hypothesis to the `dev` dependency group. The
functions below are total over a large input space and currently tested by
example only.

| ID | Property | Pri |
|---|---|---|
| CL-PROP-01 | `encode_query` never changes the path, leaves no raw `+`, `[`, `]` or `#` in the query, and is idempotent on already-encoded input | P2 |
| CL-PROP-02 | `parse_server_message` returns a non-empty string for any body and any status | P2 |
| CL-PROP-03 | `is_empty_data` never raises, for any bytes | P2 |
| CL-PROP-04 | `repair_availability` never raises, for any bytes; `read_availability` raises only a `PysdmxError` | P2 |
| CL-PROP-05 | `error_for_status` returns a `ServiceError` subclass for every status 100–599, matching the mapping table | P2 |

### 6.2 Branch coverage and the gate

Turn on `branch = true` in `[tool.coverage.run]`, measure, then set
`fail_under` a few points below the measured figure — the conventions say the
floor should track reality, and 90 is now six points below the line figure.
Correct the conventions file in the same change (CL-DEF-07). (P1)

### 6.3 Network isolation for the offline lane

Nothing enforces "offline" today except the `integration` marker. An autouse
fixture in `tests/conftest.py` makes `socket.socket.connect` raise for any
test not marked `integration`, so an unmarked network call fails loudly
instead of passing slowly. No new dependency. (P2)

### 6.4 CI matrix

| Addition | Why | Pri |
|---|---|---|
| One `windows-latest` job | development happens on Windows; CI runs only Ubuntu | P2 |
| One `--resolution lowest-direct` job | prove the `pysdmx>=1.23` and `httpx>=0.28` floors in `pyproject.toml:33-34` | P2 |
| A scheduled job against pysdmx's newest release | the canaries (§5.7) fire when pysdmx ships a fix, not when someone next bumps the lock | done: `make drift`, `upstream-drift.yml` (weekly) |

---

## 7. The scheduled live report on Posit Connect

One Quarto document, deployed to Posit Connect and rendered on a schedule, runs
every live test — this plan's client lane and the API plan's drift lane — and
publishes the result as a page. It follows the pattern `docs/api/` already
uses: its own directory, its own `requirements.txt` and `manifest.json`.

It:

- runs `pytest -m "integration and (api or client_live)" --junitxml=…` from a
  code cell, and renders the JUnit result as a table grouped by lane, with
  failures first and each failure's message and request URL;
- **executes the quick-start examples live** and asserts what they print —
  closing the "documentation is never run" gap (CL-DOC-01);
- reports `external` (BIS) results without failing on them;
- sends an email when anything fails.

**Prerequisites — a spike each, before building anything:**

| # | Question | Why it matters |
|---|---|---|
| S-1 | Can the Connect server reach `idpms-qa.worldbank.org`? | everything else depends on it; the API plan's gate (API-GATE-01) is the first cell |
| S-2 | How does the bundle get `py_xcore` at a pinned commit — a git URL in `requirements.txt`, or a wheel built by CI? | Connect installs from `requirements.txt`; the package source is outside the deployed directory |
| S-3 | How do the tests and their data reach the bundle? | the live tests import `tests/fixtures/`, read `docs/api/` (schemas, examples, `probes.yaml`) and depend on the pytest configuration in `pyproject.toml` (`filterwarnings = ["error"]`, `--strict-markers`) |
| S-4 | Can the Connect server reach `stats.bis.org`? | decides whether the BIS checks run there at all |
| S-5 | Can the Connect and Quarto versions in use send email only on failure? | a daily all-clear email gets filtered; confirm conditional sending before relying on it |

**Offline tests stay in GitHub Actions.** They are the merge gate and need no
network; the Connect report never replaces them.

---

## 8. Coverage targets and exit criteria

- Every public method has at least one success test and one error test at
  client level (through `FakeService`, not only its helpers).
- Every id in the Active workaround table has a tagged test (CL-WA-02), and
  every pysdmx issue the client works around has a canary (CL-WA-03).
- Branch coverage is on and gated (§6.2).
- Every promise the documentation makes has a test:

| Promise (source) | Test today | Planned |
|---|---|---|
| `get_dataflows()` lists every agency (quick start) | URL only, offline | CL-DOC-01 live |
| QA lists `TN1:MILLED_RICE` and `WB.DEC:DF_WDI_LABOR` (quick start `:31-32`) | none; contradicts `README.md:59` | CL-DEF-07, then CL-DOC-01 |
| Leaving `with` closes the client, and it cannot be reused (quick start) | transport level only | CL-CLI-08 |
| `get_schema()` is cached and reused by data queries | yes (`TestGetSchema`) | — |
| Frames carry Arrow-backed dtypes | yes (`TestReadDataset`) | — |
| A varying `SOURCE` is warned about and gives `attributes == {'SOURCE': None}` | decode level (`test_decode.py`) | CL-DOC-01 live |
| An empty result is an empty frame, never an exception | header-only CSV; empty body at decode level only | CL-CLI-04 |
| `updated_after` must be timezone-aware | `_queries` level only | CL-CLI-04 |
| Validation raises `ValueError` "before anything is sent" (quick start `:127`) | **not asserted; partly false** | CL-DEF-03 |
| `ServiceError` carries status, URL and message, and subclasses pysdmx errors | yes (`TestServiceError`) | — |
| `data_format` accepts any format pysdmx reads; `validate=True` turns validation on | no | CL-CLI-06 |
| `XcoreClient` rejects `+`/`all` "on every call" (`SKILL.md:40`) | through `get_schema` only | CL-DEF-02, CL-XC-01 |

| ID | Test | Pri |
|---|---|---|
| CL-DOC-01 | The quick-start examples executed live in the Connect report, each with an assertion on what it prints | P3 |

---

## 9. Roadmap

| Phase | Work | Done when |
|---|---|---|
| **P0** | The known defects (§4) and their tests; CL-AV-04, CL-XC-01 | every CL-DEF test written and green, or blocked with a reason (CL-DEF-04 waits on API-AVAIL-09) |
| **P1** | The module gaps (§5.1–5.6, P1 rows); branch coverage and a new gate (§6.2) | every line in the §2 "never executed" table is exercised; branch coverage gated |
| **P2** | Workaround tagging and canaries (§5.7); property tests (§6.1, once Hypothesis is agreed); network isolation (§6.3); CI matrix (§6.4); CL-PUB-03/04 | every workaround and every pysdmx issue has a test that fails when upstream changes |
| **P3** | The scheduled live report on Connect (§7), after spikes S-1 to S-5; CL-DOC-01 | a scheduled run tests the client and the documentation against the live service, and says so by email when it fails |
