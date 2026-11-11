"""The model of ``docs/api/workflows.yaml``: five basic workflows, as checks.

``scripts/build_insomnia_workflows.py`` turns the manifest into an Insomnia
collection. Unlike ``probes.yaml``, which documents what is broken, this
manifest walks the journeys a user makes -- list the dataflows, fetch one with
everything it references, fetch its data, update a codelist, update a dataset --
and asserts what a working service returns at each step.

A step's ``checks`` are blocks in the shared predicate vocabulary of
``_probe_manifest.py``, plus three predicates only this manifest needs:

- ``json_some``: some element of an array has the given fields. ``{name}``
  placeholders in the expected values are read from the Insomnia environment
  **when the test runs**, so editing ``flow_id`` in Insomnia retargets the
  tests along with the request;
- ``includes_dsd``: the DSD a dataflow names is in the same response;
- ``csv_some``: SDMX-CSV rows with the given values exist, compared as numbers
  where both sides are numeric.

Each predicate exists twice, as JavaScript for the collection and in Python, so
the offline tests can hold the checks against the captured QA responses.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from _probe_manifest import (
    API_DIR,
    JS_PREDICATES,
    PREDICATES,
    PUBLISH_DIR,
    RUNNER_ONLY,
    Check,
    Response,
    block_problems,
    body_text,
    carries_authorization,
    evaluate,
    expand,
    is_write,
    load_manifest,
    predicates_of,
    request_problems,
    resolve_path,
    sandbox_problems,
)
from _sandbox import PROTECTED_AGENCIES, SANDBOX_RE

WORKFLOWS_PATH: Final[Path] = API_DIR / "workflows.yaml"

#: ``{name}`` placeholders, as in probes.yaml.
PLACEHOLDER_RE: Final[re.Pattern[str]] = re.compile(r"\{(\w+)\}")

#: The keys each level of the manifest may carry.
TOP_KEYS: Final[frozenset[str]] = frozenset(
    {"title", "description", "environment", "workflows"}
)
WORKFLOW_KEYS: Final[frozenset[str]] = frozenset({"id", "title", "summary", "steps"})
STEP_KEYS: Final[frozenset[str]] = frozenset(
    {"name", "path", "query", "method", "body", "auth", "headers", "expect", "checks"}
)

#: The predicates only workflow checks use. Every other predicate name must be
#: in the shared vocabulary, ``_probe_manifest.PREDICATES``.
WORKFLOW_PREDICATES: Final[frozenset[str]] = frozenset(
    {"json_some", "includes_dsd", "csv_some"}
)

#: The DSD reference in a dataflow's ``structure`` URN:
#: ``…DataStructure=WB.DEC:DS_WDI_LABOR(1.0)`` -> agency, id, version.
DSD_URN_RE: Final[re.Pattern[str]] = re.compile(r"=([^:=]+):([^(]+)\(([^)]+)\)$")


def load_workflows(path: Path = WORKFLOWS_PATH) -> dict[str, Any]:
    """Parse the workflow manifest.

    Args:
        path: Location of ``workflows.yaml``.

    Returns:
        The manifest as a plain dict.

    Raises:
        ValueError: If the file does not hold a mapping.
    """
    return load_manifest(path)


def environment_of(manifest: dict[str, Any]) -> dict[str, str]:
    """Return a manifest's environment block, every value a string.

    Args:
        manifest: Parsed ``workflows.yaml``.

    Returns:
        Variable name to committed value.
    """
    return {str(k): str(v) for k, v in (manifest.get("environment") or {}).items()}


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------


def _unknown_keys(
    where: str, entry: dict[str, Any], allowed: frozenset[str]
) -> list[str]:
    return [f"{where}: unknown key {key!r}" for key in entry if key not in allowed]


def _undefined(where: str, text: str, environment: dict[str, str]) -> list[str]:
    return [
        f"{where}: {{{name}}} is not defined in the environment block"
        for name in PLACEHOLDER_RE.findall(text)
        if name not in environment
    ]


def _placeholder_problems(
    where: str, step: dict[str, Any], environment: dict[str, str], root: Path
) -> list[str]:
    """Placeholders may appear in the path and the body only.

    The Insomnia builder sends query pairs verbatim, so a placeholder there
    would reach the service as literal text.
    """
    problems = _undefined(f"{where} (path)", str(step.get("path", "")), environment)
    problems += [
        f"{where}: query {name!r} holds a placeholder; query values are sent "
        "verbatim, so write the value itself"
        for name, value in (step.get("query") or {}).items()
        if PLACEHOLDER_RE.search(str(value))
    ]
    try:
        body = body_text(step, root)
    except ValueError as error:
        return [*problems, f"{where}: {error}"]
    if body is not None:
        problems += _undefined(f"{where} (body)", body, environment)
    return problems


def _auth_rule_problems(where: str, step: dict[str, Any]) -> list[str]:
    """Writes need the token; reads must not send any ``Authorization`` header.

    Any bearer header on a read makes the service answer ``500`` (D-62), so a
    read with ``auth``, or with a literal ``Authorization`` header, would fail
    for a reason unrelated to the workflow.
    """
    if is_write(step) and step.get("auth") != "bearer":
        return [f"{where}: a write needs auth: bearer"]
    if not is_write(step) and carries_authorization(step):
        return [
            f"{where}: a read must not carry auth or an Authorization header "
            "(a bearer read is a 500, D-62)"
        ]
    return []


def _json_some_problems(
    where: str, value: Any, environment: dict[str, str]
) -> list[str]:
    if not isinstance(value, list) or not value:
        return [f"{where}: json_some must be a non-empty list"]
    problems = []
    for item in value:
        match = item.get("match") if isinstance(item, dict) else None
        if not isinstance(match, dict) or not match or not item.get("path"):
            problems.append(f"{where}: json_some entries need a path and a match")
            continue
        for template in match.values():
            problems += _undefined(where, str(template), environment)
    return problems


def _csv_some_problems(
    where: str, value: Any, environment: dict[str, str]
) -> list[str]:
    if not isinstance(value, list) or not value:
        return [f"{where}: csv_some must be a non-empty list"]
    if not all(isinstance(row, dict) and row for row in value):
        return [f"{where}: csv_some entries must be non-empty mappings"]
    return [
        problem
        for row in value
        for template in row.values()
        for problem in _undefined(where, str(template), environment)
    ]


def _workflow_predicate_problems(
    where: str, block: dict[str, Any], environment: dict[str, str]
) -> list[str]:
    problems = []
    if "json_some" in block:
        problems += _json_some_problems(where, block["json_some"], environment)
    if "csv_some" in block:
        problems += _csv_some_problems(where, block["csv_some"], environment)
    if "includes_dsd" in block and block["includes_dsd"] is not True:
        problems.append(f"{where}: includes_dsd takes only the value true")
    return problems


def check_problems(where: str, block: Any, environment: dict[str, str]) -> list[str]:
    """Describe what is wrong with one check block of a workflow step.

    Args:
        where: A label for messages, e.g. ``WF-2 / references=all / check 1``.
        block: The block as parsed.
        environment: The manifest's environment block.

    Returns:
        Human-readable problems; empty when the block is sound.
    """
    if not isinstance(block, dict):
        return [f"{where}: a check must be a mapping"]
    problems = [
        f"{where}: missing {key!r}" for key in ("basis", "rule") if key not in block
    ]
    shared = {k: v for k, v in block.items() if k not in WORKFLOW_PREDICATES}
    problems += block_problems(where, shared)
    problems += [
        f"{where}: {name} needs the probe runner, which never runs workflows"
        for name in predicates_of(shared)
        if name in RUNNER_ONLY
    ]
    if not predicates_of(block):
        problems.append(f"{where}: asserts nothing")
    return problems + _workflow_predicate_problems(where, block, environment)


def step_problems(
    where: str, step: Any, environment: dict[str, str], root: Path = PUBLISH_DIR
) -> list[str]:
    """Describe every rule one workflow step breaks.

    Args:
        where: A label for messages, e.g. ``WF-4 / create the codelist``.
        step: The step as parsed.
        environment: The manifest's environment block.
        root: The folder body files live in.

    Returns:
        Human-readable problems; empty when the step is sound and safe to send.
    """
    if not isinstance(step, dict):
        return [f"{where}: a step must be a mapping"]
    problems = _unknown_keys(where, step, STEP_KEYS)
    problems += [
        f"{where}: missing {key!r}"
        for key in ("name", "path", "expect", "checks")
        if not step.get(key)
    ]
    problems += _placeholder_problems(where, step, environment, root)
    problems += _auth_rule_problems(where, step)
    problems += request_problems(where, step, environment, root)
    for index, block in enumerate(step.get("checks") or []):
        problems += check_problems(f"{where} / check {index}", block, environment)
    return problems


def _workflow_problems(
    workflow: Any, environment: dict[str, str], root: Path
) -> list[str]:
    if not isinstance(workflow, dict):
        return ["workflows: every workflow must be a mapping"]
    where = str(workflow.get("id", "?"))
    problems = _unknown_keys(where, workflow, WORKFLOW_KEYS)
    problems += [
        f"{where}: missing {key!r}"
        for key in ("id", "title", "summary", "steps")
        if not workflow.get(key)
    ]
    names = [str(step.get("name")) for step in workflow.get("steps") or []]
    problems += [
        f"{where}: step name {name!r} is used twice"
        for name in sorted({n for n in names if names.count(n) > 1})
    ]
    for step in workflow.get("steps") or []:
        label = step.get("name") if isinstance(step, dict) else step
        problems += step_problems(f"{where} / {label}", step, environment, root)
    return problems


def workflow_problems(manifest: dict[str, Any], root: Path = PUBLISH_DIR) -> list[str]:
    """Describe every rule the workflow manifest breaks, before anything is built.

    Args:
        manifest: Parsed ``workflows.yaml``.
        root: The folder body files live in.

    Returns:
        Human-readable problems, each naming what it is about; empty when the
        manifest is sound and every write stays in the sandbox.
    """
    problems = _unknown_keys("workflows.yaml", manifest, TOP_KEYS)
    problems += [
        f"workflows.yaml: missing {key!r}"
        for key in ("title", "description", "environment", "workflows")
        if not manifest.get(key)
    ]
    problems += sandbox_problems(manifest)
    environment = environment_of(manifest)
    ids = [
        str(w.get("id")) for w in manifest.get("workflows") or [] if isinstance(w, dict)
    ]
    problems += [
        f"workflows.yaml: workflow id {wid!r} is used twice"
        for wid in sorted({i for i in ids if ids.count(i) > 1})
    ]
    for workflow in manifest.get("workflows") or []:
        problems += _workflow_problems(workflow, environment, root)
    return problems


# ----------------------------------------------------------------------
# Predicates — Python (the offline tests hold them against captured responses)
# ----------------------------------------------------------------------


def _same(want: str, got: Any) -> bool:
    """Equal as numbers when both sides parse as numbers, else as strings."""
    try:
        return float(want) == float(str(got))
    except ValueError:
        return want == str(got)


def _p_json_some(
    expected: Any, response: Response, environment: dict[str, str]
) -> tuple[bool, str]:
    seen = []
    for check in expected:
        found, value = resolve_path(response.json(), str(check["path"]))
        want = {k: expand(str(t), environment) for k, t in check["match"].items()}
        items = value if found and isinstance(value, list) else []
        hit = any(
            isinstance(item, dict)
            and all(str(item.get(k)) == v for k, v in want.items())
            for item in items
        )
        seen.append((hit, f"{check['path']}: {len(items)} item(s), match={hit}"))
    return all(hit for hit, _ in seen), "; ".join(text for _, text in seen)


def _p_includes_dsd(
    expected: Any, response: Response, environment: dict[str, str]
) -> tuple[bool, str]:
    _, urn = resolve_path(response.json(), "data.dataflows[0].structure")
    ref = DSD_URN_RE.search(str(urn or ""))
    _, structures = resolve_path(response.json(), "data.dataStructures")
    hit = ref is not None and any(
        isinstance(s, dict)
        and (s.get("agencyID"), s.get("id"), s.get("version")) == ref.groups()
        for s in structures or []
    )
    return hit == bool(expected), f"dataflow structure={urn}"


def _p_csv_some(
    expected: Any, response: Response, environment: dict[str, str]
) -> tuple[bool, str]:
    rows = response.csv_rows() if response.is_csv else []
    missing = [
        want
        for want in expected
        if not any(
            all(
                _same(expand(str(v), environment), row.get(str(k)))
                for k, v in want.items()
            )
            for row in rows
        )
    ]
    return not missing, f"{len(rows)} row(s); missing {missing}"


#: The workflow predicates in Python. Each also receives the environment, from
#: which ``{name}`` placeholders in its expected values are read.
WORKFLOW_PYTHON: Final[
    dict[str, Callable[[Any, Response, dict[str, str]], tuple[bool, str]]]
] = {
    "json_some": _p_json_some,
    "includes_dsd": _p_includes_dsd,
    "csv_some": _p_csv_some,
}


def evaluate_check(
    block: dict[str, Any], response: Response, environment: dict[str, str]
) -> list[Check]:
    """Evaluate one workflow check block against a response.

    Args:
        block: A check block from a workflow step.
        response: The captured response.
        environment: The values ``{name}`` placeholders resolve to, as the
            Insomnia environment would supply them.

    Returns:
        One :class:`~_probe_manifest.Check` per predicate, in block order.

    Raises:
        ValueError: If the block uses a predicate outside both vocabularies.
    """
    checks = []
    for name, expected in predicates_of(block).items():
        if name in WORKFLOW_PYTHON:
            passed, actual = WORKFLOW_PYTHON[name](expected, response, environment)
            checks.append(Check(name, expected, actual, passed))
        elif name in PREDICATES:
            checks += evaluate({name: expected}, response)
        else:
            raise ValueError(f"unknown predicate {name!r}")
    return checks


# ----------------------------------------------------------------------
# Predicates — JavaScript (Insomnia after-response scripts)
# ----------------------------------------------------------------------

#: Helpers the workflow tests add after ``_probe_manifest.JS_PREAMBLE``.
#: ``envGet`` resolves a variable the way Insomnia renders ``{{ _.name }}``:
#: ``variables`` first (every scope, highest precedence first), then the active
#: environment, then the base environment.
JS_WORKFLOW_PRELUDE: Final[str] = r"""
const envGet = (n) => {
  for (const scope of [api.variables, api.environment, api.baseEnvironment]) {
    try {
      const v = scope ? scope.get(n) : undefined;
      if (v !== undefined && v !== null && v !== '') return String(v);
    } catch (e) { /* try the next scope */ }
  }
  return null;
};
const tpl = (t) => String(t).replace(/\{(\w+)\}/g, (_, n) => {
  const v = envGet(n);
  if (v === null) throw new Error('environment variable ' + n + ' is not set');
  return v;
});
const same = (want, got) => {
  const a = String(want).trim();
  const b = String(got == null ? '' : got).trim();
  const numeric = a !== '' && b !== '' && !Number.isNaN(Number(a))
    && !Number.isNaN(Number(b));
  return numeric ? Number(a) === Number(b) : a === b;
};
const someItem = (path, match) => {
  const items = at(doc(), path);
  return Array.isArray(items) && items.some((item) => item != null
    && Object.entries(match).every(([k, t]) => String(item[k]) === tpl(t)));
};
const dsdIncluded = () => {
  const urn = String(at(doc(), 'data.dataflows[0].structure') || '');
  const ref = /=([^:=]+):([^(]+)\(([^)]+)\)$/.exec(urn);
  return ref !== null && (data().dataStructures || []).some((s) => s != null
    && s.agencyID === ref[1] && s.id === ref[2] && s.version === ref[3]);
};
const csvHas = (want) => csvRows().some((row) => Object.entries(want)
  .every(([k, v]) => same(tpl(v), row[k])));
"""


def _js(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _js_json_some(expected: Any) -> str:
    return " ".join(
        f"api.expect(someItem({_js(c['path'])}, {_js(c['match'])}), "
        f"{_js('no element of ' + str(c['path']) + ' matches')}).to.equal(true);"
        for c in expected
    )


def _js_csv_some(expected: Any) -> str:
    return " ".join(
        f"api.expect(csvHas({_js(row)}), {_js('no CSV row has ' + _js(row))})"
        ".to.equal(true);"
        for row in expected
    )


#: The workflow predicates as JavaScript statements.
JS_WORKFLOW_PREDICATES: Final[dict[str, Callable[[Any], str]]] = {
    "json_some": _js_json_some,
    "includes_dsd": lambda e: f"api.expect(dsdIncluded()).to.equal({_js(bool(e))});",
    "csv_some": _js_csv_some,
}


def js_check(label: str, block: dict[str, Any]) -> str:
    """Emit one ``api.test(...)`` asserting every predicate of a check block.

    Args:
        label: The test name shown in Insomnia.
        block: A check block from a workflow step.

    Returns:
        One JavaScript statement.

    Raises:
        ValueError: If the block uses a predicate outside both vocabularies.
    """
    statements = []
    for name, expected in predicates_of(block).items():
        if name in JS_WORKFLOW_PREDICATES:
            statements.append(JS_WORKFLOW_PREDICATES[name](expected))
        elif name in JS_PREDICATES and name not in RUNNER_ONLY:
            statements.append(JS_PREDICATES[name](expected))
        elif name not in RUNNER_ONLY:
            raise ValueError(f"unknown predicate {name!r}")
    return f"api.test({_js(label)}, () => {{ {' '.join(statements)} }});"


def js_sandbox_guard() -> str:
    """Emit the pre-request script that keeps a write inside the sandbox.

    The same rules as ``_sandbox._check_sandbox``, applied to the value the
    request will actually be rendered with: a set, plain agency id that is not
    protected. Someone can edit ``sandbox`` in Insomnia after import, so the
    build-time guard alone is not enough. The script asks Insomnia to skip the
    request and throws as well, for versions without ``execution.skipRequest``.

    Returns:
        The script text.
    """
    protected = _js(sorted(PROTECTED_AGENCIES))
    pattern = _js(SANDBOX_RE.pattern)
    return f"""\
const api = typeof pm !== 'undefined' ? pm : insomnia;
const PROTECTED = {protected};
const SANDBOX_RE = new RegExp('^(?:' + {pattern} + ')$');
let sandbox = null;
for (const scope of [api.variables, api.environment, api.baseEnvironment]) {{
  try {{
    const v = scope ? scope.get('sandbox') : undefined;
    if (v !== undefined && v !== null && v !== '') {{ sandbox = String(v); break; }}
  }} catch (e) {{ /* try the next scope */ }}
}}
let refusal = null;
if (sandbox === null) {{
  refusal = 'the sandbox variable is not set';
}} else if (!SANDBOX_RE.test(sandbox)) {{
  refusal = 'the sandbox ' + JSON.stringify(sandbox) + ' is not a plain agency id';
}} else if (PROTECTED.includes(sandbox.toUpperCase())) {{
  refusal = 'the sandbox ' + JSON.stringify(sandbox) + ' is a protected agency';
}}
if (refusal !== null) {{
  try {{ api.execution.skipRequest(); }} catch (e) {{ /* the throw below stops it */ }}
  throw new Error('py-xcore: refusing to send this write: ' + refusal
    + '. Workflow writes may only target the sandbox agency.');
}}
"""
