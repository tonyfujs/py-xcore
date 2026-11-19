# Structure write client — design

Date: 2026-11-19. Status: approved by the user the same day.
Scope: authentication, and create, replace and delete of SDMX structural artefacts, in the
`py_xcore` client. No dataset writes (§7).

This is the companion the read-client spec asked for (`2026-09-03-xcore-read-client-design.md`,
§12.1) and the "next project" named in `2026-11-04-xcore-write-api-docs-design.md`, §7. That
second spec designed a bearer credential; probing since showed the service authenticates with an
`x-api-key` header and answers any bearer header with `500` (`D-62`). Where the two disagree on
the credential, this spec and `docs/api/DEVIATIONS.md` are current.

## 1. Context

The client is read-only. `Transport` sends only `GET`, nothing in `src/` accepts a credential, and
`401`, `403` and `409` all surface as `ServiceBadRequestError`.

`docs/api/` now documents the service's write side: `workflows.yaml` and the Insomnia workflows
collection walk an authenticated structure update, and `DEVIATIONS.md` records how the service
departs from SDMX-REST when written to (`D-62` to `D-65`).

What the QA service does today:

| Operation | Request | State |
|---|---|---|
| Create | `POST /structure`, `x-api-key`, body labelled `application/json` (`D-65`) | Works. The success status and body were never recorded. |
| Read | `GET /structure/...`, anonymous | Works. |
| Replace | `PUT /structure/{type}/{agency}/{id}/{version}` | The gateway answers `403` with an HTML page, with the key too (`D-63`). |
| Delete | `DELETE` on the same path | The same gateway `403` (`D-63`). |
| Replace by re-`POST` | Allowed by SDMX-REST (`docs/sdmx-api/references/maintenance.md`, "Replace full Artefacts") | Never tested on xcore. |

## 2. Decisions

| Question | Decision |
|---|---|
| What ships while `D-63` stands | **All three writes**, to the standard, unit-tested offline. A blocked verb raises a clear `403` error on xcore. Its live test is `xfail(strict=True)` citing `D-63`, so the suite reports the day the gateway is fixed. |
| Replace on xcore | If the live check (§8) shows a re-`POST` replaces an existing artefact, `XcoreClient` sends replacements by `POST`, as a marked workaround for `D-63`. |
| What submit and replace accept | **pysdmx artefacts only.** A file is bridged with `pysdmx.io.read_sdmx(path).structures`. Rejected: also accepting a serialised SDMX-JSON message, a second code path that skips pysdmx's checks. |
| Where the key comes from | **An explicit `api_key=` argument** on `XcoreClient`. Rejected: falling back to an environment variable. DEV, QA and PROD each have their own key, and one variable would follow the client to whichever instance it points at. |
| Datasets | **Deferred**, and documented as deferred (§7). |
| Method names | `submit_structures`, `replace_structure`, `delete_structure`. Not `create_structures`: SDMX-REST lets a `POST` replace an artefact that already exists, so "create" would promise more than the verb does. |

## 3. Findings the design rests on

Verified in the installed sources (pysdmx 1.19.0, httpx 0.28.1) and the vendored schema.

- **SDMX-JSON carries a name twice.** `name` is one string in the reader's best-matching language.
  `names` is an object keyed by language code that holds every translation, for example
  `{"id": "A", "name": "Alpha", "names": {"en": "Alpha"}}`. Descriptions work the same way. pysdmx
  holds one name per artefact, so its writer emits `name` and never `names`. The request bodies
  proven on QA carry both.
- **pysdmx writes a schema-invalid DSD.** It emits `dataStructureComponents.groups: []`, which
  violates `minItems: 1` in SDMX-JSON 2.0.0.
- **`Header()` defaults are frozen at import.** Every default header in a process shares one `id`
  and one `prepared`.
- **`write_sdmx` has two traps.** It raises on a tuple. It silently drops an object that is not a
  structure, so two objects go in and one comes out.
- **The file bridge has a gap.** `read_sdmx` then `write_sdmx` round-trips codelists and xcore's
  own responses. It fails on a hand-written DSD file with `Invalid: Missing concept reference`.
- **`MaintainableArtefact` has no public import path.** It is importable only from
  `pysdmx.model.__base`. The class-to-REST-type bridge that exists is
  `StructureQuery.from_ref(artefact.short_urn)`.
- **`_queries.render()` drops a `~` version segment**, so a write path must not be built with it.
- **httpx forwards a custom header across a cross-origin redirect.** It strips only
  `Authorization` and `Cookie`. `repr(Headers)` prints `x-api-key` in clear. A per-request
  `follow_redirects=False` is supported.
- **h11 echoes a malformed header value in its error text.** A key with stray whitespace would
  appear in an error built from the exception's message.

Hypotheses, not findings. A copy of the service source (not the QA build) suggests `POST` is an
upsert, the service implements no `PUT` at all, a `name`-only artefact is stored nameless, and
`isPartial` is not read on input. §8 tests the first and the last. The design holds whichever way
they fall.

## 4. Public API

```python
# errors.py
class ServiceUnauthorizedError(ServiceBadRequestError, Unauthorized)  # 401
class ServiceForbiddenError(ServiceBadRequestError)                   # 403
class ServiceConflictError(ServiceBadRequestError)                    # 409
class ServicePartialSuccessError(ServiceError)                        # 207

# submission.py
@dataclass(frozen=True)
class SubmissionReceipt:
    status_code: int
    url: str
    server_message: str | None

# client.py, on SdmxClient
def submit_structures(self, artefacts: Sequence[MaintainableArtefact]) -> SubmissionReceipt
def replace_structure(self, artefact: MaintainableArtefact) -> SubmissionReceipt
def delete_structure(
    self, artefact_type: str, agency: str, resource_id: str, version: str
) -> SubmissionReceipt

# client.py, XcoreClient
def __init__(self, base_url, *, ..., http_client=None, api_key: str | None = None)
```

| CRUD | Method | Request |
|---|---|---|
| Create | `submit_structures` | `POST /structure` |
| Read | the existing `get_*` methods | `GET /structure/...` |
| Update | `replace_structure` | `PUT /structure/{type}/{agency}/{id}/{version}`, the path taken from the artefact |
| Delete | `delete_structure` | `DELETE` on the same path |

`ServiceForbiddenError` does not inherit pysdmx's `Unauthorized`: on xcore a `403` is usually the
gateway refusing a request whatever its credentials (`D-55`, `D-63`), and a caller that
re-authenticates on `Unauthorized` would loop.

## 5. Rules

1. **Error contract.** `ValueError` means nothing was sent. `ServiceError` means a request was
   attempted. A write on an `XcoreClient` built without a key raises pysdmx's `Unauthorized`
   before anything is sent, as pysdmx's own maintenance client does.
2. **Reads do not change.** `Transport.get()` is untouched. The three new 4xx classes subclass
   `ServiceBadRequestError`, so an existing `except ServiceBadRequestError` still catches them.
3. **A write is sent once.** No retry: `POST` is not idempotent, and a retried `DELETE` reports a
   false `404`. No redirects: a followed redirect turns some writes into a `GET` and forwards the
   key to another host. A 3xx raises `ServiceInternalError`.
4. **A failed write says how far it got.** A failure to connect says nothing was sent. A failure
   after that says the outcome is unknown and to read the artefact back. The text of an httpx
   exception is never put in a write error.
5. **`207` raises** `ServicePartialSuccessError`. A normal return would tell the caller that
   everything was stored.
6. **Write paths are formatted explicitly.** Each of the four segments must match
   `[A-Za-z0-9_@$.\-]+`, and `version` is mandatory. That rejects `*`, `~`, `+`, `,` and `/`, so a
   write can never address "the latest" or "all".
7. **The schema cache is cleared after every write**, in a `finally`: an unknown outcome can leave
   it stale too.
8. **The receipt does not depend on the success body**, which is unrecorded. Per-artefact results
   can be added later, as pysdmx `SubmissionResult` objects, without breaking it.

### 5.1 Serialisation

`_encode.py` mirrors `_decode.py`. `structure_message(artefacts) -> bytes`:

1. rejects an empty list and a list that names one artefact twice;
2. builds an explicit `Header`: a fresh id, the current time, and the first artefact's agency as
   sender;
3. calls `pysdmx.io.write_sdmx(list(artefacts), Format.STRUCTURE_SDMX_JSON_2_0_0, header=...)`;
4. drops an empty `groups`;
5. checks that the body holds as many artefacts as were given;
6. turns a pysdmx `Invalid` into a `ValueError`.

### 5.2 The xcore profile

Kept in hooks, in the style of the read-side hooks, so the base class stays standard-conformant.

| Hook | `SdmxClient` | `XcoreClient` |
|---|---|---|
| `_write_auth()` | `None` | `ApiKeyAuth("x-api-key", key)` |
| `_structure_content_type()` | the SDMX-JSON 2.0.0 media type | `application/json` (`D-65`) |
| `_prepare_structure_submission(body)` | identity | copies each `name` into `names`, and each `description` into `descriptions`, under `en` |
| `_check_submission(artefacts)` | no-op | refuses `is_partial=True` until §8 records what xcore does with it |

Copying `name` into `names` reproduces the bodies proven on QA whether or not the service ignores
`name`. The language is a module constant, because pysdmx hands the client one name with no
language attached.

### 5.3 The key

- It lives only inside an `httpx.Auth` object, whose repr is opaque. It is never in a header
  dictionary, a log record, a repr or an exception.
- It is sent on write requests only. Reads stay anonymous, as they are today.
- It is checked at construction: non-empty, printable ASCII, no surrounding whitespace. The error
  never echoes it. A key with a base URL that is not `https` is refused, loopback excepted.

## 6. Registers

- `docs/upstream/pysdmx-issues.md` gains one entry per pysdmx finding in §3, each with an offline
  reproduction.
- `docs/upstream/workarounds.md` gains a row per marker, and its "Only `GET` is ever sent" row is
  rewritten.
- Every workaround carries `# WORKAROUND(<id>)`; `tests/test_workarounds.py` holds them to account.

## 7. Out of scope

**Dataset writes are not available yet.** xcore is not yet configured to load or update data
through its API (`POST /data/…` answers `400 Unknown method: post for service: dataV3`, observed
2026-11-12), so `py_xcore` has no method to create, update or delete datasets. Those helpers will
be added once the service supports data loads. No placeholder method is added in the meantime.

Also out of scope:

- Partial item-scheme updates and deleting a single item. Neither has been observed on xcore.
- Parsing per-artefact results out of the response. The success body is unrecorded.
- A key read from the environment, or a named-service configuration (`docs/roadmap.md`, G14).

## 8. Live verification

Run by the user, with their key in `XCORE_TOKEN`, inside the sandbox agency `PYXCORE_TEST` only.
The agent never reads, prints or stores the key. Every request passes through
`scripts/_sandbox.check_write`. While `D-63` stands, nothing these checks create can be deleted, so
they use four fixed ids.

1. A deliberately invalid key raises `ServiceUnauthorizedError`.
2. Submit a codelist; read it back anonymously; the codes and names match.
3. Submit a changed codelist under the same id; read it back. This settles whether a re-`POST`
   replaces.
4. Submit a concept scheme, codelist, DSD and dataflow; `get_schema` returns the dimensions.
5. Replace by `PUT`, and delete, are `xfail(strict=True, raises=ServiceForbiddenError)` citing
   `D-63`.
6. A partial submission, only if check 3 passed, so that a damaged codelist can be re-submitted.

What is observed goes into `docs/api/` as evidence: the responses, the success status on
`submitStructures`, and new `DEVIATIONS.md` entries.

## 9. Verification

- `make check` passes at every commit: lint, mypy strict, `make openapi`, and the tests with the
  coverage gate.
- `make contract` selects no write test.
- No test, log record or exception string contains the test key.
- `make docs` builds with the new reference entries and the new user-guide page.
