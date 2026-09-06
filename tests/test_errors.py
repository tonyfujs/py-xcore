"""Tests for py_xcore.errors."""

import pytest
from pysdmx import errors as pysdmx_errors

from py_xcore.errors import (
    ServiceBadRequestError,
    ServiceError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServiceUnavailableError,
)


class TestServiceError:
    def test_service_error_carries_request_context(self) -> None:
        err = ServiceNotFoundError(
            "gone", url="https://x/data", status_code=404, server_message="Not Found"
        )
        assert (err.url, err.status_code, err.server_message) == (
            "https://x/data",
            404,
            "Not Found",
        )

    def test_service_error_message_includes_server_message(self) -> None:
        err = ServiceError("gone", url="https://x", server_message="Not Found")
        assert str(err) == "gone: Not Found"

    def test_service_error_message_without_server_message(self) -> None:
        err = ServiceUnavailableError("unreachable", url="https://x")
        assert str(err) == "unreachable"
        assert err.status_code is None

    @pytest.mark.parametrize(
        ("cls", "pysdmx_base"),
        [
            (ServiceNotFoundError, pysdmx_errors.NotFound),
            (ServiceBadRequestError, pysdmx_errors.Invalid),
            (ServiceNotImplementedError, pysdmx_errors.NotImplemented),
            (ServiceInternalError, pysdmx_errors.InternalError),
            (ServiceUnavailableError, pysdmx_errors.Unavailable),
        ],
    )
    def test_service_error_subclasses_both_hierarchies(self, cls, pysdmx_base) -> None:
        assert issubclass(cls, ServiceError)
        assert issubclass(cls, pysdmx_base)
        assert issubclass(cls, pysdmx_errors.PysdmxError)
