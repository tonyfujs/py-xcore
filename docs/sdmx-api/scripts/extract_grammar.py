#!/usr/bin/env python3
"""Derive the SDMX REST grammar from the normative OpenAPI definition.

This is a repo-side developer tool, not part of the shipped skill runtime. It
reads ``api/sdmx-rest.yaml`` -- the normative SDMX REST API definition -- and
emits ``assets/grammar.json``, which ``validate_query.py`` consumes with nothing
but the standard library.

Why generate rather than hand-write: the OpenAPI file already carries the exact
vocabularies and regexes that the prose documentation only describes in words
(35 structure types, 15 item-scheme types, the semantic-version patterns). Copying
those by hand guarantees drift. Regenerating is one command.

Usage:
    python3 scripts/extract_grammar.py            # (re)generate assets/grammar.json
    python3 scripts/extract_grammar.py --check    # verify committed file is current
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - developer-tool dependency
    sys.exit("PyYAML is required to regenerate the grammar: pip install pyyaml")

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SKILL_DIR.parent.parent
SPEC_PATH = REPO_ROOT / "api" / "sdmx-rest.yaml"
OUT_PATH = SKILL_DIR / "assets" / "grammar.json"

TEMPLATE_VAR = re.compile(r"\{([^}]+)\}")


def resolve(spec: dict, node: dict) -> dict:
    """Follow a local $ref one level; OpenAPI here never nests them deeper."""
    if "$ref" not in node:
        return node
    target = spec
    for part in node["$ref"].lstrip("#/").split("/"):
        target = target[part]
    return target


def describe_schema(param: dict) -> dict:
    """Flatten a parameter's schema into the shape the linter needs.

    Array-typed path parameters are comma-separated multi-value slots in SDMX
    (e.g. ``CL_FREQ,CL_CONF_STATUS``), so the caller splits on "," and checks
    each item against ``pattern``/``enum``.
    """
    schema = param.get("schema", {})
    multi = schema.get("type") == "array"
    leaf = schema.get("items", {}) if multi else schema
    out = {
        "multi": multi,
        "type": leaf.get("type", "string"),
    }
    # A missing pattern is legitimate -- itemID, for one, constrains nothing.
    if "enum" in leaf:
        out["enum"] = list(leaf["enum"])
    if "pattern" in leaf:
        out["pattern"] = leaf["pattern"]
    if "default" in schema:
        out["default"] = schema["default"]
    return out


def extract(spec: dict) -> dict:
    paths = {}
    for template, item in spec["paths"].items():
        op = item["get"]
        params = [resolve(spec, p) for p in op.get("parameters", [])]
        # Keep the $ref key alongside, so the emitted grammar records which of the
        # two distinct version grammars (singular "version" vs comma-aware
        # "versions") a given path binds. They are not interchangeable.
        keys = [p["$ref"].split("/")[-1] if "$ref" in p else None
                for p in op.get("parameters", [])]

        path_params = [(k, p) for k, p in zip(keys, params) if p.get("in") == "path"]
        query_params = [(k, p) for k, p in zip(keys, params) if p.get("in") == "query"]

        tvars = TEMPLATE_VAR.findall(template)
        if len(tvars) != len(path_params):
            raise SystemExit(
                f"Cannot bind path parameters for {template}: "
                f"{len(tvars)} template variables vs {len(path_params)} path params."
            )

        # Bind POSITIONALLY, not by name. The spec's parameter `name` fields do not
        # always match the template variable: /registration/id/{registrationID} and
        # /registration/provider/{agencyID}/{providerID} both reuse the parameter
        # named "resourceID". Order is the only reliable correspondence, and it has
        # been verified to hold for every path in this definition.
        slots = []
        for tvar, (key, param) in zip(tvars, path_params):
            slot = {"name": tvar, "param": key or param.get("name")}
            slot.update(describe_schema(param))
            slots.append(slot)

        query = {}
        for key, param in query_params:
            name = param.get("name")
            entry = {"param": key or name}
            entry.update(describe_schema(param))
            query[name] = entry

        literal = [s for s in template.split("/") if s and not s.startswith("{")]
        responses = resolve(spec, op.get("responses", {}).get("200", {}))
        paths[template] = {
            "resource": literal[0],
            "literal_prefix": literal,
            "slots": slots,
            "query": query,
            "media_types": sorted(responses.get("content", {}).keys()),
        }
    return paths


def git_commit() -> str:
    """Last commit that touched the OpenAPI definition -- not HEAD.

    Recording HEAD would make this file's provenance change on every unrelated
    commit, and --check compares the rendered output, so it would report the
    grammar as stale while the source sha256 was demonstrably unchanged. Pinning
    to the source's own history keeps the record meaningful and stable.
    """
    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "log", "-1", "--format=%H", "--",
             str(SPEC_PATH.relative_to(REPO_ROOT))],
            stderr=subprocess.DEVNULL, text=True,
        ).strip() or "unknown"
    except Exception:
        return "unknown"


def build() -> dict:
    raw = SPEC_PATH.read_bytes()
    spec = yaml.safe_load(raw)
    return {
        "generated_from": {
            "path": str(SPEC_PATH.relative_to(REPO_ROOT)),
            "openapi_version": spec["info"]["version"],
            "title": spec["info"]["title"],
            "commit": git_commit(),
            "sha256": hashlib.sha256(raw).hexdigest(),
        },
        "note": "GENERATED FILE -- do not hand-edit. Regenerate with scripts/extract_grammar.py",
        "paths": extract(spec),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit non-zero if the committed grammar is stale")
    args = ap.parse_args()

    fresh = build()
    rendered = json.dumps(fresh, indent=2, sort_keys=True) + "\n"

    if args.check:
        if not OUT_PATH.exists():
            print(f"MISSING {OUT_PATH.relative_to(REPO_ROOT)}", file=sys.stderr)
            return 1
        current = OUT_PATH.read_text()
        if current != rendered:
            old = json.loads(current).get("generated_from", {})
            new = fresh["generated_from"]
            print("STALE: assets/grammar.json does not match api/sdmx-rest.yaml", file=sys.stderr)
            print(f"  committed sha256: {old.get('sha256')}", file=sys.stderr)
            print(f"  current   sha256: {new['sha256']}", file=sys.stderr)
            print("  Regenerate: python3 scripts/extract_grammar.py", file=sys.stderr)
            return 1
        print(f"grammar.json is current (OpenAPI {fresh['generated_from']['openapi_version']}, "
              f"sha256 {fresh['generated_from']['sha256'][:12]})")
        return 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(rendered)
    print(f"Wrote {OUT_PATH.relative_to(REPO_ROOT)} from OpenAPI "
          f"{fresh['generated_from']['openapi_version']} "
          f"({len(fresh['paths'])} paths, sha256 {fresh['generated_from']['sha256'][:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
