# py-xcore read client — design

Date: 2026-09-03, revised 2026-09-04 after review. Status: draft for review.
Scope: the first shippable release of `py_xcore` (`feat:` → 0.2.0).

## 1. Context

`TODO.md` asks for a production Python client to the xcore SDMX service, built
on `pysdmx`, returning pandas DataFrames, and usable as the foundation for data
pipelines that push and pull structures and data. Review of the first draft
added three requirements: the client must be a generic SDMX-REST client with
the xcore-specific behaviour isolated; every upstream defect it works around,
in the service or in pysdmx, must be documented well enough to file a ticket and
marked in code for removal; and pysdmx's full feature set outranks Python 3.14
support.

Two findings from the repository and from live probing bound what this first
release can honestly deliver:

1. **The documented service is read-only.** `docs/api/openapi.yaml` describes 15
   operations, all `GET`. The structure-maintenance verbs were never probed and
   are listed as unverified surface in `docs/api/DEVIATIONS.md`. Designing
   write operations against an unprobed surface would be fabrication, and the
   repository's convention is that nothing gets documented, let alone
   implemented, without evidence.
2. **pysdmx cannot read the service's default payload.** pysdmx 1.19.0 has no
   SDMX-JSON *data* reader at all, and its structure reader rejects the
   service's full `references=descendants` payloads and its availability
   payloads. It reads the service's SDMX-CSV 2.0 output cleanly into a typed
   `PandasDataset`, and the same holds for a major public SDMX-REST service
   (BIS), which demonstrates the generic path.

This spec designs the **read side** completely (dataflows, data structures,
codelists, schemas, availability, data) as a generic client plus an xcore
profile, and defers writes to a follow-up spec once the write surface has been
probed with authorisation (§12).

## 2. Goals and non-goals

Goals

- A generic SDMX-REST 2.x client, `SdmxClient`, that pulls structures and data
  from any conforming service into pysdmx model objects and pandas DataFrames,
  with the API version, data format and validation chosen by the caller.
- An xcore profile, `XcoreClient`, that makes the six silent data-loss
  behaviours in `DEVIATIONS.md` (D-08, D-11, D-12, D-13, D-14, D-24) impossible
  to trigger and turns the service's error model (D-19 to D-33) into typed
  exceptions with the server's message preserved.
- Reuse pysdmx wherever it works: query builders, `read_sdmx` / `get_datasets`,
  the information model, dtype inference, the error base classes.
- Every workaround traceable to a registered upstream issue and marked for
  removal (`docs/upstream/`).
- Fully typed (`mypy --strict`), fully unit-tested offline, plus a live lane
  against xcore QA and one public conforming service.

Non-goals for this release

- Any write operation (structure submission, data submission, deletion).
- Asynchronous API. The transport is one small class; an async twin can be
  added later without changing the public read API.
- SDMX-JSON data decoding in this package: pysdmx has no reader (P-01), and a
  home-grown one would be the largest source of silent corruption (D-24).
- Reference metadata, `/schema`, `/registration`: unimplemented on xcore
  (D-01, D-02, D-03, D-20); `get_structures` gives raw access for services that
  have them.
- Code-to-label helpers, pagination iterators, sorting. All can be added
  additively; none is needed to pull a dataflow into a DataFrame.

## 3. Decisions and the evidence behind them

Verified against pysdmx 1.19.0 source, the live xcore QA service and the BIS
public service on 2026-09-03/04. Where a decision exists only because of an
upstream defect, the last column names the register entry; those decisions are
workarounds and appear in `docs/upstream/workarounds.md` with their removal
condition.

| # | Decision | Evidence | Upstream |
|---|---|---|---|
| D1 | **Generic base class `SdmxClient`, xcore behaviour in a subclass `XcoreClient`.** Everything xcore-specific is a constructor default or an overridden hook method. | The standard grammar, the CSV data path and the schema-first flow all worked unchanged against BIS: `GET /structure/dataflow/BIS/WS_EER/1.0?references=descendants` parses into dataflow, DSD, 10 codelists and a concept scheme, `to_schema()` yields 12 components, and the CSV data request parses into a `(3, 13)` DataFrame. | — |
| D2 | **Data is fetched in a pysdmx-readable format, SDMX-CSV 2.0 by default**, selectable per client (`data_format`). SDMX-JSON data formats are refused at construction. | pysdmx reads SDMX-CSV 1.0/2.0 and SDMX-ML 2.1/3.0, and nothing in SDMX-JSON. On xcore, CSV honours `limit`/`offset`, `c[…]`, keys, `updatedAfter`, first/last-N and sort, and returns a header-only body for an empty result. Named columns make D-12 impossible and D-24 irrelevant. | P-01 |
| D3 | **`PandasDataset` (pysdmx) is the data return type**, produced by `pysdmx.io.get_datasets(data, structure)`, so the schema is attached and dataset-level attributes are hoisted the way pysdmx does it. | `get_datasets` on the captured CSV plus the dataflow's structure message yields `Dataflow=TN1:MILLED_RICE(1.0)`, `structure.context == "dataflow"`, `attributes == {"SOURCE": …}`, five typed columns (`string[pyarrow]`, `OBS_VALUE` as `double[pyarrow]`). The same object feeds `write_sdmx` for the future push path (round trip verified). | — |
| D4 | **Every data or availability call first resolves the dataflow's schema** through one cached `/structure/dataflow/{a}/{id}/{v}?references=descendants` call. | Only the schema can validate filter ids (D-13) and key length (D-08), type the frame, and settle the version before the data request. `references=descendants` returns dataflow, DSD, codelists, concept schemes and agency scheme in one response on both services. | — |
| D5 | **pysdmx query builders build every URL**, rendered with the client's `api_version` and `omit_defaults=True`. Version-dependent validation (e.g. `offset` needs ≥ 2.2) is pysdmx's and surfaces as `pysdmx.errors.Invalid`. | At `V2_2_2` the builders emit exactly xcore's grammar including `limit`, `offset`, `c[DIM]=a,b`, `c[TIME_PERIOD]=ge:X+le:Y`, `updatedAfter`; at `V2_0_0` they refuse `offset`. `AvailabilityQuery(context=DataContext.DATAFLOW)` yields the mandatory `dataflow` context. | — |
| D6 | **Own thin HTTP transport (httpx), not `RestService`.** Path segments raw; `+`, `[`, `]` encoded in the query only; one pooled client; one retry on an empty read; tolerant error parser. | `RestService` percent-encodes `*`, `~`, `,`, `:` in the path; xcore validates paths before decoding (`%2A` → `400`, encoded key → zero rows). It also opens a client per call and has no retry. The raw-path rule is standard-safe: httpx leaves `*`, `~`, `,`, `:` untouched and BIS accepts them. | P-08, D-04, D-35, D-21 |
| D7 | **Structures are parsed with `read_sdmx(..., validate=False)` by default**; `validate=True` is a constructor option. `XcoreClient` additionally removes the arrays it does not consume before decoding. | `validate=True` fails on xcore (it declares 2.1 and emits `isFinal`, `meta.server`) *and* on BIS (a URN pattern); the same xcore bytes pass once the declared schema URL says 2.0.0. Unvalidated, pysdmx still rejects xcore's `metadataStructures` (missing `isPresentational`, which the 2.0.0 schema does not require). | P-03, P-04, D-32, D-39 |
| D8 | **Availability is decoded by the client into `Availability`.** | pysdmx rejects a populated availability message (`values` given as strings, which the schema allows) and drops `timeRange`; the empty case needs D-41/D-49 handling. | P-05, P-03, D-41, D-49 |
| D9 | **Exceptions subclass pysdmx's** (`NotFound`, `Invalid`, `Unavailable`, `InternalError`, `NotImplemented`) through a common `ServiceError` base adding `status_code`, `url`, `server_message`. | Callers already handling pysdmx errors (from `read_sdmx`) get one hierarchy; callers who only know this package catch `ServiceError`. | — |
| D10 | **Runtime deps `pysdmx[data,json]` and `httpx`; Python 3.11–3.13.** | `pysdmx[data]` pins `numpy<2.3`, which has no CPython 3.14 wheels; pysdmx's tested pins win over 3.14 (review decision). `[json]` because the structure reader imports `jsonschema` at module level even with validation off. | P-09, P-02 |
| D11 | **Sync only; both clients context-managed; transport injectable** (`http_client=`). | Pipelines are sequential; injection covers tests, proxies and certificates. | — |

**Implementation note (D3):** `read_dataset` reads with `read_sdmx` and attaches
the schema itself instead of calling `get_datasets`, which drops the values of
a dataset-level attribute that varies (P-11, D-53).

## 4. Architecture

```
src/py_xcore/
├── __init__.py       public re-exports + __all__ + __version__
├── client.py         SdmxClient (generic) and XcoreClient (profile subclass)
├── availability.py   Availability dataclass and its decoder
├── errors.py         ServiceError hierarchy
├── _transport.py     httpx session, retry, query encoding, error parsing, status → exception
├── _queries.py       user arguments → pysdmx query objects, plus the generic validation
└── _decode.py        bytes → StructureMessage / Schema / PandasDataset
```

No module imports `client.py`. `XcoreClient` overrides exactly these hooks of
`SdmxClient`, each carrying a `WORKAROUND(...)` marker:

| Hook | Base behaviour | `XcoreClient` |
|---|---|---|
| constructor defaults | `api_version=V2_0_0`, `validate=False` | `api_version=V2_2_2` (the `limit`/`offset` extension is 2.2 surface) |
| `_prepare_structure_message(body) -> bytes` | identity | keeps only the artefact arrays the client consumes (P-04, D-40) |
| `_check_version(version)` | `None` or any token | rejects `+` and `all` (D-04) |
| `_check_data_arguments(schema, …)` | generic checks (§6) | adds D-11/D-12 value restrictions, D-14 offset rule, D-13 time-filter rule |
| `_check_availability_arguments(…)` | generic checks | rejects `updated_after` (D-17) |

Data flow for `get_data`:

```
SdmxClient.get_data(args)
  → get_schema(agency, resource_id, version)            # cached per client
      → _queries.structure_query(dataflow, references=descendants)
      → _transport.get(url)                              # bytes
      → _prepare_structure_message(bytes)                # hook
      → _decode.read_structures(bytes)                   # StructureMessage
      → _decode.dataflow_schema(message)                 # Schema(context="dataflow")
  → _check_version / _check_data_arguments               # hooks + generic checks
  → _queries.data_query(schema, resolved version, args)  # DataQuery
  → _transport.get(url, accept=data_format)              # bytes
  → _decode.read_dataset(bytes, structure_bytes, schema) # PandasDataset
```

`_decode.read_dataset` calls `pysdmx.io.get_datasets(BytesIO(data),
BytesIO(structure), validate=…)`, which reads the data, resolves the dataset's
`Dataflow=` reference against the structure message, attaches the schema, and
hoists dataset-level attributes into `.attributes`. A header-only body is
detected first and becomes an empty dataset built from the cached `Schema`
(P-06). The cache therefore holds, per dataflow, the prepared structure bytes
and the derived `Schema`.

## 5. Public API

All names below are exported from `py_xcore` and listed in `__all__`.

```python
class SdmxClient:
    # base_url: the service root, e.g. "https://stats.bis.org/api/v2".
    # api_version: pysdmx ApiVersion; decides the URL grammar and which
    #   parameters are legal. Default is the SDMX 3.0 baseline, 2.0.0.
    # data_format: a pysdmx DataFormat that read_sdmx can parse; SDMX-JSON
    #   values raise ValueError (P-01).
    # validate: run pysdmx schema validation on structure messages (P-03).
    # http_client: an injected httpx.Client, owned and closed by the caller.
    def __init__(
        self,
        base_url: str,
        *,
        api_version: ApiVersion = ApiVersion.V2_0_0,
        data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0,
        validate: bool = False,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None: ...
    def __enter__(self) -> SdmxClient: ...
    def __exit__(self, *exc: object) -> None: ...
    def close(self) -> None: ...

    # Structures → pysdmx model objects
    def get_dataflows(self, agency: str = "*") -> list[Dataflow]: ...
    def get_dataflow(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Dataflow: ...
    def get_data_structure(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> DataStructureDefinition: ...
    def get_codelist(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Codelist: ...
    def get_schema(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Schema: ...
    # artefact_type: any value the service accepts ("dataflow", "codelist", "*", ...).
    def get_structures(
        self,
        artefact_type: str,
        agency: str = "*",
        resource_id: str = "*",
        version: str | None = None,
        *,
        references: str = "none",
        detail: str = "full",
    ) -> StructureMessage: ...

    # Availability
    def get_availability(
        self,
        agency: str,
        resource_id: str,
        version: str | None = None,
        *,
        key: str | None = None,
        filters: Mapping[str, str | Sequence[str]] | None = None,
        start_period: str | None = None,
        end_period: str | None = None,
        updated_after: datetime | None = None,
        component_id: str | None = None,
        mode: Literal["exact", "available"] = "exact",
    ) -> Availability: ...

    # Data
    def get_data(
        self,
        agency: str,
        resource_id: str,
        version: str | None = None,
        *,
        key: str | None = None,
        filters: Mapping[str, str | Sequence[str]] | None = None,
        start_period: str | None = None,
        end_period: str | None = None,
        updated_after: datetime | None = None,
        first_n_observations: int | None = None,
        last_n_observations: int | None = None,
        attributes: str | Sequence[str] = "dsd",
        measures: str | Sequence[str] = "all",
        limit: int | None = None,
        offset: int | None = None,
    ) -> PandasDataset: ...


class XcoreClient(SdmxClient):
    # Same signature; api_version defaults to ApiVersion.V2_2_2.
    ...
```

```python
@dataclass(frozen=True)
class Availability:
    # From constraintAttachment.dataflows[0].
    dataflow_urn: str | None
    # Coded component id -> available codes, in service order.
    values: dict[str, list[str]]
    # (start, end) periods verbatim; None when observation_count == 0.
    time_range: tuple[str, str] | None
    # The obs_count annotation; None if the service omits it.
    observation_count: int | None
```

Semantics

- `version=None` means "latest": the segment is omitted and the service
  resolves it. For `get_schema`, `get_data` and `get_availability` the version
  is resolved through the schema first and then sent explicitly, so a data
  response never mixes versions; `get_structures` passes `version` through
  verbatim. `XcoreClient` rejects `+` and `all` (D-04).
- `key` is the positional SDMX key over the **non-time** dimensions, passed
  through verbatim (`.` separator, empty part = wildcard, `,` = OR). The time
  dimension is the component whose id is `TIME_PERIOD`, which SDMX 3.0 fixes.
- `filters` maps a component id (dimension, measure or attribute) to one value
  or several (OR); values are sent verbatim as `c[ID]=v1,v2`.
  `start_period` / `end_period` render as `c[TIME_PERIOD]=ge:S+le:E`
  (inclusive; either side may be omitted). `XcoreClient` rejects `TIME_PERIOD`
  inside `filters` because the service demands an operator there (D-13).
- `updated_after` must be timezone-aware; it is sent as ISO 8601 with the
  offset sign percent-encoded. On `get_availability` it is standard surface
  that `XcoreClient` rejects because the service ignores it (D-17).
- `attributes` and `measures` are pysdmx's `DataQuery` fields with the standard
  defaults; `XcoreClient` restricts them to `{"all", "dsd"}` and `{"all"}`
  (D-11, D-12).
- Return types `Dataflow`, `DataStructureDefinition`, `Codelist`, `Schema`,
  `StructureMessage`, `PandasDataset`, `ApiVersion` and `DataFormat` are
  pysdmx's, re-exported for convenience. `PandasDataset.data` is the DataFrame
  with one column per dimension, measure and non-dataset-level attribute in DSD
  order; `.attributes` holds dataset-level attributes; `.structure` is the
  dataflow-context `Schema`; `.action` is pysdmx's mapping of the `ACTION`
  column and is informational on an `updated_after` result (D-52, P-07).
- An empty result is a `PandasDataset` with zero rows and the schema's columns
  and dtypes, never an exception (P-06).
- The schema cache is per client instance and keyed by the requested
  `(agency, resource_id, version)` and by the resolved version. Structures are
  stable; nothing else is cached.
- `get_structures` on `XcoreClient` documents that arrays outside the consumed
  set (`dataflows`, `dataStructures`, `codelists`, `conceptSchemes`,
  `agencySchemes`, `categorySchemes`, `categorisations`, `dataConstraints`) are
  dropped (P-04). The base class drops nothing.

## 6. Validation and guards

Generic validation in `SdmxClient`, raised as `ValueError` before any request:

- `key` has at most as many parts as the schema has non-time dimensions.
- every `filters` key is a component id of the resolved schema.
- `limit >= 1`, `offset >= 0`, `first_n_observations` / `last_n_observations >= 1`.
- `updated_after` is timezone-aware.
- `agency` and `resource_id` are concrete (no `*`, no `,`) for `get_schema`,
  `get_data` and `get_availability`; listing methods accept `*`.
- `data_format` is one pysdmx can read.

`XcoreClient` adds the profile rules listed in §4. The transport tolerances
that exist because of xcore but are harmless elsewhere (retry once on an empty
read, pseudo-JSON error parsing, raw path segments) live in the base transport
with markers. `dimensionAtObservation=AllDimensions` is always sent by both
classes: a flat frame is what a DataFrame wants, and on xcore the explicit
value also avoids D-06/D-51.

## 7. Errors

```
ServiceError(PysdmxError)                          adds status_code: int | None, url: str, server_message: str | None
├── ServiceNotFound(ServiceError, NotFound)                404
├── ServiceBadRequest(ServiceError, Invalid)               400, 406, 431
├── ServiceNotImplemented(ServiceError, NotImplemented)    501, both honest ones and xcore's D-22 enum errors
├── ServiceInternalError(ServiceError, InternalError)      500, any unmapped status, an unparseable success body
└── ServiceUnavailable(ServiceError, Unavailable)          502, 503, 504, timeouts, connection errors, D-35 after the retry
```

Implementation notes:

- ruff's `N818` requires the `Error` suffix, so the shipped names are
  `ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`,
  `ServiceInternalError`, `ServiceUnavailableError`.
- `429` maps to `ServiceUnavailableError`.
- `check_concrete` also guards `get_dataflow`, `get_data_structure` and
  `get_codelist`.
- The owned client follows redirects.

The status mapping is plain HTTP and needs no profile: xcore's inverted `406`
(D-28) and a conforming service's real `406` are both "fix the request". The
server message is always attached; it is parsed as SDMX-JSON `errors[]`, then
`{"message": …}`, then the pseudo-JSON `{ message: … }` of D-21, then raw text,
then the status line. Client-side validation raises `ValueError` or
`TypeError`. Parsing failures inside pysdmx propagate as
`pysdmx.errors.Invalid`; the client wraps the two it can anticipate (no dataset
in a data response, no dataflow in a schema response) in
`ServiceInternalError` with the URL attached.

## 8. Transport

- One `httpx.Client(base_url, timeout, headers={"Accept-Encoding": "gzip"})`
  per client, created unless `http_client` is injected. An injected client is
  not closed by us.
- `get(query: str, *, accept: str | None = None) -> bytes`: split at `?`,
  encode `+`, `[`, `]` in the query part only, send, retry once on
  `httpx.RemoteProtocolError` / `httpx.ReadError`, map the status, return the
  body.
- `logging.getLogger(__name__)` at DEBUG: URL, status, byte count, elapsed
  milliseconds. No `basicConfig`.

## 9. Upstream issues and workarounds

Three documents under `docs/upstream/` carry this (written with this revision):

- `pysdmx-issues.md` — twelve entries `P-01`…`P-12`, each with an offline
  reproduction against `docs/api/examples/`, the observed output, the expected
  behaviour with the normative clause, and the impact. Ready to file.
- `workarounds.md` — every workaround, the `D-nn`/`P-nn` it answers, its code
  location, and the upstream change that retires it; plus the guards kept
  regardless.
- `README.md` — the marker convention `# WORKAROUND(<id>): …` and the retirement
  procedure.

`tests/test_workarounds.py` enforces that every marker in `src/` names a
registered id and every located row in `workarounds.md` has a marker, mirroring
`tests/test_openapi_contract.py::TestDeviationRegister`.

This revision also extended the service register with what the client work
uncovered: D-04 (encoded path segments match nothing), D-21 (zero-byte bodies
on every CSV-negotiated parameter error), D-23 (the `+` joiner inside `c[…]`),
and a new D-52 (`updatedAfter` switches the action to `Merge`, undefined in
2.0.0 — the service's second schema violation), with the corresponding
citations in `openapi.yaml`.

## 10. Testing

Offline (default lane, `make test` / `make cov`)

- `tests/test_transport.py` — status mapping and error-body parsing over the
  four captured error bodies, an SDMX-JSON `errors[]` body and an empty body;
  query encoding; retry-once; injected client not closed. `httpx.MockTransport`.
- `tests/test_queries.py` — every generic `ValueError` in §6, every
  `XcoreClient` rule in §4, and exact URL strings for representative calls at
  2.0.0 and 2.2.2 (the URL is the contract with the service).
- `tests/test_decode.py` — structures from the three captured structure
  payloads, with and without the array filter; `get_datasets` on `data.csv`
  with dtypes and hoisted attributes asserted; header-only CSV → empty typed
  frame; `M` action.
- `tests/test_availability.py` — `availability-exact.json`,
  `availability-empty.json`, `metadata-alias.json`, string and object value
  forms, `include`/`isIncluded`.
- `tests/test_client.py` — end-to-end over a `MockTransport` routing table for
  both classes: `SdmxClient` at 2.0.0 refuses `offset` via pysdmx and does not
  filter arrays; `XcoreClient` filters, caches (one structure request for
  repeated `get_data`), resolves versions, returns empty results, propagates
  errors.
- `tests/test_errors.py`, `tests/test_workarounds.py` — hierarchy, attributes,
  marker registry.
- Fixtures: reuse `load_example` / `EXAMPLES_DIR` from
  `tests/fixtures/fxtr_openapi.py`; add `tests/fixtures/fxtr_client.py` with
  the routing table; register `schema` and `mock_client` fixtures in
  `tests/conftest.py` (no `pytest_plugins`).

Live (`make contract`, `@pytest.mark.integration`)

- `tests/test_client_live.py::TestXcore` replays the assertions verified during
  design: one dataflow listed; schema has six components; 97 rows unfiltered;
  3 rows for `filters={"REF_AREA": "ASIKHM001"}`; 46 rows for
  `start_period="2016"`; 26 rows for `first_n_observations=1`; `limit=3,
  offset=3` differs from `limit=3`; `updated_after` far in the future gives an
  empty typed frame; availability `observation_count == 97`; unknown dataflow
  → `ServiceNotFound`; a raw `dimensionAtObservation=NOPE` query through the
  transport → `ServiceBadRequest` with the malformed body's text preserved.
- `tests/test_client_live.py::TestConformingService` runs `SdmxClient` against
  BIS: dataflow `BIS:WS_EER(1.0)` schema has 12 components; the key
  `D.N.B.AT` with `last_n_observations=2` returns a typed frame.

Coverage: the gate rises from 80 to 90 once the suite lands.

## 11. Repository changes

- `pyproject.toml`: `requires-python = ">=3.11,<3.14"`, classifiers 3.11–3.13,
  `dependencies = ["httpx>=0.28", "pysdmx[data,json]>=1.19"]`; the `dev`
  group gains `pandas-stubs`; `httpx` leaves the `spec` group; keywords and
  classifiers filled in per `TEMPLATE-NEXT-STEPS.md` §3; `uv.lock`
  regenerated. If pandas or pyarrow warn under `filterwarnings = ["error"]`,
  add targeted ignores as the config comment instructs.
- `.python-version` pinned to 3.13 (`uv python pin 3.13`) and the local
  `.venv` recreated; `.github/workflows/ci.yml` test matrix 3.11–3.13.
- Remove the template: `src/py_xcore/example.py`, `tests/test_example.py`,
  `tests/fixtures/fxtr_example.py`, the `sample_words` fixture, and
  `TEMPLATE-NEXT-STEPS.md` once its checklist is done.
- `great-docs.yml`: replace the `Example` reference section with `Clients`
  (`SdmxClient`, `XcoreClient`), `Results` (`Availability`) and `Errors` (the
  six classes).
- `index.qmd`, `user_guide/02-quick-start.qmd`: real examples; network-touching
  chunks use `eval: false` so the docs build stays offline.
- `SKILL.md`, `README.md`: describe the shipped API, the profile split and the
  upstream registers.
- `CLAUDE.md`: the new module list, `docs/upstream/` in the layout, the marker
  convention under "Design Principles".
- `docs/upstream/workarounds.md`: fill in the exact code locations as the
  markers land.

## 12. Out of scope and follow-ups

1. **Write operations** (the C, U and D of the brief). Blocked on probing
   `POST`/`PUT`/`DELETE` on `/structure` and whatever data-submission route
   exists, with explicit authorisation to write to QA. Once probed, document
   them in `docs/api/openapi.yaml` and `DEVIATIONS.md` following the existing
   evidence convention, then write a companion spec. The pull side already
   produces `PandasDataset`, which `pysdmx.io.write_sdmx` serialises to
   SDMX-CSV 2.0 and SDMX-ML, so the push side will not need a new data model.
2. **Async client** — a mirror of `_transport` over `httpx.AsyncClient`.
3. **Label helpers** — map codes to names using the schema's codelists
   (`component.enumeration.items`).
4. **Pagination iterator** — safe with CSV (concatenated pages re-type
   correctly), useful once dataflows exceed what one request returns
   comfortably; xcore imposes no `limit` cap today.
5. **Package naming** — a generic `SdmxClient` shipped from `py_xcore` is a
   naming tension. Not blocking; if the generic part grows, it can move to its
   own distribution with `py_xcore` depending on it.
6. **Upstream tickets** — file `P-01`…`P-10` against pysdmx and hand
   `DEVIATIONS.md` to the service team; track fixes in
   `docs/upstream/workarounds.md`.

## 13. Assumptions made without asking

- The QA instance is representative of production for the read surface. The
  clients take `base_url` explicitly and hard-code nothing about QA.
- Pipelines pin dataflow versions; `version=None` is offered for exploration.
- pandas 3.x with Arrow-backed dtypes is acceptable to downstream code. This
  is what pysdmx produces; the alternative is to strip dtypes ourselves.
- `validate=False` is the right default for both classes given that two of two
  real services fail `validate=True` on their `references=descendants`
  payloads; callers who want validation opt in.
