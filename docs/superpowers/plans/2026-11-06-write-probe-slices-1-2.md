# Write API Stage 2, part 1 — auth matrix and structure create — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Probe QA's authentication and structure-create behaviour inside the `PYXCORE_TEST` sandbox, and document what is observed. When this plan is done, the published page shows an Authorize button and the `POST` structure operations, and writes can be executed from it behind their own switch.

**Architecture:** Stage 1 built the write-capable probe runner. This plan first closes the tooling gaps the Stage 1 reviews left open (Tasks 1–5). It then runs slices 1 and 2 of the spec's §4.2. In each slice:

- Every check is a **control** in `docs/api/probes.yaml`, under the ID the test plan already assigns (`API-AUTH-01`, `API-SMAINT-01`, …). Its `standard` block states what SDMX-REST v2.0.0 or HTTP requires, and its `observed` block starts equal to `standard`, as the hypothesis under test.
- The user runs the slice in their own terminal, with `XCORE_TOKEN` set.
- The agent reads the redacted results and triages each control:
  - one that holds stays a control;
  - one that regresses becomes a `D-nn` register entry and a probe.
- The slice is then documented in `openapi.yaml` and committed in one commit.

Slices 3–7 depend on what slice 2 finds (accepted formats, whether the sandbox agency works at all), so they get their own plan (Task 12).

**Tech Stack:** Python 3.11, pytest, mypy `--strict`, ruff, httpx, curl (through `scripts/run_api_probes.py`), pysdmx (fixture validation), jsonschema, OpenAPI 3.1, Swagger UI 5.32.15, Posit Connect `manifest.json`.

**Spec:** `docs/superpowers/specs/2026-11-04-xcore-write-api-docs-design.md`. Read §4.1, §4.2, §4.3, §4.5, §5 and §9 before any task. Where this plan and the spec disagree, the spec wins.

## Global Constraints

- **Writes go out only on the user's go-ahead at the time**, using a token they set in their own shell (`XCORE_TOKEN`). The agent never asks for, sees, prints or stores the token. Tasks 7 and 10 are hand-offs: the agent stops and the user runs the command.
- Probes write only to the **sandbox agency `PYXCORE_TEST`**, with artefact IDs prefixed `PROBE_`. They never write `TN1:MILLED_RICE`, `WB.DEC:DF_WDI_LABOR` or `WB.DEC:DF_WDI_POPULATION`. Every write passes `scripts/_sandbox.py::check_write`.
- **As-built:** nothing that wasn't probed gets documented. An operation documents exactly the responses that were observed.
- **Baseline:** SDMX-REST **v2.0.0** and SDMX-JSON **2.0.0**. Use HTTP (RFC 9110) where SDMX is silent.
- **One commit per slice**, holding everything that slice changes: probes, examples, `D-nn` entries, the `openapi.yaml` operations and prose, and the tests. A new `D-nn` is cited in `openapi.yaml` in the same commit (`test_every_deviation_is_cited_or_explicitly_exempt`).
- **Severity labels:** `data-loss`, `breaking`, `unimplemented`, `cosmetic`. A security defect (for example, a write accepted without a token):
  - tell the user **at once**, before anything else is done;
  - the first one adds a `security` label (spec §4.5).
- **Every commit that touches `docs/api/`** refreshes `docs/api/manifest.json`:
  - with `uv run python docs/api/_manifest.py --update` once Task 1 lands;
  - before that, with the checksum-only procedure in Task 1, Step 0.

  Never run `make api-manifest` (rsconnect) on this machine.
- **Line endings:**
  - Files a script writes use `newline="\n"`.
  - `docs/api/examples/**` is byte-verbatim (`-text` in `.gitattributes`): copy captured bodies byte for byte (`cp`), never through an editor.
- **Tooling rules:**
  - mypy `--strict` over `src/`, `scripts/` and `tests/`.
  - ruff: E501 at 88; Google docstrings (`D`); bandit (`S`) also runs on tests, so name test secrets `credential`.
  - mccabe ≤ 10.
  - `pytest.raises(..., match=...)` always.
  - Conventional Commits.
  - No `# noqa` or `# type: ignore` without a comment saying why.
- **Code blocks here are dedented.** The repository's pre-commit hook formats Python inside markdown at top level. So a snippet meant to sit inside a function or a class (a method, or the `--update` branch of `main`) is shown without its leading indentation. Indent it to where the step says it goes.
- **`make` is not on `PATH` on this machine.** Run the Makefile's commands directly. The full gate (`make check`) is:
  ```bash
  uv run python -m ruff check . && uv run python -m ruff format --check . \
  && uv run --group spec python -m mypy \
  && uv run --group spec python -m openapi_spec_validator docs/api/openapi.yaml \
  && uv run --group spec python docs/openapi/scripts/oas_lint.py docs/api/openapi.yaml --min-severity error \
  && uv run --group spec python -m pytest -m "not integration" --cov -q
  ```
- **Known, out of scope:** two live read-contract tests fail on QA today, for reasons that predate this plan:
  - `availability-by-component` is blocked by the gateway (`D-55`);
  - `test_structure_format_xml_returns_500` fails because `D-31` now returns `200`.

  They are fixed separately. Do not "fix" them here.

## How a slice works

1. **Write the controls** (agent). Add the slice's controls to the `controls:` section of `probes.yaml`, just before `observations:`, and add their request bodies under `docs/api/examples/publish/`.
   - Each request's `standard` block states the rule.
   - Its `observed` block is a copy of the `standard` predicates, without `basis` and `rule`.
   - Check offline that the runner accepts the manifest (Task 6, Step 4) and that every fixture validates (`TestPublishFixtures`).
   - Commit nothing yet.
2. **Hand-off** (user). The user runs the slice with `--only` and then the cleanup sweep, and reports back.
3. **Triage** (agent). Read `docs/testing/reports/xcore-api-results-<date>-writes.json`:
   - `controls.<ID>.verdict` is `holds` or `regressed`, or `error` when a setup step failed.
   - For each request, `requests[]` records its `status`, `headers` and `excerpt`. The full redacted body is in `.probe-evidence/<sha256[:20]>.body`, where `<sha256>` is the request's `sha256` field.
4. **Document** (agent). Map every observation to the spec, using the slice's decision table. Then commit once.

**Stop conditions.** Stop and ask the user, without sending or documenting anything further, if any of these happens:

- any write is accepted without a valid token (a security finding, spec §4.5);
- every create in slice 2 is refused for a reason that names the agency (spec §9: the sandbox may need an agency assigned by the xcore team);
- a teardown or cleanup reports a failure;
- the results contain anything that looks like a credential.

---

## Part A — Tooling the slices need

### Task 1: Refresh the manifest's file map without rsconnect

Every slice adds files under `docs/api/examples/publish/`, and `docs/api/` is deployed (`examples/` is in the manifest). The checksum-only `sed` refresh can't add entries, and rsconnect isn't safe on this machine. Commit `a46ee4d` showed the other trap: a CRLF working copy of a text file produces a checksum that only this machine agrees with (fixed in `f2c8ace`). So `--update` refuses any CR byte outside the byte-verbatim trees.

**Files:**
- Modify: `docs/api/_manifest.py`
- Modify: `tests/test_api_manifest.py`
- Modify: `Makefile` (new target `api-manifest-files`, below `api-manifest-check`)
- Modify: `CLAUDE.md` (Key Commands list; the `make api-manifest` line)
- Modify: `docs/api/manifest.json` (by running the new command)

**Interfaces:**
- Produces:
  - `VERBATIM_DIRS: frozenset[str]`;
  - `line_ending_problems(root: Path) -> list[str]`;
  - `updated_manifest(root: Path, manifest: dict[str, object]) -> dict[str, object]`;
  - the CLI `uv run python docs/api/_manifest.py --update`, which rewrites the file map, then checks and prints `OK - …`.

- [ ] **Step 0: Know the fallback.** Until this task lands, refresh stale checksums with the commands below, and only after `tr -cd '\r' < FILE | wc -c` prints `0` for every edited file:

  ```bash
  uv run python docs/api/_manifest.py | sed -n 's/.*checksum is stale: \(.*\) (\([0-9a-f]\{32\}\) != \([0-9a-f]\{32\}\))$/\1 \2 \3/p'
  ```

  The command lists `name old new`. Edit only the names you changed, and re-run `uv run python docs/api/_manifest.py`.

- [ ] **Step 1: Make the test helper write LF.** In `tests/test_api_manifest.py`, change `build()`'s write to `path.write_text(text, encoding="utf-8", newline="\n")`. On Windows `write_text` otherwise writes CRLF, and the new rule would refuse the helper's own files.

- [ ] **Step 2: Write the failing tests.** Append to `tests/test_api_manifest.py`, and extend its import to `from _manifest import MANIFEST_NAME, VERBATIM_DIRS, checksum, deployed_files, line_ending_problems, main, stale_entries, updated_manifest`:

```python
REPO_ROOT: Path = Path(__file__).resolve().parents[1]


def write_lf(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def files_of(manifest: dict[str, object]) -> dict[str, object]:
    """The ``files`` map of a manifest, narrowed for mypy."""
    files = manifest["files"]
    assert isinstance(files, dict)
    return files


class TestLineEndingProblems:
    def test_lf_files_have_no_problems(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        assert line_ending_problems(tmp_path) == []

    def test_a_crlf_text_file_is_reported(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        (tmp_path / "a.md").write_bytes(b"a\r\n")
        assert line_ending_problems(tmp_path)[0].startswith("a.md has CR bytes")

    @pytest.mark.parametrize("tree", sorted(VERBATIM_DIRS))
    def test_a_crlf_file_in_a_verbatim_tree_is_accepted(
        self, tmp_path: Path, tree: str
    ) -> None:
        build(tmp_path, {f"{tree}/raw.txt": "x\n"})
        (tmp_path / tree / "raw.txt").write_bytes(b"x\r\n")
        assert line_ending_problems(tmp_path) == []

    def test_verbatim_dirs_match_gitattributes(self) -> None:
        text = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
        declared = set(re.findall(r"^docs/api/([\w-]+)/\*\*\s+-text", text, re.M))
        assert declared == VERBATIM_DIRS


class TestUpdatedManifest:
    def test_an_added_file_is_recorded(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        write_lf(tmp_path, "b.md", "b\n")
        files = updated_manifest(tmp_path, manifest_of(tmp_path))["files"]
        assert files == {
            "a.md": {"checksum": checksum(tmp_path / "a.md")},
            "b.md": {"checksum": checksum(tmp_path / "b.md")},
        }

    def test_a_removed_file_is_dropped(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n", "b.md": "b\n"})
        (tmp_path / "b.md").unlink()
        files = files_of(updated_manifest(tmp_path, manifest_of(tmp_path)))
        assert list(files) == ["a.md"]

    def test_an_edited_file_gets_its_new_checksum(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        write_lf(tmp_path, "a.md", "changed\n")
        files = updated_manifest(tmp_path, manifest_of(tmp_path))["files"]
        assert files == {"a.md": {"checksum": checksum(tmp_path / "a.md")}}

    def test_metadata_is_kept(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        manifest = {**manifest_of(tmp_path), "locale": "en_US.UTF-8"}
        assert updated_manifest(tmp_path, manifest)["locale"] == "en_US.UTF-8"

    def test_existing_order_is_kept_and_new_files_follow_sorted(
        self, tmp_path: Path
    ) -> None:
        build(tmp_path, {"z.md": "z\n", "a.md": "a\n"})
        write_lf(tmp_path, "c.md", "c\n")
        write_lf(tmp_path, "b.md", "b\n")
        files = files_of(updated_manifest(tmp_path, manifest_of(tmp_path)))
        assert list(files) == ["z.md", "a.md", "b.md", "c.md"]

    def test_the_input_is_not_modified(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        write_lf(tmp_path, "b.md", "b\n")
        manifest = manifest_of(tmp_path)
        before = json.dumps(manifest)
        updated_manifest(tmp_path, manifest)
        assert json.dumps(manifest) == before

    def test_a_crlf_text_file_is_refused(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        (tmp_path / "a.md").write_bytes(b"a\r\n")
        with pytest.raises(ValueError, match=r"a\.md has CR bytes"):
            updated_manifest(tmp_path, manifest_of(tmp_path))


class TestMainUpdate:
    def test_update_makes_a_stale_manifest_current(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        write_lf(tmp_path, "b.md", "b\n")
        assert main([str(tmp_path), "--update"]) == 0
        assert stale_entries(tmp_path, manifest_of(tmp_path)) == []

    def test_update_writes_two_space_json_with_lf(self, tmp_path: Path) -> None:
        build(tmp_path, {"a.md": "a\n"})
        main([str(tmp_path), "--update"])
        raw = (tmp_path / MANIFEST_NAME).read_bytes()
        assert raw == (json.dumps(manifest_of(tmp_path), indent=2) + "\n").encode()

    def test_update_refuses_a_crlf_text_file_and_writes_nothing(
        self, tmp_path: Path
    ) -> None:
        build(tmp_path, {"a.md": "a\n"})
        before = (tmp_path / MANIFEST_NAME).read_bytes()
        (tmp_path / "a.md").write_bytes(b"a\r\n")
        assert main([str(tmp_path), "--update"]) == 1
        assert (tmp_path / MANIFEST_NAME).read_bytes() == before

    def test_update_of_the_committed_manifest_changes_no_byte(
        self, tmp_path: Path
    ) -> None:
        # The real deployment directory, copied: an up-to-date manifest
        # must round-trip byte for byte, or every update would churn it.
        source = REPO_ROOT / "docs" / "api"
        target = tmp_path / "api"
        for name in [*deployed_files(source), MANIFEST_NAME]:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_bytes((source / name).read_bytes())
        before = (target / MANIFEST_NAME).read_bytes()
        assert main([str(target), "--update"]) == 0
        assert (target / MANIFEST_NAME).read_bytes() == before
```

Also add `import re` to the module's imports. `files_of` narrows the `object`-typed `files` value, so no `type: ignore` is needed anywhere.

- [ ] **Step 3: Run the tests and watch them fail.**
  Run: `uv run --group spec python -m pytest tests/test_api_manifest.py -q`
  Expected: an ImportError on `VERBATIM_DIRS`.

- [ ] **Step 4: Implement.** In `docs/api/_manifest.py`:
  - Change the module docstring's last paragraph to: "`make api-manifest` regenerates the file with rsconnect and remains authoritative for the deployment metadata. `--update` reconciles only the `files` map, for machines where rsconnect records the wrong environment."
  - Add, after `MANIFEST_NAME`:

```python
#: Trees kept byte for byte (``-text`` in the repository's ``.gitattributes``):
#: captured responses and vendored schemas, CR bytes included. Every other file
#: is checked out with LF line endings, so a CR byte in one means this working
#: copy differs from the clean checkout CI and Connect digest. Keep in step with
#: ``.gitattributes``; ``tests/test_api_manifest.py`` checks that it is.
VERBATIM_DIRS = frozenset({"examples", "schemas"})
```

and, after `stale_entries`:

```python
def line_ending_problems(root: Path) -> list[str]:
    """Return every deployed text file whose working copy holds a CR byte.

    Its checksum here would differ from the one a clean checkout produces, so
    recording it would break the manifest everywhere but on this machine.

    Args:
        root: The deployment directory.

    Returns:
        One line per offending file, naming the fix; empty when every text
        file outside :data:`VERBATIM_DIRS` has LF line endings.
    """
    return [
        f"{name} has CR bytes here but LF in a clean checkout; delete it and "
        f"run `git checkout -- {name}` from {root}"
        for name in sorted(deployed_files(root))
        if Path(name).parts[0] not in VERBATIM_DIRS
        and b"\r" in (root / name).read_bytes()
    ]


def updated_manifest(root: Path, manifest: dict[str, object]) -> dict[str, object]:
    """Return ``manifest`` with its ``files`` map rebuilt from ``root``.

    Everything else rsconnect recorded (locale, Python, Quarto, the package
    manager) is kept as it is. Listed files keep their order, new files follow
    in sorted order, and files no longer on disk are dropped.

    Args:
        root: The deployment directory.
        manifest: The parsed ``manifest.json``. Not modified.

    Returns:
        A new manifest.

    Raises:
        ValueError: If a deployed text file has CR bytes in this working copy
            (see :func:`line_ending_problems`).
    """
    problems = line_ending_problems(root)
    if problems:
        raise ValueError("; ".join(problems))
    on_disk = deployed_files(root)
    recorded = manifest.get("files")
    listed = [n for n in recorded if n in on_disk] if isinstance(recorded, dict) else []
    order = listed + sorted(on_disk - set(listed))
    return {**manifest, "files": {n: {"checksum": checksum(root / n)} for n in order}}
```

In `main`:
  - Add the argument `parser.add_argument("--update", action="store_true", help="rewrite the files map from this directory, keeping rsconnect's metadata")`.
  - After the `MISSING` check, insert:

```python
if args.update:
    try:
        updated = updated_manifest(root, json.loads(path.read_text(encoding="utf-8")))
    except ValueError as error:
        print(f"refusing to update {path}: {error}")
        return 1
    path.write_text(
        json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
```

  - Update `main`'s docstring: "`--update` first rewrites the file map, then checks."

- [ ] **Step 5: Refresh the manifest with the new command, then run the tests and watch them pass.** Editing `_manifest.py` made the committed manifest stale for that one file. So first run `uv run python docs/api/_manifest.py --update`; `git diff docs/api/manifest.json` must show only `_manifest.py`'s checksum changing. Then:
  Run: `uv run --group spec python -m pytest tests/test_api_manifest.py -q`
  Expected: all pass, including `test_update_of_the_committed_manifest_changes_no_byte` and the existing `test_the_real_manifest_is_current`.

- [ ] **Step 6: Wire it up.** In the `Makefile`, after `api-manifest-check`, add:

```make
# Reconciles manifest.json's file map with docs/api/ without rsconnect, keeping
# the deployment metadata rsconnect recorded. Use it where rsconnect records the
# wrong Python or locale (see CLAUDE.md). Refuses a CRLF working copy.
api-manifest-files: ## Refresh only docs/api/manifest.json's file map (no rsconnect)
	uv run python docs/api/_manifest.py --update
```

In `CLAUDE.md` Key Commands, after the `make api-manifest` bullet, add: "- `make api-manifest-files` — refresh only the manifest's file map, keeping rsconnect's metadata; use it on Windows, where rsconnect records the wrong environment, and after adding files under `docs/api/`".

- [ ] **Step 7: Run the full gate** from Global Constraints. Running `--update` again must change nothing (`git diff --stat docs/api/manifest.json` shows the same single line as after Step 5).

- [ ] **Step 8: Commit.**

```bash
git add docs/api/_manifest.py docs/api/manifest.json tests/test_api_manifest.py Makefile CLAUDE.md
git commit -m "build(api): refresh the Connect manifest's file map without rsconnect"
```

---

### Task 2: `--only` selects controls and observations, and refuses unknown IDs

Today `--only` filters probes and runs **no** control. A slice run names controls (`API-AUTH-01`), so today it would send nothing and report nothing. An unknown ID silently runs nothing, which is the fail-open pattern this project rejects.

**Files:**
- Modify: `scripts/_probe_manifest.py` (add `group_ids` after `GROUP_SECTIONS`)
- Modify: `scripts/run_api_probes.py` (`run`, `_run`, `main`'s `--only` help)
- Modify: `tests/test_run_api_probes.py`
- Modify: `tests/test_probe_manifest.py`

**Interfaces:**
- Produces: `group_ids(manifest: dict[str, Any]) -> set[str]` in `_probe_manifest`; `run(..., only=...)` now filters probes, controls and observations by ID.

- [ ] **Step 1: Write the failing tests.** In `tests/test_probe_manifest.py` (import `group_ids`):

```python
class TestGroupIds:
    def test_every_section_contributes_its_ids(self) -> None:
        manifest = write_manifest()
        manifest["controls"] = [{"id": "API-W-01", "requests": []}]
        manifest["observations"] = [{"id": "OBS-01", "requests": []}]
        assert group_ids(manifest) == {"D-01", "API-W-01", "OBS-01"}

    def test_a_manifest_without_groups_has_no_ids(self) -> None:
        assert group_ids({"environment": {}}) == set()
```

In `tests/test_run_api_probes.py`:

```python
class TestOnly:
    def _manifest(self) -> dict[str, Any]:
        manifest = write_manifest()
        manifest["controls"] = [
            {**manifest["probes"][0], "id": "API-W-01", "title": "A"}
        ]
        return manifest

    def _fetcher(self, publish_dir: Path) -> FakeFetcher:
        return FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 201},
        )

    def test_only_runs_a_named_control(self, publish_dir: Path) -> None:
        results = run(
            self._manifest(), only={"API-W-01"}, fetcher=self._fetcher(publish_dir)
        )
        assert set(results["controls"]) == {"API-W-01"}

    def test_only_naming_a_control_runs_no_probe(self, publish_dir: Path) -> None:
        results = run(
            self._manifest(), only={"API-W-01"}, fetcher=self._fetcher(publish_dir)
        )
        assert results["probes"] == {}

    def test_only_naming_a_probe_runs_no_control(self, publish_dir: Path) -> None:
        results = run(
            self._manifest(), only={"D-01"}, fetcher=self._fetcher(publish_dir)
        )
        assert results["controls"] == {}

    def test_main_refuses_an_unknown_only_id(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        publish_dir: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        tokens = _route_run(monkeypatch, tmp_path, publish_dir)
        assert main(["run", "--only", "API-NOPE-01"]) == 2
        assert "API-NOPE-01" in capsys.readouterr().err
        assert tokens == []
```

- [ ] **Step 2: Run the tests and watch them fail.**
  Run: `uv run --group spec python -m pytest tests/test_run_api_probes.py tests/test_probe_manifest.py -k "Only or GroupIds" -q`
  Expected: ImportError on `group_ids`. Once that is fixed, `test_only_runs_a_named_control` fails because `controls` is `{}`.

- [ ] **Step 3: Implement.** In `scripts/_probe_manifest.py`, after `GROUP_SECTIONS`:

```python
def group_ids(manifest: dict[str, Any]) -> set[str]:
    """Return the id of every probe, control and observation in the manifest."""
    return {
        str(group["id"])
        for section in GROUP_SECTIONS
        for group in manifest.get(section) or []
    }
```

In `scripts/run_api_probes.py`, import `group_ids`, and add:

```python
def _selected(
    groups: list[dict[str, Any]] | None, only: set[str] | None
) -> list[dict[str, Any]]:
    """The groups a run visits: all of them, or the ones ``--only`` names."""
    return [g for g in groups or [] if only is None or str(g["id"]) in only]
```

In `run`, pass `_selected(manifest.get("controls"), only)` and `_selected(manifest.get("observations"), only)` to the two `_run_groups` calls, replacing the `... if only is None else []` expressions. Change the `only` line of `run`'s docstring to: "Restrict to these ids: ``D-nn`` probes, controls and observations (the gate and the baseline still run)." In `_run`, after the manifest check:

```python
    selected = set(only.split(",")) if only else None
    unknown = sorted((selected or set()) - group_ids(manifest))
    if unknown:
        print(
            "error: --only names nothing in probes.yaml: " + ", ".join(unknown),
            file=sys.stderr,
        )
        return 2
    results = run(manifest, only=selected, token=token)
```

Also change the `--only` help to `"comma-separated ids to run: D-nn, or a control or observation id such as API-AUTH-01"`.

- [ ] **Step 4: Run the tests and watch them pass.** Run the Step 2 command, then `uv run --group spec python -m pytest tests/test_run_api_probes.py -q`. Expected: all pass.

- [ ] **Step 5: Commit.**

```bash
git add scripts/_probe_manifest.py scripts/run_api_probes.py tests/test_run_api_probes.py tests/test_probe_manifest.py
git commit -m "chore(probes): let --only select controls and refuse ids it does not know"
```

---

### Task 3: A setup or teardown step may accept several statuses

The teardown of an auth-matrix write has to accept "deleted" or "never existed", but `status` is a single int. The `status` predicate already accepts a list, in Python (`_p_status`) and in JavaScript (`_js_status`). Only the scaffolding paths still assume an int.

**Files:**
- Modify: `scripts/_probe_manifest.py` (`scaffold_problems`, new `expected_statuses` and `status_text`)
- Modify: `scripts/run_api_probes.py` (`_setup`, `_teardown`)
- Modify: `scripts/_collection_tree.py` (`_scaffold_leaf`)
- Modify: `docs/api/probes.yaml` (header comment: "and the expected `status`" becomes "and the expected `status` (one, or a list)")
- Modify: `tests/test_probe_manifest.py`, `tests/test_run_api_probes.py`, `tests/test_postman_collection.py`

**Interfaces:**
- Produces: `expected_statuses(entry: dict[str, Any]) -> tuple[int, ...]` and `status_text(entry: dict[str, Any]) -> str` (e.g. `"200 or 404"`).

- [ ] **Step 1: Write the failing tests.** In `tests/test_probe_manifest.py` (import `expected_statuses`, `scaffold_problems` and `status_text`):

```python
class TestScaffoldStatuses:
    ENTRY: dict[str, Any] = {"name": "x", "path": "/structure", "method": "DELETE"}

    @pytest.mark.parametrize("status", [200, [200, 404]])
    def test_an_int_or_a_list_is_accepted(self, status: Any) -> None:
        assert scaffold_problems("w", {**self.ENTRY, "status": status}) == []

    @pytest.mark.parametrize("status", [[], ["200"], "200", True, [True]])
    def test_anything_else_is_refused(self, status: Any) -> None:
        assert scaffold_problems("w", {**self.ENTRY, "status": status}) == [
            "w: status must be an integer or a non-empty list of integers"
        ]

    def test_expected_statuses_of_an_int(self) -> None:
        assert expected_statuses({"status": 200}) == (200,)

    def test_expected_statuses_of_a_list(self) -> None:
        assert expected_statuses({"status": [200, 404]}) == (200, 404)

    def test_status_text_joins_with_or(self) -> None:
        assert status_text({"status": [200, 404]}) == "200 or 404"
```

In `tests/test_run_api_probes.py`:

```python
class TestScaffoldStatusList:
    def test_a_teardown_status_in_its_list_is_not_a_failure(
        self, publish_dir: Path
    ) -> None:
        probe = _write_probe()
        probe["teardown"][0]["status"] = [200, 404]
        fetcher = FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 201, ("DELETE", CODELIST_URL): 404},
        )
        _probe_results(probe, fetcher)
        assert fetcher.teardown_failures == []

    def test_a_setup_status_outside_its_list_stops_the_group(
        self, publish_dir: Path
    ) -> None:
        probe = _write_probe()
        probe["setup"][0]["status"] = [200, 201]
        fetcher = FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 409},
        )
        results = _probe_results(probe, fetcher)
        assert results[0]["error"] == (
            "setup step 'create the codelist' returned 409, expected 200 or 201"
        )
```

  Check that `_write_probe()` returns a fresh copy of `write_manifest()["probes"][0]`. If it doesn't, copy it in the test with `copy.deepcopy`.

In `tests/test_postman_collection.py`, test `_scaffold_leaf` directly (import it from `_collection_tree`, and `ENVIRONMENT` from the fixtures):

```python
class TestScaffoldLeafStatuses:
    def test_a_status_list_is_named_and_tested_as_a_list(
        self, publish_dir: Path
    ) -> None:
        entry = {
            "name": "delete it",
            "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
            "method": "DELETE",
            "auth": "bearer",
            "status": [200, 404],
        }
        leaf = _scaffold_leaf(entry, "teardown", "D-01", ENVIRONMENT, publish_dir)
        assert "[teardown] returns 200 or 404" in leaf.script
        assert "[200,404]" in leaf.script.replace(" ", "")
```

- [ ] **Step 2: Run the tests and watch them fail.**
  Run: `uv run --group spec python -m pytest tests/test_probe_manifest.py tests/test_run_api_probes.py tests/test_postman_collection.py -k "Status" -q`
  Expected: ImportError, then assertion failures.

- [ ] **Step 3: Implement.** In `scripts/_probe_manifest.py`, after `scaffold_problems`'s helpers:

```python
def _is_status_value(value: Any) -> bool:
    """Whether ``value`` is an HTTP status: an int that is not a bool."""
    return isinstance(value, int) and not isinstance(value, bool)


def expected_statuses(entry: dict[str, Any]) -> tuple[int, ...]:
    """Return the statuses a ``setup``/``teardown`` entry accepts.

    Args:
        entry: A scaffolding entry whose ``status`` is one int or a list.

    Returns:
        The accepted statuses, in the order given.
    """
    status = entry["status"]
    return tuple(int(s) for s in status) if isinstance(status, list) else (int(status),)


def status_text(entry: dict[str, Any]) -> str:
    """Return a scaffolding entry's statuses for people: ``200 or 404``."""
    return " or ".join(str(s) for s in expected_statuses(entry))
```

In `scaffold_problems`, replace the `isinstance(entry["status"], int)` check with:

```python
    status = entry.get("status")
    valid = _is_status_value(status) or (
        isinstance(status, list)
        and bool(status)
        and all(_is_status_value(s) for s in status)
    )
    if "status" in entry and not valid:
        problems.append(
            f"{where}: status must be an integer or a non-empty list of integers"
        )
```

  If this pushes `scaffold_problems` over mccabe 10, move the check into `def _status_problems(where: str, entry: dict[str, Any]) -> list[str]`.

In `scripts/run_api_probes.py`, import `expected_statuses` and `status_text`, and change:
  - `_setup`: `if captured.response.status not in expected_statuses(entry):`, with the message `f"setup step {entry['name']!r} returned {captured.response.status}, expected {status_text(entry)}"`.
  - `_teardown`: `if captured.response.status not in expected_statuses(entry):`.

In `scripts/_collection_tree.py::_scaffold_leaf`, import `status_text` and use `js_test(f"[{stage}] returns {status_text(entry)}", {"status": entry["status"]})` and `f"Scaffolding ({stage}): expected status {status_text(entry)}.\n\n"`.

- [ ] **Step 4: Run the tests and watch them pass.** Re-run the Step 2 command, then the whole suite: `uv run --group spec python -m pytest -m "not integration" -q`.

- [ ] **Step 5: Regenerate what changed, then commit.** The `probes.yaml` comment changed, so run:
  ```bash
  uv run --group spec python scripts/build_insomnia.py
  uv run --group spec python scripts/build_postman.py
  uv run python docs/api/_manifest.py --update
  ```
  (These are the commands behind `make insomnia`/`make postman`; confirm them in the `Makefile`.) Then:

```bash
git add scripts/ tests/ docs/api/probes.yaml docs/api/insomnia docs/api/postman docs/api/manifest.json
git commit -m "chore(probes): let setup and teardown accept a list of statuses"
```

---

### Task 4: A request body needs a Content-Type

curl, Postman and Insomnia each pick a different default `Content-Type`, so a body without one would test three different requests.

**Files:**
- Modify: `scripts/_probe_manifest.py` (`_method_problems`; the `manifest_problems` docstring)
- Modify: `docs/api/probes.yaml` (header: "Set its Content-Type in `headers`." becomes "It needs a Content-Type in `headers`; the runner refuses to start without one.")
- Modify: `tests/test_probe_manifest.py`

- [ ] **Step 1: Write the failing tests.**

```python
class TestBodyNeedsContentType:
    def test_a_body_without_content_type_is_refused(self, publish_dir: Path) -> None:
        manifest = write_manifest()
        del manifest["probes"][0]["requests"][0]["headers"]
        assert manifest_problems(manifest, publish_dir) == [
            "D-01 / requests / deviation — replace it: "
            "a body needs a Content-Type header"
        ]

    def test_the_header_name_is_matched_in_any_case(self, publish_dir: Path) -> None:
        manifest = write_manifest()
        manifest["probes"][0]["requests"][0]["headers"] = {
            "content-type": "application/vnd.sdmx.structure+xml;version=3.0.0"
        }
        assert manifest_problems(manifest, publish_dir) == []
```

- [ ] **Step 2: Run the tests and watch them fail.**
  Run: `uv run --group spec python -m pytest tests/test_probe_manifest.py -k ContentType -q`

- [ ] **Step 3: Implement.** In `_method_problems`, after the body/write-method check:

```python
    if entry.get("body") is not None and content_type(entry) is None:
        problems.append(f"{where}: a body needs a Content-Type header")
```

  `content_type()` already exists in this module. Add a bullet to `manifest_problems`'s rule list: "a request with a ``body`` sets its ``Content-Type`` (curl, Postman and Insomnia default differently)".

- [ ] **Step 4: Run the full suite.** Run `uv run --group spec python -m pytest -m "not integration" -q`. The real manifest has no bodies yet, so only the new tests should change.

- [ ] **Step 5: Regenerate the collections and the manifest, then commit.** Use the same three commands as in Task 3, Step 5.

```bash
git add scripts/_probe_manifest.py tests/test_probe_manifest.py docs/api/probes.yaml docs/api/insomnia docs/api/postman docs/api/manifest.json
git commit -m "chore(probes): refuse a request body that names no Content-Type"
```

---

### Task 5: The page executes writes only behind `XCORE_TRY_IT_OUT_WRITES`

This implements spec §5.3 as revised on 2026-11-06. No write operation is documented yet, so the switch has no effect until Task 11. It lands now, so that the commit adding `POST` cannot also make writes executable by accident.

**Files:**
- Modify: `docs/api/_render.py` (`swagger_ui_block`, new constants)
- Modify: `docs/api/_profile.py` (`try_it_out_switches`; `environment_banner` and `profile` gain `writes_live`)
- Modify: `docs/api/index.qmd`, `docs/api/deviations.qmd`
- Modify: `docs/api/README.md` (variables table; the "Try it out" paragraph)
- Modify: `tests/test_api_render.py`, `tests/test_api_profile.py`
- Modify: `docs/api/manifest.json`

**Interfaces:**
- Produces:
  - `try_it_out_switches(environ: Mapping[str, str]) -> tuple[bool, bool]`, returning `(reads, writes)`; writes are `False` unless reads are `True`;
  - `environment_banner(base_url, label, *, writes_live: bool = False)`;
  - `profile(spec, *, base_url, label, writes_live: bool = False)`;
  - `swagger_ui_block(spec, assets, *, try_it_out: bool, try_it_out_writes: bool = False)`;
  - `READ_SUBMIT_METHODS = ("get",)` and `ALL_SUBMIT_METHODS = ("get", "post", "put", "patch", "delete")`.

- [ ] **Step 1: Write the failing tests.** In `tests/test_api_render.py`, **replace** `test_try_it_out_enabled_keeps_submit_methods` with:

```python
def test_try_it_out_alone_submits_reads_only(self) -> None:
    block = swagger_ui_block({}, ASSETS, try_it_out=True)
    assert '"supportedSubmitMethods": ["get"]' in block


def test_the_write_switch_submits_every_method(self) -> None:
    block = swagger_ui_block({}, ASSETS, try_it_out=True, try_it_out_writes=True)
    assert (
        '"supportedSubmitMethods": ["get", "post", "put", "patch", "delete"]' in block
    )


def test_the_write_switch_alone_submits_nothing(self) -> None:
    block = swagger_ui_block({}, ASSETS, try_it_out=False, try_it_out_writes=True)
    assert '"supportedSubmitMethods": []' in block


@pytest.mark.parametrize("writes", [False, True])
def test_authorization_is_never_persisted(self, writes: bool) -> None:
    block = swagger_ui_block({}, ASSETS, try_it_out=True, try_it_out_writes=writes)
    assert '"persistAuthorization": false' in block
```

  Check how `inline_payload` serialises (separators, escaping) before relying on these exact substrings. If it differs, parse the `swagger-ui-config` script element's JSON out of the block and compare the parsed values instead.

In `tests/test_api_profile.py` (import `try_it_out_switches`):

```python
class TestTryItOutSwitches:
    @pytest.mark.parametrize(
        ("environ", "expected"),
        [
            ({}, (False, False)),
            ({"XCORE_TRY_IT_OUT": "true"}, (True, False)),
            ({"XCORE_TRY_IT_OUT": " TRUE "}, (True, False)),
            ({"XCORE_TRY_IT_OUT": "yes"}, (False, False)),
            ({"XCORE_TRY_IT_OUT_WRITES": "true"}, (False, False)),
            (
                {"XCORE_TRY_IT_OUT": "true", "XCORE_TRY_IT_OUT_WRITES": "true"},
                (True, True),
            ),
        ],
    )
    def test_switches(
        self, environ: dict[str, str], expected: tuple[bool, bool]
    ) -> None:
        assert try_it_out_switches(environ) == expected


class TestWritesLiveBanner:
    def test_the_banner_warns_when_writes_are_live(self) -> None:
        banner = environment_banner("https://x", "QA", writes_live=True)
        assert "changes data" in banner

    def test_the_banner_is_silent_about_writes_by_default(self) -> None:
        assert "changes data" not in environment_banner("https://x", "QA")

    def test_profile_passes_the_warning_to_the_console(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label="QA", writes_live=True)
        assert "changes data" in profiled["info"]["description"]
```

- [ ] **Step 2: Run the tests and watch them fail.**
  Run: `uv run --group spec python -m pytest tests/test_api_render.py tests/test_api_profile.py -q`

- [ ] **Step 3: Implement `_render.py`.**

```python
#: Methods Swagger UI may send from the page when only reads are switched on.
READ_SUBMIT_METHODS: tuple[str, ...] = ("get",)

#: Methods it may send when writes are switched on too (spec §5.3).
ALL_SUBMIT_METHODS: tuple[str, ...] = ("get", "post", "put", "patch", "delete")
```

In `swagger_ui_block`:
  - Add the parameter `try_it_out_writes: bool = False`, documented as: "Whether write operations get Execute too. Ignored unless ``try_it_out``: a page whose reads are off never sends writes."
  - Replace the `if not try_it_out:` block with:

```python
    if not try_it_out:
        methods: tuple[str, ...] = ()
    elif try_it_out_writes:
        methods = ALL_SUBMIT_METHODS
    else:
        methods = READ_SUBMIT_METHODS
    config["supportedSubmitMethods"] = list(methods)
    config["persistAuthorization"] = False
```

  Update the `try_it_out` docstring to say `supportedSubmitMethods` is now always present.

- [ ] **Step 4: Implement `_profile.py`.** Add `from collections.abc import Mapping`, plus:

```python
def try_it_out_switches(environ: Mapping[str, str]) -> tuple[bool, bool]:
    """Return whether the page may execute reads, and writes, from Connect's variables.

    Writes need both ``XCORE_TRY_IT_OUT`` and ``XCORE_TRY_IT_OUT_WRITES``:
    a page whose reads are off never sends a write (spec §5.3).

    Args:
        environ: The process environment, or any mapping standing in for it.

    Returns:
        ``(reads, writes)``.
    """

    def on(name: str) -> bool:
        return environ.get(name, "").strip().lower() == "true"

    reads = on("XCORE_TRY_IT_OUT")
    return reads, reads and on("XCORE_TRY_IT_OUT_WRITES")
```

  `environment_banner` gains `*, writes_live: bool = False`. When it is true, append a line before the caveat:

  `"**Write operations on this page are live.** With a token in Authorize, Execute on a POST, PUT or DELETE changes data on this environment. The page has none of the sandbox guard the probe tooling applies."`

  The `Returns:` text stays the same, and every line is still a blockquote. `profile` gains `writes_live: bool = False` and passes it to `environment_banner`. Document both new arguments.

- [ ] **Step 5: Use it on both pages.** In `docs/api/index.qmd`, replace the `try_it_out=os.environ.get(...)` expression and its comment with:

```python
reads, writes = try_it_out_switches(os.environ)

print(
    swagger_ui_block(
        profile(
            spec,
            base_url=os.environ.get("XCORE_BASE_URL"),
            label=os.environ.get("XCORE_ENV_LABEL"),
            writes_live=writes,
        ),
        load_cdn_assets(ROOT / "cdn.json"),
        # Off unless the service sends CORS headers (see README). Writes need
        # XCORE_TRY_IT_OUT_WRITES as well, set only on a QA item whose readers
        # hold write tokens: the page has no sandbox guard.
        try_it_out=reads,
        try_it_out_writes=writes,
    )
)
```

  Import `try_it_out_switches` with the other `_profile` names. In `docs/api/deviations.qmd`, compute `_, writes = try_it_out_switches(os.environ)` and pass `writes_live=writes` to `environment_banner`, so both pages carry the same banner.

- [ ] **Step 6: Document the switch.** In `docs/api/README.md`'s variables table, add the row:

  `| XCORE_TRY_IT_OUT_WRITES | true | write operations have no Execute button (needs XCORE_TRY_IT_OUT as well) |`

  After the "**"Try it out" is off by default.**" paragraph, add:

  "**Writes have their own switch.** With `XCORE_TRY_IT_OUT_WRITES=true` as well, POST, PUT and DELETE get an Execute button, and every page's banner says that the page changes data. QA's CORS preflight allows them (verified 2026-11-06). But the browser has none of the sandbox guard, so set this only on a QA content item whose readers hold write tokens. The token typed into Authorize is never persisted."

- [ ] **Step 7: Run the tests, render the site, update the manifest, run the gate.**
  1. Run `uv run --group spec python -m pytest tests/test_api_render.py tests/test_api_profile.py -q`.
  2. Render: `cd docs/api && XCORE_TRY_IT_OUT=true XCORE_TRY_IT_OUT_WRITES=true uv run --group docs quarto render; cd -`.
  3. In `docs/api/_site/index.html`, check that the `swagger-ui-config` JSON lists all five methods and that the banner warns.
  4. Delete `docs/api/.gitignore` if Quarto created it (`git status` shows it untracked).
  5. Run `uv run python docs/api/_manifest.py --update`, then the full gate.

- [ ] **Step 8: Commit.**

```bash
git add docs/api/_render.py docs/api/_profile.py docs/api/index.qmd docs/api/deviations.qmd docs/api/README.md docs/api/manifest.json tests/test_api_render.py tests/test_api_profile.py
git commit -m "docs(api): execute writes from the page only behind XCORE_TRY_IT_OUT_WRITES"
```

  `docs(api)`, not `feat`: the API site isn't the `py_xcore` package, so a `feat` would publish a package release that changes nothing for package users.

---

## Part B — Slice 1: the auth matrix

### Task 6: Write the auth-matrix controls

**Files:**
- Create: `docs/api/examples/publish/codelist-auth-sdmx-json-2.0.0.json`
- Modify: `docs/api/probes.yaml` (append controls before `observations:`)
- Modify: `tests/test_openapi_contract.py` (new `TestPublishFixtures`)
- Modify: `tests/fixtures/fxtr_openapi.py` (`PUBLISH_DIR`)

- [ ] **Step 1: Create the fixture**, byte for byte, with LF line endings and a trailing newline. It has been validated against pysdmx 1.19.0 and the vendored SDMX-JSON 2.0.0 schema, and the guard accepts it:

```json
{
  "meta": {
    "schema": "https://raw.githubusercontent.com/sdmx-twg/sdmx-json/v2.0.0/structure-message/tools/schemas/2.0.0/sdmx-json-structure-schema.json",
    "id": "PROBE_SUBMIT_AUTH",
    "test": true,
    "prepared": "2026-11-06T00:00:00Z",
    "contentLanguages": ["en"],
    "sender": {"id": "{sandbox}"}
  },
  "data": {
    "codelists": [
      {
        "id": "PROBE_CL_AUTH",
        "agencyID": "{sandbox}",
        "version": "1.0.0-draft",
        "name": "py-xcore write probe: codelist for the auth matrix",
        "names": {"en": "py-xcore write probe: codelist for the auth matrix"},
        "isPartial": false,
        "codes": [
          {"id": "A", "name": "Alpha", "names": {"en": "Alpha"}},
          {"id": "B", "name": "Beta", "names": {"en": "Beta"}}
        ]
      }
    ]
  }
}
```

  Fixtures must not contain `{word}` other than environment placeholders: `expand()` substitutes `\{(\w+)\}` and fails on an unknown name. JSON's `{"en"` is safe because of the quote.

- [ ] **Step 2: Write the failing fixture test.** In `tests/fixtures/fxtr_openapi.py`, add `PUBLISH_DIR: Path = EXAMPLES_DIR / "publish"`. Append to `tests/test_openapi_contract.py`:

```python
SANDBOX_ENV: dict[str, str] = {"sandbox": "PYXCORE_TEST"}


def _publish_bodies(suffix: str) -> list[Any]:
    return [
        pytest.param(path, id=path.name)
        for path in sorted(PUBLISH_DIR.glob(f"*{suffix}"))
        if "-response" not in path.name
    ]


class TestPublishFixtures:
    """Every request body in examples/publish/ is a valid SDMX structure message
    that names only the sandbox agency. Response captures (``*-response.*``) are
    covered by TestCapturedExamples instead."""

    @pytest.mark.parametrize("path", _publish_bodies(".json"))
    def test_json_body_is_valid_sdmx_json_2_0_0(self, path: Path) -> None:
        document = json.loads(expand(path.read_text(encoding="utf-8"), SANDBOX_ENV))
        errors = _errors(
            Draft202012Validator(
                load_sdmx_schema("sdmx-json-structure-schema-2.0.0.json")
            ),
            document,
        )
        assert not errors, "\n".join(errors)

    @pytest.mark.parametrize("path", _publish_bodies(".json") + _publish_bodies(".xml"))
    def test_body_passes_the_sandbox_guard(self, path: Path) -> None:
        body = expand(path.read_text(encoding="utf-8"), SANDBOX_ENV).encode()
        check_write("POST", "/structure", body, "PYXCORE_TEST")  # raises if not
```

  Imports: `from _probe_manifest import expand` and `from _sandbox import check_write`. Check that `load_sdmx_schema` takes that file name; it reads from `docs/api/schemas/`, so match its argument convention.

  Two more cases still need tests:
  - **XML bodies** (Task 9) need a well-formedness test using `xml.etree.ElementTree.fromstring(...)`, with the comment `# noqa: S314 - parses committed fixtures, not untrusted input`.
  - **pysdmx parsing** of the JSON bodies needs `test_json_body_parses_with_pysdmx`, which calls `pysdmx.io.read_sdmx(text)` and asserts that every artefact's `agency == "PYXCORE_TEST"`. pysdmx's XML reader needs the `xml` extra, which isn't installed, so pysdmx checks JSON only.

- [ ] **Step 3: Append the controls** to `docs/api/probes.yaml`, at the end of `controls:`, just before the `observations:` line:

```yaml
  # ------------------------------------------------------------ write surface ---
  # docs/testing/api-test-plan.md §5 K. Each `standard` states what SDMX-REST
  # v2.0.0 or HTTP requires, and `observed` starts equal to it: the hypothesis a
  # writes run tests. A control that regresses becomes a register entry and moves
  # to `probes:`. Every write targets {sandbox}; scripts/_sandbox.py refuses
  # anything else.
  - id: API-AUTH-01
    title: A write without a token is refused; with one it reaches the handler
    requests:
      - name: control — DELETE without a token is 401 with a challenge
        path: /structure/codelist/{sandbox}/PROBE_AUTH_ABSENT/1.0.0-draft
        method: DELETE
        expect: 401 with WWW-Authenticate
        observed: {status: 401, header: {WWW-Authenticate: present}}
        standard: {basis: normative, rule: "a 401 carries a WWW-Authenticate challenge (RFC 9110 §15.5.2)", status: 401, header: {WWW-Authenticate: present}}
      - name: control — POST without a token is 401, before the body is read
        path: /structure
        method: POST
        body: codelist-auth-sdmx-json-2.0.0.json
        headers: {Content-Type: "application/vnd.sdmx.structure+json; version=2.0.0"}
        expect: '401'
        observed: {status: 401}
        standard: {basis: normative, rule: "a submit without credentials is refused with 401", status: 401}
      - name: control — DELETE with a token reaches the handler (404, nothing to delete)
        path: /structure/codelist/{sandbox}/PROBE_AUTH_ABSENT/1.0.0-draft
        method: DELETE
        auth: bearer
        expect: '404'
        observed: {status: 404}
        standard: {basis: normative, rule: "deleting an artefact that does not exist is 404", status: 404}
    teardown:
      - name: delete PROBE_CL_AUTH, in case the anonymous POST created it
        path: /structure/codelist/{sandbox}/PROBE_CL_AUTH/1.0.0-draft
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
  - id: API-AUTH-02
    title: A malformed Authorization header is refused
    requests:
      - name: control — "Bearer" with no token is refused
        path: /structure/codelist/{sandbox}/PROBE_AUTH_ABSENT/1.0.0-draft
        method: DELETE
        headers: {Authorization: Bearer}
        expect: 400 or 401
        observed: {status: [400, 401]}
        standard: {basis: normative, rule: "a malformed bearer header is 400 invalid_request or 401 (RFC 6750 §3.1)", status: [400, 401]}
      - name: control — an unknown scheme is 401
        path: /structure/codelist/{sandbox}/PROBE_AUTH_ABSENT/1.0.0-draft
        method: DELETE
        headers: {Authorization: Token pyxcore-probe-not-a-bearer}
        expect: '401'
        observed: {status: 401}
        standard: {basis: normative, rule: "credentials in an unsupported scheme are 401 (RFC 9110 §11.6.1)", status: 401}
  - id: API-AUTH-03
    title: A well-formed but wrong token is refused
    requests:
      - name: control — a wrong bearer token is 401
        path: /structure/codelist/{sandbox}/PROBE_AUTH_ABSENT/1.0.0-draft
        method: DELETE
        headers: {Authorization: Bearer pyxcore-probe-invalid-0000000000000000}
        expect: 401 with WWW-Authenticate
        observed: {status: 401, header: {WWW-Authenticate: present}}
        standard: {basis: normative, rule: "an invalid token is 401 invalid_token (RFC 6750 §3.1)", status: 401, header: {WWW-Authenticate: present}}
  - id: API-AUTH-04
    title: A valid token does not change what a read returns
    requests:
      - name: control — anonymous read of the reference dataflow
        path: /data/dataflow/{flow}
        expect: 200, 97 observations
        observed: {status: 200, observations: 97}
        standard: {basis: none}
      - name: control — the same read with a token
        path: /data/dataflow/{flow}
        auth: bearer
        expect: 200, 97 observations
        observed: {status: 200, observations: 97}
        standard: {basis: none}
      - name: control — anonymous list of dataflows
        path: /structure/dataflow
        expect: 200, three dataflows
        observed: {status: 200, json_path: [{path: data.dataflows, length: 3}]}
        standard: {basis: none}
      - name: control — the same list with a token
        path: /structure/dataflow
        auth: bearer
        expect: 200, three dataflows
        observed: {status: 200, json_path: [{path: data.dataflows, length: 3}]}
        standard: {basis: none}
  - id: API-AUTH-05
    title: A read with a wrong token
    requests:
      - name: control — a read with a wrong bearer token
        path: /data/dataflow/{flow}
        headers: {Authorization: Bearer pyxcore-probe-invalid-0000000000000000}
        expect: 401, or 200 if the read ignores credentials
        observed: {status: 401}
        standard: {basis: recommended, rule: "an invalid token SHOULD be answered 401 (RFC 6750 §3.1)", status: 401}
```

  Before relying on them, confirm each predicate's syntax against the "Predicates" list in the `probes.yaml` header: `header` with `present`, `json_path` with `length`, and `status` with a list. Copy the shapes existing controls use. `API-AUTH-04` uses absolute counts because a token-needing invariant isn't allowed (follow-up memo).

- [ ] **Step 4: Check offline that the runner will accept it.** Run:

```bash
uv run --group spec python -c "import sys; sys.path.insert(0,'scripts'); from _probe_manifest import load_manifest, manifest_problems, PUBLISH_DIR; p = manifest_problems(load_manifest(), PUBLISH_DIR); print(p or 'OK')"
uv run --group spec python -m pytest tests/test_insomnia_collection.py tests/test_openapi_contract.py -m "not integration" -q
```

  Expected: `OK`, and green tests. If `test_insomnia_collection` requires something of controls (a title, ID uniqueness, or an entry in the test plan), satisfy it here. `make api-probe`, the read-only run, must still not send any of these writes: `needs_token` is true for every write. Confirm it with `uv run --group spec python scripts/run_api_probes.py run --only API-AUTH-01`. That run sends only the gate and the baseline, and reports `API-AUTH-01` as `skipped (needs token)`. Delete the results file it writes; it is not evidence.

- [ ] **Step 5: Don't commit.** The slice commits once, in Task 8.

### Task 7: Hand-off — the user runs slice 1

- [ ] **Step 1: Stop and hand over.** Post this to the user, and wait:

> Slice 1 is ready: five auth-matrix controls in `probes.yaml`, none sent yet. Everything targets `PYXCORE_TEST`, and the only artefact it could create is `PROBE_CL_AUTH`, which is deleted afterwards.
>
> In your own terminal, from the repository root:
>
> - **Git Bash:** `read -rs XCORE_TOKEN && export XCORE_TOKEN`, then paste the token. Nothing is echoed or kept in history.
> - **PowerShell 7:** `$env:XCORE_TOKEN = Read-Host -MaskInput`.
>
> Then run:
>
> ```bash
> uv run --group spec python scripts/run_api_probes.py run --writes --only API-AUTH-01,API-AUTH-02,API-AUTH-03,API-AUTH-04,API-AUTH-05
> uv run --group spec python scripts/run_api_probes.py cleanup
> ```
>
> Finally, check that the token didn't leak. In Git Bash:
>
> ```bash
> grep -rlF "$XCORE_TOKEN" docs/ .probe-evidence/ && echo LEAK || echo clean
> ```
>
> Tell me when it's done, and paste the last line of each command. Don't paste the token.

- [ ] **Step 2: Check the hand-off.** These outcomes stop the plan:
  - The cleanup line names anything deleted beyond `PROBE_CL_AUTH`.
  - Any teardown failure is reported.
  - The leak check prints `LEAK`.

  If any of them happens, apply the stop conditions above. Otherwise continue.

### Task 8: Document slice 1 and commit it

**Files:** `docs/api/openapi.yaml`, `docs/api/DEVIATIONS.md`, `docs/api/probes.yaml`, `docs/api/examples/publish/*`, `tests/test_openapi_contract.py`, new `tests/test_openapi_write_contract.py`, `tests/fixtures/fxtr_openapi.py`, `Makefile`, `pyproject.toml`, `docs/testing/api-test-plan.md`, regenerated collections, `docs/api/manifest.json`.

- [ ] **Step 1: Triage.** Open the newest `docs/testing/reports/xcore-api-results-*-writes.json`. For each `API-AUTH-0n`, record:
  - the verdict;
  - each request's `status`, its `www-authenticate` and `content-type` headers, and its `excerpt`.

  Read full bodies from `.probe-evidence/<sha256[:20]>.body`. Then apply this table:

| Evidence | Decision |
|---|---|
| A write without a token, or with a wrong one, returned 2xx | **Security finding. Stop and tell the user now** (§4.5). Then add the `security` severity, as §4.5 lists, and a `D-nn` entry. |
| `API-AUTH-01` holds: 401 with a challenge, and 404 with a token | Writes require a bearer token. Add `bearerAuth`. |
| 401 without `WWW-Authenticate`, or 403 instead of 401 | Writes still require a token. Add a `D-nn` entry for the missing challenge or wrong status. |
| The token-holding DELETE returned something other than 404 | Record what it did, in the `deleteStructure` description and as a `D-nn` entry if it breaks SDMX. |
| `API-AUTH-04` regresses: the token changes a read | The read exception in spec §3.2 applies: that GET declares `security: [{}, {bearerAuth: []}]` and says what changes. |
| `API-AUTH-05` returned 200 | The read ignores credentials. Not a defect against `basis: recommended`; record it in the Authentication prose and leave the control as observed. |

  For every regressed control:
  1. Move it to `probes:` with the next free `D-nn` (`grep -o "### D-[0-9]*" docs/api/DEVIATIONS.md | sort | tail -1`).
  2. Rename its requests from "control —" to "deviation —".
  3. Set `observed` to what was seen, and keep `standard`.
  4. Add a `report:` block in the style of its neighbours, with `summary`, `requires`, `refs`, `impact` and `fix`.
  5. Write the `### D-nn — <summary> · <severity>` entry in `DEVIATIONS.md`, following the entry template at the top of the file, with the evidence quoted.
  6. Add its ID to a new **Publishing** theme in `probes.yaml`'s `report.themes`.

  A control that holds stays a control.

- [ ] **Step 2: Copy the evidence verbatim.** For each response the spec will quote (for example, the 401 body), run `cp .probe-evidence/<sha20>.body docs/api/examples/publish/auth-<what>-response.<json|txt>`. Check with `grep -c "Bearer [A-Za-z0-9]" FILE` that it holds no token. Add a JSON response to `EXAMPLE_SCHEMA_MAP` only if the spec assigns it a schema.

- [ ] **Step 3: Write the spec.** In `docs/api/openapi.yaml`:
  - Replace "## Authentication / None…" with what was observed: the header format, the status, challenge and body for each matrix row, and whether a token changes reads. Cite every `D-nn`.
  - Add `components.securitySchemes.bearerAuth: {type: http, scheme: bearer, description: …}`. The description says the token is static and comes from the xcore team.
  - Add the tag `Structure maintenance` after `Registration`, per §3.3.
  - Add `delete:` to the `/structure/{artefactType}/{agencyID}/{resourceID}/{version}` path item, with:
    - `operationId: deleteStructure`;
    - `tags: [Structure maintenance]`;
    - `security: [{bearerAuth: []}]`;
    - exactly the responses observed: the no-token status, a reference to a new `components.responses.Unauthorized`, and the 404;
    - `x-implementation-status: partial`;
    - a description saying that only authentication and the absent-artefact 404 have been observed so far, and that deleting an existing artefact is probed in slice 4 (`API-SMAINT-10`).

    Order the methods `get`, then `delete`.
  - Add the same no-token response to nothing else yet. `POST /structure` gets its operation in slice 2, which cites this slice's evidence for its 401.

- [ ] **Step 4: Replace the security tests (spec §5.2).** In `tests/fixtures/fxtr_openapi.py`, add:

```python
#: Lower-case HTTP methods an OpenAPI path item can hold.
HTTP_METHODS: tuple[str, ...] = (
    "get", "put", "post", "delete", "options", "head", "patch", "trace",
)  # fmt: skip

#: OpenAPI's lower-case names for the methods that change state. Distinct from
#: scripts/_sandbox.py's upper-case WRITE_METHODS, which reads HTTP requests.
OAS_WRITE_METHODS: tuple[str, ...] = ("post", "put", "patch", "delete")

#: Tags every write operation carries one of (spec §3.3).
MAINTENANCE_TAGS: frozenset[str] = frozenset(
    {"Structure maintenance", "Data maintenance"}
)


def operations(spec: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """Return ``(path, method, operation)`` for every operation in the spec."""
    return [
        (path, method, operation)
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if method in HTTP_METHODS
    ]
```

In `tests/test_openapi_contract.py::TestSpecValidity`:
  - **delete** `test_spec_declares_no_security_schemes`;
  - change `test_every_operation_declares_implementation_status` to iterate `operations(openapi_spec)` instead of filtering `method == "get"`;
  - add:

```python
def test_bearer_auth_is_the_only_security_scheme(
    self, openapi_spec: dict[str, Any]
) -> None:
    schemes = openapi_spec["components"]["securitySchemes"]
    assert {k: (v["type"], v["scheme"]) for k, v in schemes.items()} == {
        "bearerAuth": ("http", "bearer")
    }


def test_no_security_applies_document_wide(self, openapi_spec: dict[str, Any]) -> None:
    # Reads are anonymous; a top-level requirement would put a lock on them.
    assert "security" not in openapi_spec


def test_every_write_states_its_security(self, openapi_spec: dict[str, Any]) -> None:
    silent = [
        op["operationId"]
        for _, method, op in operations(openapi_spec)
        if method in OAS_WRITE_METHODS and "security" not in op
    ]
    assert not silent, f"writes silent about authentication: {silent}"


def test_an_accepted_write_needs_a_token_or_cites_why_not(
    self, openapi_spec: dict[str, Any]
) -> None:
    unexplained = [
        op["operationId"]
        for _, method, op in operations(openapi_spec)
        if method in OAS_WRITE_METHODS
        and op["x-implementation-status"] in ("implemented", "partial")
        and {"bearerAuth": []} not in op["security"]
        and not op.get("x-sdmx-deviation")
    ]
    assert not unexplained, f"accepted writes needing no token: {unexplained}"


def test_a_read_with_security_keeps_the_token_optional(
    self, openapi_spec: dict[str, Any]
) -> None:
    mandatory = [
        op["operationId"]
        for _, method, op in operations(openapi_spec)
        if method == "get" and "security" in op and {} not in op["security"]
    ]
    assert not mandatory, f"reads that would demand a token: {mandatory}"


def test_every_write_carries_a_maintenance_tag(
    self, openapi_spec: dict[str, Any]
) -> None:
    untagged = [
        op["operationId"]
        for _, method, op in operations(openapi_spec)
        if method in OAS_WRITE_METHODS
        and not set(op.get("tags", [])) & MAINTENANCE_TAGS
    ]
    assert not untagged, f"writes without a maintenance tag: {untagged}"
```

  Change the comment at `test_service_requires_no_authentication` to: `# No GET declares security (TestSpecValidity), so an anonymous read must work.`

  The page-console tests in `TestTryItOut` cover GETs only, which stays correct.

- [ ] **Step 5: Create the write contract (spec §4.3).** Create `tests/test_openapi_write_contract.py`:

```python
"""Live contract tests for the write surface of the as-built xcore description.

Every test here sends writes to QA, so all of them are marked ``integration``
and ``writes``. Only ``make contract-write`` runs them, and they skip unless
``XCORE_TOKEN`` is set; ``make contract`` never selects them. Every write first
passes the sandbox guard (``scripts/_sandbox.py``), the one the probe runner
uses, so a test here can only touch the sandbox agency.
"""

from __future__ import annotations

import os

import httpx
import pytest

from _probe_manifest import load_manifest
from _sandbox import check_write
from tests.fixtures.fxtr_openapi import QA_BASE_URL

#: Where the token comes from, as for the probe runner.
CREDENTIAL_ENV: str = "XCORE_TOKEN"

#: The agency every write targets: probes.yaml's, so the runner and these tests
#: cannot disagree.
SANDBOX: str = str(load_manifest()["environment"]["sandbox"])

#: A codelist that never exists, for requests that must not change anything.
ABSENT: str = f"/structure/codelist/{SANDBOX}/PROBE_AUTH_ABSENT/1.0.0-draft"

TIMEOUT = httpx.Timeout(60.0)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.writes,
    pytest.mark.skipif(
        not os.environ.get(CREDENTIAL_ENV), reason=f"needs {CREDENTIAL_ENV}"
    ),
]


def _credential() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ[CREDENTIAL_ENV]}"}


def _write(
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """Send one write to QA, once the sandbox guard allows it.

    Args:
        method: The HTTP method.
        path: The path relative to the server URL.
        body: The request body, if any.
        headers: Extra headers, e.g. from :func:`_credential`.

    Returns:
        The response.

    Raises:
        ValueError: If ``path`` does not start with exactly one ``/``:
            ``//host`` would name another host, not a path on the service.
        SandboxViolationError: If the write could touch anything outside the
            sandbox agency.
    """
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"path must start with exactly one '/': {path!r}")
    check_write(method, path, body, SANDBOX)
    return httpx.request(
        method,
        f"{QA_BASE_URL}{path}",
        content=body,
        headers=headers or {},
        timeout=TIMEOUT,
    )


class TestAuthentication:
    def test_a_write_without_a_token_is_refused(self) -> None:
        # deleteStructure's documented no-token response.
        assert _write("DELETE", ABSENT).status_code == 401

    def test_a_token_reaches_the_handler(self) -> None:
        assert _write("DELETE", ABSENT, headers=_credential()).status_code == 404
```

  Replace `401` and `404` with the statuses `openapi.yaml` now documents, if the evidence differs. Then make these other changes:
  - **Makefile**, after `contract`:

```make
contract-write: ## Replay the write contract against QA, in the sandbox agency only (needs XCORE_TOKEN)
	uv run --group spec python -m pytest -m "integration and writes" -v
```

  - **`pyproject.toml`:** change the `writes` marker text to `"writes: changes the live QA service, sandbox agency only; always together with integration; needs XCORE_TOKEN; never run by make contract"`.
  - **`CLAUDE.md` Key Commands:** add `make contract-write`.

- [ ] **Step 6: Bring the test plan up to date.** In `docs/testing/api-test-plan.md` §5 K:
  - set each `API-AUTH-0n` row's status to `done — <date>`, with its `D-nn` where one was registered;
  - change the heading's "open" to "in progress".

- [ ] **Step 7: Regenerate and verify.** Run, in order:
  1. The Insomnia and Postman builders.
  2. `uv run python docs/api/_manifest.py --update`.
  3. The full gate.
  4. The read-only live contract: `uv run --group spec python -m pytest -m "integration and not writes" -q`. The two known failures are expected; nothing else may fail.

  Then ask the user to run `make contract-write` themselves. On this machine the command is `uv run --group spec python -m pytest -m "integration and writes" -v`, run with `XCORE_TOKEN` set, and it must pass. Wait for their result.

- [ ] **Step 8: Commit the slice.**

```bash
git add docs/api tests Makefile pyproject.toml CLAUDE.md docs/testing/api-test-plan.md
git commit -m "docs(api): document authentication from the slice-1 auth matrix"
```

  Write a body that lists each control's verdict and any `D-nn` added. If there is a security finding, the body says the xcore team was told first.

---

## Part C — Slice 2: structure create

### Task 9: Write the structure-create controls

**Files:**
- Create in `docs/api/examples/publish/`:
  - `codelist-bulk-sdmx-json-2.0.0.json`
  - `codelist-typed-sdmx-json-2.0.0.json`
  - `codelist-sdmx-ml-3.0.xml`
  - `codelist-sdmx-ml-2.1.xml`
  - `dataflow-missing-dsd-sdmx-json-2.0.0.json`
- Modify: `docs/api/probes.yaml` (controls); `tests/test_openapi_contract.py` (the XML well-formedness test promised in Task 6)

Each fixture names its own artefact, so one failed teardown can't make the next group fail with "already exists". Each group varies one thing: `01` and `02` differ only in the path, and `03` varies only the format. All five fixtures were validated before this plan was written:
- pysdmx 1.19.0 read every one; the XML files were read with the `xml` extra, using `validate=True`;
- the JSON files pass the vendored SDMX-JSON 2.0.0 schema;
- `check_write` allows each on `/structure` and `/structure/{type}`.

- [ ] **Step 1: Create the five fixtures** (LF, trailing newline).

`codelist-bulk-sdmx-json-2.0.0.json`: the Task 6 fixture, with every `PROBE_CL_AUTH` replaced by `PROBE_CL_BULK`, `"id": "PROBE_SUBMIT_AUTH"` replaced by `"id": "PROBE_SUBMIT_BULK"`, and both names set to `"py-xcore write probe: codelist sent to /structure"`.

`codelist-typed-sdmx-json-2.0.0.json`: the same again, with `PROBE_CL_TYPED`, `PROBE_SUBMIT_TYPED` and names set to `"py-xcore write probe: codelist sent to /structure/codelist"`.

`codelist-sdmx-ml-3.0.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<mes:Structure xmlns:mes="http://www.sdmx.org/resources/sdmxml/schemas/v3_0/message" xmlns:str="http://www.sdmx.org/resources/sdmxml/schemas/v3_0/structure" xmlns:com="http://www.sdmx.org/resources/sdmxml/schemas/v3_0/common">
  <mes:Header>
    <mes:ID>PROBE_SUBMIT_ML30</mes:ID>
    <mes:Test>true</mes:Test>
    <mes:Prepared>2026-11-06T00:00:00Z</mes:Prepared>
    <mes:Sender id="{sandbox}"/>
  </mes:Header>
  <mes:Structures>
    <str:Codelists>
      <str:Codelist id="PROBE_CL_ML30" agencyID="{sandbox}" version="1.0.0-draft">
        <com:Name xml:lang="en">py-xcore write probe: codelist sent as SDMX-ML 3.0</com:Name>
        <str:Code id="A">
          <com:Name xml:lang="en">Alpha</com:Name>
        </str:Code>
        <str:Code id="B">
          <com:Name xml:lang="en">Beta</com:Name>
        </str:Code>
      </str:Codelist>
    </str:Codelists>
  </mes:Structures>
</mes:Structure>
```

`codelist-sdmx-ml-2.1.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<mes:Structure xmlns:mes="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message" xmlns:str="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure" xmlns:com="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common">
  <mes:Header>
    <mes:ID>PROBE_SUBMIT_ML21</mes:ID>
    <mes:Test>true</mes:Test>
    <mes:Prepared>2026-11-06T00:00:00Z</mes:Prepared>
    <mes:Sender id="{sandbox}"/>
  </mes:Header>
  <mes:Structures>
    <str:Codelists>
      <str:Codelist id="PROBE_CL_ML21" agencyID="{sandbox}" version="1.0" isFinal="false">
        <com:Name xml:lang="en">py-xcore write probe: codelist sent as SDMX-ML 2.1</com:Name>
        <str:Code id="A">
          <com:Name xml:lang="en">Alpha</com:Name>
        </str:Code>
        <str:Code id="B">
          <com:Name xml:lang="en">Beta</com:Name>
        </str:Code>
      </str:Codelist>
    </str:Codelists>
  </mes:Structures>
</mes:Structure>
```

`dataflow-missing-dsd-sdmx-json-2.0.0.json`:

```json
{
  "meta": {
    "schema": "https://raw.githubusercontent.com/sdmx-twg/sdmx-json/v2.0.0/structure-message/tools/schemas/2.0.0/sdmx-json-structure-schema.json",
    "id": "PROBE_SUBMIT_MISSING_REF",
    "test": true,
    "prepared": "2026-11-06T00:00:00Z",
    "contentLanguages": ["en"],
    "sender": {"id": "{sandbox}"}
  },
  "data": {
    "dataflows": [
      {
        "id": "PROBE_DF_MISSING_DSD",
        "agencyID": "{sandbox}",
        "version": "1.0.0-draft",
        "name": "py-xcore write probe: dataflow whose DSD does not exist",
        "names": {"en": "py-xcore write probe: dataflow whose DSD does not exist"},
        "structure": "urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure={sandbox}:PROBE_DSD_ABSENT(1.0.0-draft)"
      }
    ]
  }
}
```

- [ ] **Step 2: Add the XML well-formedness test** to `TestPublishFixtures`:

```python
    @pytest.mark.parametrize("path", _publish_bodies(".xml"))
    def test_xml_body_names_only_the_sandbox(self, path: Path) -> None:
        text = expand(path.read_text(encoding="utf-8"), SANDBOX_ENV)
        # S314: parses a committed fixture, not untrusted input.
        root = ElementTree.fromstring(text)  # noqa: S314
        agencies = {e.get("agencyID") for e in root.iter() if e.get("agencyID")}
        assert agencies == {"PYXCORE_TEST"}
```

  Import it with `from xml.etree import ElementTree`. Run `uv run --group spec python -m pytest tests/test_openapi_contract.py -k PublishFixtures -q`; every fixture must pass.

- [ ] **Step 3: Append the controls** after `API-AUTH-05`:

```yaml
  - id: API-SMAINT-01
    title: Bulk POST /structure creates an artefact (SDMX-JSON 2.0.0)
    requests:
      - name: control — POST /structure is 201
        path: /structure
        method: POST
        auth: bearer
        body: codelist-bulk-sdmx-json-2.0.0.json
        headers: {Content-Type: "application/vnd.sdmx.structure+json; version=2.0.0"}
        expect: 201 with a SubmitStructureResponse
        observed: {status: 201}
        standard: {basis: normative, rule: "a successful create is 201 (SDMX-REST v2.0.0 maintenance)", status: 201}
      - name: control — the created codelist reads back
        path: /structure/codelist/{sandbox}/PROBE_CL_BULK/1.0.0-draft
        expect: 200, the codelist with codes A and B
        observed: {status: 200, json_path: [{path: data.codelists, length: 1}]}
        standard: {basis: normative, rule: "a created artefact can be retrieved", status: 200}
    teardown:
      - name: delete PROBE_CL_BULK
        path: /structure/codelist/{sandbox}/PROBE_CL_BULK/1.0.0-draft
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
  - id: API-SMAINT-02
    title: POST /structure/{artefactType} creates an artefact of that type
    requests:
      - name: control — POST /structure/codelist is 201
        path: /structure/codelist
        method: POST
        auth: bearer
        body: codelist-typed-sdmx-json-2.0.0.json
        headers: {Content-Type: "application/vnd.sdmx.structure+json; version=2.0.0"}
        expect: '201'
        observed: {status: 201}
        standard: {basis: normative, rule: "a typed create is 201 (SDMX-REST v2.0.0 maintenance)", status: 201}
      - name: control — the created codelist reads back
        path: /structure/codelist/{sandbox}/PROBE_CL_TYPED/1.0.0-draft
        expect: '200'
        observed: {status: 200, json_path: [{path: data.codelists, length: 1}]}
        standard: {basis: normative, rule: "a created artefact can be retrieved", status: 200}
    teardown:
      - name: delete PROBE_CL_TYPED
        path: /structure/codelist/{sandbox}/PROBE_CL_TYPED/1.0.0-draft
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
  - id: API-SMAINT-03
    title: Which structure formats a create accepts
    requests:
      - name: control — SDMX-ML 3.0 to /structure is 201
        path: /structure
        method: POST
        auth: bearer
        body: codelist-sdmx-ml-3.0.xml
        headers: {Content-Type: "application/vnd.sdmx.structure+xml; version=3.0.0"}
        expect: '201'
        observed: {status: 201}
        standard: {basis: none}
      - name: control — SDMX-ML 2.1 to /structure is 201
        path: /structure
        method: POST
        auth: bearer
        body: codelist-sdmx-ml-2.1.xml
        headers: {Content-Type: "application/vnd.sdmx.structure+xml; version=2.1"}
        expect: '201'
        observed: {status: 201}
        standard: {basis: none}
    teardown:
      - name: delete PROBE_CL_ML30
        path: /structure/codelist/{sandbox}/PROBE_CL_ML30/1.0.0-draft
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
      - name: delete PROBE_CL_ML21
        path: /structure/codelist/{sandbox}/PROBE_CL_ML21/1.0
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
  - id: API-SMAINT-04
    title: A create whose references are missing is 409
    requests:
      - name: control — a dataflow whose DSD does not exist is 409
        path: /structure
        method: POST
        auth: bearer
        body: dataflow-missing-dsd-sdmx-json-2.0.0.json
        headers: {Content-Type: "application/vnd.sdmx.structure+json; version=2.0.0"}
        expect: '409'
        observed: {status: 409}
        standard: {basis: normative, rule: "missing references are 409 (SDMX-REST v2.0.0 maintenance)", status: 409}
    teardown:
      - name: delete PROBE_DF_MISSING_DSD, in case it was accepted
        path: /structure/dataflow/{sandbox}/PROBE_DF_MISSING_DSD/1.0.0-draft
        method: DELETE
        auth: bearer
        status: [200, 202, 204, 404]
```

  Formats are the server's choice, so `API-SMAINT-03` has `basis: none`. Its verdict records which formats work; a refused format isn't a deviation by itself.

- [ ] **Step 4: Check offline, as in Task 6, Step 4.** Don't commit.

### Task 10: Hand-off — the user runs slice 2

- [ ] **Step 1: Stop and hand over.** Post the Task 7 message, changed in three places:
  - the artefacts named are `PROBE_CL_BULK`, `PROBE_CL_TYPED`, `PROBE_CL_ML30`, `PROBE_CL_ML21` and `PROBE_DF_MISSING_DSD`;
  - the `--only` list is `API-SMAINT-01,API-SMAINT-02,API-SMAINT-03,API-SMAINT-04`;
  - add one sentence: "This is the first run that creates artefacts. If every create is refused with an error about the agency, stop there: `PYXCORE_TEST` may need registering by the xcore team."

  Wait for the user.

- [ ] **Step 2: Check the hand-off.** Use the same checks as Task 7, Step 2. Then check spec §9 explicitly:
  - an agency refusal is a stop condition;
  - so is a refusal of the draft version `1.0.0-draft`, for example with a versioning `409` on every JSON create. That needs a ruling (stable versions plus a new teardown approach) before going on.

### Task 11: Document slice 2 and commit it

- [ ] **Step 1: Triage**, as in Task 8, Step 1, with this table:

| Evidence | Decision |
|---|---|
| `01` holds | `POST /structure` creates. Document it as `submitStructures`. |
| `02` holds | `POST /structure/{artefactType}` creates. Document it as `submitStructuresOfType`. |
| A create returned 200, not 201 | Works, but is a deviation: add a `D-nn` (cosmetic or breaking, by the register's legend). |
| A create returned 2xx but the read-back failed | **Data-loss-class deviation:** the service acknowledged a write that didn't take effect. Add a `D-nn` and stop to tell the user. |
| `03`: a format returned 201 | That `Content-Type` goes into the operation's `requestBody.content`. |
| `03`: a format returned 4xx/415 | Leave that format out of `requestBody.content`, and say so in the description. Not a deviation. |
| `04` holds (409) | Document the 409 response, with the captured body. |
| `04` returned 201 | **Deviation:** the service accepts a dataflow with a dangling DSD reference. Add a `D-nn`; it is probably `breaking`. |
| Any response body is a `SubmitStructureResponse` | Capture it, then add a `components.schemas` entry (JSON) or an `.xml` example. |

- [ ] **Step 2: Copy the evidence verbatim** (`cp`), giving each capture a `-response` suffix. Then:
  - add JSON responses to `EXAMPLE_SCHEMA_MAP`;
  - add XML responses to a well-formedness test, in the style of Task 9, Step 2.

- [ ] **Step 3: Write the spec**, per spec §3.4 and §3.5:
  - New path items `/structure` and `/structure/{artefactType}`, each with only a `post:`.
    - `/structure/{artefactType}` reuses `ArtefactType`.
    - Both carry `tags: [Structure maintenance]`, `security: [{bearerAuth: []}]`, `x-implementation-status` and `x-sdmx-deviation`.
    - Their `requestBody` lists one content entry per accepted format. Each entry gets an `example`, inlined from its fixture with `{sandbox}` replaced by `PYXCORE_TEST`, so "Try it out" works where writes are switched on.
    - Their responses are exactly those observed: 201, or what was seen; the 401 from slice 1; and the 409 from `04`.
  - New components: `requestBodies.StructureSubmission` and `responses.SubmitStructureResult`.
  - The Scope prose stops saying writes are "deliberately absent"; it lists what is now documented.
  - "## Read this before publishing" starts with whatever trap the evidence shows. If there is none yet, add the section in slice 3.

  Swagger UI fills a request body from its `example`. Check that it renders, in `make api-site` with both switches on.

- [ ] **Step 4: Add the write contract tests.** Add a `TestStructureCreate` class to `tests/test_openapi_write_contract.py`. It runs a create, read-back and delete cycle for each accepted format; the delete runs in `try/finally`.

  Template, for the JSON bulk create:

```python
class TestStructureCreate:
    def test_bulk_post_creates_a_codelist(self) -> None:
        fixture = PUBLISH_DIR / "codelist-bulk-sdmx-json-2.0.0.json"
        body = expand(
            fixture.read_text(encoding="utf-8"), {"sandbox": SANDBOX}
        ).encode()
        path = f"/structure/codelist/{SANDBOX}/PROBE_CL_BULK/1.0.0-draft"
        headers = {
            **_credential(),
            "Content-Type": "application/vnd.sdmx.structure+json; version=2.0.0",
        }
        try:
            created = _write("POST", "/structure", body=body, headers=headers)
            assert created.status_code == 201  # the documented create status
            assert httpx.get(f"{QA_BASE_URL}{path}", timeout=TIMEOUT).status_code == 200
        finally:
            _write("DELETE", path, headers=_credential())
```

  Imports: `from _probe_manifest import expand` and `from tests.fixtures.fxtr_openapi import PUBLISH_DIR`. Use the documented statuses. Add one test per accepted format, and one for the 409. Ask the user to run `make contract-write`, as in Task 8, Step 7.

- [ ] **Step 5: Bring the test plan up to date**, as in Task 8, Step 6, for `API-SMAINT-01` to `04`. In `docs/api/README.md`:
  - add `examples/publish/` to the file table;
  - replace "All 15 operations are anonymous `GET`s" with the new counts.

- [ ] **Step 6: Regenerate, verify, and commit**, as in Task 8, Steps 7–8. Use the commit message `docs(api): document structure create from the slice-2 probes`.

---

## Part D — Close

### Task 12: Plan slices 3–7, and leave the session recoverable

- [ ] **Step 1: Write the next plan.** Invoke `superpowers:writing-plans` for slices 3–7 (spec §4.2), building on slice 2's evidence:
  - the accepted formats;
  - whether draft versions work;
  - the delete statuses, now known from the teardowns.

  Carry the slice-5 follow-ups:
  - refuse a `/data` or `/availability` write whose second segment is neither a known context nor a comma flowRef (an ID-only `POST /data/MILLED_RICE` passes today);
  - handle SDMX-CSV 1.0 `DATAFLOW`;
  - extend `CLEANUP_ORDER` for data and for any new artefact type.

- [ ] **Step 2: Update memory.** In `project-write-api-stage2-followups.md`:
  - mark the items this plan closed: `contract-write` and its test file; status lists; Content-Type; the `--only` controls; the manifest tool;
  - keep the slice-5 items;
  - record which slices are done, with their commit hashes.

- [ ] **Step 3: Run the final verification:**
  - the full gate;
  - `uv run python docs/api/_manifest.py`, which prints `OK`;
  - the manifest entries match git's stored files. Check this with the snippet below, which compares each entry's md5 against `git show :docs/api/<name>`:

```bash
uv run python -c "import json,hashlib,subprocess; m=json.load(open('docs/api/manifest.json',encoding='utf-8')); print([n for n,e in m['files'].items() if hashlib.md5(subprocess.run(['git','show',f':docs/api/{n}'],capture_output=True,check=True).stdout,usedforsecurity=False).hexdigest()!=e['checksum']] or 'all match')"
```

  Then ask the user whether to push. Never push without asking.
