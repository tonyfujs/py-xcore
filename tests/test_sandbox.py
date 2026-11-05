"""Tests for scripts/_sandbox.py — the one rule every write passes.

Offline: the guard only reads a method, a path and a body.
"""

from __future__ import annotations

import pytest

from _sandbox import (
    PROTECTED_AGENCIES,
    SandboxViolationError,
    check_write,
    path_agency,
    write_targets,
)

SANDBOX = "PYXCORE_TEST"

CODELIST_XML = (
    b'<str:Codelist agencyID="PYXCORE_TEST" id="PROBE_CL" version="1.0.0-draft"/>'
)


class TestPathAgency:
    @pytest.mark.parametrize(
        ("path", "agency"),
        [
            ("/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0", "PYXCORE_TEST"),
            ("/data/dataflow/TN1/MILLED_RICE/1.0", "TN1"),
            ("/structure/codelist/*/*/*", "*"),
            ("/structure/codelist/PYXCORE_TEST?detail=full", "PYXCORE_TEST"),
            ("/structure", None),
            ("/structure/codelist", None),
            ("/vendor/upload", None),
        ],
    )
    def test_path_agency_reads_the_third_segment(
        self, path: str, agency: str | None
    ) -> None:
        assert path_agency(path) == agency


class TestWriteTargets:
    def test_write_targets_reads_xml_agency_ids(self) -> None:
        assert write_targets("/structure", CODELIST_XML) == {SANDBOX}

    def test_write_targets_reads_json_agency_ids(self) -> None:
        body = b'{"data": {"codelists": [{"agencyID": "PYXCORE_TEST", "id": "X"}]}}'
        assert write_targets("/structure/codelist", body) == {SANDBOX}

    def test_write_targets_reads_csv_structure_ids(self) -> None:
        body = (
            b"STRUCTURE,STRUCTURE_ID,ACTION,OBS_VALUE\n"
            b"dataflow,TN1:MILLED_RICE(1.0),I,1\n"
        )
        assert write_targets("/vendor/upload", body) == {"TN1"}

    def test_write_targets_reads_urns(self) -> None:
        body = (
            b'{"data": {"structure": "urn:sdmx:org.sdmx.infomodel.datastructure.'
            b'Dataflow=WB.DEC:DF_WDI_LABOR(1.0)"}}'
        )
        assert write_targets("/vendor/upload", body) == {"WB.DEC"}

    def test_write_targets_combines_path_and_body(self) -> None:
        assert write_targets("/structure/codelist/TN1/X/1.0", CODELIST_XML) == {
            "TN1",
            SANDBOX,
        }


class TestCheckWrite:
    def test_check_write_allows_a_sandbox_write(self) -> None:
        check_write(
            "PUT",
            "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft",
            CODELIST_XML,
            SANDBOX,
        )

    def test_check_write_allows_a_sandbox_bulk_submit(self) -> None:
        check_write("POST", "/structure", CODELIST_XML, SANDBOX)

    def test_check_write_ignores_reads(self) -> None:
        check_write("GET", "/data/dataflow/TN1/MILLED_RICE/1.0", None, SANDBOX)

    def test_check_write_refuses_a_real_dataflow(self) -> None:
        with pytest.raises(SandboxViolationError, match="outside the sandbox"):
            check_write(
                "DELETE", "/structure/dataflow/TN1/MILLED_RICE/1.0", None, SANDBOX
            )

    def test_check_write_refuses_a_bulk_submit_naming_another_agency(self) -> None:
        body = CODELIST_XML.replace(b"PYXCORE_TEST", b"WB.DEC")
        with pytest.raises(SandboxViolationError, match=r"WB\.DEC"):
            check_write("POST", "/structure", body, SANDBOX)

    def test_check_write_refuses_a_mixed_bulk_submit(self) -> None:
        body = CODELIST_XML + b'<str:Codelist agencyID="TN1" id="X" version="1.0"/>'
        with pytest.raises(SandboxViolationError, match="TN1"):
            check_write("POST", "/structure", body, SANDBOX)

    def test_check_write_refuses_csv_data_for_a_real_dataflow(self) -> None:
        body = b"STRUCTURE,STRUCTURE_ID,ACTION\ndataflow,TN1:MILLED_RICE(1.0),I\n"
        with pytest.raises(SandboxViolationError, match="TN1"):
            check_write("POST", "/vendor/upload", body, SANDBOX)

    def test_check_write_refuses_a_write_with_no_target(self) -> None:
        with pytest.raises(SandboxViolationError, match="cannot tell"):
            check_write("DELETE", "/vendor/reset", None, SANDBOX)

    def test_check_write_refuses_a_wildcard_agency(self) -> None:
        with pytest.raises(SandboxViolationError, match="outside the sandbox"):
            check_write("DELETE", "/structure/codelist/*/*/*", None, SANDBOX)

    def test_check_write_refuses_without_a_sandbox(self) -> None:
        with pytest.raises(SandboxViolationError, match="no sandbox"):
            check_write("POST", "/structure", CODELIST_XML, None)

    @pytest.mark.parametrize("agency", sorted(PROTECTED_AGENCIES))
    def test_check_write_refuses_a_protected_sandbox(self, agency: str) -> None:
        with pytest.raises(SandboxViolationError, match="protected"):
            check_write("POST", f"/structure/codelist/{agency}/X/1.0", None, agency)

    @pytest.mark.parametrize("sandbox", ["*", "PYXCORE_TEST+TN1", "PY XCORE"])
    def test_check_write_refuses_an_invalid_sandbox(self, sandbox: str) -> None:
        with pytest.raises(SandboxViolationError, match="no valid sandbox"):
            check_write("DELETE", "/structure/codelist/*/*/*", None, sandbox)

    def test_check_write_refuses_a_parent_segment(self) -> None:
        with pytest.raises(SandboxViolationError, match="ambiguous path"):
            check_write(
                "DELETE",
                "/structure/codelist/PYXCORE_TEST/../TN1/X/1.0",
                None,
                SANDBOX,
            )

    def test_check_write_refuses_an_empty_interior_segment(self) -> None:
        with pytest.raises(SandboxViolationError, match="ambiguous path"):
            check_write("DELETE", "/structure//PYXCORE_TEST/TN1/X/1.0", None, SANDBOX)

    def test_check_write_refuses_a_percent_encoded_parent_segment(self) -> None:
        with pytest.raises(SandboxViolationError, match="ambiguous path"):
            check_write(
                "DELETE",
                "/structure/codelist/PYXCORE_TEST/%2E%2E/TN1/X/1.0",
                None,
                SANDBOX,
            )

    @pytest.mark.parametrize(
        "path",
        [
            "/structure/codelist/PYXCORE_TEST;TN1/X/1.0",
            "/structure/codelist/PYXCORE_TEST\\..\\TN1/X/1.0",
        ],
    )
    def test_check_write_refuses_a_path_with_separator_characters(
        self, path: str
    ) -> None:
        with pytest.raises(SandboxViolationError, match="ambiguous path"):
            check_write("DELETE", path, None, SANDBOX)

    def test_check_write_allows_a_normal_sandbox_delete(self) -> None:
        check_write(
            "DELETE", "/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0", None, SANDBOX
        )

    def test_check_write_allows_a_sandbox_path_with_a_trailing_slash(self) -> None:
        check_write("POST", "/structure/", CODELIST_XML, SANDBOX)

    def test_check_write_allows_a_large_structure_xml_body(self) -> None:
        body = CODELIST_XML * 2700
        assert len(body) > 200_000
        check_write("POST", "/structure", body, SANDBOX)

    def test_check_write_refuses_a_csv_body_that_cannot_be_parsed(self) -> None:
        body = b"STRUCTURE,STRUCTURE_ID\n" + b"x" * 200_000
        with pytest.raises(SandboxViolationError, match="CSV body cannot be parsed"):
            check_write("POST", "/vendor/upload", body, SANDBOX)

    def test_check_write_allows_an_xml_body_with_a_bare_carriage_return(self) -> None:
        body = b"<a>x\ry</a>" + CODELIST_XML
        check_write("POST", "/structure", body, SANDBOX)
