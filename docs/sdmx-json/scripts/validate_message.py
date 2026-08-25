#!/usr/bin/env python3
"""Validate an SDMX-JSON 2.x message (data, structure, or metadata).

Two tiers:

  Tier 1 (standard library, always runs): structural and semantic checks the
  JSON Schema cannot express - index ranges, key arity, observation-array
  layout, dimensionGroupAttributes key width, action values. Action- and
  detail-aware: Delete dataSets may carry empty arrays; arrays shorter than
  the measure count degrade to a warning (a `detail=` response), not an error.

  Tier 2 (requires jsonschema >= 4.18): full validation against the bundled
  normative SDMX-TWG schemas (JSON Schema draft 2019-09; all $refs internal).
  Gated on Draft201909Validator being available - jsonschema 3.x imports fine
  but silently ignores `unevaluatedProperties`, producing false passes.
  Format assertion is always enabled: the schemas discriminate oneOf branches
  by format (e.g. meta.prepared is oneOf date / date-time), so without format
  checking every valid message fails oneOf. The date-time checker needs the
  rfc3339-validator package, hence the [format] extra.
  Run without installing anything:
      uv run --with 'jsonschema[format]>=4.18' scripts/validate_message.py MSG.json

Exit codes: 0 = valid (warnings allowed), 1 = errors found, 2 = usage/load error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flatten_data_message import (  # noqa: E402
    IMPLICIT_OBS_VALUE,
    presented_dims,
    structure_components,
)

KEY_RE = re.compile(r"^[0-9]+(:[0-9]+)*$")
DGA_KEY_RE = re.compile(r"^((\d*|~)?(:(\d*|~))*)$")
ACTIONS = {"Merge", "Replace", "Delete", "Append", "Information"}
DEPRECATED_ACTIONS = {"Append", "Information"}

# The 37 artefact arrays a structure message's data object may carry, taken
# from the normative schema's data.properties (the field guide's prose list
# is buggy: it duplicates dataProviderScheme and omits two of these).
STRUCTURE_ARTEFACTS = {
    "agencySchemes", "availabilityConstraints", "categorisations",
    "categorySchemeMaps", "categorySchemes", "codelists", "conceptSchemeMaps",
    "conceptSchemes", "customTypeSchemes", "dataConstraints",
    "dataConsumerSchemes", "dataProviderSchemes", "dataStructures",
    "dataflows", "geoGridCodelists", "geographicCodelists", "hierarchies",
    "hierarchyAssociations", "metadataConstraints", "metadataProviderSchemes",
    "metadataProvisionAgreements", "metadataStructures", "metadataflows",
    "namePersonalisationSchemes", "organisationSchemeMaps",
    "organisationUnitSchemes", "processes", "provisionAgreements",
    "reportingTaxonomies", "reportingTaxonomyMaps", "representationMaps",
    "rulesetSchemes", "structureMaps", "transformationSchemes",
    "userDefinedOperatorSchemes", "valueLists", "vtlMappingSchemes",
}


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)

    def dump(self):
        for msg in self.errors:
            print(f"ERROR: {msg}")
        for msg in self.warnings:
            print(f"WARNING: {msg}")


# ---------------------------------------------------------------- detection

def detect_type(msg: dict) -> str:
    """Return data | structure | metadata | data-1.0 | unknown."""
    data = msg.get("data") or {}
    if isinstance(data.get("structures"), list) or isinstance(data.get("dataSets"), list):
        return "data"
    if isinstance(data.get("metadataSets"), list):
        return "metadata"
    if any(k in STRUCTURE_ARTEFACTS for k in data):
        return "structure"
    if "header" in msg or isinstance(msg.get("structure"), dict) \
            or isinstance(data.get("structure"), dict):
        return "data-1.0"
    if "errors" in msg and "data" not in msg:
        return "data"  # an error-only response validates against any schema
    return "unknown"


# ------------------------------------------------------------- tier 1: data

def index_ok(raw, n):
    return isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw < n


def check_positional(rep, comps, arr, n_anns, where, allow_short=False,
                     n_lead=0, lead_comps=None):
    """Check one positional array: [lead values (measures)] + [attribute
    values] + [annotation-index tail]."""
    lead_comps = lead_comps or []
    lead, rest = arr[:n_lead], arr[n_lead:]
    if len(lead) < n_lead and not allow_short:
        rep.warn(f"{where}: {len(arr)} value(s) for {n_lead} measure(s) - a "
                 "detail= response, a Delete dataSet, or missing values")
    for pos, comp in enumerate(lead_comps[:len(lead)]):
        raw = lead[pos]
        values = comp.get("values")
        if values is not None and index_ok(raw, len(values) + 10 ** 9):
            if not index_ok(raw, len(values)):
                rep.error(f"{where}: measure '{comp.get('id')}' index {raw} out of "
                          f"range ({len(values)} values)")
    n_attr = len(comps)
    attrs, tail = rest[:n_attr], rest[n_attr:]
    for pos, comp in enumerate(comps[:len(attrs)]):
        raw = attrs[pos]
        values = comp.get("values")
        if raw is not None and values is not None \
                and isinstance(raw, int) and not isinstance(raw, bool) \
                and not index_ok(raw, len(values)):
            rep.error(f"{where}: attribute '{comp.get('id')}' index {raw} out of "
                      f"range ({len(values)} values)")
    for extra in tail:
        if not index_ok(extra, n_anns):
            rep.error(f"{where}: entry {extra!r} beyond the declared components is "
                      f"not a valid annotation index (structure has {n_anns})")
    if tail and len(attrs) < n_attr:
        rep.error(f"{where}: annotation indexes present but only {len(attrs)} of "
                  f"{n_attr} attribute positions filled (the spec requires all "
                  "attributes once annotations are present)")


def check_key(rep, key, comps, alt_comps, where):
    """Validate a series/observation key; returns the component list it maps to."""
    if not KEY_RE.match(key):
        rep.error(f"{where}: key '{key}' does not match ^[0-9]+(:[0-9]+)*$ "
                  "(series/observation keys allow no empty or '~' slots - "
                  "wildcarding is done by omission)")
        return None
    slots = key.split(":")
    for comps_try in (comps, alt_comps):
        if comps_try is not None and len(slots) == len(comps_try):
            for slot, comp in zip(slots, comps_try):
                values = comp.get("values") or []
                if not index_ok(int(slot), len(values)):
                    rep.error(f"{where}: key '{key}' slot for dimension "
                              f"'{comp.get('id')}' = {slot}, out of range "
                              f"({len(values)} values)")
            return comps_try
    rep.error(f"{where}: key '{key}' has {len(slots)} slot(s) but the level "
              f"declares {len(comps)} dimension(s)")
    return None


def validate_data(msg: dict, rep: Report) -> None:
    data = msg.get("data") or {}
    structures = data.get("structures") or []
    datasets = data.get("dataSets") or []
    if datasets and not structures:
        rep.error("dataSets present but data.structures is missing or empty")
        return
    for si, struct in enumerate(structures):
        dims, _measures, _attrs = structure_components(struct)
        seen_kp = {}
        for comp in presented_dims(dims):
            kp = comp.get("keyPosition")
            if kp in seen_kp:
                rep.error(f"structure {si}: keyPosition {kp} used by both "
                          f"'{seen_kp[kp]}' and '{comp.get('id')}'")
            seen_kp[kp] = comp.get("id")
        for lvl in ("dataSet", "series", "observation"):
            for comp in dims[lvl]:
                if "values" not in comp:
                    rep.warn(f"structure {si}: dimension '{comp.get('id')}' has no "
                             "values array (legal only when used solely for "
                             "dimensionGroup-level attributes)")
        for comp in dims["dataSet"]:
            if len(comp.get("values") or []) != 1:
                rep.error(f"structure {si}: dataSet-level dimension "
                          f"'{comp.get('id')}' must carry exactly one value")

    for di, ds in enumerate(datasets):
        where = f"dataSet {di}"
        sidx = ds.get("structure", 0)
        if not (isinstance(sidx, int) and 0 <= sidx < len(structures)):
            rep.error(f"{where}: structure index {sidx!r} out of range "
                      f"({len(structures)} structures)")
            continue
        struct = structures[sidx]
        dims, measures, attrs = structure_components(struct)
        n_anns = len(struct.get("annotations") or [])
        action = ds.get("action", "Merge")
        if action not in ACTIONS:
            rep.error(f"{where}: unknown action '{action}'")
        elif action in DEPRECATED_ACTIONS:
            rep.warn(f"{where}: action '{action}' is deprecated (treated as Merge)")
        is_delete = action == "Delete"

        if "series" in ds and "observations" in ds:
            rep.error(f"{where}: carries both 'series' and 'observations' - the "
                      "spec forbids mixing grouped and flat views in one dataSet")

        if "measures" in struct and not (struct.get("measures") or {}).get("observation") \
                and measures:
            pass  # structure_components already applied the absent-vs-empty rule
        n_meas = len(measures)
        if measures == [IMPLICIT_OBS_VALUE]:
            rep.warn(f"{where}: structure {sidx} has no 'measures' object - "
                     "decoding assumes one implicit OBS_VALUE (2.x "
                     "backward-compatibility rule)")

        for pos, raw in enumerate(ds.get("attributes") or []):
            comps = attrs["dataSet"]
            if pos >= len(comps):
                rep.error(f"{where}: dataSet attribute position {pos} has no "
                          f"declared component ({len(comps)} declared)")
                continue
            comp = comps[pos]
            values = comp.get("values")
            if values is not None and isinstance(raw, int) \
                    and not isinstance(raw, bool):
                if raw != 0:
                    rep.error(f"{where}: dataSet-level attribute "
                              f"'{comp.get('id')}' index {raw} - dataSet-level "
                              "components can only carry one value (index 0)")
                if len(values) != 1:
                    rep.warn(f"{where}: dataSet-level attribute "
                             f"'{comp.get('id')}' declares {len(values)} values; "
                             "the spec allows exactly one at this level")

        pres = presented_dims(dims)
        for key, arr in (ds.get("dimensionGroupAttributes") or {}).items():
            dwhere = f"{where} dimensionGroupAttributes '{key}'"
            if not DGA_KEY_RE.match(key):
                rep.error(f"{dwhere}: malformed key")
                continue
            slots = key.split(":")
            if len(slots) != len(pres):
                rep.error(f"{dwhere}: {len(slots)} slot(s) for {len(pres)} presented "
                          "dimension(s) (slot order is dimensions.dataSet ++ "
                          "series ++ observation)")
                continue
            for slot, comp in zip(slots, pres):
                if slot in ("", "~"):
                    continue
                values = comp.get("values") or []
                if not index_ok(int(slot), len(values)):
                    rep.error(f"{dwhere}: slot for dimension '{comp.get('id')}' = "
                              f"{slot}, out of range ({len(values)} values)")
            check_positional(rep, attrs["dimensionGroup"], arr, n_anns, dwhere,
                             allow_short=True)

        for idx in ds.get("annotations") or []:
            if not index_ok(idx, n_anns):
                rep.error(f"{where}: annotation index {idx!r} out of range "
                          f"({n_anns} annotations)")

        def check_obs_map(observations, owner):
            for okey, arr in (observations or {}).items():
                owhere = f"{owner} obs '{okey}'"
                check_key(rep, okey, dims["observation"],
                          dims["series"] + dims["observation"], owhere)
                if is_delete and not arr:
                    continue  # Delete may name a key with an empty array
                check_positional(rep, attrs["observation"], arr, n_anns, owhere,
                                 allow_short=is_delete, n_lead=n_meas,
                                 lead_comps=measures)

        for skey, sv in (ds.get("series") or {}).items():
            swhere = f"{where} series '{skey}'"
            check_key(rep, skey, dims["series"], None, swhere)
            check_positional(rep, attrs["series"], sv.get("attributes") or [],
                             n_anns, f"{swhere} attributes", allow_short=True)
            for idx in sv.get("annotations") or []:
                if not index_ok(idx, n_anns):
                    rep.error(f"{swhere}: annotation index {idx!r} out of range")
            check_obs_map(sv.get("observations"), swhere)
        check_obs_map(ds.get("observations"), where)


# --------------------------------------------- tier 1: structure & metadata

def validate_structure(msg: dict, rep: Report) -> None:
    data = msg.get("data") or {}
    for key, artefacts in data.items():
        if key.startswith("x-"):
            continue
        if key not in STRUCTURE_ARTEFACTS:
            rep.warn(f"data.{key} is not one of the 37 artefact arrays defined by "
                     "the normative schema")
            continue
        if not isinstance(artefacts, list):
            rep.error(f"data.{key} must be an array")
            continue
        for i, art in enumerate(artefacts):
            if not isinstance(art, dict) or "id" not in art:
                rep.error(f"data.{key}[{i}]: missing required 'id'")
            for field in ("agencyID", "version"):
                if isinstance(art, dict) and field not in art:
                    rep.warn(f"data.{key}[{i}] ('{art.get('id', '?')}'): no "
                             f"{field} (recommended for maintainable artefacts)")


def validate_metadata(msg: dict, rep: Report) -> None:
    for i, mset in enumerate((msg.get("data") or {}).get("metadataSets") or []):
        where = f"metadataSets[{i}]"
        for field in ("id", "targets", "attributes"):
            if not mset.get(field):
                rep.error(f"{where}: missing or empty required '{field}'")
        flow, mpa = mset.get("metadataflow"), mset.get("metadataProvisionAgreement")
        if bool(flow) == bool(mpa):
            rep.error(f"{where}: exactly one of metadataflow or "
                      "metadataProvisionAgreement is required "
                      f"(got {'both' if flow else 'neither'})")
        for t in mset.get("targets") or []:
            if not (isinstance(t, str) and t.startswith("urn:sdmx:")):
                rep.error(f"{where}: target {t!r} is not an SDMX URN")


# ------------------------------------------------------------------- tier 2

def tier2(msg: dict, mtype: str, schema_path: Path | None, rep: Report) -> bool:
    """Returns True if tier 2 actually ran."""
    try:
        import jsonschema
    except ImportError:
        jsonschema = None
    if jsonschema is None or not hasattr(jsonschema, "Draft201909Validator"):
        reason = ("jsonschema is not installed" if jsonschema is None else
                  f"jsonschema {jsonschema.__version__} lacks draft 2019-09 "
                  "support (unevaluatedProperties would be silently ignored)")
        rep.warn(f"tier 2 (JSON Schema) skipped: {reason}. Run: uv run --with "
                 "'jsonschema[format]>=4.18' scripts/validate_message.py ...")
        return False
    if schema_path is None:
        name = {"data": "sdmx-json-data-schema.json",
                "structure": "sdmx-json-structure-schema.json",
                "metadata": "sdmx-json-metadata-schema.json"}[mtype]
        schema_path = Path(__file__).resolve().parent.parent / "assets" / "schemas" / name
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    # Formats discriminate oneOf branches in these schemas: always assert them.
    checker = jsonschema.FormatChecker()
    if "date-time" not in checker.checkers:
        rep.warn("the 'date-time' format checker is inactive (install "
                 "rfc3339-validator, e.g. via jsonschema[format]) - oneOf "
                 "date/date-time fields may report false violations")
    validator = jsonschema.Draft201909Validator(schema, format_checker=checker)
    n = 0
    for err in validator.iter_errors(msg):
        n += 1
        if n <= 20:
            path = "/".join(str(p) for p in err.absolute_path) or "(root)"
            rep.error(f"schema: {path}: {err.message[:200]}")
    if n > 20:
        rep.error(f"schema: ... and {n - 20} more schema violations")
    return True


# ---------------------------------------------------------------------- CLI

def validate_file(path: str, forced_type: str | None, schema_path: str | None,
                  strict: bool) -> tuple[Report, str]:
    """strict=True makes a skipped tier 2 an error instead of a warning."""
    rep = Report()
    try:
        msg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        rep.error(f"cannot load {path}: {exc}")
        return rep, "unknown"
    mtype = forced_type or detect_type(msg)
    if mtype == "data-1.0":
        rep.error("this is an SDMX-JSON 1.0 (SDMX 2.1) message - the bundled "
                  "2.1.0 schemas and checks do not apply. See "
                  "references/common-elements.md, 'Recognising SDMX-JSON 1.0'.")
        return rep, mtype
    if mtype == "unknown":
        rep.error("cannot detect message type (no dataSets/structures, artefact "
                  "arrays, or metadataSets) - pass --type explicitly")
        return rep, mtype
    if "meta" not in msg:
        rep.error("required 'meta' object is missing")
    {"data": validate_data, "structure": validate_structure,
     "metadata": validate_metadata}[mtype](msg, rep)
    ran = tier2(msg, mtype, Path(schema_path) if schema_path else None, rep)
    if strict and not ran:
        rep.error("tier 2 did not run and --strict was given")
    return rep, mtype


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description="Validate SDMX-JSON 2.x messages (tier 1: stdlib semantics; "
                    "tier 2: normative JSON Schema when jsonschema>=4.18 is available).")
    p.add_argument("messages", nargs="*", help="message file(s) to validate")
    p.add_argument("--type", choices=("data", "structure", "metadata"),
                   help="force the message type instead of auto-detecting")
    p.add_argument("--schema", help="path to an alternative JSON Schema")
    p.add_argument("--strict", action="store_true",
                   help="treat a skipped tier 2 (jsonschema unavailable) as an error")
    p.add_argument("--self-test", action="store_true",
                   help="validate the bundled fixtures with expected outcomes")
    opts = p.parse_args(argv)
    if opts.self_test:
        return self_test()
    if not opts.messages:
        p.error("at least one message file is required (or --self-test)")
    worst = 0
    for path in opts.messages:
        rep, mtype = validate_file(path, opts.type, opts.schema, opts.strict)
        status = "INVALID" if rep.errors else "valid"
        print(f"== {path} [{mtype}] {status} "
              f"({len(rep.errors)} error(s), {len(rep.warnings)} warning(s))")
        rep.dump()
        worst = max(worst, 1 if rep.errors else 0)
    return worst


def self_test() -> int:
    samples = Path(__file__).resolve().parent.parent / "assets" / "samples"
    # (file, expect_errors) - the upstream exr-action-delete sample carries a
    # real inconsistency (observation attribute order flipped vs its arrays),
    # which tier 1 is SUPPOSED to catch.
    cases = [
        ("exr-time-series.json", False),
        ("exr-flat.json", False),
        ("agri.json", False),
        ("constructed-sample-full.json", False),
        ("exr-action-delete.json", True),
        ("invalid-example.json", True),
    ]
    failures = []
    for name, expect_errors in cases:
        rep, mtype = validate_file(str(samples / name), None, None, False)
        ok = bool(rep.errors) == expect_errors
        print(f"[{'ok' if ok else 'FAIL'}] {name} [{mtype}]: "
              f"{len(rep.errors)} error(s) (expected {'>0' if expect_errors else '0'})")
        if not ok:
            rep.dump()
            failures.append(name)
    print(f"\n{'PASS' if not failures else 'FAIL'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
