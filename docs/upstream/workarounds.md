# Workarounds carried by py_xcore

One row per workaround. `Answers` names the upstream entry (`D-nn` in
[`../api/DEVIATIONS.md`](../api/DEVIATIONS.md), `P-nn` in
[`pysdmx-issues.md`](./pysdmx-issues.md)). `Location` is where the marker
comment `# WORKAROUND(<id>)` sits; `tests/test_workarounds.py` holds them to
account. `Removed when` is the observable upstream change that makes the row
deletable.

## Active

| Workaround | Answers | Location | Removed when |
|---|---|---|---|
| Use the id as the name when a dataflow has neither `name` nor `names` | P-23 | `_decode.keep_structure_arrays` | pysdmx can recover an unnamed dataflow without losing the list |
| Data is requested as SDMX-CSV 2.0, and SDMX-JSON data formats are refused at construction | P-01 | `SdmxClient.__init__` | pysdmx reads SDMX-JSON data messages |
| Structures are read with `validate=False` by default | P-03, D-32, D-39 | `SdmxClient.__init__` default | pysdmx detects the format structurally and the service declares the version it emits |
| `metadataStructures` (and every array the client does not consume) is removed from a structure message before decoding | P-04 | `XcoreClient._prepare_structure_message` | pysdmx defaults the optional metadata-attribute fields |
| Availability messages are read with pysdmx's SDMX-JSON structure reader, not `read_sdmx` | P-03, D-32 | `_decode.read_availability` | `read_sdmx` recognises a message structurally, or the service names a structure schema (`tests/test_decode.py` notices) |
| A cube region that carries `isIncluded` without `include` gets `include` before decoding | D-42 | `_decode._repair_region` | the service always emits `include` |
| An empty availability result loses its key values before decoding: no empty value lists, no 1970 time range | D-41, D-49 | `_decode._repair_region` | the service omits the key values of an empty result |
| A header-only SDMX-CSV body becomes an empty schema-typed dataset | P-06 | `_decode.read_dataset` | the reader returns an empty dataset |
| Dataset-level attributes move into `attributes` only when their value is constant; a varying column stays in the frame with a logged warning | D-53, P-11 | `_decode._hoist_dataset_attributes` | the DSD attaches `SOURCE` where its values live, and pysdmx checks uniqueness before hoisting |
| Every data request carries `Accept-Language: en`, over the HTTP client's own default | P-20 | `SdmxClient.get_data` | pysdmx takes the SDMX-CSV field separator from the header row and reads `,` decimals |
| A `pandas.errors.ParserError` from the SDMX-CSV reader is raised as pysdmx's `Invalid` | P-22 | `_decode.read_dataset` | `read_sdmx` raises a pysdmx error for a body pandas cannot tokenise |
| Attribute-only SDMX-CSV rows come back as data rows with an empty measure | P-12 | `get_data` docstrings (no marker) | pysdmx folds attribute rows into the observations they qualify |
| Path segments are sent raw; only `+`, the brackets and `#` are encoded, in the query only | D-04, D-23, P-08 | `_transport.encode_query` | the service decodes paths before validation — the encoding stays, as it is standard-safe |
| Own transport instead of `pysdmx.api.qb.RestService` | P-08, D-04 | `_transport.Transport.__init__` | `RestService` leaves paths raw and accepts an injected `httpx.Client` |
| One retry on `httpx.RemoteProtocolError` / `httpx.ReadError` | D-35 | `_transport.Transport._send` | the service stops returning empty responses (kept anyway as harmless for idempotent `GET`) |
| Error bodies parsed tolerantly: JSON, then pseudo-JSON `{ message: … }`, then text, then the status line | D-21 | `_transport.parse_server_message` | the service emits valid JSON, ideally SDMX-JSON `errors[]` |
| An HTML error page is reduced to its title, so the gateway's 25 KB block page (which embeds the caller's IP address) never reaches an exception | D-55, D-63 | `_transport.parse_server_message` | the gateway stops answering in the service's place, or answers with an SDMX error — the reduction stays, as it is correct for any HTML error page |
| `offset` without `limit` is rejected | D-14 | `XcoreClient._check_data_arguments` | the service honours `offset` alone |
| `attributes` restricted to `all`/`dsd`, `measures` to `all` | D-11, D-12 | `XcoreClient._check_data_arguments` | the service implements the full vocabulary |
| The version token `+` is rejected | D-04 | `XcoreClient._check_version` | the service resolves `+` |
| `TIME_PERIOD` is rejected inside `filters` (use `start_period`/`end_period`) | D-13 | `XcoreClient._check_data_arguments` | the service accepts equality on the time dimension |
| `updated_after` is rejected on `get_availability` | D-17 | `XcoreClient._check_availability_arguments` | the service honours it |
| `XcoreClient` defaults `api_version` to 2.2.2 although the service targets SDMX-REST 2.0.0 | D-14 (the `limit`/`offset` extension) | `XcoreClient.__init__` | the service declares the API version it implements |
| The action of an `updated_after` result is documented as informational | D-52, P-07 | docstrings (no marker) | the service emits a 2.0.0 action and pysdmx models `Merge` |
| An empty `groups` is deleted from every DSD before a structure is submitted | P-13 | `_encode._drop_empty_groups` | pysdmx omits `groups` when a DSD has none |
| A message holding fewer artefacts than were given is refused | P-15 | `_encode.structure_message` | `write_sdmx` raises for an artefact it cannot write |
| A DSD component with `local_codes` but no `local_enum_ref` is refused before submission | P-17 | `_encode._check_enumerations` | the writer derives the enumeration from `local_codes` |
| `MaintainableArtefact` is imported from `pysdmx.model.__base` | P-19 | `_encode` imports | `pysdmx.model` exports it |
| `requires-python` stops below CPython 3.15 | P-21 | `pyproject.toml` (configuration, no marker) | `pysdmx[data]` admits a pyarrow release with CPython 3.15 wheels; `make python-next` goes red on that day |
| A DSD read from a file whose concepts carry no URN must be rebuilt with `ItemReference` concepts before it is submitted | P-18 | `user_guide/03-maintaining-structures.qmd` (documented, no marker) | the reader keeps the concept reference it resolved |
| Structure submissions are labelled `application/json` rather than the SDMX-JSON media type | D-65 | `XcoreClient._structure_content_type` | the service reads a body labelled `application/vnd.sdmx.structure+json` |
| Every `name` and `description` of a submission is copied into `names` and `descriptions` under `en` | P-16 | `XcoreClient._prepare_structure_submission` | pysdmx writes `names` |
| `replace_structure` reads the artefact anonymously, then submits it by `POST /structure`, which replaces it on xcore (observed 2026-11-19); an absent artefact raises `ServiceNotFoundError` and nothing is written | D-63 | `XcoreClient._replace_target` | the gateway lets `PUT` reach the service, and the service implements it (`tests/test_openapi_write_contract.py` notices) |

## Kept regardless of upstream fixes

These are motivated by deviations but are correct behaviour against any service,
so they carry no marker and no removal condition.

| Behaviour | Motivated by |
|---|---|
| A `key` with more parts than the schema has non-time dimensions is rejected | D-08 |
| A `filters` key that is not a component id of the resolved schema is rejected | D-13 |
| `limit < 1` and `offset < 0` are rejected | D-14 |
| `dimensionAtObservation=AllDimensions` is always sent explicitly | D-06, D-51 |
| The version of a data or availability query is resolved through the schema first and sent explicitly | D-04, D-09 |
| Reads send only `GET`; nothing is sent with `HEAD`, `OPTIONS` or `PATCH`, and only the three structure-write methods send `POST`, `PUT` or `DELETE` | D-44, D-45 |
| A write is sent once: never retried, and never redirected | D-35 (the retry stays on reads only), D-63 |
| The API key travels only on writes, only over `https` (this machine excepted), and never in a log record, a repr or an error message | D-62, D-64 |
| A write addresses exactly one artefact: no wildcard, no `~` or `+` version | D-04 |
| `XcoreClient` refuses a partial item scheme (`is_partial=True`) | DEVIATIONS.md, "Unverified surface" |
| Nothing is dispatched on `Content-Type`; the payload decides | D-25, D-26, D-27, D-47 |
| No conditional requests | D-37 |

## Retired

| Workaround | Answered | Retired by |
|---|---|---|
| Availability messages are decoded by the client into its own `Availability` type | P-05 | pysdmx 1.22.0, which decodes string values and `timeRange` into its `AvailabilityConstraint`; `get_availability` returns that |
| Runtime dependency is `pysdmx[data,json]`, not `pysdmx[data]` | P-02 | pysdmx 1.22.0, which imports the validator only when validating. The extra stays, because `validate=True` needs it |
| Every submitted message gets an explicit header with a fresh id and the current time | P-14 | pysdmx 1.21.0, where `Header()` computes its defaults per instance |
| Artefacts are passed to the writer as a list | P-15 | pysdmx 1.20.0, where `write_sdmx` accepts any sequence. The other half of P-15 is still active |
