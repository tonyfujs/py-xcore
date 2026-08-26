# Repository review — SDMX documentation accuracy and repo consistency

**Date:** 2026-08-26 · **Tree reviewed:** `main` @ `37ded4b` (v0.1.0) · **Scope:** findings only — no fixes applied.

## 1. Scope and method

Reviewed: the three vendored agent skills (`docs/openapi/`, `docs/sdmx-api/`, `docs/sdmx-json/`) and the root `SKILL.md`; the as-built API description (`docs/api/openapi.yaml`, `DEVIATIONS.md`, `examples/`, `schemas/`) against its declared baselines SDMX-REST v2.0.0 and SDMX-JSON 2.0.0; and repo tooling/CI/documentation consistency (Makefile, pyproject.toml, workflows, CLAUDE.md, CONTRIBUTING.md, README.md, template files).

Evidence standards. Every finding carries file:line citations. Toolchain findings were reproduced by running the repo's own commands in a fresh clone and corroborated against the repository's actual GitHub Actions history. SDMX-JSON claims were settled against the vendored normative 2.0.0 schemas in `docs/api/schemas/` (primary sources — the schema text wins). SDMX-REST claims were checked against an independent SDMX 3.0/3.1 REST reference, with the 2.2.2-era mirror in `docs/sdmx-api/` used for corroboration only. Where no available source is version-explicit about SDMX-REST **2.0.0**, the finding is marked **Plausible** rather than Confirmed. Live-service behaviour, upstream `sdmx-twg` commit hashes, and `make contract` were not exercised (§6).

Statuses: **Confirmed** (evidence in hand) · **Plausible** (consistent with all evidence, not fully verifiable offline). Locus for vendored-skill findings: **upstream-mirrored** (defect exists verbatim in the vendored upstream content) vs **repo-integration** (defect arises from how this repo vendored, uses, or describes it).

## 2. Executive summary

**48 findings: 10 high, 17 medium, 21 low/info. The five most consequential:**

1. **CI is red on `main`, and `v0.1.0` was released from the failing commit** (CI-1, CI-3). The test and typecheck jobs never install the `spec` dependency group, so collection dies on `import httpx`; reproduced locally and confirmed in the Actions history. With `--all-groups` everything passes (41 tests, 100 % coverage, mypy clean) — a pure environment-wiring defect. `make test`/`cov`/`typecheck` share it.
2. **DEVIATIONS.md is exceptional in structure and mostly accurate, but roughly a dozen of its 49 entries misstate what the standards require.** Confirmed errors include: all four "2.0.0-vs-2.1" version-difference rows (nothing was removed in 2.1 — the real change is object closure via `unevaluatedProperties`, SPEC-1); D-42 telling clients to read the non-normative cube-region key (SPEC-2); `/registration` counted as a v2.0.0 deviation when it is SDMX 3.1-only (SPEC-3); a wrong `attributes` default (SPEC-4); a real deviation explicitly disclaimed in D-06 (the standard's `dimensionAtObservation=TIME_PERIOD` default, SPEC-12); and D-10, which is not a deviation at all (SPEC-13).
3. **`openapi.yaml`'s machine-readable contract is narrower and in places wrong.** Five registered deviations — including breaking D-47, the one `Accept` value that silently changes the payload shape — are cited nowhere in the spec, and the alternate shape is unmodelled (API-1). `x-sdmx-deviation` exists only on operations despite two documents claiming parameter/property coverage (API-2). The `CubeRegion` vendor marker is inverted, and a "always `SDMX`" claim is contradicted by the repo's own captured example (API-4).
4. **The vendored skills contradict the repo's own baseline with no bridge.** The `sdmx-json` skill validates against 2.1.0 by default and no file anywhere says how to validate against the repo's 2.0.0 schemas (SKILL-1); its "2.0/2.1 in depth" claim fails on measured counter-examples (SKILL-2); the `sdmx-api` skill presents 2.2.x-only parameters as standard (SKILL-3). Regeneration/staleness tooling cannot run from this layout, and provenance exists for one of the three skills despite repo comments claiming all three (SKILL-5, SKILL-6).
5. **URL split-brain:** 13 tracked files point at `WB-DECIS/py-xcore`; the remote is `tonyfujs/py-xcore` (DOC-2).

The positive result matters equally (§4): the deviation register's arithmetic is exact to the entry level, its media-type strings are character-perfect, its HTTP-practice entries avoid every overclaiming trap, D-49's schema violation reproduces at exactly the three documented pointers, all captured payloads otherwise validate cleanly against the vendored 2.0.0 schemas, and the 15 path templates match the REST grammar. The documentation is unusually good; this review is a list of the places where it is not yet as good as the rest of itself.

## 3. Findings

### A. Build, CI and toolchain

#### CI-1 — CI is red on `main`: the test and typecheck jobs never install the `spec` dependency group — **Confirmed · High**

`.github/workflows/ci.yml:57` (typecheck) and `:78` (test) run bare `uv sync --locked`, which installs only the default `dev` group (`pyproject.toml` has no `[tool.uv] default-groups`; its own comment at `pyproject.toml:44-45` says "`uv sync` installs `dev` by default"). But the *offline* test lane needs the `spec` group: `tests/test_openapi_contract.py:35` imports `httpx`, `:37` `jsonschema`, `:119-120` `openapi_spec_validator` — all declared only in `[dependency-groups] spec` (`pyproject.toml:82-89`).

Reproduced with CI's exact commands:

```
$ uv sync --locked
$ uv run python -m pytest -m "not integration" --cov --cov-report=xml --cov-report=term-missing
ERROR tests/test_openapi_contract.py
tests/test_openapi_contract.py:35: in <module>
    import httpx
E   ModuleNotFoundError: No module named 'httpx'
!!!! Interrupted: 1 error during collection !!!!

$ uv run python -m mypy
tests/test_openapi_contract.py:35: error: Cannot find implementation ... "httpx"
... Found 5 errors in 2 files
```

Corroborated on GitHub: the CI run for `main` commit `4f7cfce` (2026-08-25) shows **Typecheck failed at "mypy (strict)" and all four Test jobs (3.11–3.14) failed at "Unit tests with coverage"**; Lint and Build passed; the "All checks" gate failed. The Dependabot PR run failed identically.

With `uv sync --locked --all-groups` everything passes in the same container (41 tests, 100 % coverage, mypy clean, `make openapi` clean) — so this is purely an environment-selection defect. Two notes: `import yaml` is *not* the failure point (`pyyaml` arrives transitively via `pre-commit`), and the `spec` group's own comment claims the opposite of reality — `pyproject.toml:78-81`: "installed by `uv sync --all-groups` and therefore present in CI". No CI job runs `--all-groups`.

Suggested owner-action: add `--all-groups` (or `--group spec`) to the two jobs' sync steps and align the comment.

#### CI-2 — `make test`, `make cov`, `make typecheck` omit `--group spec`, unlike `make openapi`/`make contract` — **Confirmed · High**

`Makefile:34,37,40` run against default groups while `Makefile:48-49,54` deliberately pass `--group spec`. In a fresh clone `make test` fails at collection exactly as CI does (reproduced). Because `uv run`'s inexact sync does not *remove* packages, a contributor who once ran `uv sync --all-groups` keeps working — making the failure intermittent across machines. `.claude/commands/test.md:14` inherits the defect.

#### CI-3 — `v0.1.0` was released from a commit whose CI failed; the release workflow has no CI gate — **Confirmed · Medium**

`release.yml` triggers on push to `main` (`release.yml:4`) with jobs `release → build → deploy-docs` and no dependency on the CI workflow. The `v0.1.0` tag points at `4f7cfce` — the commit whose CI run failed (CI-1). Whether releases should gate on CI is a policy choice; currently nothing enforces the green-before-release invariant `RELEASING.md`'s pipeline description implies.

#### CI-4 — "`make openapi` runs in CI" is claimed in three places and is false — **Confirmed · Medium**

`Makefile:43` ("part of `check` and therefore runs in CI"), `CLAUDE.md:40`, and `docs/api/README.md:110` ("`make openapi` is wired into `make check`, so CI covers it"). `make openapi` *is* a prerequisite of `make check` (`Makefile:80`), but **no workflow invokes `make check` or `make openapi`** — the only `make` call in any workflow is `make audit` (`security.yml:37`). The pytest fallback (`TestSpecValidity`) would cover the same ground but currently dies at collection (CI-1). Net effect today: nothing in CI validates `docs/api/openapi.yaml`.

#### CI-5 — `pr-review.yml` is the only workflow without a `concurrency` block — **Confirmed · Low**

`ci.yml:19`, `docs.yml:23`, `security.yml:14` define concurrency groups; `pr-review.yml` does not, so rapid pushes stack overlapping review runs.

#### CI-6 — `uvx twine check` resolves outside the lockfile — **Confirmed · Low**

`ci.yml:106` and `release.yml:197` resolve twine from the network at run time — at odds with `SECURITY.md:41-42` ("CI installs with `uv sync --locked`, so a build never silently resolves a different dependency").

### B. Repo metadata and documentation consistency

#### DOC-1 — `CLAUDE.md` omits the `spec` dependency group — **Confirmed · Medium**

`CLAUDE.md:20`: "Dependency groups (PEP 735): `dev`, `docs`, `release`, `security`" — `pyproject.toml:82` defines a fifth, `spec`. Plausibly the root cause of CI-1/CI-2: nothing tells a maintainer or an agent that the test lane needs it.

#### DOC-2 — URL split-brain: 13 tracked files point at `WB-DECIS/py-xcore`; the remote is `tonyfujs/py-xcore` — **Confirmed · Medium**

35 references across `pyproject.toml:26-30`, `README.md` (badges + links), `great-docs.yml:21`, `index.qmd`, `SKILL.md:25`, `SECURITY.md:8`, `CONTRIBUTING.md:12`, `user_guide/01-installation.qmd`, `.github/ISSUE_TEMPLATE/config.yml`, `.github/CODEOWNERS`, `.copier-answers.yml`, `TEMPLATE-NEXT-STEPS.md`, `docs/api/openapi.yaml` (info.contact) — vs `git remote -v` = `github.com/tonyfujs/py-xcore`. Today: README badges render from the wrong repo, the documented docs URL (`wb-decis.github.io/py-xcore`) is not where Pages publishes, `CODEOWNERS` names a team that cannot own anything in a personal repo, and issue-template contact links point elsewhere. May be an intended future org home — nothing documents that intent.

#### DOC-3 — `make check` is misdescribed in CONTRIBUTING/README — **Confirmed · Low**

`CONTRIBUTING.md:69` ("lint + typecheck + cov, i.e. what CI runs") and `README.md:41` omit the `openapi` step that `Makefile:80` includes, and "what CI runs" is doubly wrong (CI-4). `CONTRIBUTING.md:140` ("CI runs exactly this") repeats it. The CONTRIBUTING command table also omits `make openapi`, `make contract`, `make release-dry`, `make install`.

#### DOC-4 — "One test file per source module" is broken by its own repo — **Confirmed · Low**

`CLAUDE.md:71` and `.claude/rules/testing-conventions.md:5-6` state the mirroring rule; `tests/test_openapi_contract.py` has no source counterpart and no documented exception. The file is well-motivated (it tests `docs/api/`, not `src/`) — the exception just needs writing down.

#### DOC-5 — Release docs reference a publish step that does not exist — **Confirmed · Low**

`release.yml:207` uploads artifacts "for the publish job"; `release.yml:156-158` reasons about "the PyPI upload go[ing] down with it"; `.claude/commands/release.md:33-34` warns the release "fails at the publish step". There is no publish job: `RELEASING.md:75-78` states the project does not publish to PyPI (`.copier-answers.yml:23`). The upload is arguably pre-wiring for the copier `publish-pypi` job, but three comments describe it as an existing step.

#### DOC-6 — Template-completion state is internally contradictory — **Confirmed · Medium**

`TEMPLATE-NEXT-STEPS.md:52-69`'s "replace the example module" checklist is entirely unmet — `src/py_xcore/example.py`, `tests/test_example.py`, `great-docs.yml` reference sections, `index.qmd`, `user_guide/02-quick-start.qmd`, root `SKILL.md`, `README.md` all still ship `greet`/`parse_names` placeholders — yet a real `feat:` landed and `v0.1.0` was released. The repo simultaneously advertises itself as an unfinished template and a released package; most visibly, the auto-published root `SKILL.md` (SKILL-7) documents a placeholder API for "Python client to the SDMX xcore API". Expected at this stage — but worth an explicit decision (hold releases, or note the state in README).

#### DOC-7 — Housekeeping — **Confirmed · Info**

- `TODO.md` is stale (its task shipped in `4f7cfce`) and has the typo `docs/ sdmc-json` (`TODO.md:10`).
- `great-docs.yml:53` `homepage: "worldbank.org"` lacks a URI scheme.
- Root `SKILL.md:3-5` frontmatter description is a run-on ("…SDMX xcore API Use when working…").
- `CODE_OF_CONDUCT.md` is referenced from nowhere.
- `pyproject.toml:11` `keywords = []`, `:23` `dependencies = []`, inconsistent classifier indentation (`:16-20`) — all tracked in TEMPLATE-NEXT-STEPS §3.
- Fresh clones have no tags (`v0.1.0` exists only on the remote), so `make release-dry` and `.claude/commands/release.md`'s `git describe` step misreport until `git fetch --tags`.

### C. `docs/api/openapi.yaml` accuracy

#### API-1 — D-47's breaking payload-shape switch is invisible in the spec; five deviations are cited nowhere — **Confirmed · High**

`grep 'D-4[4-8]' docs/api/openapi.yaml` → zero hits: **D-44, D-45, D-46, D-47, D-48 are orphans** (44 of 49 ids are cited; these five are not). D-44/D-45/D-48 concern unmodelled verbs/paths — defensible. D-47 is not: `DataOk` (`openapi.yaml:1190-1220`) declares `application/json` (→ `DataMessage`, keyed on `data.structures[]`) and `application/vnd.sdmx.data+csv` only, and nothing anywhere in the spec models or mentions the SDMX-JSON 1.0 shape (`data.structure`, singular) that `Accept: application/vnd.sdmx.data+json;version=1.0.0` triggers per D-47 (`DEVIATIONS.md:482-490`). A generated client will mis-parse that response, and the sniffing rule the register gives (`data.structures` array ⇒ 2.x; `data.structure` object ⇒ 1.0) never made it into the spec. Compounding it, the info.description's content-negotiation bullet (`openapi.yaml:50-56`) asserts "Content negotiation is effectively absent" and cites only D-25–D-28 — the blanket claim D-47 refutes and D-46's cache-correctness reasoning depends on being false. No CI check ties D-nn ids in `DEVIATIONS.md` to citations in `openapi.yaml`, which is why the orphan set was invisible.

#### API-2 — `x-sdmx-deviation` exists on operations only; two documents claim wider coverage — **Confirmed · Medium**

All 15 usages sit directly under a `get:` (one per operation); **zero** on `components.parameters` (`:633-1186`) or schema properties (`:1404-2176`). Against: `openapi.yaml:13-15` ("cross-referenced from the affected operation **or parameter** via the `x-sdmx-deviation` extension") and `README.md:37-38` ("on operations, **parameters and schema properties**"). D-nn ids do appear in parameter/property *prose*, so human readers are served — but the documented machine-readable contract is narrower than advertised. (`x-implementation-status` checks out: 15/15 operations, as claimed.)

#### API-3 — `Component.values` excludes the `null` entries the spec's own prose promises — **Confirmed · Medium**

`openapi.yaml:1670-1677` types `Component.values` as an array of `ComponentValue` (`type: object`), but the normative `compValues` — the array behind `measure.values` and `attribute.values` — explicitly allows **`null` items** (`sdmx-json-data-schema-2.0.0.json:699-705`; `dimValues` correctly has no null branch). The spec asserts the null case itself — `openapi.yaml:1597-1598`: "**A `values` array may contain `null` entries** — an observation referencing that index means 'no value reported'" — but attaches the sentence to `ComponentValue` instead of `Component.values`, the array observations actually index into. A generated model raises on a null entry; a decoder that drops nulls silently shifts every subsequent index — precisely the D-24 failure mode. Unannotated; uncontradicted by the examples only because `TN1:MILLED_RICE(1.0)` has no component with a nullable `values` array.

#### API-4 — `CubeRegion`'s vendor-extension marker is inverted, mirroring D-42's backwards guidance — **Confirmed · High** (see SPEC-2)

`openapi.yaml:2094-2102` puts `x-sdmx-vendor-extension: true` on `include` ("Duplicate legacy spelling of `isIncluded` … Prefer `isIncluded`") and none on `isIncluded` ("Read this one"). The normative 2.0.0 structure schema defines **`include`** on `CubeRegionType` (line 1247, `default: true`); `isIncluded` exists only on `DataKeySetType` (line 3320) — a different type. The labels are exactly backwards, contradicting the spec's own extension contract (`README.md:39-40`: the marker goes "on schema properties SDMX-JSON does not define"). Also contradicted by a captured example: `structure-references-all.json`'s third constraint carries `isIncluded` **only** — so "emitted on the same object" holds for 2 of 3 constraints. Root cause is D-42 (SPEC-2); the fix is two lines here plus one sentence there.

#### API-5 — `DataConstraint` over-generalises `/availability`-only facts, contradicting the repo's own capture — **Confirmed · Medium**

`openapi.yaml:2111-2124`: "**`agencyID` is hardcoded to `\"SDMX\"`**, not the owning agency … `Always `SDMX`, regardless of the dataflow's real agency`", and "`name` differs from `names.en`". This schema also backs `StructureMessage.contentConstraints`/`dataConstraints` (`:2016-2024`) — and in `structure-references-all.json` all three constraints have `agencyID: "TN1"` and `name == names.en`. D-43 is correctly scoped to `dataConstraints[]` (the `/availability` array); the spec generalises it to a shared schema and states it unconditionally. Related unmarked gaps on the same schema: `type` (`"Actual"` in every capture) is not a normative `DataConstraintType` property yet carries no `x-sdmx-vendor-extension` (contrast `isFinal`, correctly marked); `datasetId` — the internal store id D-38 is entirely about — appears on all three `/structure` constraints and is neither modelled nor mentioned.

#### API-6 — `TimeRange` silently drops 2 of 3 normative alternatives, and README's "modelled in full" overclaims — **Confirmed · Low**

`openapi.yaml:2045-2052` declares optional `startPeriod`/`endPeriod` only, with no description or D-nn; the normative `TimeRangeValueType` is a `oneOf` over `{afterPeriod}`, `{beforePeriod}`, `{startPeriod+endPeriod, both required}`. Meanwhile `README.md:78-79` claims "the envelope, the `structures` block, components, **constraints** and the error shape are **modelled in full**" — `DataConstraint`, `CubeRegion`, `KeyValue` and `TimeRange` are all reduced (missing `releaseCalendar`, `dataKeySets`, `components`, `afterPeriod`/`beforePeriod`, …). The reduction is defensible as-built; the "in full" sentence is not, so this class isn't covered by the documented depth-reduction carve-out.

#### API-7 — `dimensions` documented with a `dimensionGroup` level SDMX-JSON 2.0.0 forbids — **Confirmed · Low**

`openapi.yaml:1741-1744` reuses `ComponentsByLevel` (four levels incl. `dimensionGroup`, `:1703-1706`) for both `dimensions` and `attributes`. The normative schema closes the two objects with different level sets: `structure.dimensions` = exactly `dataSet`/`series`/`observation` + `additionalProperties: false` (data schema 340-360); only `structure.attributes` has `dimensionGroup` (372-397). All three captures follow the normative shape. A widening, not depth reduction: generated clients get an impossible `dimensions.dimensionGroup` field.

#### API-8 — `/availability` operations omit the `406` their own parameter documents — **Confirmed · Low**

`UpdatedAfterIgnored` (`openapi.yaml:950-964`, used only by the three availability operations) says "A malformed value still returns **`406`**" — corroborated by D-17. But those operations' response sets are `200/400/404/501/default`; `'406'` appears only on the two `/data` operations. A generated client routes an availability 406 to `UnexpectedError`.

#### API-9 — The `Version` pattern admits the one form its own table calls a hard `400`, and excludes a routable one — **Confirmed · Low**

`openapi.yaml:726-729` `pattern: '^(\*|~|[0-9]+(\.[0-9]+){1,2}\+?)$'` makes `1.0+` pattern-valid, which the table two lines up (`:718-722`) and D-04 record as `400 Invalid SemVer Range`; bare `+` (a routable request → 404 per D-04) is pattern-invalid. A validating client emits the guaranteed-failing form and refuses the reachable one.

#### API-10 — Smaller documentation gaps — **Confirmed · Info**

- `openapi.yaml:1847-1848` repeats the refuted "SDMX-JSON 2.1 deprecates `Information` in favour of `Merge`" claim (see SPEC-1: 2.1's enum retains `Information` and adds `Merge`; zero `deprecated` markers).
- `FormatVersion` (`:1082-1085`) is the only vendor parameter whose prose never says "non-standard" (its five siblings all do, quotably); it cites D-16 (the *unimplemented* entry) rather than D-29 (the non-normative-extension entry).
- `ArtefactType` prose (`:756-781`): lists `all` among "20 further SDMX types" (it is the retired 2.1 wildcard idiom, exactly as D-10 says); `contentconstraint`/`hierarchicalcodelist` in the Populated/404 lists are SDMX 2.1 spellings, unnoted; the item-level operation reuses the parameter without noting the standard restricts the item path to item-scheme types.
- `error-vocabulary.json` is duplicated as an inline `value:` example (`:1297-1300`) instead of `externalValue` like the other 12 example references — a drift hazard.
- `StructureMessage.$schema` (`:1973-1974`) carries no note although it is not a normative top-level property and D-32 says its value is wrong; `AvailabilityMessage` cites D-32, `StructureMessage` does not. `AvailabilityMessage.errors` lacks the "never observed" note `DataMessage.errors` carries.
- `AvailabilityOk` (`:1269-1271`) repeats D-32's mis-attributed branch claim (see SPEC-9).

### D. Normative-baseline accuracy: `DEVIATIONS.md` vs SDMX-JSON 2.0.0 / SDMX-REST v2.0.0

The single highest-value follow-up for everything marked Plausible below: diff the claims against the `sdmx-twg/sdmx-rest` **v2.0.0 tag**'s `doc/*.md` and `api/sdmx-rest.yaml` — one pass settles every remaining version-attribution question (§6).

#### SPEC-1 — All four "2.0.0-vs-2.1" rows describe *object closure* as *vocabulary removal* — **Confirmed · High**

`DEVIATIONS.md:659-666` (and `PROVENANCE.md:32-36`) claim `isSequence`/`isMultiLingual` were "removed in 2.1", and that component `type` and `timeDimension.position` are "2.0.0 only". The schemas say otherwise:

- `isSequence`/`isMultiLingual` exist in **both** 2.0.0 and 2.1 structure schemas, one-for-one in the same four definitions (`BasicComponentTextFormatType`, `CodedTextFormatType`, `CodingTextFormatType`, `SimpleComponentTextFormatType`). They were never on `TimeTextFormatType` (property set `endTime`/`startTime`/`dataType`/`sentinelValues` at both versions) — which is where the service emits them. Nothing was removed; 2.0.0 tolerates the keys (open objects), 2.1 rejects them (`unevaluatedProperties: false`).
- A component `type` property exists in **neither** version — the only `type` properties in either structure schema are on link items and `AnnotationType`.
- `position` is defined on ordinary `DimensionType` in **both** versions and on `TimeDimensionType` in **neither** — wrong on both halves of the row.
- `action: "Information"` (`:664`): the 2.1 data schema's enum is `["Merge","Replace","Delete","Append","Information"]` — still valid; 2.1 **added** `Merge` and deprecated nothing (`deprecated`: 0 occurrences).

The one real mechanism: `unevaluatedProperties` goes 0/0 (2.0.0 pair) → 23/134 (2.1 pair). The rows' verdicts ("not a deviation against the 3.0 baseline") all survive; every stated reason is wrong. A maintainer "fixing" the service against these rows would chase phantom removals and miss the closure semantics.

#### SPEC-2 — D-42 tells clients to read the wrong key: `include` is normative on cube regions — **Confirmed · High**

D-42 (`DEVIATIONS.md:641-642`) observes both keys on `cubeRegions[]` and instructs "Read `isIncluded`". The 2.0.0 structure schema defines **`include`** on `CubeRegionType`/`CubeRegionKeyType`; `isIncluded` exists at exactly one place — `DataKeySetType` — a different type (2.1 identical). The entry is also filed in §F, whose premise is "undefined keys that 2.0.0 tolerates" — true of `isIncluded`, not `include`, so the section and the entry contradict each other. And `structure-references-all.json`'s third constraint carries `isIncluded` only, so "both are always present" also fails. Correct guidance: read `include`, fall back to `isIncluded`. `openapi.yaml` mirrors the inversion (API-4).

#### SPEC-3 — D-20 counts the SDMX 3.1-only `/registration` resource as a v2.0.0 deviation — **Confirmed · High (version-explicit reference conflict)**

The REST reference marks `registration` "*(SDMX 3.1)* … New in 3.1 as a first-class REST resource". Against the register's declared baseline (`DEVIATIONS.md:12`), an unrouted `/registration` is not a deviation — the same reasoning the register applies to `asOf` at `:665`. "SDMX specifies 404" also overstates: the normative 2.0.0 status table has no 404 row at all (its only mention *discourages* 404 for empty results); 404-for-unknown-artefact is tabulated in 2.2.x material. With `/registration` removed the `breaking` label is unsustainable. Downstream, `openapi.yaml:74-76` and `README.md:59` say "**All six SDMX 3.0 read resources** are described" — under v2.0.0 there are five; `/registration` is 3.1.

#### SPEC-4 — D-11 misstates the `attributes` default and over-claims its evidence — **Confirmed (default, vs 2.2.2 text) · High**

`DEVIATIONS.md:202-203`: "`attributes` ∈ dsd|msd|dataset|series|obs|all|none, **default `all`**" — repeated at `openapi.yaml:878`. The normative parameter table gives the default as **`dsd`** (`docs/sdmx-api/references/data.md:29`; only `measures` defaults to `all`); no source supports `all`. The enumeration also omits the legal `{attribute_id}` values — which matters, because whether a *legal* component-ID value also strips silently is the sharpest untested case of the entry's own defect. "Each selects an attachment level" is wrong for `dsd`/`msd`/`all`/`none`. And `:213-214` counts `msd`/`series` as strip evidence while the register's own appendix (`:700-701`) concedes `series` is unfalsifiable on this fixture (`msd` returning nothing there is likely *correct*). The core finding — `attributes=TYPO` → 200 + silent data loss — stands. (D-12 parallels: its `measures=none` example shows *standard* behaviour, not a defect; `{measure_id}` untested; its default `all` is right.)

#### SPEC-12 — D-06 explicitly disclaims a real, unregistered deviation: the `/data` default packaging — **Confirmed · High**

`DEVIATIONS.md:183-184,194`: the default response "is already flat with `AllDimensions`-style keys … **Not a standards deviation in itself**". The standard's default is the other way: `dimensionAtObservation` defaults to **`TIME_PERIOD` when the DSD has one** (`data.md:23` verbatim; REST reference concurs), and the register itself establishes the antecedent ("`TIME_PERIOD` *is* DSD position 3", `:158`). The captures confirm the flat default: `data-empty.json` was requested with **no** parameters (`tests/test_openapi_contract.py:230-237`) and is flat; `data-series.json` needed an explicit `dimensionAtObservation=TIME_PERIOD`. A conformant client expecting series-grouped output silently gets a flat message — a breaking-class deviation the 49-entry register does not carry. (Caveat: the parameter-free capture is an empty dataset; one re-probe of a non-empty default response makes this certain.)

#### SPEC-13 — D-10 is not a deviation: both observed behaviours are standard-conformant — **Confirmed · Medium**

D-10's normative claim (`*` is the 3.x wildcard; `all` was the 2.1 idiom) is correct, but the gloss "stricter than the standard in one place and looser in another" (`:172-173`) is wrong on both examples: `/structure/all/…` → `400` is exactly right (`all` is not in the `structureType` enum), and in `/availability/…/1.0/all` the token lands in the `{key}` slot where the grammar makes it a literal dimension value — an empty match is correct. The only residue (200-instead-of-204 on empty) is already D-19's. D-10 is a legacy-client compatibility trap — the genre the register files under "What is not a deviation" (cf. its own `asOf` row). Relocating it changes the summary counts.

#### SPEC-14 — D-08's "unvalidated in both directions" is half wrong — **Confirmed · Medium**

Trailing-omission wildcarding is standard-**mandated**: "Any dimension value omitted at the end of the Key is assumed as equivalent to a wildcard" (`data.md:22`; REST reference concurs). So `…/ASIKHM005.TONES` → 200 with FREQ wildcarded is required behaviour, not a defect; only the over-long direction (silent truncation) is a genuine deviation — `data-loss` survives on that half. The entry's practical advice ("key covers non-time dimensions only; filter time via `c[TIME_PERIOD]`") is attested correct against every normative key example.

#### SPEC-15 — D-04 presents invalid version syntax as rejected-legitimate forms — **Confirmed · Medium**

`1.0+` (`:118`) and `X.Y+` (`:122-123`) are not valid SDMX version tokens: `+` marks a stable three-part version and cannot follow a two-part prefix (`querying_versions.md:104-106`: "`2.3+` Use `2.3+.0` instead"; the machine-extracted version grammar admits no `X.Y+` branch). Roughly 4 of the 7 evidence rows may show *conformant* rejections (a service need not normalise `1.0.0` against a stored two-part `1.0`; `+` matches only three-part stable versions). The genuinely non-conformant residue — refusing percent-encoded `%2B` and leaking a node-semver error — is real and keeps the entry alive at `breaking`, but it over-claims. Its opening normative sentence (`*`/`+`/`~`/explicit) is attested correct. (`openapi.yaml`'s Version pattern compounds this — API-9.)

#### SPEC-16 — D-07 inverts the standard's encoding advice; the key-OR operator itself needs the v2.0.0 tag — **Confirmed (encoding) / Plausible (operator) · Medium**

The REST reference says the opposite of the entry: "URL-encode [the key] whenever you programmatically build it (`:` and `+` in particular)" — it is *this service* (per D-04) that requires `+` raw; attributing that to the standard is inverted. The entry also conflates the key grammar with the `c[…]` filter grammar ("OR/AND joiner in key **and filter** expressions"), which the reference explicitly separates ("These are different grammars"). Deeper: whether `+` is the key-OR operator in 2.0.0 at all is contested — the 2.2.2 normative mirror gives `,` the multiple-values role (`data.md:39`, worked multi-key example with commas) and assigns `+` no key role at all ("`+` means three different things", none key-OR), while the generic reference lists `A+B` OR without version scoping. If comma is the 2.0.0 operator, the service's comma handling is conformant and D-07's normative side inverts entirely. The observed arithmetic is consistent with both readings; settle against the v2.0.0 `KeyType` pattern.

#### SPEC-5 — "The SDMX 3.0 `/data` parameter set is exactly {8}" contradicts the register's own line 697 — **Confirmed (internal) · Medium**

`DEVIATIONS.md:672-676` — the sentence the whole "anything else is an extension" rule hangs on — excludes `reportingYearStartDay`, which `:697` lists as **untested standard surface on `/data`**. Exactly one can be right: the set is nine and "exactly" is wrong (the likelier reading — the parameter exists to disambiguate the `c[TIME_PERIOD]` range grammar 2.0.0 introduced), or line 697 is misfiled among standard gaps.

#### SPEC-6 — Section D never states the SDMX-JSON 2.0.0 error-body requirement, weakening D-21 and D-33 — **Confirmed · Medium**

Both 2.0.0 schemas define it precisely: a top-level **`errors[]`** of status-message objects with **required numeric `code`** (data schema lines 25, 188-192; structure schema 399-407; the member is `errors` — `statusInformation` appears in neither schema). The register reports that *some* error bodies are malformed JSON (D-21) and that 404s are undifferentiated (D-33, `breaking` on grounds that meet its own `cosmetic` definition), while omitting the stronger true statement: **no error body this service emits is a conformant SDMX-JSON error message** — `{"message": …}` is the wrong container and lacks the one required member. Grounding D-33 on that would also justify its severity.

#### SPEC-7 — D-16 contradicts its sibling D-29 on `formatVersion`, and its `includeHistory` evidence is fixture-confounded — **Confirmed · Medium**

D-16 files `formatVersion` under `unimplemented` ("standard surface that is absent") — but it is a documented **non-normative extension** (the extension doc says so verbatim), which D-29 (`:349`) states correctly. And "includeHistory accepted and ignored" is inferred from a single-dissemination seed fixture where one dataSet and no vintages is what a *conformant* service returns — only the absent `validFromDate` is real signal. (`includeHistory` **is** correctly identified as SDMX 3.0 surface.)

#### SPEC-8 — D-15: conformant behaviour presented as an anomaly; a real deviation missed — **Confirmed · Medium**

`:308-309` complains the `/availability` context segment is "mandatory here, unlike every other resource" — that is what the standard requires (availability defines no default context; `/data` defaults to `*`). Conversely the service's own error message (`:305`) advertises `'*'` as an acceptable availability context, which the standard explicitly disallows ("no `*`" for this resource) — a genuine deviation the entry does not flag. The context enumeration itself is correct.

#### SPEC-9 — D-32/PROVENANCE swap which endpoint advertises which schema URL — **Confirmed · Medium**

The actual per-endpoint `meta.schema` values, from the captures:

| Endpoint | `$schema` | `meta.schema` |
|---|---|---|
| `/data` | `json.sdmx.org/2.1/…data-schema.json` | `…/sdmx-json/`**`master`**`/data-message/tools/schemas/2.0.0/…` |
| `/availability`, `/metadata` alias | *(absent)* | `…/sdmx-json/`**`sdmx3.0.0`**`/data-message/…` (a **data** schema for a constraint body) |
| `/structure` | `json.sdmx.org/2.1/…structure-schema.json` | identical to `$schema` |

D-32 (`:617-618`) attributes the `sdmx3.0.0` 404 to `/data`; `/data` actually advertises the `master` URL — byte-identical to the vendored data schema's own declared `id`, i.e. a faithful echo of the normative self-identifier, not a service invention. The `/structure` row's "same" is ambiguous, and "two different versions are declared in one document" holds only for `/data` (for `/structure` the two URLs agree). `PROVENANCE.md:55-58` repeats it in the singular when there are three distinct values; `openapi.yaml:1269-1271` carries it downstream. Network check (2026-08-26, via this container's proxy): **both** raw.githubusercontent URLs 404 today, so the dead-URL substance survives the correction; `json.sdmx.org` was unreachable through the proxy (unverified).

#### SPEC-17 — Severity labels contradict the register's own legend in several places — **Confirmed · Low**

- D-02: legend says `unimplemented` = "Honest, but incomplete" (`:45`); the entry's closing sentence says "worse than absent: it returns `200` for a question it does not answer" (`:88`) — that is `breaking`/`data-loss`.
- D-13 (`data-loss`) vs D-18 (`breaking`): identical failure mode; D-18's own wording matches the `data-loss` definition. D-07/D-09 likewise describe undetectable wrong/partial results under 2xx yet are filed `breaking`.
- D-29 (`cosmetic`) vs D-31 (`breaking`) for the same non-normative `format=` parameter; D-25 (`breaking`) vs D-26/D-27 (`cosmetic`) for the same missing-media-type defect (defensible by traffic — unstated).
- D-23 `breaking` is justifiable only against 2.2.x clients, outside the declared baseline; the register never states that severity is impact-based rather than baseline-based.
- "Vendor extensions" (D-14 `:265`, D-23 `:283`, `:666`) is the wrong term for parameters standardised in a later revision of the same standard.

#### SPEC-18 — Framing and precision nits — **Confirmed · Low**

- Preamble `:16-18`: the service's media type confirms the **payload** baseline, not the REST baseline — the media-type version suffix identifies the SDMX-IM version. The choice of REST v2.0.0 over 2.1.0 (both target SDMX 3.0) is never argued, and ~4 entries hinge on it.
- Method (`:28-38`) states no ID-numbering policy, so the deliberate non-monotonic ordering (D-06 after D-10; D-23 mid-Section-C) reads as an error. One sentence fixes it.
- D-19: its 206 half rests entirely on `limit`/`offset` (non-2.0.0 by the register's own account) and never states that neither 206 nor `Content-Range` exists anywhere in SDMX-REST; the 204 claim is normatively a SHOULD, rendered as a flat requirement.
- D-36: "No `406` for an unsatisfiable language" implies a requirement that exists only in a non-normative extension — while missing its genuinely normative hook: `meta.contentLanguages` is defined as "all languages **used anywhere in the message**", which echoing `zz` violates semantically (arguably above `cosmetic` on that grounding).
- D-47's title reads as though honouring `Accept: …version=1.0.0` were the fault; it is a registered format (SDMX-JSON 1.0 / SDMX 2.1), so serving the 1.0 shape is *correct* negotiation — the deviation is purely the unlabelled switch (real, and `breaking`).
- D-13's "an unknown component id should be rejected" is an inference from 400/422 semantics stated as a citation. D-23 misses its strongest evidence: the standard's `series_key` sort keyword explicitly contemplates sorting in series mode, contradicting the service's refusal message. D-09 has no normative backing either way (partial-union behaviour is unspecified) and should be labelled an interoperability hazard, not a confirmed deviation.
- Section F small items: D-24's "(no params)" row was captured with `?dimensionAtObservation=TIME_PERIOD`, and its `5541424`/`198984` pairing mixes flat and series key shapes; D-38's "internal note" exists only on `structures[].dataset`; D-41 understates (the low-precision constraint also ends a **day early**: `2017-12-31T00:00:00` vs `23:59:59.999`); appendix `references` row's "`all = parentsandsiblings ∪ descendants`" omits the `ancestors` leg (`:695` admits it was never tested).

### E. Vendored skills

#### SKILL-1 — The sdmx-json skill validates against 2.1.0 by default; nothing says how to validate against the repo's 2.0.0 baseline — **Confirmed · High · repo-integration**

`docs/sdmx-json/scripts/validate_message.py:345-349` defaults to the bundled 2.1.0 schemas; the `--schema` override (`:407`) is generic. `docs/sdmx-json/SKILL.md:136-140` shows only no-flag invocations; the sole `--schema` example (`cookbook.md:195`) is a placeholder. Zero occurrences of `docs/api` or `2.0.0` anywhere under `docs/sdmx-json/`. The repo *does* warn (`CLAUDE.md:103-105`, `docs/api/README.md:45-47`, `docs/api/schemas/PROVENANCE.md:16-41` — mutually consistent "don't validate against 3.1" warnings), but no file gives the correct invocation (`… --schema docs/api/schemas/sdmx-json-data-schema-2.0.0.json`), and the warnings live outside the skill, invisible to an agent that loads only `docs/sdmx-json/`. The script itself is honest about being a 2.1.0 tool (`:381-384`).

#### SKILL-2 — sdmx-json claims "2.0/2.1 in depth" / "2.0.0 near-identical" but contains unqualified 2.1-only claims — **Confirmed · High · upstream-mirrored**

`docs/sdmx-json/SKILL.md:3` ("2.0/2.1 in depth"), `:32` ("2.0.0 near-identical"). Measured counter-example: `references/common-elements.md:104` asserts "The schemas enforce this via a `specificationExtensions` patternProperty `^x-` plus `unevaluatedProperties: false` — a non-standard key without `x-` fails validation", unqualified. Counts across all five schema files: `unevaluatedProperties`/`specificationExtensions` = **0/0** in both 2.0.0 schemas vs 23/23, 134/134, 13/13 in the three 2.1 schemas. In 2.0.0 the objects are open and un-prefixed extension keys pass — the opposite of the claim. (The repo's own `PROVENANCE.md:32-34` states the version boundary correctly.)

#### SKILL-3 — sdmx-api presents 2.2.x-only parameters as standard, contradicting the repo's baseline notes — **Confirmed · High · upstream-mirrored (the contradiction is repo-integration)**

`docs/sdmx-api/references/data.md:15` puts `{offset}`, `{limit}`, `{sort}`, `{asOf}` in the normative URL template; rows `:32-35` document them with no version annotation (the only version marker in the file is the banner). `docs/api/DEVIATIONS.md:665-666` states the opposite for the repo's baseline. An agent using this skill to judge the xcore service will misclassify vendor/post-baseline surface as standard. Scope note: `detail=raw` and `metadataproviderscheme`/`metadataprovisionagreement` are **not** part of this finding — the repo's own `openapi.yaml:666-669,1115-1126` shows those are legitimate SDMX 3.0-era items.

#### SKILL-4 — Dead references throughout the vendored skills — **Confirmed · Medium · mixed locus**

- Four samples cited but not bundled in `docs/sdmx-json/`: `exr-cross-section` (`data-message.md:255`), `generated-sample.json` (`:258` — offered as "a ready-made negative fixture"), `constructed-sample2.json` (`metadata-message.md:40`), `constructed-sample.json` (`:93`). Consequence: **no metadata-message sample ships at all**, and a documented bug in the shipped `exr-action-delete.json` fixture is explained via the absent file.
- `evals/run_selftest.py` — cited as the verification authority for the upstream corrections (`structures.md:8`, `metadata.md:11`; hardcoded in `sync_references.py:128-129`) — does not exist here, so the substantive `/metadata` URL corrections are asserted, not verifiable.
- Cross-references to a `sdmx` skill not vendored here: unhedged at `docs/sdmx-api/SKILL.md:3,21`; hedged correctly at `docs/sdmx-json/SKILL.md:160`; `common-elements.md:154` cites a specific file ("rest-api.md lines 533-534") that does not exist in this repo.
- `docs/sdmx-json/assets/schemas/PROVENANCE.md:12-23`'s refresh recipe writes to `skills/sdmx-json/…` — a path that does not exist here (the skill lives at `docs/sdmx-json/`).

#### SKILL-5 — The vendored regeneration/staleness tooling cannot run from this repo's layout — **Confirmed · Medium · repo-integration**

`docs/sdmx-api/scripts/extract_grammar.py:34-37` computes `SPEC_PATH = <repo>/api/sdmx-rest.yaml` (absent); `build()` reads it before the `--check` branch, so `--check` raises `FileNotFoundError` instead of reporting staleness. `sync_references.py:27-30` computes `DOCS = <repo>/doc` (absent); `--check` then reports all 12 mirrored files as spurious "unexpected" entries, and non-check mode prints "Synced 0 reference files" and **exits 0** — a silent no-op that looks like success. Also: the "(OpenAPI 2.2.2, SDMX 3.1)" banner is hardcoded (`sync_references.py:118-119` — a future resync against newer upstream stamps a false version; this is the mechanism behind `content_negotiation.md`'s banner clash), and both scripts degrade the commit sha to the string `"unknown"` rather than failing.

#### SKILL-6 — Provenance/attribution is claimed for all three skills but exists for one — **Confirmed · Medium · repo-integration**

`pyproject.toml:144-147` ("verbatim third-party copies (see each skill's SKILL.md and **PROVENANCE.md**)") and `.pre-commit-config.yaml:53-54,73-74` ("the PROVENANCE.md files assert the schemas are unmodified copies") — but among the skills only `docs/sdmx-json/assets/schemas/PROVENANCE.md` exists. `docs/openapi/` and `docs/sdmx-api/` have no PROVENANCE, no license, no attribution (license/copyright grep: zero hits), despite sdmx-api being a byte-mirror of SDMX-copyrighted material. Sharpest case: `docs/openapi/scripts/oas_lint.py` sits on the `make openapi`/`make check` path (`Makefile:49`) — third-party executable code that is simultaneously ruff-excluded, whitespace-hook-excluded, unattributed, and pinned to no upstream commit, so its staleness cannot even be detected. Within sdmx-api, the grammar and the prose are pinned to two different upstream revisions (`grammar.json` `generated_from.commit` = `23cdeec…` vs "mirrored at commit `fd0f0a5`" in all 12 banners) with no document reconciling them.

#### SKILL-7 — Root `SKILL.md` publishes placeholder API docs to agents — **Confirmed · Medium · repo-integration**

Root `SKILL.md` documents `greet`/`summarise_lengths`/`parse_names` under the description "Python client to the SDMX xcore API", still carries the `DELETE-ME` comment (`:12-20`), and is auto-published to the docs site (`great-docs.yml:80-83`, no `skill.file` override) — consumers' agents get curated misinformation. Known-open template task (`TEMPLATE-NEXT-STEPS.md:67`); see DOC-6.

#### SKILL-8 — Skill-internal inconsistencies — **Confirmed · Low · upstream-mirrored**

- "the 35 artefact types" (`docs/sdmx-api/SKILL.md:36`) counts the `*` wildcard; the enum holds 34 real types + `*` (`structures.md:35` itself lists 34 with `*` as the default).
- `tips.md:37` recommends `application/vnd.sdmx.genericdata+xml;version=2.1` — the exact SDMX 2.1 Generic flavour `SKILL.md:145-146` says is "deprecated in 3.0. Do not offer them as current options."
- `content_negotiation.md:22-24,43` uses `version=2.0.0`/`3.0.0` examples under a hardcoded "(OpenAPI 2.2.2, SDMX 3.1)" banner while every sibling uses `2.1.0`/`3.1.0`. Coincidentally those are the *right* values for this repo's service — undocumented luck.
- `maintenance.md` is the only reference file without an H1 (starts at `##`, line 5); preserved by resync.
- Frontmatter drift: `docs/openapi/SKILL.md` is name+description only (no `compatibility`/`metadata`) despite shipping the CI-path linter; only sdmx-api declares `allowed-tools` — with `${CLAUDE_SKILL_DIR}`, which never resolves here (SKILL-9).

#### SKILL-9 — The skills are documentation-by-convention, not wired into Claude Code — **Confirmed · Info · repo-integration**

No `.claude/skills/` directory; zero references to the three skills from `.claude/settings.json`, `commands/`, or `rules/`. The entire integration surface is two descriptive lines (`CLAUDE.md:81-82,104`). Nothing loads them; an agent must be told to read them. Whether to wire them in is a design choice — currently it is implicit.

## 4. Verified correct

The user's core question was whether SDMX-JSON 2.0.0 and the SDMX 3.0 REST API are correctly documented. Beyond the findings above, the following was checked and **holds**:

**Toolchain (ground truth for CI-1):** with all groups installed, `make openapi` passes both validators, the offline pytest lane passes 41 tests at 100 % coverage, and mypy strict is clean — the code and spec are internally valid.

**DEVIATIONS.md structure:** exactly 49 `### D-` headings, D-01–D-49, no gaps or duplicates; severity tallies 6/17/7/19 match the summary table **including set membership entry-by-entry**; "fix these six first" is exactly the six data-loss entries; all internal D-nn cross-references resolve. §F preamble counts are exact (`additionalProperties` 8 data / 2 structure, all `false`; `unevaluatedProperties` 0/0 vs 23/134 in 2.1). Probe count (~285) agrees with `openapi.yaml`; example provenance is reproducible via the test suite.

**Reproduced/verified payload claims:** D-49 reproduces **exactly** — `availability-empty.json` fails the vendored 2.0.0 structure schema with 3 errors at precisely the documented pointers (`keyValues[1..3].values` vs `minItems: 1`), matching `KNOWN_SCHEMA_VIOLATION` (`tests/fixtures/fxtr_openapi.py:78-82`); `availability-exact.json` and `metadata-alias.json` validate clean; the recommended fix is schema-supported (the `anyOf` permits omitting `values`). D-39 (`isFinal`: 0 hits in all five schemas, emitted always `false`), D-40 (`contentConstraints` absent from both structure schemas; `dataConstraints` defined; observed split exact), D-41 (three timestamp precisions verbatim, epoch sentinel, `obs_count "0"`), D-43 (verbatim on all three availability payloads — and `/structure` gets all three things right, supporting the two-code-paths thesis), D-38 (`_id` at both sites in all three data examples; both `CC_A_…_DSET_<oid>` ids), D-24 row 1 (URL and orderings verbatim). Both advertised raw.githubusercontent `meta.schema` URLs return **404** today, supporting D-32's dead-URL substance.

**REST-surface accuracy:** all 15 path templates match the 2.0.0 grammar (including the three normative `/metadata` shapes, correctly spelled, and the vendor `/metadata/{context}` alias explicitly labelled as such); `SchemaContext`'s six values, `DataContext`'s four, `References`' set (and the register's set-relations claim), `AvailabilityReferences`' "eight values" (confirmed at exactly 8 three independent ways), `Mode`'s enum+default, `IncludeHistory`, `FirstN`/`LastNObservations`, `DimensionAtObservation`, and the `SeriesKey` as-built grammar all check out; `Limit`/`Offset`/`Sort`/`Format`/`AsOf` are all explicitly labelled non-standard. No `204` is declared anywhere (D-19 holds); `/registration` ops declare 400-only (D-20's observation holds); the 501 overload, 431-on-data, single-500-on-structure, and no-`headers:` choices all match the register. Media-type strings in D-25/D-26/D-27/D-47 are **character-exact** against the version-explicit SDMX 3.0 registrations, and `StructureOk`'s dual media-type declaration correctly encodes the D-26 wildcard fallback.

**openapi.yaml schema fidelity:** 15 of 17 data-side schemas transcribe the normative definitions faithfully or with correctly-annotated divergences — notably `ObservationsMap` (key regex character-identical to the normative `patternProperties`), `ComponentValue`, `DataSet`, `Meta`, `Annotation` (every vendor-type row example-verified), `VendorDatasetRef`, `Error`; `KeyValue` is exemplary (mutual exclusivity, D-49 quote, ordering and unsorted-values claims all verified). The `DataMessage` "validates cleanly against the normative 2.0.0 schema" claim survives a constraint-by-constraint manual pass and is enforced by the offline test suite. `MaintainableArtefact`, `StructureMessage` (all nine artefact array names normative-spelled), `TimePeriodBound`, `AvailabilityMessage` pass.

**Sections D/E trap-avoidance:** D-44/D-45/D-46/D-48 (HEAD, OPTIONS, Vary, service root) and D-37 (ETag) are all correctly framed as HTTP practice, labelled cosmetic, with no phantom SDMX mandate — two even under-cite SDMX prose that would support them. D-22, D-25 (including the streaming-vs-buffering diagnosis), D-26, D-28, D-29, D-30, D-13's operator sub-claims, D-23's `+`-join grammar, D-14's extension framing, D-16's first sentence, D-17 (a clean falsifying probe), D-15's context enumeration, D-12's shape claims, D-05 (whose severity is if anything generous — the nested-item requirement is *stronger* than stated: item **plus ancestors**, `isPartial=true`), and the preamble's SDMX-JSON 2.0.0↔3.0 / 2.1.0↔3.1 pairing are all attested accurate. The appendix's `detail`/`references` orthogonality and `mode` rows are correct.

**Vendored skills:** all 22 relative markdown links across the three skills resolve; all six sdmx-json self-test fixtures exist and match both scripts' expectations; `docs/api/schemas/PROVENANCE.md` is exemplary (correct upstream paths, a refresh recipe that works *for this repo*, quantified 2.1-vs-2.0.0 justification, correct identification of `unevaluatedProperties` as the 2.1 change); the `.gitattributes`/pre-commit/ruff exclusion triple genuinely mirrors itself as claimed; all workflow action pins are full SHAs with `# vX.Y.Z` comments; `great-docs.yml` `reference.sections` matches `__all__`.

## 5. Intentional choices — reviewed, deliberately not flagged

- `openapi.yaml` hand-transcribes its 25 schemas instead of `$ref`-ing the vendored normative schemas — rationale documented in `docs/api/README.md:75-100` (the "modelled in full" sentence is the exception — API-6).
- Write verbs absent from the spec — documented in the info.description scope note and DEVIATIONS' "Unverified surface" ("describing an endpoint that was never exercised would be fabrication").
- `examples/` and `schemas/` minified/`-text`/hook-excluded — deliberate byte-verbatim capture policy.
- `make contract` deliberately not in `make check`; coverage deliberately not in pytest `addopts`; `ArtefactType` deliberately not an `enum`.
- The placeholder example module's existence — a known template state; the *contradictions* it creates are DOC-6/SKILL-7, not the module itself.
- Normative `required` sets and `additionalProperties: false` closures not transcribed into openapi.yaml — pure constraint reduction, correct for an as-built description (except where it invents a property — API-7).

## 6. Not verified (requires network, live service, or upstream access)

- Every live-service behaviour claim in DEVIATIONS.md — re-verification needs `make contract` against the QA instance.
- **The v2.0.0 tag diff** (highest value): `sdmx-twg/sdmx-rest` v2.0.0 `doc/data.md` + `api/sdmx-rest.yaml` would settle in one pass: the key-OR operator (SPEC-16), the `attributes` default (SPEC-4), `reportingYearStartDay` membership (SPEC-5), the `limit`/`offset`/`sort`/`asOf` version attributions, and the v2.0.0-vs-2.1.0 baseline question (SPEC-18).
- Upstream commit hashes in `docs/api/schemas/PROVENANCE.md` (`7b6924ab…` @ `2.0.x`) and sdmx-api's two commits (`23cdeec…`, `fd0f0a5`).
- One re-probe to make SPEC-12 certain: `GET /data/dataflow/TN1/MILLED_RICE/1.0` with no parameters on a non-empty result — flat (`dataSets[].observations`) confirms the deviation; grouped (`dataSets[].series`) refutes it.
- `https://json.sdmx.org/2.1/sdmx-json-structure-schema.json` liveness (unreachable through this container's proxy).

## 7. Appendix — commands run

All in this container, working tree `main` @ `37ded4b`, clean before and after (no tracked file modified; `uv sync` always `--locked`):

```
git status --porcelain && git tag -l && git ls-remote --tags origin
uv sync --locked                       # CI's dev-only environment
uv run python -m pytest -m "not integration" --cov ...   # FAILS: ModuleNotFoundError httpx (collection)
uv run python -m mypy                  # FAILS: 5 errors in 2 files
uv sync --locked --all-groups          # full environment
make openapi                           # OK (both validators)
uv run python -m pytest -m "not integration" --cov ...   # 41 passed, coverage 100%
uv run python -m mypy                  # Success: no issues in 9 source files
python - <<jsonschema validation>>     # availability-empty vs structure schema: exactly 3 errors (D-49)
                                       # availability-exact, metadata-alias: 0 errors
python - <<meta.schema extraction>>    # per-endpoint table in SPEC-9
curl -sI <the three advertised schema URLs>   # raw.githubusercontent (master, sdmx3.0.0): 404, 404; json.sdmx.org: unreachable
GitHub Actions API                     # run 1 on main (4f7cfce): Typecheck + Test 3.11/3.12/3.13/3.14 failed; Lint, Build passed
```
