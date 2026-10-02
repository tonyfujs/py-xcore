"""Tests for py_xcore._decode."""

import json
import logging
import re

import pytest
from pysdmx.errors import Invalid, PysdmxError
from pysdmx.model.dataset import ActionType

from py_xcore import _decode
from tests.fixtures.fxtr_client import (
    descendants_message,
    example_bytes,
    header_only_csv,
)

EXPECTED_COLUMNS = ["REF_AREA", "UNIT_MEASURE", "FREQ", "TIME_PERIOD", "OBS_VALUE"]


class TestKeepStructureArrays:
    def test_keep_structure_arrays_drops_unconsumed_arrays(self) -> None:
        kept = json.loads(
            _decode.keep_structure_arrays(
                example_bytes("structure-references-all.json")
            )
        )
        assert set(kept["data"]) == {
            "dataflows",
            "dataStructures",
            "codelists",
            "conceptSchemes",
            "agencySchemes",
            "categorySchemes",
            "categorisations",
        }

    def test_keep_structure_arrays_honours_a_custom_allow_list(self) -> None:
        kept = json.loads(
            _decode.keep_structure_arrays(
                example_bytes("structure-references-all.json"), frozenset({"dataflows"})
            )
        )
        assert list(kept["data"]) == ["dataflows"]

    def test_keep_structure_arrays_rejects_non_json(self) -> None:
        with pytest.raises(Invalid, match="Not a JSON structure message"):
            _decode.keep_structure_arrays(b"STRUCTURE,STRUCTURE_ID\n")

    def test_keep_structure_arrays_rejects_undecodable_bytes(self) -> None:
        with pytest.raises(Invalid, match="Not a JSON structure message"):
            _decode.keep_structure_arrays(b"\x80\x81\x82")

    def test_keep_structure_arrays_leaves_other_shapes_alone(self) -> None:
        assert _decode.keep_structure_arrays(b'{"data": []}') == b'{"data": []}'

    def test_keep_structure_arrays_logs_what_it_drops(self, caplog) -> None:
        with caplog.at_level(logging.WARNING, logger="py_xcore._decode"):
            _decode.keep_structure_arrays(
                example_bytes("structure-references-all.json")
            )
        assert "metadataStructures" in caplog.text


class TestReadStructures:
    def test_read_structures_parses_a_dataflow_message(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-dataflow.json"), validate=False
        )
        assert [flow.id for flow in message.get_dataflows()] == ["MILLED_RICE"]

    def test_read_structures_parses_the_trimmed_descendants_message(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        assert len(message.get_codelists()) == 3
        assert len(message.get_data_structure_definitions()) == 1

    def test_read_structures_rejects_the_raw_references_all_capture(self) -> None:
        """The pysdmx reader rejects xcore's metadataStructures (P-04).

        When this test starts failing, pysdmx has fixed P-04: retire the
        ``XcoreClient._prepare_structure_message`` workaround.
        """
        with pytest.raises(Invalid, match="could not be read"):
            _decode.read_structures(
                example_bytes("structure-references-all.json"), validate=False
            )

    def test_read_structures_rejects_an_empty_body(self) -> None:
        with pytest.raises(Invalid, match="Empty structure response"):
            _decode.read_structures(b"  ", validate=False)


class TestDataflowSchema:
    def test_dataflow_schema_uses_the_dataflow_context(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        dataflow, schema = _decode.dataflow_schema(message)
        assert dataflow.id == "MILLED_RICE"
        assert schema.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert schema.name == "Milled rice"

    def test_dataflow_schema_keeps_the_dsd_components_in_order(self) -> None:
        message = _decode.read_structures(descendants_message(), validate=False)
        _, schema = _decode.dataflow_schema(message)
        assert [c.id for c in schema.components.dimensions] == [
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
            "TIME_PERIOD",
        ]
        assert [c.id for c in schema.components.measures] == ["OBS_VALUE"]
        assert [c.id for c in schema.components.attributes] == ["SOURCE"]

    def test_dataflow_schema_requires_the_data_structure(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-dataflow.json"), validate=False
        )
        with pytest.raises(Invalid, match="Data structure missing"):
            _decode.dataflow_schema(message)

    def test_dataflow_schema_requires_exactly_one_dataflow(self) -> None:
        message = _decode.read_structures(
            example_bytes("structure-datastructure.json"), validate=False
        )
        with pytest.raises(Invalid, match="exactly one dataflow"):
            _decode.dataflow_schema(message)


class TestIsEmptyData:
    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            (b"", True),
            (b"  \n", True),
            (header_only_csv(), True),
            (b"DATAFLOW,KEY,OBS_VALUE\n", True),
            (example_bytes("data.csv"), False),
            (b'{"data": {}}', False),
            (b"<message/>", False),
            (b"undefined", False),
            (b"Internal Server Error", False),
        ],
    )
    def test_is_empty_data(self, body, expected) -> None:
        assert _decode.is_empty_data(body) is expected


def constant_source_csv() -> bytes:
    """``data.csv`` with the same SOURCE value on every row."""
    return re.sub(rb"Statistics_\d{4}", b"Statistics", example_bytes("data.csv"))


class TestReadDataset:
    def test_read_dataset_returns_a_typed_dataset(self, schema) -> None:
        dataset = _decode.read_dataset(example_bytes("data.csv"), schema=schema)
        assert dataset.data.shape == (97, 6)
        assert list(dataset.data.columns) == [*EXPECTED_COLUMNS, "SOURCE"]
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert str(dataset.data["REF_AREA"].dtype) == "string[pyarrow]"
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"
        assert dataset.action is ActionType.Information

    def test_read_dataset_keeps_a_varying_dataset_level_attribute(
        self, schema, caplog
    ) -> None:
        """Four SOURCE values in the capture (D-53); pysdmx would keep one (P-11)."""
        with caplog.at_level(logging.WARNING, logger="py_xcore._decode"):
            dataset = _decode.read_dataset(example_bytes("data.csv"), schema=schema)
        assert dataset.attributes == {"SOURCE": None}
        assert dataset.data["SOURCE"].nunique() == 4
        assert "SOURCE" in caplog.text
        assert "4 distinct values" in caplog.text

    def test_read_dataset_names_the_dataflow_when_an_attribute_varies(
        self, schema, caplog
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="py_xcore._decode"):
            _decode.read_dataset(example_bytes("data.csv"), schema=schema)
        assert "Dataflow=TN1:MILLED_RICE(1.0)" in caplog.text

    def test_read_dataset_hoists_a_constant_dataset_level_attribute(
        self, schema
    ) -> None:
        dataset = _decode.read_dataset(constant_source_csv(), schema=schema)
        assert dataset.attributes == {"SOURCE": "MAFF_Agricultural Statistics"}
        assert list(dataset.data.columns) == EXPECTED_COLUMNS
        assert dataset.data.shape == (97, 5)

    def test_read_dataset_treats_blank_dataset_level_cells_as_missing(
        self, schema
    ) -> None:
        blank = re.sub(
            rb'"MAFF_Agricultural Statistics_\d{4}"', b'""', example_bytes("data.csv")
        )
        dataset = _decode.read_dataset(blank, schema=schema)
        assert dataset.attributes == {"SOURCE": None}
        assert list(dataset.data.columns) == EXPECTED_COLUMNS

    def test_read_dataset_turns_a_header_only_body_into_an_empty_dataset(
        self, schema
    ) -> None:
        dataset = _decode.read_dataset(header_only_csv(), schema=schema)
        assert dataset.data.shape == (0, 5)
        assert list(dataset.data.columns) == EXPECTED_COLUMNS
        assert str(dataset.data["OBS_VALUE"].dtype) == "double[pyarrow]"
        assert dataset.attributes == {"SOURCE": None}
        assert dataset.short_urn == "Dataflow=TN1:MILLED_RICE(1.0)"

    def test_read_dataset_maps_the_merge_action_to_append(self, schema) -> None:
        body = example_bytes("data.csv").replace(b"(1.0),I,", b"(1.0),M,")
        assert _decode.read_dataset(body, schema=schema).action is ActionType.Append

    def test_read_dataset_rejects_sdmx_json(self, schema) -> None:
        with pytest.raises(PysdmxError):
            _decode.read_dataset(example_bytes("data-flat.json"), schema=schema)

    def test_read_dataset_rejects_a_stray_text_body(self, schema) -> None:
        with pytest.raises(PysdmxError):
            _decode.read_dataset(b"undefined", schema=schema)
