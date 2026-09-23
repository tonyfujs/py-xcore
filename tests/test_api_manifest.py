"""Checking the Posit Connect manifest against the directory it deploys.

The invariant these guard is easy to state and easy to break silently: Connect
redeploys only when ``manifest.json`` changes, so a stale manifest publishes
nothing and reports nothing. Each test below is one of the ways it goes stale.
"""

import json
from pathlib import Path

import pytest

from _manifest import MANIFEST_NAME, checksum, deployed_files, main, stale_entries

API_DIR = Path(__file__).resolve().parents[1] / "docs" / "api"


def build(root: Path, files: dict[str, str]) -> None:
    """Write ``files`` under ``root`` and a manifest that matches them."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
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


class TestCommittedManifest:
    def test_the_real_manifest_is_current(self) -> None:
        # The same assertion CI makes, so a stale manifest fails locally first.
        manifest: dict[str, object] = json.loads(
            (API_DIR / MANIFEST_NAME).read_text(encoding="utf-8")
        )
        assert stale_entries(API_DIR, manifest) == []
