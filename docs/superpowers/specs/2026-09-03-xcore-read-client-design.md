# py-xcore read client — design

Date: 2026-09-03. Status: draft for review. Scope: the first shippable release of
`py_xcore` (`feat:` → 0.2.0).

## 1. Context

`TODO.md` asks for a production Python client to the xcore SDMX service, built
on `pysdmx`, returning pandas DataFrames, and usable as the foundation for data
pipelines that push and pull structures and data.

Two findings from the repository and from live probing bound what this first
release can honestly deliver:

1. **The documented service is read-only.** `docs/api/openapi.yaml` describes 15
   operations, all `GET`. The structure-maintenance verbs were never probed and
   are explicitly listed as unverified surface in `docs/api/DEVIATIONS.md`.
   Designing write operations against an unprobed surface would be
   fabrication, and the repository's own convention is that nothing gets
   documented, let alone implemented, without evidence.
2. **pysdmx cannot read the service's default payload.** pysdmx 1.19.0 has no
   SDMX-JSON *data* reader at all (`pysdmx/io/reader.py` dispatches
   `DATA_SDMX_JSON_*` to nothing), and its structure reader rejects the
   service's full `references=descendants` payloads. It does, however, read the
   service's SDMX-CSV 2.0 output cleanly into a typed `PandasDataset`.

This spec therefore designs the **read side** completely (dataflows, data
structures, codelists, schemas, availability, data) and defers writes to a
follow-up spec once the write surface has been probed with authorisation
(see §11).

## 2. Goals and non-goals

Goals

- Pull structures and data from any xcore instance (QA today, production later)
  into pysdmx model objects and pandas DataFrames.
- Make the six silent data-loss behaviours in `DEVIATIONS.md` (D-08, D-11,
  D-12, D-13, D-14, D-24) impossible to trigger through this client.
- Turn the service's inconsistent error model (D-19 to D-33) into one typed
  exception hierarchy with the server's message preserved.
- Reuse pysdmx for everything it does correctly: URL building, SDMX-CSV
  parsing, the information model, dtype inference, error base classes.
- Fully typed (`mypy --strict`), fully unit-tested offline, plus a live lane.

Non-goals for this release

- Any write operation (structure submission, data submission, deletion).
- Asynchronous API. The transport is one small class; an async twin can be
  added later without changing the public read API.
- SDMX-JSON data decoding. Not needed (see §4.1) and the largest source of
  silent corruption in a naive client (D-24).
- Reference metadata, `/schema`, `/registration`: unimplemented on the service
  (D-01, D-02, D-03, D-20).
- Code-to-label helpers, pagination iterators, sorting. All can be added
  additively; none is needed to pull a dataflow into a DataFrame.

## 3. Decisions and the evidence behind them

Every item below was verified against pysdmx 1.19.0 source and the live QA
service on 2026-09-03. The live assertions become integration tests (§9).

| # | Decision | Evidence |
|---|---|---|
| D1 | **Data is fetched as SDMX-CSV 2.0**, not SDMX-JSON. | CSV honours `limit`/`offset`, `c[…]` filters, positional keys, `updatedAfter`, `firstNObservations`/`lastNObservations`, and returns a header-only body for an empty result. pysdmx parses it into a `PandasDataset` with no code from us. Columns are named, so the D-12 "attribute shifts into position 0" failure cannot happen, and D-24 (unstable observation indices) does not apply. |
| D2 | **`PandasDataset` (pysdmx) is the data return type**, carrying a `Schema` built from the dataflow's DSD. | With a `Schema` attached, pysdmx casts columns to Arrow-backed dtypes: coded dimensions and attributes `string[pyarrow]`, `OBS_VALUE` (SDMX `Decimal`) `double[pyarrow]`. The same type is what `pysdmx.io.write_sdmx` consumes, so the future push path starts from the object the pull path produces (verified round trip through SDMX-CSV 2.0). |
| D3 | **Every data or availability call first resolves the dataflow's schema** through one cached `/structure/dataflow/{a}/{id}/{v}?references=descendants` call. | The schema is the only way to validate filter component ids (D-13) and key length (D-08), and to type the DataFrame. `references=descendants` returns dataflow, DSD, codelists, concept schemes and agency scheme in one response; pysdmx links `Dataflow.structure` to the `DataStructureDefinition` object, and `to_schema()` yields components with codes and dtypes. |
| D4 | **pysdmx query builders build every URL** (`DataQuery`, `StructureQuery`, `AvailabilityQuery`, rendered with `ApiVersion.V2_2_2`, `omit_defaults=True`). | At 2.2.2 they emit exactly the service's grammar including `limit`, `offset`, `c[DIM]=a,b`, `c[TIME_PERIOD]=ge:X+le:Y`, `updatedAfter`. At 2.0.0 pysdmx refuses `offset`. `AvailabilityQuery(context=DataContext.DATAFLOW)` produces the mandatory `dataflow` context (D-15). |
| D5 | **Own HTTP transport (httpx), not `pysdmx.api.qb.RestService` or `pysdmx.api.fmr.RegistryClient`.** | `RestService` percent-encodes `*`, `~`, `,`, `:` everywhere including the path; the service validates the version segment *before* decoding, so `%2A` and `%7E` return `400 Invalid SemVer Range` (D-04), and an encoded key silently matches nothing. It also opens a new `httpx.Client` per call and has no retry for D-35. `RegistryClient`'s detail methods call `/schema`, which is `501` (D-01). What we keep from pysdmx here is the error taxonomy. |
| D6 | **Path segments are sent raw; only `+` in the query string is encoded (`%2B`).** | A raw `+` is form-decoded to a space (`ge:2015+le:2016` → `400`; `+00:00` → `406 Invalid date`), while `%2B` works for both. httpx leaves `*`, `~`, `,`, `[`, `]`, `:` untouched and does not re-encode `%2B`. |
| D7 | **Structures are parsed with `pysdmx.io.read_sdmx(..., validate=False)` after dropping unsupported top-level arrays.** | `validate=True` uses the SDMX-JSON 2.1 schemas and rejects every xcore payload (`isFinal`, `meta.server`, …). Even unvalidated, pysdmx's msgspec model rejects the service's `metadataStructures` (missing `isPresentational`, which the normative 2.0.0 schema does not require). Keeping only the artefact arrays we support makes every captured and live payload parse. |
| D8 | **Availability is decoded by us into a small `Availability` dataclass.** | pysdmx's structure reader fails on a normal availability response (the `TIME_PERIOD` entry carries `timeRange`, not `values`), and the empty case needs D-41/D-49 sentinel handling that no generic reader has. |
| D9 | **Exceptions subclass pysdmx's** (`NotFound`, `Invalid`, `Unavailable`, `InternalError`, `NotImplemented`) through a common `XcoreError` base that adds `status_code`, `url` and `server_message`. | Callers already handling pysdmx errors (from `read_sdmx`) get one hierarchy; callers who only know this package catch `XcoreError`. |
| D10 | **Runtime deps: `pysdmx[json]`, `pandas`, `pyarrow`, `httpx`. Not `pysdmx[data]`.** | `pysdmx[data]` pins `numpy<2.3`, which has no CPython 3.14 wheels, so a wheels-only install on 3.14 downgrades pysdmx to 1.10.1. Declaring pandas and pyarrow ourselves resolves on 3.11–3.14 (pandas 3.0.5, pyarrow 25.0.1, numpy 2.4/2.5). `[json]` is required because pysdmx's SDMX-JSON structure reader imports `jsonschema` and `sdmxschemas` at module level even when validation is off. |
| D11 | **Sync only, one `XcoreClient` class, context-managed.** | Pipelines are sequential; one class keeps the docs reference small. The transport is injectable (`http_client=`) for tests, proxies and certificates. |

## 4. Architecture

```
src/py_xcore/
├── __init__.py       public re-exports + __all__ + __version__
├── client.py         XcoreClient — public methods, schema cache, orchestration
├── availability.py   Availability dataclass (public result type)
├── errors.py         XcoreError hierarchy (public)
├── _transport.py     httpx session, retry, query encoding, status → exception
├── _queries.py       user arguments → pysdmx query objects, with the deviation guards
└── _decode.py        bytes → StructureMessage / PandasDataset / Availability
```

Each module has one job, and no module imports `client.py`. Data flow for
`get_data`:

```
XcoreClient.get_data(args)
  → get_schema(agency, resource_id, version)        # cached per client
      → _queries.structure_query(dataflow, references=descendants)
      → _transport.get(url)                          # bytes
      → _decode.read_structures(bytes)               # StructureMessage
      → Schema(context="dataflow", components=dsd.to_schema().components, ...)
  → _queries.data_query(schema, args)                # validates, returns DataQuery
  → _transport.get(url, accept=SDMX-CSV 2.0.0)       # bytes
  → _decode.read_dataset(bytes, schema)              # PandasDataset
```

### 4.1 Why the data path is CSV

The service's default `/data` output is SDMX-JSON 2.0.0 with index-encoded
observations. Decoding it correctly needs the ten-step algorithm in
`docs/sdmx-json/SKILL.md`, and even a correct decoder is exposed to D-12
(measure stripping shifts an attribute into the value slot) and D-24
(indices change between pages). The CSV rendering of the same query carries
identical rows with named columns, and pysdmx already parses it. The one thing
lost is inline labels for codes, which the schema's codelists provide anyway.

## 5. Public API

All names below are exported from `py_xcore` and listed in `__all__`.

```python
class XcoreClient:
    # base_url: e.g. "https://idpms-qa.worldbank.org/disseminate/sdmx".
    # http_client: an injected httpx.Client, owned and closed by the caller.
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None: ...
    def __enter__(self) -> XcoreClient: ...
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
        limit: int | None = None,
        offset: int | None = None,
    ) -> PandasDataset: ...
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

- `version=None` means "latest": the segment is omitted from structure URLs
  and the service resolves the latest version (D-04 rules out `+`). For
  `get_schema`, `get_data` and `get_availability`, `version` must be `None` or
  a dotted numeric version; `*`, `~`, `+` and `all` are rejected. The version is
  resolved through `get_schema` first and then sent explicitly, so a data
  response never mixes versions. `get_structures` passes `version` through
  verbatim.
- `key` is the positional SDMX key over the **non-time** dimensions, passed
  through verbatim (`.` separator, empty part = wildcard, `,` = OR).
- `filters` maps a component id (dimension, measure or attribute) to one value
  or several (OR). Values are sent verbatim and render as `c[ID]=v1,v2`.
  `TIME_PERIOD` is rejected here; use `start_period`/`end_period`, which render
  as `c[TIME_PERIOD]=ge:S+le:E` (inclusive; either side may be omitted).
- `updated_after` must be timezone-aware; it is sent as ISO 8601 with the
  offset sign percent-encoded.
- Return types `Dataflow`, `DataStructureDefinition`, `Codelist`, `Schema`,
  `StructureMessage` and `PandasDataset` are pysdmx's, re-exported for
  convenience. `PandasDataset.data` is the DataFrame; `.structure` is the
  dataflow-context `Schema`; `.action` is whatever pysdmx maps from the CSV
  `ACTION` column (`I` → `Information`; with `updated_after` the service
  emits `M`, which pysdmx maps to `Append`).
- The DataFrame has one column per schema component, in DSD order:
  dimensions, then measures, then attributes. Dataset-level attributes appear
  as columns too, because that is how SDMX-CSV carries them.
- An empty result is a `PandasDataset` with zero rows and the schema's columns
  and dtypes, never an exception.
- The schema cache is per client instance and keyed by the requested
  `(agency, resource_id, version)` and by the resolved version. Structures are
  stable, unlike the observation indices D-24 warns about; nothing else is
  cached.

## 6. Deviation guards

How each entry in `docs/api/DEVIATIONS.md` that can affect a reader is
neutralised. "Client rejects" means a `ValueError` before any request is sent.

| Deviation | Guard |
|---|---|
| D-04 version grammar | Path never percent-encoded. `+` and `all` rejected by the client with a hint to use `None` for latest. |
| D-05 item-level queries | Not exposed; `get_codelist` fetches the whole scheme. |
| D-06 / D-51 packaging side effects | `dimensionAtObservation=AllDimensions` is always sent. |
| D-08 over-long keys | Client rejects a `key` with more parts than the schema has non-time dimensions. The time dimension is the component whose id is `TIME_PERIOD`, which SDMX 3.0 fixes. |
| D-09 union members dropped | `get_data`, `get_availability` and `get_schema` reject `*` or `,` in `agency` and `resource_id`; listing methods accept `*`. |
| D-11 / D-12 attributes, measures fail open | `attributes=all&measures=all` always sent; the parameters are not exposed. |
| D-13 unknown `c[…]` broadens | Client rejects any `filters` key that is not a component id of the resolved schema. |
| D-14 paging | Client rejects `offset` without `limit`, `limit < 1`, `offset < 0`. |
| D-15 / D-50 availability context | `AvailabilityQuery` is always built with `context=DataContext.DATAFLOW` and a full path. |
| D-17 availability `updatedAfter` ignored | Not exposed on `get_availability`. |
| D-19 / D-34 status carries no paging or emptiness signal | Emptiness is read from the payload (header-only CSV; `obs_count`). 431 maps to `XcoreBadRequest`. |
| D-20 / D-22 / D-28 / D-33 status semantics | Fixed mapping table in `_transport` (§7); the server message is always attached. |
| D-21 non-JSON error bodies | Tolerant parser: `json.loads` → regex on `{ message: … }` → raw text → HTTP reason phrase. Never `response.json()`. |
| D-23 `sort` and `+` | `sort` not exposed; `+` only ever sent as `%2B`. |
| D-24 unstable indices | Avoided entirely: no SDMX-JSON data decoding. |
| D-25 / D-26 / D-27 / D-47 media types | Never dispatch on `Content-Type`. CSV is requested with the exact vendor `Accept` string from `pysdmx.api.qb.DataFormat.SDMX_CSV_2_0_0`; a data body that is not SDMX-CSV is an `XcoreServerError`. |
| D-30 availability references | Never requested. |
| D-35 sporadic empty response | Retry once on `httpx.RemoteProtocolError` and `httpx.ReadError`. |
| D-37 caching | No conditional requests. |
| D-40 `contentConstraints` | Dropped by the structure pre-filter. |
| D-41 / D-49 empty availability | `observation_count == 0` → `time_range=None`, `values` lists empty. |
| D-42 `include` vs `isIncluded` | Read `include`, fall back to `isIncluded`, default `True`. |
| D-44 / D-45 `HEAD`, `OPTIONS` | Only `GET` is ever sent. |
| Time-filter grammar (under D-13) | `TIME_PERIOD` reaches the service only through `ge:`/`le:`. |
| pysdmx strictness on `metadataStructures` (not in the register) | Structure pre-filter keeps only `dataflows`, `dataStructures`, `codelists`, `conceptSchemes`, `agencySchemes`, `categorySchemes`, `categorisations` and `dataConstraints`. `get_structures` documents that other arrays are dropped. |

## 7. Errors

```
XcoreError(PysdmxError)                          adds status_code: int | None, url: str, server_message: str | None
├── XcoreNotFound(XcoreError, NotFound)                404
├── XcoreBadRequest(XcoreError, Invalid)               400, 406, 431 — the service's "bad parameter" codes
├── XcoreNotImplemented(XcoreError, NotImplemented)    501, both honest ones and the D-22 enum errors
├── XcoreServerError(XcoreError, InternalError)        500, any unmapped status, an unparseable success body
└── XcoreUnavailable(XcoreError, Unavailable)          502, 503, 504, timeouts, connection errors, D-35 after the retry
```

Client-side validation raises `ValueError` (bad argument value) or `TypeError`
(bad argument type), per the repository conventions. Parsing failures inside
pysdmx propagate as `pysdmx.errors.Invalid`; the client wraps the two it can
anticipate (no dataset in a data response, no dataflow in a schema response)
in `XcoreServerError` with the URL attached.

## 8. Transport

- One `httpx.Client(base_url, timeout, headers={"Accept-Encoding": "gzip"})`
  per `XcoreClient`, created unless `http_client` is injected. An injected
  client is not closed by us.
- `get(query: str, *, accept: str | None = None) -> bytes`: split at `?`,
  replace `+` with `%2B` in the query part only, send, retry once on the D-35
  exceptions, map the status, return the body.
- `logging.getLogger(__name__)` at DEBUG: URL, status, byte count, elapsed
  milliseconds. No `basicConfig`.

## 9. Testing

Offline (default lane, `make test` / `make cov`)

- `tests/test_transport.py` — status mapping and error-body parsing over the
  four captured error bodies (including `error-malformed.txt`) and an empty
  body; `+` encoding; retry-once behaviour; injected client not closed. Uses
  `httpx.MockTransport`.
- `tests/test_queries.py` — every `ValueError` in §6, and exact URL strings
  for representative calls (the URL is the contract with the service).
- `tests/test_decode.py` — structures from the three captured structure
  payloads (with and without the pre-filter); a dataset from `data.csv` with
  dtypes asserted; header-only CSV → empty typed frame; `M` action.
- `tests/test_availability.py` — `availability-exact.json`,
  `availability-empty.json`, `metadata-alias.json`, `include`/`isIncluded`.
- `tests/test_client.py` — end-to-end over a `MockTransport` routing table that
  serves the captured payloads: schema caching (one structure request for
  repeated `get_data`), version resolution, empty result, error propagation.
- `tests/test_errors.py` — hierarchy and attributes.
- Fixtures: reuse `load_example` and `EXAMPLES_DIR` from
  `tests/fixtures/fxtr_openapi.py`; add `tests/fixtures/fxtr_client.py` with
  the routing table; register a `schema` fixture and a `mock_client` fixture
  in `tests/conftest.py` (no `pytest_plugins`).

Live (`make contract`, `@pytest.mark.integration`)

- `tests/test_client_live.py` replays the assertions verified during design:
  one dataflow listed; schema has six components; 97 rows unfiltered; 3 rows
  for `filters={"REF_AREA": "ASIKHM001"}`; 46 rows for `start_period="2016"`;
  26 rows for `first_n_observations=1`; `limit=3, offset=3` returns different
  rows from `limit=3`; `updated_after` far in the future gives an empty typed
  frame; availability `observation_count == 97`; unknown dataflow →
  `XcoreNotFound`; a raw `dimensionAtObservation=NOPE` query sent through the
  transport → `XcoreBadRequest` with the malformed body's text preserved.

Coverage: the gate rises from 80 to 90 once the suite lands, per
`.claude/rules/testing-conventions.md`.

## 10. Repository changes

- `pyproject.toml`: `dependencies = ["httpx>=0.28", "pandas>=2.2", "pyarrow>=19", "pysdmx[json]>=1.19"]`;
  the `dev` group gains `pandas-stubs`; `httpx` leaves the `spec` group (it is
  now a runtime dependency); keywords and classifiers filled in per
  `TEMPLATE-NEXT-STEPS.md` §3; `uv.lock` regenerated. If pandas or pyarrow emit
  warnings under `filterwarnings = ["error"]`, add targeted ignores as the
  config comment instructs.
- Remove the template: `src/py_xcore/example.py`, `tests/test_example.py`,
  `tests/fixtures/fxtr_example.py`, the `sample_words` fixture, and
  `TEMPLATE-NEXT-STEPS.md` once its checklist is done.
- `great-docs.yml`: replace the `Example` reference section with `Client`
  (`XcoreClient`), `Results` (`Availability`) and `Errors` (the six classes).
- `index.qmd`, `user_guide/02-quick-start.qmd`: real examples; network-touching
  chunks use `eval: false` so the docs build stays offline.
- `SKILL.md`, `README.md`: describe the shipped API and the deviation guards.
- `CLAUDE.md` "Repository Layout": the new module list.
- Nothing in `docs/api/` changes; the client is a consumer of that description.

## 11. Out of scope and follow-ups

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
   comfortably; the service currently imposes no `limit` cap.
5. **Register entry** — the `metadataStructures` incompatibility is a pysdmx
   strictness issue, not a service deviation, so it is documented here and in
   `_decode.py` rather than in `DEVIATIONS.md`.

## 12. Assumptions made without asking

- The QA instance is representative of production for the read surface. The
  client takes `base_url` explicitly and hard-codes nothing about QA.
- Pipelines pin dataflow versions; `version=None` is offered for exploration.
- pandas 3.x with Arrow-backed dtypes is acceptable to downstream code. This
  is what pysdmx produces; the alternative is to strip dtypes ourselves.
