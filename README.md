# Py xcore

[![CI](https://github.com/tonyfujs/py-xcore/actions/workflows/ci.yml/badge.svg)](https://github.com/tonyfujs/py-xcore/actions/workflows/ci.yml)
[![Docs](https://github.com/tonyfujs/py-xcore/actions/workflows/docs.yml/badge.svg)](https://tonyfujs.github.io/py-xcore/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Python client to the SDMX xcore API

> [!NOTE]
> This project was generated from
> [WB-DECIS/pypackage-template](https://github.com/WB-DECIS/pypackage-template).
> See **TEMPLATE-NEXT-STEPS.md** for the remaining setup, then delete it.

## Installation

```bash
pip install git+https://github.com/tonyfujs/py-xcore.git
```

To install one release rather than the newest commit, name its tag. No Git is
needed for the zip form:

```bash
pip install "https://github.com/tonyfujs/py-xcore/archive/refs/tags/v0.7.0.zip"
```

## Usage

```python
from py_xcore import XcoreClient

with XcoreClient("https://idpms-qa.worldbank.org/disseminate/sdmx") as client:
    dataset = client.get_data(
        "WB.DEC",
        "DF_WDI_POPULATION",
        "1.0",
        key="KEN.POP._T._T._T.PS.A",  # Kenya, total population
        start_period="2015",
    )

dataset.data.head()
```

`XcoreClient` is the profile for the xcore service; `SdmxClient` targets any
conforming SDMX-REST 2.x service. See the [quick start](https://tonyfujs.github.io/py-xcore/user-guide/quick-start.html).

### Maintaining structures

Reads are anonymous. With the instance's API key, `XcoreClient` also creates,
replaces and deletes structural artefacts, built as pysdmx objects:

```python
import os

from pysdmx.model import Code, Codelist
from py_xcore import XcoreClient

areas = Codelist(
    id="CL_AREA",
    agency="MY_SANDBOX",
    version="1.0.0-draft",
    name="Areas",
    items=[Code(id="X", name="Area X")],
)
with XcoreClient(
    "https://idpms-qa.worldbank.org/disseminate/sdmx",
    api_key=os.environ["XCORE_TOKEN"],
) as client:
    client.submit_structures([areas])  # POST /structure
    client.replace_structure(areas)  # by POST on xcore (D-63)
    client.delete_structure("codelist", "MY_SANDBOX", "CL_AREA", "1.0.0-draft")
```

The gateway in front of xcore refuses `PUT` and `DELETE` whatever the
credentials (`D-63`). `replace_structure` works around it: it checks that the
artefact exists, then submits it by `POST`, which xcore treats as a replacement.
`delete_structure` raises `ServiceForbiddenError` until the gateway is fixed.
See [Maintaining structures](https://tonyfujs.github.io/py-xcore/user-guide/maintaining-structures.html).

Dataset writes are not available yet. xcore is not yet configured to load or
update data through its API (`POST /data/…` answers `400 Unknown method: post for
service: dataV3`, observed 2026-11-12), so `py_xcore` has no method to create,
update or delete datasets. Those helpers will be added once the service supports
data loads.

## Documentation

Full documentation, including the API reference, is at
<https://tonyfujs.github.io/py-xcore/>.

The site also publishes `llms.txt` and `llms-full.txt` for AI agents.

## Roadmap

[docs/roadmap.md](docs/roadmap.md) proposes how py-xcore grows from an SDMX client into
analyst-level workflows — hierarchies, aggregation with coverage, reconciliation, validated
output, publishing — measured gap by gap against two runnable pipelines.

## Browsing and testing the upstream API

The service this package wraps is a deployment of the sxs SDMX server, whose
vendor documents the product ([sxs guide](https://sxs.dbmx.io/guide/)) but not
how this deployment behaves. [`docs/api/`](docs/api/) is that description,
reconstructed by probing — an OpenAPI 3.1 description of what the service
**actually does**, plus a register of 65 numbered deviations from SDMX 3.0. It
covers the service's v3 API (SDMX 3.0), the only one this package uses.

### Browse it, and fire requests from it

```bash
make api-docs               # Swagger UI on http://127.0.0.1:8080/viewer/
make api-docs PORT=8090     # if 8080 is taken
```

The first run downloads Swagger UI (pinned and checksum-verified) into a
gitignored cache; later runs start straight away. `make openapi` validates the
same description offline, and is part of `make check`.

The QA instance publishes three dataflows, and reading them needs no
authentication; writing needs an API key sent as `x-api-key`. The API
description was probed against `TN1` / `MILLED_RICE` / `1.0` — 97 observations,
key order `REF_AREA.UNIT_MEASURE.FREQ` — when it was the only one, and its
examples still use it.

"Try it out" works: the service sends `Access-Control-Allow-Origin: *` and
answers CORS preflights, so browser requests are not blocked. You do need to be
on a network that can reach the service — when it is unreachable, every path
returns `404`, including the host root.

### Test the documented deviations by hand

```bash
make insomnia               # regenerate the collection (it is committed already)
```

Import `docs/api/insomnia/py-xcore-deviations.insomnia_v4.json` into
[Insomnia](https://insomnia.rest/). Every deviation in
[`docs/api/DEVIATIONS.md`](docs/api/DEVIATIONS.md) appears as a request — most as
a **control/deviation pair**, so you can see the correct response and the wrong
one side by side. Folders are ordered by severity, with the seven that return
wrong data under a `200` first.

Run folder `0 — baseline` first. If those fail you cannot reach the service, and
no other result in the collection means anything.

### Walk the basic workflows

Import `docs/api/insomnia/py-xcore-workflows.insomnia_v5.yaml` (in Insomnia:
**Import**, then **File**) for five everyday workflows, one folder each, run top
to bottom. Import that file only: the `workflow-*` files in
`docs/api/examples/publish/` are request bodies the collection already holds, and
Insomnia rejects them as an unknown format. The workflows are:

1. list the dataflows;
2. fetch one with its parents and descendants;
3. fetch its data;
4. update a codelist;
5. update a dataset.

Pick the xcore instance from Insomnia's environment menu: **DEV**, **QA** (selected
on import) or **PROD**. Each holds its own root URL (`base_url`) and API key
(`token`), so the same request goes to whichever instance you pick, with that
instance's key. PROD's URL is committed empty, because it is not known yet:
paste it into the PROD environment. The collection has no runtime guard, so with
PROD selected every request goes to PROD, writes included. The `flow_agency`,
`flow_id` and `flow_version` variables pick the dataflow. They are shared in the Base
Environment, and the tests read them when they run.

Folders 1–3 need no key and pass today on QA and DEV. Folders 4–5 write, only
ever to the sandbox agency, and need your xcore API key in the instance's
`token` variable: every write sends it as the `x-api-key` header, the scheme the
service reads. Never send it as `Authorization: Bearer`, which the service
answers with `500` (`D-62`). Their creates succeed, but their replaces and
deletes fail on today's service by design (`D-63`) and turn green when the
gateway is fixed; until then, what they create stays in the sandbox. The data
writes in folder 5 are a best guess, because SDMX-REST defines no data-write API,
and fail today.
The source is [`docs/api/workflows.yaml`](docs/api/workflows.yaml).

`make contract` asserts the same behaviours from Python, and also needs network.
`make contract-write` replays the writes, the client's own included
(`tests/test_client_write_live.py`), inside the sandbox agency only; it needs your
key in `XCORE_TOKEN`.

## Development

```bash
uv sync --all-groups        # install everything
make install                # also wires up the git hooks
make check                  # lint + typecheck + OpenAPI validation + tests with coverage
```

Commit messages must follow [Conventional Commits](https://www.conventionalcommits.org/) —
they drive automated versioning and the changelog. A `commit-msg` hook enforces this.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full workflow and
[RELEASING.md](RELEASING.md) for how releases are cut.

## Repository home

The official home of py-xcore is **<https://github.com/tonyfujs/py-xcore>**. The
code, the issues, the releases and their tags live there, and the package
metadata, the badges and the documentation links all point to it.

Published release tags (`v0.7.0` and later) and their release files stay public
and are never moved or deleted, so an address such as
`https://github.com/tonyfujs/py-xcore/archive/refs/tags/v0.7.0.zip` always
serves the same code. If the repository ever moves to another owner, it moves
by a GitHub transfer, which keeps the old addresses redirecting, and the move
is announced in an issue here first. See [RELEASING.md](RELEASING.md).

## License

MIT. See [LICENSE](LICENSE).
