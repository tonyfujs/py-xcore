"""Build pysdmx query objects from user arguments, with the generic checks.

Everything here is valid against any SDMX-REST 2.x service. Profile-specific
rules live in the client subclasses.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Literal

from pysdmx.api.dc.query import LogicalOperator, MultiFilter, Operator, TextFilter
from pysdmx.api.qb import (
    ApiVersion,
    AvailabilityMode,
    AvailabilityQuery,
    DataContext,
    DataQuery,
    StructureDetail,
    StructureQuery,
    StructureReference,
    StructureType,
)
from pysdmx.errors import Invalid
from pysdmx.model import Codelist, Schema

from py_xcore.errors import QueryError, UnknownCodeError

#: SDMX 3.0 fixes the id of the time dimension.
TIME_DIMENSION: str = "TIME_PERIOD"

#: Packaging requested for every data query: one row per observation.
OBSERVATION_DIMENSION: str = "AllDimensions"

#: What a ``c[...]`` filter value may start with to say how it is compared. A
#: value that carries one is a pattern or a bound, not a code.
FILTER_OPERATORS: tuple[str, ...] = (
    "eq:",
    "ne:",
    "lt:",
    "le:",
    "gt:",
    "ge:",
    "co:",
    "nc:",
    "sw:",
    "ew:",
)

#: Key parts that stand for every value of their dimension.
KEY_WILDCARDS: frozenset[str] = frozenset({"", "*"})

#: How many near matches an unknown code is answered with.
MAX_SUGGESTIONS: int = 3

Filters = Mapping[str, str | Sequence[str]]
Query = DataQuery | StructureQuery | AvailabilityQuery


def check_concrete(agency: str, resource_id: str) -> None:
    """Reject wildcard or union ids where a single artefact is required.

    Args:
        agency: The agency id.
        resource_id: The artefact id.

    Raises:
        QueryError: If either is empty or contains ``*`` or ``,``.
    """
    for label, value in (("agency", agency), ("resource_id", resource_id)):
        if not value or "*" in value or "," in value:
            raise QueryError(f"{label} must name one artefact, got {value!r}")


def check_paging(limit: int | None, offset: int | None) -> None:
    """Reject degenerate paging values.

    Args:
        limit: Maximum number of observations, if any.
        offset: Number of observations to skip, if any.

    Raises:
        QueryError: If ``limit < 1`` or ``offset < 0``.
    """
    if limit is not None and limit < 1:
        raise QueryError(f"limit must be >= 1, got {limit}")
    if offset is not None and offset < 0:
        raise QueryError(f"offset must be >= 0, got {offset}")


def check_observation_counts(first_n: int | None, last_n: int | None) -> None:
    """Reject non-positive first/last-N counts.

    Args:
        first_n: ``firstNObservations``, if any.
        last_n: ``lastNObservations``, if any.

    Raises:
        QueryError: If either is below 1.
    """
    for label, value in (
        ("first_n_observations", first_n),
        ("last_n_observations", last_n),
    ):
        if value is not None and value < 1:
            raise QueryError(f"{label} must be >= 1, got {value}")


def check_updated_after(updated_after: datetime | None) -> None:
    """Require a timezone-aware ``updated_after``.

    Args:
        updated_after: The cutoff, if any.

    Raises:
        QueryError: If the datetime is naive.
    """
    _check_aware(updated_after, "updated_after")


def check_as_of(as_of: datetime | None) -> None:
    """Require a timezone-aware ``as_of``.

    Args:
        as_of: The instant the data is wanted as of, if any.

    Raises:
        QueryError: If the datetime is naive.
    """
    _check_aware(as_of, "as_of")


def _check_aware(value: datetime | None, name: str) -> None:
    if value is not None and value.tzinfo is None:
        raise QueryError(
            f"{name} must be timezone-aware, e.g. datetime(2024, 1, 1, tzinfo=UTC)"
        )


#: Characters a caller-supplied query value must not contain, because they
#: would change the request rather than travel as data. ``#`` is absent by
#: design: the transport percent-encodes it, so it reaches the service intact.
UNSAFE_IN_QUERY: frozenset[str] = frozenset({"&"})


def check_url_safe(value: str, where: str) -> None:
    """Reject a caller-supplied value that would change the request.

    Args:
        value: The value as the caller supplied it.
        where: What the value is, named for the error message.

    Raises:
        QueryError: If the value contains a character that separates one query
            parameter from the next.
    """
    unsafe = sorted(UNSAFE_IN_QUERY.intersection(value))
    if unsafe:
        raise QueryError(
            f"{where} contains {''.join(unsafe)!r}, which would change the "
            f"request rather than filter it, got {value!r}"
        )


#: Characters that must never appear in a URL path segment: each would end the
#: segment, the path or the query, silently retargeting the request.
UNSAFE_IN_PATH: frozenset[str] = frozenset({"/", "?", "#"})


def check_path_safe(value: str | None, where: str) -> None:
    """Reject a value that would break out of its URL path segment.

    Args:
        value: The value as the caller supplied it, if any.
        where: What the value is, named for the error message.

    Raises:
        QueryError: If the value contains a character that cannot appear in a
            path segment.
    """
    if value is None:
        return
    unsafe = sorted(UNSAFE_IN_PATH.intersection(value))
    if unsafe:
        raise QueryError(
            f"{where} contains {''.join(unsafe)!r}, which cannot appear in a "
            f"URL path segment, got {value!r}"
        )


def non_time_dimensions(schema: Schema) -> list[str]:
    """The dimension ids a positional key covers, in DSD order.

    Args:
        schema: The dataflow schema.

    Returns:
        Every dimension id except ``TIME_PERIOD``.
    """
    return [c.id for c in schema.components.dimensions if c.id != TIME_DIMENSION]


def check_key(key: str | None, schema: Schema) -> None:
    """Reject a positional key that is malformed or unusable in a URL path.

    A key names the non-time dimensions in DSD order, separated by ``.``; an
    empty part is a wildcard. ``,`` separates whole keys, each matched on its
    own (a union), so every one of them is checked: it must select something
    and must survive URL path resolution.

    Args:
        key: One dot-separated key, or several joined by ``,``, if any.
        schema: The dataflow schema.

    Raises:
        QueryError: If a key has more parts than the dataflow has non-time
            dimensions, selects nothing but wildcards, or contains a character
            that cannot appear in a path segment.
    """
    if key is None:
        return
    allowed = non_time_dimensions(schema)
    members = key.split(",")
    is_union = len(members) > 1
    for member in members:
        parts = member.split(".")
        if len(parts) > len(allowed):
            subject = f"{member!r} in key {key!r}" if is_union else f"key {key!r}"
            advice = "filter the time dimension with start_period/end_period"
            if is_union:
                advice += (
                    "; ',' separates whole keys, so put several values on one "
                    "dimension with filters"
                )
            raise QueryError(
                f"{subject} has {len(parts)} parts but the dataflow has "
                f"{len(allowed)} non-time dimensions ({', '.join(allowed)}); {advice}"
            )
        if not any(parts):
            if is_union:
                raise QueryError(
                    f"key {key!r} holds a key that selects nothing but wildcards "
                    f"({member!r}), which would request every series; remove it"
                )
            raise QueryError(
                f"key {key!r} selects nothing but wildcards; pass key=None to "
                "request every series"
            )
        for index, part in enumerate(parts):
            check_path_safe(part, f"key part {index}")


def check_filters(filters: Filters | None, schema: Schema) -> None:
    """Reject filters on components the dataflow does not have.

    Args:
        filters: Component id to value(s), if any.
        schema: The dataflow schema.

    Raises:
        QueryError: If a key is not a component id, if a value is empty, or if
            a value would change the request rather than filter it.
    """
    if not filters:
        return
    known = {c.id for c in schema.components}
    unknown = sorted(set(filters) - known)
    if unknown:
        raise QueryError(
            f"unknown component id(s) {', '.join(unknown)}; "
            f"the dataflow has {', '.join(sorted(known))}"
        )
    for component, value in filters.items():
        supplied = [value] if isinstance(value, str) else list(value)
        if not supplied or not all(supplied):
            raise QueryError(
                f"filters[{component!r}] needs at least one value, got {value!r}"
            )
        for item in supplied:
            check_url_safe(item, f"filters[{component!r}]")


def codes_by_component(schema: Schema) -> dict[str, frozenset[str]]:
    """The codes each coded component of a dataflow accepts.

    Args:
        schema: The dataflow schema.

    Returns:
        Component id to code ids, for every component enumerated by a code
        list. A component with no enumeration, or with one of another kind, is
        left out: its values cannot be checked.
    """
    codes: dict[str, frozenset[str]] = {}
    for component in schema.components:
        enumeration = component.enumeration
        if isinstance(enumeration, Codelist):
            codes[component.id] = frozenset(code.id for code in enumeration.codes)
    return codes


def _unknown_code_error(
    component: str, unknown: list[str], known: frozenset[str], where: str
) -> UnknownCodeError:
    quoted = ", ".join(repr(code) for code in unknown)
    noun = "is not a code" if len(unknown) == 1 else "are not codes"
    message = f"{component}: {quoted} {noun} of this component ({where})"
    near = difflib.get_close_matches(unknown[0], sorted(known), n=MAX_SUGGESTIONS)
    if near:
        message += f"; did you mean {', '.join(repr(code) for code in near)}?"
    message += f" It has {len(known)} codes; get_schema() lists them"
    return UnknownCodeError(message, component=component, codes=tuple(unknown))


def check_codes(key: str | None, filters: Filters | None, schema: Schema) -> None:
    """Reject a code that its component's code list does not hold.

    Call it after :func:`check_key` and :func:`check_filters`, which settle
    that the key has no more parts than the dataflow has dimensions and that
    every filter names a component. A key part that is empty or ``*`` is a
    wildcard. A filter value is sent verbatim, where ``,`` joins alternatives,
    so each alternative is checked on its own. One that starts with an
    operator (``ne:``, ``sw:``, ...) is a pattern or a bound and is not
    checked, and neither is a value for a component that has no code list.

    Args:
        key: One dot-separated key, or several joined by ``,``, if any.
        filters: Component id to value(s), if any.
        schema: The dataflow schema.

    Raises:
        UnknownCodeError: If a key part or a filter value is not a code of its
            component. It names the first component at fault and every
            unknown value given for it.
    """
    codes = codes_by_component(schema)
    if key is not None:
        dimensions = non_time_dimensions(schema)
        given: dict[str, list[str]] = {}
        for member in key.split(","):
            for dimension, part in zip(dimensions, member.split("."), strict=False):
                if part not in KEY_WILDCARDS:
                    given.setdefault(dimension, []).append(part)
        for dimension, parts in given.items():
            _check_component_codes(dimension, parts, codes, f"key {key!r}")
    for component, value in (filters or {}).items():
        supplied = [value] if isinstance(value, str) else list(value)
        # A value is sent verbatim, and there a ``,`` joins alternatives.
        operands = [operand for item in supplied for operand in item.split(",")]
        plain = [
            operand
            for operand in operands
            if operand and not operand.startswith(FILTER_OPERATORS)
        ]
        _check_component_codes(component, plain, codes, f"filters[{component!r}]")


def _check_component_codes(
    component: str, values: list[str], codes: dict[str, frozenset[str]], where: str
) -> None:
    known = codes.get(component)
    if known is None:
        return
    unknown = list(dict.fromkeys(value for value in values if value not in known))
    if unknown:
        raise _unknown_code_error(component, unknown, known, where)


def check_component_id(component_id: str | None, schema: Schema) -> None:
    """Reject a component id the dataflow does not have.

    Args:
        component_id: The component to restrict an availability query to.
        schema: The dataflow schema.

    Raises:
        QueryError: If the id is not a component of the dataflow.
    """
    if component_id is None:
        return
    known = {c.id for c in schema.components}
    if component_id not in known:
        raise QueryError(
            f"unknown component id {component_id!r}; "
            f"the dataflow has {', '.join(sorted(known))}"
        )


def build_components(
    filters: Filters | None, start_period: str | None, end_period: str | None
) -> MultiFilter | None:
    """Translate filters and the time window into a pysdmx filter tree.

    Args:
        filters: Component id to one value (equality) or several (OR).
        start_period: Inclusive lower bound on ``TIME_PERIOD``.
        end_period: Inclusive upper bound on ``TIME_PERIOD``.

    Returns:
        An AND of every condition, or ``None`` when there is none.
    """
    parts: list[TextFilter] = []
    for component, value in (filters or {}).items():
        if isinstance(value, str):
            parts.append(TextFilter(component, Operator.EQUALS, value))
        else:
            parts.append(TextFilter(component, Operator.IN, list(value)))
    if start_period is not None:
        check_url_safe(start_period, "start_period")
        parts.append(
            TextFilter(TIME_DIMENSION, Operator.GREATER_THAN_OR_EQUAL, start_period)
        )
    if end_period is not None:
        check_url_safe(end_period, "end_period")
        parts.append(
            TextFilter(TIME_DIMENSION, Operator.LESS_THAN_OR_EQUAL, end_period)
        )
    if not parts:
        return None
    return MultiFilter(parts, LogicalOperator.AND)


def structure_query(
    artefact_type: str,
    agency: str,
    resource_id: str,
    version: str | None,
    *,
    references: str,
    detail: str,
) -> StructureQuery:
    """Build a structure query.

    Args:
        artefact_type: SDMX artefact type, e.g. ``"dataflow"``, or ``"*"``.
        agency: Agency id or ``"*"``.
        resource_id: Artefact id or ``"*"``.
        version: Version token, or ``None`` to let the service pick the latest.
        references: ``references`` value: ``none``, ``parents``, ``children``,
            ``descendants``, ``all``, ... or an artefact type.
        detail: ``detail`` value: ``full``, ``allstubs``, ``referencestubs``, ...

    Returns:
        The query.

    Raises:
        QueryError: If a vocabulary value is unknown to pysdmx.
    """
    check_path_safe(agency, "agency")
    check_path_safe(resource_id, "resource_id")
    check_path_safe(version, "version")
    try:
        artefact = StructureType(artefact_type)
    except ValueError as exc:
        raise QueryError(f"unknown artefact type {artefact_type!r}") from exc
    try:
        references_value = StructureReference(references)
    except ValueError as exc:
        raise QueryError(f"unknown references value {references!r}") from exc
    try:
        detail_value = StructureDetail(detail)
    except ValueError as exc:
        raise QueryError(f"unknown detail value {detail!r}") from exc
    return StructureQuery(
        artefact_type=artefact,
        agency_id=agency,
        resource_id=resource_id,
        version=version if version is not None else "~",
        detail=detail_value,
        references=references_value,
    )


#: One concrete id or version: SDMX's id characters, plus the dot of nested
#: agency ids and of versions. No wildcard, version operator or separator.
CONCRETE_SEGMENT: re.Pattern[str] = re.compile(r"[A-Za-z0-9_@$.\-]+")


def structure_path(
    artefact_type: str, agency: str, resource_id: str, version: str
) -> str:
    """Build the path that addresses exactly one artefact, for a write.

    Unlike :func:`structure_query`, nothing here may be a wildcard or a version
    operator: a write must never resolve to "the latest" or to several
    artefacts.

    Args:
        artefact_type: SDMX artefact type, e.g. ``"codelist"``.
        agency: Agency id.
        resource_id: Artefact id.
        version: The exact version, e.g. ``"1.0.0-draft"``.

    Returns:
        The path, e.g. ``/structure/codelist/AGENCY/CL_X/1.0.0-draft``.

    Raises:
        QueryError: If the type is unknown or ``*``, or a segment is not one
            concrete id or version.
    """
    try:
        artefact = StructureType(artefact_type)
    except ValueError as exc:
        raise QueryError(f"unknown artefact type {artefact_type!r}") from exc
    if artefact is StructureType.ALL:
        raise QueryError("artefact type '*' does not name one resource")
    for label, value in (
        ("agency", agency),
        ("resource_id", resource_id),
        ("version", version),
    ):
        if not CONCRETE_SEGMENT.fullmatch(value):
            raise QueryError(
                f"{label} must name one artefact, with no wildcard, version "
                f"operator or separator, got {value!r}"
            )
    return f"/structure/{artefact.value}/{agency}/{resource_id}/{version}"


def data_query(
    schema: Schema,
    *,
    agency: str,
    resource_id: str,
    version: str,
    key: str | None,
    filters: Filters | None,
    start_period: str | None,
    end_period: str | None,
    updated_after: datetime | None,
    as_of: datetime | None,
    first_n_observations: int | None,
    last_n_observations: int | None,
    attributes: str | Sequence[str],
    measures: str | Sequence[str],
    limit: int | None,
    offset: int | None,
) -> DataQuery:
    """Build a data query after running every generic check.

    Args:
        schema: The dataflow schema, used to validate ``key`` and ``filters``.
        agency: Agency id.
        resource_id: Dataflow id.
        version: Resolved dataflow version.
        key: Positional key over the non-time dimensions, if any.
        filters: Component id to value(s), if any.
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff, if any.
        as_of: Timezone-aware instant the data is wanted as of, if any.
        first_n_observations: ``firstNObservations``, if any.
        last_n_observations: ``lastNObservations``, if any.
        attributes: The ``attributes`` parameter (pysdmx default ``"dsd"``).
        measures: The ``measures`` parameter (pysdmx default ``"all"``).
        limit: Page size, if any.
        offset: Rows to skip, if any.

    Returns:
        The query.

    Raises:
        QueryError: From the generic checks.
    """
    check_path_safe(agency, "agency")
    check_path_safe(resource_id, "resource_id")
    check_path_safe(version, "version")
    check_key(key, schema)
    check_filters(filters, schema)
    check_codes(key, filters, schema)
    check_paging(limit, offset)
    check_observation_counts(first_n_observations, last_n_observations)
    check_updated_after(updated_after)
    check_as_of(as_of)
    for label, selection in (("attributes", attributes), ("measures", measures)):
        values = [selection] if isinstance(selection, str) else list(selection)
        for value in values:
            check_url_safe(value, label)
    return DataQuery(
        context=DataContext.DATAFLOW,
        agency_id=agency,
        resource_id=resource_id,
        version=version,
        key=key if key is not None else "*",
        components=build_components(filters, start_period, end_period),
        updated_after=updated_after,
        as_of=as_of,
        first_n_obs=first_n_observations,
        last_n_obs=last_n_observations,
        obs_dimension=OBSERVATION_DIMENSION,
        attributes=attributes,
        measures=measures,
        offset=offset if offset is not None else 0,
        limit=limit,
    )


def availability_query(
    schema: Schema,
    *,
    agency: str,
    resource_id: str,
    version: str,
    key: str | None,
    filters: Filters | None,
    start_period: str | None,
    end_period: str | None,
    updated_after: datetime | None,
    component_id: str | None,
    mode: Literal["exact", "available"],
) -> AvailabilityQuery:
    """Build an availability query after running the generic checks.

    Args:
        schema: The dataflow schema, used to validate ``key`` and ``filters``.
        agency: Agency id.
        resource_id: Dataflow id.
        version: Resolved dataflow version.
        key: Positional key over the non-time dimensions, if any.
        filters: Component id to value(s), if any.
        start_period: Inclusive lower bound on the time dimension.
        end_period: Inclusive upper bound on the time dimension.
        updated_after: Timezone-aware cutoff, if any.
        component_id: Restrict the answer to one component, if given.
        mode: ``"exact"`` or ``"available"``.

    Returns:
        The query.

    Raises:
        QueryError: From the generic checks.
    """
    check_path_safe(agency, "agency")
    check_path_safe(resource_id, "resource_id")
    check_path_safe(version, "version")
    check_key(key, schema)
    check_filters(filters, schema)
    check_codes(key, filters, schema)
    check_component_id(component_id, schema)
    check_updated_after(updated_after)
    return AvailabilityQuery(
        context=DataContext.DATAFLOW,
        agency_id=agency,
        resource_id=resource_id,
        version=version,
        key=key if key is not None else "*",
        component_id=component_id if component_id is not None else "*",
        components=build_components(filters, start_period, end_period),
        updated_after=updated_after,
        mode=AvailabilityMode(mode),
    )


def render(query: Query, api_version: ApiVersion) -> str:
    """The path-and-query string for ``query`` under ``api_version``.

    Args:
        query: A pysdmx query object.
        api_version: The SDMX-REST version whose grammar to use.

    Returns:
        A string starting with ``/``; defaults are omitted.

    Raises:
        QueryError: If the query uses a parameter the version lacks.
    """
    try:
        return query.get_url(api_version, True)
    except Invalid as exc:
        raise QueryError(str(exc)) from exc
