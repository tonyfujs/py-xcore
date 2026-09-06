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
