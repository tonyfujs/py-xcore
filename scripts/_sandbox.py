r"""Decide whether a write may be sent to the shared QA service.

Write probes (``scripts/run_api_probes.py``) and the live write contract tests
send ``POST``, ``PUT``, ``PATCH`` and ``DELETE`` requests to the QA instance
that every read probe depends on. Both call :func:`check_write` before
sending, so there is one rule, enforced in one place:

A write may be sent only when it names at least one target, and every target
it names is the sandbox agency. Targets are read from the path (the agency
segment of ``/structure``, ``/data`` and similar paths, the resource matched in
any case as the service routes it, and the agency of a
``/data/{agency},{id},{version}`` flowRef) and from the body (``agencyID``
attributes and fields in any case, SDMX-CSV ``STRUCTURE_ID`` values, SDMX
URNs). A JSON body is read twice: as text, and decoded, so an escaped field
name or value (``"agencyID"``) cannot hide a target from the text
patterns. A write whose target cannot be determined, or whose body cannot be
read or parsed, is refused. And whatever else a write names, a path that
mentions a protected agency anywhere is refused. The guard fails closed, so a
mistyped probe can never reach real data.
"""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Final

#: The methods that change state on the service.
WRITE_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Agencies whose artefacts the read evidence depends on. The sandbox may never
#: be one of them, whatever the manifest's environment block says.
PROTECTED_AGENCIES: Final[frozenset[str]] = frozenset({"TN1", "WB.DEC", "SDMX"})

#: Resources whose path carries an agency id as its third segment, as in
#: ``/structure/{type}/{agency}/…`` and ``/data/{context}/{agency}/…``.
AGENCY_SEGMENT_RESOURCES: Final[frozenset[str]] = frozenset(
    {"structure", "data", "availability", "schema", "metadata"}
)

#: Resources whose second segment may be an SDMX 2.1 flowRef,
#: ``{agency},{id},{version}``, as in ``/data/TN1,MILLED_RICE,1.0``.
FLOW_REF_RESOURCES: Final[frozenset[str]] = frozenset({"data", "availability"})

#: ``agencyID="X"`` (SDMX-ML) and ``"agencyID": "X"`` (SDMX-JSON), in any case.
AGENCY_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"""agencyID["']?\s*[:=]\s*["']([^"']*)["']""", re.IGNORECASE
)

#: What the protected-agency backstop splits a path on: the path separator, the
#: flowRef and multi-value separators, the ``agency:id(version)`` separators of
#: a reference, and the query-string separators.
PATH_PARTS_RE: Final[re.Pattern[str]] = re.compile(r"[/,+:()?&=]")

#: The byte-order mark some tools prepend to a CSV file.
BOM: Final[str] = chr(0xFEFF)

#: The agency of an SDMX URN, e.g. ``…Dataflow=WB.DEC:DF_WDI_LABOR(1.0)``.
URN_RE: Final[re.Pattern[str]] = re.compile(
    r"urn:sdmx:org\.sdmx\.infomodel\.[\w.]+=([^:\s\"'<>]+):"
)

#: A usable sandbox agency: a dotted SDMX agency id with no wildcard or operator.
SANDBOX_RE: Final[re.Pattern[str]] = re.compile(
    r"[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z][A-Za-z0-9_-]*)*"
)

#: Path characters a client may normalise or decode into a different target.
AMBIGUOUS_PATH_CHARS: Final[frozenset[str]] = frozenset("%;\\")

#: The decoded JSON field that names an artefact's agency, compared in any case.
AGENCY_FIELD: Final[str] = "agencyid"


class SandboxViolationError(ValueError):
    """A write would touch something outside the sandbox agency."""


def is_write_method(method: str) -> bool:
    """Whether an HTTP method changes state on the service.

    Args:
        method: The HTTP method, in any case.

    Returns:
        ``True`` for ``POST``, ``PUT``, ``PATCH`` and ``DELETE``.
    """
    return method.upper() in WRITE_METHODS


def path_agency(path: str) -> str | None:
    """Return the agency a path names in its agency segment.

    Args:
        path: A request path relative to the service root, e.g.
            ``/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0``. A query string
            is ignored.

    Returns:
        The third segment of a ``/structure``, ``/data``, ``/availability``,
        ``/schema`` or ``/metadata`` path (the resource matched in any case),
        verbatim (so a wildcard comes back as ``*``), or ``None`` when the path
        has no agency segment.
    """
    segments = _segments(path)
    if segments[0].lower() in AGENCY_SEGMENT_RESOURCES and len(segments) > 2:
        return segments[2]
    return None


def _segments(path: str) -> list[str]:
    """Split a path into its segments, ignoring any query string."""
    return path.split("?", 1)[0].strip("/").split("/")


def _flow_ref_agency(path: str) -> str | None:
    """Return the agency of a ``/data/{agency},{id},{version}`` flowRef."""
    segments = _segments(path)
    if (
        segments[0].lower() in FLOW_REF_RESOURCES
        and len(segments) > 1
        and "," in segments[1]
    ):
        return segments[1].split(",", 1)[0]
    return None


def _path_agencies(path: str) -> set[str]:
    """Return every agency a path names: its agency segment and its flowRef."""
    found = (path_agency(path), _flow_ref_agency(path))
    return {agency for agency in found if agency is not None}


def _protected_in_path(path: str) -> list[str]:
    """Return the protected agencies a path mentions anywhere, in any case."""
    parts = {part.upper() for part in PATH_PARTS_RE.split(path)}
    return sorted(parts & PROTECTED_AGENCIES)


def _is_ambiguous_path(path: str) -> bool:
    """Whether a path could be normalised or decoded into another target."""
    stripped = path.split("?", 1)[0].strip("/")
    if not stripped:
        return False
    segments = stripped.split("/")
    if "" in segments or "." in segments or ".." in segments:
        return True
    return any(char in AMBIGUOUS_PATH_CHARS for char in stripped)


def _csv_agencies(text: str) -> set[str]:
    """Return the agencies in the ``STRUCTURE_ID`` column of an SDMX-CSV body.

    A first line that mentions ``STRUCTURE_ID``, in any case, marks the body as
    SDMX-CSV. Its header must then hold a field that is exactly
    ``STRUCTURE_ID``, or the column the service reads cannot be known.
    """
    text = text.lstrip(BOM)
    if "STRUCTURE_ID" not in text.split("\n", 1)[0].upper():
        return set()
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as error:
        raise SandboxViolationError(
            f"the CSV body cannot be parsed, so its targets are unknown: {error}"
        ) from error
    if "STRUCTURE_ID" not in rows[0]:
        raise SandboxViolationError(
            "the CSV header has no STRUCTURE_ID column, so its targets are "
            f"unknown: {rows[0]!r}"
        )
    column = rows[0].index("STRUCTURE_ID")
    return {row[column].split(":", 1)[0] for row in rows[1:] if len(row) > column}


def _json_document(text: str) -> object | None:
    """Decode a body that starts like JSON; ``None`` when it does not.

    A body whose first character is ``{`` or ``[`` is JSON, so one that does
    not parse is refused: the service would read it as JSON, and its targets
    cannot be known.
    """
    stripped = text.lstrip()
    if not stripped.startswith(("{", "[")):
        return None
    try:
        document: object = json.loads(stripped)
    except ValueError as error:
        raise SandboxViolationError(
            f"the JSON body cannot be parsed, so its targets are unknown: {error}"
        ) from error
    return document


def _walk_json(node: object, found: set[str]) -> None:
    """Collect every agency a decoded JSON document names into ``found``."""
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key).lower() == AGENCY_FIELD:
                if not isinstance(value, str):
                    raise SandboxViolationError(
                        f"the JSON body's {key!r} is not a string, so its target "
                        f"is unknown: {value!r}"
                    )
                found.add(value)
            _walk_json(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk_json(item, found)
    elif isinstance(node, str):
        found.update(URN_RE.findall(node))


def _json_agencies(text: str) -> set[str]:
    r"""Return the agencies a JSON body names once decoded.

    The text patterns miss a field name or value written with JSON escapes
    (``"agencyID": "TN1"``), which the service decodes into a plain
    ``agencyID``. Decoding first exposes every ``agencyID`` field, in any case,
    and every URN in any string value.
    """
    document = _json_document(text)
    if document is None:
        return set()
    found: set[str] = set()
    _walk_json(document, found)
    return found


def _body_text(body: bytes) -> str:
    """Decode a body as UTF-8, a leading byte-order mark allowed, strictly.

    A NUL byte is refused too: UTF-16 text without a byte-order mark is valid
    UTF-8 (one NUL after every ASCII letter), and would hide every agency.
    """
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise SandboxViolationError(
            f"cannot read the body, so its targets are unknown: {error}"
        ) from error
    if "\x00" in text:
        raise SandboxViolationError(
            "cannot read the body, so its targets are unknown: it holds NUL bytes"
        )
    return text


def body_agencies(body: bytes) -> set[str]:
    """Return every agency a request body names.

    Args:
        body: The body exactly as it will be sent.

    Returns:
        Agencies from ``agencyID`` attributes and fields, from SDMX URNs, from
        the decoded fields and strings of a JSON body, and from the
        ``STRUCTURE_ID`` column of an SDMX-CSV body.

    Raises:
        SandboxViolationError: If the body is not UTF-8 text, is JSON that
            cannot be parsed or holds an ``agencyID`` that is not a string,
            or is SDMX-CSV and cannot be parsed or has no exact
            ``STRUCTURE_ID`` column.
    """
    text = _body_text(body)
    return (
        set(AGENCY_ID_RE.findall(text))
        | set(URN_RE.findall(text))
        | _json_agencies(text)
        | _csv_agencies(text)
    )


def write_targets(path: str, body: bytes | None) -> set[str]:
    """Return every agency a write names, in its path or its body.

    Args:
        path: The request path relative to the service root.
        body: The body as it will be sent, or ``None``.

    Returns:
        The agencies named: the path's agency segment and flowRef agency, and
        every agency in the body. Empty when the target cannot be determined.

    Raises:
        SandboxViolationError: If the body cannot be read or parsed; see
            :func:`body_agencies`.
    """
    targets = body_agencies(body) if body else set()
    return targets | _path_agencies(path)


def _check_sandbox(sandbox: str | None) -> str:
    """Return the sandbox agency if it may be written to, else raise."""
    if not sandbox:
        raise SandboxViolationError(
            "no sandbox agency is configured; refusing every write"
        )
    if not SANDBOX_RE.fullmatch(sandbox):
        raise SandboxViolationError(
            f"{sandbox!r} is not a valid sandbox agency; "
            "no valid sandbox means refusing every write"
        )
    if sandbox.upper() in PROTECTED_AGENCIES:
        raise SandboxViolationError(
            f"the sandbox {sandbox!r} is a protected agency; "
            "the read evidence depends on it"
        )
    return sandbox


def check_write(
    method: str, path: str, body: bytes | None, sandbox: str | None
) -> None:
    """Refuse a write that could touch anything outside the sandbox agency.

    Reads pass unchecked. A write passes only if it names at least one target,
    every target is the sandbox agency, and its path mentions no protected
    agency anywhere.

    Args:
        method: The HTTP method.
        path: The request path relative to the service root, placeholders
            already expanded.
        body: The body as it will be sent, placeholders already expanded, or
            ``None``.
        sandbox: The sandbox agency from the manifest's environment block.

    Raises:
        SandboxViolationError: If no valid sandbox is configured, the sandbox is
            a protected agency, the path is ambiguous, the body cannot be read
            or parsed, the write's target cannot be determined, the write names
            any agency other than the sandbox, or the path mentions a protected
            agency.
    """
    if not is_write_method(method):
        return
    agency = _check_sandbox(sandbox)
    if _is_ambiguous_path(path):
        raise SandboxViolationError(
            f"{method} {path}: ambiguous path; cannot tell what this write "
            "targets, refusing it"
        )
    targets = write_targets(path, body)
    if not targets:
        raise SandboxViolationError(
            f"{method} {path}: cannot tell what this write targets; refusing it"
        )
    outside = sorted(target for target in targets if target != agency)
    if outside:
        raise SandboxViolationError(
            f"{method} {path}: targets {outside}, outside the sandbox agency {agency!r}"
        )
    protected = _protected_in_path(path)
    if protected:
        raise SandboxViolationError(
            f"{method} {path}: names the protected agency {protected[0]!r}; "
            "refusing it, whatever else it names"
        )
