# xcore write API documentation — design

Date: 2026-11-04, revised the same day after spec review. Status: draft for review.
Scope: document authentication and the write surface (publish, update, delete) of the xcore SDMX
service in `docs/api/`, from probe evidence only. No client code.

## 1. Context

`docs/api/openapi.yaml` is an **as-built** description of the xcore SDMX service at
`https://idpms-qa.worldbank.org/disseminate/sdmx`, built only from read-only probes against QA. It
says the service is anonymous ("Authentication: None"), and it leaves out the write verbs on
purpose: "documenting an endpoint that was never exercised would be fabrication" (`DEVIATIONS.md` →
"Unverified surface"). `tests/test_openapi_contract.py` enforces both points
(`test_spec_declares_no_security_schemes`, and a status check that only looks at `get` operations).

Data publishers now need to know how to authenticate and how to publish new datasets and update
existing ones. The read-client spec (`2026-09-03-xcore-read-client-design.md`, §12) postponed writes
"until the write surface has been probed with authorisation". The user now has that authorisation.

## 2. Decisions

| Question | Decision |
|---|---|
| Source of truth | **Probe QA.** The user holds a token and permission to write. The as-built method carries over: nothing that wasn't probed gets documented. |
| Where writes live | **Same base URL** (`/disseminate/sdmx`). |
| Credential | **Static bearer token**, sent as `Authorization: Bearer <token>`. No token exchange. |
| Scope | Data (observations), structures, deletes, and whether a token changes reads. |
| Where probes may write | A **dedicated test agency** only: `PYXCORE_TEST` by default, artefact IDs prefixed `PROBE_`. Never `TN1:MILLED_RICE`, `WB.DEC:DF_WDI_LABOR` or `WB.DEC:DF_WDI_POPULATION`, which the read evidence depends on. |
| Audience | The same Posit Connect site as the read documentation. |
| Spec layout | **One `openapi.yaml`.** Rejected: two documents sharing components through cross-file `$ref`s (shared path items would be described twice, it needs a bundling step, and code generators would see two APIs for one server); and a modular source bundled into one file (a large refactor plus new tooling; revisit if the file passes ~5k lines). |

## 3. How `openapi.yaml` is organised

### 3.1 Document-level prose

- **"## Authentication"** replaces "None". It covers the header format, the observed status and body
  for each case in the auth matrix (§4.2), and whether a token changes reads.
- **"## Read this before publishing"** is new: a numbered list of write-side traps found by probing,
  in the same style as "Read this before writing a client".
- **"## Scope of this document"** stops calling the write verbs "deliberately absent" and lists what
  is documented.
- `info.version` keeps its `-asbuilt` suffix.

### 3.2 Security

- Add `components.securitySchemes.bearerAuth: {type: http, scheme: bearer}`.
- **No top-level `security`.** Each operation declares what was observed:
  - A write the service accepts declares `security: [{bearerAuth: []}]`. If the service accepts it
    *without* a token, it declares no security and cites the deviation (see §4.5).
  - A write the service refuses declares whatever the auth matrix showed: `bearerAuth` only if it was
    observed to need a token before refusing.
  - A read declares no `security`. Exception: if probing shows a token changes what a GET returns
    (for example, unpublished data visible only with a token), that GET declares
    `security: [{}, {bearerAuth: []}]` (token optional) and its description says what changes.

### 3.3 Tags

In this order: Data, Structure, Availability, Schema, Metadata, Registration, **Structure
maintenance**, **Data maintenance**. Swagger UI groups operations by tag, so data consumers read the
read API first, and the writes appear as their own sections below it rather than mixed in.

### 3.4 Paths and operations

- Inside each path item, methods are ordered `get`, `post`, `put`, `patch`, `delete`.
- **Existing path items gain write methods** and reuse their path-level parameters:
  - `/structure/{artefactType}/{agencyID}/{resourceID}/{version}` (`openapi.yaml:282`): `put`
    (replace) and `delete` (artefact).
  - `/structure/{artefactType}/{agencyID}/{resourceID}/{version}/{itemID}` (`openapi.yaml:322`):
    `delete` (item). SDMX puts item deletion on this same path.
- **New path items** are needed for bulk submits, which the read API has no path for:
  `/structure` and `/structure/{artefactType}` (`post`). The same applies to the data write path,
  wherever probing finds it.
- Every write path the service accepts is documented. SDMX 3.0 maintenance verbs the service refuses
  are documented with the error they actually return, the same way `/schema` is documented with its
  `501`. `PATCH` is probed once (D-45 says OPTIONS advertises it) and documented only if it does
  something.
- Write operations carry `x-implementation-status` (`implemented | partial | not-implemented`) and
  `x-sdmx-deviation`, like reads.
- **Baseline** for write deviations: SDMX-REST **v2.0.0** structure maintenance. A write surface the
  standard doesn't define (for example, a data-load endpoint) is documented as a vendor extension.
- operationIds follow the read naming: `submitStructures`, `replaceStructure`, `deleteStructure`,
  `deleteStructureItem`, `submitData`, and so on. The final set is whatever the evidence supports.

### 3.5 Components and examples

- **Request bodies**: the SDMX structure and data messages, in each format the service is shown to
  accept.
- **Responses**: the observed submit result, and `401` / `403`. SDMX defines `SubmitStructureResponse`
  in SDMX-ML only, so the result may be XML. Existing shared error responses (`BadRequest`,
  `NotFound`, and so on) are reused wherever the service returns the same shape.
- **Examples** go in `docs/api/examples/publish/`: request bodies, plus responses captured verbatim
  except for the token. Every one refers only to artefacts in the sandbox agency.
- JSON responses are schema-validated the way read examples are. If the service answers in SDMX-ML,
  those examples are kept as `.xml` and checked for well-formedness and for the elements the spec
  documents. Vendoring the SDMX-ML XSDs is out of scope unless a finding needs them.

## 4. How the evidence is collected

The spec can only describe what probing has shown. The work comes in two stages: tooling first,
then probing and documenting one slice of the write surface at a time.

### 4.1 Stage 1 — probe tooling that can write safely

Extend the existing probe machinery (`docs/api/probes.yaml`, `scripts/_probe_manifest.py`,
`scripts/run_api_probes.py`, `scripts/_probe_report.py`, the Insomnia and Postman builders) rather
than add a second catalogue. That keeps the "every `D-nn` has a probe" rule in one file, and it gives
the xcore team write reproductions in the same collections they already use.

**New request keys in `probes.yaml`:**

| Key | Meaning |
|---|---|
| `method` | Also accepts `POST`, `PUT`, `PATCH`, `DELETE` (today: `GET`, `HEAD`, `OPTIONS`). The "read-only" comment on `METHODS` is updated. |
| `body` | Path of a file in `docs/api/examples/publish/` to send as the request body. `{sandbox}` and the other environment variables are expanded inside the body too, so changing the sandbox agency means changing one value, not every fixture. |
| `auth` | `bearer`: send `Authorization: Bearer <token>`. |
| `setup`, `teardown` | Per-probe request lists. Each entry needs `name`, `path`, `method`, optional `body` / `auth` / `headers`, and an expected `status`. Entries carry no `observed` / `standard` blocks: they are scaffolding, not evidence. |
| `{sandbox}` | Environment variable for the test agency, declared in the `environment` block and expanded by the existing `expand()`. |

**Running a write probe.** The runner runs setup, then requests, then teardown. Teardown runs in a
`finally`, even if setup or a request fails. If a setup entry doesn't return its expected status,
the probe's verdict is `error`, and its requests are not sent.

**Cache.** A request is never served from the cache if it is a write or carries any `Authorization`
header (from `auth` or from literal `headers`). Otherwise an authenticated GET would hit the cache
entry of the anonymous GET of the same URL, and "does a token change reads?" would be answered "no"
without ever being asked. A write also invalidates every cached read (the cache is keyed by a write
counter), otherwise a read-back after a write would be answered from before it.

**Confirmation.** An unsettled verdict is re-checked today by re-sending a probe's requests. For a
probe with `setup` or `teardown`, each confirmation re-runs the whole cycle (setup, requests,
teardown).

**Sandbox guard, fail closed.** A new `scripts/_sandbox.py` holds the one function that decides
whether a write may be sent. The probe runner and the write contract test (§4.3) both call it.
- It extracts every target the request names: an agency segment in the path, `agencyID` attributes
  and fields in a structure body, `STRUCTURE_ID` in an SDMX-CSV data body, and dataflow or structure
  URNs in a data body.
- It reads a JSON body decoded as well as as text, so a field name or value written with JSON
  escapes (`"agencyID"`) can't hide a target. A body that starts like JSON but doesn't parse
  is refused.
- It allows the write only if at least one target is found and every target is the sandbox agency.
- It refuses a write whose target it can't determine, and it refuses any other agency.
- Rules added during review: the resource segment is matched in any case, as the service routes
  it; the agency of a `/data/{agency},{id},{version}` flowRef counts as a target; a path that
  mentions a protected agency anywhere (`TN1`, `WB.DEC`, `SDMX`) is refused whatever else it
  names; a path with `..`, `.`, an empty segment, `%`, `;` or `\` is refused as ambiguous; a body
  that isn't UTF-8, holds NUL bytes, or is SDMX-CSV without an exact `STRUCTURE_ID` column is
  refused; and the sandbox itself must be a plain dotted agency id that isn't protected.

**Token handling.**
- The token comes only from `XCORE_TOKEN`.
- Every occurrence of its value is replaced with `***` in everything the runner records: curl lines,
  headers, bodies and reports. Requests with `auth: bearer` display as `Authorization: Bearer ***`.
- Literal tokens written in `probes.yaml` (deliberately bad ones, for the auth matrix) are evidence
  and stay visible.
- The real header is passed to curl through a temporary file (`-H @file`), not the command line, so
  the token never appears in a process listing. The runner's docstring promise that "the command
  printed is the command that ran" is updated: they now differ only in the redacted header.
- Insomnia and Postman reference a `{{token}}` environment variable whose committed value is empty.

**Teardown that can succeed.**
- Sandbox fixtures use non-stable (draft) versions where the service allows them, because SDMX lets
  a server refuse to delete a stable artefact with `409`.
- `make api-probe-cleanup` (`run_api_probes.py cleanup`) deletes in reference order: dataflows, then DSDs, then item schemes.
- It enumerates per artefact type, naming the sandbox agency, rather than with a full wildcard that
  the WAF may block (D-55).
- It is idempotent.

**Make targets.**
- `make api-probe` stays read-only. Writes and authenticated requests are reported with a new
  verdict, `skipped (needs token)`, which `_probe_report.py` excludes from the headline counts.
- `make api-probe-writes` needs `XCORE_TOKEN` and runs everything: reads, authenticated reads and
  writes. Its result and report files carry a `-writes` suffix, so a read-only run on the same day
  doesn't overwrite them.

**Collections.** In Insomnia and Postman, setup and teardown appear as ordinary requests in the
probe's folder, before and after the probe's own requests. Each folder's description says to run
the folder in order, and that `make api-probe-cleanup` removes anything an interrupted run
leaves behind.

**Test plan.** A new "Write surface" section in `docs/testing/api-test-plan.md` lists the slices
below, with IDs in the plan's existing style.

### 4.2 Stage 2 — probe and document, one slice per commit

Each slice is probed and then documented in the same commit: probes, examples, any new `D-nn`
entries, the `openapi.yaml` operations and prose that cite them, and the tests. This keeps
`make check` green at every commit. A new `D-nn` entry must be cited in `openapi.yaml` the moment it
exists (`test_every_deviation_is_cited_or_explicitly_exempt`), so evidence and spec can't land in
separate stages.

The slices, in order:

1. **Auth matrix**: no token, a malformed token and a wrong token, against a read and a write. Also
   whether an authenticated read differs from an anonymous one (this decides §3.2's read exception).
2. **Structure create**: bulk `POST` to `/structure` and `/structure/{artefactType}`; accepted
   formats; the submit-result shape; missing references (`409`).
3. **Structure update**: `PUT` full replace; `isPartial` item-scheme update; versioning violations
   (`409`); a resource type that doesn't match the body (`422`); `PATCH` once.
4. **Structure delete**: an artefact, an item, a referenced artefact (`409`), a stable artefact.
5. **Data load**: where data is written, accepted formats, first load.
6. **Data update and delete**: append, replace, delete.
7. **Effects on reads**: whether writes show up in `/data`, `/structure`, `/availability` and
   `updatedAfter`, and how quickly.

Writes are sent only with the user's go-ahead at the time, using a token they set in their own
shell.

### 4.3 Proving working write behaviour

`probes.yaml` holds deviations. Writes that behave correctly are proved the way reads are: with
captured examples plus a live contract test.

- New `tests/test_openapi_write_contract.py`, marked `integration` and a new `writes` marker
  (registered in `pyproject.toml`), and skipped when `XCORE_TOKEN` is unset.
- Every write it sends first passes `scripts/_sandbox.py`'s guard (§4.1).
- `make contract` changes to `-m "integration and not writes"`, so it never changes QA.
- The `writes` marker and the `make contract` change land in Stage 1; `make contract-write` lands with the first write test in slice 1, since pytest exits non-zero when it collects nothing.
- New `make contract-write` runs `-m writes`.

### 4.4 The register's severity labels

New entries use the existing labels: `data-loss`, `breaking`, `unimplemented`, `cosmetic`.

### 4.5 Security findings

If a slice finds a security defect (for example, a write accepted without a token):
- Tell the user straight away; it goes to the xcore team ahead of any register update.
- Then add a `security` severity in the same commit as the first such entry. That touches the legend
  in `DEVIATIONS.md`, `SEVERITIES` in `tests/fixtures/fxtr_openapi.py`, `SEVERITIES` in
  `scripts/_probe_report.py`, and `SEVERITY_FOLDERS` in `scripts/_collection_tree.py`.

The label isn't added in advance.

## 5. Register, tests and published site

### 5.1 `DEVIATIONS.md` and the probe report

- New write-side entries continue the `D-nn` numbering.
- "Unverified surface" shrinks as each slice lands.
- `D-45` (OPTIONS advertises `PUT/PATCH/POST/DELETE` only as the Express `cors` default) is re-judged
  in slice 3. If it is withdrawn or becomes cited, `UNCITED_BY_DESIGN` in
  `tests/fixtures/fxtr_openapi.py` changes with it.
- `probes.yaml`'s `report.themes` gains a **Publishing** theme.

### 5.2 Spec tests (`tests/test_openapi_contract.py`)

These land in slice 1, together with `bearerAuth`:
- Replace `test_spec_declares_no_security_schemes` with tests asserting that:
  - `securitySchemes` holds exactly `bearerAuth`;
  - there is no top-level `security`;
  - every `post` / `put` / `patch` / `delete` declares `security` explicitly (possibly `[]`), so no
    write is left silent about authentication;
  - a write with `x-implementation-status: implemented | partial` either requires `bearerAuth` or
    cites a deviation in `x-sdmx-deviation`;
  - a `get` with `security` includes `{}` (the token is optional).
- `test_every_operation_declares_implementation_status` covers every HTTP method, not just `get`.
- Every write operation carries a maintenance tag.
- The comment at the anonymous-read live test ("No securitySchemes are declared") is updated.

With each slice:
- `TestCapturedExamples` and `EXAMPLE_SCHEMA_MAP` (`tests/fixtures/fxtr_openapi.py`) cover the new
  `examples/publish/` responses, as in §3.5.

### 5.3 Published Connect site

- Swagger UI shows the **Authorize** button and a lock on write operations automatically, once
  `securitySchemes` exists.
- **Writes are executable only behind their own switch** (user decision, 2026-11-06; it replaces
  "writes are never executable from the published page"). A second Connect variable,
  `XCORE_TRY_IT_OUT_WRITES`, sits next to `XCORE_TRY_IT_OUT`. In
  `docs/api/_render.py::swagger_ui_block`, `supportedSubmitMethods` is:
  - `[]` when `XCORE_TRY_IT_OUT` is off, whatever the write switch says;
  - `["get"]` when only `XCORE_TRY_IT_OUT=true`: reads execute, while writes show Authorize and a
    lock but no Execute;
  - every method (`get`, `post`, `put`, `patch`, `delete`) when both are `true`.
- When writes are executable, the environment banner says so: requests sent from the page change
  that environment's data.
- `persistAuthorization` stays off, so a pasted token never reaches localStorage.
- Reason for the separate switch: QA's CORS preflight lets any origin send `POST`, `PUT` and `DELETE`
  with `Authorization` and `Content-Type` (verified 2026-11-06), so the page can write. But a
  browser has none of the sandbox guard, so a mistyped path could change real dataflows. Set the
  switch only on a content item whose readers hold write tokens. Write reproductions also stay in
  the Insomnia and Postman collections.
- `make api-manifest` runs in **every** commit that touches `docs/api/`, in every stage; `docs.yml`
  enforces it.

### 5.4 Prose kept in step

- `docs/api/README.md`: the file table (`examples/publish/`), the Scope table, the sentence "All 15
  operations are anonymous `GET`s", and the Validating section (`contract-write`,
  `api-probe-writes`).
- `CLAUDE.md`: the deviation count, the key commands, the Upstream API paragraph.
- Root `README.md`: the deviation count.
- `docs/testing/api-test-plan.md`: the route count in `API-ROUTE-01`.

## 6. Files by stage

| Stage | Files |
|---|---|
| 1 | `scripts/_sandbox.py` (new), `scripts/_probe_manifest.py`, `scripts/run_api_probes.py`, `scripts/_probe_report.py`, `scripts/build_insomnia.py`, `scripts/build_postman.py`, `scripts/_collection_tree.py`, `docs/api/probes.yaml` (header comment, `environment` block), regenerated `docs/api/insomnia/` and `docs/api/postman/`, `docs/api/manifest.json`, `Makefile`, `pyproject.toml`, `docs/testing/api-test-plan.md`, `tests/test_sandbox.py` (new), `tests/test_probe_manifest.py`, `tests/test_run_api_probes.py`, `tests/test_probe_report.py`, `tests/test_insomnia_collection.py`, `tests/test_postman_collection.py`, `tests/fixtures/fxtr_probes.py` |
| 2 (each slice) | `docs/api/probes.yaml`, `docs/api/examples/publish/*`, `docs/api/DEVIATIONS.md`, `docs/api/openapi.yaml`, regenerated collections, `docs/api/manifest.json`, `tests/test_openapi_contract.py`, `tests/test_openapi_write_contract.py` (new in slice 1), `tests/fixtures/fxtr_openapi.py`, `tests/conftest.py`, `docs/testing/reports/` |
| 2 (slice 1 only) | `docs/api/_render.py`, `docs/api/_profile.py`, `docs/api/index.qmd`, `docs/api/README.md` (variables table), `tests/test_api_render.py`, `tests/test_api_profile.py` |
| 2 (last slice) | `docs/api/README.md`, `CLAUDE.md`, `README.md`, `docs/testing/api-test-plan.md` |

## 7. Out of scope

- Write methods in the `py_xcore` client. That's the next project, once this spec lands; it builds
  on §3 the way the read client builds on the read spec.
- The `sdmx-rest-conformance` release-gate suite, which lives in its own repository.

## 8. Verification

- `make check` passes at **every** commit: lint, mypy strict, `make openapi`, and tests with the
  coverage gate.
- With `XCORE_TOKEN` unset, `make api-probe` sends no write and no authenticated request, and
  reports them as `skipped (needs token)`. A unit test with a fake curl proves this.
- The guard's unit tests prove it refuses:
  - a write to `TN1/MILLED_RICE`;
  - a bulk `POST /structure` whose body names any agency other than the sandbox;
  - an SDMX-CSV data body whose `STRUCTURE_ID` names a non-sandbox dataflow;
  - a write whose target can't be determined (no agency in the path, none in the body).
- A unit test proves an authenticated GET is never served from the anonymous GET's cache entry.
- A unit test proves a write probe's confirmation re-runs setup and teardown, and that teardown runs
  when a request fails.
- With a token, `make api-probe-writes` creates and tears down sandbox artefacts. Afterwards no
  structure under `PYXCORE_TEST` remains, and `make api-probe-cleanup` is idempotent.
- Searching `docs/api/insomnia/`, `docs/api/postman/` and `docs/testing/reports/` for the token value
  finds nothing.
- `make contract` (read-only) and `make contract-write` (token set) both pass.
- `make api-site`: Swagger UI shows Authorize and a lock on write operations. With only
  `XCORE_TRY_IT_OUT=true`, write operations have no Execute button. With
  `XCORE_TRY_IT_OUT_WRITES=true` as well, they do, and the banner warns that the page changes data.
- `make api-manifest` has been run, and the manifest check in `docs.yml` passes on the PR.

## 9. Open questions settled by probing, not by this design

- Which formats the service accepts for structure and data writes, and what a submit result looks
  like (§3.5).
- Whether a structure can be created under a new agency (`PYXCORE_TEST`) directly, or whether the
  agency must first be defined in an agency scheme. If the service refuses, the first finding of
  slice 2 is how to set up the sandbox, and the user may need an agency assigned by the xcore team.
  `{sandbox}` makes switching agencies a one-value change.
- Whether the service supports non-stable versions for fixtures, and whether it refuses to delete
  stable ones (§4.1, teardown).
- Whether a token changes reads (§3.2's exception; slice 1).
- Whether data writes exist at a standard-looking path (`/data/...`) or only at a vendor path. The
  sandbox guard reads the target from the body as well, so either works.
