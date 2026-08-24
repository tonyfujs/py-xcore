---
name: py-xcore
description: >-
  Python client to the SDMX xcore API Use when working with py-xcore: calling its
  public API, or writing code against it.
---

# py-xcore

Python client to the SDMX xcore API

<!--
DELETE-ME: this file documents the placeholder example module. Rewrite it for
your own API.

great-docs auto-discovers SKILL.md from the repository root and publishes it with
the site, so consumers' AI agents get accurate, curated usage guidance instead of
inferring your API from its name. Keep it short and example-led — it is read by
agents, not browsed by people.
-->

## Installation

```bash
pip install git+https://github.com/WB-DECIS/py-xcore.git
```

## Public API

Everything is re-exported from the top-level `py_xcore` package.

### `greet(name, greeting="Hello") -> str`

Formats a salutation. Strips surrounding whitespace from `name`. Raises
`ValueError` if `name` is empty or whitespace-only.

```python
from py_xcore import greet

greet("world")  # 'Hello, world!'
greet("world", greeting="Hei")  # 'Hei, world!'
```

### `summarise_lengths(items) -> dict[str, int]`

Maps each string in `items` to its length, preserving first-seen order.
Accepts any iterable and consumes it once, so generators are fine. Duplicate
items collapse to one entry.

```python
from py_xcore import summarise_lengths

summarise_lengths(["alpha", "be"])  # {'alpha': 5, 'be': 2}
```

### `parse_names(raw) -> list[str]`

Validates an untrusted payload (a decoded JSON body, a config value) as a list
of strings and returns a new list. Raises `TypeError` naming the offending
index and actual type if `raw` is not a list or an element is not a string;
raises `ValueError` if the list is empty.

```python
from py_xcore import parse_names

parse_names(["ada", "grace"])  # ['ada', 'grace']
parse_names(["ada", 1])  # TypeError: names[1] must be a str, got int
```

## Conventions worth knowing

- The package ships `py.typed`, so type checkers use its annotations directly.
- `py_xcore.__version__` reports the installed version.
- Errors are raised as specific built-in exceptions (`ValueError`, `TypeError`),
  never bare `Exception`.
