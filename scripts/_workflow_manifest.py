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

from _collection_tree import CREDENTIAL_VARIABLE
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
    {
        "title",
        "description",
        "environment",
        "active_environment",
        "environments",
        "workflows",
    }
)

#: The variables every instance's environment must hold, in the order Insomnia
#: shows them. The builder adds an empty ``token`` after ``base_url``.
INSTANCE_VARIABLES: Final[tuple[str, ...]] = ("base_url", "allow_writes")

#: Everything an instance's environment may hold: ``color`` is shown next to the
#: environment's name in Insomnia, and is not a variable.
INSTANCE_KEYS: Final[frozenset[str]] = frozenset({*INSTANCE_VARIABLES, "color"})

#: Values that differ per instance, so never in the shared base block.
PER_INSTANCE: Final[frozenset[str]] = frozenset(
    {*INSTANCE_VARIABLES, CREDENTIAL_VARIABLE}
)

#: The only values ``allow_writes`` takes; the guard refuses a write unless it
#: is exactly ``yes``.
ALLOW_WRITES: Final[frozenset[str]] = frozenset({"yes", "no"})

#: A ``base_url`` other than ``""``: https, and no trailing slash, because every
#: path starts with one.
BASE_URL_RE: Final[re.Pattern[str]] = re.compile(r"https://\S*[^\s/]")

COLOR_RE: Final[re.Pattern[str]] = re.compile(r"#[0-9a-fA-F]{6}")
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
    """Return a manifest's shared environment block, every value a string.

    This is Insomnia's Base Environment: what every xcore instance shares.

    Args:
        manifest: Parsed ``workflows.yaml``.

    Returns:
        Variable name to committed value.
    """
    return {str(k): str(v) for k, v in (manifest.get("environment") or {}).items()}


def _instances(manifest: dict[str, Any]) -> dict[str, dict[Any, Any]]:
    """The ``environments`` block, keeping only entries shaped as mappings.

    Each entry's keys are as parsed, not yet known to be strings.
    """
    raw = manifest.get("environments")
    if not isinstance(raw, dict):
        return {}
    return {str(name): v for name, v in raw.items() if isinstance(v, dict)}


def environments_of(manifest: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Return each instance's variables, in the order of Insomnia's menu.

    Args:
        manifest: Parsed ``workflows.yaml``.

    Returns:
        Instance name to its variables, every value a string. ``color`` is
        left out: it is not a variable (see :func:`environment_colors`).
    """
    return {
        name: {str(k): str(v) for k, v in values.items() if k != "color"}
        for name, values in _instances(manifest).items()
    }


def environment_colors(manifest: dict[str, Any]) -> dict[str, str]:
    """Return the colour of each instance that sets one.

    Args:
        manifest: Parsed ``workflows.yaml``.

    Returns:
        Instance name to its ``#rrggbb`` colour.
    """
    return {
        name: str(values["color"])
        for name, values in _instances(manifest).items()
        if "color" in values
    }


def build_environment(manifest: dict[str, Any]) -> dict[str, str]:
    """Return the variables the build renders curl commands with.

    The shared block, plus the variables of ``active_environment``: the
    instance Insomnia selects on import.

    Args:
        manifest: Parsed ``workflows.yaml``.

    Returns:
        Variable name to committed value.
    """
    active = environments_of(manifest).get(str(manifest.get("active_environment")))
    return {**environment_of(manifest), **(active or {})}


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
    """Writes need the token; reads must not carry it.

    Any bearer header on a read makes the service answer ``500`` (D-62), so a
    read with ``auth`` would fail for a reason unrelated to the workflow.
    """
    if is_write(step) and step.get("auth") != "bearer":
        return [f"{where}: a write needs auth: bearer"]
    if not is_write(step) and step.get("auth") is not None:
        return [f"{where}: a read must not carry auth (a bearer read is a 500, D-62)"]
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


def _instance_problems(name: str, values: Any) -> list[str]:
    """Describe what is wrong with one instance's environment."""
    where = f"environments / {name}"
    if not isinstance(values, dict):
        return [f"{where}: must be a mapping of variable to value"]
    problems = _unknown_keys(where, values, INSTANCE_KEYS | {CREDENTIAL_VARIABLE})
    if CREDENTIAL_VARIABLE in values:
        problems.append(
            f"{where}: never commit a {CREDENTIAL_VARIABLE}; the build adds it empty"
        )
    problems += [
        f"{where}: missing {key!r}" for key in INSTANCE_VARIABLES if key not in values
    ]
    if "allow_writes" in values and values["allow_writes"] not in ALLOW_WRITES:
        problems.append(
            f'{where}: allow_writes must be "yes" or "no", quoted (YAML reads a '
            f"bare yes as true), not {values['allow_writes']!r}"
        )
    url = values.get("base_url", "")
    if not isinstance(url, str) or (url and not BASE_URL_RE.fullmatch(url)):
        problems.append(
            f'{where}: base_url must be "" or an https:// URL without a trailing '
            f"slash, not {url!r}"
        )
    color = values.get("color", "#000000")
    if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
        problems.append(f"{where}: color must be #rrggbb, not {color!r}")
    return problems


def _environments_problems(manifest: dict[str, Any]) -> list[str]:
    """Describe what is wrong with the per-instance environments.

    A missing ``environments`` or ``active_environment`` is reported by
    :func:`workflow_problems` itself, so it is not repeated here.
    """
    shared = manifest.get("environment")
    shared_keys = set(shared) if isinstance(shared, dict) else set()
    problems = [
        f"environment: {key!r} differs per instance; set it under environments"
        for key in sorted(PER_INSTANCE & shared_keys)
    ]
    environments = manifest.get("environments")
    if not environments:
        return problems
    if not isinstance(environments, dict):
        return [*problems, "workflows.yaml: environments must be a mapping"]
    for name, values in environments.items():
        problems += _instance_problems(str(name), values)
    active = manifest.get("active_environment")
    if active is not None and active not in environments:
        problems.append(
            f"workflows.yaml: active_environment {active!r} names no environment; "
            f"expected one of {[str(name) for name in environments]}"
        )
    elif active is not None and not environments_of(manifest).get(active, {}).get(
        "base_url"
    ):
        problems.append(
            f"environments / {active}: the active environment needs a base_url, "
            "which the curl lines in request descriptions use"
        )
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
        for key in (
            "title",
            "description",
            "environment",
            "active_environment",
            "environments",
            "workflows",
        )
        if not manifest.get(key)
    ]
    problems += sandbox_problems(manifest)
    problems += _environments_problems(manifest)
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


#: ``setting`` resolves a variable as the request will be rendered with it, and
#: is ``null`` when unset or empty.
_JS_GUARD_LOOKUP: Final[str] = """\
const api = typeof pm !== 'undefined' ? pm : insomnia;
const setting = (n) => {
  for (const scope of [api.variables, api.environment, api.baseEnvironment]) {
    try {
      const v = scope ? scope.get(n) : undefined;
      if (v !== undefined && v !== null && v !== '') return String(v);
    } catch (e) { /* try the next scope */ }
  }
  return null;
};
let refusal = null;
"""

#: Every request's rule. An instance whose URL is not known is committed with
#: ``base_url: ""``, which would otherwise send ``/structure/...`` to no host.
_JS_GUARD_BASE_URL: Final[str] = r"""if (setting('base_url') === null) {
  refusal = 'the active environment sets no base_url. Choose DEV, QA or PROD '
    + 'from the environment menu, or paste the instance URL into its environment';
}"""

#: A write's rules, as ``else if`` branches of the base_url rule.
_JS_GUARD_WRITE: Final[str] = r""" else if (setting('allow_writes') !== 'yes') {
  refusal = 'writes are off in the active environment (allow_writes is '
    + JSON.stringify(setting('allow_writes')) + ', not "yes")';
} else if (setting('sandbox') === null) {
  refusal = 'the sandbox variable is not set';
} else if (!SANDBOX_RE.test(setting('sandbox'))) {
  refusal = 'the sandbox ' + JSON.stringify(setting('sandbox'))
    + ' is not a plain agency id';
} else if (PROTECTED.includes(setting('sandbox').toUpperCase())) {
  refusal = 'the sandbox ' + JSON.stringify(setting('sandbox'))
    + ' is a protected agency';
}
"""

_JS_GUARD_TAIL: Final[str] = r"""if (refusal !== null) {
  try { api.execution.skipRequest(); } catch (e) { /* the throw below stops it */ }
  throw new Error('py-xcore: refusing to send this request: ' + refusal + '.');
}
"""


def js_request_guard(*, write: bool) -> str:
    """Emit the pre-request script that refuses a request it must not send.

    Every request needs a ``base_url`` in the active environment. A write also
    needs ``allow_writes`` to be exactly ``yes``, so an instance committed with
    ``no`` (PROD) refuses every write, and a sandbox that passes the rules of
    ``_sandbox._check_sandbox``: set, a plain agency id, not protected. Each
    rule is applied to the value the request will be rendered with, because
    any variable can be edited in Insomnia after import; the build-time checks
    alone are not enough. The script asks Insomnia to skip the request and
    throws as well, for versions without ``execution.skipRequest``.

    Args:
        write: Whether the request is a write, which adds the write rules.

    Returns:
        The script text.
    """
    if not write:
        return _JS_GUARD_LOOKUP + _JS_GUARD_BASE_URL + "\n" + _JS_GUARD_TAIL
    constants = (
        f"const PROTECTED = {_js(sorted(PROTECTED_AGENCIES))};\n"
        f"const SANDBOX_RE = new RegExp('^(?:' + {_js(SANDBOX_RE.pattern)} + ')$');\n"
    )
    return (
        constants + _JS_GUARD_LOOKUP + _JS_GUARD_BASE_URL + _JS_GUARD_WRITE
    ) + _JS_GUARD_TAIL
