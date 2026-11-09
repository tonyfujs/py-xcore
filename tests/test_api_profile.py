"""Profiling the as-built description for one published environment."""

from typing import Any

import pytest

from _profile import (
    DEVIATIONS_PAGE,
    deviation_anchor,
    effective_base_url,
    environment_banner,
    link_citations,
    profile,
    try_it_out_switches,
)
from tests.fixtures.fxtr_openapi import QA_BASE_URL


def minimal_spec() -> dict[str, Any]:
    """A fresh, minimal description. Built per call because profile() copies."""
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "xcore SDMX Dissemination API",
            "description": "See [`DEVIATIONS.md`](./DEVIATIONS.md) and `D-11`.",
        },
        "servers": [{"url": QA_BASE_URL, "description": "QA instance."}],
        "paths": {
            "/data": {
                "get": {
                    "summary": "Retrieve observations, but see `D-14`.",
                    "description": "Pagination is broken; see `D-14`.",
                    "x-sdmx-deviation": ["D-11", "D-14"],
                }
            }
        },
    }


class TestDeviationAnchor:
    def test_anchor_is_lowercased(self) -> None:
        assert deviation_anchor("D-11") == "d-11"


class TestLinkCitations:
    def test_backticked_citation_becomes_a_link(self) -> None:
        assert link_citations("see `D-11`") == (f"see [`D-11`]({DEVIATIONS_PAGE}#d-11)")

    def test_every_citation_in_a_sentence_is_linked(self) -> None:
        linked = link_citations("`D-01` and `D-53`")
        assert linked.count(DEVIATIONS_PAGE) == 2

    @pytest.mark.parametrize(
        "text",
        [
            "D-11",
            "[D-06, D-11, D-13]",
            "x-sdmx-deviation: [D-04, D-26]",
        ],
    )
    def test_uncoded_ids_are_left_alone(self, text: str) -> None:
        # Bare ids appear only in x-sdmx-deviation lists, which are parsed by
        # TestDeviationRegister. Rewriting one would corrupt the register.
        assert link_citations(text) == text

    def test_an_already_linked_citation_is_not_nested(self) -> None:
        once = link_citations("see `D-11`")
        assert link_citations(once) == once


class TestEffectiveBaseUrl:
    def test_the_override_wins(self) -> None:
        assert (
            effective_base_url(minimal_spec(), "https://example.org/sdmx")
            == "https://example.org/sdmx"
        )

    def test_the_declared_server_is_the_fallback(self) -> None:
        assert effective_base_url(minimal_spec(), None) == QA_BASE_URL

    def test_an_empty_override_falls_back(self) -> None:
        # An unset Connect variable arrives as "" as readily as as None.
        assert effective_base_url(minimal_spec(), "") == QA_BASE_URL


class TestEnvironmentBanner:
    def test_every_line_is_a_blockquote(self) -> None:
        lines = environment_banner("https://example.org", "QA").splitlines()
        assert all(line.startswith(">") for line in lines)

    def test_the_label_is_named(self) -> None:
        assert "**QA**" in environment_banner("https://example.org", "QA")

    def test_an_absent_label_is_not_invented(self) -> None:
        # The caveat legitimately contains bold text, so assert on the lead
        # line: with no label it must describe "this environment", unnamed.
        lead = environment_banner("https://example.org", None).splitlines()[0]
        assert "this environment" in lead

    def test_the_url_is_named(self) -> None:
        assert "https://example.org" in environment_banner("https://example.org", None)

    def test_the_evidence_caveat_is_always_present(self) -> None:
        # This is the reason the register page shares the banner at all.
        assert "NonProductionDataflow=true" in environment_banner("https://x", None)

    def test_the_register_page_and_the_console_agree(self) -> None:
        # deviations.qmd builds its banner from effective_base_url +
        # environment_banner; profile() must produce the identical text, or the
        # two published pages would describe different environments.
        spec = minimal_spec()
        standalone = environment_banner(effective_base_url(spec, None), "QA")
        profiled = profile(spec, base_url=None, label="QA")
        assert profiled["info"]["description"].startswith(standalone)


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


class TestProfileServers:
    def test_base_url_replaces_the_declared_server(self) -> None:
        profiled = profile(
            minimal_spec(), base_url="https://example.org/sdmx", label=None
        )
        assert profiled["servers"] == [
            {
                "url": "https://example.org/sdmx",
                "description": "Set by XCORE_BASE_URL at deploy time.",
            }
        ]

    def test_declared_server_is_kept_when_no_base_url(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert profiled["servers"][0]["url"] == QA_BASE_URL

    def test_a_label_without_a_base_url_still_renames_the_server(self) -> None:
        # Otherwise the page titles itself "(staging)" while its server block
        # still reads "QA instance." - the document contradicting itself.
        profiled = profile(minimal_spec(), base_url=None, label="staging")
        assert profiled["servers"][0]["description"] == "staging instance."

    def test_a_label_without_a_base_url_keeps_the_declared_url(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label="staging")
        assert profiled["servers"][0]["url"] == QA_BASE_URL

    def test_neither_value_leaves_the_server_untouched(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert profiled["servers"] == minimal_spec()["servers"]

    def test_label_names_the_server(self) -> None:
        profiled = profile(
            minimal_spec(), base_url="https://example.org/sdmx", label="QA"
        )
        assert profiled["servers"][0]["description"] == "QA instance."


class TestProfileTitle:
    def test_label_is_appended_to_the_title(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label="QA")
        assert profiled["info"]["title"] == "xcore SDMX Dissemination API (QA)"

    def test_title_is_unchanged_without_a_label(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert profiled["info"]["title"] == "xcore SDMX Dissemination API"


class TestProfileBanner:
    def test_banner_leads_the_description(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert profiled["info"]["description"].startswith("> ")

    def test_banner_names_the_labelled_environment(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label="QA")
        assert "**QA**" in profiled["info"]["description"]

    def test_banner_names_the_effective_url_when_overridden(self) -> None:
        profiled = profile(
            minimal_spec(), base_url="https://example.org/sdmx", label=None
        )
        assert "https://example.org/sdmx" in profiled["info"]["description"]

    def test_banner_carries_the_qa_only_caveat(self) -> None:
        # The whole point of the banner: a reader must not mistake a QA-only
        # document for production truth.
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert "NonProductionDataflow=true" in profiled["info"]["description"]

    def test_banner_says_the_document_is_as_built(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert "as-built" in profiled["info"]["description"]


class TestProfileLinks:
    def test_repo_register_link_points_at_the_published_page(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert f"]({DEVIATIONS_PAGE})" in profiled["info"]["description"]

    def test_repo_register_link_no_longer_points_at_the_file(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        assert "](./DEVIATIONS.md)" not in profiled["info"]["description"]

    def test_operation_descriptions_are_linked(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        operation = profiled["paths"]["/data"]["get"]
        assert f"({DEVIATIONS_PAGE}#d-14)" in operation["description"]

    def test_operation_summaries_are_linked(self) -> None:
        profiled = profile(minimal_spec(), base_url=None, label=None)
        operation = profiled["paths"]["/data"]["get"]
        assert f"({DEVIATIONS_PAGE}#d-14)" in operation["summary"]

    def test_machine_readable_deviation_lists_are_untouched(self) -> None:
        # If this ever fails, the published page is corrupting the data that
        # tests/test_openapi_contract.py::TestDeviationRegister validates.
        profiled = profile(minimal_spec(), base_url=None, label=None)
        operation = profiled["paths"]["/data"]["get"]
        assert operation["x-sdmx-deviation"] == ["D-11", "D-14"]


class TestProfileImmutability:
    def test_the_argument_is_not_modified(self) -> None:
        spec = minimal_spec()
        profile(spec, base_url="https://example.org/sdmx", label="QA")
        assert spec == minimal_spec()


class TestProfileRealDescription:
    def test_real_deviation_lists_survive(self, openapi_spec: dict[str, Any]) -> None:
        path = "/data/{context}/{agencyID}/{resourceID}/{version}"
        original = openapi_spec["paths"][path]["get"]["x-sdmx-deviation"]
        profiled = profile(openapi_spec, base_url=None, label="QA")
        surviving = profiled["paths"][path]["get"]["x-sdmx-deviation"]
        assert surviving == original

    def test_real_description_gains_links(self, openapi_spec: dict[str, Any]) -> None:
        profiled = profile(openapi_spec, base_url=None, label="QA")
        assert f"({DEVIATIONS_PAGE}#d-11)" in profiled["info"]["description"]

    def test_real_description_is_not_mutated(
        self, openapi_spec: dict[str, Any]
    ) -> None:
        # openapi_spec is session-scoped and shared; profile() must copy.
        before = openapi_spec["info"]["description"]
        profile(openapi_spec, base_url="https://example.org", label="QA")
        assert openapi_spec["info"]["description"] == before
