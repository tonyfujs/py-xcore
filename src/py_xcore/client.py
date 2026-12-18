"""The generic SDMX-REST client and the xcore profile."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import TracebackType
from typing import Literal, Self, TypeVar

import httpx
from pysdmx.api.qb import (
    ApiVersion,
    AvailabilityQuery,
    DataFormat,
    DataQuery,
    StructureFormat,
    StructureQuery,
)
from pysdmx.errors import PysdmxError, Unauthorized
from pysdmx.io.pd import PandasDataset
from pysdmx.model import (
    AvailabilityConstraint,
    Codelist,
    Dataflow,
    DataStructureDefinition,
    Schema,
)
from pysdmx.model.message import StructureMessage

from py_xcore import _decode, _encode, _queries
from py_xcore._encode import MaintainableArtefact
from py_xcore._queries import Filters
from py_xcore._transport import ApiKeyAuth, Transport, parse_server_message
from py_xcore.errors import (
    QueryError,
    ServiceInternalError,
    ServiceNotFoundError,
    ServicePartialSuccessError,
    UnknownCodeError,
)
from py_xcore.submission import SubmissionReceipt

#: ``Accept`` header for structure and availability queries.
STRUCTURE_ACCEPT: str = StructureFormat.SDMX_JSON_2_0_0.value

#: ``Accept-Language`` of every data request. SDMX-CSV follows the caller's
#: locale, and pysdmx reads only the ``,`` fields and ``.`` decimals of this one.
DATA_LANGUAGE: str = "en"

#: ``Content-Type`` of a structure submission: SDMX-JSON 2.0.0.
STRUCTURE_CONTENT_TYPE: str = _encode.STRUCTURE_FORMAT.value

#: The header xcore reads its API key from.
API_KEY_HEADER: str = "x-api-key"

#: The language xcore submissions file names under. pysdmx hands the client
#: one name per artefact with no language attached (P-16).
NAME_LANGUAGE: str = "en"

#: Hosts a key may be sent to over plain ``http``: this machine only.
LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})

T = TypeVar("T")
Q = TypeVar("Q", DataQuery, AvailabilityQuery)


def _check_api_key(api_key: str, base_url: str) -> None:
    # The messages never repeat the key: an error is the first place it leaks.
    if not api_key or not (api_key.isascii() and api_key.isprintable()):
        raise ValueError(
            "api_key must be non-empty printable ASCII, and this one is not "
            f"({len(api_key)} characters); check how it was read"
        )
    if api_key != api_key.strip():
        raise ValueError(
            "api_key must be non-empty printable ASCII with no surrounding "
            "whitespace, and this one has some; strip it where it is read"
        )
    url = httpx.URL(base_url)
    if url.scheme != "https" and url.host not in LOOPBACK_HOSTS:
        raise ValueError(
            f"an api_key is sent only over https, and base_url uses {url.scheme}"
        )


@dataclass(frozen=True)
class _ResolvedDataflow:
    """What one ``references=descendants`` call yields, cached per client."""

    dataflow: Dataflow
    schema: Schema


class SdmxClient:
    """A client for any SDMX-REST 2.x service.

    Structures come back as pysdmx model objects, data as a pysdmx
    ``PandasDataset`` typed by the dataflow's schema, availability as a pysdmx
    ``AvailabilityConstraint``. Data and availability queries
    resolve the dataflow's schema first (one cached structure request), which is
    what validates keys, filters and their codes and settles the version sent.
    Data requests always carry ``Accept-Language: en``, because a service may
    format SDMX-CSV for the caller's locale and pysdmx reads only the English
    form (P-20).

    Args:
        base_url: The service root, e.g. ``https://stats.bis.org/api/v2``.
        api_version: The SDMX-REST version whose URL grammar to use. It also
            decides which parameters are legal; ``offset`` needs 2.2 or later.
        data_format: The format data is requested in. Must be one pysdmx can
            read: SDMX-CSV, or SDMX-ML with the ``pysdmx[xml]`` extra installed.
        validate: Run pysdmx's JSON-schema validation on structure and
            availability messages. Off by default because real services
            declare versions they do not emit.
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
        """Release the HTTP connection pool, if this client created it.

        A client that created its own pool raises ``RuntimeError`` on any
        request made after this. A client built on an ``http_client`` the caller
        passed in leaves it open, because the caller owns it: requests through
        this client keep working until the caller closes that ``http_client``.
        Leaving a ``with`` block calls this.
        """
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
            QueryError: If a vocabulary value is unknown.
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
            QueryError: If ``agency`` or ``resource_id`` is a wildcard.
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
            QueryError: If ``agency`` or ``resource_id`` is a wildcard.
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
            QueryError: If ``agency`` or ``resource_id`` is a wildcard.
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
            QueryError: If ``agency`` or ``resource_id`` is a wildcard.
            ServiceError: If the service fails the request or its answer is
                unusable.
        """
        return self._resolve(agency, resource_id, version).schema

    # -- availability -------------------------------------------------------

    def get_availability(
        self,
        agency: str,
        resource_id: str,
        version: str | None = None,
        *,
        key: str | None = None,
        filters: Filters | None = None,
        start_period: str | None = None,
        end_period: str | None = None,
        updated_after: datetime | None = None,
        component_id: str | None = None,
        mode: Literal["exact", "available"] = "exact",
    ) -> AvailabilityConstraint:
        """What the dataflow can answer for a query.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.
            key: Positional key over the non-time dimensions (``.`` separates
                dimensions, an empty part is a wildcard). ``,`` separates whole
                keys, as in :meth:`get_data`.
            filters: Component id to one value, or several (OR).
            start_period: Inclusive lower bound on the time dimension.
            end_period: Inclusive upper bound on the time dimension.
            updated_after: Timezone-aware cutoff.
            component_id: Restrict the answer to one component.
            mode: ``"exact"`` (values matching the query) or ``"available"``
                (values that would still match if the query were relaxed).

        Returns:
            pysdmx's availability constraint. ``obs_count`` is the number of
            observations the query would return, ``None`` if the service does
            not say. ``cube_region.key_values`` holds one entry per component:
            its ``values`` list the codes that hold data, and the time
            dimension's entry carries a ``time_range`` instead. ``reference``
            is the URN of the dataflow.

        Raises:
            UnknownCodeError: If ``key`` or ``filters`` holds a value that is
                not a code of its component; the availability request was
                not sent.
            QueryError: If an argument fails validation; the availability
                request was not sent.
            ServiceError: If the service fails the request or its answer is
                unusable: an empty body, a message pysdmx cannot read, or one
                that does not hold exactly one availability constraint.
        """

        def build(resolved: _ResolvedDataflow) -> AvailabilityQuery:
            self._check_availability_arguments(updated_after=updated_after)
            return _queries.availability_query(
                resolved.schema,
                agency=agency,
                resource_id=resource_id,
                version=resolved.dataflow.version,
                key=key,
                filters=filters,
                start_period=start_period,
                end_period=end_period,
                updated_after=updated_after,
                component_id=component_id,
                mode=mode,
            )

        _, query = self._build_query(agency, resource_id, version, build)
        url = _queries.render(query, self.api_version)
        raw = self._transport.get(url, accept=STRUCTURE_ACCEPT)
        body = self._prepare_availability_message(raw)
        return self._decode(
            url, lambda: _decode.read_availability(body, validate=self.validate)
        )

    # -- data ---------------------------------------------------------------

    def get_data(
        self,
        agency: str,
        resource_id: str,
        version: str | None = None,
        *,
        key: str | None = None,
        filters: Filters | None = None,
        start_period: str | None = None,
        end_period: str | None = None,
        updated_after: datetime | None = None,
        as_of: datetime | None = None,
        first_n_observations: int | None = None,
        last_n_observations: int | None = None,
        attributes: str | Sequence[str] = "dsd",
        measures: str | Sequence[str] = "all",
        limit: int | None = None,
        offset: int | None = None,
    ) -> PandasDataset:
        """Pull observations into a pandas-backed dataset.

        The dataflow's schema is resolved first (cached), so keys and filters
        are validated before anything is sent, the version in the URL is always
        explicit, and the frame's columns get the schema's data types.

        Args:
            agency: Agency id.
            resource_id: Dataflow id.
            version: Version, or ``None`` for the latest.
            key: Positional key over the non-time dimensions (``.`` separates
                dimensions, an empty part is a wildcard). ``,`` separates whole
                keys, so ``"A,B.X"`` is key ``A`` OR key ``B.X``; put several
                values on one dimension with ``filters``.
            filters: Component id to one value, or several (OR); values are
                sent verbatim. A value for a coded component must be one of
                its codes, unless it starts with an SDMX operator such as
                ``ne:`` or ``sw:``.
            start_period: Inclusive lower bound on the time dimension.
            end_period: Inclusive upper bound on the time dimension.
            updated_after: Timezone-aware cutoff; only later changes are
                returned. The dataset's ``action`` is then informational.
            as_of: Timezone-aware instant; the data comes back as it stood
                then (needs ``api_version`` 2.2 or later).
            first_n_observations: Keep the first N observations per series.
            last_n_observations: Keep the last N observations per series.
            attributes: The SDMX ``attributes`` parameter.
            measures: The SDMX ``measures`` parameter.
            limit: Page size.
            offset: Rows to skip (needs ``api_version`` 2.2 or later).

        Returns:
            One dataset; ``.data`` is the DataFrame, ``.structure`` the dataflow
            schema. An empty ``.data`` means the query was valid and matched
            no observation: a code that does not exist raises instead. Every
            dataset-level attribute has a key in ``.attributes``. One
            whose value is constant holds that value and its column is dropped; one
            whose value varies holds ``None`` and keeps its column, and is logged
            (D-53). A ``None`` does not by itself say whether the column is
            present, so check ``.data.columns`` when that matters. Rows that
            carry only attributes (SDMX-CSV 2.0 group or series
            rows) come back as rows with an empty ``TIME_PERIOD`` and a measure that
            is ``""`` when the DSD types it as a string and null when it is numeric
            (P-12).

        Raises:
            UnknownCodeError: If ``key`` or ``filters`` holds a value that is
                not a code of its component; the data request was not sent.
            QueryError: If an argument fails validation, or a parameter is
                not legal for ``api_version``; the data request was not
                sent.
            ServiceError: If the service fails the request or its answer is
                unusable.
        """

        def build(resolved: _ResolvedDataflow) -> DataQuery:
            self._check_data_arguments(
                resolved.schema,
                filters=filters,
                attributes=attributes,
                measures=measures,
                limit=limit,
                offset=offset,
            )
            return _queries.data_query(
                resolved.schema,
                agency=agency,
                resource_id=resource_id,
                version=resolved.dataflow.version,
                key=key,
                filters=filters,
                start_period=start_period,
                end_period=end_period,
                updated_after=updated_after,
                as_of=as_of,
                first_n_observations=first_n_observations,
                last_n_observations=last_n_observations,
                attributes=attributes,
                measures=measures,
                limit=limit,
                offset=offset,
            )

        resolved, query = self._build_query(agency, resource_id, version, build)
        url = _queries.render(query, self.api_version)
        # WORKAROUND(P-20): a service may write SDMX-CSV in the caller's
        # locale (`;` fields and `,` decimals under a French or German
        # Accept-Language), which pysdmx cannot read, so data is always
        # requested in English, whatever the HTTP client sends by default.
        body = self._transport.get(
            url, accept=self.data_format.value, accept_language=DATA_LANGUAGE
        )

        def decode() -> PandasDataset:
            return _decode.read_dataset(body, schema=resolved.schema)

        return self._decode(url, decode)

    # -- structure maintenance ----------------------------------------------

    def submit_structures(
        self, artefacts: Sequence[MaintainableArtefact]
    ) -> SubmissionReceipt:
        """Submit artefacts to the service in one message (``POST /structure``).

        This is how artefacts are created. SDMX-REST also lets a submission
        replace an artefact the service already holds, so a service may
        overwrite rather than refuse one that exists; read it back first when
        that matters. The request is sent once and never retried: if it breaks
        off, read the artefacts back before submitting again.

        Args:
            artefacts: pysdmx artefacts of any structure type: codelists,
                concept schemes, DSDs, dataflows, and so on. A DSD component
                coded by a codelist must name it in ``local_enum_ref``.

        Returns:
            The service's answer.

        Raises:
            ValueError: If nothing can be sent: ``artefacts`` is empty, names
                one artefact twice, or cannot be serialised by pysdmx.
            ServicePartialSuccessError: If the service stored only some of
                the artefacts (``207``).
            ServiceError: A subclass matching any other failure, such as
                ``ServiceConflictError`` for a submission that breaks the
                versioning rules or names missing references.
        """
        self._check_submission(artefacts)
        body = self._prepare_structure_submission(_encode.structure_message(artefacts))
        return self._write("POST", "/structure", body)

    def replace_structure(self, artefact: MaintainableArtefact) -> SubmissionReceipt:
        """Replace one artefact with a new definition (``PUT``).

        The artefact's type, agency, id and version decide the path, so the
        version must be exact: ``1.0.0-draft``, never ``~`` or a wildcard. The
        request is sent once and never retried.

        Args:
            artefact: The artefact's new, complete definition.

        Returns:
            The service's answer.

        Raises:
            ValueError: If nothing can be sent: the artefact's type has no
                SDMX-REST resource, a path segment is not one concrete id or
                version, or pysdmx cannot serialise it.
            ServiceError: A subclass matching the failure, such as
                ``ServiceNotFoundError`` when the service holds no such
                artefact.
        """
        self._check_submission([artefact])
        path = _queries.structure_path(
            _encode.resource_type(artefact),
            _encode.agency_id(artefact),
            artefact.id,
            artefact.version,
        )
        body = self._prepare_structure_submission(_encode.structure_message([artefact]))
        method, target = self._replace_target(path)
        return self._write(method, target, body)

    def delete_structure(
        self, artefact_type: str, agency: str, resource_id: str, version: str
    ) -> SubmissionReceipt:
        """Delete one artefact (``DELETE``).

        Every argument must name exactly one artefact: no wildcard, and an
        exact version rather than ``~`` or ``+``. The request is sent once and
        never retried.

        Args:
            artefact_type: The artefact type, e.g. ``"codelist"``.
            agency: The agency id.
            resource_id: The artefact id.
            version: The exact version, e.g. ``"1.0.0-draft"``.

        Returns:
            The service's answer.

        Raises:
            ValueError: If nothing can be sent because an argument does not
                name one artefact.
            ServiceError: A subclass matching the failure, such as
                ``ServiceNotFoundError`` for an artefact the service does not
                hold, or ``ServiceConflictError`` for one others reference.
        """
        path = _queries.structure_path(artefact_type, agency, resource_id, version)
        return self._write("DELETE", path, None)

    # -- hooks overridden by profiles ------------------------------------------

    def _prepare_structure_message(self, body: bytes) -> bytes:
        """Adjust a structure message before pysdmx decodes it. Identity here."""
        return body

    def _prepare_availability_message(self, body: bytes) -> bytes:
        """Adjust an availability message before pysdmx decodes it. Identity here."""
        return body

    def _check_submission(self, artefacts: Sequence[MaintainableArtefact]) -> None:
        """Profile rules for the artefacts of a write. Accepts all here."""

    def _prepare_structure_submission(self, body: bytes) -> bytes:
        """Adjust a structure message before it is submitted. Identity here."""
        return body

    def _structure_content_type(self) -> str:
        """The ``Content-Type`` a structure submission is labelled with."""
        return STRUCTURE_CONTENT_TYPE

    def _write_auth(self) -> httpx.Auth | None:
        """Credentials for a write; ``None`` keeps the HTTP client's own."""
        return None

    def _replace_target(self, path: str) -> tuple[str, str]:
        """The method and path a replacement is sent with: ``PUT`` on its own."""
        return "PUT", path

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
        raw = self._transport.get(url, accept=STRUCTURE_ACCEPT)
        body = self._decode(url, lambda: self._prepare_structure_message(raw))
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
        url, message = self._fetch_structures(query)
        dataflow, schema = self._decode(url, lambda: _decode.dataflow_schema(message))
        resolved = _ResolvedDataflow(dataflow=dataflow, schema=schema)
        self._cache[cache_key] = resolved
        self._cache[(agency, resource_id, dataflow.version)] = resolved
        return resolved

    def _build_query(
        self,
        agency: str,
        resource_id: str,
        version: str | None,
        build: Callable[[_ResolvedDataflow], Q],
    ) -> tuple[_ResolvedDataflow, Q]:
        """Resolve the dataflow and build a query checked against its schema.

        A code list can grow while a client is open. When a code is refused
        on the strength of a cached schema, the schema is read again, once,
        and the query rebuilt, so only a code the service does not have now
        is refused.
        """
        was_cached = (agency, resource_id, version) in self._cache
        resolved = self._resolve(agency, resource_id, version)
        try:
            return resolved, build(resolved)
        except UnknownCodeError:
            if not was_cached:
                raise
        self._cache = {
            key: value for key, value in self._cache.items() if value is not resolved
        }
        resolved = self._resolve(agency, resource_id, version)
        return resolved, build(resolved)

    def _write(self, method: str, path: str, body: bytes | None) -> SubmissionReceipt:
        auth = self._write_auth()
        content_type = self._structure_content_type() if body is not None else None
        try:
            status, answer = self._transport.send(
                method, path, content=body, content_type=content_type, auth=auth
            )
        finally:
            # Whatever happened, the service may now hold other structures
            # than the cached schemas were built from.
            self._cache.clear()
        url = f"{self._transport.base_url}{path}"
        server_message = (
            parse_server_message(answer, status) if answer.strip() else None
        )
        if status == 207:
            raise ServicePartialSuccessError(
                f"HTTP 207 from {url}: the service stored only some of the "
                "artefacts; read them back to learn which",
                url=url,
                status_code=status,
                server_message=server_message,
            )
        return SubmissionReceipt(
            status_code=status, url=url, server_message=server_message
        )

    def _decode(self, query: str, decode: Callable[[], T]) -> T:
        url = self._transport.url_of(query)
        try:
            return decode()
        except PysdmxError as exc:
            raise ServiceInternalError(
                f"Unusable response from {url}: {exc}", url=url, status_code=200
            ) from exc

    def _single(self, items: list[T], kind: str, query: str) -> T:
        url = self._transport.url_of(query)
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


class XcoreClient(SdmxClient):
    """`SdmxClient` configured for the xcore service.

    Every difference from the base class answers an entry in
    ``docs/api/DEVIATIONS.md`` or ``docs/upstream/pysdmx-issues.md`` and is
    listed in ``docs/upstream/workarounds.md`` with the condition for its
    removal. Arguments are those of :class:`SdmxClient`, plus ``api_key``;
    ``api_version`` defaults to SDMX-REST 2.2.2 because xcore implements the
    ``limit`` and ``offset`` parameters that arrived in that revision.
    ``get_structures`` returns only the artefact arrays the client consumes;
    the others are dropped before decoding (P-04). ``get_availability`` reports
    a query that matches nothing with an observation count of zero and no key
    values, where xcore sends empty value lists and a 1970 time range (D-41,
    D-49). ``get_data`` with an ``as_of`` earlier than the data set's first
    publication raises ``ServiceNotFoundError``, as for a dataflow that does
    not exist (D-33).

    Reads are anonymous. Writes need the API key the xcore team issues for the
    instance, which is sent as an ``x-api-key`` header on writes only. The
    gateway in front of xcore refuses ``PUT`` and ``DELETE`` whatever the
    credentials (D-63), so ``replace_structure`` first reads the artefact (an
    absent one raises ``ServiceNotFoundError``), then submits it by ``POST
    /structure``, which xcore treats as a replacement. ``delete_structure``
    raises ``ServiceForbiddenError`` until the gateway is fixed.

    Dataset writes are not available yet. xcore is not yet configured to load
    or update data through its API (``POST /data/...`` answers ``400 Unknown
    method: post for service: dataV3``, observed 2026-11-12), so ``py_xcore``
    has no method to create, update or delete datasets. Those helpers will be
    added once the service supports data loads.

    Args:
        base_url: The service root, e.g.
            ``https://idpms-qa.worldbank.org/disseminate/sdmx``.
        api_version: The SDMX-REST version whose URL grammar to use.
        data_format: The format data is requested in.
        validate: Run pysdmx's JSON-schema validation on structure messages.
        timeout: Seconds to wait for a response.
        http_client: An existing ``httpx.Client`` to send through. Do not give
            it the key as a default header: it would then travel on every read,
            and across redirects.
        api_key: The key for this instance, needed only to write. Each
            instance (DEV, QA, PROD) has its own, so read it from where you keep
            secrets, e.g. ``api_key=os.environ["XCORE_TOKEN"]``.

    Raises:
        ValueError: If ``data_format`` is an SDMX-JSON format, if ``api_key``
            is empty, is not printable ASCII or has surrounding whitespace, or
            if a key is given with a base URL that is not ``https`` (this
            machine excepted).
    """

    def __init__(
        self,
        base_url: str,
        *,
        api_version: ApiVersion = ApiVersion.V2_2_2,
        data_format: DataFormat = DataFormat.SDMX_CSV_2_0_0,
        validate: bool = False,
        timeout: float = 60.0,
        http_client: httpx.Client | None = None,
        api_key: str | None = None,
    ) -> None:
        if api_key is not None:
            _check_api_key(api_key, base_url)
        # WORKAROUND(D-14): limit/offset are SDMX-REST 2.2 surface that xcore
        # implements on an otherwise 2.0.0 service.
        super().__init__(
            base_url,
            api_version=api_version,
            data_format=data_format,
            validate=validate,
            timeout=timeout,
            http_client=http_client,
        )
        self._auth = None if api_key is None else ApiKeyAuth(API_KEY_HEADER, api_key)

    def _write_auth(self) -> httpx.Auth:
        """The key, or a refusal before anything is sent.

        Returns:
            The credential for this instance.

        Raises:
            Unauthorized: If the client was built without ``api_key``.
        """
        if self._auth is None:
            raise Unauthorized(
                "This XcoreClient has no API key",
                "writes need one; pass api_key=... when creating the client",
            )
        return self._auth

    def _structure_content_type(self) -> str:
        """Label submissions so that the service reads them."""
        # WORKAROUND(D-65): xcore reads a submitted body only when it is
        # labelled application/json; under the SDMX-JSON media type it answers
        # as if nothing had been sent.
        return "application/json"

    def _prepare_structure_submission(self, body: bytes) -> bytes:
        """Give every name and description its localised map."""
        # WORKAROUND(P-16): pysdmx writes `name` without `names`; the bodies
        # proven on xcore carry both.
        return _encode.add_localised_text(body, NAME_LANGUAGE)

    def _replace_target(self, path: str) -> tuple[str, str]:
        """Replace by ``POST /structure``, once the artefact is known to exist.

        Args:
            path: The artefact's own path, which ``PUT`` would address.

        Returns:
            ``("POST", "/structure")``.

        Raises:
            Unauthorized: If the client has no API key; nothing is sent.
            ServiceNotFoundError: If the service holds no such artefact; only
                the anonymous read is sent.
        """
        self._write_auth()
        # WORKAROUND(D-63): the gateway refuses PUT, and xcore replaces an
        # artefact it holds when the same one is POSTed again (observed
        # 2026-11-19). A POST also creates a missing artefact, which nothing
        # could then delete, so check that it exists first, as PUT would.
        try:
            self._transport.get(path, accept=STRUCTURE_ACCEPT)
        except ServiceNotFoundError as exc:
            raise ServiceNotFoundError(
                f"{exc.url} holds nothing to replace; create it with submit_structures",
                url=exc.url,
                status_code=exc.status_code,
                server_message=exc.server_message,
            ) from exc
        return "POST", "/structure"

    def _check_submission(self, artefacts: Sequence[MaintainableArtefact]) -> None:
        """Refuse what xcore has not been observed to handle safely.

        Args:
            artefacts: The artefacts about to be written.

        Raises:
            ValueError: If one is a partial item scheme.
        """
        # Not a workaround: what xcore does with `isPartial: true` is listed as
        # unverified in DEVIATIONS.md, and a service that ignored the flag would
        # replace the whole scheme with the few items sent.
        partial = [
            artefact.short_urn
            for artefact in artefacts
            if getattr(artefact, "is_partial", False)
        ]
        if partial:
            raise ValueError(
                f"{', '.join(partial)} is a partial item scheme; xcore has not "
                "been observed to update one in place, so send the full scheme"
            )

    def _prepare_structure_message(self, body: bytes) -> bytes:
        """Keep only the artefact arrays the client consumes."""
        # WORKAROUND(P-04): pysdmx rejects xcore's metadataStructures, which
        # every descendants query carries.
        return _decode.keep_structure_arrays(body)

    def _prepare_availability_message(self, body: bytes) -> bytes:
        """Repair what xcore's availability messages get wrong (D-41, D-42, D-49)."""
        return _decode.repair_availability(body)

    def _check_version(self, version: str | None) -> None:
        """Reject version tokens this service cannot resolve.

        Args:
            version: The version token, if any.

        Raises:
            QueryError: If the token is one the service cannot resolve.
        """
        # WORKAROUND(D-04): the SDMX "latest stable" operator resolves to
        # nothing on this service, so `+` must never be sent.
        if version == "+":
            raise QueryError(
                "version '+' is not resolvable by xcore; use None for the "
                "latest version"
            )
        # Not a workaround: `all` is the SDMX 2.1 idiom for every version and
        # is not an SDMX 3.0 version token at all, so reject it here with a
        # message that says what to do.
        if version == "all":
            raise QueryError(
                "version 'all' is an SDMX 2.1 idiom, not a version token; use "
                "None for the latest version"
            )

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
        """Reject the parameter values on which xcore silently loses data."""
        # WORKAROUND(D-11): any attributes value other than all/dsd strips
        # every attribute with a 200.
        if attributes not in ("all", "dsd"):
            raise QueryError(
                f"attributes must be 'all' or 'dsd' on xcore, got {attributes!r}"
            )
        # WORKAROUND(D-12): any measures value other than all strips the measure
        # and shifts an attribute into its place.
        if measures != "all":
            raise QueryError(f"measures must be 'all' on xcore, got {measures!r}")
        # WORKAROUND(D-14): offset without limit returns nothing.
        if offset is not None and limit is None:
            raise QueryError(
                "offset without limit returns nothing on xcore; pass limit too"
            )
        # WORKAROUND(D-13): the time dimension needs a range operator, which
        # equality filters cannot express.
        if filters and _queries.TIME_DIMENSION in filters:
            raise QueryError(
                "xcore requires an operator on TIME_PERIOD; "
                "use start_period/end_period instead of filters"
            )

    def _check_availability_arguments(self, *, updated_after: datetime | None) -> None:
        """Reject the availability parameter xcore validates and then ignores."""
        # WORKAROUND(D-17): updatedAfter is format-checked then ignored.
        if updated_after is not None:
            raise QueryError(
                "xcore ignores updatedAfter on /availability; do not pass it"
            )
