# pysdmx issues found while building py_xcore

Package: `pysdmx` **1.19.0** (PyPI, 2026-09-03), `github.com/bis-med-it/pysdmx`.
All file references are to the installed package (`pysdmx/…`). Normative
references are to the SDMX-JSON 2.0.0 schemas vendored in
[`../api/schemas/`](../api/schemas/) and to the payloads in
[`../api/examples/`](../api/examples/), which were captured verbatim from the
xcore QA service and validate against those schemas
(`tests/test_openapi_contract.py`).

**Entry ids are stable, not ordered**, following the convention of
`DEVIATIONS.md`. Each entry is written to be pasted into a GitHub issue.

| Id | Title | Kind | py_xcore today |
|---|---|---|---|
| P-01 | No SDMX-JSON data reader, in any version | gap | requests SDMX-CSV instead |
| P-02 | SDMX-JSON structure reader needs the `json` extra even with `validate=False` | bug | depends on `pysdmx[json]` |
| P-03 | Format detection trusts the `$schema` / `meta.schema` URL and cannot be overridden | bug | reads with `validate=False`; decodes availability itself |
| P-04 | Metadata attributes require `minOccurs`, `maxOccurs`, `isPresentational`; the schema requires only `conceptIdentity` | bug | drops `metadataStructures` before decoding |
| P-05 | Cube-region `values` must be objects; the normative string form is rejected and `timeRange` is dropped | bug | decodes availability itself |
| P-06 | SDMX-CSV reader rejects a header-only file (an empty result) | bug | builds the empty dataset from the schema |
| P-07 | No `Merge` action; CSV `M` maps to `Append` | gap | documents it |
| P-08 | `RestService` percent-encodes path segments and opens a client per request | improvement | own transport |
| P-09 | `pysdmx[data]` cannot install on CPython 3.14 | packaging | supports 3.11–3.13 |
| P-10 | `RegistryClient.get_dataflow_details` requires `/schema` | improvement | own `get_schema` |
| P-11 | `get_datasets` hoists dataset-level attributes by taking the first distinct value, without checking uniqueness | bug | attaches the schema itself; hoists only constant values |
| P-12 | SDMX-CSV 2.0 attribute-only rows are returned as observations | gap | documents it |

---

### P-01 — `read_sdmx` cannot read SDMX-JSON data messages, in any version · gap

**Reproduction** (offline):

```python
from pysdmx.io import read_sdmx

read_sdmx("docs/api/examples/data-flat.json")
```

**Observed:** `NotImplemented: Unsupported format: This flavour of SDMX-JSON is
not supported.` The dispatch table in `pysdmx/io/reader.py` (`read_sdmx`,
lines 67–197) has branches for `STRUCTURE_SDMX_JSON_*` and `REFMETA_SDMX_JSON_*`
only. `pysdmx/io/json/sdmxjson2/reader/` contains `structure.py` and
`metadata.py`; there is no data reader. `Format.DATA_SDMX_JSON_1_0_0`,
`DATA_SDMX_JSON_2_0_0` and `DATA_SDMX_JSON_2_1_0` exist in
`pysdmx/io/format.py` but only to populate `Accept` headers.

**Expected:** SDMX-JSON 2.0.0 data messages read into `PandasDataset`, as
SDMX-CSV and SDMX-ML already do. SDMX-JSON is the default data format of SDMX
3.0 services, and `RestService.data()` *requests* it by default
(`DataFormat.SDMX_JSON_2_0_0`), so today the default request produces bytes the
package cannot read.

**Impact on py_xcore:** data is requested as SDMX-CSV 2.0 instead. Once a
reader exists, `data_format=DataFormat.SDMX_JSON_2_0_0` will work with no other
client change, because `read_sdmx` detects the format itself.

### P-02 — the SDMX-JSON structure reader needs the `json` extra even with `validate=False` · bug

**Reproduction** (in an environment with `pysdmx` but without `jsonschema`):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

body = open("docs/api/examples/structure-dataflow.json", "rb").read()
read_sdmx(BytesIO(body), validate=False)
```

**Observed:** `ModuleNotFoundError: No module named 'jsonschema'`.
`pysdmx/io/json/sdmxjson2/reader/structure.py` imports
`pysdmx.io.json.sdmxjson2.reader.doc_validation`, which imports `jsonschema`
and `sdmxschemas` at module level (lines 8–22), before `validate` is looked at.

**Expected:** the docstring of `get_datasets` (`pysdmx/io/reader.py`) promises
the opposite: *"you can read it without installing the pysdmx[json] extra by
passing the parameter `validate=False`"*. Importing the validator lazily inside
`validate_sdmx_json` would make that true. `RegistryClient` already decodes the
same messages without `jsonschema` (`pysdmx/api/fmr/__init__.py`, `decode(…)`
at line 103).

**Impact on py_xcore:** the runtime dependency is `pysdmx[data,json]` although
validation is off by default.

### P-03 — format detection trusts the `$schema` / `meta.schema` URL and cannot be overridden · bug

**Reproduction 1 — a valid structure message is unreadable:**

```python
from pysdmx.io import read_sdmx

read_sdmx("docs/api/examples/availability-exact.json")
```

**Observed:** `NotImplemented: Unsupported format: This flavour of SDMX-JSON is
not supported.` The file is a structure message (`data.dataConstraints`) that
validates against the 2.0.0 structure schema. It carries no `$schema`, and its
`meta.schema` points at a *data* schema URL (a defect of the emitting service,
`D-32`). `pysdmx/io/input_processor.py` lines 135–153 decide the format by
searching those two strings for `…/sdmx-json-structure-schema.json` and give
up otherwise, without looking at the `data` keys.

**Reproduction 2 — validation runs against whichever version the message
claims:**

```python
import json
from io import BytesIO

from pysdmx.io import read_sdmx

doc = json.load(open("docs/api/examples/structure-dataflow.json"))
read_sdmx(BytesIO(json.dumps(doc).encode()), validate=True)  # fails
url = "https://json.sdmx.org/2.0.0/sdmx-json-structure-schema.json"
doc["$schema"] = url
doc["meta"]["schema"] = url
read_sdmx(BytesIO(json.dumps(doc).encode()), validate=True)  # passes
```

**Observed:** the first call fails with `Unevaluated properties are not allowed
('isFinal' was unexpected); $.meta: … ('server' was unexpected)`; the second
passes with the payload otherwise unchanged. The service declares 2.1 while
emitting 2.0.0 (`D-32`), so pysdmx validates a 2.0.0 message against the closed
2.1 schema. The same happens against a major public service:
`GET https://stats.bis.org/api/v2/structure/dataflow/BIS/WS_EER/1.0?references=descendants`
fails `validate=True` on a URN pattern and parses with `validate=False`.

**Expected:** structural detection (`data.dataflows`, `data.dataConstraints`,
`data.dataSets`, …) with the URL as a hint, and a way for the caller to state
the format or schema version (`read_sdmx(..., format=Format.…)`).

**Impact on py_xcore:** structures are read with `validate=False`; availability
messages are decoded by the client (see also P-05).

### P-04 — metadata attributes require `minOccurs`, `maxOccurs` and `isPresentational`; the schema requires only `conceptIdentity` · bug

**Reproduction** (offline):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

body = open("docs/api/examples/structure-references-all.json", "rb").read()
read_sdmx(BytesIO(body), validate=False)
```

**Observed:** `Invalid: Invalid message: The supplied file could not be read as
SDMX-JSON 2.0.0 or 2.1.0 structure message.`, caused by
`msgspec.ValidationError: Object missing required field 'isPresentational' - at
'$.data.metadataStructures[0].metadataStructureComponents.metadataAttributeList.metadataAttributes[0]'`.
`pysdmx/io/json/sdmxjson2/messages/msd.py` lines 37–46 declare `id`,
`conceptIdentity`, `minOccurs`, `maxOccurs` and `isPresentational` without
defaults.

**Expected:** the normative 2.0.0 structure schema lists `conceptIdentity` as
the only required property of `MetadataAttributeType`
(`sdmx-json-structure-schema-2.0.0.json` lines 4396–4401), and the payload
validates against it with zero errors. Defaults of `minOccurs=1`, `maxOccurs=1`,
`isPresentational=False` match the information model. Separately: one
undecodable artefact type sinks the whole message, including the dataflow,
DSD and codelists that decode fine on their own — decoding the arrays
independently would degrade gracefully.

**Impact on py_xcore:** a dataflow query with `references=descendants` (the
natural way to obtain DSD, codelists and concepts in one round trip) is
undecodable as served. The client removes `metadataStructures` from the payload
before handing it to pysdmx.

### P-05 — cube-region `values` must be objects; the normative string form is rejected and `timeRange` is dropped · bug

**Reproduction** (offline):

```python
import msgspec

from pysdmx.io.json.sdmxjson2.messages import JsonStructureMessage
from pysdmx.model import decoders

text = open("docs/api/examples/availability-exact.json", encoding="utf-8").read()
msgspec.json.Decoder(JsonStructureMessage, dec_hook=decoders).decode(text)
```

**Observed:** `msgspec.ValidationError: Expected 'object', got 'str' - at
'$.data.dataConstraints[0].cubeRegions[0].keyValues[1].values[0]'`. The payload
has `"values": ["ASIKHM020"]`. `pysdmx/io/json/sdmxjson2/messages/constraint.py`
line 30 models each value as `JsonValue` with a required `value: str`, i.e. the
object form only. The same file, lines 49–51, documents that `timeRange` and
other properties "are supported in the model but not by the FMR. Therefore,
they are ignored for now."

**Expected:** `CubeRegionKeyType.values` items are `SimpleComponentValueType`,
a `oneOf` of a plain string and a `{"value": …}` object
(`sdmx-json-structure-schema-2.0.0.json` lines 1214–1220 and 1444–1456). Both
forms must decode. `timeRange` is a first-class alternative to `values`
(`anyOf`, lines 1225–1236); dropping it silently loses the time coverage of
every availability result.

**Impact on py_xcore:** availability responses from a conforming service that
uses the string form cannot be read through pysdmx at all; the client decodes
them itself into a small `Availability` type. When both forms and `timeRange`
are modelled, the client can return pysdmx's `DataConstraint` instead.

### P-06 — the SDMX-CSV reader rejects a header-only file, which is how an empty result arrives · bug

**Reproduction** (offline):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

header = b"STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,UNIT_MEASURE,FREQ,TIME_PERIOD,OBS_VALUE,SOURCE\n"
read_sdmx(BytesIO(header))
```

**Observed:** `Invalid: Only SDMX-CSV 2.1 is allowed: Invalid SDMX-CSV 2.1 file.
Check the docs for the proper structure on content.` The same header followed
by one data row parses. Cause: `pysdmx/io/csv/sdmx21/reader/__init__.py` line 31
runs `df_csv.dropna(axis=1, how="all")`, which removes every column of a
zero-row frame, so the `STRUCTURE` / `STRUCTURE_ID` check at lines 34–42 fails
with a misleading message.

**Expected:** an empty `PandasDataset` carrying the header's columns (or an
empty sequence). A header-only body is what SDMX-REST services return for a
query that matches nothing, for `updatedAfter` in the future, and for an
`offset` past the last row — all routine in incremental pipelines.

**Impact on py_xcore:** the client detects a header-only body and builds the
empty, schema-typed dataset itself.

### P-07 — no `Merge` action; CSV `M` maps to `Append` · gap

**Reproduction** (offline):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

body = open("docs/api/examples/data.csv", "rb").read().replace(b"(1.0),I,", b"(1.0),M,")
read_sdmx(BytesIO(body)).data[0].action  # ActionType.Append
```

**Observed:** `pysdmx/model/dataset.py` defines `Append`, `Replace`, `Delete`,
`Information`. `pysdmx/io/csv/__csv_aux_reader.py` lines 32–39 accept `M` only
for SDMX-CSV 2.1 input and map it to `Append`.

**Expected:** an `ActionType.Merge` distinct from `Append` — SDMX 3.1 defines
`Merge` as an upsert and deprecates `Information` in its favour. Low priority;
recorded because the xcore service emits `Merge` / `M` on every `updatedAfter`
query (`D-52`), so incremental loads through pysdmx report `Append`.

**Impact on py_xcore:** documentation only — the action of an `updated_after`
result is described as informational.

### P-08 — `RestService` percent-encodes path segments and opens a client per request · improvement

**Reproduction** (source): `pysdmx/api/qb/service.py` lines 420–428,
`_sanitize_query`, replaces `[`, `]`, `:`, `+`, `*` and `,` throughout the URL
string returned by `get_url()`, path segments included; `__fetch` (lines
177–192) applies it and creates a new `httpx.Client` for every call, with no
way to supply one.

**Observed against a service that matches paths before decoding** (xcore,
`D-04`): `/data/dataflow/TN1/MILLED_RICE/%2A` → `400 Invalid SemVer Range:
%2A`, and the key `%2A.%2A.%2A` → `200` with zero observations where `*.*.*`
returns 97.

**Expected:** percent-encoding `*`, `~` and `,` is RFC 3986-legal but never
necessary in a path, and encoding is only needed for `+` (and arguably the
brackets) inside query values. Leaving path segments raw would be both simpler
and compatible with that class of servers. Independently, accepting an injected
`httpx.Client` (or reusing one) would give connection pooling, proxies,
certificates and testability.

**Impact on py_xcore:** the client ships its own thin transport (raw path,
`%2B` in the query, one pooled client, one retry for `D-35`). When `RestService`
leaves paths raw and takes an injected client, py_xcore can delegate to it.

### P-09 — `pysdmx[data]` cannot install on CPython 3.14 · packaging

**Reproduction:** `uv pip install --only-binary :all: "pysdmx[data]"` on a
CPython 3.14 interpreter resolves to `pysdmx 1.10.1`; pinning
`pysdmx==1.19.0` with `numpy==2.2.6` is unsatisfiable with wheels only.

**Observed:** the distribution metadata declares
`numpy (>=2.1.0,<2.3) ; python_version >= "3.10" and extra == "data"` while
also declaring `pyarrow (>=22.0,<25.0) ; python_version >= "3.14" and extra ==
"data"`. numpy 2.2.x publishes no CPython 3.14 wheels; 2.3 is the first release
that does. The pyarrow marker shows 3.14 was intended.

**Expected:** allow `numpy>=2.3` (at least for `python_version >= "3.14"`).

**Impact on py_xcore:** the package supports Python 3.11–3.13. 3.14 is
re-added to `requires-python` and CI when this is fixed.

### P-10 — `RegistryClient.get_dataflow_details` requires `/schema` · improvement

**Reproduction** (live, read-only):

```python
from pysdmx.api.fmr import RegistryClient

rc = RegistryClient("https://idpms-qa.worldbank.org/disseminate/sdmx")
rc.get_dataflows("TN1")  # works
rc.get_data_structures("TN1")  # works
rc.get_codes("TN1", "CL_PROVINCES")  # works
rc.get_dataflow_details("TN1", "MILLED_RICE", "1.0")  # InternalError
```

**Observed:** `InternalError: Service error 501 … /schema/dataflow/TN1/MILLED_RICE/1.0/`.
The service does not implement `/schema` (`D-01`), which SDMX-REST makes
optional in practice — several services do not offer it.

**Expected:** fall back to
`/structure/dataflow/{agency}/{id}/{version}?references=descendants` and
`DataStructureDefinition.to_schema()` when `/schema` answers `501`; the result
is the same `Schema`, as py_xcore's `get_schema` demonstrates.

**Impact on py_xcore:** the client derives the schema from the structure query
itself.

### P-11 — `get_datasets` hoists dataset-level attributes by taking the first distinct value, without checking uniqueness · bug

**Reproduction** (offline):

```python
import json
from io import BytesIO

from pysdmx.io import get_datasets

doc = json.load(open("docs/api/examples/structure-references-all.json"))
doc["data"].pop("metadataStructures")  # P-04
dataset = get_datasets(
    BytesIO(open("docs/api/examples/data.csv", "rb").read()),
    BytesIO(json.dumps(doc).encode()),
    validate=False,
)[0]
dataset.attributes  # {'SOURCE': 'MAFF_Agricultural Statistics_2017'}
"SOURCE" in dataset.data.columns  # False
```

**Observed:** `data.csv` carries four distinct `SOURCE` values, one per year,
while the DSD attaches `SOURCE` at dataflow level (`D-53`).
`pysdmx/io/reader.py` lines 229–252 (`__manage_dataset_level_attributes`) take
`dataset.data[att.id].unique().tolist()[0]`, store it in `attributes` and delete
the column. Three of the four values are gone, with no warning and nothing in
the result to show it.

**Expected:** hoist only when the column holds one distinct value; otherwise
keep the column (the data is right, the DSD is not) or raise. Either is
detectable; silent truncation is not.

**Impact on py_xcore:** the client reads the data with `read_sdmx`, attaches
the schema with ``dataset.structure = schema``, and hoists constant columns
itself; a column whose values vary stays in the frame and is logged.

### P-12 — SDMX-CSV 2.0 attribute-only rows are returned as observations · gap

**Reproduction** (live, read-only):

```python
from io import BytesIO

import httpx
from pysdmx.io import read_sdmx

url = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_EER/1.0/D.N.B.AT?lastNObservations=2"
accept = "application/vnd.sdmx.data+csv;version=2.0.0"
body = httpx.get(url, headers={"Accept": accept}).content
dataset = read_sdmx(BytesIO(body)).data[0]
dataset.data.shape  # (3, 13)
```

**Observed:** the service returns three rows for two observations:

```
STRUCTURE,STRUCTURE_ID,ACTION,FREQ,EER_TYPE,EER_BASKET,REF_AREA,TIME_PERIOD,OBS_VALUE,TIME_FORMAT,COLLECTION,TITLE_TS,UNIT_MEASURE,OBS_STATUS,OBS_CONF,OBS_PRE_BREAK
dataflow,BIS:WS_EER(1.0),I,,N,B,AT,,,,,,882,,,
dataflow,BIS:WS_EER(1.0),I,D,N,B,AT,2026-08-31,102.2,,A,Austria - Nominal - Broad (64 economies),,A,F,
dataflow,BIS:WS_EER(1.0),I,D,N,B,AT,2026-09-01,102.24,,A,Austria - Nominal - Broad (64 economies),,A,F,
```

The first row carries only the `UNIT_MEASURE` attribute for the sibling group;
`FREQ`, `TIME_PERIOD` and `OBS_VALUE` are empty. pysdmx keeps it as a data row
with empty values.

**Expected:** SDMX-CSV 2.0 allows rows that carry attributes at group, series
or dataset level and no measure. A reader should fold them into the
observations they qualify, or expose them separately, rather than present them
as observations.

**Impact on py_xcore:** documented in `get_data`. Such rows have an empty
`TIME_PERIOD` (`""`) and a measure that is `""` when the DSD types it as a
string (BIS does) and null when it is numeric; callers on conforming services
filter on a non-empty `TIME_PERIOD` until this is fixed.

Related, not a pysdmx defect: BIS emits the time dimension under a
non-normative `timeDimensions` key (the 2.0.0 schema defines `timeDimension`,
singular), which pysdmx does not read, so a schema derived from BIS's DSD has no
`TIME_PERIOD` component. A tolerant reader would accept both spellings.
