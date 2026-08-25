#!/usr/bin/env python3
"""Flatten an SDMX-JSON 2.x data message into tidy rows (CSV or JSONL).

Standard library only. One output row per observation, columns:

    DATASET, ACTION, [VALID_FROM, VALID_TO,] <dimensions...>, <measures...>,
    <attributes...>, [ANNOTATIONS]

Dimensions are ordered by keyPosition (the DSD order); attributes appear in
declaration order per level (dataSet, dimensionGroup, series, observation).
Attribute columns are included by default (--no-attributes drops them).

Decode rules implemented (see the skill's references/data-message.md):
  * index-vs-literal per component: a component with a `values` array is
    referenced by index, otherwise values are written literally;
  * implicit OBS_VALUE measure when the `measures` key is entirely absent
    (present-but-empty means zero measures);
  * observation arrays = [measures] + [observation attributes] + [annotation
    indexes]; trailing attributes may be omitted (resolve to the declared
    `default`), explicit null = no value reported (emitted empty; see --raw);
  * component-value objects resolve id -> value -> values -> name;
  * dimensionGroupAttributes keys: one slot per dimension presented in the
    message, in presentation order dimensions.dataSet ++ series ++ observation
    (NOT keyPosition order); empty or `~` slot = dimension outside the key;
  * `detail=` responses reshape observation arrays; `--detail nodata` decodes
    measure-less arrays, auto mode warns when they are suspected;
  * SDMX-JSON 1.0 messages are detected structurally and rejected with a
    pointer to references/common-elements.md (this tool targets 2.x).

Output is tidy CSV, NOT normative SDMX-CSV (see the skill cookbook for the
difference). Multi-valued values are ';'-joined in CSV, native JSON in JSONL;
localized objects resolve via --lang (fallback: 'lang:value' pairs, ';'-joined).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

MISSING = ""  # CSV rendering of "no value"


class SdmxJsonError(Exception):
    pass


class SdmxJson10Error(SdmxJsonError):
    pass


def warn(msg: str) -> None:
    print(f"WARNING: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- message I/O

def load_message(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        msg = json.load(fh)
    detect_version(msg)
    for err in msg.get("errors") or []:
        code = err.get("code", "")
        title = err.get("title") or next(iter((err.get("titles") or {}).values()), "")
        detail = err.get("detail") or ""
        warn(f"message carries statusInformation: [{code}] {title} {detail}".strip())
    return msg


def detect_version(msg: dict) -> None:
    """Raise SdmxJson10Error for SDMX-JSON 1.0; SdmxJsonError for non-data shapes."""
    data = msg.get("data")
    if isinstance(data, dict) and isinstance(data.get("structures"), list):
        return  # SDMX-JSON 2.x data message
    looks_10 = (
        "header" in msg
        or isinstance(msg.get("structure"), dict)
        or (isinstance(data, dict) and isinstance(data.get("structure"), dict))
    )
    if looks_10:
        raise SdmxJson10Error(
            "this looks like an SDMX-JSON 1.0 (SDMX 2.1) data message: it carries a "
            "single 'structure' object instead of a 'data.structures' array. This "
            "script decodes 2.x only - see references/common-elements.md "
            "('Recognising SDMX-JSON 1.0') for the 1.0 layout and decode deltas."
        )
    if isinstance(data, dict) and not data.get("dataSets"):
        keys = ", ".join(sorted(data.keys())) or "none"
        raise SdmxJsonError(
            f"no dataSets found (data keys: {keys}). Structure/metadata messages "
            "are not flattenable - use validate_message.py or the reference files."
        )
    raise SdmxJsonError("not recognisable as an SDMX-JSON data message")


# ------------------------------------------------------------- value decoding

def best_lang(localized: dict, lang: str | None):
    """Resolve a {lang: text} object: exact tag, then primary subtag, then joined."""
    if not isinstance(localized, dict):
        return localized
    if lang:
        if lang in localized:
            return localized[lang]
        primary = lang.split("-")[0]
        for tag, text in localized.items():
            if tag.split("-")[0] == primary:
                return text
    return ";".join(f"{tag}:{text}" for tag, text in localized.items())


def value_object_repr(vobj, lang, want_label=False):
    """A component-value object is polymorphic: {id,...} | {value} | {values} | {name}."""
    if vobj is None:
        return None
    if not isinstance(vobj, dict):
        return vobj
    if "id" in vobj:
        if want_label:
            return best_lang(vobj.get("names") or {}, lang) or vobj.get("name") or vobj["id"]
        return vobj["id"]
    if "value" in vobj:
        return best_lang(vobj["value"], lang) if isinstance(vobj["value"], dict) else vobj["value"]
    if "values" in vobj:
        return [best_lang(v, lang) if isinstance(v, dict) else v for v in vobj["values"]]
    if "name" in vobj or "names" in vobj:
        return best_lang(vobj.get("names") or {}, lang) or vobj.get("name")
    return None


def resolve(component: dict, raw, lang, want_label=False):
    """Resolve one reported value: an index (or list of indexes) into the
    component's `values` array when it has one, else the literal value."""
    values = component.get("values")
    if raw is None:
        return None
    if values is not None:
        if isinstance(raw, int) and not isinstance(raw, bool):
            if 0 <= raw < len(values):
                # a values entry may itself be null: "no value" encoded by index
                return value_object_repr(values[raw], lang, want_label)
            # Real-world messages are sometimes inconsistent (the SDMX-TWG
            # exr-action-delete sample flips its attribute order): stay
            # resilient here, emit the raw index; validate_message.py errors.
            warn(f"index {raw} out of range for component "
                 f"'{component.get('id')}' ({len(values)} values); emitting raw index")
            return raw
        if isinstance(raw, list):
            return [resolve(component, item, lang, want_label) for item in raw]
        # literal despite a values array: spec-legal for non-coded attrs; pass through
        return best_lang(raw, lang) if isinstance(raw, dict) else raw
    if isinstance(raw, dict):
        return best_lang(raw, lang)
    if isinstance(raw, list):
        return [best_lang(v, lang) if isinstance(v, dict) else v for v in raw]
    return raw


def to_cell(value):
    """CSV serialisation: lists ';'-joined, None -> empty."""
    if value is None:
        return MISSING
    if isinstance(value, list):
        return ";".join(MISSING if v is None else str(to_cell(v)) for v in value)
    return value


# --------------------------------------------------------- structure plumbing

IMPLICIT_OBS_VALUE = {"id": "OBS_VALUE", "name": "Observation value"}


def structure_components(struct: dict):
    dims = struct.get("dimensions") or {}
    dim_levels = {lvl: dims.get(lvl) or [] for lvl in ("dataSet", "series", "observation")}
    if "measures" in struct:
        measures = (struct.get("measures") or {}).get("observation") or []
    else:
        measures = [IMPLICIT_OBS_VALUE]  # absent key => implicit single OBS_VALUE
    attrs = struct.get("attributes") or {}
    attr_levels = {
        lvl: attrs.get(lvl) or []
        for lvl in ("dataSet", "dimensionGroup", "series", "observation")
    }
    return dim_levels, measures, attr_levels


def presented_dims(dim_levels) -> list:
    """All dimensions in presentation order: dataSet ++ series ++ observation.
    This is the slot order of dimensionGroupAttributes keys."""
    return dim_levels["dataSet"] + dim_levels["series"] + dim_levels["observation"]


def dsd_ordered_dims(dim_levels) -> list:
    """Column order: keyPosition ascending (a sort key which may be
    non-contiguous), presentation order as tie-break/fallback."""
    pres = presented_dims(dim_levels)
    return sorted(
        pres,
        key=lambda c: (c.get("keyPosition") is None, c.get("keyPosition", 0), pres.index(c)),
    )


def attr_tail(components: list, arr: list, lang, n_anns: int, raw_mode: bool,
              context: str):
    """Decode a positional array of attribute values followed by an optional
    annotation-index tail. Returns ({attr_id: value}, [annotation indexes])."""
    n = len(components)
    values, anns = arr[:n], arr[n:]
    for extra in anns:
        if not (isinstance(extra, int) and not isinstance(extra, bool) and 0 <= extra < n_anns):
            raise SdmxJsonError(
                f"{context}: entry {extra!r} beyond the {n} declared attributes is "
                f"not a valid annotation index (structure has {n_anns} annotations)"
            )
    out = {}
    for pos, comp in enumerate(components):
        if pos < len(values):
            raw = values[pos]
            if raw is None:  # explicit null: no value reported (NOT the default)
                out[comp["id"]] = None if raw_mode else None
            else:
                out[comp["id"]] = resolve(comp, raw, lang)
        else:  # trailing omission: the declared default applies
            default = comp.get("default")
            out[comp["id"]] = None if (raw_mode or default is None) else default
    return out, anns


# ------------------------------------------------------------------ flattening

def detect_nodata(measures, obs_arrays) -> bool:
    """Heuristic for `detail=nodata` responses: every non-empty observation
    array starts with a non-numeric string although a measure is declared."""
    if not measures:
        return False
    seen = False
    for arr in obs_arrays:
        if not arr:
            continue
        seen = True
        head = arr[0]
        if head is None or isinstance(head, (int, float)) and not isinstance(head, bool):
            return False
        if isinstance(head, str):
            if head in ("NaN", "#N/A"):
                return False
            try:
                float(head)
                return False
            except ValueError:
                continue
        return False  # dict/list head: localized or multi-valued measure, plausible
    return seen


def dga_entries(ds: dict, struct: dict, dim_levels, attr_levels, lang, n_anns,
                raw_mode):
    """Parse dimensionGroupAttributes into (constraint, {attr: value}) pairs.
    constraint maps dimension id -> required value index (presentation order)."""
    entries = []
    pres = presented_dims(dim_levels)
    comps = attr_levels["dimensionGroup"]
    for key, arr in (ds.get("dimensionGroupAttributes") or {}).items():
        slots = key.split(":")
        if len(slots) != len(pres):
            raise SdmxJsonError(
                f"dimensionGroupAttributes key '{key}' has {len(slots)} slots but the "
                f"message presents {len(pres)} dimensions (slot order is "
                "dimensions.dataSet ++ series ++ observation)"
            )
        constraint = {}
        for slot, comp in zip(slots, pres):
            if slot in ("", "~"):  # outside the partial key / switched-off
                continue
            constraint[comp["id"]] = int(slot)
        for comp in comps:
            rel_dims = (comp.get("relationship") or {}).get("dimensions")
            if rel_dims and not set(constraint) <= set(rel_dims) | set(constraint):
                pass  # per-entry keys carry the union of all DGA attrs; skip strict check
        values, _anns = attr_tail(comps, arr, lang, n_anns, raw_mode,
                                  f"dimensionGroupAttributes['{key}']")
        entries.append((constraint, values))
    return entries


def flatten_dataset(ds_index: int, ds: dict, structures: list, opts) -> tuple[list[dict], list[str], list[str]]:
    struct = structures[ds.get("structure", 0)]
    dim_levels, measures, attr_levels = structure_components(struct)
    annotations = struct.get("annotations") or []
    lang, raw_mode = opts.lang, opts.raw

    detail = opts.detail
    obs_arrays = []
    if "observations" in ds:
        obs_arrays += list(ds["observations"].values())
    for sv in (ds.get("series") or {}).values():
        obs_arrays += list((sv.get("observations") or {}).values())
    if detail == "auto":
        if detect_nodata(measures, obs_arrays):
            warn(
                f"dataSet {ds_index}: observation arrays look measure-less (a "
                "detail=nodata response?). Decoding positionally as-is would shift "
                "attributes into the measure column - re-run with --detail nodata "
                f"--dataset {ds_index} to decode it correctly."
            )
        detail = "full"
    eff_measures = [] if detail == "nodata" else measures

    # fixed per-dataSet columns
    fixed = {"DATASET": ds_index, "ACTION": ds.get("action", "Merge")}
    for field, col in (("validFrom", "VALID_FROM"), ("validTo", "VALID_TO")):
        if field in ds:
            fixed[col] = ds[field]

    # dataSet-level dimensions carry exactly one value (implied index 0)
    for comp in dim_levels["dataSet"]:
        fixed[comp["id"]] = resolve(comp, 0, lang)
        if opts.labels:
            fixed[comp["id"] + "_LABEL"] = resolve(comp, 0, lang, want_label=True)

    ds_attr_vals, _ = attr_tail(attr_levels["dataSet"], ds.get("attributes") or [],
                                lang, len(annotations), raw_mode,
                                f"dataSet {ds_index} attributes")
    dga = dga_entries(ds, struct, dim_levels, attr_levels, lang, len(annotations),
                      raw_mode)

    def decode_obs(arr, context):
        n_m, n_a = len(eff_measures), len(attr_levels["observation"])
        meas_part, rest = arr[:n_m], arr[n_m:]
        meas = {}
        for pos, comp in enumerate(eff_measures):
            raw = meas_part[pos] if pos < len(meas_part) else None
            meas[comp["id"]] = None if raw is None else resolve(comp, raw, lang)
        attrs, anns = attr_tail(attr_levels["observation"], rest, lang,
                                len(annotations), raw_mode, context)
        return meas, attrs, anns

    def ann_titles(indexes):
        out = []
        for i in indexes:
            ann = annotations[i]
            out.append(ann.get("title") or ann.get("text")
                       or best_lang(ann.get("texts") or {}, lang) or ann.get("id") or str(i))
        return out

    rows = []

    def emit(dim_idx: dict, meas: dict, obs_attrs: dict, ann_idx: list,
             series_attrs=None, series_anns=None):
        row = dict(fixed)
        for comp in dim_levels["series"] + dim_levels["observation"]:
            idx = dim_idx.get(comp["id"])
            row[comp["id"]] = None if idx is None else resolve(comp, idx, lang)
            if opts.labels:
                row[comp["id"] + "_LABEL"] = (
                    None if idx is None else resolve(comp, idx, lang, want_label=True)
                )
        row.update(meas)
        if opts.attributes:
            row.update(ds_attr_vals)
            for constraint, values in dga:
                if all(dim_idx.get(d) == i or
                       (d in fixed and d not in dim_idx and i == 0)
                       for d, i in constraint.items()):
                    for k, v in values.items():
                        if v is not None:
                            row[k] = v
            if series_attrs:
                row.update(series_attrs)
            row.update(obs_attrs)
        if opts.annotations:
            row["ANNOTATIONS"] = ann_titles((series_anns or []) + ann_idx)
        rows.append(row)

    series_dims = dim_levels["series"]
    obs_dims = dim_levels["observation"]

    def obs_dim_idx(key: str, comps):
        slots = key.split(":")
        if len(slots) != len(comps):
            # A flat dataSet may reuse a structure whose dimensions are declared
            # at series level (constructed-sample-full does this): fall back to
            # series ++ observation dims combined, in presentation order.
            combined = series_dims + obs_dims
            if comps is obs_dims and len(slots) == len(combined):
                comps = combined
            else:
                raise SdmxJsonError(
                    f"key '{key}' has {len(slots)} slot(s) for {len(comps)} "
                    f"{'series' if comps is series_dims else 'observation'}-level dimension(s)"
                )
        return {c["id"]: int(s) for c, s in zip(comps, slots)}

    if "series" in ds:
        for skey, sv in ds["series"].items():
            s_idx = obs_dim_idx(skey, series_dims)
            s_attrs, _ = attr_tail(attr_levels["series"], sv.get("attributes") or [],
                                   lang, len(annotations), raw_mode,
                                   f"series '{skey}' attributes")
            s_anns = sv.get("annotations") or []
            observations = sv.get("observations") or {}
            if not observations and ds.get("action") == "Delete":
                emit(dict(s_idx), {c["id"]: None for c in eff_measures}, {}, [],
                     s_attrs, s_anns)
            for okey, arr in observations.items():
                meas, oattrs, anns = decode_obs(arr, f"series '{skey}' obs '{okey}'")
                emit({**s_idx, **obs_dim_idx(okey, obs_dims)}, meas, oattrs, anns,
                     s_attrs, s_anns)
    if "observations" in ds:
        for okey, arr in ds["observations"].items():
            meas, oattrs, anns = decode_obs(arr, f"obs '{okey}'")
            emit(obs_dim_idx(okey, obs_dims), meas, oattrs, anns)

    dim_cols = []
    for comp in dsd_ordered_dims(dim_levels):
        dim_cols.append(comp["id"])
        if opts.labels:
            dim_cols.append(comp["id"] + "_LABEL")
    meas_cols = [c["id"] for c in eff_measures]
    attr_cols = []
    if opts.attributes:
        for lvl in ("dataSet", "dimensionGroup", "series", "observation"):
            attr_cols += [c["id"] for c in attr_levels[lvl]]
    cols = ["DATASET", "ACTION"]
    cols += [c for c in ("VALID_FROM", "VALID_TO") if c in fixed]
    cols += dim_cols + meas_cols + attr_cols
    if opts.annotations:
        cols.append("ANNOTATIONS")
    return rows, cols, meas_cols


def flatten_message(msg: dict, opts) -> tuple[list[dict], list[str]]:
    data = msg.get("data") or {}
    structures = data.get("structures") or []
    datasets = data.get("dataSets") or []
    if not structures:
        raise SdmxJsonError("data.structures is missing or empty")
    selected = (
        list(enumerate(datasets))
        if opts.dataset is None
        else [(opts.dataset, datasets[opts.dataset])]
    )
    struct_ids = {ds.get("structure", 0) for _, ds in selected}
    if len(struct_ids) > 1:
        warn(
            f"message mixes {len(struct_ids)} structures across dataSets; emitting "
            "the union of their columns (unused cells left empty). Use --dataset N "
            "for a single-structure view."
        )
    all_rows, all_cols = [], []
    for idx, ds in selected:
        rows, cols, _ = flatten_dataset(idx, ds, structures, opts)
        all_rows += rows
        for c in cols:
            if c not in all_cols:
                all_cols.append(c)
    return all_rows, all_cols


def write_output(rows, cols, opts, dest):
    if opts.format == "jsonl":
        for row in rows:
            dest.write(json.dumps({c: row.get(c) for c in cols if c in row},
                                  ensure_ascii=False) + "\n")
    else:
        writer = csv.writer(dest, lineterminator="\n")
        writer.writerow(cols)
        for row in rows:
            writer.writerow([to_cell(row.get(c)) for c in cols])


# -------------------------------------------------------------------- CLI

def build_parser():
    p = argparse.ArgumentParser(
        description="Flatten an SDMX-JSON 2.x data message into tidy rows.",
        epilog="Examples: flatten_data_message.py msg.json -o out.csv | "
               "flatten_data_message.py msg.json --format jsonl --labels --lang fr",
    )
    p.add_argument("message", nargs="?", help="path to the SDMX-JSON data message")
    p.add_argument("--format", choices=("csv", "jsonl"), default="csv")
    p.add_argument("--lang", default="en",
                   help="preferred language for labels and localized values (default: en)")
    p.add_argument("--labels", action="store_true",
                   help="add <DIM>_LABEL columns with human-readable names")
    p.add_argument("--no-attributes", dest="attributes", action="store_false",
                   help="omit attribute columns (they are included by default)")
    p.add_argument("--annotations", action="store_true",
                   help="add an ANNOTATIONS column with ';'-joined titles")
    p.add_argument("--dataset", type=int, default=None, metavar="N",
                   help="flatten only dataSet N (default: all, with a DATASET column)")
    p.add_argument("--detail", choices=("auto", "full", "dataonly", "nodata",
                                        "serieskeysonly"), default="auto",
                   help="shape of a detail= response; 'nodata' decodes measure-less "
                        "observation arrays (default: auto = full + heuristics)")
    p.add_argument("--raw", action="store_true",
                   help="do not resolve omitted attributes to their defaults")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("--self-test", action="store_true",
                   help="run the bundled golden fixtures and exit")
    return p


def main(argv=None) -> int:
    opts = build_parser().parse_args(argv)
    if opts.self_test:
        return self_test()
    if not opts.message:
        print("error: a message path is required (or --self-test)", file=sys.stderr)
        return 2
    try:
        msg = load_message(opts.message)
        rows, cols = flatten_message(msg, opts)
    except SdmxJsonError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if opts.output:
        with open(opts.output, "w", newline="", encoding="utf-8") as fh:
            write_output(rows, cols, opts, fh)
        print(f"{len(rows)} rows -> {opts.output}", file=sys.stderr)
    else:
        write_output(rows, cols, opts, sys.stdout)
    return 0


# -------------------------------------------------------------- self-test

def _run(path, *extra):
    opts = build_parser().parse_args([str(path), *extra])
    msg = load_message(str(path))
    rows, cols = flatten_message(msg, opts)
    return rows, cols


def self_test() -> int:  # noqa: C901 - a linear checklist reads best flat
    samples = Path(__file__).resolve().parent.parent / "assets" / "samples"
    failures = []

    def check(name, cond, detail=""):
        status = "ok" if cond else "FAIL"
        print(f"  [{status}] {name}" + (f" -- {detail}" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    def row_where(rows, **match):
        for r in rows:
            if all(r.get(k) == v for k, v in match.items()):
                return r
        return {}

    print("exr-time-series.json (absent measures; {value} objects; series attrs)")
    rows, cols = _run(samples / "exr-time-series.json")
    check("4 rows", len(rows) == 4, f"got {len(rows)}")
    r = row_where(rows, CURRENCY="NZD", TIME_PERIOD="2013-01-18")
    check("implicit OBS_VALUE decoded", r.get("OBS_VALUE") == 1.5931, repr(r))
    check("OBS_STATUS index resolved", r.get("OBS_STATUS") == "A", repr(r.get("OBS_STATUS")))
    check("TITLE from {value} object", r.get("TITLE") == "New Zealand dollar (NZD)",
          repr(r.get("TITLE")))
    check("dims in keyPosition order",
          cols.index("FREQ") < cols.index("CURRENCY") < cols.index("CURRENCY_DENOM"),
          str(cols))

    print("exr-flat.json (AllDimensions; annotation tail in obs '0:1')")
    rows, cols = _run(samples / "exr-flat.json")
    check("4 rows", len(rows) == 4, f"got {len(rows)}")
    tail = [r for r in rows if r.get("OBS_VALUE") == 1.5925]
    check("annotation index not leaked into attributes",
          tail and tail[0].get("OBS_STATUS") == "A", repr(tail))
    rows2, _ = _run(samples / "exr-flat.json", "--annotations")
    tail2 = [r for r in rows2 if r.get("OBS_VALUE") == 1.5925]
    check("--annotations surfaces the tail", tail2 and tail2[0].get("ANNOTATIONS"),
          repr(tail2 and tail2[0].get("ANNOTATIONS")))

    print("agri.json (literal measure; null policy; DGA; localized + array values)")
    rows, cols = _run(samples / "agri.json")
    check("12 rows", len(rows) == 12, f"got {len(rows)}")
    r = row_where(rows, OBS_VALUE=350.154)
    check("explicit null OBS_STATUS -> empty (not default)", r.get("OBS_STATUS") is None,
          repr(r.get("OBS_STATUS")))
    check("literal EMBARGO_TIME", r.get("EMBARGO_TIME") == "2018-03-18T11:00:00", repr(r))
    check("literal dataSet attr CONTACT_EMAIL",
          r.get("CONTACT_EMAIL") == "contact@organisation.org", repr(r.get("CONTACT_EMAIL")))
    check("DGA SOURCE (array, presentation-order key) on 2015 rows",
          row_where(rows, TIME_PERIOD="2015").get("SOURCE")
          == ["MAFF_Agricultural Statistics_2015", "Other sources"],
          repr(row_where(rows, TIME_PERIOD="2015").get("SOURCE")))
    localized = [r for r in rows if r.get("SERIES_COMMENT")]
    check("localized SERIES_COMMENT resolved via --lang en",
          localized and all(isinstance(r["SERIES_COMMENT"], str) for r in localized),
          repr(localized[:1]))

    print("constructed-sample-full.json (DGA ordering proof; detail shapes; ann tail)")
    rows, cols = _run(samples / "constructed-sample-full.json", "--dataset", "0")
    check("dataSet 0: 4 rows", len(rows) == 4, f"got {len(rows)}")
    r = row_where(rows, CURRENCY="NZD", TIME_PERIOD="2013-01-18")
    check("series attr ID via index", r.get("ID") == "ID1", repr(r.get("ID")))
    check("dataSet attr DESCRIPTION literal array",
          r.get("DESCRIPTION") == ["Description value 1", "Description value 2"], repr(r))
    check("DGA UNIT_MEAS via presentation-order key", bool(r.get("UNIT_MEAS")),
          repr(r.get("UNIT_MEAS")))
    rows1, _ = _run(samples / "constructed-sample-full.json", "--dataset", "1",
                    "--annotations")
    r = row_where(rows1, CURRENCY="RUB", TIME_PERIOD="2013-01-18")
    check("flat obs with annotation tail decodes",
          r.get("OBS_VALUE") == 40.3426 and r.get("OBS_STATUS") is None
          and r.get("ANNOTATIONS"), repr(r))
    check("null entry inside a values array decodes as no-value",
          row_where(rows1, CURRENCY="NZD", TIME_PERIOD="2013-01-18").get("OBS_STATUS")
          is None, "values[0] is null in this sample")
    rows3, _ = _run(samples / "constructed-sample-full.json", "--dataset", "3")
    r = row_where(rows3, CURRENCY="NZD", TIME_PERIOD="2013-01-18")
    check("dataonly: omitted trailing attrs resolve to defaults",
          r.get("OBS_VALUE") == 1.5931 and r.get("OBS_STATUS") == "A"
          and r.get("EMBARGO_TIME") is None, repr(r))
    rows4, _ = _run(samples / "constructed-sample-full.json", "--dataset", "4",
                    "--detail", "nodata")
    r = row_where(rows4, CURRENCY="NZD", TIME_PERIOD="2013-01-18")
    check("nodata: attrs decode, no measure column",
          r.get("EMBARGO_TIME") == "2013-03-18T11:00:00" and r.get("OBS_STATUS") is None
          and "OBS_VALUE" not in r, repr(r))
    buf = io.StringIO()
    stderr, sys.stderr = sys.stderr, buf
    try:
        _run(samples / "constructed-sample-full.json", "--dataset", "4")
    finally:
        sys.stderr = stderr
    check("auto mode warns about suspected nodata dataSet",
          "detail=nodata" in buf.getvalue(), buf.getvalue())

    print("exr-action-delete.json (Replace+Delete ACID message, cross-sectional)")
    buf = io.StringIO()
    stderr, sys.stderr = sys.stderr, buf
    try:
        rows, cols = _run(samples / "exr-action-delete.json")
    finally:
        sys.stderr = stderr
    check("upstream sample inconsistency warned, not fatal",
          "out of range" in buf.getvalue(), buf.getvalue())
    check("ACTION column present", "ACTION" in cols, str(cols))
    check("3 rows (2 Replace + 1 Delete)", len(rows) == 3,
          f"got {len(rows)}: {[r.get('ACTION') for r in rows]}")
    dele = [r for r in rows if r.get("ACTION") == "Delete"]
    check("Delete row keeps dims, empty measure",
          dele and dele[0].get("CURRENCY") and dele[0].get("OBS_VALUE") is None,
          repr(dele))
    check("VALID_TO carried from Delete dataSet", dele and dele[0].get("VALID_TO"),
          repr(dele and dele[0].get("VALID_TO")))

    print("SDMX-JSON 1.0 detection")
    try:
        detect_version({"header": {}, "structure": {"dimensions": {}}, "dataSets": []})
        check("1.0 layout raises SdmxJson10Error", False)
    except SdmxJson10Error:
        check("1.0 layout raises SdmxJson10Error", True)
    except Exception as exc:  # noqa: BLE001
        check("1.0 layout raises SdmxJson10Error", False, repr(exc))

    print(f"\n{'PASS' if not failures else 'FAIL'}: "
          f"{len(failures)} failure(s)" + (f": {failures}" if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # e.g. piped into `head`
        sys.exit(0)
