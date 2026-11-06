"""Multi-request invariants for the live probe run.

A single response can only be checked against an expectation written down in
advance. The checks here need no expectation: they compare two or more
responses that a correct service must make agree — the pages of a paged query
against the unpaged one, the CSV rendering against the JSON one, a filtered
query against the unfiltered one filtered locally. That is what makes them
effective against silent data loss, which is the one class of defect a status
code cannot reveal.

Every comparison decodes each response against **its own** ``structures``
block. Observation keys are positional indices into that block, and the
indices change from query to query (D-24), so decoding one response with
another's structure is exactly the mistake these checks exist to catch.

The decoder is deliberately independent of ``py_xcore``: the client carries
workarounds for this service's defects, and decoding through it would hide the
very behaviour under test.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Final

from _probe_manifest import Response, observation_count

#: A logical observation key: ``((dimension id, code), ...)`` sorted by id, so
#: the same observation has the same key under any packaging.
ObsKey = tuple[tuple[str, str], ...]

#: What an observation carries: ``((component id, value), ...)`` sorted by id.
ObsValue = tuple[tuple[str, Any], ...]

#: Fetches a manifest-shaped request and returns its response. The runner
#: supplies it, so invariants never touch the network themselves.
Fetch = Callable[[dict[str, Any]], Response]


@dataclass
class Outcome:
    """The result of one invariant.

    Attributes:
        holds: Whether the invariant held.
        detail: One or two sentences saying what was compared and found.
        evidence: Short facts worth quoting in the report.
    """

    holds: bool
    detail: str
    evidence: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------
# Decoding
# ----------------------------------------------------------------------


def _code(value: dict[str, Any]) -> str:
    return str(value.get("id", value.get("value", value.get("name"))))


def _normalise(value: Any) -> Any:
    """Make JSON numbers and CSV strings comparable."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return round(number, 9) if math.isfinite(number) else str(value)


def _attribute_value(definition: dict[str, Any], raw: Any) -> Any:
    """Resolve one attribute slot: an index into ``values``, or an inline value.

    The service indexes coded attributes but writes uncoded ones inline with an
    empty ``values`` array (``SOURCE`` on MILLED_RICE), so both are handled.
    """
    values = definition.get("values") or []
    if isinstance(raw, int) and not isinstance(raw, bool) and raw < len(values):
        return _code(values[raw])
    return raw


def _key(dims: list[dict[str, Any]], indices: str) -> list[tuple[str, str]]:
    if not dims:
        return []
    return [
        (str(dim["id"]), _code(dim["values"][int(i)]))
        for dim, i in zip(dims, indices.split(":"), strict=True)
    ]


def _observation(
    array: list[Any], structure: dict[str, Any], extra: list[tuple[str, Any]]
) -> ObsValue:
    measures = [m["id"] for m in structure["measures"].get("observation") or []]
    attributes = structure["attributes"].get("observation") or []
    pairs = [(m, _normalise(v)) for m, v in zip(measures, array, strict=False)]
    for definition, raw in zip(attributes, array[len(measures) :], strict=False):
        pairs.append(
            (str(definition["id"]), _normalise(_attribute_value(definition, raw)))
        )
    # A null value is an absent one, as an empty SDMX-CSV cell is.
    return tuple(sorted(p for p in pairs + extra if p[1] is not None))


def _series_attributes(
    series: dict[str, Any], structure: dict[str, Any]
) -> list[tuple[str, Any]]:
    definitions = structure["attributes"].get("series") or []
    return [
        (str(d["id"]), _normalise(_attribute_value(d, raw)))
        for d, raw in zip(definitions, series.get("attributes") or [], strict=False)
    ]


def _decode_set(
    data_set: dict[str, Any], structure: dict[str, Any]
) -> dict[ObsKey, ObsValue]:
    dims = structure["dimensions"]
    fixed = [(str(d["id"]), _code(d["values"][0])) for d in dims.get("dataSet") or []]
    out: dict[ObsKey, ObsValue] = {}
    for raw, array in (data_set.get("observations") or {}).items():
        key = tuple(sorted(fixed + _key(dims.get("observation") or [], raw)))
        out[key] = _observation(array, structure, [])
    for series_key, series in (data_set.get("series") or {}).items():
        prefix = fixed + _key(dims.get("series") or [], series_key)
        extra = _series_attributes(series, structure)
        for raw, array in (series.get("observations") or {}).items():
            key = tuple(sorted(prefix + _key(dims.get("observation") or [], raw)))
            out[key] = _observation(array, structure, extra)
    return out


def decode_json(document: Any) -> list[dict[ObsKey, ObsValue]]:
    """Decode an SDMX-JSON data message, one mapping per data set.

    Args:
        document: A decoded data message (flat or series packaging).

    Returns:
        For each data set, logical key -> observation content.

    Raises:
        ValueError: If the document is not a data message.
    """
    data = document.get("data") if isinstance(document, dict) else None
    if not isinstance(data, dict) or "dataSets" not in data:
        raise ValueError("not an SDMX-JSON data message")
    structures = data.get("structures") or []
    return [
        _decode_set(data_set, structures[int(data_set.get("structure", 0))])
        for data_set in data["dataSets"]
    ]


def decode_csv(
    rows: Iterable[dict[str, str]], dimensions: list[str]
) -> dict[ObsKey, ObsValue]:
    """Decode SDMX-CSV rows into the same shape as :func:`decode_json`.

    Args:
        rows: Rows keyed by column name.
        dimensions: Dimension ids, including the time dimension.

    Returns:
        Logical key -> observation content. Empty CSV cells count as absent,
        matching an absent JSON attribute.
    """
    skip = {"STRUCTURE", "STRUCTURE_ID", "ACTION", *dimensions}
    out: dict[ObsKey, ObsValue] = {}
    for row in rows:
        key = tuple(sorted((d, row[d]) for d in dimensions))
        content = [(k, _normalise(v)) for k, v in row.items() if k not in skip]
        out[key] = tuple(sorted((k, v) for k, v in content if v is not None))
    return out


def dimension_ids(document: Any) -> list[str]:
    """Every dimension id of a data message's first structure, time included."""
    structure = document["data"]["structures"][0]["dimensions"]
    return [
        str(d["id"])
        for level in ("dataSet", "series", "observation")
        for d in structure.get(level) or []
    ]


def _merged(response: Response) -> dict[ObsKey, ObsValue]:
    merged: dict[ObsKey, ObsValue] = {}
    for data_set in decode_json(response.json()):
        merged.update(data_set)
    return merged


def _strip_absent(content: ObsValue) -> ObsValue:
    return tuple((k, v) for k, v in content if v is not None)


def _compare(
    left: dict[ObsKey, ObsValue], right: dict[ObsKey, ObsValue], names: tuple[str, str]
) -> Outcome:
    only_left = left.keys() - right.keys()
    only_right = right.keys() - left.keys()
    differ = [
        k
        for k in left.keys() & right.keys()
        if _strip_absent(left[k]) != _strip_absent(right[k])
    ]
    holds = not (only_left or only_right or differ)
    detail = (
        f"{names[0]}: {len(left)} observations; {names[1]}: {len(right)}. "
        f"Only in {names[0]}: {len(only_left)}; only in {names[1]}: "
        f"{len(only_right)}; same key, different content: {len(differ)}."
    )
    evidence = [
        f"{names[0]} {dict(k)} = {dict(left[k])} but {names[1]} = {dict(right[k])}"
        for k in differ[:3]
    ]
    evidence += [f"only in {names[0]}: {dict(k)}" for k in list(only_left)[:2]]
    evidence += [f"only in {names[1]}: {dict(k)}" for k in list(only_right)[:2]]
    return Outcome(holds, detail, evidence)


# ----------------------------------------------------------------------
# Invariant kinds
# ----------------------------------------------------------------------


def _requests(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(r["name"]): r for r in spec.get("requests") or []}


def check_paging(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """Pages ``limit=n&offset=0,n,2n…`` reassemble the unpaged result exactly."""
    reqs = _requests(spec)
    whole = _merged(fetch(reqs["unpaged"]))
    size = int(spec["page_size"])
    seen: Counter[ObsKey] = Counter()
    pages: dict[ObsKey, ObsValue] = {}
    offset = 0
    while offset <= len(whole) + size and offset // size < int(
        spec.get("max_pages", 20)
    ):
        page = dict(reqs["page"])
        page["query"] = {**(page.get("query") or {}), "limit": size, "offset": offset}
        decoded = _merged(fetch(page))
        if not decoded:
            break
        seen.update(decoded.keys())
        pages.update(decoded)
        offset += size
    duplicates = sum(n - 1 for n in seen.values() if n > 1)
    outcome = _compare(whole, pages, ("unpaged", "pages"))
    outcome.detail += f" Pages fetched: {offset // size}; duplicate rows: {duplicates}."
    outcome.holds = outcome.holds and duplicates == 0
    return outcome


def check_index_stability(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """The same positional key names the same observation in every response.

    SDMX-JSON does not require this — keys are only meaningful against their
    own message — so a violation is evidence for D-24's warning, not a
    standards failure. The second half checks what *is* required: decoded
    correctly, every response agrees on every observation it shares.
    """
    decoded = {
        name: (fetch(r).json(), _merged(fetch(r)))
        for name, r in _requests(spec).items()
    }
    raw = str(spec.get("raw_key", "0:0:0:0"))
    meanings = {}
    for name, (document, _) in decoded.items():
        observations = document["data"]["dataSets"][0].get("observations") or {}
        structure = document["data"]["structures"][0]
        if raw in observations:
            dims = structure["dimensions"]["observation"]
            meanings[name] = dict(_key(dims, raw))
    distinct = {str(sorted(m.items())) for m in meanings.values()}
    conflicts = sum(
        1
        for a in decoded
        for b in decoded
        if a < b
        for k in decoded[a][1].keys() & decoded[b][1].keys()
        if _strip_absent(decoded[a][1][k]) != _strip_absent(decoded[b][1][k])
    )
    evidence = [f'"{raw}" in {name} = {meaning}' for name, meaning in meanings.items()]
    return Outcome(
        holds=len(distinct) <= 1 and conflicts == 0,
        detail=(
            f'The positional key "{raw}" decodes to {len(distinct)} different '
            f"observations across {len(meanings)} responses. Decoded against "
            f"their own structures, the responses disagree on {conflicts} "
            "shared observations."
        ),
        evidence=evidence,
    )


def check_csv_json_parity(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """SDMX-CSV and SDMX-JSON renderings carry the same observations and values."""
    reqs = _requests(spec)
    document = fetch(reqs["json"]).json()
    json_side = _merged(fetch(reqs["json"]))
    csv_side = decode_csv(fetch(reqs["csv"]).csv_rows(), dimension_ids(document))
    return _compare(json_side, csv_side, ("JSON", "CSV"))


def check_equal(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """Two requests that must return the same observations do."""
    reqs = list(_requests(spec).values())
    left, right = _merged(fetch(reqs[0])), _merged(fetch(reqs[1]))
    return _compare(left, right, (str(reqs[0]["name"]), str(reqs[1]["name"])))


#: SDMX-REST ``c[...]`` operators (v2.0.0 ``doc/data.md``). Codes compare as
#: text — which is also the right order for annual periods — and numeric
#: values as numbers; ``co``/``nc``/``sw``/``ew`` always compare text.
OPERATORS: Final[dict[str, Callable[[Any, Any], bool]]] = {
    "eq": lambda value, operand: value == operand,
    "ne": lambda value, operand: value != operand,
    "lt": lambda value, operand: value < operand,
    "le": lambda value, operand: value <= operand,
    "gt": lambda value, operand: value > operand,
    "ge": lambda value, operand: value >= operand,
    "co": lambda value, operand: str(operand) in str(value),
    "nc": lambda value, operand: str(operand) not in str(value),
    "sw": lambda value, operand: str(value).startswith(str(operand)),
    "ew": lambda value, operand: str(value).endswith(str(operand)),
}


def _selected(key: ObsKey, content: ObsValue, request: dict[str, Any]) -> bool:
    """Whether an observation satisfies a request's ``component``/``op``/``values``."""
    component = str(request["component"])
    found = dict(key).get(component, dict(content).get(component))
    if found is None:
        return False
    test = OPERATORS[str(request.get("op", "eq"))]
    return any(test(*_comparable(found, operand)) for operand in request["values"])


def _comparable(value: Any, operand: Any) -> tuple[Any, Any]:
    """Compare numbers as numbers (``94 < 1000000``), everything else as text."""
    try:
        return float(value), float(operand)
    except (TypeError, ValueError):
        return str(value), str(operand)


def check_filter_subset(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """Each ``c[...]`` filter returns exactly the unfiltered rows it selects.

    Every filtered request names the ``component``, the ``op`` (default
    ``eq``) and the ``values`` it encodes; the expected rows are computed from
    the unfiltered response, locally.
    """
    reqs = _requests(spec)
    whole = _merged(fetch(reqs["unfiltered"]))
    failures, evidence = 0, []
    for name, request in reqs.items():
        if name == "unfiltered":
            continue
        expected = {k: v for k, v in whole.items() if _selected(k, v, request)}
        outcome = _compare(expected, _merged(fetch(request)), ("expected", name))
        if not outcome.holds:
            failures += 1
            evidence.append(f"{name}: {outcome.detail}")
    total = len(reqs) - 1
    return Outcome(
        failures == 0,
        f"{total - failures} of {total} filters returned exactly the matching rows.",
        evidence,
    )


def _obs_count_annotation(response: Response) -> int | None:
    document = response.json() or {}
    for constraint in document.get("data", {}).get("dataConstraints") or []:
        for annotation in constraint.get("annotations") or []:
            if annotation.get("id") == "obs_count":
                return int(annotation.get("title"))
    return None


def check_availability_count(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """The availability ``obs_count`` equals the observations ``/data`` returns."""
    reqs = _requests(spec)
    claimed = _obs_count_annotation(fetch(reqs["availability"]))
    actual = observation_count(fetch(reqs["data"]))
    return Outcome(
        claimed is not None and claimed == actual,
        f"availability obs_count = {claimed}; /data returned {actual} observations.",
    )


def check_attributes_superset(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """``attributes=all`` keeps every observation and every attribute of ``dsd``."""
    reqs = _requests(spec)
    full, dsd = _merged(fetch(reqs["all"])), _merged(fetch(reqs["dsd"]))
    same_keys = full.keys() == dsd.keys()
    missing = sum(
        1 for k in full.keys() & dsd.keys() if not set(dsd[k]) <= set(full[k])
    )
    return Outcome(
        same_keys and missing == 0,
        f"Same observations: {same_keys}. Observations where `all` lacks an "
        f"attribute `dsd` has: {missing}.",
    )


def check_last_n(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """``lastNObservations=N`` gives each series exactly its N latest periods."""
    reqs = _requests(spec)
    count = int(spec["n"])
    whole, last = _merged(fetch(reqs["full"])), _merged(fetch(reqs["last"]))
    by_series: dict[ObsKey, list[str]] = {}
    for key in whole:
        series = tuple(p for p in key if p[0] != "TIME_PERIOD")
        by_series.setdefault(series, []).append(dict(key)["TIME_PERIOD"])
    expected = {
        tuple(sorted((*series, ("TIME_PERIOD", period))))
        for series, periods in by_series.items()
        for period in sorted(periods)[-count:]
    }
    got = set(last)
    return Outcome(
        expected == got,
        f"Expected {len(expected)} observations (the last {count} of each of "
        f"{len(by_series)} series); got {len(got)}. Missing {len(expected - got)}, "
        f"unexpected {len(got - expected)}.",
    )


def _dataflow_of(data_set: dict[str, Any]) -> str:
    for link in data_set.get("links") or []:
        if link.get("rel") == "dataflow":
            return str(link.get("urn", "")).rsplit("=", 1)[-1]
    return "?"


def check_multi_flow(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """Each data set of a multi-dataflow query equals that flow queried alone.

    The comparison runs over the flows queried alone, so a flow the combined
    query drops altogether, or an empty ``dataSets`` array, is a violation
    rather than nothing to compare. A data set for a flow not queried alone
    cannot be vouched for, and counts as one too.
    """
    reqs = _requests(spec)
    combined = fetch(reqs["combined"]).json()
    alone = {
        str(r["dataflow"]): observation_count(fetch(r))
        for name, r in reqs.items()
        if name != "combined"
    }
    together: dict[str, int] = {}
    for data_set in combined["data"]["dataSets"]:
        flow = _dataflow_of(data_set)
        together[flow] = together.get(flow, 0) + len(data_set.get("observations") or {})
    evidence: list[str] = []
    holds = True
    for flow, expected in alone.items():
        got = together.get(flow)
        holds = holds and expected is not None and got == expected
        found = "absent from" if got is None else f"{got} in"
        evidence.append(f"{flow}: {found} the combined query, {expected} alone")
    for flow in sorted(together.keys() - alone.keys()):
        holds = False
        evidence.append(
            f"{flow}: {together[flow]} in the combined query, not queried alone"
        )
    return Outcome(holds, "; ".join(evidence) + ".", evidence)


def check_etag(spec: dict[str, Any], fetch: Fetch) -> Outcome:
    """An unchanged resource keeps its ETag, and ``If-None-Match`` gives 304."""
    request = next(iter(_requests(spec).values()))
    first = fetch({**request, "fresh": True})
    second = fetch({**request, "fresh": True})
    tag = first.headers.get("etag")
    conditional = fetch({**request, "fresh": True, "headers": {"If-None-Match": tag}})
    stable = tag is not None and tag == second.headers.get("etag")
    return Outcome(
        stable and conditional.status == 304,
        f"ETag 1 = {tag}; ETag 2 = {second.headers.get('etag')}; "
        f"If-None-Match with ETag 1 -> {conditional.status}.",
    )


#: Invariant ``kind`` -> its check. tests/test_insomnia_collection.py fails if a
#: manifest invariant names a kind missing here.
KINDS: Final[dict[str, Callable[[dict[str, Any], Fetch], Outcome]]] = {
    "paging": check_paging,
    "index_stability": check_index_stability,
    "csv_json_parity": check_csv_json_parity,
    "equal": check_equal,
    "filter_subset": check_filter_subset,
    "availability_count": check_availability_count,
    "attributes_superset": check_attributes_superset,
    "last_n": check_last_n,
    "multi_flow": check_multi_flow,
    "etag": check_etag,
}
