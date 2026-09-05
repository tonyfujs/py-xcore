"""The generic SDMX-REST client and the xcore profile."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Self, TypeVar

import httpx
from pysdmx.api.qb import ApiVersion, DataFormat, StructureFormat, StructureQuery
from pysdmx.errors import PysdmxError
from pysdmx.model import Codelist, Dataflow, DataStructureDefinition, Schema
from pysdmx.model.message import StructureMessage

from py_xcore import _decode, _queries
from py_xcore._queries import Filters
from py_xcore._transport import Transport
from py_xcore.errors import ServiceInternalError, ServiceNotFoundError

#: ``Accept`` header for structure and availability queries.
STRUCTURE_ACCEPT: str = StructureFormat.SDMX_JSON_2_0_0.value

T = TypeVar("T")


@dataclass(frozen=True)
class _ResolvedDataflow:
    """What one ``references=descendants`` call yields, cached per client."""

    dataflow: Dataflow
    schema: Schema


class SdmxClient:
    """A client for any SDMX-REST 2.x service.

    Structures come back as pysdmx model objects, data as a pysdmx
    ``PandasDataset`` typed by the dataflow's schema, availability as
    :class:`~py_xcore.availability.Availability`. Data and availability queries
    resolve the dataflow's schema first (one cached structure request), which is
    what validates keys and filters and settles the version sent.

    Args:
        base_url: The service root, e.g. ``https://stats.bis.org/api/v2``.
        api_version: The SDMX-REST version whose URL grammar to use. It also
            decides which parameters are legal; ``offset`` needs 2.2 or later.
        data_format: The format data is requested in. Must be one pysdmx can
            read: SDMX-CSV, or SDMX-ML with the ``pysdmx[xml]`` extra installed.
        validate: Run pysdmx's JSON-schema validation on structure messages.
            Off by default because real services declare versions they do not
            emit.
        timeout: Seconds to wait for a response.
        http_client: An existing ``httpx.Client`` to send through (proxies,
            certificates, tests). It is not closed by :meth:`close`.

    Raises:
        ValueError: If ``data_format`` is an SDMX-JSON format.
    """

    def __init__(
        self,
        base_url: str,
        *,
        api_version: ApiVersion = ApiVersion.V2_0_0,
        data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0,
        validate: bool = False,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        # WORKAROUND(P-01): pysdmx has no SDMX-JSON data reader.
        if "json" in data_format.value:
            raise ValueError(
                f"{data_format.name} cannot be read by pysdmx; "
                "choose an SDMX-CSV or SDMX-ML format"
            )
        # WORKAROUND(P-03, D-32, D-39): validation is off by default because
        # pysdmx validates against the version a message declares, and xcore
        # declares one it does not emit.
        self.api_version = api_version
        self.data_format = data_format
        self.validate = validate
        self._transport = Transport(base_url, timeout=timeout, http_client=http_client)
        self._cache: dict[tuple[str, str, str | None], _ResolvedDataflow] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Release the HTTP connection pool this client created."""
        self._transport.close()

    # -- structures ---------------------------------------------------------

    def get_structures(
        self,
        artefact_type: str,
        agency: str = "*",
        resource_id: str = "*",
        version: str | None = None,
        *,
        references: str = "none",
        detail: str = "full",
    ) -> StructureMessage:
        """Run a raw structure query.

        Args:
            artefact_type: Any artefact type the service accepts, e.g.
                ``"dataflow"``, ``"codelist"``, or ``"*"``.
            agency: Agency id, or ``"*"``.
            resource_id: Artefact id, or ``"*"``.
            version: Version token, or ``None`` for the service's latest.
            references: The SDMX ``references`` parameter.
            detail: The SDMX ``detail`` parameter.

        Returns:
            The parsed message; use its ``get_*`` methods.

        Raises:
            ValueError: If a vocabulary value is unknown.
            ServiceError: If the service fails the request.
        """
        query = _queries.structure_query(
            artefact_type,
            agency,
            resource_id,
            version,
            references=references,
            detail=detail,
        )
        return self._fetch_structures(query)[1]

    def get_dataflows(self, agency: str = "*") -> list[Dataflow]:
        """List the dataflows of one agency, or of all.

        Args:
            agency: Agency id, or ``"*"`` for every agency.

        Returns:
            The dataflows, possibly empty.

        Raises:
            ServiceError: If the service fails the request.
        """
        return self.get_structures("dataflow", agency).get_dataflows()

    def get_dataflow(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Dataflow:
        """Fetch one dataflow.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.

        Returns:
            The dataflow.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such dataflow.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "dataflow", agency, resource_id, version, references="none", detail="full"
        )
        url, message = self._fetch_structures(query)
        return self._single(message.get_dataflows(), "dataflow", url)

    def get_data_structure(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> DataStructureDefinition:
        """Fetch one data structure definition.

        Args:
            agency: Agency id.
            resource_id: DSD id.
            version: Version, or ``None`` for the latest.

        Returns:
            The data structure definition.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such DSD.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "datastructure",
            agency,
            resource_id,
            version,
            references="none",
            detail="full",
        )
        url, message = self._fetch_structures(query)
        return self._single(
            message.get_data_structure_definitions(), "data structure", url
        )

    def get_codelist(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Codelist:
        """Fetch one codelist with all its codes.

        Args:
            agency: Agency id.
            resource_id: Codelist id.
            version: Version, or ``None`` for the latest.

        Returns:
            The codelist.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceNotFoundError: If the service has no such codelist.
            ServiceError: If the service fails the request.
        """
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        query = _queries.structure_query(
            "codelist", agency, resource_id, version, references="none", detail="full"
        )
        url, message = self._fetch_structures(query)
        return self._single(message.get_codelists(), "codelist", url)

    def get_schema(
        self, agency: str, resource_id: str, version: str | None = None
    ) -> Schema:
        """The dataflow's schema: components, codes and data types.

        One structure request per dataflow and client; the result is cached.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.

        Returns:
            A schema whose ``context`` is ``"dataflow"``.

        Raises:
            ValueError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceError: If the service fails the request or its answer is
                unusable.
        """
        return self._resolve(agency, resource_id, version).schema

    # -- hooks overridden by profiles ------------------------------------------

    def _prepare_structure_message(self, body: bytes) -> bytes:
        """Adjust a structure message before pysdmx decodes it. Identity here."""
        return body

    def _check_version(self, version: str | None) -> None:
        """Reject version tokens the service cannot resolve. Accepts all here."""

    def _check_data_arguments(
        self,
        schema: Schema,
        *,
        filters: Filters | None,
        attributes: str | Sequence[str],
        measures: str | Sequence[str],
        limit: int | None,
        offset: int | None,
    ) -> None:
        """Profile rules for ``get_data``; the generic checks run in ``_queries``."""

    def _check_availability_arguments(self, *, updated_after: datetime | None) -> None:
        """Profile rules for ``get_availability``."""

    # -- internals ----------------------------------------------------------

    def _fetch_structures(self, query: StructureQuery) -> tuple[str, StructureMessage]:
        url = _queries.render(query, self.api_version)
        body = self._prepare_structure_message(
            self._transport.get(url, accept=STRUCTURE_ACCEPT)
        )
        message = self._decode(
            url, lambda: _decode.read_structures(body, validate=self.validate)
        )
        return url, message

    def _resolve(
        self, agency: str, resource_id: str, version: str | None
    ) -> _ResolvedDataflow:
        _queries.check_concrete(agency, resource_id)
        self._check_version(version)
        cache_key = (agency, resource_id, version)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        query = _queries.structure_query(
            "dataflow",
            agency,
            resource_id,
            version,
            references="descendants",
            detail="full",
        )
        url = _queries.render(query, self.api_version)
        body = self._prepare_structure_message(
            self._transport.get(url, accept=STRUCTURE_ACCEPT)
        )
        message = self._decode(
            url, lambda: _decode.read_structures(body, validate=self.validate)
        )
        dataflow, schema = self._decode(url, lambda: _decode.dataflow_schema(message))
        resolved = _ResolvedDataflow(dataflow=dataflow, schema=schema)
        self._cache[cache_key] = resolved
        self._cache[(agency, resource_id, dataflow.version)] = resolved
        return resolved

    def _decode(self, url: str, decode: Callable[[], T]) -> T:
        try:
            return decode()
        except PysdmxError as exc:
            raise ServiceInternalError(
                f"Unusable response from {url}: {exc}", url=url, status_code=200
            ) from exc

    def _single(self, items: list[T], kind: str, url: str) -> T:
        if not items:
            raise ServiceNotFoundError(
                f"The service returned no {kind} for {url}", url=url, status_code=200
            )
        if len(items) > 1:
            raise ServiceInternalError(
                f"Expected one {kind} from {url}, got {len(items)}",
                url=url,
                status_code=200,
            )
        return items[0]
