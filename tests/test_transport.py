"""Tests for py_xcore._transport."""

from collections.abc import Callable

import httpx
import pytest

from py_xcore._transport import (
    Transport,
    encode_query,
    error_for_status,
    parse_server_message,
)
from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceConflictError,
    ServiceForbiddenError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnauthorizedError,
    ServiceUnavailableError,
)
from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

BASE_URL = "https://xcore.test/sdmx"

#: A stand-in for the gateway's block page (D-55, D-63). The real page is never
#: reproduced in this repository: it embeds the requester's IP address.
GATEWAY_PAGE = (
    b'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
    b"<title>Request Blocked by WAF</title>\n</head>\n<body>\n"
    b"<p>Your request was automatically blocked. Client IP: 203.0.113.7</p>\n"
    b"</body>\n</html>\n"
)

Handler = Callable[[httpx.Request], httpx.Response]


def make_transport(handler: Handler) -> tuple[Transport, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Transport(BASE_URL, http_client=client), client


class TestEncodeQuery:
    def test_encode_query_leaves_the_path_alone(self) -> None:
        url = "/data/dataflow/TN1/MILLED_RICE/~/*.*"
        assert encode_query(url) == url

    def test_encode_query_encodes_plus_and_brackets_in_the_query(self) -> None:
        url = (
            "/data/dataflow/TN1/X/1.0?c[TIME_PERIOD]=ge:2015+le:2016"
            "&updatedAfter=2020-01-01T00:00:00+00:00"
        )
        assert encode_query(url) == (
            "/data/dataflow/TN1/X/1.0?c%5BTIME_PERIOD%5D=ge:2015%2Ble:2016"
            "&updatedAfter=2020-01-01T00:00:00%2B00:00"
        )

    def test_encode_query_keeps_existing_escapes(self) -> None:
        assert encode_query("/x?a=%2B") == "/x?a=%2B"

    def test_encode_query_encodes_a_hash_so_it_cannot_start_a_fragment(self) -> None:
        assert (
            encode_query("/data/dataflow/T/M/1.0?c[R]=A#1&dimensionAtObservation=All")
            == "/data/dataflow/T/M/1.0?c%5BR%5D=A%231&dimensionAtObservation=All"
        )


class TestParseServerMessage:
    @pytest.mark.parametrize(
        ("example", "status", "expected"),
        [
            ("error-notfound.json", 404, "Not Found"),
            ("error-notimplemented.json", 501, "schema query not yet implemented!"),
            (
                "error-malformed.txt",
                406,
                'Unknown dimension at observation "NOPE" param!',
            ),
        ],
    )
    def test_parse_server_message_reads_captured_bodies(
        self, example, status, expected
    ) -> None:
        body = (EXAMPLES_DIR / example).read_bytes()
        assert parse_server_message(body, status) == expected

    def test_parse_server_message_reads_vocabulary_error(self) -> None:
        body = (EXAMPLES_DIR / "error-vocabulary.json").read_bytes()
        assert parse_server_message(body, 400).startswith("detail must be included")

    def test_parse_server_message_reads_sdmx_json_errors(self) -> None:
        body = b'{"errors":[{"code":404,"title":"Not found","detail":"No such flow"}]}'
        assert parse_server_message(body, 404) == "Not found: No such flow"

    def test_parse_server_message_falls_back_to_raw_text(self) -> None:
        assert parse_server_message(b"  boom \n", 500) == "boom"

    def test_parse_server_message_synthesises_from_an_empty_body(self) -> None:
        assert parse_server_message(b"", 431) == (
            "HTTP 431 Request Header Fields Too Large"
        )

    def test_parse_server_message_handles_unknown_status(self) -> None:
        assert parse_server_message(b"", 599) == "HTTP 599"

    def test_parse_server_message_reduces_an_html_page_to_its_title(self) -> None:
        assert parse_server_message(GATEWAY_PAGE, 403) == "Request Blocked by WAF"

    def test_parse_server_message_tidies_an_html_title(self) -> None:
        body = b"<html><head><title>\n  Access &amp; \n denied </title></head></html>"
        assert parse_server_message(body, 403) == "Access & denied"

    @pytest.mark.parametrize(
        "body",
        [
            b"<html><body>Client IP: 203.0.113.7</body></html>",
            b"<!doctype html><html><head><title>  </title></head></html>",
        ],
    )
    def test_parse_server_message_reports_the_status_for_an_untitled_html_page(
        self, body: bytes
    ) -> None:
        assert parse_server_message(body, 403) == "HTTP 403 Forbidden"

    def test_parse_server_message_leaves_text_that_mentions_markup_alone(self) -> None:
        body = b"boom <title>x</title>"
        assert parse_server_message(body, 500) == "boom <title>x</title>"


class TestErrorForStatus:
    @pytest.mark.parametrize(
        ("status", "cls"),
        [
            (404, ServiceNotFoundError),
            (400, ServiceBadRequestError),
            (406, ServiceBadRequestError),
            (431, ServiceBadRequestError),
            (418, ServiceBadRequestError),
            (501, ServiceNotImplementedError),
            (500, ServiceInternalError),
            (429, ServiceUnavailableError),
            (502, ServiceUnavailableError),
            (503, ServiceUnavailableError),
            (504, ServiceUnavailableError),
            (599, ServiceInternalError),
            (401, ServiceUnauthorizedError),
            (403, ServiceForbiddenError),
            (409, ServiceConflictError),
        ],
    )
    def test_error_for_status_picks_the_class(self, status, cls) -> None:
        err = error_for_status(status, "https://x/y", b'{"message":"nope"}')
        assert isinstance(err, cls)
        assert (err.status_code, err.url, err.server_message) == (
            status,
            "https://x/y",
            "nope",
        )

    @pytest.mark.parametrize("status", [400, 415, 422])
    def test_error_for_status_keeps_other_4xx_as_plain_bad_requests(
        self, status: int
    ) -> None:
        err = error_for_status(status, "https://x/y", b"")
        assert type(err) is ServiceBadRequestError


class TestTransportGet:
    def test_get_returns_the_body_and_sends_accept(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, content=b"STRUCTURE,STRUCTURE_ID\n")

        transport, client = make_transport(handler)
        try:
            body = transport.get("/data/dataflow/TN1/X/1.0?limit=1", accept="text/csv")
        finally:
            client.close()
        assert body == b"STRUCTURE,STRUCTURE_ID\n"
        assert str(seen[0].url) == f"{BASE_URL}/data/dataflow/TN1/X/1.0?limit=1"
        assert seen[0].headers["accept"] == "text/csv"

    def test_get_sends_the_encoded_query(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, content=b"ok")

        transport, client = make_transport(handler)
        try:
            transport.get("/data/dataflow/TN1/X/1.0/*.*?c[T]=ge:1+le:2")
        finally:
            client.close()
        assert (
            seen[0].url.raw_path
            == b"/sdmx/data/dataflow/TN1/X/1.0/*.*?c%5BT%5D=ge:1%2Ble:2"
        )

    def test_get_returns_empty_bytes_for_204(self) -> None:
        transport, client = make_transport(lambda _: httpx.Response(204))
        try:
            assert transport.get("/data/dataflow/TN1/X/1.0") == b""
        finally:
            client.close()

    def test_get_raises_a_typed_error_with_the_server_message(self) -> None:
        body = (EXAMPLES_DIR / "error-notfound.json").read_bytes()
        transport, client = make_transport(lambda _: httpx.Response(404, content=body))
        try:
            with pytest.raises(ServiceNotFoundError, match="Not Found") as info:
                transport.get("/data/dataflow/TN1/NOPE/1.0")
        finally:
            client.close()
        assert info.value.url == f"{BASE_URL}/data/dataflow/TN1/NOPE/1.0"
        assert info.value.status_code == 404

    def test_get_retries_once_after_an_empty_read(self) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise httpx.RemoteProtocolError("Server disconnected", request=request)
            return httpx.Response(200, content=b"ok")

        transport, client = make_transport(handler)
        try:
            assert transport.get("/structure/dataflow") == b"ok"
        finally:
            client.close()
        assert calls == 2

    def test_get_gives_up_after_the_second_empty_read(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadError("boom", request=request)

        transport, client = make_transport(handler)
        try:
            with pytest.raises(ServiceUnavailableError, match="Empty or interrupted"):
                transport.get("/structure/dataflow")
        finally:
            client.close()

    def test_get_does_not_retry_connection_errors(self) -> None:
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            raise httpx.ConnectError("refused", request=request)

        transport, client = make_transport(handler)
        try:
            with pytest.raises(ServiceUnavailableError, match="Could not reach"):
                transport.get("/structure/dataflow")
        finally:
            client.close()
        assert calls == 1

    def test_close_leaves_an_injected_client_open(self) -> None:
        transport, client = make_transport(lambda _: httpx.Response(200))
        transport.close()
        assert not client.is_closed
        client.close()

    def test_close_closes_an_owned_client(self) -> None:
        transport = Transport(BASE_URL)
        transport.close()
        assert transport._client.is_closed

    def test_get_rejects_a_closed_client(self) -> None:
        transport = Transport(BASE_URL)
        transport.close()
        with pytest.raises(RuntimeError, match="py_xcore client has been closed"):
            transport.get("/structure/dataflow")
