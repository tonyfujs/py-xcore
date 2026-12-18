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

CI installs the versions named in `uv.lock`, so on its own it never meets a
newer release. `make drift` runs the unit tests against the newest release of
every runtime dependency that `pyproject.toml` allows (pysdmx, and pandas,
pyarrow, numpy, msgspec and httpx with it), and `upstream-drift.yml` does so
every week. The canaries in `tests/` call pysdmx directly on the payload that
triggers a defect, so a red drift run names the register entry to re-check:
either pysdmx fixed something a workaround answers, or it changed behaviour the
client relies on.

That run is also what keeps the ranges in `pyproject.toml` honest. They carry
no upper bounds, and one is added only on the evidence of a red drift run: a
release of a dependency that breaks the client. The bound goes in with the
failing test named in the commit, and comes out when the client is fixed.
Whoever needs the exact versions a release was tested with installs with that
release's `constraints.txt` instead (see `RELEASING.md`).

The same run says when `uv.lock` is behind: `scripts/report_pysdmx_drift.py`
prints a warning on the workflow run naming the locked release and the one under
test. Moving the lock is a manual step, `uv lock --upgrade-package pysdmx`,
because Dependabot does not propose it. It reads a dependency declared with
extras (`pysdmx[data,json]`) as having no current version and concludes that no
update is possible (dependabot/dependabot-core#16431). Raise the floor in
`pyproject.toml` in the same change when the client starts relying on the new
release, as it does whenever a workaround is retired.

One workaround lives outside `src/` and has its own watch. `requires-python`
stops below the first CPython release that pysdmx's dependencies cannot be
installed on (P-21). `make python-next` resolves the runtime dependencies for
that release, from wheels alone, and `upstream-drift.yml` runs it weekly as a
second job. It goes red on the day they resolve, and the register entry lists
what to change then. It also goes red if the newest release the range admits
stops resolving, which would mean the range promises an installation that
fails.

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
