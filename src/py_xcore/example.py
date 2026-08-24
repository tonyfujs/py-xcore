"""Example module — DELETE ME.

This exists so that a freshly generated project is green end to end on minute
one: it gives ruff something to lint, mypy something to check, pytest something
to cover, hatchling something to package, and great-docs a non-empty API
reference to render.

When you replace it with real code, see TEMPLATE-NEXT-STEPS.md for the list of
files that reference these functions by name.
"""

from collections.abc import Iterable

DEFAULT_GREETING = "Hello"


def greet(name: str, greeting: str = DEFAULT_GREETING) -> str:
    """Build a greeting for ``name``.

    Args:
        name: Person or thing to greet. Leading and trailing whitespace is
            stripped.
        greeting: Salutation to use.

    Returns:
        The formatted greeting, e.g. ``"Hello, world!"``.

    Raises:
        ValueError: If ``name`` is empty or only whitespace.
    """
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("name must not be empty")
    return f"{greeting}, {cleaned}!"


def summarise_lengths(items: Iterable[str]) -> dict[str, int]:
    """Map each item to its character count.

    Args:
        items: Strings to measure. Consumed once, so a generator is fine.

    Returns:
        A mapping of item to length, preserving first-seen order. Duplicate
        items collapse to a single entry.
    """
    return {item: len(item) for item in items}


def parse_names(raw: object) -> list[str]:
    """Validate an untrusted payload as a list of names.

    The boundary-validation pattern: data that arrives without types — a JSON
    body, a CSV cell, a config value — is annotated ``object``, because that
    is what it honestly is, then narrowed with ``isinstance``. Inside the
    package, annotations are trusted (mypy verifies every internal call), so
    runtime guards belong only here at the boundary, where the annotation
    itself says the type is unknown. See the typing notes in CONTRIBUTING.md.

    Args:
        raw: Untrusted value expected to be a list of strings.

    Returns:
        A new list containing the validated names.

    Raises:
        TypeError: If ``raw`` is not a list, or an element is not a string.
        ValueError: If the list is empty.
    """
    if not isinstance(raw, list):
        raise TypeError(f"expected a list of names, got {type(raw).__name__}")
    names: list[str] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str):
            raise TypeError(f"names[{index}] must be a str, got {type(item).__name__}")
        names.append(item)
    if not names:
        raise ValueError("names must not be empty")
    return names
