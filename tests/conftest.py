"""Shared pytest fixtures.

Fixtures live here directly rather than being registered via ``pytest_plugins``.
pytest only permits ``pytest_plugins`` in the *top-level* (rootdir) conftest —
putting it in ``tests/conftest.py`` relies on confcutdir resolution and is
version-dependent. If this suite grows large enough to want separate fixture
modules, import them here (as below) or move ``pytest_plugins`` to a conftest.py
at the repository root.
"""

import pytest

from tests.fixtures.fxtr_example import SAMPLE_WORDS


@pytest.fixture
def sample_words() -> list[str]:
    """Small, mutable word list for tests that need one.

    Function-scoped on purpose: mutable test data must never be shared between
    tests, no matter how cheap it is to build.
    """
    return list(SAMPLE_WORDS)
