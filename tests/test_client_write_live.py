"""Live write contract for the py_xcore client, against QA's sandbox agency.

Every test here writes to QA, so all of them are marked ``integration`` and
``writes``: only ``make contract-write`` runs them, and they skip unless
``XCORE_TOKEN`` holds the API key. ``make contract`` and CI never select them.

The client under test sends through :func:`guarded_client`, whose request hook
passes every write through ``scripts/_sandbox.check_write``, so nothing here
can touch an agency other than the sandbox. Each write's outcome is appended to
``.probe-evidence/client-writes-<date>.jsonl`` (gitignored), the record to copy
into ``docs/api/`` afterwards; the key never reaches it.

The tests use the artefacts of workflows 4 and 5 (``docs/api/workflows.yaml``),
so they add nothing to the sandbox that those workflows do not. While ``D-63``
stands, nothing they store can be deleted again.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pysdmx.model import Codelist

from py_xcore.client import XcoreClient
from py_xcore.errors import (
    ServiceForbiddenError,
    ServiceNotFoundError,
    ServiceUnauthorizedError,
)
from tests.fixtures.fxtr_live_writes import EVIDENCE_DIR, SANDBOX, guarded_client
from tests.fixtures.fxtr_openapi import QA_BASE_URL
from tests.fixtures.fxtr_structures import (
    DRAFT,
    workflow_codelist,
    workflow_codelist_replacement,
    workflow_structures,
)

#: Where the API key comes from, as for the probe runner.
CREDENTIAL_ENV: str = "XCORE_TOKEN"

#: A key the service cannot have issued.
WRONG_KEY: str = "pyxcore-deliberately-wrong-key"

#: Why delete cannot succeed today.
GATEWAY_BLOCK: str = (
    "D-63: the gateway answers DELETE under /structure with an HTML 403, "
    "whatever the credentials; when this passes, the gateway was fixed"
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.writes,
    pytest.mark.skipif(
        not os.environ.get(CREDENTIAL_ENV), reason=f"needs {CREDENTIAL_ENV}"
    ),
]


@pytest.fixture
def evidence() -> Path:
    """Today's evidence file for client writes."""
    return EVIDENCE_DIR / f"client-writes-{datetime.now(UTC):%Y-%m-%d}.jsonl"


@pytest.fixture
def writer(evidence: Path) -> Iterator[XcoreClient]:
    """A keyed client whose every write is guarded and recorded."""
    with (
        guarded_client(evidence) as http_client,
        XcoreClient(
            QA_BASE_URL, http_client=http_client, api_key=os.environ[CREDENTIAL_ENV]
        ) as client,
    ):
        yield client


@pytest.fixture
def reader() -> Iterator[XcoreClient]:
    """An anonymous client, to read back what was written."""
    with XcoreClient(QA_BASE_URL) as client:
        yield client


class TestAuthentication:
    def test_a_wrong_key_is_refused(self, evidence: Path) -> None:
        with (
            guarded_client(evidence) as http_client,
            XcoreClient(
                QA_BASE_URL, http_client=http_client, api_key=WRONG_KEY
            ) as client,
            pytest.raises(ServiceUnauthorizedError),
        ):
            client.submit_structures([workflow_codelist()])


class TestSubmitStructures:
    def test_a_codelist_is_stored(self, writer: XcoreClient) -> None:
        receipt = writer.submit_structures([workflow_codelist()])
        assert receipt.status_code in (200, 201)

    def test_a_stored_codelist_reads_back(
        self, writer: XcoreClient, reader: XcoreClient
    ) -> None:
        writer.submit_structures([workflow_codelist()])
        codelist = reader.get_codelist(SANDBOX, "WF_CODELIST", DRAFT)
        assert [(code.id, code.name) for code in codelist] == [
            ("A", "Alpha"),
            ("B", "Beta"),
        ]

    def test_a_second_submission_replaces_the_codelist(
        self, writer: XcoreClient, reader: XcoreClient
    ) -> None:
        # SDMX-REST lets a POST replace an artefact. If xcore does, replace on
        # xcore can go by POST until D-63 is fixed.
        writer.submit_structures([workflow_codelist()])
        writer.submit_structures([workflow_codelist_replacement()])
        codelist = reader.get_codelist(SANDBOX, "WF_CODELIST", DRAFT)
        assert [(code.id, code.name) for code in codelist] == [
            ("A", "Alpha (replaced)"),
            ("B", "Beta"),
            ("C", "Gamma"),
        ]

    def test_a_second_submission_drops_the_codes_it_omits(
        self, writer: XcoreClient, reader: XcoreClient
    ) -> None:
        # The test above cannot tell a replacement from a merge: its second
        # codelist holds every code of the first. This one drops code C, which
        # a merge would keep. It ends with the codelist as workflow 4 creates it.
        writer.submit_structures([workflow_codelist_replacement()])
        writer.submit_structures([workflow_codelist()])
        codelist = reader.get_codelist(SANDBOX, "WF_CODELIST", DRAFT)
        assert [(code.id, code.name) for code in codelist] == [
            ("A", "Alpha"),
            ("B", "Beta"),
        ]

    def test_the_dataset_structures_resolve_as_a_schema(
        self, writer: XcoreClient, reader: XcoreClient
    ) -> None:
        writer.submit_structures(workflow_structures())
        schema = reader.get_schema(SANDBOX, "DF_WF", DRAFT)
        assert [component.id for component in schema.components.dimensions] == [
            "REF_AREA",
            "TIME_PERIOD",
        ]


class TestReplaceStructure:
    # On xcore a replacement goes by POST (D-63); tests/test_openapi_write_
    # contract.py keeps a raw PUT that notices when the gateway is fixed.

    def test_a_codelist_is_replaced(
        self, writer: XcoreClient, reader: XcoreClient
    ) -> None:
        writer.submit_structures([workflow_codelist()])
        writer.replace_structure(workflow_codelist_replacement())
        codelist = reader.get_codelist(SANDBOX, "WF_CODELIST", DRAFT)
        assert [code.id for code in codelist] == ["A", "B", "C"]

    def test_an_absent_artefact_is_not_created(self, writer: XcoreClient) -> None:
        absent = Codelist(
            id="PROBE_AUTH_ABSENT", agency=SANDBOX, version=DRAFT, name="X"
        )
        with pytest.raises(ServiceNotFoundError, match="nothing to replace"):
            writer.replace_structure(absent)


class TestGatewayBlocks:
    @pytest.mark.xfail(strict=True, raises=ServiceForbiddenError, reason=GATEWAY_BLOCK)
    def test_a_codelist_is_deleted(self, writer: XcoreClient) -> None:
        writer.submit_structures([workflow_codelist()])
        writer.delete_structure("codelist", SANDBOX, "WF_CODELIST", DRAFT)

    def test_the_gateway_block_is_reported_by_its_title(
        self, writer: XcoreClient
    ) -> None:
        # The parser meets the real page here, not the stand-in of the unit
        # tests. The comparison is reduced to a bool first, so that a failure
        # cannot print the page: it embeds the caller's IP address.
        with pytest.raises(ServiceForbiddenError) as info:
            writer.delete_structure("codelist", SANDBOX, "PROBE_AUTH_ABSENT", DRAFT)
        reduced = info.value.server_message == "Request Blocked by WAF"
        assert reduced, "the gateway page was not reduced to its title"
