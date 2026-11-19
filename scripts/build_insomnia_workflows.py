"""Generate the Insomnia collection for five basic xcore workflows.

``make insomnia`` runs this after ``build_insomnia.py``. It reads
``docs/api/workflows.yaml`` and writes an Insomnia v5 YAML collection -- the
format Insomnia 13 itself exports -- with one folder per workflow: list the
dataflows, fetch one with its parents and descendants, fetch its data, update a
codelist, update a dataset.

The collection has one Insomnia sub-environment per xcore instance (DEV, QA,
PROD), each with its own ``base_url`` and ``token``, so the same request goes to
whichever instance is selected. What the instances share is in the Base
Environment.

Every step carries an after-response test per check. The manifest is validated
before anything is built -- every write goes through the same sandbox guard the
probe runner uses -- and the build fails on any problem. The collection itself
carries no runtime guard: a request edited by hand in Insomnia is sent as
edited, to whichever instance is selected.

The output is deterministic (``scripts/_insomnia_v5.py`` serialises it)
because ``tests/test_insomnia_workflows.py`` asserts that the committed file
matches a fresh build.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Final

from _collection_tree import CREDENTIAL_VARIABLE, Folder, Leaf
from _insomnia_export import SubEnvironment
from _insomnia_v5 import export_v5, render_v5
from _probe_manifest import (
    API_DIR,
    JS_PREAMBLE,
    PUBLISH_DIR,
    REPO_ROOT,
    body_text,
    curl_argv,
    curl_display,
)
from _workflow_manifest import (
    JS_WORKFLOW_PRELUDE,
    build_environment,
    environment_colors,
    environment_of,
    environments_of,
    js_check,
    load_workflows,
    workflow_problems,
)

__all__ = ["build_collection", "render", "sub_environments"]

OUTPUT_PATH: Final[Path] = API_DIR / "insomnia" / "py-xcore-workflows.insomnia_v5.yaml"

#: Seeds the workspace and environment ids. Different from the deviation
#: collection's, so importing one never replaces the other in Insomnia.
WORKSPACE_KEY: Final[str] = "py-xcore-workflows"

#: Prefixes every folder and request scope, for the same reason.
SCOPE_PREFIX: Final[str] = "workflows"

#: Serialises a collection exactly as it is written to disk.
render = render_v5


def _step_description(
    step: dict[str, Any], environment: dict[str, str], instance: str
) -> str:
    """What a step expects, what its tests assert, and its curl command.

    The curl command is rendered for ``instance``, the environment Insomnia
    selects on import; Insomnia's Copy as cURL renders the selected one.
    """
    checks = "\n".join(
        f"- [{block['basis']}] {block['rule']}" for block in step["checks"]
    )
    curl = curl_display(curl_argv(step, environment))
    return (
        f"Expected: {step['expect']}\n\nTests:\n{checks}\n\ncurl ({instance}): {curl}"
    )


def _step_leaf(
    workflow_id: str,
    position: int,
    step: dict[str, Any],
    manifest: dict[str, Any],
    publish_dir: Path,
) -> Leaf:
    tests = "\n".join(
        js_check(f"[{workflow_id} · {block['basis']}] {block['rule']}", block)
        for block in step["checks"]
    )
    description = _step_description(
        step, build_environment(manifest), str(manifest["active_environment"])
    )
    return Leaf(
        name=f"{position}. {step['name']}",
        description=description,
        request=step,
        script=JS_PREAMBLE + JS_WORKFLOW_PRELUDE + tests,
        scope=f"{SCOPE_PREFIX}/{workflow_id}",
        body=body_text(step, publish_dir),
    )


def sub_environments(manifest: dict[str, Any]) -> list[SubEnvironment]:
    """One Insomnia sub-environment per xcore instance, in menu order.

    Each holds the instance's variables with an empty ``token`` after
    ``base_url``: committed empty, so each user pastes their own, and per
    instance, so switching instance never sends one instance's token to
    another.

    Args:
        manifest: Parsed ``workflows.yaml``, already validated.

    Returns:
        The sub-environments, in the order of the manifest.
    """
    colors = environment_colors(manifest)
    return [
        SubEnvironment(
            name,
            {
                "base_url": variables["base_url"],
                CREDENTIAL_VARIABLE: "",
                **{k: v for k, v in variables.items() if k != "base_url"},
            },
            colors.get(name),
        )
        for name, variables in environments_of(manifest).items()
    ]


def build_tree(
    manifest: dict[str, Any], *, publish_dir: Path = PUBLISH_DIR
) -> list[Folder]:
    """Lay out one folder per workflow, its steps in order.

    Args:
        manifest: Parsed ``workflows.yaml``, already validated.
        publish_dir: The folder request bodies are read from.

    Returns:
        The top-level folders, in manifest order.
    """
    tree = []
    for workflow in manifest["workflows"]:
        workflow_id = str(workflow["id"])
        folder = Folder(
            f"{workflow_id} — {workflow['title']}",
            str(workflow["summary"]).strip(),
            f"{SCOPE_PREFIX}/{workflow_id}",
        )
        folder.children = [
            _step_leaf(workflow_id, position, step, manifest, publish_dir)
            for position, step in enumerate(workflow["steps"])
        ]
        tree.append(folder)
    return tree


def build_collection(
    manifest: dict[str, Any], *, publish_dir: Path = PUBLISH_DIR
) -> dict[str, Any]:
    """Validate the manifest and build the whole Insomnia v5 collection.

    Args:
        manifest: Parsed ``workflows.yaml``.
        publish_dir: The folder request bodies are read from.

    Returns:
        The collection document, ready to serialise with :func:`render`.

    Raises:
        ValueError: If the manifest breaks any rule of
            :func:`~_workflow_manifest.workflow_problems`, a write leaving the
            sandbox included.
    """
    problems = workflow_problems(manifest, publish_dir)
    if problems:
        raise ValueError(
            "docs/api/workflows.yaml breaks these rules:\n  " + "\n  ".join(problems)
        )
    return export_v5(
        build_tree(manifest, publish_dir=publish_dir),
        environment_of(manifest),
        workspace_key=WORKSPACE_KEY,
        environment_key=WORKSPACE_KEY,
        name=str(manifest["title"]),
        description=str(manifest["description"]).strip() + "\n",
        sub_environments=sub_environments(manifest),
        active_environment=str(manifest["active_environment"]),
    )


def main() -> int:
    """Entry point for ``make insomnia``.

    Returns:
        A process exit status.
    """
    try:
        collection = build_collection(load_workflows())
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(render(collection), encoding="utf-8", newline="\n")

    folders = len(collection["collection"])
    requests = sum(len(folder["children"]) for folder in collection["collection"])
    print(
        f"Wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}: "
        f"{folders} workflows, {requests} requests"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
