# SDMX-JSON cookbook

Worked, end-to-end recipes. Paths are relative to the skill root; the sample messages
under `assets/samples/` are verbatim SDMX-TWG normative samples (see
`assets/schemas/PROVENANCE.md`). Every recipe was executed against them.

## Contents

1. [Decode a data message to CSV](#1-decode-a-data-message-to-csv)
2. [Read a flat (AllDimensions) message](#2-read-a-flat-alldimensions-message)
3. [Explain one observation array by hand](#3-explain-one-observation-array-by-hand)
4. [Author a Merge/Replace message from a table](#4-author-a-mergereplace-message-from-a-table)
5. [Construct a Delete message (wildcarding by omission)](#5-construct-a-delete-message-wildcarding-by-omission)
6. [Validate a message](#6-validate-a-message)
7. [Resolve dimensionGroupAttributes onto observations](#7-resolve-dimensiongroupattributes-onto-observations)
8. [Walk a metadata message into path:value pairs](#8-walk-a-metadata-message-into-pathvalue-pairs)
9. [Extract codelists from a structure message](#9-extract-codelists-from-a-structure-message)
10. [Tidy CSV vs normative SDMX-CSV](#10-tidy-csv-vs-normative-sdmx-csv)

## 1. Decode a data message to CSV

```bash
python3 scripts/flatten_data_message.py assets/samples/exr-time-series.json -o exr.csv
```

Output (one row per observation; dimensions in keyPosition order; DATASET/ACTION
prepended so multi-dataSet and Delete responses stay self-describing):

```csv
DATASET,ACTION,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,TIME_FORMAT,TITLE,OBS_STATUS
0,Merge,D,NZD,EUR,SP00,A,2013-01-18,1.5931,P1D,New Zealand dollar (NZD),A
...
```

Useful flags: `--labels --lang fr` (adds `*_LABEL` columns, resolves localized values
in French), `--format jsonl` (native JSON types — arrays and localized objects intact),
`--no-attributes`, `--annotations`, `--dataset N`, `--raw` (do not resolve omitted
attributes to defaults). For a pandas DataFrame:

```python
import pandas as pd, subprocess, io
out = subprocess.run(
    ["python3", "scripts/flatten_data_message.py", "msg.json"],
    capture_output=True, text=True, check=True)
df = pd.read_csv(io.StringIO(out.stdout))
```

## 2. Read a flat (AllDimensions) message

`dimensionAtObservation=AllDimensions` puts every multi-valued dimension at
observation level; observation keys then have several colon-joined slots
(`"0:1"` = first value of dim 1, second of dim 2, over
`structure.dimensions.observation` in array order):

```bash
python3 scripts/flatten_data_message.py assets/samples/exr-flat.json
```

Watch for: single-valued dimensions still sit at `dataSet` level (their value is
`values[0]`); observation arrays may carry an annotation-index tail
(exr-flat obs `"0:1"` is `[1.5925, 0, 0, 0]` = measure, TITLE, OBS_STATUS,
annotation 0). A flat dataSet may also reuse a structure declaring dimensions at
series level — keys then span series ++ observation dims combined
(constructed-sample-full dataSets 1–4).

## 3. Explain one observation array by hand

agri.json, observation `"0:0": [350.154, null, "2018-03-18T11:00:00"]`:

1. Key `0:0` over `dimensions.observation = [REF_AREA, TIME_PERIOD]` →
   REF_AREA `ASIKHM001`, TIME_PERIOD `2014` (ids of `values[0]` of each).
2. `measures.observation = [OBS_VALUE]` with **no `values` array** → position 0 is the
   literal measure: **350.154**.
3. `attributes.observation = [OBS_STATUS, EMBARGO_TIME]`:
   - OBS_STATUS has a `values` array → position 1 would be an index, but it is
     **explicit `null`** → no value reported. (OBS_STATUS also declares
     `default: "A"` — null is *not* omission, so whether "A" applies is the
     null-with-default spec gap; this skill reads it as "no value", noting the
     default exists.)
   - EMBARGO_TIME has no `values` → position 2 is the **literal**
     `2018-03-18T11:00:00`.
4. No further entries → no annotation indexes.

## 4. Author a Merge/Replace message from a table

Cheapest correct encoding: give **dimensions** their `values` arrays (mandatory —
dataSets can only reference them by index), and write **measures and attributes as
literals** by omitting their `values` arrays entirely — no index bookkeeping, no
attribute-array ordering traps beyond declaration order.

Input table:

| FREQ | REF_AREA | TIME_PERIOD | OBS_VALUE | OBS_STATUS |
|---|---|---|---|---|
| A | KH | 2024 | 350.2 | A |
| A | KH | 2025 | 389.4 | E |

```json
{
  "meta": {"id": "M1", "prepared": "2026-08-24T12:00:00Z",
           "sender": {"id": "MY_AGENCY"}, "contentLanguages": ["en"]},
  "data": {
    "structures": [{
      "links": [{
        "urn": "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=AG:CROPS(1.0.0)",
        "rel": "dataflow"
      }],
      "dimensions": {
        "dataSet": [
          {"id": "FREQ", "keyPosition": 0, "values": [{"id": "A"}]},
          {"id": "REF_AREA", "keyPosition": 1, "values": [{"id": "KH"}]}
        ],
        "observation": [
          {"id": "TIME_PERIOD", "keyPosition": 2,
           "values": [{"id": "2024"}, {"id": "2025"}]}
        ]
      },
      "measures": {"observation": [{"id": "OBS_VALUE",
                                    "format": {"dataType": "Double"}}]},
      "attributes": {"observation": [{"id": "OBS_STATUS",
                                      "relationship": {"observation": {}},
                                      "format": {"dataType": "String"}}]},
      "dataSets": [0]
    }],
    "dataSets": [{
      "structure": 0,
      "action": "Replace",
      "observations": {"0": [350.2, "A"], "1": [389.4, "E"]}
    }]
  }
}
```

Rules that make this valid: the **first link carries the URN** of what the data
belongs to (dataflow here); single-valued dimensions moved to `dataSet` level;
`measures` explicitly present (SDMX 3.x style); `relationship` is mandatory on data
attributes; every observation array is `[measures..., attributes...]` in declaration
order. Verify before shipping (recipe 6).

## 5. Construct a Delete message (wildcarding by omission)

Series/observation keys **never contain empty slots** (schema pattern
`^[0-9]+(:[0-9]+)*$`). Wildcards are expressed by **omitting** components; deletion
applies at the lowest level of detail provided. "Delete all observations of the RUB
series of ECB EXR":

```json
{
  "meta": {"id": "D1", "prepared": "2026-08-24T12:00:00Z", "sender": {"id": "ECB"}},
  "data": {
    "structures": [{
      "links": [{
        "urn": "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=ECB:EXR(1.0)",
        "rel": "dataflow"
      }],
      "dimensions": {
        "dataSet": [
          {"id": "FREQ", "keyPosition": 0, "values": [{"id": "D"}]},
          {"id": "CURRENCY_DENOM", "keyPosition": 2, "values": [{"id": "EUR"}]},
          {"id": "EXR_TYPE", "keyPosition": 3, "values": [{"id": "SP00"}]},
          {"id": "EXR_SUFFIX", "keyPosition": 4, "values": [{"id": "A"}]}
        ],
        "series": [
          {"id": "CURRENCY", "keyPosition": 1, "values": [{"id": "RUB"}]}
        ]
      },
      "measures": {"observation": []},
      "dataSets": [0]
    }],
    "dataSets": [{"structure": 0, "action": "Delete", "series": {"0": {}}}]
  }
}
```

The five series-key dimensions are present (fixing the series); **TIME_PERIOD and
`observations` are omitted** → the whole series is deleted. Equivalent encodings are
legal (e.g. all dims at dataSet level with an empty flat `observations`); a "delete
everything" dataSet omits all dimensions. To *replace* a series wholesale, bundle
this Delete dataSet with a Merge/Replace dataSet in the same message — one ACID
transaction, processed in order.

## 6. Validate a message

```bash
# tier 1 - stdlib semantic checks (index ranges, key arity, obs-array layout,
# DGA key width, actions, series/observations exclusivity)
python3 scripts/validate_message.py msg.json

# + tier 2 - the bundled normative JSON Schema (draft 2019-09).
# [format] matters: the schemas discriminate oneOf branches by date/date-time
# format, so format assertion must be on or every valid message fails.
uv run --with 'jsonschema[format]>=4.18' scripts/validate_message.py msg.json

# force a type, use another schema, or fail hard when jsonschema is missing
python3 scripts/validate_message.py msg.json --type data --schema my.json --strict
```

Tier 1 is deliberately stricter than the schema (the schema cannot see index ranges)
and looser where reality demands (Delete dataSets may carry empty arrays; short
arrays warn as possible `detail=` responses instead of erroring).

## 7. Resolve dimensionGroupAttributes onto observations

Automatic in the flatten script. By hand, for each `{key: array}` pair:

1. Split the key on `:`; zip with `dimensions.dataSet ++ series ++ observation`
   (presentation order, array order within each level). Non-empty, non-`~` slots
   constrain those dimensions to that value index.
2. The array is `[all dimensionGroup attributes] + [annotation indexes]` with the
   usual omission rules; `null` = this attribute is not attached at this combination.
3. An observation belongs to the group when its dimension indexes match every
   constrained slot; apply the non-null attribute values to it.

agri.json: key `"::1"` over [FREQ, REF_AREA, TIME_PERIOD] constrains TIME_PERIOD=1
(`2015`); its array `[["MAFF_Agricultural Statistics_2015", "Other sources"], null]`
attaches the multi-valued SOURCE to every 2015 observation and leaves SERIES_COMMENT
(whose keys are `"0:N:"` over FREQ+REF_AREA) alone.

## 8. Walk a metadata message into path:value pairs

Metadata messages nest reported attributes recursively (`attributes` inside
attributes). Flatten by path concatenation:

```python
import json

def walk(attrs, prefix=""):
    for a in attrs:
        path = f"{prefix}{a['id']}"
        if "value" in a:
            yield path, a["value"]          # scalar, localized dict, or array
        yield from walk(a.get("attributes") or [], path + ".")

msg = json.load(open("metadata-message-sample.json"))
for mset in msg["data"]["metadataSets"]:
    for target in mset["targets"]:          # SDMX URNs the metadata applies to
        for path, value in walk(mset["attributes"]):
            print(f"{target}\t{path}\t{value}")
```

Container nodes may legally carry no `value` (only children). Localized values are
`{lang: text}` objects — pick the best language match. See
`references/metadata-message.md`.

## 9. Extract codelists from a structure message

Each ItemScheme names its items array after the item type — `codes` for codelists,
`concepts`, `categories`, `agencies`, ... (see `references/structure-message.md`):

```python
import json
msg = json.load(open("structure-message.json"))
for cl in msg["data"].get("codelists", []):
    print(f"{cl['agencyID']}:{cl['id']}({cl.get('version', '1.0')})")
    for item in cl.get("codes") or cl.get("items") or []:
        label = item.get("names", {}).get("en") or item.get("name", "")
        print(f"  {item['id']}: {label}")
```

The `data` object of a structure message holds up to 37 artefact arrays
(`dataStructures`, `conceptSchemes`, `dataflows`, `dataConstraints`, ...) — the
authoritative list is the schema's `data.properties`, not the field guide's prose
(which is buggy); see `references/structure-message.md`. To map a DSD component to
its codelist, follow `localRepresentation.enumeration` (a codelist URN) on the
component, then find that codelist in `data.codelists`.

## 10. Tidy CSV vs normative SDMX-CSV

`flatten_data_message.py` emits **tidy CSV** (one column per component). Normative
**SDMX-CSV 2.0** is a different, standardised layout with lead columns:

| Column | How to derive from an SDMX-JSON message |
|---|---|
| `STRUCTURE` | kind of the first structure link: `dataflow` / `datastructure` / `dataprovision` |
| `STRUCTURE_ID` | from that link's URN: `ECB:EXR(1.0)` — agency:id(version) |
| `ACTION` | dataSet `action` initial: `I`/`A` (Merge → `A`ppend legacy), `R`eplace, `D`elete |

then one column per dimension (ids as values), measures, attributes; multi-values
joined per the SDMX-CSV spec. When a user asks for "SDMX-CSV", produce this layout —
the tidy output plus `structures[n].links[0].urn` and each dataSet's `action` carry
everything needed. For anything deeper (labels option, keys option), consult an
SDMX-CSV reference — it is a separate standard, out of this skill's scope.
