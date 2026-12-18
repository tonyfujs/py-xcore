"""Tests for scripts/report_python_cap.py."""

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

import report_python_cap
from report_python_cap import PYPROJECT, python_cap, report, resolution_error

#: What uv prints when a resolution fails, cut down to its last line.
NO_WHEELS = "hint: Wheels are required for `pyarrow`"


def pyproject(requires_python: str) -> str:
    return f'[project]\nname = "x"\nrequires-python = "{requires_python}"\n'


class TestPythonCap:
    def test_python_cap_reads_the_releases_either_side_of_the_bound(self) -> None:
        assert python_cap(pyproject(">=3.11,<3.15")) == ("3.14", "3.15")

    def test_python_cap_reads_a_range_written_with_spaces(self) -> None:
        assert python_cap(pyproject(">= 3.11, < 3.15")) == ("3.14", "3.15")

    def test_python_cap_is_none_without_an_upper_bound(self) -> None:
        assert python_cap(pyproject(">=3.11")) is None

    def test_python_cap_skips_an_excluded_release(self) -> None:
        assert python_cap(pyproject(">=3.11,!=3.12.0,<3.15")) == ("3.14", "3.15")

    def test_python_cap_takes_the_lower_of_two_bounds(self) -> None:
        assert python_cap(pyproject(">=3.11,<3.16,<3.15")) == ("3.14", "3.15")

    def test_python_cap_of_the_repository_follows_its_classifiers(self) -> None:
        text = PYPROJECT.read_text(encoding="utf-8")
        newest = max(
            int(classifier.rsplit(".", 1)[1])
            for classifier in tomllib.loads(text)["project"]["classifiers"]
            if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", classifier)
        )
        assert python_cap(text) == (f"3.{newest}", f"3.{newest + 1}")

    @pytest.mark.parametrize(
        "requires_python",
        ["<=3.14", "<4", "~=3.11", "==3.14.*", ">=3.11,<3.15.0", ""],
    )
    def test_python_cap_rejects_a_bound_it_cannot_read(self, requires_python) -> None:
        with pytest.raises(ValueError, match=r"at most an upper bound written `<3\.N`"):
            python_cap(pyproject(requires_python))

    @pytest.mark.parametrize("exclusion", ["!=3.14.*", "!=3.14", "!= 3.14.*"])
    def test_python_cap_rejects_a_range_without_its_newest_release(
        self, exclusion
    ) -> None:
        with pytest.raises(ValueError, match=r"excludes 3\.14, the release below"):
            python_cap(pyproject(f">=3.11,{exclusion},<3.15"))

    def test_python_cap_rejects_text_that_is_not_toml(self) -> None:
        with pytest.raises(ValueError, match="not valid TOML"):
            python_cap("[project")

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "project = 1",
            '[project]\nname = "x"\n',
            "[project]\nrequires-python = 3",
        ],
    )
    def test_python_cap_rejects_a_project_without_the_field(self, text) -> None:
        with pytest.raises(ValueError, match="declares no requires-python"):
            python_cap(text)


def fake_uv(
    monkeypatch: pytest.MonkeyPatch, returncode: int, stderr: str = ""
) -> list[list[str]]:
    """Stand in for uv: every run ends the same way, and its argv is recorded."""
    seen: list[list[str]] = []

    def run(argv: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout="", stderr=stderr)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


class TestResolutionError:
    def test_resolution_error_is_none_when_uv_resolves(self, monkeypatch) -> None:
        fake_uv(monkeypatch, 0)
        assert resolution_error("3.14", "uv") is None

    def test_resolution_error_is_what_uv_explains(self, monkeypatch) -> None:
        fake_uv(monkeypatch, 1, f"\n{NO_WHEELS}\n")
        assert resolution_error("3.15", "uv") == f"on linux: {NO_WHEELS}"

    def test_resolution_error_names_the_status_of_a_silent_uv(
        self, monkeypatch
    ) -> None:
        fake_uv(monkeypatch, 2)
        assert resolution_error("3.15", "uv") == "on linux: uv exited with status 2"

    def test_resolution_error_resolves_for_the_release_named(self, monkeypatch) -> None:
        seen = fake_uv(monkeypatch, 0)
        resolution_error("3.15", "uv")
        assert seen[0][seen[0].index("--python-version") + 1] == "3.15"

    def test_resolution_error_resolves_for_every_platform(self, monkeypatch) -> None:
        seen = fake_uv(monkeypatch, 0)
        resolution_error("3.15", "uv")
        assert [argv[argv.index("--python-platform") + 1] for argv in seen] == [
            "linux",
            "windows",
            "macos",
        ]

    def test_resolution_error_stops_at_the_first_platform_that_fails(
        self, monkeypatch
    ) -> None:
        seen = fake_uv(monkeypatch, 1, NO_WHEELS)
        resolution_error("3.15", "uv")
        assert len(seen) == 1

    def test_resolution_error_accepts_wheels_only(self, monkeypatch) -> None:
        seen = fake_uv(monkeypatch, 0)
        resolution_error("3.15", "uv")
        assert seen[0][seen[0].index("--only-binary") + 1] == ":all:"

    def test_resolution_error_reads_the_repository_project(self, monkeypatch) -> None:
        seen = fake_uv(monkeypatch, 0)
        resolution_error("3.15", "/opt/uv")
        assert seen[0][:4] == ["/opt/uv", "pip", "compile", str(PYPROJECT)]


class TestReport:
    def test_report_succeeds_while_the_bound_holds(self) -> None:
        assert report("3.14", "3.15", None, NO_WHEELS)[0] == 0

    def test_report_says_the_bound_stays(self) -> None:
        assert report("3.14", "3.15", None, NO_WHEELS)[1].startswith(
            "Python 3.15: the runtime dependencies do not install yet, so "
            "requires-python stays at <3.15."
        )

    def test_report_repeats_why_the_excluded_release_fails(self) -> None:
        assert report("3.14", "3.15", None, NO_WHEELS)[1].endswith(f"\n{NO_WHEELS}")

    def test_report_fails_when_the_excluded_release_installs(self) -> None:
        assert report("3.14", "3.15", None, None)[0] == 1

    def test_report_is_an_actions_error_when_the_bound_can_move(self) -> None:
        assert report("3.14", "3.15", None, None)[1].startswith(
            "::error title=Python 3.15 installs now::"
        )

    def test_report_names_the_register_entry_to_follow(self) -> None:
        assert (
            "P-21 in docs/upstream/pysdmx-issues.md"
            in report("3.14", "3.15", None, None)[1]
        )

    def test_report_fails_when_the_admitted_release_does_not_install(self) -> None:
        assert report("3.14", "3.15", "no index", NO_WHEELS)[0] == 1

    def test_report_is_an_actions_error_when_the_range_is_wrong(self) -> None:
        assert report("3.14", "3.15", "no index", NO_WHEELS)[1].startswith(
            "::error title=Python 3.14 does not install::"
        )

    def test_report_repeats_why_the_admitted_release_fails(self) -> None:
        assert report("3.14", "3.15", "no index", NO_WHEELS)[1].endswith("\nno index")

    def test_report_puts_a_failed_control_before_a_lifted_bound(self) -> None:
        assert "Python 3.14 does not install" in report("3.14", "3.15", "x", None)[1]


class TestMain:
    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        """A project capped below 3.15, standing in for the repository's."""
        path = tmp_path / "pyproject.toml"
        path.write_text(pyproject(">=3.11,<3.15"), encoding="utf-8")
        monkeypatch.setattr(report_python_cap, "PYPROJECT", path)
        monkeypatch.setattr(shutil, "which", lambda _: "/opt/uv")
        return path

    @pytest.fixture
    def resolutions(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, str | None]:
        """What each release resolves to; the default is what the bound claims."""
        outcome: dict[str, str | None] = {"3.14": None, "3.15": NO_WHEELS}
        monkeypatch.setattr(
            report_python_cap, "resolution_error", lambda python, _: outcome[python]
        )
        return outcome

    def test_main_succeeds_while_the_bound_holds(self, project, resolutions) -> None:
        assert report_python_cap.main() == 0

    def test_main_fails_when_the_bound_can_move(self, project, resolutions) -> None:
        resolutions["3.15"] = None
        assert report_python_cap.main() == 1

    def test_main_prints_the_report(self, project, resolutions, capsys) -> None:
        resolutions["3.15"] = None
        report_python_cap.main()
        assert capsys.readouterr().out.startswith("::error title=Python 3.15 installs")

    def test_main_has_nothing_to_watch_without_a_bound(
        self, project, monkeypatch, capsys
    ) -> None:
        project.write_text(pyproject(">=3.11"), encoding="utf-8")
        report_python_cap.main()
        assert capsys.readouterr().out == (
            "requires-python has no upper bound: nothing to watch\n"
        )

    def test_main_succeeds_without_a_bound(self, project) -> None:
        project.write_text(pyproject(">=3.11"), encoding="utf-8")
        assert report_python_cap.main() == 0

    def test_main_stops_when_uv_is_missing(self, project, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: None)
        with pytest.raises(SystemExit, match="uv is not on PATH"):
            report_python_cap.main()
