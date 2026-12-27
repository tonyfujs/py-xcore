# pysdmx issues found while building py_xcore

Package: `pysdmx` **1.23.0** (PyPI, 2026-11-20), `github.com/bis-med-it/pysdmx`.
The register was first written against 1.19.0 and re-checked against 1.23.0 on
2026-11-24: every offline reproduction was run again. The ones that need a live
service (P-10, P-12, and the BIS line of P-03) were checked against the source
they describe instead. An entry pysdmx has fixed keeps its id and says which
release fixed it.

All file references are to the installed package (`pysdmx/…`) at 1.23.0, unless
an entry says it describes 1.19.0. Normative
references are to the SDMX-JSON 2.0.0 schemas vendored in
[`../api/schemas/`](../api/schemas/) and to the payloads in
[`../api/examples/`](../api/examples/), which were captured verbatim from the
xcore QA service and validate against those schemas
(`tests/test_openapi_contract.py`).

**Entry ids are stable, not ordered**, following the convention of
`DEVIATIONS.md`. Each entry is written to be pasted into a GitHub issue.

| Id | Title | Kind | At 1.23.0 | py_xcore today |
|---|---|---|---|---|
| P-01 | No SDMX-JSON data reader, in any version | gap | open | requests SDMX-CSV instead |
| P-02 | SDMX-JSON structure reader needs the `json` extra even with `validate=False` | bug | **fixed in 1.22.0** | keeps `pysdmx[json]`, which `validate=True` needs |
| P-03 | Format detection trusts the `$schema` / `meta.schema` URL and cannot be overridden | bug | open | reads with `validate=False`; reads availability with the format's own reader |
| P-04 | Metadata attributes require `minOccurs`, `maxOccurs`, `isPresentational`; the schema requires only `conceptIdentity` | bug | open | drops `metadataStructures` before decoding |
| P-05 | Cube-region `values` must be objects; the normative string form is rejected and `timeRange` is dropped | bug | **mostly fixed in 1.22.0** | returns pysdmx's `AvailabilityConstraint` |
| P-06 | SDMX-CSV reader rejects a header-only file (an empty result) | bug | open | builds the empty dataset from the schema |
| P-07 | No `Merge` action; CSV `M` maps to `Append` | gap | open | documents it |
| P-08 | `RestService` percent-encodes path segments and opens a client per request | improvement | open | own transport |
| P-09 | `pysdmx[data]` cannot install on CPython 3.14 | packaging | **fixed in 1.20.0** | supports 3.14 |
| P-21 | `pysdmx[data]` cannot install on CPython 3.15 | packaging | open | stops `requires-python` below 3.15 |
| P-10 | `RegistryClient.get_dataflow_details` requires `/schema` | improvement | open | own `get_schema` |
| P-11 | `get_datasets` hoists dataset-level attributes by taking the first distinct value, without checking uniqueness | bug | open | attaches the schema itself; hoists only constant values |
| P-12 | SDMX-CSV 2.0 attribute-only rows are returned as observations | gap | open | documents it |
| P-13 | The SDMX-JSON writer emits `"groups": []` for a DSD without groups, which the schema forbids | bug | open | drops the empty list |
| P-14 | `Header()` defaults are evaluated once, at import | bug | **fixed in 1.21.0** | workaround retired |
| P-15 | `write_sdmx` refuses a tuple, and silently drops an artefact it cannot serialise | bug | **half fixed in 1.20.0** | counts what was written |
| P-16 | The SDMX-JSON writer emits `name` but never `names`, so the language of every name is lost | gap | open | `XcoreClient` fills in `names` |
| P-17 | The DSD writer ignores `Component.local_codes`; only `local_enum_ref` reaches the message | bug | open | refuses such a component |
| P-18 | A DSD read from a message whose concepts carry no URN cannot be written back | bug | open | documents it |
| P-19 | `MaintainableArtefact` is not exported from `pysdmx.model` | improvement | open | imports it from `pysdmx.model.__base` |
| P-20 | The SDMX-CSV readers accept only `,` as the field separator and `.` as the decimal separator | gap | open | asks for data in English (`Accept-Language: en`) |
| P-22 | A malformed SDMX-CSV body raises `pandas.errors.ParserError`, not a pysdmx error | bug | open | converts it to `Invalid`, so it surfaces as `ServiceInternalError` |
| P-23 | One unnamed dataflow prevents reading the entire list | improvement | open | uses the id as a fallback name in the xcore profile |

---

### P-01 — `read_sdmx` cannot read SDMX-JSON data messages, in any version · gap

**Reproduction** (offline):

```python
from pysdmx.io import read_sdmx

read_sdmx("docs/api/examples/data-flat.json")
```

**Observed:** `NotImplemented: Unsupported format: This flavour of SDMX-JSON is
not supported.` The dispatch table in `pysdmx/io/reader.py` (`read_sdmx`,
lines 33–229) has branches for `STRUCTURE_SDMX_JSON_*` and `REFMETA_SDMX_JSON_*`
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

### P-02 — the SDMX-JSON structure reader needs the `json` extra even with `validate=False` · bug · fixed in 1.22.0

**Reproduction** (in an environment with `pysdmx` but without `jsonschema`):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

body = open("docs/api/examples/structure-dataflow.json", "rb").read()
read_sdmx(BytesIO(body), validate=False)
```

**Observed (1.19.0):** `ModuleNotFoundError: No module named 'jsonschema'`.
`pysdmx/io/json/sdmxjson2/reader/structure.py` imports
`pysdmx.io.json.sdmxjson2.reader.doc_validation`, which imports `jsonschema`
and `sdmxschemas` at module level (lines 8–22), before `validate` is looked at.

**Expected:** the docstring of `get_datasets` (`pysdmx/io/reader.py`) promises
the opposite: *"you can read it without installing the pysdmx[json] extra by
passing the parameter `validate=False`"*. Importing the validator lazily inside
`validate_sdmx_json` would make that true. `RegistryClient` already decodes the
same messages without `jsonschema` (`pysdmx/api/fmr/__init__.py`, `decode(…)`
at line 103).

**Fixed in 1.22.0:** the reader imports the validator inside `if validate:`
(`reader/structure.py` lines 22–27), and the reproduction returns the dataflow
in an environment without `jsonschema`. With `validate=True` and no extra,
pysdmx raises an `ImportError` naming the extra.

**Impact on py_xcore:** none any more. The runtime dependency stays
`pysdmx[data,json]`, for a different reason: `validate=True` is part of the
client's public API and needs the extra.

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
`D-32`). `pysdmx/io/input_processor.py` lines 151–169 decide the format by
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

Since 1.22.0 validation reads the top-level `$schema` when `meta.schema` is
absent, and raises `Invalid` when neither names a schema pysdmx knows. Neither
changes the two reproductions: detection still looks at the URL alone, and
`meta.schema` still wins when present.

**Expected:** structural detection (`data.dataflows`, `data.dataConstraints`,
`data.dataSets`, …) with the URL as a hint, and a way for the caller to state
the format or schema version (`read_sdmx(..., format=Format.…)`).

**Impact on py_xcore:** structures are read with `validate=False`. Availability
messages are not read with `read_sdmx` at all: the client calls
`pysdmx.io.json.sdmxjson2.reader.structure.read`, the reader `read_sdmx` would
dispatch to if it recognised the message (`_decode.read_availability`).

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
`pysdmx/io/json/sdmxjson2/messages/msd.py` lines 39–47 declare `id`,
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

### P-05 — cube-region `values` must be objects; the normative string form is rejected and `timeRange` is dropped · bug · mostly fixed in 1.22.0

**Reproduction** (offline):

```python
import msgspec

from pysdmx.io.json.sdmxjson2.messages import JsonStructureMessage
from pysdmx.model import decoders

text = open("docs/api/examples/availability-exact.json", encoding="utf-8").read()
msgspec.json.Decoder(JsonStructureMessage, dec_hook=decoders).decode(text)
```

**Observed (1.19.0):** `msgspec.ValidationError: Expected 'object', got 'str' - at
'$.data.dataConstraints[0].cubeRegions[0].keyValues[1].values[0]'`. The payload
has `"values": ["ASIKHM020"]`. `pysdmx/io/json/sdmxjson2/messages/constraint.py`
modelled each value as `JsonValue` with a required `value: str`, i.e. the
object form only, and documented that `timeRange` and other properties "are
supported in the model but not by the FMR. Therefore, they are ignored for
now."

**Expected:** `CubeRegionKeyType.values` items are `SimpleComponentValueType`,
a `oneOf` of a plain string and a `{"value": …}` object
(`sdmx-json-structure-schema-2.0.0.json` lines 1214–1220 and 1444–1456). Both
forms must decode. `timeRange` is a first-class alternative to `values`
(`anyOf`, lines 1225–1236); dropping it silently loses the time coverage of
every availability result.

**At 1.23.0:** the reproduction decodes. 1.20.0 modelled `timeRange`
(`CubeKeyValue.time_range`, a `CubeTimeRange`) and added
`AvailabilityConstraint`, which a constraint with `role: "Actual"` becomes;
1.22.0 accepted plain-string values (`constraint.py` line 119). Calling
`to_model()` on the decoded message gives an `AvailabilityConstraint` attached
to `Dataflow=TN1:MILLED_RICE(1.0)`, with `obs_count == 97`, the 26 `REF_AREA`
values and the `TIME_PERIOD` range. `availability-empty.json` decodes the same
way, with `obs_count == 0`.

What is left:

- `read_sdmx` still cannot reach that decoder for this file, because of P-03:
  the message names a data schema (`D-32`). The SDMX-JSON structure reader,
  called directly, returns the constraint through
  `get_availability_constraints()`.
- `include` and `removePrefix` on a key value are still ignored
  (`constraint.py` lines 123–124).

**Impact on py_xcore:** none any more. `get_availability` returns pysdmx's
`AvailabilityConstraint`, and the client's own decoder and `Availability` type
are gone. What the xcore profile still does to the message before pysdmx reads
it answers the service, not pysdmx (`D-41`, `D-42`, `D-49`).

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
zero-row frame, so the `STRUCTURE` / `STRUCTURE_ID` check at lines 34–43 fails
with a misleading message. 1.20.0 stopped rejecting empty data and
reference-metadata messages in `read_sdmx`; SDMX-CSV fails before it gets that
far.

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
`Information`. `pysdmx/io/csv/__csv_aux_reader.py` lines 100–107 accept `M` only
for SDMX-CSV 2.1 input and map it to `Append`.

**Expected:** an `ActionType.Merge` distinct from `Append` — SDMX 3.1 defines
`Merge` as an upsert and deprecates `Information` in its favour. Low priority;
recorded because the xcore service emits `Merge` / `M` on every `updatedAfter`
query (`D-52`), so incremental loads through pysdmx report `Append`.

**Impact on py_xcore:** documentation only — the action of an `updated_after`
result is described as informational.

### P-08 — `RestService` percent-encodes path segments and opens a client per request · improvement

**Reproduction** (source): `pysdmx/api/qb/service.py` lines 441–449,
`_sanitize_query`, replaces `[`, `]`, `:`, `+`, `*` and `,` throughout the URL
string returned by `get_url()`, path segments included; `_fetch` (lines
189–204) applies it and creates a new `httpx.Client` for every call, with no
way to supply one.

1.23.0 added a `token` argument (sent as `Authorization: Bearer`) and
`LenientRestService`, which tolerates gzip bodies without a `Content-Encoding`
header and follows Eurostat's asynchronous extractions. Neither touches path
encoding or client creation: the lenient services call the same
`_sanitize_query` and open a client per request too.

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

### P-09 — `pysdmx[data]` cannot install on CPython 3.14 · packaging · fixed in 1.20.0

**Reproduction:** `uv pip install --only-binary :all: "pysdmx[data]"` on a
CPython 3.14 interpreter resolves to `pysdmx 1.10.1`; pinning
`pysdmx==1.19.0` with `numpy==2.2.6` is unsatisfiable with wheels only.

**Observed (1.19.0):** the distribution metadata declares
`numpy (>=2.1.0,<2.3) ; python_version >= "3.10" and extra == "data"` while
also declaring `pyarrow (>=22.0,<25.0) ; python_version >= "3.14" and extra ==
"data"`. numpy 2.2.x publishes no CPython 3.14 wheels; 2.3 is the first release
that does. The pyarrow marker shows 3.14 was intended.

**Expected:** allow `numpy>=2.3` (at least for `python_version >= "3.14"`).

**Fixed in 1.20.0:** the `data` extra is now `pandas>=2.1.4` and
`pyarrow>=14.0,<26.0`, with no numpy constraint. py_xcore's lock resolves for
CPython 3.14 with numpy 2.5, and its unit suite passes there.

**Impact on py_xcore:** none any more; the package supports Python 3.14. P-21
is the same limit one CPython release later.

### P-21 — `pysdmx[data]` cannot install on CPython 3.15 · packaging

Checked against 1.23.0 and 1.24.0 (PyPI, 2026-12-11) on 2026-12-18.

**Reproduction** (needs the package index, not a 3.15 interpreter):

```bash
echo "pysdmx[data]>=1.20" | uv pip compile - --python-version 3.15 --only-binary :all:
# No solution found: pyarrow>=14.0.0,<=25.0.1 has no usable wheels, and
# pysdmx[data]>=1.20.0 depends on pyarrow>=14.0,<26.0
```

Two variations of that command do resolve, and neither is an installation.
With `pysdmx[data]` and no `>=1.20`, the resolver falls back to
`pysdmx 1.10.1`, as it did for 3.14 in P-09. With `>=1.20` kept and
`--only-binary :all:` dropped, it selects `pyarrow 25.0.1`, which an installer
on 3.15 then has to build from source; that build is the long error a user
sees. The result is the same for Linux, Windows and macOS
(`--python-platform`).

**Observed:** the `data` extra is declared as `pyarrow<26.0,>=14.0`. pyarrow
25.0.1 publishes wheels for CPython 3.10 to 3.14. 26.0.0 (2026-10-09) is the
first release with `cp315` wheels, and the bound excludes it. pandas 3.1.2 and
numpy 2.5.5, the rest of the extra, do resolve from wheels for 3.15.

**Expected:** admit `pyarrow>=26` (at least for `python_version >= "3.15"`),
as 1.20.0 did for numpy and 3.14.

**Impact on py_xcore:** `requires-python` is `>=3.11,<3.15`, so an installer on
3.15 refuses the package in one line instead of starting that build. Release
0.7.0 declared `>=3.11` and did not install there. `make python-next` resolves
the runtime dependencies for 3.15 on Linux, Windows and macOS every week
(`upstream-drift.yml`) and goes red on the day all three resolve. Then: move the bound in `pyproject.toml` to
`<3.16`, add 3.15 to the classifiers and to the test matrix in `ci.yml`, run
`uv lock`, raise the pysdmx floor to the release that lifted the limit, and
mark this entry fixed.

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
`pysdmx/io/reader.py` lines 280–303 (`__manage_dataset_level_attributes`) take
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

### P-13 — the SDMX-JSON writer emits `"groups": []` for a DSD without groups, which the schema forbids · bug

**Reproduction** (offline):

```python
import json

from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import (
    Component,
    Components,
    DataStructureDefinition,
    ItemReference,
    Role,
)

concept = ItemReference(
    sdmx_type="Concept", agency="A", id="CS", version="1.0", item_id="REF_AREA"
)
dsd = DataStructureDefinition(
    id="DSD",
    agency="A",
    name="A DSD",
    components=Components(
        [
            Component(
                id="REF_AREA", required=True, role=Role.DIMENSION, concept=concept
            ),
        ]
    ),
)
body = json.loads(write_sdmx([dsd], Format.STRUCTURE_SDMX_JSON_2_0_0))
body["data"]["dataStructures"][0]["dataStructureComponents"]["groups"]  # []
```

**Observed:** a DSD whose `groups` is `None` is written with `"groups": []`.
SDMX-JSON 2.0.0 gives `DataStructureComponentsType.groups` `minItems: 1`
(`docs/api/schemas/sdmx-json-structure-schema-2.0.0.json`), so the message
fails validation against the schema it names in `meta.schema`.

**Expected:** omit `groups` when there are none, as the writer already does for
every other optional array.

**Impact on py_xcore:** the client deletes an empty `groups` before submitting
(`_encode.structure_message`).

### P-14 — `Header()` defaults are evaluated once, at import · bug · fixed in 1.21.0

**Reproduction** (offline):

```python
from pysdmx.model.message import Header

Header().id == Header().id  # True at 1.19.0, False at 1.23.0
Header().prepared == Header().prepared  # True at 1.19.0, False at 1.23.0
```

**Observed (1.19.0):** `pysdmx/model/message.py` lines 101 and 103 declare
`id: str = str(uuid.uuid4())` and `prepared: datetime = datetime.now(timezone.utc)`
as plain field defaults, computed once when the module is imported. Every
message written with a default header in one process shares one id and one
preparation time, however far apart the messages are written. `write_sdmx` uses
a default header when none is passed.

**Expected:** per-instance defaults (a `default_factory`), so that each header
gets a fresh id and the time it was built.

**Fixed in 1.21.0:** both fields use a `default_factory`
(`pysdmx/model/message.py` lines 103–107).

**Impact on py_xcore:** none any more. `_encode.structure_message` states only
the header's sender and leaves the id and the time to pysdmx.

### P-15 — `write_sdmx` refuses a tuple, and silently drops an artefact it cannot serialise · bug · half fixed in 1.20.0

**Reproduction** (offline):

```python
import json

from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import Code, Codelist, MetadataReport

codelist = Codelist(id="CL_X", agency="A", name="X", items=[Code(id="A", name="Alpha")])
write_sdmx((codelist,), Format.STRUCTURE_SDMX_JSON_2_0_0)
# 1.19.0: Invalid: Only maintainable artefacts can be written to structure
# formats. 1.23.0: the message, as for a list.

report = MetadataReport(
    id="R",
    agency="A",
    targets=[],
    attributes=[],
    metadataflow="urn:sdmx:org.sdmx.infomodel.metadatastructure.Metadataflow=A:MDF(1.0)",
)
body = json.loads(write_sdmx([codelist, report], Format.STRUCTURE_SDMX_JSON_2_0_0))
{key: len(items) for key, items in body["data"].items()}  # {'codelists': 1}
```

**Observed:** two defects in one call path.

- **Fixed in 1.20.0.** At 1.19.0, `pysdmx/io/writer.py` wrapped anything that
  was not a `list` in a new list, so a tuple of codelists became a list holding
  one tuple, and the "maintainable artefacts" check blamed the artefacts. Line
  143 now tests for a `Sequence`.
- **Still open.** `MetadataReport` passes the check on line 147, because it is
  a `MaintainableArtefact`, but `JsonStructures.from_model`
  (`pysdmx/io/json/sdmxjson2/messages/structure.py`, from line 173) gathers
  artefacts through a fixed list of `get_*` getters, none of which returns it.
  Two artefacts go in, one comes out, and nothing says so.

**Expected:** raise for an artefact the format cannot carry, rather than drop
it.

**Impact on py_xcore:** the client passes the artefacts as given, and raises
`ValueError` when the message holds fewer artefacts than it was given
(`_encode.structure_message`).

### P-16 — the SDMX-JSON writer emits `name` but never `names`, so the language of every name is lost · gap

**Reproduction** (offline):

```python
import json

from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import Code, Codelist

codelist = Codelist(
    id="CL_X", agency="A", name="Areas", items=[Code(id="X", name="Area X")]
)
json.loads(write_sdmx([codelist], Format.STRUCTURE_SDMX_JSON_2_0_0))["data"][
    "codelists"
][0]
# {'agencyID': 'A', 'id': 'CL_X', 'name': 'Areas', 'version': '1.0',
#  'codes': [{'id': 'X', 'name': 'Area X'}]}
```

**Observed:** SDMX-JSON 2.0.0 carries a name twice: `name`, one string in the
reader's best-matching language (`localisedBestMatchText`), and `names`, an
object keyed by language code holding every translation (`localisedText`).
Descriptions work the same way. The pysdmx model holds one `name: str` with no
language, so the writer emits `name` only, and on reading, every translation but
one is discarded.

**Expected:** a model that keeps names per language; failing that, a writer
that also emits `names`, filed under the header's content language. A message
sent to a registry is where the language of a name matters most.

**Impact on py_xcore:** `XcoreClient` copies each `name` into `names`, and
each `description` into `descriptions`, under `en`, which reproduces the
request bodies proven on xcore (`_encode.add_localised_text`).

### P-17 — the DSD writer ignores `Component.local_codes`; only `local_enum_ref` reaches the message · bug

**Reproduction** (offline):

```python
import json

from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import (
    Code,
    Codelist,
    Component,
    Components,
    DataStructureDefinition,
    ItemReference,
    Role,
)

areas = Codelist(
    id="CL_AREA", agency="A", name="Areas", items=[Code(id="X", name="Area X")]
)
concept = ItemReference(
    sdmx_type="Concept", agency="A", id="CS", version="1.0", item_id="REF_AREA"
)
dsd = DataStructureDefinition(
    id="DSD",
    agency="A",
    name="A DSD",
    components=Components(
        [
            Component(
                id="REF_AREA",
                required=True,
                role=Role.DIMENSION,
                concept=concept,
                local_codes=areas,
            ),
        ]
    ),
)
body = json.loads(write_sdmx([dsd], Format.STRUCTURE_SDMX_JSON_2_0_0))
body["data"]["dataStructures"][0]["dataStructureComponents"]["dimensionList"][
    "dimensions"
][0]
# {'id': 'REF_AREA', 'conceptIdentity': 'urn:...Concept=A:CS(1.0).REF_AREA'}
```

**Observed:** the dimension is written with no `localRepresentation`: a coded
dimension becomes an uncoded one, with no error.
`pysdmx/io/json/sdmxjson2/messages/dsd.py` lines 108–116
(`_get_json_representation`) read `comp.local_enum_ref` only. A DSD read from a
message has both fields set, so a round trip works; a DSD built in Python with
the natural `local_codes=codelist` does not.

**Expected:** derive the enumeration from `local_codes` when `local_enum_ref`
is absent (a `Codelist`, `ValueList` or `Hierarchy` knows its own URN), or
refuse the component.

**Impact on py_xcore:** the client refuses to submit a DSD with such a
component, naming the component and the codelist whose URN to set
(`_encode.structure_message`).

### P-18 — a DSD read from a message whose concepts carry no URN cannot be written back · bug

**Reproduction** (offline):

```python
from io import BytesIO

from pysdmx.io import read_sdmx, write_sdmx
from pysdmx.io.format import Format

path = "docs/api/examples/publish/workflow-dataset-structures-sdmx-json-2.0.0.json"
text = open(path, encoding="utf-8").read().replace("{sandbox}", "A")
message = read_sdmx(BytesIO(text.encode()), validate=False)
write_sdmx(list(message.structures), Format.STRUCTURE_SDMX_JSON_2_0_0)
# Invalid: Missing concept reference: The full reference to the concept must be
# available but could not be found. ...
```

**Observed:** the message is valid SDMX-JSON 2.0.0, and each dimension's
`conceptIdentity` is a full URN. The reader resolves that URN to the `Concept`
object in the message's own concept scheme; the concept, as written in the
message, has no `urn` field, so the reference is lost. The writer
(`pysdmx/io/json/sdmxjson2/messages/dsd.py` lines 85–107,
`_get_concept_reference`) needs either an `ItemReference` or a concept with a
`urn`, and raises. A DSD read from xcore's own responses round-trips, because
xcore writes every concept's URN.

**Expected:** a reader that keeps the reference it resolved (set the concept's
`urn` from the `conceptIdentity` it matched), so that read-then-write
reproduces any valid message.

**Impact on py_xcore:** documented in the user guide. A DSD read from such a
file must have its components rebuilt with `ItemReference` concepts before it
can be submitted.

### P-19 — `MaintainableArtefact` is not exported from `pysdmx.model` · improvement

**Reproduction** (offline):

```python
from pysdmx.model import MaintainableArtefact
# ImportError: cannot import name 'MaintainableArtefact' from 'pysdmx.model'
```

**Observed:** the class every artefact of a structure message derives from, and
the one `write_sdmx` checks against (`pysdmx/io/writer.py` line 147), lives in
`pysdmx.model.__base` and is absent from `pysdmx.model.__all__`. A typed caller
that accepts "any artefact that can be written" has to import it from a private
module.

**Expected:** export it from `pysdmx.model`, as `ItemReference` and the other
base types already are.

**Impact on py_xcore:** the client imports it from `pysdmx.model.__base`, which
any pysdmx release may move.

### P-20 — the SDMX-CSV readers accept only `,` as the field separator and `.` as the decimal separator · gap

**Reproduction** (offline):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

comma = (
    b"STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
    b"dataflow,TN1:MILLED_RICE(1.0),I,KH,2017,5.5\n"
)
read_sdmx(BytesIO(comma)).data  # one dataset, one row

semicolon = comma.replace(b",", b";").replace(b"5.5", b"5,5")
read_sdmx(BytesIO(semicolon))
# Invalid: Validation Error: Cannot parse input as SDMX.
```

**Observed:** the second message is valid SDMX-CSV 2.0.0 and is refused before
any reader runs. Format detection (`pysdmx/io/input_processor.py`,
`__check_csv`) takes a text for SDMX-CSV only when `csv.Sniffer` finds `,` as
its delimiter, and `__get_sdmx_csv_flavour` splits the header row on `,` to
look for `STRUCTURE`. The readers themselves have the same limit:
`read_csv_chunks` (`pysdmx/io/csv/__csv_aux_reader.py`) calls `pd.read_csv`
with no `sep` and no `decimal`, so a reader handed such a file directly would
see one column.

**Expected:** the SDMX-CSV 2.0.0 field guide makes both separators depend on
the reader's locale. "It is recommended for implementers to provide SDMX-CSV
messages according to the locale of the user (e.g. as indicated in the http
Accept-Language header)"; `;` "is acceptable as separator", and "the separator
used in a message can be determined by retrieving the character that follows
the fixed first column header term STRUCTURE". Its Example 4 (`Accept-Language:
fr-FR, en;q=0.7`) transforms "the field separator from comma (,) to semicolon
(;), and the decimal separator from dot (.) to comma (,)". A reader should
take the separator from the header row, and read numbers with `,` decimals
when the separator is `;`, or let the caller state both.

**Observed against a service that localises** (xcore QA, 2026-11-27): the same
request for `WB.DEC:DF_WDI_LABOR(1.0)` returns
`…,"A","2000",12.23906434` with no `Accept-Language` (or `en`), and
`…;"A";"2000";12,23906434` when the header leads with `fr`, `de`, `es` or
`it`, under the same media type.

**Impact on py_xcore:** `get_data` sends `Accept-Language: en` on every data
request, over whatever the caller's HTTP client sends by default. Without it,
a client built on an `httpx.Client` with a European `Accept-Language` (or
behind a proxy that adds one) fails every `get_data` with "Cannot parse input
as SDMX".

### P-22 — a malformed SDMX-CSV body raises `pandas.errors.ParserError`, not a pysdmx error · bug

**Reproduction** (offline, 1.23.0):

```python
from io import BytesIO

from pysdmx.io import read_sdmx

body = (
    b"STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
    b"dataflow,TN1:MILLED_RICE(1.0),I,KH,2017,5.5\n"
    b"dataflow,TN1:MILLED_RICE(1.0),I,KH,2018,5.5,a,b\n"
)
read_sdmx(BytesIO(body))
# pandas.errors.ParserError: Error tokenizing data. C error: Expected 6
# fields in line 3, saw 8
```

**Observed:** the body passes format detection, and `pd.read_csv` then fails
on the row that has more fields than the header. Nothing between the reader and
the caller converts the exception, so `read_sdmx` raises an error from outside
`pysdmx.errors`.

**Expected:** `pysdmx.errors.Invalid`, as for every other input the readers
cannot parse. A caller that catches `PysdmxError` around `read_sdmx` should not
also have to know which library does the parsing.

**Impact on py_xcore:** `_decode.read_dataset` catches `ParserError` and raises
`Invalid` in its place, so a truncated or corrupted data response surfaces as
`ServiceInternalError` like any other unusable answer. Without it, `get_data`
raised an exception outside the documented set.

### P-23 — one unnamed dataflow prevents reading the entire list · improvement

**Reproduction:** In `docs/api/examples/structure-dataflow.json`, copy the
dataflow, change the copy's id and remove its `name` and `names`. Read the
message with `read_sdmx` and `validate=False`.

**Observed:** The structure reader raises `Invalid`. The underlying
`msgspec.ValidationError` reports a missing `name` at `$.data.dataflows[1]`.
The named entry is inaccessible too.

**Suggested improvement:** Allow callers to opt into using the id as a
fallback display name and report the affected entry.

**Impact on py_xcore:** In [#60](https://github.com/tonyfujs/py-xcore/issues/60),
one unnamed test entry hid the Poverty and Inequality Platform dataflow.
`XcoreClient` supplies the id and logs a warning before decoding.
`SdmxClient` retains the default reader behaviour.
