"""Say whether the CPython release ``requires-python`` excludes installs yet.

``pyproject.toml`` stops ``requires-python`` below the first CPython release
the runtime dependencies cannot be installed on (P-21 in
``docs/upstream/pysdmx-issues.md``). Nothing announces the day that stops being
true, so ``make python-next`` asks. It resolves the declared runtime
dependencies, from wheels alone, for two releases: the newest one the range
admits and the first one it excludes. It does so for Linux, Windows and macOS,
because the package declares itself OS-independent and a release counts as
installable only when all three resolve. Neither interpreter has to be
installed, and the platform the check runs on does not matter.

The first resolution is the control: it has to succeed, or the range itself
promises an installation that fails, or the package index was out of reach.
The second is expected to fail. When it succeeds the bound has outlived its
reason, and the run fails with a GitHub Actions error saying so, the way a
canary in ``tests/`` fails when pysdmx fixes the defect it pins. The weekly
``upstream-drift.yml`` run is what notices.

The bound is read from ``pyproject.toml``, so moving it there moves the watch
to the next release with nothing to edit here.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Final

#: The project file whose ``requires-python`` and dependencies are checked.
PYPROJECT: Final[Path] = Path(__file__).resolve().parent.parent / "pyproject.toml"

#: The register entry that says why the bound exists and how to lift it.
REGISTER_ENTRY: Final[str] = "P-21 in docs/upstream/pysdmx-issues.md"

#: The platforms a release has to resolve on, as uv's ``--python-platform``
#: names them. The package is declared OS-independent.
PLATFORMS: Final[tuple[str, ...]] = ("linux", "windows", "macos")

#: The one spelling of an upper bound this script reads: ``<3.N``.
_UPPER_BOUND: Final[re.Pattern[str]] = re.compile(r"<\s*3\.(\d+)")


def python_cap(pyproject_text: str) -> tuple[str, str] | None:
    """The CPython releases on either side of the ``requires-python`` bound.

    Args:
        pyproject_text: The contents of a ``pyproject.toml`` file.

    Returns:
        The newest release the range admits and the first one it excludes, for
        example ``("3.14", "3.15")`` for ``>=3.11,<3.15``. ``None`` when the
        range has no upper bound, so there is nothing to watch.

    Raises:
        ValueError: If ``pyproject_text`` is not TOML, declares no
            ``requires-python``, bounds it from above in any form but
            ``<3.N``, or excludes the whole release just below that bound.
    """
    try:
        project: object = tomllib.loads(pyproject_text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"pyproject.toml is not valid TOML: {exc}") from exc
    table = project.get("project") if isinstance(project, dict) else None
    declared = table.get("requires-python") if isinstance(table, dict) else None
    if not isinstance(declared, str):
        raise ValueError("pyproject.toml declares no requires-python")
    excluded: list[int] = []
    for clause in (part.strip() for part in declared.split(",")):
        if clause.startswith((">", "!=")):
            continue
        bound = _UPPER_BOUND.fullmatch(clause)
        if bound is None:
            raise ValueError(
                f"requires-python is {declared!r}; expected lower bounds and at "
                f"most an upper bound written `<3.N`, found {clause!r}"
            )
        excluded.append(int(bound.group(1)))
    if not excluded:
        return None
    first_excluded = min(excluded)
    admitted = f"3.{first_excluded - 1}"
    if declared.replace(" ", "").count(f"!={admitted}.*") or any(
        part.replace(" ", "") == f"!={admitted}" for part in declared.split(",")
    ):
        raise ValueError(
            f"requires-python is {declared!r}, which excludes {admitted}, the "
            f"release below its bound; write the bound as `<{admitted}` instead"
        )
    return admitted, f"3.{first_excluded}"


def resolution_error(python: str, uv: str) -> str | None:
    """Why the runtime dependencies cannot be installed on a CPython release.

    Resolves the ``dependencies`` of ``pyproject.toml`` for ``python`` with
    ``uv pip compile``, once per platform in :data:`PLATFORMS`, accepting
    wheels only: an installation that has to compile pyarrow or pandas from
    source is not one a user can be promised.

    Args:
        python: The CPython release to resolve for, as ``3.N``.
        uv: The path of the uv executable.

    Returns:
        ``None`` when the dependencies resolve on every platform. Otherwise
        the first platform that fails, and uv's explanation for it.
    """
    for platform in PLATFORMS:
        done = subprocess.run(  # noqa: S603 -- fixed argv, no shell
            [
                uv,
                "pip",
                "compile",
                str(PYPROJECT),
                "--python-version",
                python,
                "--python-platform",
                platform,
                "--only-binary",
                ":all:",
                "--no-header",
                "--quiet",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != 0:
            reason = done.stderr.strip() or f"uv exited with status {done.returncode}"
            return f"on {platform}: {reason}"
    return None


def report(
    admitted: str, excluded: str, admitted_error: str | None, excluded_error: str | None
) -> tuple[int, str]:
    """The exit status and the lines to print for two resolutions.

    Args:
        admitted: The newest CPython release ``requires-python`` admits.
        excluded: The first CPython release it excludes.
        admitted_error: Why the dependencies do not resolve for ``admitted``,
            or ``None`` when they do.
        excluded_error: The same for ``excluded``.

    Returns:
        ``0`` and a plain account when ``admitted`` resolves and ``excluded``
        does not, which is what the bound claims. Otherwise ``1`` and a GitHub
        Actions ``::error`` command, followed by uv's explanation when a
        resolution that should have succeeded failed.
    """
    if admitted_error is not None:
        return 1, (
            f"::error title=Python {admitted} does not install::The runtime "
            f"dependencies do not resolve from wheels for Python {admitted}, "
            "which requires-python admits. Either the declared range is wrong "
            "or the package index was out of reach\n"
            f"{admitted_error}"
        )
    if excluded_error is None:
        return 1, (
            f"::error title=Python {excluded} installs now::The runtime "
            f"dependencies resolve from wheels for Python {excluded}, so "
            f"requires-python no longer has to stop at <{excluded}. "
            f"{REGISTER_ENTRY} says what to change"
        )
    return 0, (
        f"Python {excluded}: the runtime dependencies do not install yet, so "
        f"requires-python stays at <{excluded}. What uv reports:\n"
        f"{excluded_error}"
    )


def main() -> int:
    """Check this repository's ``requires-python`` bound and print the report.

    Returns:
        The process exit status: ``0`` while the bound holds or there is none,
        ``1`` when it can be lifted or the declared range does not install.

    Raises:
        SystemExit: If uv is not on ``PATH``.
    """
    cap = python_cap(PYPROJECT.read_text(encoding="utf-8"))
    if cap is None:
        print("requires-python has no upper bound: nothing to watch")
        return 0
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is not on PATH; it does the resolving")
    admitted, excluded = cap
    status, lines = report(
        admitted,
        excluded,
        resolution_error(admitted, uv),
        resolution_error(excluded, uv),
    )
    print(lines)
    return status


if __name__ == "__main__":
    sys.exit(main())
