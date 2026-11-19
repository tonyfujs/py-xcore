"""Shared pytest fixtures.

Fixtures live here directly rather than being registered via ``pytest_plugins``.
pytest only permits ``pytest_plugins`` in the *top-level* (rootdir) conftest —
putting it in ``tests/conftest.py`` relies on confcutdir resolution and is
version-dependent. If this suite grows large enough to want separate fixture
modules, import them here (as below) or move ``pytest_plugins`` to a conftest.py
at the repository root.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pysdmx.model import Schema

from _probe_manifest import Response
from py_xcore import _decode
from py_xcore.client import SdmxClient, XcoreClient
from tests.fixtures.fxtr_client import (
    BASE_URL,
    FAKE_API_KEY,
    FakeService,
    descendants_message,
)
from tests.fixtures.fxtr_openapi import load_spec
from tests.fixtures.fxtr_probes import (
    AVAILABILITY_URL,
    CODELIST_BODY,
    CODELIST_FILE,
    CSV,
    example_response,
)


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


@pytest.fixture
def keyed_xcore_client(fake_service: FakeService) -> Iterator[XcoreClient]:
    """An xcore-profile client holding the fake key, which the fake requires."""
    fake_service.required_key = FAKE_API_KEY
    http_client = fake_service.client()
    with XcoreClient(BASE_URL, http_client=http_client, api_key=FAKE_API_KEY) as client:
        yield client
    http_client.close()


# Probe-runner fixtures. Function-scoped: a Response caches its parsed body, so
# sharing one between tests would let one test's parse leak into another.


@pytest.fixture
def flat_response() -> Response:
    """The captured flat (AllDimensions) data message: 97 observations."""
    return example_response("data-flat.json")


@pytest.fixture
def series_response() -> Response:
    """The captured time-series data message: 26 series, 97 observations."""
    return example_response("data-series.json")


@pytest.fixture
def csv_response() -> Response:
    """The captured SDMX-CSV rendering of the same 97 observations."""
    return example_response("data.csv", content_type=CSV)


@pytest.fixture
def malformed_response() -> Response:
    """The captured 406 body that is not valid JSON (D-21)."""
    return example_response("error-malformed.txt", status=406)


@pytest.fixture
def empty_availability_response() -> Response:
    """The captured empty availability result, schema-invalid (D-49)."""
    return example_response("availability-empty.json", url=AVAILABILITY_URL)


@pytest.fixture
def publish_dir(tmp_path: Path) -> Path:
    """A stand-in for docs/api/examples/publish holding the codelist body.

    Function-scoped: tests may add files to it.
    """
    (tmp_path / CODELIST_FILE).write_text(CODELIST_BODY, encoding="utf-8", newline="\n")
    return tmp_path
