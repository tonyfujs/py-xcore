"""Tests for py_xcore._encode."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from pysdmx.errors import Invalid
from pysdmx.io import write_sdmx
from pysdmx.io.format import Format
from pysdmx.model import Component, Concept, MetadataReport, Role
from pysdmx.model.__base import MaintainableArtefact
from pysdmx.model.message import Header

from py_xcore import _encode
from tests.fixtures.fxtr_openapi import load_sdmx_schema
from tests.fixtures.fxtr_structures import (
    SANDBOX,
    publish_example,
    workflow_area_codelist,
    workflow_codelist,
    workflow_data_structure,
    workflow_structures,
)


def decoded(body: bytes) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(body)
    return result


def localised_codelist(body: bytes, language: str) -> dict[str, Any]:
    """The first codelist of ``body`` once localised text is added."""
    codelist: dict[str, Any] = decoded(_encode.add_localised_text(body, language))[
        "data"
    ]["codelists"][0]
    return codelist


def without_keys(value: Any, keys: frozenset[str]) -> Any:
    """``value`` with every ``keys`` entry removed, at any depth."""
    if isinstance(value, dict):
        return {k: without_keys(v, keys) for k, v in value.items() if k not in keys}
    if isinstance(value, list):
        return [without_keys(item, keys) for item in value]
    return value


class TestStructureMessage:
    def test_structure_message_validates_against_the_sdmx_json_schema(self) -> None:
        body = decoded(_encode.structure_message(workflow_structures()))
        validator = Draft202012Validator(
            load_sdmx_schema("sdmx-json-structure-schema-2.0.0.json")
        )
        assert [error.message for error in validator.iter_errors(body)] == []

    def test_structure_message_holds_every_artefact(self) -> None:
        body = decoded(_encode.structure_message(workflow_structures()))
        assert {key: len(items) for key, items in body["data"].items()} == {
            "codelists": 1,
            "conceptSchemes": 1,
            "dataStructures": 1,
            "dataflows": 1,
        }

    def test_structure_message_drops_an_empty_groups_list(self) -> None:
        body = decoded(_encode.structure_message([workflow_data_structure()]))
        components = body["data"]["dataStructures"][0]["dataStructureComponents"]
        assert "groups" not in components

    def test_structure_message_gives_each_message_its_own_id(self) -> None:
        first = decoded(_encode.structure_message([workflow_codelist()]))
        second = decoded(_encode.structure_message([workflow_codelist()]))
        assert first["meta"]["id"] != second["meta"]["id"]

    def test_structure_message_is_prepared_now(self) -> None:
        body = decoded(_encode.structure_message([workflow_codelist()]))
        prepared = datetime.fromisoformat(body["meta"]["prepared"])
        assert abs(datetime.now(UTC) - prepared) < timedelta(minutes=1)

    def test_structure_message_names_the_artefacts_agency_as_sender(self) -> None:
        body = decoded(_encode.structure_message([workflow_codelist()]))
        assert body["meta"]["sender"] == {"id": SANDBOX}

    def test_structure_message_accepts_a_tuple(self) -> None:
        body = decoded(_encode.structure_message((workflow_codelist(),)))
        assert len(body["data"]["codelists"]) == 1

    def test_structure_message_rejects_an_empty_sequence(self) -> None:
        with pytest.raises(ValueError, match="at least one artefact"):
            _encode.structure_message([])

    def test_structure_message_rejects_an_artefact_given_twice(self) -> None:
        with pytest.raises(ValueError, match=r"Codelist=PYXCORE_TEST:WF_.*twice"):
            _encode.structure_message([workflow_codelist(), workflow_codelist()])

    def test_structure_message_rejects_an_artefact_pysdmx_does_not_write(
        self,
    ) -> None:
        report = MetadataReport(
            id="REPORT",
            agency=SANDBOX,
            metadataflow="urn:sdmx:org.sdmx.infomodel.metadatastructure.Metadataflow="
            f"{SANDBOX}:MDF(1.0)",
            targets=[],
            attributes=[],
        )
        with pytest.raises(ValueError, match="wrote 1 of the 2 artefacts"):
            _encode.structure_message([workflow_codelist(), report])

    def test_structure_message_rejects_a_codelist_given_only_as_an_object(
        self,
    ) -> None:
        dsd = workflow_data_structure(local_codes=workflow_area_codelist())
        with pytest.raises(ValueError, match=r"REF_AREA.*local_enum_ref"):
            _encode.structure_message([dsd])

    def test_structure_message_reports_what_pysdmx_cannot_write(self) -> None:
        dsd = workflow_data_structure()
        unreferenced = Component(
            id="OBS_STATUS",
            required=False,
            role=Role.ATTRIBUTE,
            concept=Concept(id="OBS_STATUS"),
            attachment_level="O",
        )
        broken = type(dsd)(
            id=dsd.id,
            agency=dsd.agency,
            version=dsd.version,
            name=dsd.name,
            components=type(dsd.components)([*dsd.components, unreferenced]),
        )
        with pytest.raises(ValueError, match="Missing concept reference"):
            _encode.structure_message([broken])

    def test_structure_message_differs_from_workflow_4_only_where_expected(
        self,
    ) -> None:
        body = decoded(
            _encode.add_localised_text(
                _encode.structure_message([workflow_codelist()]), "en"
            )
        )
        example = publish_example("workflow-codelist-create-sdmx-json-2.0.0.json")
        expected = without_keys(example["data"], frozenset({"isPartial"}))
        assert body["data"] == expected

    def test_structure_message_differs_from_workflow_5_only_where_expected(
        self,
    ) -> None:
        body = decoded(
            _encode.add_localised_text(
                _encode.structure_message(workflow_structures()), "en"
            )
        )
        example = publish_example("workflow-dataset-structures-sdmx-json-2.0.0.json")
        # What pysdmx does not write, none of it required by SDMX-JSON 2.0.0:
        # isPartial (false is the default), each dimension's position, and the
        # ids of the dimension and measure descriptors.
        expected = without_keys(example["data"], frozenset({"isPartial", "position"}))
        components = expected["dataStructures"][0]["dataStructureComponents"]
        del components["dimensionList"]["id"]
        del components["measureList"]["id"]
        assert body["data"] == expected


class TestResourceType:
    @pytest.mark.parametrize(
        ("index", "expected"),
        [(0, "datastructure"), (1, "dataflow"), (2, "codelist"), (3, "conceptscheme")],
    )
    def test_resource_type_names_the_rest_resource(
        self, index: int, expected: str
    ) -> None:
        assert _encode.resource_type(workflow_structures()[index]) == expected

    def test_resource_type_rejects_a_type_without_a_resource(self) -> None:
        class Unlisted(MaintainableArtefact, frozen=True):
            pass

        with pytest.raises(ValueError, match="no SDMX-REST resource"):
            _encode.resource_type(Unlisted(id="X", agency=SANDBOX))


class TestAddLocalisedText:
    def test_add_localised_text_copies_every_name(self) -> None:
        body = _encode.structure_message([workflow_codelist()])
        codelist = localised_codelist(body, "en")
        assert [codelist["names"], *(code["names"] for code in codelist["codes"])] == [
            {"en": "py-xcore workflow: the codelist workflow 4 updates"},
            {"en": "Alpha"},
            {"en": "Beta"},
        ]

    def test_add_localised_text_copies_a_description(self) -> None:
        body = json.dumps(
            {"data": {"codelists": [{"id": "C", "description": "About C"}]}}
        ).encode()
        codelist = localised_codelist(body, "fr")
        assert codelist["descriptions"] == {"fr": "About C"}

    def test_add_localised_text_keeps_existing_translations(self) -> None:
        body = json.dumps(
            {"data": {"codelists": [{"name": "A", "names": {"fr": "Un"}}]}}
        ).encode()
        codelist = localised_codelist(body, "en")
        assert codelist["names"] == {"fr": "Un"}

    def test_add_localised_text_leaves_the_header_alone(self) -> None:
        body = json.dumps({"meta": {"name": "M"}, "data": {}}).encode()
        assert decoded(_encode.add_localised_text(body, "en"))["meta"] == {"name": "M"}


class TestPysdmxCanaries:
    """Each pins a pysdmx behaviour a workaround in ``_encode`` answers.

    A canary that starts failing means pysdmx changed: re-check the register
    entry it names, and retire the workaround if the defect is gone.
    """

    def test_p13_the_writer_emits_an_empty_groups_list(self) -> None:
        body = write_sdmx([workflow_data_structure()], Format.STRUCTURE_SDMX_JSON_2_0_0)
        assert body is not None
        components = json.loads(body)["data"]["dataStructures"][0]
        assert components["dataStructureComponents"]["groups"] == []

    def test_p14_header_defaults_are_fixed_at_import(self) -> None:
        assert (Header().id, Header().prepared) == (Header().id, Header().prepared)

    def test_p15_the_writer_rejects_a_tuple(self) -> None:
        with pytest.raises(Invalid, match="Only maintainable artefacts"):
            write_sdmx((workflow_codelist(),), Format.STRUCTURE_SDMX_JSON_2_0_0)

    def test_p16_the_writer_emits_no_names_map(self) -> None:
        body = write_sdmx([workflow_codelist()], Format.STRUCTURE_SDMX_JSON_2_0_0)
        assert body is not None
        assert "names" not in json.loads(body)["data"]["codelists"][0]

    def test_p17_the_writer_ignores_local_codes(self) -> None:
        dsd = workflow_data_structure(local_codes=workflow_area_codelist())
        body = write_sdmx([dsd], Format.STRUCTURE_SDMX_JSON_2_0_0)
        assert body is not None
        dimensions = json.loads(body)["data"]["dataStructures"][0][
            "dataStructureComponents"
        ]["dimensionList"]["dimensions"]
        assert "localRepresentation" not in dimensions[0]
