"""Say whether ``uv.lock`` holds the pysdmx release the drift lane tested.

``make drift`` installs the newest pysdmx over the locked environment and runs
the unit tests against it. This script, run in between, compares the version
now installed with the one ``uv.lock`` names. When they differ it prints a
GitHub Actions warning, so the weekly ``upstream-drift.yml`` run shows on its
summary page that the lock is behind; outside Actions it is one more line of
output.

Dependabot would normally propose that bump. It does not for pysdmx: in the uv
ecosystem it reads a dependency declared with extras (``pysdmx[data,json]``)
as having no current version and concludes that no update is possible
(dependabot/dependabot-core#16431). Until that is fixed, this warning is what
says the lock needs moving.
"""

from __future__ import annotations

import sys
import tomllib
from importlib.metadata import version
from pathlib import Path
from typing import Final

#: The dependency whose lock entry is compared with the installed release.
PACKAGE: Final[str] = "pysdmx"

#: The repository's lockfile.
LOCKFILE: Final[Path] = Path(__file__).resolve().parent.parent / "uv.lock"

#: How to move the lock, quoted in the warning.
BUMP_COMMAND: Final[str] = f"uv lock --upgrade-package {PACKAGE}"


def locked_version(lock_text: str, package: str = PACKAGE) -> str:
    """The version ``uv.lock`` names for ``package``.

    Args:
        lock_text: The contents of a ``uv.lock`` file.
        package: The distribution name, as the lock spells it.

    Returns:
        The locked version.

    Raises:
        ValueError: If ``lock_text`` is not TOML, or does not name exactly one
            version of ``package``.
    """
    try:
        lock: object = tomllib.loads(lock_text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"uv.lock is not valid TOML: {exc}") from exc
    entries = lock.get("package") if isinstance(lock, dict) else None
    if not isinstance(entries, list):
        raise ValueError("uv.lock has no [[package]] entries")
    found: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("name") != package:
            continue
        locked = entry.get("version")
        if isinstance(locked, str):
            found.add(locked)
    versions = sorted(found)
    if len(versions) != 1:
        listed = ", ".join(versions) or "none"
        raise ValueError(
            f"uv.lock names {len(versions)} versions of {package} ({listed}); "
            "expected exactly one"
        )
    return versions[0]


def report(locked: str, installed: str, package: str = PACKAGE) -> str:
    """The line to print for a locked and an installed version.

    Args:
        locked: The version ``uv.lock`` names.
        installed: The version in the environment the tests run in.
        package: The distribution name.

    Returns:
        A plain line when the two agree, a GitHub Actions ``::warning`` command
        when they differ.
    """
    if locked == installed:
        return f"{package} {installed}: uv.lock holds the release under test"
    return (
        f"::warning title=uv.lock is behind {package}::uv.lock holds {package} "
        f"{locked}, and the tests run against {installed}. Dependabot does not "
        f"propose this bump (dependabot/dependabot-core#16431): run `{BUMP_COMMAND}`"
    )


def main() -> int:
    """Print the report for this repository's lock and environment.

    Returns:
        The process exit status: always ``0``, because a lock that is behind is
        something to act on, not a failed run.
    """
    locked = locked_version(LOCKFILE.read_text(encoding="utf-8"))
    print(report(locked, version(PACKAGE)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
