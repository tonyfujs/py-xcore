"""Exceptions raised when an SDMX service fails a request.

Every class subclasses both :class:`ServiceError` and the matching
``pysdmx.errors`` class, so callers may catch either hierarchy.
"""

from __future__ import annotations

from pysdmx.errors import InternalError, Invalid, NotFound, PysdmxError, Unavailable
from pysdmx.errors import NotImplemented as PysdmxNotImplemented


class ServiceError(PysdmxError):
    """An HTTP-level failure reported by, or while reaching, an SDMX service.

    Attributes:
        status_code: HTTP status of the response, or ``None`` when no response
            arrived (connection errors, timeouts).
        url: The URL that was requested.
        server_message: The message the service sent, if any, as extracted by
            the tolerant parser in the transport.
    """

    def __init__(
        self,
        message: str,
        *,
        url: str,
        status_code: int | None = None,
        server_message: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.url = url
        self.server_message = server_message
        super().__init__(message, server_message)


class ServiceNotFoundError(ServiceError, NotFound):
    """The service answered ``404``."""


class ServiceBadRequestError(ServiceError, Invalid):
    """The service rejected the request (``400``, ``406``, ``431``, other 4xx)."""


class ServiceNotImplementedError(ServiceError, PysdmxNotImplemented):
    """The service answered ``501``, honestly or for an invalid enum value (D-22)."""


class ServiceInternalError(ServiceError, InternalError):
    """The service answered ``500``, an unmapped status, or an unusable success body."""


class ServiceUnavailableError(ServiceError, Unavailable):
    """The service is not reachable right now.

    Raised for connection errors and timeouts, for ``429``, ``502``, ``503``
    and ``504``, and when the retry after an empty read fails too.
    """
