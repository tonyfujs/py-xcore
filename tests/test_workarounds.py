"""Every workaround in src/ names a registered upstream issue, and vice versa."""

import re
from pathlib import Path

from tests.fixtures.fxtr_openapi import REPO_ROOT, deviation_entries

SRC_DIR = REPO_ROOT / "src" / "py_xcore"
PYSDMX_ISSUES = REPO_ROOT / "docs" / "upstream" / "pysdmx-issues.md"
WORKAROUNDS = REPO_ROOT / "docs" / "upstream" / "workarounds.md"

MARKER = re.compile(r"WORKAROUND\(([^)]*)\)")
ISSUE_ID = re.compile(r"[DP]-\d{2}")
#: Location cells that say outright that the row carries no marker.
UNMARKED_LOCATIONS = ("no marker",)


def registered_ids() -> set[str]:
    ids = set(deviation_entries())
    text = PYSDMX_ISSUES.read_text(encoding="utf-8")
    ids.update(re.findall(r"^### (P-\d{2}) — ", text, re.MULTILINE))
    return ids


def marker_ids() -> dict[str, set[Path]]:
    found: dict[str, set[Path]] = {}
    for path in sorted(SRC_DIR.glob("*.py")):
        for match in MARKER.finditer(path.read_text(encoding="utf-8")):
            for issue_id in ISSUE_ID.findall(match.group(1)):
                found.setdefault(issue_id, set()).add(path)
    return found


def active_rows() -> list[tuple[str, list[str], str]]:
    """(workaround, ids, location) for every row of the Active table.

    Raises:
        AssertionError: If a table row does not have exactly four cells, which
            means the table is malformed or a cell contains a bare ``|``.
    """
    text = WORKAROUNDS.read_text(encoding="utf-8")
    section = text.split("## Active", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells[0] == "Workaround" or set(cells[0]) <= {"-", ":"}:
            continue
        assert len(cells) == 4, f"malformed row in workarounds.md: {stripped}"
        rows.append((cells[0], ISSUE_ID.findall(cells[1]), cells[2]))
    return rows


def test_markers_exist() -> None:
    assert marker_ids(), "no WORKAROUND(...) markers found in src/"


def test_every_marker_names_a_registered_id() -> None:
    unknown = set(marker_ids()) - registered_ids()
    assert not unknown, f"markers name unregistered ids: {sorted(unknown)}"


def test_every_located_workaround_row_has_a_marker() -> None:
    markers = marker_ids()
    missing = [
        (workaround, issue_id)
        for workaround, ids, location in active_rows()
        if not any(hint in location for hint in UNMARKED_LOCATIONS)
        for issue_id in ids
        if issue_id not in markers
    ]
    assert not missing, f"rows without a marker in src/: {missing}"


def test_every_marker_appears_in_the_active_table() -> None:
    listed = {issue_id for _, ids, _ in active_rows() for issue_id in ids}
    missing = sorted(set(marker_ids()) - listed)
    assert not missing, f"markers absent from the workaround register: {missing}"


def test_active_table_parses() -> None:
    assert len(active_rows()) >= 15
