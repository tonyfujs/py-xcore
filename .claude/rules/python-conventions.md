# Python Conventions

## Function Design

- Single responsibility: each function does one thing well.
- Explicit return type annotations on everything, public and private. mypy runs
  `--strict`, so an unannotated function is a build failure.
- Prefer specific exceptions (`ValueError`, `TypeError`) over generic `Exception`.
- Keep signatures narrow. Avoid `**kwargs` unless you are wrapping an external
  API whose parameters you must pass through.
- Validate inputs at public API boundaries with messages that say what was wrong
  and what was expected — not just "invalid input".

## Typing

- Modern syntax only: `list[str]`, `dict[str, int]`, `X | None`. Never
  `typing.List` or `typing.Optional` — ruff's `UP` rules will flag them.
- Do not add `# type: ignore` to silence a real problem. If an ignore is
  genuinely necessary (an untyped third party), scope it narrowly and add a
  comment saying why.
- Prefer types from the libraries you depend on over re-declaring equivalents.
- The package ships `py.typed`, so annotations are part of the public contract. A
  wrong annotation breaks downstream users' type checking — treat it as a bug.

### Static checking vs runtime validation

They answer different questions, and one does not replace the other:

- mypy answers *"are our annotations consistent?"* — it verifies every call
  inside the package, and protects downstream callers who type-check. It knows
  nothing about the values that actually arrive at runtime.
- Runtime validation answers *"is this untrusted value what we assumed?"* — a
  decoded JSON body, a CSV cell, a config entry. No type checker can see those.
- At a boundary, annotate what you actually hold — `object`, not the type you
  hope for — then narrow with `isinstance` and raise a specific exception
  naming where the value came from and the type actually found.
  `keep_structure_arrays` and `repair_availability` in `py_xcore/_decode.py`
  are the shipped pattern: each holds a decoded JSON value as `object` and
  narrows it step by step before touching it. Both rewrite a message on its
  way to pysdmx, so where the shape is not the one they act on they hand the
  body on unchanged and leave the error to the reader.
- Never `isinstance`-guard a parameter that is already precisely annotated:
  `warn_unreachable` flags the guard body as dead code, and it is right — such
  a guard distrusts your own annotation. Either the annotation is wrong (fix
  it) or the value is untrusted (annotate it `object`).

## Naming

- Functions: `snake_case` verbs — `fetch_schema`, `validate_dataset`.
- Private helpers: leading underscore, and absent from `__all__`.
- Constants: `UPPER_SNAKE_CASE`.
- Predicates: prefix `is_` or `has_`.

## Documentation

- Google-style docstrings on all public functions (ruff `D` rules enforce the
  shape; only you can enforce the accuracy).
- Include a one-line summary, then `Args:`, `Returns:`, `Raises:` as applicable.
  If the function raises, document it — callers cannot see it otherwise.
- Trivial private helpers whose name says everything may omit a docstring.
- When you change a signature, change its docstring in the same edit.

## Error Handling

- Do not catch an exception only to re-raise it unchanged.
- Do not swallow errors to keep going. If data is being dropped or coerced, the
  caller needs to know — raise, or log a warning unconditionally.
- Never use a bare `except:`.

## Data Conventions

- Return new objects rather than mutating arguments in place. If you take a
  mutable argument and need to change it, copy it first.
- Module-level constants for magic values, annotated with their type.

## Imports

- Grouped stdlib → third-party → first-party, enforced by ruff's `I` rules.
- Explicit imports only; never `from module import *`.
- Keep the public surface in `__init__.py`'s `__all__` sorted and accurate.

## Logging

- `logger = logging.getLogger(__name__)` at module scope.
- Lazy `%s` interpolation: `logger.info("Dropped %d rows", n)` — not f-strings.
- Never call `logging.basicConfig()` in library code; that is the application's
  decision.
- No `print()` in `src/` — ruff's `T20` rules will reject it.
