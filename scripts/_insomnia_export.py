"""Serialise a collection tree as an Insomnia v4 export.

``build_insomnia.py`` (the deviation register) and
``build_insomnia_workflows.py`` (the basic workflows) both lay out a tree of
:class:`~_collection_tree.Folder` and :class:`~_collection_tree.Leaf` objects;
this module is the one place that knows Insomnia's resource format.

The output is deterministic -- ids are derived from stable paths and there are
no timestamps -- because each collection has a test asserting that the
committed file matches a fresh build.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from _collection_tree import Folder, Leaf
from _probe_manifest import (
    API_KEY_HEADER,
    AUTH_MODES,
    content_type,
    query_for,
    request_headers,
)

#: Insomnia records a timestamp on export. Pinned so regenerating an unchanged
#: manifest produces an unchanged file.
EXPORT_DATE: Final[str] = "2026-01-01T00:00:00.000Z"

#: The credential every authenticated request sends: Insomnia fills it from the
#: environment's `token` variable, which holds the user's xcore API key and is
#: committed empty.
CREDENTIAL_TEMPLATE: Final[str] = "{{ _.token }}"


def authentication(mode: str | None) -> dict[str, Any]:
    """Build Insomnia's ``authentication`` object for a manifest ``auth`` mode.

    ``api_key`` is Insomnia's API Key auth, which Insomnia 13.4.0 sends as the
    header ``key: value`` (``getAuthHeader``): here ``x-api-key: <token>``, how
    xcore authenticates. ``bearer`` survives for the probes showing that xcore
    answers a bearer token with ``500`` (D-62).

    Args:
        mode: The request's ``auth`` value, or ``None`` for no credential.

    Returns:
        The object, empty for no credential.

    Raises:
        ValueError: If ``mode`` is not one of :data:`_probe_manifest.AUTH_MODES`.
    """
    if mode is None:
        return {}
    if mode == "api_key":
        return {
            "type": "apikey",
            "disabled": False,
            "key": API_KEY_HEADER,
            "value": CREDENTIAL_TEMPLATE,
            "addTo": "header",
        }
    if mode == "bearer":
        return {
            "type": "bearer",
            "token": CREDENTIAL_TEMPLATE,
            "prefix": "",
            "disabled": False,
        }
    raise ValueError(f"unknown auth {mode!r}; expected one of {sorted(AUTH_MODES)}")


@dataclass(frozen=True)
class SubEnvironment:
    """One Insomnia sub-environment: variables that override the base's.

    Insomnia merges the selected sub-environment over the Base Environment, so
    a collection with one per service instance switches instance from its
    environment menu.

    Attributes:
        name: The name shown in Insomnia's environment menu.
        data: Variable name to committed value.
        color: A ``#rrggbb`` colour shown next to the name, or ``None``.
    """

    name: str
    data: dict[str, str]
    color: str | None = None


def stable_id(prefix: str, *parts: str) -> str:
    """Build a stable Insomnia resource id.

    Insomnia keys resources by id across every workspace it holds, so two
    collections must never derive the same id for different resources.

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
            "id": stable_id("pair", scope, name),
            "name": name,
            "value": value,
            "description": "",
            "disabled": False,
        }
        for name, value in mapping.items()
    ]


def to_template(path: str, environment: dict[str, str]) -> str:
    """Expand ``{flow}``-style manifest placeholders into Insomnia variables.

    The manifests stay tool-neutral; only this function knows about Insomnia's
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


def request_resource(
    leaf: Leaf, *, parent_id: str, sort_key: int, environment: dict[str, str]
) -> dict[str, Any]:
    """Build one Insomnia request resource from a tree leaf.

    Args:
        leaf: The request, its description and its scripts.
        parent_id: The id of the folder holding it.
        sort_key: Its position in the export.
        environment: The manifest's environment block.

    Returns:
        The request resource.

    Raises:
        ValueError: If the path or body uses a placeholder the environment
            lacks.
    """
    request = leaf.request
    url = "{{ _.base_url }}" + to_template(str(request["path"]), environment)
    body: dict[str, Any] = {}
    if leaf.body is not None:
        body = {
            "mimeType": content_type(request) or "text/plain",
            "text": to_template(leaf.body, environment),
        }
    auth = request.get("auth")
    return {
        "_id": stable_id("req", leaf.scope, leaf.name),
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
        "authentication": authentication(None if auth is None else str(auth)),
        "preRequestScript": "",
        "afterResponseScript": leaf.script,
        "metaSortKey": sort_key,
        "isPrivate": False,
        "pathParameters": [],
        "settingStoreCookies": True,
        "settingSendCookies": True,
        "settingDisableRenderRequestBody": False,
        # Load-bearing. The service validates path segments before decoding
        # them (D-04), so an encoded `*`, `,` or `[` changes what is sent.
        "settingEncodeUrl": False,
        "settingRebuildPath": True,
        "settingFollowRedirects": "global",
    }


def folder_resource(folder: Folder, *, parent_id: str, sort_key: int) -> dict[str, Any]:
    """Build one Insomnia folder resource.

    Args:
        folder: The folder.
        parent_id: The id of the workspace or folder holding it.
        sort_key: Its position in the export.

    Returns:
        The folder (``request_group``) resource.
    """
    return {
        "_id": stable_id("fld", folder.scope),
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
        folder_resource(folder, parent_id=parent_id, sort_key=len(resources))
    )
    folder_id = resources[-1]["_id"]
    for child in folder.children:
        if isinstance(child, Folder):
            _flatten(child, folder_id, environment, resources)
        else:
            resources.append(
                request_resource(
                    child,
                    parent_id=folder_id,
                    sort_key=len(resources),
                    environment=environment,
                )
            )


def _sub_environment_resources(
    sub_environments: Sequence[SubEnvironment],
    active: str | None,
    *,
    parent_id: str,
    environment_key: str,
) -> list[dict[str, Any]]:
    """Build the sub-environment resources, the active one first.

    Insomnia 13.4.0 (``importResourcesToNewWorkspace``) selects the first
    sub-environment of an imported file, and its environment menu sorts them by
    ``metaSortKey``. So the active one is emitted first, and ``metaSortKey``
    keeps the menu in the order given.
    """
    names = [sub.name for sub in sub_environments]
    duplicated = sorted({n for n in names if names.count(n) > 1})
    if duplicated:
        raise ValueError(f"sub-environment names used twice: {duplicated}")
    if active is not None and active not in names:
        raise ValueError(
            f"the active environment {active!r} is not a sub-environment; "
            f"expected one of {names}"
        )
    ordered = sorted(sub_environments, key=lambda sub: sub.name != active)
    return [
        {
            "_id": stable_id("env", environment_key, sub.name),
            "_type": "environment",
            "parentId": parent_id,
            "created": 0,
            "modified": 0,
            "name": sub.name,
            "data": sub.data,
            "dataPropertyOrder": {"&": list(sub.data)},
            "color": sub.color,
            "isPrivate": False,
            "metaSortKey": names.index(sub.name) + 1,
        }
        for sub in ordered
    ]


def export_document(
    tree: list[Folder],
    environment: dict[str, str],
    *,
    workspace_key: str,
    environment_key: str,
    name: str,
    description: str,
    source: str,
    sub_environments: Sequence[SubEnvironment] = (),
    active_environment: str | None = None,
) -> dict[str, Any]:
    """Build a whole Insomnia v4 export from a folder tree.

    Args:
        tree: The top-level folders, in order.
        environment: The variables of the collection's base environment. Path
            and body placeholders must be defined here.
        workspace_key: Seeds the workspace id; unique per collection.
        environment_key: Seeds the base environment's id, and the
            sub-environments'; unique per collection, or importing one
            collection replaces the other's.
        name: The workspace name shown in Insomnia.
        description: The workspace description.
        source: The ``__export_source`` value naming the manifest.
        sub_environments: Environments the user picks between, merged over
            the base when selected, in the order of Insomnia's menu. None by
            default.
        active_environment: The sub-environment Insomnia selects on import;
            the first when ``None``.

    Returns:
        The export document, ready to serialise with :func:`render`.

    Raises:
        ValueError: If a path or body uses a placeholder the environment
            lacks, two sub-environments share a name, or
            ``active_environment`` names none of them.
    """
    workspace_id = stable_id("wrk", workspace_key)
    base_id = stable_id("env", environment_key)
    resources: list[dict[str, Any]] = [
        {
            "_id": workspace_id,
            "_type": "workspace",
            "parentId": None,
            "created": 0,
            "modified": 0,
            "name": name,
            "description": description,
            "scope": "collection",
        },
        {
            "_id": base_id,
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
        *_sub_environment_resources(
            sub_environments,
            active_environment,
            parent_id=base_id,
            environment_key=environment_key,
        ),
    ]
    for folder in tree:
        _flatten(folder, workspace_id, environment, resources)
    return {
        "_type": "export",
        "__export_format": 4,
        "__export_date": EXPORT_DATE,
        "__export_source": source,
        "resources": resources,
    }


def render(collection: dict[str, Any]) -> str:
    """Serialise the export exactly as it is written to disk.

    Args:
        collection: An export built by :func:`export_document`.

    Returns:
        Indented JSON with a trailing newline.
    """
    return json.dumps(collection, indent=2, ensure_ascii=False) + "\n"


def dotted_keys(value: object) -> list[str]:
    """Every mapping key, at any depth, that contains a ``.``.

    Insomnia refuses to import a file holding one: its importer
    (``src/main/importers/convert.ts``, ``dotInKeyNameInvariant``, as shipped in
    Insomnia 13.4.0) throws on the first such key. An environment variable
    named ``flow.id`` would make the whole collection unimportable.

    Args:
        value: A decoded JSON document, or any part of one.

    Returns:
        The offending keys, each mapping's own before its children's; empty
        when Insomnia would accept every key.
    """
    if isinstance(value, dict):
        own = [str(key) for key in value if "." in str(key)]
        return own + [key for item in value.values() for key in dotted_keys(item)]
    if isinstance(value, list):
        return [key for item in value for key in dotted_keys(item)]
    return []
