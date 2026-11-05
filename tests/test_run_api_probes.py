"""Tests for scripts/run_api_probes.py — safety, verdicts and parsing.

Offline: nothing here starts curl or touches the network.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from _probe_manifest import AUTH_DISPLAY, SKIPPED, Response, curl_argv, curl_display
from _sandbox import SandboxViolationError
from run_api_probes import (
    Captured,
    Fetcher,
    MissingTokenError,
    _confirm,
    _parse_headers,
    _probe_results,
    cleanup,
    is_bounded,
    main,
    probe_verdict,
    redact,
    redact_bytes,
    results_path,
    run,
)
from tests.fixtures.fxtr_probes import (
    CODELIST_URL,
    CREDENTIAL,
    ENVIRONMENT,
    STRUCTURE_URL,
    FakeFetcher,
    request_result,
    write_manifest,
)

BASE = "https://idpms-qa.worldbank.org/disseminate/sdmx"


class TestIsBounded:
    @pytest.mark.parametrize(
        "path",
        [
            "/data",
            "/data/dataflow",
            "/data/dataflow/*/*",
            "/data/dataflow/WB.DEC",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/*.*",
            "/data/dataflow/TN1,WB.DEC/MILLED_RICE,DF_WDI_POPULATION/1.0",
        ],
    )
    def test_is_bounded_refuses_an_unbounded_population_query(self, path: str) -> None:
        assert not is_bounded(BASE + path)

    @pytest.mark.parametrize(
        "path",
        [
            "/data?limit=1",
            "/data/dataflow/*/*?c[REF_AREA]=ABW",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0/ABW.POP",
            "/data/dataflow/WB.DEC/DF_WDI_POPULATION/1.0?lastNObservations=1",
            "/data/dataflow/TN1/MILLED_RICE/1.0",
            "/data/dataflow/WB.DEC/DF_WDI_LABOR/1.0",
            "/structure/*/*/*/*",
        ],
    )
    def test_is_bounded_allows_a_bounded_or_small_query(self, path: str) -> None:
        assert is_bounded(BASE + path)


class TestParseHeaders:
    def test_parse_headers_reads_status_and_lowercases_names(self) -> None:
        status, headers = _parse_headers("HTTP/1.1 404 Not Found\r\nX-A: 1\r\n\r\n")
        assert (status, headers) == (404, {"x-a": "1"})

    def test_parse_headers_uses_the_last_block(self) -> None:
        raw = "HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nB: 2\r\n\r\n"
        assert _parse_headers(raw) == (200, {"b": "2"})

    def test_parse_headers_without_a_status_line(self) -> None:
        assert _parse_headers("") == (None, {})


class TestProbeVerdict:
    @pytest.mark.parametrize(
        ("results", "invariants", "verdict"),
        [
            ([request_result()], [], "reproduced"),
            ([request_result(observed_ok=False)], [], "changed"),
            ([request_result(standard_ok=True)], [], "not reproduced"),
            ([request_result(basis="none", standard_ok=None)], [], "not assessed"),
            ([request_result(basis="none", standard_ok=None)], [False], "reproduced"),
            (
                [request_result(status=None, error="curl: (52) Empty reply")],
                [],
                "error",
            ),
        ],
    )
    def test_probe_verdict_classifies(
        self, results: list[dict[str, Any]], invariants: list[bool], verdict: str
    ) -> None:
        assert probe_verdict(results, invariants) == verdict

    def test_probe_verdict_ignores_a_passing_control(self) -> None:
        results = [
            request_result(name="control — fine", standard_ok=True),
            request_result(standard_ok=True),
        ]
        assert probe_verdict(results, []) == "not reproduced"


def _write_probe() -> dict[str, Any]:
    probe: dict[str, Any] = write_manifest()["probes"][0]
    return probe


def _setup_request() -> dict[str, Any]:
    request: dict[str, Any] = _write_probe()["setup"][0]
    return request


class TestRedact:
    def test_redact_replaces_every_occurrence(self) -> None:
        text = f"a {CREDENTIAL} b {CREDENTIAL}"
        assert redact(text, CREDENTIAL) == "a *** b ***"

    def test_redact_without_a_credential_is_identity(self) -> None:
        assert redact("unchanged", None) == "unchanged"

    def test_redact_bytes_replaces_every_occurrence(self) -> None:
        assert redact_bytes(f"x{CREDENTIAL}".encode(), CREDENTIAL) == b"x***"


class TestFetcherCredential:
    def test_capture_refuses_a_write_without_a_credential(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, publish_dir=publish_dir)
        with pytest.raises(MissingTokenError, match="XCORE_TOKEN"):
            fetcher.capture(_setup_request())
        assert fetcher.sent_requests == []

    def test_capture_keeps_the_credential_off_the_command_line(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        display, transfer = fetcher.sent_requests[0]
        assert CREDENTIAL not in " ".join(display + transfer)

    def test_capture_sends_the_credential_through_a_header_file(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        assert fetcher.header_files == [f"Authorization: Bearer {CREDENTIAL}\n"]

    def test_capture_sends_the_expanded_body(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        assert b'agencyID="PYXCORE_TEST"' in fetcher.bodies_sent[0]

    def test_capture_records_the_redacted_command(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        captured = fetcher.capture(_setup_request())
        assert AUTH_DISPLAY in captured.curl


READ: dict[str, Any] = {"name": "read", "path": "/structure/dataflow/{flow}"}


class TestFetcherCache:
    def test_an_anonymous_read_is_cached(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT)
        fetcher.capture(READ)
        fetcher.capture(READ)
        assert len(fetcher.sent_requests) == 1

    def test_an_authenticated_read_never_hits_the_anonymous_entry(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        fetcher.capture(READ)
        fetcher.capture({**READ, "auth": "bearer"})
        assert len(fetcher.sent_requests) == 2

    def test_a_write_is_never_cached(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        fetcher.capture(_setup_request())
        assert len(fetcher.sent_requests) == 2


class TestFetcherSandbox:
    def test_capture_refuses_a_write_to_a_real_dataflow(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        request = {
            "name": "escape",
            "path": "/structure/dataflow/{flow}",
            "method": "DELETE",
            "auth": "bearer",
        }
        with pytest.raises(SandboxViolationError, match="TN1"):
            fetcher.capture(request)
        assert fetcher.sent_requests == []


class TestProbeCycle:
    def _fetcher(self, publish_dir: Path, **statuses: int) -> FakeFetcher:
        mapping = {("POST", STRUCTURE_URL): statuses.get("post", 201)}
        if "delete" in statuses:
            mapping[("DELETE", CODELIST_URL)] = statuses["delete"]
        return FakeFetcher(
            ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir, statuses=mapping
        )

    def test_probe_results_runs_setup_then_requests_then_teardown(
        self, publish_dir: Path
    ) -> None:
        fetcher = self._fetcher(publish_dir)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == ["POST", "PUT", "DELETE"]

    def test_a_failed_setup_skips_the_requests_but_tears_down(
        self, publish_dir: Path
    ) -> None:
        fetcher = self._fetcher(publish_dir, post=409)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_a_failed_setup_makes_the_verdict_an_error(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir, post=409)
        assert probe_verdict(_probe_results(_write_probe(), fetcher), []) == "error"

    def test_a_confirmation_reruns_the_whole_cycle(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        _confirm(_write_probe(), fetcher, [], "changed")
        assert fetcher.methods_sent == ["POST", "PUT", "DELETE"] * 2

    def test_teardown_runs_when_a_request_raises(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        probe = _write_probe()
        probe["requests"] = [
            {
                "name": "deviation — escape",
                "path": "/structure/dataflow/{flow}",
                "method": "DELETE",
                "auth": "bearer",
            }
        ]
        with pytest.raises(SandboxViolationError):
            _probe_results(probe, fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_a_failed_teardown_is_recorded(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir, delete=500)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.teardown_failures == ["D-01 / delete the codelist: 500"]


class TestRunWithoutCredential:
    def test_run_reports_a_credential_probe_as_skipped(self) -> None:
        results = run(write_manifest(), fetcher=FakeFetcher(ENVIRONMENT))
        assert results["probes"]["D-01"]["verdict"] == SKIPPED

    def test_run_sends_only_the_gate_for_a_skipped_probe(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT)
        run(write_manifest(), fetcher=fetcher)
        assert fetcher.methods_sent == ["GET"]

    def test_run_records_whether_writes_were_sent(self) -> None:
        results = run(write_manifest(), fetcher=FakeFetcher(ENVIRONMENT))
        assert results["run"]["writes"] is False


class TestCleanup:
    def _listing(self, artefacts: list[dict[str, str]], key: str) -> bytes:
        return json.dumps({"data": {key: artefacts}}).encode()

    def test_cleanup_deletes_in_reference_order(self) -> None:
        base = "https://xcore.test/sdmx/structure"
        bodies = {
            ("GET", f"{base}/dataflow/PYXCORE_TEST"): self._listing(
                [
                    {
                        "agencyID": "PYXCORE_TEST",
                        "id": "PROBE_DF",
                        "version": "1.0.0-draft",
                    }
                ],
                "dataflows",
            ),
            ("GET", f"{base}/codelist/PYXCORE_TEST"): self._listing(
                [
                    {
                        "agencyID": "PYXCORE_TEST",
                        "id": "PROBE_CL",
                        "version": "1.0.0-draft",
                    }
                ],
                "codelists",
            ),
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == [
            "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft -> 200",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft -> 200",
        ]

    def test_cleanup_ignores_other_agencies(self) -> None:
        listing = self._listing(
            [{"agencyID": "TN1", "id": "MILLED_RICE", "version": "1.0"}], "dataflows"
        )
        bodies = {
            ("GET", "https://xcore.test/sdmx/structure/dataflow/PYXCORE_TEST"): listing
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == []

    def test_cleanup_with_nothing_left_deletes_nothing(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        assert cleanup(fetcher) == []
        assert set(fetcher.methods_sent) == {"GET"}

    def test_cleanup_needs_a_credential(self) -> None:
        with pytest.raises(MissingTokenError):
            cleanup(FakeFetcher(ENVIRONMENT))


class TestMain:
    def test_main_refuses_writes_without_a_credential(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.delenv("XCORE_TOKEN", raising=False)
        assert main(["run", "--writes"]) == 2
        assert "XCORE_TOKEN" in capsys.readouterr().err

    def test_main_refuses_cleanup_without_a_credential(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("XCORE_TOKEN", raising=False)
        assert main(["cleanup"]) == 2

    def test_results_path_marks_a_writes_run(self) -> None:
        assert results_path("2026-11-05", writes=True).name == (
            "xcore-api-results-2026-11-05-writes.json"
        )

    def test_results_path_of_a_read_only_run_is_unchanged(self) -> None:
        assert results_path("2026-11-05").name == "xcore-api-results-2026-11-05.json"


def _skip_sleep(_seconds: float) -> None:
    """Stand in for ``time.sleep``, so no test waits."""


class EmptyReplyFetcher(FakeFetcher):
    """A fake fetcher whose every reply is empty, as curl reports exit 52."""

    def _execute(self, display_argv: list[str], transfer: list[str]) -> Captured:
        self.sent += 1
        self.sent_requests.append((display_argv, transfer))
        return Captured(
            Response(None, {}, b"", "empty reply", url=display_argv[-1]),
            display_argv[-1],
            curl_display(display_argv),
            0.0,
            52,
            retried=False,
        )


class TestFetcherRetry:
    @pytest.fixture(autouse=True)
    def _no_sleep(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("run_api_probes.time.sleep", _skip_sleep)

    def test_an_empty_reply_to_a_read_is_retried_once(self) -> None:
        fetcher = EmptyReplyFetcher(ENVIRONMENT)
        fetcher.capture(READ)
        assert len(fetcher.sent_requests) == 2

    def test_an_empty_reply_to_a_write_is_never_retried(
        self, publish_dir: Path
    ) -> None:
        fetcher = EmptyReplyFetcher(
            ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir
        )
        fetcher.capture(_setup_request())
        assert len(fetcher.sent_requests) == 1


class TestExecuteRedaction:
    """The real ``_execute``, with curl replaced by a fake that echoes the token."""

    def _execute(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        returncode: int = 0,
    ) -> tuple[Fetcher, Captured]:
        def fake_run(
            argv: list[str], **_options: Any
        ) -> subprocess.CompletedProcess[str]:
            # Bytes, not text: write_text would turn \r\n into \r\r\n on Windows.
            Path(argv[argv.index("-D") + 1]).write_bytes(
                f"HTTP/1.1 200 OK\r\nX-Echo: {CREDENTIAL}\r\n\r\n".encode("latin-1")
            )
            Path(argv[argv.index("-o") + 1]).write_bytes(f"echo {CREDENTIAL}".encode())
            return subprocess.CompletedProcess(argv, returncode, "", f"{CREDENTIAL}")

        monkeypatch.setattr("run_api_probes.subprocess.run", fake_run)
        monkeypatch.setattr("run_api_probes.time.sleep", _skip_sleep)
        fetcher = Fetcher(
            ENVIRONMENT, tmp_path / "evidence", token=CREDENTIAL, curl="curl"
        )
        argv = curl_argv(READ, ENVIRONMENT)
        return fetcher, fetcher._execute(argv, argv[3:])

    def test_execute_redacts_the_response_body(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, captured = self._execute(tmp_path, monkeypatch)
        assert captured.response.body == b"echo ***"

    def test_execute_redacts_the_response_headers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, captured = self._execute(tmp_path, monkeypatch)
        assert captured.response.headers["x-echo"] == "***"

    def test_execute_redacts_the_transport_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, captured = self._execute(tmp_path, monkeypatch, returncode=22)
        assert captured.response.error == "***"

    def test_execute_keeps_the_credential_out_of_the_evidence_files(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._execute(tmp_path, monkeypatch)
        kept = [
            f.read_text(encoding="utf-8") for f in (tmp_path / "evidence").iterdir()
        ]
        assert kept == ["echo ***"]
