"""HTTP transport: one pooled client, standard-safe encoding, typed errors."""

from __future__ import annotations

import html
import json
import logging
import re
import time
from collections.abc import Generator
from http import HTTPStatus

import httpx

from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceConflictError,
    ServiceError,
    ServiceForbiddenError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnauthorizedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

#: Query-string characters percent-encoded before sending. ``+`` is the SDMX
#: AND joiner and is form-decoded to a space by some servers; the brackets are
#: reserved by RFC 3986; ``#`` would otherwise start a URL fragment and take
#: the rest of the query with it. Nothing else needs encoding.
QUERY_ESCAPES: dict[str, str] = {"+": "%2B", "[": "%5B", "]": "%5D", "#": "%23"}

#: Statuses that mean "try again later" (rate limiting, gateway failures);
#: every other 5xx is an internal error.
UNAVAILABLE_STATUSES: frozenset[int] = frozenset({429, 502, 503, 504})

#: 4xx statuses with an error class of their own; any other 4xx is a bad request.
_CLIENT_ERROR_CLASSES: dict[int, type[ServiceError]] = {
    401: ServiceUnauthorizedError,
    403: ServiceForbiddenError,
    404: ServiceNotFoundError,
    409: ServiceConflictError,
}

#: Unquoted pseudo-JSON emitted by xcore's ``/data`` validation layer (D-21).
_PSEUDO_JSON = re.compile(r"^\s*\{\s*message\s*:\s*(?P<text>.*?)\s*\}\s*$", re.DOTALL)

#: The start of an HTML document: what a gateway in front of the service sends
#: when it answers in the service's place (D-55, D-63).
_HTML_DOCUMENT = re.compile(r"<(?:!doctype\s+html|html)[\s>]", re.IGNORECASE)

#: The title of an HTML document.
_HTML_TITLE = re.compile(
    r"<title[^>]*>(?P<title>.*?)</title\s*>", re.IGNORECASE | re.DOTALL
)

#: Retried once: the service occasionally returns nothing at all (D-35).
_RETRIED_ERRORS = (httpx.RemoteProtocolError, httpx.ReadError)

#: Failures that happen before a request reaches the service: a write that
#: fails this way was not sent.
_NOT_SENT_ERRORS = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
)


class ApiKeyAuth(httpx.Auth):
    """Sends a static key in one request header.

    The key is held here rather than in a headers dictionary, whose repr
    prints every value but ``Authorization`` in clear; this class's repr
    names the header only.

    Args:
        header: The header name, e.g. ``x-api-key``.
        key: The key to send.
    """

    def __init__(self, header: str, key: str) -> None:
        self._header = header
        self._key = key

    def __repr__(self) -> str:
        return f"{type(self).__name__}(header={self._header!r})"

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        """Add the key to the request.

        Args:
            request: The request about to be sent.

        Yields:
            The same request, carrying the key.
        """
        request.headers[self._header] = self._key
        yield request


def encode_query(url: str) -> str:
    """Percent-encode ``+``, ``[``, ``]`` and ``#`` in the query part of ``url``.

    The path is left untouched on purpose: some services match path segments
    before percent-decoding, so an encoded wildcard silently matches nothing.

    Args:
        url: Path and query as produced by the pysdmx query builders.

    Returns:
        The same string with the query part encoded.
    """
    # WORKAROUND(D-04, D-23): path segments must travel raw, and a raw ``+`` in
    # a query value is form-decoded to a space by xcore.
    path, separator, query = url.partition("?")
    if not separator:
        return url
    for raw, escaped in QUERY_ESCAPES.items():
        query = query.replace(raw, escaped)
    return f"{path}?{query}"


def parse_server_message(body: bytes, status_code: int) -> str:
    """Extract a human-readable message from an error response body.

    Tries, in order: an SDMX-JSON ``errors[]`` array, a ``{"message": ...}``
    object, the unquoted pseudo-JSON some services emit, the raw text, and
    finally the HTTP reason phrase for an empty body. An HTML page is reduced
    to its title, or to the reason phrase when it has none.

    Args:
        body: The raw response body.
        status_code: The HTTP status, used for the fallback message.

    Returns:
        The best available description of the error.
    """
    # WORKAROUND(D-21): error bodies are not always JSON, and are sometimes
    # empty under CSV negotiation; never call ``response.json()`` on them.
    # utf-8-sig drops a leading byte-order mark, which the gateway's page
    # carries and which str.strip() keeps.
    text = body.decode("utf-8-sig", errors="replace").strip()
    if not text:
        return _reason_phrase(status_code)
    # WORKAROUND(D-55, D-63): the gateway answers some requests itself, with a
    # 25 KB HTML page that embeds the caller's IP address; keep only its title.
    if _HTML_DOCUMENT.match(text):
        return _html_title(text) or _reason_phrase(status_code)
    try:
        decoded: object = json.loads(text)
    except json.JSONDecodeError:
        decoded = None
    if isinstance(decoded, dict):
        message = _message_from_json(decoded)
        if message is not None:
            return message
    match = _PSEUDO_JSON.match(text)
    if match:
        return match.group("text")
    return text


def _html_title(text: str) -> str:
    match = _HTML_TITLE.search(text)
    if match is None:
        return ""
    return " ".join(html.unescape(match.group("title")).split())


def _message_from_json(decoded: dict[str, object]) -> str | None:
    errors = decoded.get("errors")
    if isinstance(errors, list):
        parts = [_error_entry_text(entry) for entry in errors]
        joined = "; ".join(part for part in parts if part)
        if joined:
            return joined
    message = decoded.get("message")
    if isinstance(message, str) and message:
        return message
    return None


def _error_entry_text(entry: object) -> str:
    if not isinstance(entry, dict):
        return ""
    fields = (entry.get("title"), entry.get("detail"))
    return ": ".join(str(field) for field in fields if field)


def _reason_phrase(status_code: int) -> str:
    try:
        return f"HTTP {status_code} {HTTPStatus(status_code).phrase}"
    except ValueError:
        return f"HTTP {status_code}"


def _error_class(status_code: int) -> type[ServiceError]:
    if status_code in _CLIENT_ERROR_CLASSES:
        return _CLIENT_ERROR_CLASSES[status_code]
    if status_code == 501:
        return ServiceNotImplementedError
    if status_code in UNAVAILABLE_STATUSES:
        return ServiceUnavailableError
    if 400 <= status_code < 500:
        return ServiceBadRequestError
    return ServiceInternalError


def error_for_status(status_code: int, url: str, body: bytes) -> ServiceError:
    """Build the exception matching a non-2xx status.

    Args:
        status_code: The HTTP status.
        url: The URL that was requested.
        body: The raw response body.

    Returns:
        A :class:`ServiceError` subclass instance, ready to be raised.
    """
    message = parse_server_message(body, status_code)
    return _error_class(status_code)(
        f"HTTP {status_code} from {url}",
        url=url,
        status_code=status_code,
        server_message=message,
    )


class Transport:
    """Sends requests to one service and maps failures to exceptions.

    Reads go through :meth:`get`, which retries once after an empty response.
    Writes go through :meth:`send`, which sends once and never follows a
    redirect.

    Args:
        base_url: The service root, e.g. ``https://host/disseminate/sdmx``.
        timeout: Seconds to wait for a response when creating the client.
        http_client: An existing client to use instead of creating one. It is
            not closed by :meth:`close`; the caller owns it.
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        # WORKAROUND(P-08): pysdmx's RestService percent-encodes path segments,
        # opens a client per request and cannot take an injected client.
        self.base_url = base_url.rstrip("/")
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(
            timeout=timeout,
            headers={"Accept-Encoding": "gzip"},
            follow_redirects=True,
        )

    def close(self) -> None:
        """Close the underlying client if this transport created it."""
        if self._owns_client:
            self._client.close()

    def url_of(self, query: str) -> str:
        """The absolute URL a read of ``query`` requests.

        Args:
            query: Path and query string, e.g. ``/structure/dataflow/TN1``.

        Returns:
            ``base_url`` followed by the encoded query, as :meth:`get` sends it
            and as every :class:`ServiceError` reports it.
        """
        return f"{self.base_url}{encode_query(query)}"

    def get(
        self,
        query: str,
        *,
        accept: str | None = None,
        accept_language: str | None = None,
    ) -> bytes:
        """Fetch ``base_url + query`` and return the body.

        Args:
            query: Path and query string, e.g. ``/structure/dataflow/TN1``.
            accept: Value for the ``Accept`` header, if any.
            accept_language: Value for the ``Accept-Language`` header, if any.
                It replaces the one the underlying client sends by default.

        Returns:
            The response body; ``204 No Content`` yields ``b""``.

        Raises:
            RuntimeError: If the underlying HTTP client has been closed.
            ServiceError: A subclass matching the failure.
        """
        self._check_open()
        url = self.url_of(query)
        headers: dict[str, str] = {}
        if accept:
            headers["Accept"] = accept
        if accept_language:
            headers["Accept-Language"] = accept_language
        started = time.perf_counter()
        response = self._send(url, headers or None)
        body = response.content
        logger.debug(
            "GET %s -> %s (%d bytes, %.0f ms)",
            url,
            response.status_code,
            len(body),
            (time.perf_counter() - started) * 1000,
        )
        if response.is_success:
            return body
        raise error_for_status(response.status_code, url, body)

    def send(
        self,
        method: str,
        path: str,
        *,
        content: bytes | None = None,
        content_type: str | None = None,
        auth: httpx.Auth | None = None,
    ) -> tuple[int, bytes]:
        """Send one write request and return the status and body.

        The request is sent once: a write is not idempotent, so an interrupted
        one is not retried. Redirects are not followed, because a followed
        redirect can turn a write into a ``GET`` and forwards custom headers,
        a credential among them, to whatever host it names.

        Args:
            method: The HTTP method, e.g. ``POST``.
            path: The path below ``base_url``, e.g. ``/structure``.
            content: The request body, if any.
            content_type: Value for the ``Content-Type`` header, if any.
            auth: Credentials for this request. ``None`` keeps whatever the
                underlying client was built with.

        Returns:
            The status code and body of a successful (2xx) response.

        Raises:
            RuntimeError: If the underlying HTTP client has been closed.
            ValueError: If the request could not be encoded; nothing was sent.
            ServiceUnavailableError: If the service could not be reached
                (nothing was sent), or the exchange broke off after the
                request left (its outcome is unknown).
            ServiceInternalError: If the service answered with a redirect.
            ServiceError: A subclass matching any other failure status.
        """
        self._check_open()
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": content_type} if content_type else None
        started = time.perf_counter()
        response = self._send_once(method, url, content, headers, auth)
        body = response.content
        logger.debug(
            "%s %s -> %s (%d bytes, %.0f ms)",
            method,
            url,
            response.status_code,
            len(body),
            (time.perf_counter() - started) * 1000,
        )
        if response.is_success:
            return response.status_code, body
        if 300 <= response.status_code < 400:
            raise ServiceInternalError(
                f"HTTP {response.status_code} from {url}: a write is never "
                "redirected; check that base_url is the service root",
                url=url,
                status_code=response.status_code,
                server_message=response.headers.get("location"),
            )
        raise error_for_status(response.status_code, url, body)

    def _send_once(
        self,
        method: str,
        url: str,
        content: bytes | None,
        headers: dict[str, str] | None,
        auth: httpx.Auth | None,
    ) -> httpx.Response:
        # The text of an httpx exception is never put in these messages: some
        # (h11's header checks) quote the offending header value verbatim.
        try:
            return self._client.request(
                method,
                url,
                content=content,
                headers=headers,
                auth=httpx.USE_CLIENT_DEFAULT if auth is None else auth,
                follow_redirects=False,
            )
        except httpx.LocalProtocolError:
            raise ValueError(
                f"The {method} to {url} could not be encoded, so nothing was "
                "sent; a header value, the credential among them, holds "
                "characters HTTP does not allow"
            ) from None
        except _NOT_SENT_ERRORS as exc:
            raise ServiceUnavailableError(
                f"Could not reach {url} ({type(exc).__name__}); nothing was sent",
                url=url,
            ) from exc
        except httpx.RequestError as exc:
            raise ServiceUnavailableError(
                f"The {method} to {url} broke off after it was sent "
                f"({type(exc).__name__}); its outcome is unknown, so read the "
                "artefact back before sending it again",
                url=url,
            ) from exc

    def _check_open(self) -> None:
        if self._client.is_closed:
            raise RuntimeError(
                "This py_xcore client has been closed, by close() or on leaving "
                "its `with` block; create a new client to send more requests"
            )

    def _send(self, url: str, headers: dict[str, str] | None) -> httpx.Response:
        attempts = 2
        for attempt in range(1, attempts + 1):
            try:
                return self._client.get(url, headers=headers)
            except _RETRIED_ERRORS as exc:
                # WORKAROUND(D-35): the service sporadically returns an empty
                # response; the identical retry succeeds.
                if attempt == attempts:
                    raise ServiceUnavailableError(
                        f"Empty or interrupted response from {url}", url=url
                    ) from exc
                logger.debug("Retrying %s after %s", url, type(exc).__name__)
            except httpx.RequestError as exc:
                raise ServiceUnavailableError(
                    f"Could not reach {url}: {exc}", url=url
                ) from exc
        raise ServiceUnavailableError(  # pragma: no cover - loop always returns
            f"Could not reach {url}", url=url
        )
