"""Generate the Insomnia collection for the deviation register.

``make insomnia`` runs this. It reads ``docs/api/probes.yaml`` for the requests
and ``docs/api/DEVIATIONS.md`` for each deviation's title and severity, and
writes an Insomnia v4 export.

Titles and severities are read from the register rather than repeated in the
manifest, so the two cannot drift. The build fails if the manifest and the
register disagree about which ``D-nn`` ids exist.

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

import yaml

REPO_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
API_DIR: Final[Path] = REPO_ROOT / "docs" / "api"
PROBES_PATH: Final[Path] = API_DIR / "probes.yaml"
DEVIATIONS_PATH: Final[Path] = API_DIR / "DEVIATIONS.md"
OUTPUT_PATH: Final[Path] = API_DIR / "insomnia" / "py-xcore-deviations.insomnia_v4.json"

#: ``### D-nn — <title> · <severity>``. The same shape parsed by
#: tests/fixtures/fxtr_openapi.py, which is what makes the register
#: machine-readable in the first place.
HEADING_RE: Final[re.Pattern[str]] = re.compile(
    r"^### (D-\d{2}) — (.*?) · (\S+)\s*$", re.MULTILINE
)

#: Severity -> the folder it lands in. Order is the folder order, and it is
#: deliberate: the six that return wrong data under a 200 come first.
SEVERITY_FOLDERS: Final[dict[str, str]] = {
    "data-loss": "1 — data-loss · wrong data under a 200",
    "breaking": "2 — breaking · clients fail or must special-case",
    "unimplemented": "3 — unimplemented · standard surface that is absent",
    "cosmetic": "4 — cosmetic · wrong but harmless once known",
}

BASELINE_FOLDER: Final[str] = "0 — baseline · run these first"

BASELINE_DESCRIPTION: Final[str] = """\
The 13 requests replayed by `make contract`
(tests/test_openapi_contract.py::LIVE_CASES).

Run this folder before anything else. If these fail you cannot reach the
service -- it is network/VPN gated -- and no result in the other folders means
anything, because a deviation probe and an unreachable host look identical.
"""

COLLECTION_DESCRIPTION: Final[str] = """\
Manual probes for every deviation in docs/api/DEVIATIONS.md.

Most deviations appear as a control/deviation PAIR: run both and compare. The
control shows what a correct service does; the deviation shows what this one
does instead. Each request's description carries the observed result.

The service needs no authentication.

Do not turn URL encoding back on. Every request sets settingEncodeUrl=false on
purpose: the service validates path segments before percent-decoding (D-04), so
encoding `*`, `,` or `[` silently changes what is being tested -- usually to a
200 with zero rows.

Generated from docs/api/probes.yaml by scripts/build_insomnia.py. Edits here
are lost on the next `make insomnia`; change the manifest instead.
"""

#: Insomnia records a timestamp on export. Pinned so regenerating an unchanged
#: manifest produces an unchanged file.
EXPORT_DATE: Final[str] = "2026-01-01T00:00:00.000Z"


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


def deviation_headings(text: str) -> dict[str, tuple[str, str]]:
    """Extract every deviation heading from the register.

    Args:
        text: Contents of ``DEVIATIONS.md``.

    Returns:
        Mapping of deviation id to ``(title, severity)``.
    """
    return {
        match.group(1): (match.group(2).strip(), match.group(3).strip())
        for match in HEADING_RE.finditer(text)
    }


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


def _query_for(request: dict[str, Any]) -> dict[str, str]:
    """Build a request's query mapping, applying any padding directive.

    Args:
        request: A manifest request entry.

    Returns:
        Query parameter name to value.
    """
    query = {str(k): str(v) for k, v in (request.get("query") or {}).items()}
    padding = request.get("padding")
    if padding is not None:
        query[str(padding["param"])] = "A" * int(padding["length"])
    return query


def _request_resource(
    request: dict[str, Any],
    *,
    parent_id: str,
    scope: str,
    sort_key: int,
    environment: dict[str, str],
) -> dict[str, Any]:
    """Build one Insomnia request resource.

    Args:
        request: A manifest request entry.
        parent_id: Id of the folder holding it.
        scope: Unique prefix for deriving stable ids.
        sort_key: Insomnia's ordering key; lower sorts first.
        environment: The manifest's environment block.

    Returns:
        An Insomnia ``request`` resource.
    """
    name = str(request["name"])
    url = "{{ _.base_url }}" + _expand(str(request["path"]), environment)
    headers = {str(k): str(v) for k, v in (request.get("headers") or {}).items()}

    return {
        "_id": _oid("req", scope, name),
        "_type": "request",
        "parentId": parent_id,
        "created": 0,
        "modified": 0,
        "name": name,
        "description": f"Expected: {request['expect']}",
        "method": str(request.get("method", "GET")),
        "url": url,
        "parameters": _pairs(_query_for(request), f"{scope}/{name}/q"),
        "headers": _pairs(headers, f"{scope}/{name}/h"),
        "body": {},
        "authentication": {},
        "preRequestScript": "",
        "afterResponseScript": "",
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
    name: str, description: str, *, parent_id: str, scope: str, sort_key: int
) -> dict[str, Any]:
    """Build one Insomnia folder resource."""
    return {
        "_id": _oid("fld", scope),
        "_type": "request_group",
        "parentId": parent_id,
        "created": 0,
        "modified": 0,
        "name": name,
        "description": description,
        "environment": {},
        "environmentPropertyOrder": None,
        "preRequestScript": "",
        "afterResponseScript": "",
        "metaSortKey": sort_key,
    }


def build_collection(
    manifest: dict[str, Any], headings: dict[str, tuple[str, str]]
) -> dict[str, Any]:
    """Build the whole Insomnia v4 export.

    Args:
        manifest: Parsed ``probes.yaml``.
        headings: Deviation id to ``(title, severity)`` from the register.

    Returns:
        The export document, ready to serialise.

    Raises:
        ValueError: If the manifest and the register disagree on which ids
            exist, or if a probe carries a severity with no folder.
    """
    environment: dict[str, str] = {
        str(k): str(v) for k, v in manifest["environment"].items()
    }
    probes: list[dict[str, Any]] = list(manifest["probes"])

    documented = set(headings)
    probed = {str(probe["id"]) for probe in probes}
    if probed != documented:
        missing = sorted(documented - probed)
        extra = sorted(probed - documented)
        raise ValueError(
            "probes.yaml and DEVIATIONS.md disagree.\n"
            f"  in the register but not probed: {missing or 'none'}\n"
            f"  probed but not in the register: {extra or 'none'}"
        )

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

    sort = 0

    baseline_id = _oid("fld", "baseline")
    resources.append(
        _folder_resource(
            BASELINE_FOLDER,
            BASELINE_DESCRIPTION,
            parent_id=workspace_id,
            scope="baseline",
            sort_key=sort,
        )
    )
    for entry in manifest.get("baseline") or []:
        sort += 1
        resources.append(
            _request_resource(
                entry,
                parent_id=baseline_id,
                scope="baseline",
                sort_key=sort,
                environment=environment,
            )
        )

    by_severity: dict[str, list[dict[str, Any]]] = {key: [] for key in SEVERITY_FOLDERS}
    for probe in probes:
        _, severity = headings[str(probe["id"])]
        if severity not in by_severity:
            raise ValueError(
                f"{probe['id']}: severity {severity!r} has no folder. "
                f"Known severities: {sorted(SEVERITY_FOLDERS)}"
            )
        by_severity[severity].append(probe)

    for severity, folder_name in SEVERITY_FOLDERS.items():
        group = by_severity[severity]
        sort += 1
        severity_id = _oid("fld", severity)
        resources.append(
            _folder_resource(
                folder_name,
                f"{len(group)} entries. See docs/api/DEVIATIONS.md.",
                parent_id=workspace_id,
                scope=severity,
                sort_key=sort,
            )
        )

        for probe in sorted(group, key=lambda item: str(item["id"])):
            probe_id = str(probe["id"])
            title, _ = headings[probe_id]
            sort += 1
            folder_id = _oid("fld", probe_id)
            resources.append(
                _folder_resource(
                    f"{probe_id} — {title}",
                    str(probe.get("note") or "").strip(),
                    parent_id=severity_id,
                    scope=probe_id,
                    sort_key=sort,
                )
            )
            for entry in probe.get("requests") or []:
                sort += 1
                resources.append(
                    _request_resource(
                        entry,
                        parent_id=folder_id,
                        scope=probe_id,
                        sort_key=sort,
                        environment=environment,
                    )
                )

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
    manifest = yaml.safe_load(PROBES_PATH.read_text(encoding="utf-8"))
    headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))

    try:
        collection = build_collection(manifest, headings)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render(collection), encoding="utf-8")

    requests = sum(1 for item in collection["resources"] if item["_type"] == "request")
    print(
        f"Wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}: "
        f"{len(headings)} deviations, {requests} requests"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
