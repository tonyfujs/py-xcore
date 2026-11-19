"""Serialise a collection tree as an Insomnia v5 YAML collection.

Insomnia 13 exports and syncs collections as v5 YAML
(``type: collection.insomnia.rest/5.0``). ``build_insomnia_workflows.py`` writes
the workflows collection in that format, so the committed file is what a user's
own export of it looks like. The shape is the one Insomnia 13.4.0 itself writes
(``getInsomniaV5DataExport``), and its import accepts (``InsomniaFileSchema``):
a nested ``collection`` of folders and requests, and one ``environments`` block
holding the base environment and its sub-environments.

What a request means to Insomnia -- its URL, body, authentication and ids, and
the order of sub-environments -- comes from ``_insomnia_export.py``, shared with
the v4 deviation collection.

The output is deterministic: ids are derived from stable paths, every timestamp
is ``0``, and no cookie jar is written. ``tests/test_insomnia_workflows.py``
asserts that the committed file matches a fresh build.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

import yaml

from _collection_tree import Folder, Leaf
from _insomnia_export import (
    SubEnvironment,
    ordered_sub_environments,
    request_authentication,
    request_body,
    request_url,
    stable_id,
)
from _probe_manifest import query_for, request_headers

#: The file type and schema version Insomnia 13.4.0 writes for a collection.
V5_TYPE: Final[str] = "collection.insomnia.rest/5.0"
SCHEMA_VERSION: Final[str] = "5.1"

#: Every request's settings. ``encodeUrl`` is load-bearing: the service
#: validates path segments before decoding them (D-04), so an encoded ``*``,
#: ``,`` or ``[`` changes what is sent.
REQUEST_SETTINGS: Final[dict[str, Any]] = {
    "renderRequestBody": True,
    "encodeUrl": False,
    "followRedirects": "global",
    "cookies": {"send": True, "store": True},
    "rebuildPath": True,
}


def _pairs(mapping: dict[str, str]) -> list[dict[str, Any]]:
    """Convert a name/value mapping into v5's parameter or header list."""
    return [
        {"name": name, "value": value, "description": "", "disabled": False}
        for name, value in mapping.items()
    ]


def request_item(
    leaf: Leaf, *, sort_key: int, environment: dict[str, str]
) -> dict[str, Any]:
    """Build one v5 request from a tree leaf.

    Keys come in the order Insomnia writes them; empty parts are left out, as
    Insomnia leaves them out.

    Args:
        leaf: The request, its description and its scripts.
        sort_key: Its position in its folder.
        environment: The variables path and body placeholders must be defined
            in.

    Returns:
        The request.

    Raises:
        ValueError: If the path or body uses a placeholder the environment
            lacks.
    """
    request = leaf.request
    item: dict[str, Any] = {
        "url": request_url(leaf, environment),
        "name": leaf.name,
        "meta": {
            "id": stable_id("req", leaf.scope, leaf.name),
            "created": 0,
            "modified": 0,
            "isPrivate": False,
            "description": leaf.description,
            "sortKey": sort_key,
        },
        "method": str(request.get("method", "GET")),
    }
    parts: dict[str, Any] = {
        "body": request_body(leaf, environment),
        "parameters": _pairs(query_for(request)),
        "headers": _pairs(request_headers(request)),
        "authentication": request_authentication(leaf),
        "scripts": {"afterResponse": leaf.script} if leaf.script else {},
    }
    item.update({key: value for key, value in parts.items() if value})
    item["settings"] = {**REQUEST_SETTINGS, "cookies": {"send": True, "store": True}}
    return item


def folder_item(
    folder: Folder, *, sort_key: int, environment: dict[str, str]
) -> dict[str, Any]:
    """Build one v5 folder and everything under it, in order.

    Args:
        folder: The folder.
        sort_key: Its position among its siblings.
        environment: The variables path and body placeholders must be defined
            in.

    Returns:
        The folder, its ``children`` nested.

    Raises:
        ValueError: If a request under it uses a placeholder the environment
            lacks.
    """
    children = [
        folder_item(child, sort_key=position, environment=environment)
        if isinstance(child, Folder)
        else request_item(child, sort_key=position, environment=environment)
        for position, child in enumerate(folder.children)
    ]
    return {
        "name": folder.name,
        "meta": {
            "id": stable_id("fld", folder.scope),
            "created": 0,
            "modified": 0,
            "sortKey": sort_key,
            "description": folder.description,
        },
        "children": children,
    }


def environments_block(
    environment: dict[str, str],
    sub_environments: Sequence[SubEnvironment],
    active: str | None,
    *,
    environment_key: str,
) -> dict[str, Any]:
    """Build the ``environments`` block: the base and its sub-environments.

    Insomnia 13.4.0 imports ``subEnvironments`` in array order and selects the
    first, so the active one is written first; ``meta.sortKey`` keeps the menu
    in the order given (:func:`_insomnia_export.ordered_sub_environments`).

    Args:
        environment: The base environment's variables.
        sub_environments: The sub-environments, in menu order.
        active: The sub-environment to select on import; the first when
            ``None``.
        environment_key: Seeds the environment ids; unique per collection.

    Returns:
        The block.

    Raises:
        ValueError: If two sub-environments share a name, or ``active`` names
            none of them.
    """
    subs = []
    for position, sub in ordered_sub_environments(sub_environments, active):
        item: dict[str, Any] = {
            "name": sub.name,
            "meta": {
                "id": stable_id("env", environment_key, sub.name),
                "created": 0,
                "modified": 0,
                "isPrivate": False,
                "sortKey": position,
            },
            "data": dict(sub.data),
        }
        if sub.color is not None:
            item["color"] = sub.color
        subs.append(item)
    block: dict[str, Any] = {
        "name": "Base Environment",
        "meta": {
            "id": stable_id("env", environment_key),
            "created": 0,
            "modified": 0,
            "isPrivate": False,
        },
        "data": dict(environment),
    }
    if subs:
        block["subEnvironments"] = subs
    return block


def export_v5(
    tree: list[Folder],
    environment: dict[str, str],
    *,
    workspace_key: str,
    environment_key: str,
    name: str,
    description: str,
    sub_environments: Sequence[SubEnvironment] = (),
    active_environment: str | None = None,
) -> dict[str, Any]:
    """Build a whole Insomnia v5 collection from a folder tree.

    Args:
        tree: The top-level folders, in order.
        environment: The base environment's variables. Path and body
            placeholders must be defined here.
        workspace_key: Seeds the collection's id; unique per collection.
        environment_key: Seeds the environment ids; unique per collection.
        name: The collection name shown in Insomnia.
        description: The collection description.
        sub_environments: Environments the user picks between, merged over the
            base when selected, in the order of Insomnia's menu.
        active_environment: The sub-environment Insomnia selects on import;
            the first when ``None``.

    Returns:
        The document, ready to serialise with :func:`render_v5`.

    Raises:
        ValueError: If a path or body uses a placeholder the environment
            lacks, two sub-environments share a name, or
            ``active_environment`` names none of them.
    """
    return {
        "type": V5_TYPE,
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "meta": {
            "id": stable_id("wrk", workspace_key),
            "created": 0,
            "modified": 0,
            "description": description,
        },
        "collection": [
            folder_item(folder, sort_key=position, environment=environment)
            for position, folder in enumerate(tree)
        ],
        "environments": environments_block(
            environment,
            sub_environments,
            active_environment,
            environment_key=environment_key,
        ),
    }


class _Dumper(yaml.SafeDumper):
    """A safe dumper that writes multi-line strings as literal blocks.

    It never writes an anchor or alias: a value used twice is written twice,
    as Insomnia writes it.
    """

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def render_v5(document: dict[str, Any]) -> str:
    """Serialise the collection exactly as it is written to disk.

    Multi-line strings -- scripts and descriptions -- are literal blocks, as in
    Insomnia's own exports, so the committed file reads like one. Lines are
    never folded, so a URL stays on its line.

    Args:
        document: A collection built by :func:`export_v5`.

    Returns:
        The YAML text, ending in a newline.
    """
    return yaml.dump(
        document,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=1_000_000,
        default_flow_style=False,
    )
