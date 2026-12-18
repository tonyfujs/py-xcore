"""SDMX-REST clients: a generic one, and the profile for the xcore service.

Everything public is importable from here. The pysdmx types that the clients
return are re-exported for convenience.
"""

from importlib.metadata import PackageNotFoundError, version

from pysdmx.api.qb import ApiVersion, DataFormat
from pysdmx.io.pd import PandasDataset
from pysdmx.model import (
    AvailabilityConstraint,
    Codelist,
    Dataflow,
    DataStructureDefinition,
    Schema,
)
from pysdmx.model.message import StructureMessage

from py_xcore.client import SdmxClient, XcoreClient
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
from py_xcore.submission import SubmissionReceipt

try:
    __version__ = version("py-xcore")
except PackageNotFoundError:  # pragma: no cover - only hit in a non-installed tree
    __version__ = "0.0.0.dev0"

__all__ = [
    "ApiVersion",
    "AvailabilityConstraint",
    "Codelist",
    "DataFormat",
    "DataStructureDefinition",
    "Dataflow",
    "PandasDataset",
    "PyXcoreError",
    "QueryError",
    "Schema",
    "SdmxClient",
    "ServiceBadRequestError",
    "ServiceConflictError",
    "ServiceError",
    "ServiceForbiddenError",
    "ServiceInternalError",
    "ServiceNotFoundError",
    "ServiceNotImplementedError",
    "ServicePartialSuccessError",
    "ServiceUnauthorizedError",
    "ServiceUnavailableError",
    "StructureMessage",
    "SubmissionReceipt",
    "UnknownCodeError",
    "XcoreClient",
    "__version__",
]
