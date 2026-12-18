---
name: py-xcore
description: >-
  Python client for SDMX-REST services, with a profile for the xcore service at
  idpms-qa.worldbank.org. Use when pulling SDMX structures or data into pandas,
  or writing code against this package.
---

# py-xcore

`py_xcore` exposes two clients:

| Class | Use it for |
|---|---|
| `XcoreClient(base_url, api_key=None)` | the xcore service; refuses requests on which the service silently loses data; `api_key` is needed for writes only |
| `SdmxClient(base_url, api_version=..., data_format=..., validate=...)` | any conforming SDMX-REST 2.x service |

Both are context managers. Methods, all synchronous:

| Method | Returns |
|---|---|
| `get_dataflows(agency="*")` | `list[pysdmx.model.Dataflow]` |
| `get_dataflow(agency, resource_id, version=None)` | `Dataflow` |
| `get_data_structure(agency, resource_id, version=None)` | `DataStructureDefinition` |
| `get_codelist(agency, resource_id, version=None)` | `Codelist` |
| `get_schema(agency, resource_id, version=None)` | `Schema` (dataflow context, cached) |
| `get_structures(artefact_type, agency="*", resource_id="*", version=None, *, references="none", detail="full")` | `StructureMessage` |
| `get_availability(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, component_id, mode)` | `pysdmx.model.AvailabilityConstraint`: `obs_count`, and `cube_region.key_values` with the `values` or `time_range` per component |
| `get_data(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, as_of, first_n_observations, last_n_observations, attributes, measures, limit, offset)` | `pysdmx.io.pd.PandasDataset` (`.data` is the DataFrame) |
| `submit_structures(artefacts)` | `SubmissionReceipt`; `POST /structure` with any pysdmx maintainable artefacts |
| `replace_structure(artefact)` | `SubmissionReceipt`; `PUT` on the artefact's own path (`POST` on xcore) |
| `delete_structure(artefact_type, agency, resource_id, version)` | `SubmissionReceipt`; `DELETE`, every argument exact |

Rules that hold on every call: `version=None` means the service's latest;
`filters` keys must be component ids of the dataflow; `key` covers the non-time
dimensions only; time is filtered with `start_period` / `end_period`;
`updated_after` and `as_of` must be timezone-aware; `limit >= 1`, `offset >= 0`.
`as_of` returns the data as it stood at that instant (SDMX-REST 2.2 or later;
on xcore an instant before the first publication is `ServiceNotFoundError`).
A key part or a filter value that is not a code of its component raises
`UnknownCodeError` (a `QueryError`; `.component` and `.codes` say which), so
an empty `.data` always means a valid query with no data. Filter values that
start with an SDMX operator (`ne:`, `sw:`, ...) are not checked.
Validation
failures are `QueryError`, a `ValueError` (the refused request was not sent,
though the dataflow's structure may have been read; a write refused for
its artefacts is a plain `ValueError`); service failures are
`ServiceError` subclasses (`ServiceNotFoundError`, `ServiceBadRequestError` and
its `ServiceUnauthorizedError` / `ServiceForbiddenError` / `ServiceConflictError`
for 401 / 403 / 409, `ServicePartialSuccessError` for a 207,
`ServiceNotImplementedError`, `ServiceInternalError`, `ServiceUnavailableError`)
carrying `status_code`, `url` and `server_message`, and also subclassing
`pysdmx.errors`. Both branches are `PyXcoreError`: catch that for every expected
failure of a read.

Writes: each is sent once, never retried or redirected. A DSD component coded by
a codelist must set `local_enum_ref` (pysdmx ignores `local_codes` on write,
P-17). `XcoreClient` sends the key as `x-api-key` on writes only, labels
submissions `application/json` (D-65), and refuses `is_partial=True` item
schemes. The gateway refuses `PUT` and `DELETE` (D-63), so on xcore
`replace_structure` reads the artefact (absent: `ServiceNotFoundError`, nothing
written) and submits it by `POST`, which replaces it; `delete_structure` raises
`ServiceForbiddenError` until the gateway is fixed. **There is no data write
method**: xcore is not yet configured to load or update data through its API, so
dataset create, update and delete helpers come later.

`XcoreClient` additionally rejects: version `+` and `all`; `offset` without
`limit`; `attributes` other than `all`/`dsd`; `measures` other than `all`;
`TIME_PERIOD` inside `filters`; `updated_after` on `get_availability`. Each rule
answers an entry in `docs/api/DEVIATIONS.md`.

## The upstream API and the registers

- `docs/api/openapi.yaml`, `docs/api/DEVIATIONS.md`, `docs/api/examples/`:
  the as-built description of the xcore service and its 65 deviations.
  **Read `DEVIATIONS.md` before extending the client.**
- `docs/upstream/pysdmx-issues.md`: pysdmx defects the client works around.
- `docs/upstream/workarounds.md`: every workaround, where it lives, and what
  retires it. Markers in code read `# WORKAROUND(<id>): ...`.

## Conventions worth knowing

- The package ships `py.typed`; pysdmx types are re-exported from `py_xcore`.
- `py_xcore.__version__` reports the installed version.
- Data travels as SDMX-CSV because pysdmx has no SDMX-JSON data reader (P-01).
