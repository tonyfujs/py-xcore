"""Tests for py_xcore.errors."""

import pytest
from pysdmx import errors as pysdmx_errors

from py_xcore.errors import (
    PyXcoreError,
    QueryError,
    ServiceBadRequestError,
    ServiceConflictError,
    ServiceError,
    ServiceForbiddenError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServiceNotImplementedError,
    ServicePartialSuccessError,
    ServiceUnauthorizedError,
    ServiceUnavailableError,
    UnknownCodeError,
)


class TestPyXcoreError:
    @pytest.mark.parametrize("cls", [QueryError, ServiceError, ServiceInternalError])
    def test_py_xcore_error_is_the_base_of_every_expected_failure(self, cls) -> None:
        assert issubclass(cls, PyXcoreError)

    @pytest.mark.parametrize("cls", [ValueError, pysdmx_errors.PysdmxError])
    def test_py_xcore_error_is_not_a_general_error(self, cls) -> None:
        assert not issubclass(PyXcoreError, cls)


class TestQueryError:
    @pytest.mark.parametrize("base", [ValueError, pysdmx_errors.Invalid])
    def test_query_error_is_still_what_the_checks_raised_before(self, base) -> None:
        assert issubclass(QueryError, base)

    def test_query_error_message_is_the_text_given(self) -> None:
        assert str(QueryError("limit must be >= 1, got 0")) == (
            "limit must be >= 1, got 0"
        )

    def test_query_error_is_not_a_service_error(self) -> None:
        assert not issubclass(QueryError, ServiceError)


class TestUnknownCodeError:
    def test_unknown_code_error_is_a_query_error(self) -> None:
        assert issubclass(UnknownCodeError, QueryError)

    def test_unknown_code_error_names_the_component(self) -> None:
        error = UnknownCodeError("no", component="REF_AREA", codes=("XXX",))
        assert error.component == "REF_AREA"

    def test_unknown_code_error_keeps_the_codes_at_fault(self) -> None:
        error = UnknownCodeError("no", component="REF_AREA", codes=("XXX", "YYY"))
        assert error.codes == ("XXX", "YYY")

    def test_unknown_code_error_message_is_the_text_given(self) -> None:
        error = UnknownCodeError("REF_AREA: no", component="REF_AREA", codes=("X",))
        assert str(error) == "REF_AREA: no"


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
            (ServiceUnauthorizedError, pysdmx_errors.Unauthorized),
            (ServiceForbiddenError, pysdmx_errors.Invalid),
            (ServiceConflictError, pysdmx_errors.Invalid),
            (ServicePartialSuccessError, pysdmx_errors.PysdmxError),
        ],
    )
    def test_service_error_subclasses_both_hierarchies(self, cls, pysdmx_base) -> None:
        assert issubclass(cls, ServiceError)
        assert issubclass(cls, pysdmx_base)
        assert issubclass(cls, pysdmx_errors.PysdmxError)

    @pytest.mark.parametrize(
        "cls",
        [ServiceUnauthorizedError, ServiceForbiddenError, ServiceConflictError],
    )
    def test_refused_request_errors_are_still_bad_request_errors(
        self, cls: type[ServiceError]
    ) -> None:
        assert issubclass(cls, ServiceBadRequestError)

    def test_forbidden_error_is_not_an_authentication_failure(self) -> None:
        assert not issubclass(ServiceForbiddenError, pysdmx_errors.Unauthorized)

    def test_partial_success_error_is_not_a_bad_request_error(self) -> None:
        assert not issubclass(ServicePartialSuccessError, ServiceBadRequestError)

    def test_unauthorized_error_can_be_raised_with_request_context(self) -> None:
        err = ServiceUnauthorizedError(
            "HTTP 401 from https://x", url="https://x", status_code=401
        )
        assert (str(err), err.status_code) == ("HTTP 401 from https://x", 401)
