"""Offline tests for the guard the live write tests send through.

The live tests trust this client to keep every write inside the sandbox
agency, so the guard is proven here, against a mock transport, before any of
them can reach QA.
"""

import json
from pathlib import Path

import httpx
import pytest

from _sandbox import SandboxViolationError
from py_xcore.client import XcoreClient
from py_xcore.errors import ServiceForbiddenError
from tests.fixtures.fxtr_client import FAKE_API_KEY
from tests.fixtures.fxtr_live_writes import (
    SANDBOX,
    guarded_client,
    service_path,
)
from tests.fixtures.fxtr_openapi import QA_BASE_URL
from tests.fixtures.fxtr_structures import SANDBOX as FIXTURE_SANDBOX
from tests.fixtures.fxtr_structures import workflow_codelist

GATEWAY_PAGE = (
    b"<!DOCTYPE html><html><head><title>Request Blocked by WAF</title></head>"
    b"<body>Client IP: 203.0.113.7</body></html>"
)


class Recorder:
    """A mock transport handler that records what reaches it."""

    def __init__(self, response: httpx.Response | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.response = response or httpx.Response(201)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response


def keyed_client(http_client: httpx.Client) -> XcoreClient:
    return XcoreClient(QA_BASE_URL, http_client=http_client, api_key=FAKE_API_KEY)


class TestGuardedClient:
    def test_the_fixtures_agree_on_the_sandbox(self) -> None:
        assert SANDBOX == FIXTURE_SANDBOX

    def test_a_write_inside_the_sandbox_is_sent(self) -> None:
        recorder = Recorder()
        with guarded_client(transport=httpx.MockTransport(recorder)) as http:
            keyed_client(http).submit_structures([workflow_codelist()])
        assert [request.method for request in recorder.requests] == ["POST"]

    def test_a_write_outside_the_sandbox_is_refused_before_it_leaves(self) -> None:
        recorder = Recorder()
        with (
            guarded_client(transport=httpx.MockTransport(recorder)) as http,
            pytest.raises(SandboxViolationError),
        ):
            keyed_client(http).delete_structure("dataflow", "TN1", "MILLED_RICE", "1.0")
        assert recorder.requests == []

    def test_a_body_naming_another_agency_is_refused_before_it_leaves(self) -> None:
        recorder = Recorder()
        codelist = workflow_codelist()
        foreign = type(codelist)(
            id=codelist.id, agency="WB.DEC", version=codelist.version, name="X"
        )
        with (
            guarded_client(transport=httpx.MockTransport(recorder)) as http,
            pytest.raises(SandboxViolationError),
        ):
            keyed_client(http).submit_structures([foreign])
        assert recorder.requests == []

    def test_a_read_outside_the_sandbox_is_sent(self) -> None:
        recorder = Recorder(httpx.Response(200, content=b"{}"))
        with guarded_client(transport=httpx.MockTransport(recorder)) as http:
            http.get(f"{QA_BASE_URL}/structure/dataflow/TN1")
        assert len(recorder.requests) == 1

    def test_the_evidence_log_records_a_write(self, tmp_path: Path) -> None:
        evidence = tmp_path / "writes.jsonl"
        recorder = Recorder(httpx.Response(201, content=b'{"ok":1}'))
        with guarded_client(evidence, httpx.MockTransport(recorder)) as http:
            keyed_client(http).submit_structures([workflow_codelist()])
        record = json.loads(evidence.read_text(encoding="utf-8"))
        assert (record["method"], record["status"], record["body"]) == (
            "POST",
            201,
            '{"ok":1}',
        )

    def test_the_evidence_log_keeps_only_the_title_of_an_html_page(
        self, tmp_path: Path
    ) -> None:
        evidence = tmp_path / "writes.jsonl"
        page = httpx.Response(
            403, content=GATEWAY_PAGE, headers={"content-type": "text/html"}
        )
        with (
            guarded_client(evidence, httpx.MockTransport(Recorder(page))) as http,
            pytest.raises(ServiceForbiddenError, match="Request Blocked by WAF"),
        ):
            keyed_client(http).delete_structure(
                "codelist", SANDBOX, "WF_CODELIST", "1.0.0-draft"
            )
        assert "203.0.113.7" not in evidence.read_text(encoding="utf-8")

    def test_the_evidence_log_never_holds_the_key(self, tmp_path: Path) -> None:
        evidence = tmp_path / "writes.jsonl"
        recorder = Recorder()
        with guarded_client(evidence, httpx.MockTransport(recorder)) as http:
            keyed_client(http).submit_structures([workflow_codelist()])
        assert FAKE_API_KEY not in evidence.read_text(encoding="utf-8")


class TestServicePath:
    def test_service_path_strips_the_service_root(self) -> None:
        url = httpx.URL(f"{QA_BASE_URL}/structure/codelist/A/B/1.0?x=1")
        assert service_path(url) == "/structure/codelist/A/B/1.0?x=1"

    @pytest.mark.parametrize(
        "url",
        [
            "https://other.test/disseminate/sdmx/structure",
            "https://idpms-qa.worldbank.org/elsewhere/structure",
            "https://idpms-qa.worldbank.org/disseminate/sdmxextra/structure",
        ],
    )
    def test_service_path_refuses_a_url_outside_the_service(self, url: str) -> None:
        with pytest.raises(SandboxViolationError, match="not below the service root"):
            service_path(httpx.URL(url))
