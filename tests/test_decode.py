"""Tests for py_xcore._decode."""

import json
import logging
import re
from io import BytesIO

import pandas as pd
import pytest
from pysdmx.errors import Invalid, PysdmxError
from pysdmx.io import read_sdmx
from pysdmx.model.dataset import ActionType

from py_xcore import _decode
from tests.fixtures.fxtr_client import (
    availability_constraint,
    availability_message,
    descendants_message,
    example_bytes,
    header_only_csv,
)
from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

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


#: An SDMX-CSV body whose second row has more fields than its header (P-22).
RAGGED_CSV = (
    b"STRUCTURE,STRUCTURE_ID,ACTION,REF_AREA,TIME_PERIOD,OBS_VALUE\n"
    b"dataflow,TN1:MILLED_RICE(1.0),I,KH,2017,5.5\n"
    b"dataflow,TN1:MILLED_RICE(1.0),I,KH,2018,5.5,a,b\n"
)


class TestReadDataset:
    def test_read_dataset_raises_a_pysdmx_error_for_a_ragged_body(self, schema) -> None:
        with pytest.raises(Invalid, match=r"Cannot parse the SDMX-CSV body: .*line 3"):
            _decode.read_dataset(RAGGED_CSV, schema=schema)

    def test_p22_pysdmx_lets_the_pandas_error_out(self) -> None:
        """A canary: when this fails, pysdmx converts the error itself (P-22)."""
        with pytest.raises(pd.errors.ParserError, match="Expected 6 fields"):
            read_sdmx(BytesIO(RAGGED_CSV))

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


DATAFLOW_URN = "urn:sdmx:org.sdmx.infomodel.datastructure.Dataflow=TN1:MILLED_RICE(1.0)"


def region(**overrides: object) -> dict[str, object]:
    """One cube region listing ``FREQ=A``; ``overrides`` replace its keys."""
    cube_region: dict[str, object] = {
        "keyValues": [{"id": "FREQ", "values": ["A"]}],
    }
    cube_region.update(overrides)
    return cube_region


def values_of(constraint, component: str) -> list[str]:
    """The values an availability constraint lists for ``component``."""
    key_values = {kv.id: kv for kv in constraint.cube_region.key_values}
    return [value.value for value in key_values[component].values]


class TestReadAvailability:
    def test_read_availability_reads_the_captured_exact_result(self) -> None:
        result = _decode.read_availability(
            example_bytes("availability-exact.json"), validate=False
        )
        assert result.obs_count == 97
        assert result.reference == DATAFLOW_URN
        assert [kv.id for kv in result.cube_region.key_values] == [
            "TIME_PERIOD",
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
        ]
        assert len(values_of(result, "REF_AREA")) == 26
        assert values_of(result, "FREQ") == ["A"]

    def test_read_availability_reads_the_time_range(self) -> None:
        result = _decode.read_availability(
            example_bytes("availability-exact.json"), validate=False
        )
        time_range = result.cube_region.key_values[0].time_range
        assert time_range is not None
        start, end = time_range.start_period, time_range.end_period
        assert start is not None
        assert end is not None
        assert (start.period, end.period) == (
            "2014-01-01T00:00:00.000",
            "2017-12-31T23:59:59.999",
        )

    def test_read_availability_reads_the_metadata_alias(self) -> None:
        alias = _decode.read_availability(
            example_bytes("metadata-alias.json"), validate=False
        )
        exact = _decode.read_availability(
            example_bytes("availability-exact.json"), validate=False
        )
        assert alias == exact

    def test_read_availability_validates_when_asked(self) -> None:
        result = _decode.read_availability(
            example_bytes("availability-exact.json"), validate=True
        )
        assert result.obs_count == 97

    def test_read_availability_accepts_object_values(self) -> None:
        body = availability_message(
            availability_constraint(
                cubeRegions=[
                    region(keyValues=[{"id": "FREQ", "values": [{"value": "A"}]}])
                ]
            )
        )
        result = _decode.read_availability(body, validate=False)
        assert values_of(result, "FREQ") == ["A"]

    def test_read_availability_without_obs_count(self) -> None:
        body = availability_message(availability_constraint(annotations=[]))
        assert _decode.read_availability(body, validate=False).obs_count is None

    def test_read_availability_reads_an_excluded_region(self) -> None:
        body = availability_message(
            availability_constraint(cubeRegions=[region(include=False)])
        )
        result = _decode.read_availability(body, validate=False)
        assert result.cube_region.is_included is False

    @pytest.mark.parametrize("body", [b"", b"  \n"])
    def test_read_availability_rejects_an_empty_body(self, body) -> None:
        with pytest.raises(Invalid, match="Empty availability response"):
            _decode.read_availability(body, validate=False)

    def test_read_availability_rejects_non_json(self) -> None:
        with pytest.raises(Invalid, match="could not be read"):
            _decode.read_availability(b"STRUCTURE,STRUCTURE_ID\n", validate=False)

    def test_read_availability_rejects_undecodable_bytes(self) -> None:
        with pytest.raises(Invalid, match="not UTF-8"):
            _decode.read_availability(b"\xff\xfe{}", validate=False)

    def test_read_availability_rejects_a_message_without_constraints(self) -> None:
        body = example_bytes("structure-dataflow.json")
        with pytest.raises(Invalid, match="exactly one availability constraint"):
            _decode.read_availability(body, validate=False)

    def test_read_availability_rejects_a_constraint_that_is_not_actual(self) -> None:
        body = availability_message(availability_constraint(role=None))
        with pytest.raises(Invalid, match="exactly one availability constraint"):
            _decode.read_availability(body, validate=False)

    def test_read_availability_rejects_several_constraints(self) -> None:
        body = availability_message(
            availability_constraint(), availability_constraint(id="D")
        )
        with pytest.raises(Invalid, match="exactly one availability constraint"):
            _decode.read_availability(body, validate=False)

    def test_read_availability_rejects_several_cube_regions(self) -> None:
        body = availability_message(
            availability_constraint(cubeRegions=[region(), region()])
        )
        with pytest.raises(Invalid, match="exactly one cube region"):
            _decode.read_availability(body, validate=False)

    def test_read_sdmx_does_not_recognise_the_captured_message(self) -> None:
        """Pins P-03 on the payload ``read_availability`` exists for.

        When this test starts failing, ``read_sdmx`` recognises xcore's
        availability message: have ``read_availability`` call it, and retire
        the P-03 row for it.
        """
        with pytest.raises(PysdmxError, match="not supported"):
            read_sdmx(EXAMPLES_DIR / "availability-exact.json", validate=False)


class TestRepairAvailability:
    def test_repair_availability_empties_the_region_of_an_empty_result(self) -> None:
        repaired = json.loads(
            _decode.repair_availability(example_bytes("availability-empty.json"))
        )
        regions = repaired["data"]["dataConstraints"][0]["cubeRegions"]
        assert [cube_region["keyValues"] for cube_region in regions] == [[]]

    def test_repair_availability_makes_the_empty_result_readable(self) -> None:
        repaired = _decode.repair_availability(example_bytes("availability-empty.json"))
        result = _decode.read_availability(repaired, validate=False)
        assert (result.obs_count, result.cube_region.key_values) == (0, ())

    def test_repair_availability_returns_a_populated_result_untouched(self) -> None:
        body = example_bytes("availability-exact.json")
        assert _decode.repair_availability(body) == body

    @pytest.mark.parametrize(
        "annotations",
        [
            None,
            [],
            ["obs_count"],
            [{"id": "series_count", "title": "0", "type": "sdmx_metrics"}],
            [{"id": "obs_count", "title": "0", "type": "NOTE"}],
            [{"id": "obs_count", "title": "none", "type": "sdmx_metrics"}],
            [{"id": "obs_count", "title": "3", "type": "sdmx_metrics"}],
        ],
    )
    def test_repair_availability_keeps_values_unless_the_count_is_zero(
        self, annotations
    ) -> None:
        body = availability_message(availability_constraint(annotations=annotations))
        assert _decode.repair_availability(body) == body

    def test_repair_availability_empties_the_region_of_any_zero_count(self) -> None:
        zero = [{"id": "obs_count", "title": "0", "type": "sdmx_metrics"}]
        body = availability_message(availability_constraint(annotations=zero))
        repaired = json.loads(_decode.repair_availability(body))
        regions = repaired["data"]["dataConstraints"][0]["cubeRegions"]
        assert regions[0]["keyValues"] == []

    @pytest.mark.parametrize("flag", [True, False])
    def test_repair_availability_reads_is_included_when_include_is_absent(
        self, flag
    ) -> None:
        body = availability_message(
            availability_constraint(cubeRegions=[region(isIncluded=flag)])
        )
        result = _decode.read_availability(
            _decode.repair_availability(body), validate=False
        )
        assert result.cube_region.is_included is flag

    def test_repair_availability_prefers_include_over_is_included(self) -> None:
        body = availability_message(
            availability_constraint(
                cubeRegions=[region(include=True, isIncluded=False)]
            )
        )
        result = _decode.read_availability(
            _decode.repair_availability(body), validate=False
        )
        assert result.cube_region.is_included is True

    @pytest.mark.parametrize(
        "body",
        [
            b"",
            b"not json",
            b"\xff\xfe{}",
            b"[]",
            b'{"data": []}',
            b'{"data": {"dataConstraints": 3}}',
            b'{"data": {"dataConstraints": [3]}}',
            b'{"data": {"dataConstraints": [{"cubeRegions": 3}]}}',
            b'{"data": {"dataConstraints": [{"cubeRegions": [3]}]}}',
        ],
    )
    def test_repair_availability_leaves_an_unexpected_body_to_the_reader(
        self, body
    ) -> None:
        assert _decode.repair_availability(body) == body
