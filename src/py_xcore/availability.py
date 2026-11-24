"""The result of an availability query, and its decoder.

Decoded here rather than by pysdmx. Since 1.22 pysdmx models these messages as
an ``AvailabilityConstraint`` (P-05), but ``read_sdmx`` recognises a message by
its schema URL alone (P-03), and xcore's availability messages name a data
schema (D-32). Returning pysdmx's type is a change to the public API, planned
separately.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pysdmx.errors import Invalid


@dataclass(frozen=True)
class Availability:
    """What a dataflow can answer, per the SDMX ``/availability`` resource.

    Attributes:
        dataflow_urn: URN of the dataflow the constraint is attached to, if any.
        values: Coded component id to the values available, in service order.
        time_range: ``(start, end)`` periods as sent by the service, or ``None``
            when nothing matched.
        observation_count: The ``obs_count`` annotation, or ``None`` if absent.
    """

    dataflow_urn: str | None
    values: dict[str, list[str]] = field(default_factory=dict)
    # (start, end) periods verbatim, from the first time range that parses;
    # None when observation_count == 0.
    time_range: tuple[str, str] | None = None
    observation_count: int | None = None


def parse_availability(body: bytes) -> Availability:
    """Decode an SDMX-JSON availability (data-constraint) message.

    Args:
        body: The raw response. An empty body means nothing matched.

    Returns:
        The decoded availability.

    Raises:
        Invalid: If the body is not a data-constraint message.
    """
    # WORKAROUND(P-05, P-03): pysdmx does not recognise an availability message
    # that names no structure schema, and the client's result type predates
    # pysdmx's AvailabilityConstraint.
    if not body.strip():
        return Availability(dataflow_urn=None, observation_count=0)
    try:
        decoded: object = json.loads(body)
    except json.JSONDecodeError as exc:
        raise Invalid("Availability response is not JSON", str(exc)) from exc
    constraint = _first_constraint(decoded)
    values, time_range = _regions(constraint)
    count = _observation_count(constraint)
    # WORKAROUND(D-41, D-49): an empty result pins an epoch sentinel time range
    # and emits empty value arrays; report neither as real coverage.
    if count == 0:
        time_range = None
    return Availability(
        dataflow_urn=_dataflow_urn(constraint),
        values=values,
        time_range=time_range,
        observation_count=count,
    )


def _first_constraint(decoded: object) -> dict[str, Any]:
    data = _dict(decoded, "message").get("data")
    constraints = _dict(data, "data").get("dataConstraints")
    if not isinstance(constraints, list) or not constraints:
        raise Invalid("No dataConstraints in the availability response")
    return _dict(constraints[0], "dataConstraints[0]")


def _regions(
    constraint: dict[str, Any],
) -> tuple[dict[str, list[str]], tuple[str, str] | None]:
    """Collect the available values and time range across the included regions.

    A component listed by several regions contributes each value once, in the
    order the service first sent it. Only the first time range that parses is
    reported: the period strings are not reliably comparable, so ranges from
    several regions are not merged.
    """
    values: dict[str, list[str]] = {}
    time_range: tuple[str, str] | None = None
    for raw_region in _list(constraint.get("cubeRegions"), "cubeRegions"):
        region = _dict(raw_region, "cubeRegions[]")
        # WORKAROUND(D-42): ``include`` is normative; xcore sometimes sends only
        # ``isIncluded``.
        include = region.get("include")
        if include is None:
            include = region.get("isIncluded", True)
        if not include:
            continue
        for raw_key_value in _list(region.get("keyValues"), "keyValues"):
            key_value = _dict(raw_key_value, "keyValues[]")
            component = _str(key_value.get("id"), "keyValues[].id")
            if "timeRange" in key_value:
                if time_range is None:
                    time_range = _time_range(key_value["timeRange"])
            else:
                known = values.setdefault(component, [])
                for value in _values(key_value.get("values")):
                    if value not in known:
                        known.append(value)
    return values, time_range


def _values(raw: object) -> list[str]:
    result: list[str] = []
    for item in _list(raw, "keyValues[].values"):
        if isinstance(item, str):
            result.append(item)
        else:
            result.append(_str(_dict(item, "values[]").get("value"), "values[].value"))
    return result


def _time_range(raw: object) -> tuple[str, str] | None:
    time_range = _dict(raw, "timeRange")
    start = _dict(time_range.get("startPeriod"), "startPeriod").get("period")
    end = _dict(time_range.get("endPeriod"), "endPeriod").get("period")
    if isinstance(start, str) and isinstance(end, str):
        return start, end
    return None


def _observation_count(constraint: dict[str, Any]) -> int | None:
    for raw in _list(constraint.get("annotations"), "annotations"):
        annotation = _dict(raw, "annotations[]")
        if annotation.get("id") != "obs_count":
            continue
        title = annotation.get("title")
        if isinstance(title, int):
            return title
        if isinstance(title, str) and title.strip().isdigit():
            return int(title)
    return None


def _dataflow_urn(constraint: dict[str, Any]) -> str | None:
    attachment = constraint.get("constraintAttachment")
    if not isinstance(attachment, dict):
        return None
    dataflows = attachment.get("dataflows")
    if isinstance(dataflows, list) and dataflows and isinstance(dataflows[0], str):
        return dataflows[0]
    return None


def _dict(value: object, where: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value


def _list(value: object, where: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value


def _str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise Invalid(
            f"Unexpected availability shape at {where}", f"got {type(value).__name__}"
        )
    return value
