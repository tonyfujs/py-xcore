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
from py_xcore import greet

greet("world")
# 'Hello, world!'
```

## Documentation

Full documentation, including the API reference, is at
<https://wb-decis.github.io/py-xcore/>.

The site also publishes `llms.txt` and `llms-full.txt` for AI agents.

## Development

```bash
uv sync --all-groups        # install everything
make install                # also wires up the git hooks
make check                  # lint + typecheck + tests with coverage
```

Commit messages must follow [Conventional Commits](https://www.conventionalcommits.org/) —
they drive automated versioning and the changelog. A `commit-msg` hook enforces this.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full workflow and
[RELEASING.md](RELEASING.md) for how releases are cut.

## License

MIT. See [LICENSE](LICENSE).
