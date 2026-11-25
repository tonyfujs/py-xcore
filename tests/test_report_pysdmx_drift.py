"""Tests for scripts/report_pysdmx_drift.py."""

from pathlib import Path

import pytest

import report_pysdmx_drift
from report_pysdmx_drift import LOCKFILE, locked_version, report

LOCK = """
version = 1

[[package]]
name = "httpx"
version = "0.28.1"

[[package]]
name = "pysdmx"
version = "1.23.0"
"""


class TestLockedVersion:
    def test_locked_version_reads_the_named_package(self) -> None:
        assert locked_version(LOCK) == "1.23.0"

    def test_locked_version_reads_another_package(self) -> None:
        assert locked_version(LOCK, "httpx") == "0.28.1"

    def test_locked_version_reads_the_repository_lock(self) -> None:
        version = locked_version(LOCKFILE.read_text(encoding="utf-8"))
        assert version.split(".")[0].isdigit()

    def test_locked_version_rejects_an_absent_package(self) -> None:
        with pytest.raises(ValueError, match=r"0 versions of numpy \(none\)"):
            locked_version(LOCK, "numpy")

    def test_locked_version_rejects_a_package_locked_twice(self) -> None:
        forked = LOCK + '\n[[package]]\nname = "pysdmx"\nversion = "1.24.0"\n'
        with pytest.raises(
            ValueError, match=r"2 versions of pysdmx \(1\.23\.0, 1\.24\.0\)"
        ):
            locked_version(forked)

    def test_locked_version_rejects_text_that_is_not_toml(self) -> None:
        with pytest.raises(ValueError, match="not valid TOML"):
            locked_version("[[package")

    @pytest.mark.parametrize("text", ["", "version = 1", 'package = "pysdmx"'])
    def test_locked_version_rejects_a_lock_without_packages(self, text) -> None:
        with pytest.raises(ValueError, match=r"no \[\[package\]\] entries"):
            locked_version(text)

    def test_locked_version_ignores_an_entry_without_a_version(self) -> None:
        text = LOCK + '\n[[package]]\nname = "pysdmx"\nsource = { virtual = "." }\n'
        assert locked_version(text) == "1.23.0"


class TestReport:
    def test_report_is_a_plain_line_when_the_lock_is_current(self) -> None:
        assert report("1.23.0", "1.23.0") == (
            "pysdmx 1.23.0: uv.lock holds the release under test"
        )

    def test_report_is_an_actions_warning_when_the_lock_is_behind(self) -> None:
        assert report("1.23.0", "1.24.0").startswith(
            "::warning title=uv.lock is behind pysdmx::uv.lock holds pysdmx 1.23.0"
        )

    def test_report_names_the_command_that_moves_the_lock(self) -> None:
        assert "`uv lock --upgrade-package pysdmx`" in report("1.23.0", "1.24.0")


class TestMain:
    @pytest.fixture
    def lockfile(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """A lock naming pysdmx 1.23.0, standing in for the repository's."""
        path = tmp_path / "uv.lock"
        path.write_text(LOCK, encoding="utf-8")
        monkeypatch.setattr(report_pysdmx_drift, "LOCKFILE", path)
        return path

    def test_main_reports_a_current_lock(self, lockfile, monkeypatch, capsys) -> None:
        monkeypatch.setattr(report_pysdmx_drift, "version", lambda _: "1.23.0")
        report_pysdmx_drift.main()
        assert capsys.readouterr().out == (
            "pysdmx 1.23.0: uv.lock holds the release under test\n"
        )

    def test_main_warns_about_a_lock_that_is_behind(
        self, lockfile, monkeypatch, capsys
    ) -> None:
        monkeypatch.setattr(report_pysdmx_drift, "version", lambda _: "1.24.0")
        report_pysdmx_drift.main()
        assert capsys.readouterr().out.startswith("::warning title=uv.lock is behind")

    def test_main_succeeds_when_the_lock_is_behind(self, lockfile, monkeypatch) -> None:
        monkeypatch.setattr(report_pysdmx_drift, "version", lambda _: "1.24.0")
        assert report_pysdmx_drift.main() == 0
