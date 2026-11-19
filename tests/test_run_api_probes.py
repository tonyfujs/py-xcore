"""Tests for scripts/run_api_probes.py — safety, verdicts and parsing.

Offline: nothing here starts curl or touches the network.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from _probe_manifest import AUTH_DISPLAYS, SKIPPED, Response, curl_argv, curl_display
from _sandbox import SandboxViolationError
from run_api_probes import (
    BUDGET,
    TEARDOWN_RESERVE,
    BudgetExceededError,
    Captured,
    CleanupError,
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
            # Scaffolding is evidence, not a verdict input: a teardown that
            # failed at the transport level does not make the probe an error.
            (
                [
                    request_result(),
                    request_result(
                        name="delete", status=None, error="x", scaffolding="teardown"
                    ),
                ],
                [],
                "reproduced",
            ),
            (
                [request_result(name="create", scaffolding="setup", setup_failed=True)],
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
        assert fetcher.header_files == [f"x-api-key: {CREDENTIAL}\n"]

    def test_capture_keeps_the_bearer_scheme_for_the_d62_evidence(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture({**_setup_request(), "auth": "bearer"})
        assert fetcher.header_files == [f"Authorization: Bearer {CREDENTIAL}\n"]

    def test_capture_sends_the_expanded_body(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        assert b'agencyID="PYXCORE_TEST"' in fetcher.bodies_sent[0]

    def test_capture_records_the_redacted_command(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        captured = fetcher.capture(_setup_request())
        assert AUTH_DISPLAYS["api_key"] in captured.curl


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
        fetcher.capture({**READ, "auth": "api_key"})
        assert len(fetcher.sent_requests) == 2

    def test_a_write_is_never_cached(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(_setup_request())
        fetcher.capture(_setup_request())
        assert len(fetcher.sent_requests) == 2


class TestFetcherWriteEpoch:
    def test_capture_sends_a_read_again_after_a_write(self, publish_dir: Path) -> None:
        # A read-back after a write must ask the service, not the cache.
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(READ)
        fetcher.capture(_setup_request())
        fetcher.capture(READ)
        assert fetcher.methods_sent == ["GET", "POST", "GET"]

    def test_capture_caches_a_read_again_after_the_write(
        self, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(READ)
        fetcher.capture(_setup_request())
        fetcher.capture(READ)
        fetcher.capture(READ)
        assert fetcher.methods_sent == ["GET", "POST", "GET"]

    def test_capture_still_caches_a_read_without_a_write_between(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        fetcher.capture(READ)
        fetcher.capture({**READ, "auth": "api_key"})
        fetcher.capture(READ)
        assert fetcher.methods_sent == ["GET", "GET"]

    def test_capture_keeps_every_exchange_it_sends(self, publish_dir: Path) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, publish_dir=publish_dir)
        fetcher.capture(READ)
        fetcher.capture(READ)
        fetcher.capture({**READ, "auth": "api_key"})
        fetcher.capture(_setup_request())
        assert len(fetcher.captures) == 3

    def test_run_validates_the_payload_of_an_uncached_exchange(
        self, publish_dir: Path
    ) -> None:
        # The probe's PUT is never cached; its schema-invalid body must still
        # reach the schema validation.
        fetcher = FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 201},
            bodies={("PUT", CODELIST_URL): b'{"data": "not a message"}'},
        )
        results = run(write_manifest(), token=CREDENTIAL, fetcher=fetcher)
        assert [finding["url"] for finding in results["schema"]] == [CODELIST_URL]


class TestFetcherSandbox:
    def test_capture_refuses_a_write_to_a_real_dataflow(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        request = {
            "name": "escape",
            "path": "/structure/dataflow/{flow}",
            "method": "DELETE",
            "auth": "api_key",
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
        with pytest.raises(SandboxViolationError, match="outside the sandbox"):
            _probe_results(probe, fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_a_failed_teardown_is_recorded(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir, delete=500)
        _probe_results(_write_probe(), fetcher)
        assert fetcher.teardown_failures == ["D-01 / delete the codelist: 500"]

    def test_probe_results_records_the_scaffolding_in_run_order(
        self, publish_dir: Path
    ) -> None:
        results = _probe_results(_write_probe(), self._fetcher(publish_dir))
        assert [(r["name"], r.get("scaffolding")) for r in results] == [
            ("create the codelist", "setup"),
            ("deviation — replace it", None),
            ("delete the codelist", "teardown"),
        ]

    def test_a_failed_setup_is_recorded_beside_its_teardown(
        self, publish_dir: Path
    ) -> None:
        results = _probe_results(_write_probe(), self._fetcher(publish_dir, post=409))
        assert [(r.get("scaffolding"), r.get("setup_failed")) for r in results] == [
            ("setup", True),
            ("teardown", None),
        ]

    def test_a_failed_teardown_does_not_set_the_verdict(
        self, publish_dir: Path
    ) -> None:
        results = _probe_results(_write_probe(), self._fetcher(publish_dir, delete=500))
        assert probe_verdict(results, []) == "not reproduced"

    def test_a_budget_stop_still_tears_down(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        fetcher.sent = BUDGET - 1
        with pytest.raises(BudgetExceededError, match=f"budget of {BUDGET} reached"):
            _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == ["POST", "DELETE"]

    def test_the_teardown_reserve_is_bounded(self, publish_dir: Path) -> None:
        fetcher = self._fetcher(publish_dir)
        fetcher.sent = BUDGET + TEARDOWN_RESERVE
        with pytest.raises(BudgetExceededError, match="budget of"):
            _probe_results(_write_probe(), fetcher)
        assert fetcher.methods_sent == []


class TestGroupVerdicts:
    """A control or observation whose setup fails is an error, not a pass."""

    def _manifest(self, section: str) -> dict[str, Any]:
        manifest = write_manifest()
        group = {**manifest["probes"][0], "id": "G-01", "title": "A group"}
        manifest["probes"] = []
        manifest[section] = [group]
        return manifest

    @pytest.mark.parametrize("section", ["controls", "observations"])
    def test_a_failed_setup_makes_the_group_verdict_an_error(
        self, publish_dir: Path, section: str
    ) -> None:
        fetcher = FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 409},
        )
        results = run(self._manifest(section), fetcher=fetcher)
        assert results[section]["G-01"]["verdict"] == "error"

    @pytest.mark.parametrize(
        ("section", "verdict"), [("controls", "holds"), ("observations", "present")]
    )
    def test_scaffolding_does_not_set_the_group_verdict(
        self, publish_dir: Path, section: str, verdict: str
    ) -> None:
        fetcher = FakeFetcher(
            ENVIRONMENT,
            token=CREDENTIAL,
            publish_dir=publish_dir,
            statuses={("POST", STRUCTURE_URL): 201, ("DELETE", CODELIST_URL): 500},
        )
        results = run(self._manifest(section), fetcher=fetcher)
        assert results[section]["G-01"]["verdict"] == verdict
        assert [r.get("scaffolding") for r in results["requests"]] == [
            "setup",
            None,
            "teardown",
        ]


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


SANDBOX_BASE: str = "https://xcore.test/sdmx/structure"


def _listing(artefacts: list[dict[str, str]], key: str) -> bytes:
    return json.dumps({"data": {key: artefacts}}).encode()


def _artefact(artefact_id: str, version: str = "1.0.0-draft") -> dict[str, str]:
    return {"agencyID": "PYXCORE_TEST", "id": artefact_id, "version": version}


def _sandbox_listing_url(artefact_type: str) -> str:
    return f"{SANDBOX_BASE}/{artefact_type}/PYXCORE_TEST/*/*"


def _fetcher_with_a_refused_delete() -> FakeFetcher:
    """A fetcher whose sandbox holds one dataflow that refuses to be deleted."""
    path = "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft"
    bodies = {
        ("GET", _sandbox_listing_url("dataflow")): _listing(
            [_artefact("PROBE_DF")], "dataflows"
        )
    }
    statuses = {("DELETE", f"https://xcore.test/sdmx{path}"): 409}
    return FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies, statuses=statuses)


def _fetcher_with_a_refused_listing() -> FakeFetcher:
    statuses = {("GET", _sandbox_listing_url("dataflow")): 401}
    return FakeFetcher(ENVIRONMENT, token=CREDENTIAL, statuses=statuses)


class TestCleanup:
    def test_cleanup_deletes_in_reference_order(self) -> None:
        bodies = {
            ("GET", _sandbox_listing_url("dataflow")): _listing(
                [_artefact("PROBE_DF")], "dataflows"
            ),
            ("GET", _sandbox_listing_url("codelist")): _listing(
                [_artefact("PROBE_CL")], "codelists"
            ),
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == [
            "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft -> 200",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft -> 200",
        ]

    def test_cleanup_lists_every_version_of_every_sandbox_artefact(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        cleanup(fetcher)
        listed = [display[-1] for display, _ in fetcher.sent_requests]
        assert listed == [
            _sandbox_listing_url(kind)
            for kind in ("dataflow", "datastructure", "codelist", "conceptscheme")
        ]

    def test_cleanup_deletes_every_listed_version(self) -> None:
        bodies = {
            ("GET", _sandbox_listing_url("codelist")): _listing(
                [_artefact("PROBE_CL", "1.0.0-draft"), _artefact("PROBE_CL", "2.0.0")],
                "codelists",
            )
        }
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == [
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft -> 200",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/2.0.0 -> 200",
        ]

    def test_cleanup_ignores_other_agencies(self) -> None:
        listing = _listing(
            [{"agencyID": "TN1", "id": "MILLED_RICE", "version": "1.0"}], "dataflows"
        )
        bodies = {("GET", _sandbox_listing_url("dataflow")): listing}
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, bodies=bodies)
        assert cleanup(fetcher) == []

    def test_cleanup_with_nothing_left_deletes_nothing(self) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        assert cleanup(fetcher) == []
        assert set(fetcher.methods_sent) == {"GET"}

    def test_cleanup_treats_a_404_listing_as_empty(self) -> None:
        statuses = {("GET", _sandbox_listing_url("dataflow")): 404}
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, statuses=statuses)
        assert cleanup(fetcher) == []

    def test_cleanup_needs_a_credential(self) -> None:
        with pytest.raises(MissingTokenError, match="XCORE_TOKEN"):
            cleanup(FakeFetcher(ENVIRONMENT))


class TestCleanupFailures:
    @pytest.mark.parametrize("status", [401, 403, 500])
    def test_cleanup_raises_when_a_listing_is_refused(self, status: int) -> None:
        statuses = {("GET", _sandbox_listing_url("dataflow")): status}
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, statuses=statuses)
        with pytest.raises(CleanupError, match=f"list dataflow -> {status}"):
            cleanup(fetcher)

    def test_cleanup_goes_on_listing_after_a_refused_listing(self) -> None:
        statuses = {("GET", _sandbox_listing_url("dataflow")): 401}
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL, statuses=statuses)
        with pytest.raises(CleanupError, match="list dataflow -> 401"):
            cleanup(fetcher)
        assert len(fetcher.sent_requests) == 4

    def test_cleanup_raises_when_a_delete_is_refused(self) -> None:
        with pytest.raises(CleanupError, match=r"PROBE_DF/1\.0\.0-draft -> 409"):
            cleanup(_fetcher_with_a_refused_delete())

    def test_cleanup_error_keeps_the_delete_it_sent(self) -> None:
        with pytest.raises(
            CleanupError, match=r"PROBE_DF/1\.0\.0-draft -> 409"
        ) as caught:
            cleanup(_fetcher_with_a_refused_delete())
        assert caught.value.deleted == [
            "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft -> 409"
        ]

    def test_cleanup_error_message_joins_the_problems(self) -> None:
        error = CleanupError(["list dataflow -> 401", "list codelist -> 500"], [])
        assert str(error) == "list dataflow -> 401; list codelist -> 500"

    def test_cleanup_error_keeps_the_problems(self) -> None:
        error = CleanupError(["list dataflow -> 401"], ["/structure/x -> 200"])
        assert error.problems == ["list dataflow -> 401"]


def _route_cleanup(
    monkeypatch: pytest.MonkeyPatch, fetcher: FakeFetcher, publish_dir: Path
) -> None:
    """Make ``main(["cleanup"])`` sweep through ``fetcher`` instead of curl."""

    def factory(
        environment: dict[str, str], evidence: Path, *, token: str | None = None
    ) -> FakeFetcher:
        return fetcher

    monkeypatch.setattr("run_api_probes.load_manifest", write_manifest)
    monkeypatch.setattr("run_api_probes.PUBLISH_DIR", publish_dir)
    monkeypatch.setattr("run_api_probes.Fetcher", factory)
    monkeypatch.setenv("XCORE_TOKEN", CREDENTIAL)


class TestCleanupCommand:
    def test_main_cleanup_exits_zero_when_the_sandbox_is_empty(
        self, monkeypatch: pytest.MonkeyPatch, publish_dir: Path
    ) -> None:
        fetcher = FakeFetcher(ENVIRONMENT, token=CREDENTIAL)
        _route_cleanup(monkeypatch, fetcher, publish_dir)
        assert main(["cleanup"]) == 0

    def test_main_cleanup_exits_one_when_it_is_incomplete(
        self, monkeypatch: pytest.MonkeyPatch, publish_dir: Path
    ) -> None:
        _route_cleanup(monkeypatch, _fetcher_with_a_refused_listing(), publish_dir)
        assert main(["cleanup"]) == 1

    def test_main_cleanup_explains_an_incomplete_sweep(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        publish_dir: Path,
    ) -> None:
        _route_cleanup(monkeypatch, _fetcher_with_a_refused_listing(), publish_dir)
        main(["cleanup"])
        assert capsys.readouterr().err == (
            "error: cleanup incomplete: list dataflow -> 401. "
            "Fix the cause and re-run make api-probe-cleanup.\n"
        )

    def test_main_cleanup_still_prints_the_deletes_it_sent(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        publish_dir: Path,
    ) -> None:
        _route_cleanup(monkeypatch, _fetcher_with_a_refused_delete(), publish_dir)
        main(["cleanup"])
        assert capsys.readouterr().out == (
            "/structure/dataflow/PYXCORE_TEST/PROBE_DF/1.0.0-draft -> 409\n"
        )


def _unsafe_manifest() -> dict[str, Any]:
    """The write manifest with a teardown that forgot its method."""
    manifest = write_manifest()
    del manifest["probes"][0]["teardown"][0]["method"]
    return manifest


def _route_unsafe_manifest(
    monkeypatch: pytest.MonkeyPatch, publish_dir: Path
) -> list[dict[str, str]]:
    """Make ``main`` load an unsafe manifest; return every fetcher it builds."""
    built: list[dict[str, str]] = []

    def factory(
        environment: dict[str, str], evidence: Path, *, token: str | None = None
    ) -> FakeFetcher:
        built.append(environment)
        raise AssertionError("an unsafe manifest must never build a fetcher")

    monkeypatch.setattr("run_api_probes.load_manifest", _unsafe_manifest)
    monkeypatch.setattr("run_api_probes.PUBLISH_DIR", publish_dir)
    monkeypatch.setattr("run_api_probes.Fetcher", factory)
    monkeypatch.setenv("XCORE_TOKEN", CREDENTIAL)
    return built


class TestUnsafeManifest:
    def test_main_run_refuses_an_unsafe_manifest(
        self, monkeypatch: pytest.MonkeyPatch, publish_dir: Path
    ) -> None:
        _route_unsafe_manifest(monkeypatch, publish_dir)
        assert main(["run", "--writes"]) == 2

    def test_main_run_builds_no_fetcher_for_an_unsafe_manifest(
        self, monkeypatch: pytest.MonkeyPatch, publish_dir: Path
    ) -> None:
        built = _route_unsafe_manifest(monkeypatch, publish_dir)
        main(["run", "--writes"])
        assert built == []

    def test_main_run_prints_each_manifest_problem(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        publish_dir: Path,
    ) -> None:
        _route_unsafe_manifest(monkeypatch, publish_dir)
        main(["run", "--writes"])
        assert capsys.readouterr().err == (
            "error: probes.yaml: D-01 / teardown / delete the codelist: "
            "missing 'method'\n"
        )

    def test_main_cleanup_refuses_an_unsafe_manifest(
        self, monkeypatch: pytest.MonkeyPatch, publish_dir: Path
    ) -> None:
        _route_unsafe_manifest(monkeypatch, publish_dir)
        assert main(["cleanup"]) == 2


def _route_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, publish_dir: Path
) -> list[str | None]:
    """Make ``main(["run"])`` call a fake ``run``; return the tokens it got.

    ``XCORE_TOKEN`` is set, and the results file lands under ``tmp_path``.
    """
    tokens: list[str | None] = []

    def fake_run(
        manifest: dict[str, Any],
        *,
        only: set[str] | None = None,
        token: str | None = None,
        fetcher: Fetcher | None = None,
    ) -> dict[str, Any]:
        tokens.append(token)
        return {"run": {"requests_sent": 0, "teardown_failures": []}, "probes": {}}

    monkeypatch.setattr("run_api_probes.run", fake_run)
    monkeypatch.setattr("run_api_probes.load_manifest", write_manifest)
    monkeypatch.setattr("run_api_probes.PUBLISH_DIR", publish_dir)
    monkeypatch.setattr("run_api_probes.REPO_ROOT", tmp_path)
    monkeypatch.setattr("run_api_probes.REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setenv("XCORE_TOKEN", CREDENTIAL)
    return tokens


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

    def test_main_run_ignores_a_credential_in_the_shell(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, publish_dir: Path
    ) -> None:
        # The read-only promise: without --writes, XCORE_TOKEN is never read.
        tokens = _route_run(monkeypatch, tmp_path, publish_dir)
        main(["run"])
        assert tokens == [None]

    def test_main_run_writes_passes_the_credential(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, publish_dir: Path
    ) -> None:
        tokens = _route_run(monkeypatch, tmp_path, publish_dir)
        main(["run", "--writes"])
        assert tokens == [CREDENTIAL]

    def test_results_path_marks_a_writes_run(self) -> None:
        assert results_path("2026-11-05", writes=True).name == (
            "xcore-api-results-2026-11-05-writes.json"
        )

    def test_results_path_of_a_read_only_run_is_unchanged(self) -> None:
        assert results_path("2026-11-05").name == "xcore-api-results-2026-11-05.json"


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
