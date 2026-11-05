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

The output is deterministic -- ids are derived from stable paths and there are
no timestamps -- because ``tests/test_insomnia_collection.py`` asserts that the
committed file matches a fresh build.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Final

from _collection_tree import (
    COLLECTION_DESCRIPTION,
    SEVERITY_FOLDERS,
    Folder,
    Leaf,
    build_tree,
    tool_environment,
)
from _probe_manifest import (
    API_DIR,
    DEVIATIONS_PATH,
    PUBLISH_DIR,
    REPO_ROOT,
    content_type,
    deviation_headings,
    load_manifest,
    query_for,
    request_headers,
)

__all__ = ["SEVERITY_FOLDERS", "build_collection", "deviation_headings", "render"]

OUTPUT_PATH: Final[Path] = API_DIR / "insomnia" / "py-xcore-deviations.insomnia_v4.json"

#: Insomnia records a timestamp on export. Pinned so regenerating an unchanged
#: manifest produces an unchanged file.
EXPORT_DATE: Final[str] = "2026-01-01T00:00:00.000Z"

#: What bearer auth sends: Insomnia fills it from the environment's `token`
#: variable, which is committed empty.
CREDENTIAL_TEMPLATE: Final[str] = "{{ _.token }}"


def _oid(prefix: str, *parts: str) -> str:
    """Build a stable Insomnia resource id.

    Args:
        prefix: Insomnia's type prefix, e.g. ``req`` or ``fld``.
        *parts: Components of a path that uniquely identifies the resource.

    Returns:
        An id that is identical across runs for the same inputs.
    """
    digest = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
    return f"{prefix}_{digest[:24]}"


def _pairs(mapping: dict[str, str], scope: str) -> list[dict[str, Any]]:
    """Convert a name/value mapping into Insomnia's pair list."""
    return [
        {
            "id": _oid("pair", scope, name),
            "name": name,
            "value": value,
            "description": "",
            "disabled": False,
        }
        for name, value in mapping.items()
    ]


def _expand(path: str, environment: dict[str, str]) -> str:
    """Expand ``{flow}``-style manifest placeholders into Insomnia variables.

    The manifest stays tool-neutral; only this function knows about Insomnia's
    nunjucks syntax.

    Args:
        path: A manifest path, e.g. ``/data/dataflow/{flow}``.
        environment: The manifest's environment block, used to reject unknown
            placeholders.

    Returns:
        The path with each placeholder replaced by ``{{ _.name }}``.

    Raises:
        ValueError: If the path references a name the environment lacks.
    """
    for name in re.findall(r"\{(\w+)\}", path):
        if name not in environment:
            raise ValueError(
                f"probes.yaml: path {path!r} uses {{{name}}}, which the "
                f"environment block does not define"
            )
    return re.sub(r"\{(\w+)\}", r"{{ _.\1 }}", path)


def _request_resource(
    leaf: Leaf, *, parent_id: str, sort_key: int, environment: dict[str, str]
) -> dict[str, Any]:
    """Build one Insomnia request resource from a tree leaf."""
    request = leaf.request
    url = "{{ _.base_url }}" + _expand(str(request["path"]), environment)
    body: dict[str, Any] = {}
    if leaf.body is not None:
        body = {
            "mimeType": content_type(request) or "text/plain",
            "text": _expand(leaf.body, environment),
        }
    authentication: dict[str, Any] = {}
    if request.get("auth") == "bearer":
        authentication = {
            "type": "bearer",
            "token": CREDENTIAL_TEMPLATE,
            "prefix": "",
            "disabled": False,
        }
    return {
        "_id": _oid("req", leaf.scope, leaf.name),
        "_type": "request",
        "parentId": parent_id,
        "created": 0,
        "modified": 0,
        "name": leaf.name,
        "description": leaf.description,
        "method": str(request.get("method", "GET")),
        "url": url,
        "parameters": _pairs(query_for(request), f"{leaf.scope}/{leaf.name}/q"),
        "headers": _pairs(request_headers(request), f"{leaf.scope}/{leaf.name}/h"),
        "body": body,
        "authentication": authentication,
        "preRequestScript": "",
        "afterResponseScript": leaf.script,
        "metaSortKey": sort_key,
        "isPrivate": False,
        "pathParameters": [],
        "settingStoreCookies": True,
        "settingSendCookies": True,
        "settingDisableRenderRequestBody": False,
        # Load-bearing. See COLLECTION_DESCRIPTION and D-04.
        "settingEncodeUrl": False,
        "settingRebuildPath": True,
        "settingFollowRedirects": "global",
    }


def _folder_resource(
    folder: Folder, *, parent_id: str, sort_key: int
) -> dict[str, Any]:
    """Build one Insomnia folder resource."""
    return {
        "_id": _oid("fld", folder.scope),
        "_type": "request_group",
        "parentId": parent_id,
        "created": 0,
        "modified": 0,
        "name": folder.name,
        "description": folder.description,
        "environment": {},
        "environmentPropertyOrder": None,
        "preRequestScript": "",
        "afterResponseScript": "",
        "metaSortKey": sort_key,
    }


def _flatten(
    folder: Folder,
    parent_id: str,
    environment: dict[str, str],
    resources: list[dict[str, Any]],
) -> None:
    """Append a folder and everything under it, in order."""
    resources.append(
        _folder_resource(folder, parent_id=parent_id, sort_key=len(resources))
    )
    folder_id = resources[-1]["_id"]
    for child in folder.children:
        if isinstance(child, Folder):
            _flatten(child, folder_id, environment, resources)
        else:
            resources.append(
                _request_resource(
                    child,
                    parent_id=folder_id,
                    sort_key=len(resources),
                    environment=environment,
                )
            )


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
    environment = tool_environment(manifest)
    workspace_id = _oid("wrk", "py-xcore-deviations")
    resources: list[dict[str, Any]] = [
        {
            "_id": workspace_id,
            "_type": "workspace",
            "parentId": None,
            "created": 0,
            "modified": 0,
            "name": "py-xcore — xcore SDMX deviations",
            "description": COLLECTION_DESCRIPTION,
            "scope": "collection",
        },
        {
            "_id": _oid("env", "base"),
            "_type": "environment",
            "parentId": workspace_id,
            "created": 0,
            "modified": 0,
            "name": "Base Environment",
            "data": environment,
            "dataPropertyOrder": {"&": list(environment)},
            "color": None,
            "isPrivate": False,
            "metaSortKey": 0,
        },
    ]
    for folder in build_tree(manifest, headings, publish_dir=publish_dir):
        _flatten(folder, workspace_id, environment, resources)
    return {
        "_type": "export",
        "__export_format": 4,
        "__export_date": EXPORT_DATE,
        "__export_source": "py-xcore:docs/api/probes.yaml",
        "resources": resources,
    }


def render(collection: dict[str, Any]) -> str:
    """Serialise the export exactly as it is written to disk."""
    return json.dumps(collection, indent=2, ensure_ascii=False) + "\n"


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
