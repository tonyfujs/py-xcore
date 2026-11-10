"""Checking the Posit Connect manifest against the directory it deploys.

The invariant these guard is easy to state and easy to break silently: Connect
redeploys only when ``manifest.json`` changes, so a stale manifest publishes
nothing and reports nothing. Each test below is one of the ways it goes stale.
"""

import json
import re
from pathlib import Path

import pytest

from _manifest import (
    MANIFEST_NAME,
    VERBATIM_DIRS,
    checksum,
    deployed_files,
    line_ending_problems,
    main,
    stale_entries,
    updated_manifest,
)

API_DIR = Path(__file__).resolve().parents[1] / "docs" / "api"


def build(root: Path, files: dict[str, str]) -> None:
    """Write ``files`` under ``root`` and a manifest that matches them."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    manifest = {
        "version": 1,
        "files": {name: {"checksum": checksum(root / name)} for name in files},
    }
    (root / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")


def manifest_of(root: Path) -> dict[str, object]:
    loaded: dict[str, object] = json.loads(
        (root / MANIFEST_NAME).read_text(encoding="utf-8")
    )
    return loaded


class TestDeployedFiles:
    def test_the_manifest_excludes_itself(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        assert MANIFEST_NAME not in deployed_files(tmp_path)

    def test_build_output_is_excluded(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "_site").mkdir()
        (tmp_path / "_site" / "index.html").write_text("x", encoding="utf-8")
        assert deployed_files(tmp_path) == {"openapi.yaml"}

    def test_local_vendor_downloads_are_excluded(self, tmp_path: Path) -> None:
        # Gitignored and fetched on demand: a clean checkout never has them.
        build(tmp_path, {"viewer/index.html": "a"})
        vendor = tmp_path / "viewer" / "vendor"
        vendor.mkdir()
        (vendor / "swagger-ui.css").write_text("x", encoding="utf-8")
        assert deployed_files(tmp_path) == {"viewer/index.html"}

    def test_nested_files_are_included(self, tmp_path: Path) -> None:
        build(tmp_path, {"examples/data.json": "{}"})
        assert deployed_files(tmp_path) == {"examples/data.json"}


class TestStaleEntries:
    def test_a_matching_manifest_has_no_problems(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a", "index.qmd": "b"})
        assert stale_entries(tmp_path, manifest_of(tmp_path)) == []

    def test_an_edited_file_is_detected(self, tmp_path: Path) -> None:
        # The case that matters: edit the spec, forget to regenerate.
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "openapi.yaml").write_text("edited", encoding="utf-8")
        problems = stale_entries(tmp_path, manifest_of(tmp_path))
        assert any("checksum is stale" in p for p in problems)

    def test_an_unrelated_manifest_edit_does_not_excuse_a_stale_map(
        self, tmp_path: Path
    ) -> None:
        # Touching manifest.json is not the same as regenerating it, which is
        # why path-presence in a diff is not a sufficient check.
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "openapi.yaml").write_text("edited", encoding="utf-8")
        manifest = manifest_of(tmp_path)
        manifest["comment"] = "an unrelated whitespace-ish edit"
        (tmp_path / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
        assert stale_entries(tmp_path, manifest_of(tmp_path))

    def test_an_added_file_is_detected(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "new.qmd").write_text("x", encoding="utf-8")
        problems = stale_entries(tmp_path, manifest_of(tmp_path))
        assert any("not listed" in p for p in problems)

    def test_a_removed_file_is_detected(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a", "gone.qmd": "b"})
        (tmp_path / "gone.qmd").unlink()
        problems = stale_entries(tmp_path, manifest_of(tmp_path))
        assert any("missing from disk" in p for p in problems)

    def test_a_manifest_without_a_files_map_is_rejected(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        assert stale_entries(tmp_path, {"version": 1}) == [
            "manifest.json has no `files` map"
        ]


class TestMain:
    def test_a_current_manifest_succeeds(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        assert main([str(tmp_path)]) == 0

    def test_a_stale_manifest_fails(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "openapi.yaml").write_text("edited", encoding="utf-8")
        assert main([str(tmp_path)]) == 1

    def test_a_missing_manifest_fails(self, tmp_path: Path) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / MANIFEST_NAME).unlink()
        assert main([str(tmp_path)]) == 1

    def test_the_failure_names_the_remedy(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        build(tmp_path, {"openapi.yaml": "a"})
        (tmp_path / "openapi.yaml").write_text("edited", encoding="utf-8")
        main([str(tmp_path)])
        assert "make api-manifest" in capsys.readouterr().out


#: The phase 0 latency probe, deployed to Connect the same way as docs/api/.
PROBE_DIR: Path = Path(__file__).resolve().parents[1] / "probes" / "supercore-latency"


class TestCommittedManifest:
    @pytest.mark.parametrize(
        "root", [API_DIR, PROBE_DIR], ids=["docs-api", "latency-probe"]
    )
    def test_the_real_manifest_is_current(self, root: Path) -> None:
        # The same assertion CI makes, so a stale manifest fails locally first.
        # The probe has no workflow step of its own, so this test is its check.
        manifest: dict[str, object] = json.loads(
            (root / MANIFEST_NAME).read_text(encoding="utf-8")
        )
        assert stale_entries(root, manifest) == []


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
