"""Shared pytest fixtures.

Fixtures live here directly rather than being registered via ``pytest_plugins``.
pytest only permits ``pytest_plugins`` in the *top-level* (rootdir) conftest —
putting it in ``tests/conftest.py`` relies on confcutdir resolution and is
version-dependent. If this suite grows large enough to want separate fixture
modules, import them here (as below) or move ``pytest_plugins`` to a conftest.py
at the repository root.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from pysdmx.model import Schema

from py_xcore import _decode
from py_xcore.client import SdmxClient, XcoreClient
from tests.fixtures.fxtr_client import BASE_URL, FakeService, descendants_message
from tests.fixtures.fxtr_example import SAMPLE_WORDS
from tests.fixtures.fxtr_openapi import load_spec


@pytest.fixture
def sample_words() -> list[str]:
    """Small, mutable word list for tests that need one.

    Function-scoped on purpose: mutable test data must never be shared between
    tests, no matter how cheap it is to build.
    """
    return list(SAMPLE_WORDS)


@pytest.fixture(scope="session")
def openapi_spec() -> dict[str, Any]:
    """The as-built xcore OpenAPI description, parsed once.

    Session-scoped because it is genuinely expensive to parse and every consumer
    treats it as read-only. Nothing in the suite mutates it; if a test ever needs
    to, it must copy first.
    """
    return load_spec()


@pytest.fixture
def schema() -> Schema:
    """The dataflow-context schema of ``TN1:MILLED_RICE(1.0)``.

    Built from the captured ``references=all`` payload; cheap enough to rebuild
    per test.
    """
    message = _decode.read_structures(descendants_message(), validate=False)
    return _decode.dataflow_schema(message)[1]


@pytest.fixture
def fake_service() -> FakeService:
    """A fresh fake service per test: it records requests, so never shared."""
    return FakeService()


@pytest.fixture
def sdmx_client(fake_service: FakeService) -> Iterator[SdmxClient]:
    """A generic client wired to the fake service, closed after the test."""
    http_client = fake_service.client()
    with SdmxClient(BASE_URL, http_client=http_client) as client:
        yield client
    http_client.close()


@pytest.fixture
def xcore_client(fake_service: FakeService) -> Iterator[XcoreClient]:
    """An xcore-profile client wired to the fake service, closed after the test."""
    http_client = fake_service.client()
    with XcoreClient(BASE_URL, http_client=http_client) as client:
        yield client
    http_client.close()
