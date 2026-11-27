"""Generate the Postman collection for the deviation register.

``make postman`` runs this. It serialises the same folder tree as the Insomnia
collection (``scripts/_collection_tree.py``) as a Postman Collection v2.1 file,
so the service team can use whichever tool they have.

Every request sets ``protocolProfileBehavior.disableUrlEncoding``: the service
validates path segments before percent-decoding (D-04), so letting Postman
encode ``*``, ``,`` or ``[`` would silently change what is being tested. Each
request's test script asserts what SDMX requires (the manifest's
``standard:`` block); on today's service the deviation tests fail by design.

The output is deterministic, because ``tests/test_postman_collection.py``
asserts that the committed file matches a fresh build.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Final

from _collection_tree import (
    COLLECTION_DESCRIPTION,
    Folder,
    Leaf,
    build_tree,
    tool_environment,
)
from _probe_manifest import (
    API_DIR,
    API_KEY_HEADER,
    AUTH_MODES,
    DEVIATIONS_PATH,
    PUBLISH_DIR,
    REPO_ROOT,
    content_type,
    deviation_headings,
    load_manifest,
    query_for,
    request_base,
    request_headers,
)

OUTPUT_PATH: Final[Path] = (
    API_DIR / "postman" / "py-xcore-deviations.postman_collection.json"
)

SCHEMA_URL: Final[str] = (
    "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
)

#: Namespace for the collection's deterministic ``_postman_id``.
NAMESPACE: Final[uuid.UUID] = uuid.uuid5(uuid.NAMESPACE_URL, "py-xcore:postman")


def _expand(path: str, environment: dict[str, str]) -> str:
    """Expand ``{flow}``-style manifest placeholders into Postman variables.

    Args:
        path: A manifest path, e.g. ``/data/dataflow/{flow}``.
        environment: The manifest's environment block.

    Returns:
        The path with each placeholder replaced by ``{{name}}``.

    Raises:
        ValueError: If the path references a name the environment lacks.
    """
    for name in re.findall(r"\{(\w+)\}", path):
        if name not in environment:
            raise ValueError(
                f"probes.yaml: path {path!r} uses {{{name}}}, which the "
                f"environment block does not define"
            )
    return re.sub(r"\{(\w+)\}", r"{{\1}}", path)


def _url(request: dict[str, Any], environment: dict[str, str]) -> str:
    url = (
        "{{" + request_base(request) + "}}" + _expand(str(request["path"]), environment)
    )
    query = query_for(request)
    if query:
        url += "?" + "&".join(f"{name}={value}" for name, value in query.items())
    return url


def _language(media_type: str | None) -> str:
    lowered = (media_type or "").lower()
    if "json" in lowered:
        return "json"
    return "xml" if "xml" in lowered else "text"


def _auth(mode: str) -> dict[str, Any]:
    """Postman's ``auth`` object for a manifest ``auth`` mode.

    ``api_key`` is how xcore authenticates (``x-api-key: <token>``). ``basic``
    sends ``Authorization: Basic <token>``, the key itself, through the same
    API Key auth: Postman's Basic auth would base64-encode ``user:password``,
    which sxs does not read. ``bearer`` survives for the probes showing that
    xcore answers it with ``500`` (D-62).
    """
    if mode == "api_key":
        return {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": API_KEY_HEADER, "type": "string"},
                {"key": "value", "value": "{{token}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"},
            ],
        }
    if mode == "basic":
        return {
            "type": "apikey",
            "apikey": [
                {"key": "key", "value": "Authorization", "type": "string"},
                {"key": "value", "value": "Basic {{token}}", "type": "string"},
                {"key": "in", "value": "header", "type": "string"},
            ],
        }
    if mode == "bearer":
        return {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}],
        }
    raise ValueError(f"unknown auth {mode!r}; expected one of {sorted(AUTH_MODES)}")


def _item(leaf: Leaf, environment: dict[str, str]) -> dict[str, Any]:
    request = leaf.request
    item: dict[str, Any] = {
        "name": leaf.name,
        "request": {
            "method": str(request.get("method", "GET")),
            "header": [
                {"key": k, "value": v} for k, v in request_headers(request).items()
            ],
            "url": _url(request, environment),
            "description": leaf.description,
        },
        # Load-bearing. See the module docstring and D-04.
        "protocolProfileBehavior": {"disableUrlEncoding": True},
    }
    if leaf.body is not None:
        item["request"]["body"] = {
            "mode": "raw",
            "raw": _expand(leaf.body, environment),
            "options": {"raw": {"language": _language(content_type(request))}},
        }
    if request.get("auth") is not None:
        item["request"]["auth"] = _auth(str(request["auth"]))
    if leaf.script:
        item["event"] = [
            {
                "listen": "test",
                "script": {"type": "text/javascript", "exec": leaf.script.splitlines()},
            }
        ]
    return item


def _folder(folder: Folder, environment: dict[str, str]) -> dict[str, Any]:
    return {
        "name": folder.name,
        "description": folder.description,
        "item": [
            _folder(child, environment)
            if isinstance(child, Folder)
            else _item(child, environment)
            for child in folder.children
        ],
    }


def build_collection(
    manifest: dict[str, Any],
    headings: dict[str, tuple[str, str]],
    *,
    publish_dir: Path = PUBLISH_DIR,
) -> dict[str, Any]:
    """Build the whole Postman Collection v2.1 document.

    Args:
        manifest: Parsed ``probes.yaml``.
        headings: Deviation id to ``(title, severity)`` from the register.
        publish_dir: The folder request bodies are read from.

    Returns:
        The collection, ready to serialise.

    Raises:
        ValueError: If the manifest and the register disagree on which ids
            exist, or if a probe carries a severity with no folder.
    """
    environment = tool_environment(manifest)
    return {
        "info": {
            "_postman_id": str(uuid.uuid5(NAMESPACE, "py-xcore-deviations")),
            "name": "py-xcore — xcore SDMX deviations",
            "description": COLLECTION_DESCRIPTION,
            "schema": SCHEMA_URL,
        },
        "variable": [{"key": k, "value": v} for k, v in environment.items()],
        "item": [
            _folder(f, environment)
            for f in build_tree(manifest, headings, publish_dir=publish_dir)
        ],
    }


def render(collection: dict[str, Any]) -> str:
    """Serialise the collection exactly as it is written to disk."""
    return json.dumps(collection, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    """Entry point for ``make postman``.

    Returns:
        A process exit status.
    """
    headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))
    try:
        collection = build_collection(load_manifest(), headings)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render(collection), encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
