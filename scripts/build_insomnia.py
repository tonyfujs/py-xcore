"""Generate the Insomnia collection for the deviation register.

``make insomnia`` runs this. It reads ``docs/api/probes.yaml`` for the requests
and ``docs/api/DEVIATIONS.md`` for each deviation's title and severity, and
writes an Insomnia v4 export. The folder tree is shared with the Postman
collection (``scripts/_collection_tree.py``); this module only serialises it.

Titles and severities are read from the register rather than repeated in the
manifest, so the two cannot drift. The build fails if the manifest and the
register disagree about which ``D-nn`` ids exist.

Each request's after-response script asserts what SDMX requires (the
manifest's ``standard:`` block). Insomnia 9 and later run these; earlier
versions ignore them and still send the requests.

The output is deterministic (``scripts/_insomnia_export.py`` serialises it)
because ``tests/test_insomnia_collection.py`` asserts that the committed file
matches a fresh build.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

from _collection_tree import (
    COLLECTION_DESCRIPTION,
    SEVERITY_FOLDERS,
    build_tree,
    tool_environment,
)
from _insomnia_export import (
    CREDENTIAL_TEMPLATE,
    export_document,
    render,
    to_template,
)
from _probe_manifest import (
    API_DIR,
    DEVIATIONS_PATH,
    PUBLISH_DIR,
    REPO_ROOT,
    deviation_headings,
    load_manifest,
)

__all__ = [
    "CREDENTIAL_TEMPLATE",
    "SEVERITY_FOLDERS",
    "build_collection",
    "deviation_headings",
    "render",
    "to_template",
]

OUTPUT_PATH: Final[Path] = API_DIR / "insomnia" / "py-xcore-deviations.insomnia_v4.json"


def build_collection(
    manifest: dict[str, Any],
    headings: dict[str, tuple[str, str]],
    *,
    publish_dir: Path = PUBLISH_DIR,
) -> dict[str, Any]:
    """Build the whole Insomnia v4 export.

    Args:
        manifest: Parsed ``probes.yaml``.
        headings: Deviation id to ``(title, severity)`` from the register.
        publish_dir: The folder request bodies are read from.

    Returns:
        The export document, ready to serialise.

    Raises:
        ValueError: If the manifest and the register disagree on which ids
            exist, or if a probe carries a severity with no folder.
    """
    return export_document(
        build_tree(manifest, headings, publish_dir=publish_dir),
        tool_environment(manifest),
        workspace_key="py-xcore-deviations",
        environment_key="base",
        name="py-xcore — xcore SDMX deviations",
        description=COLLECTION_DESCRIPTION,
        source="py-xcore:docs/api/probes.yaml",
    )


def main() -> int:
    """Entry point for ``make insomnia``.

    Returns:
        A process exit status.
    """
    manifest = load_manifest()
    headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))

    try:
        collection = build_collection(manifest, headings)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render(collection), encoding="utf-8", newline="\n")

    requests = sum(1 for item in collection["resources"] if item["_type"] == "request")
    print(
        f"Wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}: "
        f"{len(headings)} deviations, {requests} requests"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
