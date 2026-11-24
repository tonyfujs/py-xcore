# Roadmap: from an SDMX client to analyst-level workflows

*Status: proposal, 2026-10-02. Nothing here is implemented; the 0.2.0 API is unchanged.*

py-xcore 0.2.0 is a faithful, well-guarded SDMX-REST **client**. The objective is larger:
statisticians and analysts should write a pipeline in their own terms — a dataflow, a
classification, a total, its coverage, a reconciliation, a publication — while SDMX, VTL and
Python mechanics stay underneath. This document measures the distance, gap by gap, and
proposes how to close it.

## The yardstick

Two runnable pipelines in
[WB-DECIS/vtl-toy-pipeline](https://github.com/WB-DECIS/vtl-toy-pipeline):

- **Example 15** ([`15_region_totals.py`][ex15]) — WDI population from .Stat, the
  `WB:H_WB_REGIONS(2.1)` hierarchy from FMR, a VTL ruleset generated from it, an SDMX-CSV
  file for the .Stat transfer service. Everything is hand-written. **py-xcore cannot run any
  of it today**: .Stat's NSI speaks SDMX-REST 1.5 (py-xcore builds 2.x URLs), and pysdmx's
  SDMX-ML reader leaves a dataflow's DSD as an unresolved reference string, which
  `_decode.dataflow_schema` rejects.
- **Example 16** ([`16_province_totals.py`][ex16]) — the same kind of pipeline on xcore's
  `TN1:MILLED_RICE(1.0)`: rice production of Cambodia's 25 provinces rolled up to the national
  total, reconciled with the total xcore reports, and a missing year filled only where every
  province reported. py-xcore makes the requests. It is about 340 lines; one `get_data` call
  is py-xcore's share, and the rest is what this roadmap is about.

Each gap below cites the lines of 15 or 16 that it would delete. A phase is done when the
example shrinks and its tests still pass with the same numbers.

## What 0.2.0 already hides

- **The REST grammar.** URLs, versions, `references=descendants`, `Accept` headers, query
  encoding. In 16 one `get_data` call ([step 1][ex16-s1]) replaces 15's URL strings, raw GETs
  and `get_datasets` ([15 `fetch`][ex15-fetch], [15 step 1][ex15-s1]).
- **The silent data-loss deviations.** D-08, D-11, D-12, D-13, D-14 and D-24 cannot be
  triggered through the client.
- **Types and context.** A dataset typed by the schema (OBS_VALUE numeric when the DSD says
  Decimal, so no `cast` in the VTL), in **dataflow** context — so `write_sdmx` writes
  `STRUCTURE=dataflow` without being told, where 15 had to know to avoid `to_schema()`.
- **Errors.** `ServiceNotFoundError` and friends instead of status codes.
- **Honest diagnostics.** Dropped structure arrays and a varying dataset-level attribute
  (D-53) are logged, not hidden.

## Gap inventory

| # | Where it hurts | What the analyst means | What they write today | Proposal | Phase |
|---|---|---|---|---|---|
| G1 | [16 snapshot plumbing][ex16-snap], [15 `fetch`/`--save`][ex15-fetch] | "Re-run this exactly, offline" | `MockTransport`, event hooks, a URL table, atomic staging (~55 lines) | client-level record/replay | 1 |
| G2 | [16 step 2][ex16-s2] | "Provinces belong to their country" | raw SDMX-JSON parsing: pysdmx's `Code` has no `parent` | hierarchy from codelist parent links | 1 |
| G3 | [16 `leaves_by_aggregate`][ex16-leaves], [15 step 2][ex15-s2] | "The regions and their countries" | tree walks, URN parsing, validity and codelist checks | a hierarchy view with members, overlaps, validity | 1 |
| G4 | [16 step 3][ex16-s3], [15 step 3][ex15-s3], both `.vtl` files | "Sum the provinces into the country" | VTL text generation, `run_sdmx` mappings, mode choice, null filter | `aggregate()` | 2 |
| G5 | 16 and 15: the "dataset of ones" trick, the coverage tables | "How many members reported?" | a second `hierarchy` run, pandas | `Coverage` returned with every aggregate | 2 |
| G6 | [16 `DS_compare`][ex16-vtl] and its `check_hierarchy` note | "Do the parts add up to the reported total?" | a join, and knowing what each VTL mode does with a missing total | `reconcile()` | 2 |
| G7 | 16 `names` from the enumeration | "Show names, not codes" | a dict over `component.enumeration` | labels on demand | 1 |
| G8 | [15 `cast`, `UNIT_MULT` check][ex15-s1] | "Numbers, in one unit" | `cast(OBS_VALUE, number)`, unit checks | numeric coercion report, unit check | 2 |
| G9 | [16 SOURCE carried by hand][ex16-s4] | "A derived value says where it came from" | per-row pandas logic | an attribute policy for derived observations | 2 |
| G10 | [16 step 4][ex16-s4], [15 step 4][ex15-s4] | "Prepare the file to load" | key/null/code checks, `ActionType`, a fresh `PandasDataset`, `5191833.0` | a validating writer | 3 |
| G11 | [15 step 1][ex15-s1] | "Population from .Stat" | raw GETs, `get_datasets` | a .Stat profile | 3 |
| G12 | 15's closing note: upload by hand | "Publish to the design space" | DLM, or the transfer service by hand | `publish(..., dry_run=True)` | 3 |
| G13 | 15's key `.POP._T._T._T.PS.A` | "Population, both sexes, 2015–2021" | positional keys, component ids | a dataflow handle with named filters and periods | 4 |
| G14 | base URLs in every script | "xcore QA" | URLs and hosts | named services | 4 |
| G15 | 16's `logging.basicConfig`, its "404 means off the network" hint | "Tell me what went wrong" | logging set-up, error translation | diagnostics on the result; clearer errors | 1–2 |

## What it could look like

Illustrative only — the names are proposals. Functions take and return pysdmx objects, so
every step stays open to pysdmx and vtlengine underneath.

Example 16, about 340 lines today:

```python
from py_xcore import XcoreClient
from py_xcore.analysis import aggregate, reconcile

with XcoreClient(XCORE, snapshot="inputs/16_province_totals") as xcore:
    rice = xcore.get_data("TN1", "MILLED_RICE", "1.0")
    provinces = xcore.get_hierarchy(codelist=("TN1", "CL_PROVINCES", "1.0"))

national = aggregate(rice, provinces, along="REF_AREA", method="sum")
print(national.coverage)  # 2016: 17 of 25 -- no row for Phnom Penh, ...
print(reconcile(rice, national, tolerance=1))  # 2014 -1 t, 2016 not reported
national.fill_gaps(rice, min_coverage=1.0).to_sdmx_csv(UPLOAD, action="replace")
```

Example 15, about 290 lines today:

```python
dotstat = DotStatClient(NSI_DESIGN)  # the SDMX-REST 1.5 profile
population = dotstat.get_data(
    "WB.DEC",
    "DF_WDI_POPULATION",
    "1.0",
    filters={"INDICATOR": "POP", "UNIT_MEASURE": "PS"},
    start_period="2015",
    end_period="2021",
)
regions = SdmxClient(FMR).get_hierarchy("WB", "H_WB_REGIONS", "2.1")
# warns: expired 2024-06-24; not a tree, SSF = AFE + AFW
totals = aggregate(population, regions, along="REF_AREA", method="sum")
dotstat.publish(totals, dataspace="design", action="replace", dry_run=True)
```

The generated VTL stays one attribute away (`totals.vtl`), so an analyst can read, review
and store the rules — nothing statistical happens in hidden pandas code.

## Capabilities

**Snapshots (G1).** `XcoreClient(..., snapshot=dir, mode="replay" | "record")`. Replay
serves recorded responses by request and fails on any request it has not seen; record keeps
an index (URL, `Accept`, status, sha256, time) and writes only when the session closes
without error, renaming staged files into place. This is 15's and 16's `--live --save`
contract, once, in the library — and it makes every pipeline testable offline.

**Hierarchies (G2, G3).** `get_hierarchy()` from either source, returning
`pysdmx.model.Hierarchy` so it composes with pysdmx: an SDMX 3.0 Hierarchy artefact (FMR;
xcore answers 404), or a codelist's parent links, decoded by py-xcore itself where pysdmx
falls short (as availability was, until pysdmx 1.22 decoded it) — with a `WORKAROUND` marker
and a register entry. On top: `members(code)` (distinct leaves, at any depth), `overlaps()` (15's
SSF = AFE + AFW), validity (`valid_to`, and `rel_valid_from/to` per relationship — what
Tboung Khmum's split needs), and a consistency check against the dimension it will be applied
to (15 refuses a hierarchy built on another codelist).

**Labels (G7).** `with_labels()` on a dataset, from the codelists already in its schema
(design-spec follow-up 3).

**Aggregation and coverage (G4, G5).** `aggregate(dataset, hierarchy, along=, method=)`
behind a `[vtl]` extra (vtlengine ≥ 1.9.4: 1.9.3 caps pandas below 3, 1.9.4 does not). It
generates the ruleset from distinct leaves, chooses the mode that means SQL's `SUM`, filters
nulls first, applies the engine guards 15 and 16 found, and returns the totals together with
a `Coverage`: members reporting, expected and missing, by code and period, optionally weighted
by a reference series. Coverage is part of the result, never a log line.

**Reconciliation (G6).** `reconcile(dataset, aggregate, tolerance=)` with one status per
code and period: *matches*, *differs by x*, *not reported*, *incomplete*. This is what 16
needed and what no `check_hierarchy` mode gives: `non_null` skips 2014, the null modes
return NULL, the zero modes report the missing 2016 total as a 3,405,365 t shortfall.

**Numbers and units (G8).** Coerce a String-typed measure (WB .Stat DSDs) with a report of
what did not parse; refuse to sum across `UNIT_MEASURE` or `UNIT_MULT`.

**Derived observations (G9).** A declared policy for the attributes of a computed row: carry
an attribute when the members agree, fail when they do not, and flag the observation as
derived where the DSD allows it (xcore's DSD has no `OBS_STATUS`).

**A validating writer (G10).** `to_sdmx_csv(dataset, path, action=)` that checks keys
against constrained codelists, mandatory attributes, duplicates and null measures before
writing; formats numbers by DSD type (no `5191833.0`); and never lets `attributes` overwrite
columns — see Phase 0.

**More services and publishing (G11, G12).** A .Stat profile: SDMX-REST 1.5 URLs with
`startPeriod`/`endPeriod`, and a DSD linked to its dataflow in SDMX-ML structure messages.
Then the transfer service: `validate/sdmxFileImport` as a dry run first, then
`import/sdmxFile`, with dataspaces and Keycloak tokens. Settle the format question before
building it: 15 assumes the transfer service accepts SDMX-CSV 2.0 with `STRUCTURE=dataflow`,
unverified; the .Stat Suite reference used for this review lists SDMX-ML 2.0/2.1, SDMX-CSV
1.0 and Excel+EDD for data. One `validate/sdmxFileImport` call answers it.

Structure writes to xcore are now in the client: `submit_structures`, `replace_structure`
and `delete_structure`, authenticated with `XcoreClient(..., api_key=...)`
(`docs/superpowers/specs/2026-11-19-structure-write-client-design.md`). Dataset writes are
not available yet. xcore is not yet configured to load or update data through its API
(`POST /data/…` answers `400 Unknown method: post for service: dataV3`, observed
2026-11-12), so `py_xcore` has no method to create, update or delete datasets. Those
helpers will be added once the service supports data loads, and belong with G10 and G12.

**Concept-level queries and named services (G13, G14).**
`client.dataflow("WB.DEC", "DF_WDI_POPULATION")` with `.dimensions`, `.codes("REF_AREA")`,
`.data(INDICATOR="POP", period="2015:2021")`, filters by code or label, and availability per
period ("who reported in 2016?"); `connect("xcore-qa")` resolving hosts and credentials from
configuration.

## Principles for the new layer

1. **Concepts in the signature, SDMX in the result.** Inputs read as statistics; outputs stay
   pysdmx types, so nothing is a dead end for someone who needs to go one level down.
2. **Loud, not lossy.** Coverage, dropped arrays, varying attributes and engine caveats come
   back as data on the result, not only as logs.
3. **Transparent.** Generated VTL is exposed and storable as an SDMX `TransformationScheme`.
4. **Don't reimplement pysdmx or vtlengine.** Compose them; every workaround gets a register
   entry and a marker, as today — plus a V-nn register for vtlengine.
5. **Reproducible by default.** Snapshots, pinned artefact versions.
6. **A light core.** VTL and publishing are extras; `pip install py-xcore` stays small.

## Architecture and packaging

- **Layers.** `py_xcore` (the I/O core, contract unchanged) → `py_xcore.hierarchy` (no VTL)
  → `py_xcore.analysis` (the `[vtl]` extra) → `py_xcore.publish`.
- **pandas.** py-xcore imports pandas without declaring it. vtl-toy-pipeline runs 0.2.0 on
  pandas 2.3.3, because vtlengine 1.9.3 caps pandas below 3. On 2026-10-02 the offline suite
  gave the same result under 2.3.3 as under the locked 3.0.5: 360 passed, and one failed under
  both — `test_the_real_manifest_is_current`, because the committed `docs/api/manifest.json`
  holds checksums of CRLF copies of three LF files. Declare `pandas` and add a pandas-2 leg to
  CI.
- **Distribution.** A private git dependency forces a token on every downstream repository —
  vtl-toy-pipeline's CI now needs one. Move to WB-DECIS and publish to an index, and
  `pip install "py-xcore[vtl]"` replaces the token.
- **Name.** If the generic client and the analysis layer serve .Stat and FMR too, "py-xcore"
  undersells them; the design spec's follow-up 5 already raises splitting the generic client
  into its own distribution.

## Phases

| Phase | Scope | Size | Done when |
|---|---|---|---|
| 0 | Declare pandas, add a pandas-2 CI leg; regenerate the Connect manifest from LF bytes; fix the attributes round trip (below); file the upstream issues; settle the repository home and an index | S, 1–2 days | `write_sdmx(get_data(...))` keeps SOURCE; CI green on pandas 2 and 3 |
| 1 | Snapshots, hierarchies, labels, diagnostics (G1–G3, G7, G15) | M, ~1.5 weeks | 16 loses its replay plumbing and its raw JSON |
| 2 | `aggregate`, `Coverage`, `reconcile`, numbers and units, derived attributes (G4–G6, G8, G9) | L, ~2 weeks | 16 loses its VTL glue; same numbers, same tests |
| 3 | Validating writer, .Stat profile, publishing dry run (G10–G12) | L, 2–3 weeks, plus access to .Stat | 15 runs on py-xcore |
| 4 | Dataflow handle, named services, pipelines as configuration (G13, G14) | open | a pipeline written without Python |

**The attributes round trip** is py-xcore's own defect, found by example 16. `get_data` puts
`{"SOURCE": None}` in `dataset.attributes` for an attribute it keeps as a column, and
pysdmx's CSV writer writes `attributes` over columns of the same name — so writing a
py-xcore dataset straight back blanks every SOURCE. The "every dataset-level attribute has a
key" guarantee in `get_data`'s docstring is what causes it; changing that is a breaking
change, so decide it before 1.0.

## Upstream

| Where | Issue | Evidence |
|---|---|---|
| pysdmx | `Code` has no `parent`: SDMX-JSON `JsonCode.parent` is parsed, then dropped | 1.19.0 and 1.20.0; vtl-toy-pipeline `test_16_pysdmx_drops_code_parents` |
| pysdmx | The CSV writer writes `dataset.attributes` over same-named columns, `None` included | `test_16_writing_py_xcore_attributes_back_blanks_source` |
| pysdmx | The SDMX-ML structure reader leaves `Dataflow.structure` a reference string; SDMX-JSON links the DSD | `io/xml/__structure_aux_reader.py`, 1.19.0 |
| pysdmx | Decimal measures are written through `str(float)`: `5191833.0` | `test_16_fills_a_gap_year_only_from_every_province` |
| vtlengine 1.9.3 | `hierarchy` partial modes raise `IndexError`; `always_zero` emits no row where the manual says 0; `filter` looks rows up by index label | pinned by vtl-toy-pipeline's example 15 tests |
| xcore | Hierarchy artefacts answer 404, so a hierarchy exists only as codelist parent links; the DSD has nothing to mark a derived value; D-53 | `DEVIATIONS.md` |

Each becomes a `docs/upstream/pysdmx-issues.md` entry (P-13 onwards) only when py-xcore adds
a workaround for it, as the register's rules require.

## Open questions

- **Coverage rule.** Counting members is a proxy: in 16, 2014's 24 of 25 is complete (Tboung
  Khmum's 2014 output sits in Kampong Cham's figure), and 2016's 17 of 25 is 63% of the
  neighbouring years' production. Which threshold, on which weights, do published World Bank
  aggregates use?
- **Time-varying membership.** SDMX Hierarchies carry relationship validity; codelist parents
  do not. Which source is authoritative for which classification?
- **Arithmetic.** Float sums are exact up to 2^53; published totals may need decimals.
- **The primary user.** Analysts in notebooks and scheduled production pipelines want
  different defaults: interactive warnings or hard failures.

## Non-goals

Reimplementing VTL, an SDMX-JSON data reader (P-01), or a GUI.

[ex15]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py
[ex15-fetch]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py#L88-L106
[ex15-s1]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py#L159-L172
[ex15-s2]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py#L174-L200
[ex15-s3]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py#L202-L249
[ex15-s4]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/8c6f94ddffe0e1b8310b4b89e924bd603dcb0038/examples/15_region_totals.py#L251-L277
[ex16]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py
[ex16-snap]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L64-L121
[ex16-s1]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L182-L199
[ex16-s2]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L201-L225
[ex16-leaves]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L123-L141
[ex16-s3]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L227-L268
[ex16-s4]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.py#L270-L328
[ex16-vtl]: https://github.com/WB-DECIS/vtl-toy-pipeline/blob/32d3e12d7f8f8503cd84d25e7f173b2fd60f208c/examples/16_province_totals.vtl
