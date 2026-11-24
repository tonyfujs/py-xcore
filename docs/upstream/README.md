# Upstream issues and client workarounds

`py_xcore` sits on two things it does not control: the xcore SDMX service and
the `pysdmx` package. Both have defects that the client must work around today.
This directory keeps those workarounds honest: every one is traceable to a
documented upstream problem, and every upstream problem is written up well
enough to file as a ticket.

| File | What it holds |
|---|---|
| [`../api/DEVIATIONS.md`](../api/DEVIATIONS.md) | The xcore service's deviations from SDMX 3.0, ids `D-nn`. Ticket material for the service team. |
| [`pysdmx-issues.md`](./pysdmx-issues.md) | Defects and gaps in `pysdmx`, ids `P-nn`, each with an offline reproduction. Ticket material for `bis-med-it/pysdmx`. |
| [`workarounds.md`](./workarounds.md) | Every workaround the client carries, which upstream id it answers, where it lives, and the condition under which it is deleted. |

## Marking a workaround in code

Every workaround in `src/` carries a marker comment on the line above it:

```python
# WORKAROUND(D-14): offset without limit returns nothing on xcore.
if offset is not None and limit is None:
    raise ValueError(...)
```

The id must exist in one of the two registers, and every row of
`workarounds.md` that names a code location must have at least one marker.
`tests/test_workarounds.py` enforces both directions, the same way
`tests/test_openapi_contract.py` ties `D-nn` ids to the OpenAPI description.

`grep -rn "WORKAROUND(" src/` therefore lists the complete debt at any time.

## Noticing that upstream changed

CI installs the pysdmx named in `uv.lock`, so on its own it never meets a newer
release. `make drift` runs the unit tests against the newest one, and
`upstream-drift.yml` does so every week. The canaries in `tests/` call pysdmx
directly on the payload that triggers a defect, so a red drift run names the
register entry to re-check: either pysdmx fixed something a workaround answers,
or it changed behaviour the client relies on.

## Retiring a workaround

1. Confirm the upstream fix against the version that ships it (a new pysdmx
   release, or a re-probe of the service documented in `DEVIATIONS.md`). Run the
   entry's reproduction; reading the changelog is not confirmation.
2. Delete the code and its marker; delete or invert the tests that exercised it.
3. Move the row in `workarounds.md` to the "Retired" table with the version or
   date that made it unnecessary.

## Filing an issue

Each `P-nn` entry is written in the order a maintainer needs: title, version,
reproduction, observed, expected with the normative reference, impact. Copy the
entry verbatim; the reproductions run offline against the payloads in
`docs/api/examples/`. For `D-nn` entries, `DEVIATIONS.md` already quotes the
exact request and response.
