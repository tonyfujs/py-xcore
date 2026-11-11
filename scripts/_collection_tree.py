"""The folder tree both request collections are built from.

``build_insomnia.py`` and ``build_postman.py`` serialise the same tree into two
formats. Keeping the tree here means the folders, names, descriptions and test
scripts are identical in both tools, so a developer can use either and see the
same thing.

The tree is the manifest seen from the service team's side:

0. the gate and the baseline (run first: if these fail, nothing else means
   anything);
1-4. one folder per severity, one sub-folder per deviation, each carrying the
   developer report's summary, the SDMX rule and the suggested fix, and each
   request carrying its curl command and a conformance test;
5. behaviours verified correct (controls), so a regression is caught;
6. other observations outside SDMX conformance;
7. the requests behind each multi-request integrity check.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from _probe_manifest import (
    JS_PREAMBLE,
    PUBLISH_DIR,
    body_text,
    curl_argv,
    curl_display,
    describe_block,
    js_test,
    status_text,
)

#: Severity -> the folder it lands in. Order is the folder order, and it is
#: deliberate: the entries that return wrong data under a 200 come first.
SEVERITY_FOLDERS: Final[dict[str, str]] = {
    "data-loss": "1 — data-loss · wrong data under a 200",
    "breaking": "2 — breaking · clients fail or must special-case",
    "unimplemented": "3 — unimplemented · standard surface that is absent",
    "cosmetic": "4 — cosmetic · wrong but harmless once known",
}

BASELINE_FOLDER: Final[str] = "0 — baseline · run these first"
CONTROLS_FOLDER: Final[str] = "5 — verified correct · regressions show here"
OBSERVATIONS_FOLDER: Final[str] = "6 — other observations · outside SDMX conformance"
INVARIANTS_FOLDER: Final[str] = "7 — integrity checks · compare these responses"

BASELINE_DESCRIPTION: Final[str] = """\
The gate, then the 13 requests replayed by `make contract`
(tests/test_openapi_contract.py::LIVE_CASES).

Run this folder before anything else. If the gate fails you cannot reach the
service -- it is network-gated -- and no result in the other folders means
anything, because a deviation probe and an unreachable host look identical.
"""

CONTROLS_DESCRIPTION: Final[str] = """\
Behaviours this service gets right, checked so that a regression is noticed.
Every test here should pass.
"""

OBSERVATIONS_DESCRIPTION: Final[str] = """\
Problems that are not SDMX or HTTP-semantics conformance (performance,
information disclosure). No D-nn id; same evidence standard.
"""

INVARIANTS_DESCRIPTION: Final[str] = """\
Each sub-folder holds the requests one integrity check compares. The comparison
itself (decoding each response against its own structures) runs in
`make api-probe`; here you can send the requests and compare by hand.
"""

COLLECTION_DESCRIPTION: Final[str] = """\
Probes for every deviation in docs/api/DEVIATIONS.md, written for the xcore
service team. Each deviation folder says what is wrong, what SDMX requires and
what to change; each request carries the equivalent curl command.

Every request has a test asserting what SDMX requires. On today's service the
tests in folders 1-4 FAIL -- that is the point: a passing test is a fixed
deviation. Folders 0 and 5 should pass. Folder 6 lists other problems.

Read requests need no authentication. Write probes -- the folders with setup
and teardown requests -- need a bearer token: put yours in the `token`
environment variable. Never commit it, and never share an exported environment
that holds it. They only ever touch the sandbox agency (the `sandbox`
variable).

Do not turn URL encoding back on. Every request disables it on purpose: the
service validates path segments before percent-decoding (D-04), so encoding
`*`, `,` or `[` silently changes what is being tested -- usually to a 200 with
zero rows.

Generated from docs/api/probes.yaml. Edits here are lost on the next build;
change the manifest instead.
"""

#: The collection variable bearer auth reads. Committed empty: each user sets
#: their own token locally.
CREDENTIAL_VARIABLE: Final[str] = "token"

SCAFFOLD_NOTE: Final[str] = """\
Run this folder in order. The setup requests create fixtures in the sandbox
agency and the teardown requests remove them; all of them need your token in
the `token` variable. If a run stops part-way, `make api-probe-cleanup` deletes
anything left under the sandbox agency."""


def tool_environment(manifest: dict[str, Any]) -> dict[str, str]:
    """The variables a collection declares: the manifest's, plus an empty token.

    Args:
        manifest: Parsed ``probes.yaml``.

    Returns:
        Variable name to committed value.
    """
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    return {**environment, CREDENTIAL_VARIABLE: ""}


@dataclass
class Leaf:
    """One request in the tree.

    Attributes:
        name: The request's name.
        description: What it shows, its curl command and the SDMX rule.
        request: The manifest request entry.
        script: The JavaScript test, or ``""`` for none.
        scope: Unique path for deriving stable ids.
        body: The request body as committed, placeholders unexpanded, or None.
        pre_script: JavaScript run before the request is sent, or ``""``. The
            deviation collections never set it; the workflow collection uses it
            to refuse a request while the selected instance has no
            ``base_url``, and a write outside the sandbox or where writes are
            off.
    """

    name: str
    description: str
    request: dict[str, Any]
    script: str
    scope: str
    body: str | None = None
    pre_script: str = ""


@dataclass
class Folder:
    """One folder in the tree."""

    name: str
    description: str
    scope: str
    children: list[Folder | Leaf] = field(default_factory=list)


def _label(owner: str, request: dict[str, Any]) -> str:
    standard = request.get("standard") or {}
    rule = str(standard.get("rule") or describe_block(standard))
    if str(request["name"]).startswith("control"):
        return f"[control] {rule}"
    return f"[{owner} · {standard.get('basis', 'none')}] {rule}"


def _leaf(
    request: dict[str, Any],
    owner: str,
    scope: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> Leaf:
    standard = request.get("standard") or {}
    lines = [f"Expected: {request.get('expect', '')}"]
    if standard.get("basis") not in (None, "none"):
        rule = standard.get("rule") or describe_block(standard)
        lines.append(f"SDMX requires ({standard['basis']}): {rule}")
    lines.append(f"curl: {curl_display(curl_argv(request, environment))}")
    test = js_test(_label(owner, request), standard)
    return Leaf(
        name=str(request["name"]),
        description="\n\n".join(lines),
        request=request,
        script=JS_PREAMBLE + test if test else "",
        scope=scope,
        body=body_text(request, publish_dir),
    )


def _scaffold_leaf(
    entry: dict[str, Any],
    stage: str,
    scope: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> Leaf:
    test = js_test(
        f"[{stage}] returns {status_text(entry)}", {"status": entry["status"]}
    )
    description = (
        f"Scaffolding ({stage}): expected status {status_text(entry)}.\n\n"
        f"curl: {curl_display(curl_argv(entry, environment))}"
    )
    return Leaf(
        name=f"{stage} — {entry['name']}",
        description=description,
        request=entry,
        script=JS_PREAMBLE + test,
        scope=scope,
        body=body_text(entry, publish_dir),
    )


def _group_leaves(
    group: dict[str, Any],
    owner: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> list[Folder | Leaf]:
    scope = str(group["id"])
    return [
        *(
            _scaffold_leaf(e, "setup", scope, environment, publish_dir)
            for e in group.get("setup") or []
        ),
        *(
            _leaf(r, owner, scope, environment, publish_dir)
            for r in group.get("requests") or []
        ),
        *(
            _scaffold_leaf(e, "teardown", scope, environment, publish_dir)
            for e in group.get("teardown") or []
        ),
    ]


def _probe_description(probe: dict[str, Any]) -> str:
    report = probe.get("report") or {}
    parts = [str(report.get(key, "")).strip() for key in ("summary",)]
    if report.get("requires"):
        parts.append(f"SDMX requires: {str(report['requires']).strip()}")
    if report.get("fix"):
        parts.append(f"Suggested fix: {str(report['fix']).strip()}")
    if report.get("refs"):
        parts.append("References:\n" + "\n".join(f"- {r}" for r in report["refs"]))
    if probe.get("note"):
        parts.append(str(probe["note"]).strip())
    if probe.get("setup") or probe.get("teardown"):
        parts.append(SCAFFOLD_NOTE)
    return "\n\n".join(p for p in parts if p)


def _check_ids(probes: list[dict[str, Any]], headings: dict[str, Any]) -> None:
    documented = set(headings)
    probed = {str(probe["id"]) for probe in probes}
    if probed != documented:
        missing = sorted(documented - probed) or "none"
        extra = sorted(probed - documented) or "none"
        raise ValueError(
            "probes.yaml and DEVIATIONS.md disagree.\n"
            f"  in the register but not probed: {missing}\n"
            f"  probed but not in the register: {extra}"
        )


def _baseline(
    manifest: dict[str, Any], environment: dict[str, str], publish_dir: Path
) -> Folder:
    folder = Folder(BASELINE_FOLDER, BASELINE_DESCRIPTION, "baseline")
    gate = manifest.get("gate")
    if gate:
        test = js_test(
            "[gate] the service is reachable",
            {"status": 200, "message_matches": str(gate["contains"])},
        )
        leaf = _leaf(gate, "gate", "baseline", environment, publish_dir)
        leaf.script = JS_PREAMBLE + test
        folder.children.append(leaf)
    for entry in manifest.get("baseline") or []:
        folder.children.append(
            _leaf(entry, "baseline", "baseline", environment, publish_dir)
        )
    return folder


def _severities(
    probes: list[dict[str, Any]],
    headings: dict[str, tuple[str, str]],
    environment: dict[str, str],
    publish_dir: Path,
) -> list[Folder]:
    folders = {
        severity: Folder(name, "", severity)
        for severity, name in SEVERITY_FOLDERS.items()
    }
    for probe in sorted(probes, key=lambda item: str(item["id"])):
        probe_id = str(probe["id"])
        title, severity = headings[probe_id]
        if severity not in folders:
            raise ValueError(
                f"{probe_id}: severity {severity!r} has no folder. "
                f"Known severities: {sorted(SEVERITY_FOLDERS)}"
            )
        owner = f"{probe_id} · {severity}"
        child = Folder(f"{probe_id} — {title}", _probe_description(probe), probe_id)
        child.children = _group_leaves(probe, owner, environment, publish_dir)
        folders[severity].children.append(child)
    for folder in folders.values():
        folder.description = (
            f"{len(folder.children)} entries. See docs/api/DEVIATIONS.md."
        )
    return list(folders.values())


def _groups(
    groups: list[dict[str, Any]],
    name: str,
    description: str,
    environment: dict[str, str],
    publish_dir: Path,
) -> Folder:
    folder = Folder(name, description, name)
    for group in groups:
        group_id = str(group["id"])
        text = str(group.get("summary") or group.get("title") or "").strip()
        if group.get("fix"):
            text += f"\n\nSuggested fix: {str(group['fix']).strip()}"
        if group.get("setup") or group.get("teardown"):
            text += f"\n\n{SCAFFOLD_NOTE}"
        child = Folder(f"{group_id} — {group.get('title', '')}", text, group_id)
        child.children = _group_leaves(group, group_id, environment, publish_dir)
        folder.children.append(child)
    return folder


def _invariants(
    manifest: dict[str, Any], environment: dict[str, str], publish_dir: Path
) -> Folder:
    folder = Folder(INVARIANTS_FOLDER, INVARIANTS_DESCRIPTION, "invariants")
    for spec in manifest.get("invariants") or []:
        spec_id = str(spec["id"])
        text = f"{spec.get('title', '')}\n\nCheck kind: {spec.get('kind')}."
        if spec.get("deviation"):
            text += f" Linked deviation: {spec['deviation']}."
        child = Folder(f"{spec_id} — {spec.get('title', '')}", text, spec_id)
        for request in spec.get("requests") or []:
            entry = {
                **request,
                "expect": f"compare with the other requests of {spec_id}",
            }
            child.children.append(
                _leaf(entry, spec_id, spec_id, environment, publish_dir)
            )
        folder.children.append(child)
    return folder


def build_tree(
    manifest: dict[str, Any],
    headings: dict[str, tuple[str, str]],
    *,
    publish_dir: Path = PUBLISH_DIR,
) -> list[Folder]:
    """Lay out the whole collection.

    Args:
        manifest: Parsed ``probes.yaml``.
        headings: Deviation id to ``(title, severity)`` from the register.
        publish_dir: The folder request bodies are read from.

    Returns:
        The top-level folders, in order.

    Raises:
        ValueError: If the manifest and the register disagree on which ids
            exist, or if a probe carries a severity with no folder.
    """
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    probes: list[dict[str, Any]] = list(manifest.get("probes") or [])
    _check_ids(probes, headings)
    tree = [_baseline(manifest, environment, publish_dir)]
    tree += _severities(probes, headings, environment, publish_dir)
    if manifest.get("controls"):
        tree.append(
            _groups(
                manifest["controls"],
                CONTROLS_FOLDER,
                CONTROLS_DESCRIPTION,
                environment,
                publish_dir,
            )
        )
    if manifest.get("observations"):
        tree.append(
            _groups(
                manifest["observations"],
                OBSERVATIONS_FOLDER,
                OBSERVATIONS_DESCRIPTION,
                environment,
                publish_dir,
            )
        )
    if manifest.get("invariants"):
        tree.append(_invariants(manifest, environment, publish_dir))
    return tree
