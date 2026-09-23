# Py xcore

[![CI](https://github.com/WB-DECIS/py-xcore/actions/workflows/ci.yml/badge.svg)](https://github.com/WB-DECIS/py-xcore/actions/workflows/ci.yml)
[![Docs](https://github.com/WB-DECIS/py-xcore/actions/workflows/docs.yml/badge.svg)](https://wb-decis.github.io/py-xcore/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Python client to the SDMX xcore API

> [!NOTE]
> This project was generated from
> [WB-DECIS/pypackage-template](https://github.com/WB-DECIS/pypackage-template).
> See **TEMPLATE-NEXT-STEPS.md** for the remaining setup, then delete it.

## Installation

```bash
pip install git+https://github.com/WB-DECIS/py-xcore.git
```

## Usage

```python
from py_xcore import XcoreClient

with XcoreClient("https://idpms-qa.worldbank.org/disseminate/sdmx") as client:
    dataset = client.get_data("TN1", "MILLED_RICE", "1.0")

dataset.data.head()
```

`XcoreClient` is the profile for the xcore service; `SdmxClient` targets any
conforming SDMX-REST 2.x service. See the [quick start](https://wb-decis.github.io/py-xcore/user-guide/quick-start.html).

## Documentation

Full documentation, including the API reference, is at
<https://wb-decis.github.io/py-xcore/>.

The site also publishes `llms.txt` and `llms-full.txt` for AI agents.

## Browsing the upstream API description

The service this package wraps ships no documentation of its own.
[`docs/api/`](docs/api/) is that documentation, reconstructed by probing — an
OpenAPI 3.1 description of what the service **actually does**, plus a register of
51 numbered deviations from SDMX 3.0.

```bash
make api-docs               # Swagger UI on http://127.0.0.1:8080/viewer/
make api-docs PORT=8090     # if 8080 is taken
```

The first run downloads Swagger UI (pinned and checksum-verified) into a
gitignored cache; later runs start straight away. `make openapi` validates the
same description offline, and is part of `make check`.

The QA instance publishes exactly one dataflow — `TN1` / `MILLED_RICE` / `1.0`,
97 observations, key order `REF_AREA.UNIT_MEASURE.FREQ` — and needs no
authentication.

"Try it out" works: the service sends `Access-Control-Allow-Origin: *` and
answers CORS preflights, so browser requests are not blocked. You do need to be
on a network that can reach the service — when it is unreachable, every path
returns `404`, including the host root.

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

The badges, package URLs and documentation links in this repository point at
**`WB-DECIS/py-xcore`**, which is the intended home. The git remote is currently a
personal fork, so until the transfer happens the badges render from a repository
that does not exist yet and the published docs live elsewhere. This is deliberate,
not drift — please do not "fix" the URLs.

## License

MIT. See [LICENSE](LICENSE).
