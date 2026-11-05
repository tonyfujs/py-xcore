"""Decide whether a write may be sent to the shared QA service.

Write probes (``scripts/run_api_probes.py``) and the live write contract tests
send ``POST``, ``PUT``, ``PATCH`` and ``DELETE`` requests to the QA instance
that every read probe depends on. Both call :func:`check_write` before
sending, so there is one rule, enforced in one place:

A write may be sent only when it names at least one target, and every target
it names is the sandbox agency. Targets are read from the path (the agency
segment of ``/structure``, ``/data`` and similar paths) and from the body
(``agencyID`` attributes and fields, SDMX-CSV ``STRUCTURE_ID`` values, SDMX
URNs). A write whose target cannot be determined is refused. The guard fails
closed, so a mistyped probe can never reach real data.
"""

from __future__ import annotations

import csv
import io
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

#: ``agencyID="X"`` (SDMX-ML) and ``"agencyID": "X"`` (SDMX-JSON).
AGENCY_ID_RE: Final[re.Pattern[str]] = re.compile(
    r"""agencyID["']?\s*[:=]\s*["']([^"']*)["']"""
)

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
        ``/schema`` or ``/metadata`` path, verbatim (so a wildcard comes back
        as ``*``), or ``None`` when the path has no agency segment.
    """
    segments = path.split("?", 1)[0].strip("/").split("/")
    if segments[0] in AGENCY_SEGMENT_RESOURCES and len(segments) > 2:
        return segments[2]
    return None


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
    """Return the agencies in the ``STRUCTURE_ID`` column of an SDMX-CSV body."""
    first_line = text.lstrip(BOM).split("\n", 1)[0]
    if "STRUCTURE_ID" not in first_line:
        return set()
    try:
        rows = list(csv.reader(io.StringIO(text.lstrip(BOM))))
    except csv.Error as error:
        raise SandboxViolationError(
            f"the CSV body cannot be parsed, so its targets are unknown: {error}"
        ) from error
    column = rows[0].index("STRUCTURE_ID")
    return {row[column].split(":", 1)[0] for row in rows[1:] if len(row) > column}


def body_agencies(body: bytes) -> set[str]:
    """Return every agency a request body names.

    Args:
        body: The body exactly as it will be sent.

    Returns:
        Agencies from ``agencyID`` attributes and fields, from SDMX URNs, and
        from the ``STRUCTURE_ID`` column of an SDMX-CSV body.

    Raises:
        SandboxViolationError: If the body is SDMX-CSV and cannot be parsed.
    """
    text = body.decode("utf-8", "replace")
    return (
        set(AGENCY_ID_RE.findall(text))
        | set(URN_RE.findall(text))
        | _csv_agencies(text)
    )


def write_targets(path: str, body: bytes | None) -> set[str]:
    """Return every agency a write names, in its path or its body.

    Args:
        path: The request path relative to the service root.
        body: The body as it will be sent, or ``None``.

    Returns:
        The agencies named. Empty when the target cannot be determined.

    Raises:
        SandboxViolationError: If the body is SDMX-CSV and cannot be parsed.
    """
    targets = body_agencies(body) if body else set()
    agency = path_agency(path)
    if agency is not None:
        targets.add(agency)
    return targets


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
    if sandbox in PROTECTED_AGENCIES:
        raise SandboxViolationError(
            f"the sandbox {sandbox!r} is a protected agency; "
            "the read evidence depends on it"
        )
    return sandbox


def check_write(
    method: str, path: str, body: bytes | None, sandbox: str | None
) -> None:
    """Refuse a write that could touch anything outside the sandbox agency.

    Reads pass unchecked. A write passes only if it names at least one target
    and every target is the sandbox agency.

    Args:
        method: The HTTP method.
        path: The request path relative to the service root, placeholders
            already expanded.
        body: The body as it will be sent, placeholders already expanded, or
            ``None``.
        sandbox: The sandbox agency from the manifest's environment block.

    Raises:
        SandboxViolationError: If no valid sandbox is configured, the sandbox is
            a protected agency, the path is ambiguous, the write's target cannot
            be determined, or the write names any agency other than the sandbox.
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
