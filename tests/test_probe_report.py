"""Tests for scripts/_probe_report.py — the developer issue report.

Renders a synthetic run, so the tests pin the report's structure without
depending on a live service.
"""

from __future__ import annotations

from typing import Any

import pytest

from _probe_manifest import SKIPPED
from _probe_report import render
from tests.fixtures.fxtr_probes import (
    CODELIST_URL,
    STRUCTURE_URL,
    WRITE_HEADINGS,
    request_result,
    write_manifest,
)

MANIFEST: dict[str, Any] = {
    "report": {
        "title": "Test report",
        "intro": "Intro text.",
        "themes": [{"title": "Theme", "ids": ["D-01"], "text": "Why it matters."}],
        "asks": ["Please add a dataflow."],
    },
    "probes": [
        {
            "id": "D-01",
            "report": {
                "summary": "It breaks.",
                "requires": "It must not.",
                "refs": ["https://example.org/spec"],
                "impact": "Clients fail.",
                "fix": "Do it right.",
            },
            "requests": [
                {
                    "name": "deviation — the * case",
                    "path": "/data",
                    "standard": {"basis": "normative", "rule": "it conforms"},
                }
            ],
        }
    ],
    "controls": [],
    "observations": [],
}

HEADINGS: dict[str, tuple[str, str]] = {"D-01": ("a thing breaks", "breaking")}


def _results() -> dict[str, Any]:
    return {
        "run": {
            "started": "2026-10-19T10:00:00+00:00",
            "finished": "2026-10-19T10:04:00+00:00",
            "base_url": "https://xcore.test/sdmx",
            "git_commit": "abc1234",
            "curl_version": "curl 8.0",
            "user_agent": "test",
            "requests_sent": 1,
            "empty_reply_retries": 0,
        },
        "requests": [
            request_result(
                group="D-01",
                name="deviation — the * case",
                status=406,
                excerpt="{ message: bad }",
                size=16,
                observed=[{"predicate": "json_valid", "actual": "not valid JSON"}],
            )
        ],
        "probes": {"D-01": {"verdict": "reproduced", "confirmations": []}},
        "controls": {},
        "observations": {},
        "invariants": [],
        "schema": [],
        "latency": [],
    }


@pytest.fixture
def report() -> str:
    return render(_results(), MANIFEST, HEADINGS)


class TestRender:
    def test_render_starts_with_the_title(self, report: str) -> None:
        assert report.startswith("# Test report\n")

    def test_render_states_the_run_time_once_in_utc(self, report: str) -> None:
        assert "**Run:** 2026-10-19 10:00:00 UTC" in report

    def test_render_anchors_each_issue(self, report: str) -> None:
        assert '<a id="d-01"></a>\n\n### D-01 — a thing breaks' in report

    def test_render_prints_the_curl_command(self, report: str) -> None:
        assert "  curl -g -i https://xcore.test/sdmx/data/dataflow" in report

    def test_render_shows_a_short_error_body(self, report: str) -> None:
        assert "  { message: bad }" in report

    def test_render_marks_a_failing_standard(self, report: str) -> None:
        assert "SDMX (normative): it conforms — **fails**." in report

    def test_render_escapes_asterisks_in_request_names(self, report: str) -> None:
        assert "*deviation — the \\* case*" in report

    def test_render_links_themes_to_issues(self, report: str) -> None:
        assert "- **Theme** ([D-01](#d-01)). Why it matters." in report

    def test_render_lists_the_asks(self, report: str) -> None:
        assert "- Please add a dataflow." in report

    def test_render_counts_issues_by_severity(self, report: str) -> None:
        assert "| **breaking** | 1 |" in report

    def test_render_counts_skipped_probes_apart(self) -> None:
        results = _results()
        results["probes"]["D-02"] = {"verdict": SKIPPED, "confirmations": []}
        manifest = {
            **MANIFEST,
            "probes": [
                *MANIFEST["probes"],
                {
                    "id": "D-02",
                    "report": {"summary": "A write breaks."},
                    "requests": [
                        {
                            "name": "deviation — write",
                            "path": "/structure",
                            "method": "POST",
                            "standard": {"basis": "normative", "rule": "it conforms"},
                        }
                    ],
                },
            ],
        }
        headings = {**HEADINGS, "D-02": ("a write breaks", "breaking")}
        report = render(results, manifest, headings)
        assert "1 of 1 registered issues reproduced on this run." in report
        assert "Not run without a token: 1 (`make api-probe-writes`)." in report


class TestConfirmations:
    """A verdict is confirmed only when every pass agreed on it."""

    def _report(self, confirmations: list[str]) -> str:
        results = _results()
        results["probes"]["D-01"] = {
            "verdict": confirmations[0],
            "confirmations": confirmations,
        }
        return render(results, MANIFEST, HEADINGS)

    def test_render_marks_a_verdict_every_pass_agreed_on(self) -> None:
        report = self._report(["not reproduced"] * 3)
        assert "**not reproduced** — appears fixed (confirmed on 3 passes)" in report
        assert (
            "0 of 1 registered issues reproduced on this run; D-01 not reproduced."
            in report
        )

    def test_render_reports_disagreeing_passes_as_inconsistent(self) -> None:
        report = self._report(["not reproduced", "reproduced", "reproduced"])
        assert "appears fixed" not in report
        assert (
            "**inconsistent** across 3 passes: not reproduced, reproduced, reproduced"
            in report
        )

    def test_render_indexes_and_counts_an_inconsistent_probe_as_such(self) -> None:
        report = self._report(["not reproduced", "reproduced", "reproduced"])
        row = "| [D-01](#d-01) | a thing breaks | breaking | `/data` | inconsistent |"
        assert row in report
        assert (
            "0 of 1 registered issues reproduced on this run; D-01 inconsistent."
            in report
        )

    def test_render_states_a_single_pass_plainly(self) -> None:
        report = self._report(["reproduced"])
        assert "**This run:** reproduced · " in report


class TestWriteReproduction:
    """A write issue's reproduction is complete: setup, requests, teardown."""

    def _write_results(self) -> dict[str, Any]:
        results = _results()
        results["requests"] = [
            request_result(
                group="D-01",
                name="create the codelist",
                method="POST",
                status=201,
                curl=f"curl -g -i -X POST {STRUCTURE_URL}",
                scaffolding="setup",
            ),
            request_result(
                group="D-01",
                name="deviation — replace it",
                method="PUT",
                curl=f"curl -g -i -X PUT {CODELIST_URL}",
            ),
            request_result(
                group="D-01",
                name="delete the codelist",
                method="DELETE",
                curl=f"curl -g -i -X DELETE {CODELIST_URL}",
                scaffolding="teardown",
            ),
        ]
        return results

    def test_render_lists_setup_requests_and_teardown_in_run_order(self) -> None:
        report = render(self._write_results(), write_manifest(), WRITE_HEADINGS)
        order = [
            report.index("*create the codelist* — setup, expects `201`"),
            report.index("*deviation — replace it*"),
            report.index("*delete the codelist* — teardown, expects `200`"),
        ]
        assert order == sorted(order)

    def test_render_shows_a_list_of_scaffolding_statuses_as_alternatives(self) -> None:
        manifest = write_manifest()
        manifest["probes"][0]["teardown"][0]["status"] = [200, 404]
        report = render(self._write_results(), manifest, WRITE_HEADINGS)
        assert "*delete the codelist* — teardown, expects `200 or 404`" in report

    def test_render_prints_the_scaffolding_commands(self) -> None:
        report = render(self._write_results(), write_manifest(), WRITE_HEADINGS)
        assert f"  curl -g -i -X POST {STRUCTURE_URL}" in report
        assert f"  curl -g -i -X DELETE {CODELIST_URL}" in report

    def test_render_marks_scaffolding_that_did_not_run(self) -> None:
        results = self._write_results()
        results["requests"] = results["requests"][1:2]
        report = render(results, write_manifest(), WRITE_HEADINGS)
        assert report.count("(not run)") == 2
