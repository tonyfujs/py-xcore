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
| `XcoreClient(base_url)` | the xcore service; refuses requests on which the service silently loses data |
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
| `get_availability(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, component_id, mode)` | `Availability` |
| `get_data(agency, resource_id, version=None, *, key, filters, start_period, end_period, updated_after, first_n_observations, last_n_observations, attributes, measures, limit, offset)` | `pysdmx.io.pd.PandasDataset` (`.data` is the DataFrame) |

Rules that hold on every call: `version=None` means the service's latest;
`filters` keys must be component ids of the dataflow; `key` covers the non-time
dimensions only; time is filtered with `start_period` / `end_period`;
`updated_after` must be timezone-aware; `limit >= 1`, `offset >= 0`. Validation
failures are `ValueError`; service failures are `ServiceError` subclasses
(`ServiceNotFoundError`, `ServiceBadRequestError`, `ServiceNotImplementedError`,
`ServiceInternalError`, `ServiceUnavailableError`) carrying `status_code`,
`url` and `server_message`, and also subclassing `pysdmx.errors`.

`XcoreClient` additionally rejects: version `+` and `all`; `offset` without
`limit`; `attributes` other than `all`/`dsd`; `measures` other than `all`;
`TIME_PERIOD` inside `filters`; `updated_after` on `get_availability`. Each rule
answers an entry in `docs/api/DEVIATIONS.md`.

## The upstream API and the registers

- `docs/api/openapi.yaml`, `docs/api/DEVIATIONS.md`, `docs/api/examples/`:
  the as-built description of the xcore service and its 61 deviations.
  **Read `DEVIATIONS.md` before extending the client.**
- `docs/upstream/pysdmx-issues.md`: pysdmx defects the client works around.
- `docs/upstream/workarounds.md`: every workaround, where it lives, and what
  retires it. Markers in code read `# WORKAROUND(<id>): ...`.

## Conventions worth knowing

- The package ships `py.typed`; pysdmx types are re-exported from `py_xcore`.
- `py_xcore.__version__` reports the installed version.
- Data travels as SDMX-CSV because pysdmx has no SDMX-JSON data reader (P-01).
