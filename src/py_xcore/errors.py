"""Every failure a read is expected to end in, under one base class.

:class:`PyXcoreError` is that base. Below it, :class:`QueryError` is a request
the client refused instead of sending it, and :class:`ServiceError` is a
request the service failed, or answered with something unusable.

Each class also subclasses the matching ``pysdmx.errors`` class, and
:class:`QueryError` subclasses ``ValueError``, so code that caught those keeps
working.
"""

from __future__ import annotations

from pysdmx.errors import (
    InternalError,
    Invalid,
    NotFound,
    PysdmxError,
    Unauthorized,
    Unavailable,
)
from pysdmx.errors import NotImplemented as PysdmxNotImplemented


class PyXcoreError(Exception):
    """Base class of every failure a call is expected to end in.

    Catching it catches a refused query (:class:`QueryError`) and a failed or
    unusable answer (:class:`ServiceError`), and nothing else: a ``TypeError``
    or any other exception is a bug, in the caller or in this package, and is
    left to surface.

    Two things are deliberately outside it. Building a client with arguments
    it cannot accept raises a plain ``ValueError``, and so does a structure
    write refused for what the artefacts hold. Calling a client after
    ``close()`` raises ``RuntimeError``.
    """


class QueryError(PyXcoreError, Invalid, ValueError):
    """The client refused a request instead of sending it.

    Raised by every check of a request's arguments: a key with too many
    parts, a code its component does not have (:class:`UnknownCodeError`), a
    ``filters`` entry that names no component, a ``limit`` below 1,
    a datetime without a timezone, a parameter the API version or the service
    does not have. The refused request was not sent, so it can be corrected
    and tried again. The client may have read the dataflow's structure first,
    which is what a key and its filters are checked against.

    It subclasses ``ValueError``, which is what these checks raised before,
    and pysdmx's ``Invalid``.
    """


class UnknownCodeError(QueryError):
    """A key or a filter names a code its component does not have.

    The dataflow's structure lists the codes each coded component accepts. A
    value outside that list can match nothing, so the request is refused
    instead of coming back empty: an empty result then always means that the
    query was valid and there is no data for it.

    Attributes:
        component: The id of the component the codes were given for, e.g.
            ``REF_AREA``.
        codes: The values that are not codes of that component, in the order
            they were given.
    """

    def __init__(self, message: str, *, component: str, codes: tuple[str, ...]) -> None:
        super().__init__(message)
        self.component = component
        self.codes = codes


class ServiceError(PyXcoreError, PysdmxError):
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
    """The service rejected the request (``400``, ``406``, ``431``, other 4xx).

    ``401``, ``403`` and ``409`` raise the subclasses below, so catching this
    class still catches them.
    """


class ServiceUnauthorizedError(ServiceBadRequestError, Unauthorized):
    """The service answered ``401``: the credential is missing or not accepted."""


class ServiceForbiddenError(ServiceBadRequestError):
    """The service, or a gateway in front of it, answered ``403``.

    On xcore this is usually the gateway refusing the request whatever its
    credentials (D-55, D-63), so it is deliberately not a pysdmx
    ``Unauthorized``: sending a new credential would not help.
    """


class ServiceConflictError(ServiceBadRequestError):
    """The service answered ``409``: a write conflicts with what it holds.

    SDMX-REST uses it for a submission that breaks the versioning rules, names
    references that do not exist, or would leave other artefacts dangling.
    """


class ServicePartialSuccessError(ServiceError):
    """The service answered ``207``: some of the submitted artefacts were stored.

    Read the artefacts back to learn which; ``server_message`` holds what the
    service said about them.
    """


class ServiceNotImplementedError(ServiceError, PysdmxNotImplemented):
    """The service answered ``501``, honestly or for an invalid enum value (D-22)."""


class ServiceInternalError(ServiceError, InternalError):
    """The service answered ``500``, an unmapped status, or an unusable success body."""


class ServiceUnavailableError(ServiceError, Unavailable):
    """The service is not reachable right now.

    Raised for connection errors and timeouts, for ``429``, ``502``, ``503``
    and ``504``, and when the retry after an empty read fails too.
    """
