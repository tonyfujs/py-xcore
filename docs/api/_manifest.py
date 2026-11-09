"""Check that ``manifest.json`` matches what is actually in this directory.

Posit Connect redeploys only when ``manifest.json`` changes, so a content edit
that leaves it alone publishes nothing — silently, with no error anywhere. That
makes "was the manifest regenerated?" a real invariant rather than a convention.

Checking that the file merely *appears* in a diff does not establish it: an
unrelated edit to the manifest, or a stale checksum map, passes that test while
the deployment metadata is wrong. The manifest records an md5 per file, so the
invariant is directly verifiable instead — which is what this module does.

``make api-manifest`` regenerates the file with rsconnect and remains
authoritative for the deployment metadata. ``--update`` reconciles only the
``files`` map, for machines where rsconnect records the wrong environment.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

#: Never part of the deployment: build output and interpreter caches.
EXCLUDED_DIRS = frozenset({"_site", ".quarto", "__pycache__", ".pytest_cache"})

#: Never part of the deployment: gitignored local downloads, relative to the
#: root. viewer/vendor/ is fetched by scripts/serve_api_docs.py for the loopback
#: viewer; a clean checkout (CI, Connect) never has it. Keep in step with the
#: ``-x`` flags on ``make api-manifest``.
EXCLUDED_PATHS = frozenset({Path("viewer/vendor")})

#: rsconnect omits the manifest from its own file map.
MANIFEST_NAME = "manifest.json"

#: Trees kept byte for byte (``-text`` in the repository's ``.gitattributes``):
#: captured responses and vendored schemas, CR bytes included. Every other file
#: is checked out with LF line endings, so a CR byte in one means this working
#: copy differs from the clean checkout CI and Connect digest. Keep in step with
#: ``.gitattributes``; ``tests/test_api_manifest.py`` checks that it is.
VERBATIM_DIRS = frozenset({"examples", "schemas"})


def checksum(path: Path) -> str:
    """Return the md5 of a file, as rsconnect records it.

    Args:
        path: File to digest.

    Returns:
        The hex digest. md5 is rsconnect's manifest format, used here to detect
        an out-of-date file map — it is not a security control, hence
        ``usedforsecurity=False``.
    """
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


def deployed_files(root: Path) -> set[str]:
    """Return every path Connect would archive, relative to ``root``.

    Args:
        root: The deployment directory, normally ``docs/api``.

    Returns:
        Relative POSIX paths, excluding the manifest itself and build output.
    """
    found: set[str] = set()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.name == MANIFEST_NAME:
            continue
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if any(relative.is_relative_to(excluded) for excluded in EXCLUDED_PATHS):
            continue
        found.add(relative.as_posix())
    return found


def stale_entries(root: Path, manifest: dict[str, object]) -> list[str]:
    """Return every way the manifest disagrees with the directory.

    Args:
        root: The deployment directory.
        manifest: The parsed ``manifest.json``.

    Returns:
        One human-readable line per problem, empty when the manifest is
        current. Covers all three ways it can go stale: a file whose content
        changed, a file added without regenerating, and an entry left behind
        after a file was removed.
    """
    recorded = manifest.get("files")
    if not isinstance(recorded, dict):
        return ["manifest.json has no `files` map"]

    on_disk = deployed_files(root)
    listed = set(recorded)
    problems = [
        f"not listed in the manifest: {name}" for name in sorted(on_disk - listed)
    ]
    problems += [
        f"listed but missing from disk: {name}" for name in sorted(listed - on_disk)
    ]
    for name in sorted(on_disk & listed):
        entry = recorded[name]
        expected = entry.get("checksum") if isinstance(entry, dict) else None
        actual = checksum(root / name)
        if expected != actual:
            problems.append(f"checksum is stale: {name} ({expected} != {actual})")
    return problems


def line_ending_problems(root: Path) -> list[str]:
    """Return every deployed text file whose working copy holds a CR byte.

    Its checksum here would differ from the one a clean checkout produces, so
    recording it would break the manifest everywhere but on this machine.

    Args:
        root: The deployment directory.

    Returns:
        One line per offending file, naming the fix; empty when every text
        file outside :data:`VERBATIM_DIRS` has LF line endings.
    """
    return [
        f"{name} has CR bytes here but LF in a clean checkout; delete it and "
        f"run `git checkout -- {name}` from {root}"
        for name in sorted(deployed_files(root))
        if Path(name).parts[0] not in VERBATIM_DIRS
        and b"\r" in (root / name).read_bytes()
    ]


def updated_manifest(root: Path, manifest: dict[str, object]) -> dict[str, object]:
    """Return ``manifest`` with its ``files`` map rebuilt from ``root``.

    Everything else rsconnect recorded (locale, Python, Quarto, the package
    manager) is kept as it is. Listed files keep their order, new files follow
    in sorted order, and files no longer on disk are dropped.

    Args:
        root: The deployment directory.
        manifest: The parsed ``manifest.json``. Not modified.

    Returns:
        A new manifest.

    Raises:
        ValueError: If a deployed text file has CR bytes in this working copy
            (see :func:`line_ending_problems`).
    """
    problems = line_ending_problems(root)
    if problems:
        raise ValueError("; ".join(problems))
    on_disk = deployed_files(root)
    recorded = manifest.get("files")
    listed = [n for n in recorded if n in on_disk] if isinstance(recorded, dict) else []
    order = listed + sorted(on_disk - set(listed))
    return {**manifest, "files": {n: {"checksum": checksum(root / n)} for n in order}}


def main(argv: list[str] | None = None) -> int:
    """Report whether the committed manifest is current.

    ``--update`` first rewrites the file map, then checks.

    Args:
        argv: Command-line arguments, for testing. Defaults to ``sys.argv``.

    Returns:
        ``0`` when the manifest matches the directory, ``1`` otherwise.
    """
    parser = argparse.ArgumentParser(description="Connect manifest freshness")
    parser.add_argument(
        "root",
        nargs="?",
        default=str(Path(__file__).resolve().parent),
        help="deployment directory (default: this one)",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="rewrite the files map from this directory, keeping rsconnect's metadata",
    )
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    path = root / MANIFEST_NAME
    if not path.is_file():
        print(f"MISSING {path} - run `make api-manifest`")
        return 1

    if args.update:
        try:
            updated = updated_manifest(
                root, json.loads(path.read_text(encoding="utf-8"))
            )
        except ValueError as error:
            print(f"refusing to update {path}: {error}")
            return 1
        path.write_text(
            json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    problems = stale_entries(root, json.loads(path.read_text(encoding="utf-8")))
    if problems:
        print(f"{path} is out of date:")
        for problem in problems:
            print(f"  {problem}")
        print("\nConnect redeploys only when manifest.json changes, so this edit")
        print("would never reach the published site. Run `make api-manifest`.")
        return 1

    print(f"OK - {path} matches {len(deployed_files(root))} deployed files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
