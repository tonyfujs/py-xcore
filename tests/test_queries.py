"""Tests for py_xcore._queries."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pysdmx.api.qb import ApiVersion

from py_xcore import _queries
from py_xcore.errors import QueryError, UnknownCodeError

FLOW: dict[str, Any] = {
    "agency": "TN1",
    "resource_id": "MILLED_RICE",
    "version": "1.0",
}


def data_url(schema, api_version=ApiVersion.V2_2_2, **kwargs) -> str:
    defaults: dict[str, Any] = {
        "key": None,
        "filters": None,
        "start_period": None,
        "end_period": None,
        "updated_after": None,
        "as_of": None,
        "first_n_observations": None,
        "last_n_observations": None,
        "attributes": "dsd",
        "measures": "all",
        "limit": None,
        "offset": None,
    }
    defaults.update(kwargs)
    return _queries.render(_queries.data_query(schema, **FLOW, **defaults), api_version)


class TestCheckConcrete:
    @pytest.mark.parametrize(
        ("agency", "resource_id"), [("*", "X"), ("TN1", "*"), ("A,B", "X"), ("", "X")]
    )
    def test_check_concrete_rejects_wildcards_and_unions(
        self, agency, resource_id
    ) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            _queries.check_concrete(agency, resource_id)

    def test_check_concrete_accepts_plain_ids(self) -> None:
        _queries.check_concrete("TN1", "MILLED_RICE")


class TestCheckPaging:
    @pytest.mark.parametrize(
        ("limit", "offset", "message"),
        [(0, None, "limit must be >= 1"), (5, -1, "offset must be >= 0")],
    )
    def test_check_paging_rejects_degenerate_values(
        self, limit, offset, message
    ) -> None:
        with pytest.raises(ValueError, match=message):
            _queries.check_paging(limit, offset)


class TestCheckObservationCounts:
    def test_check_observation_counts_rejects_zero(self) -> None:
        with pytest.raises(ValueError, match="first_n_observations must be >= 1"):
            _queries.check_observation_counts(0, None)


class TestCheckUpdatedAfter:
    def test_check_updated_after_rejects_naive_datetimes(self) -> None:
        with pytest.raises(ValueError, match="timezone-aware"):
            _queries.check_updated_after(datetime(2020, 1, 1))


class TestCheckAsOf:
    def test_check_as_of_rejects_naive_datetimes(self) -> None:
        with pytest.raises(ValueError, match="as_of must be timezone-aware"):
            _queries.check_as_of(datetime(2020, 1, 1))

    def test_check_as_of_accepts_an_aware_datetime_and_none(self) -> None:
        _queries.check_as_of(datetime(2020, 1, 1, tzinfo=UTC))
        _queries.check_as_of(None)


class TestNonTimeDimensions:
    def test_non_time_dimensions_excludes_time_period(self, schema) -> None:
        assert _queries.non_time_dimensions(schema) == [
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
        ]


class TestCheckKey:
    def test_check_key_rejects_too_many_parts(self, schema) -> None:
        with pytest.raises(
            ValueError, match="4 parts but the dataflow has 3 non-time dimensions"
        ):
            _queries.check_key("ASIKHM005.TONES.A.2014", schema)

    def test_check_key_accepts_partial_keys(self, schema) -> None:
        _queries.check_key("ASIKHM005.TONES", schema)
        _queries.check_key(None, schema)

    @pytest.mark.parametrize("key", ["", ".", ".."])
    def test_check_key_rejects_an_all_wildcard_key(self, key, schema) -> None:
        with pytest.raises(ValueError, match="selects nothing but wildcards"):
            _queries.check_key(key, schema)

    def test_check_key_rejects_a_path_separator(self, schema) -> None:
        with pytest.raises(ValueError, match="cannot appear in a URL path segment"):
            _queries.check_key("ASIKHM005/TONES", schema)

    def test_check_key_accepts_a_trailing_wildcard_part(self, schema) -> None:
        _queries.check_key("ASIKHM005.", schema)

    def test_check_key_accepts_a_union_of_whole_keys(self, schema) -> None:
        _queries.check_key("ASIKHM005.TONES.A,ASIKHM016.TONES.A", schema)

    def test_check_key_accepts_a_union_of_partial_keys(self, schema) -> None:
        _queries.check_key("ASIKHM005,ASIKHM016.TONES", schema)

    def test_check_key_rejects_a_union_member_with_too_many_parts(self, schema) -> None:
        with pytest.raises(
            ValueError,
            match=r"'ASIKHM016\.TONES\.A\.2014' in key .* has 4 parts .* whole keys",
        ):
            _queries.check_key("ASIKHM005,ASIKHM016.TONES.A.2014", schema)

    @pytest.mark.parametrize("key", [",", "ASIKHM005,", ",ASIKHM005", "ASIKHM005,.."])
    def test_check_key_rejects_a_union_member_that_is_all_wildcards(
        self, key, schema
    ) -> None:
        with pytest.raises(ValueError, match="selects nothing but wildcards"):
            _queries.check_key(key, schema)

    def test_check_key_rejects_a_path_separator_in_a_union(self, schema) -> None:
        with pytest.raises(ValueError, match="cannot appear in a URL path segment"):
            _queries.check_key("ASIKHM005,ASIKHM016/TONES", schema)


class TestCheckFilters:
    def test_check_filters_rejects_unknown_components(self, schema) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            _queries.check_filters({"NOSUCHDIM": "X"}, schema)

    def test_check_filters_rejects_empty_value_lists(self, schema) -> None:
        with pytest.raises(ValueError, match="at least one value"):
            _queries.check_filters({"REF_AREA": []}, schema)

    def test_check_filters_accepts_measures_and_attributes(self, schema) -> None:
        _queries.check_filters({"OBS_VALUE": "1", "SOURCE": ["a", "b"]}, schema)

    def test_check_filters_rejects_an_empty_string_value(self, schema) -> None:
        with pytest.raises(ValueError, match="at least one value"):
            _queries.check_filters({"REF_AREA": ""}, schema)

    def test_check_filters_rejects_an_empty_value_inside_a_list(self, schema) -> None:
        with pytest.raises(ValueError, match="at least one value"):
            _queries.check_filters({"REF_AREA": ["ASIKHM001", ""]}, schema)

    @pytest.mark.parametrize("value", ["A&limit=1", ["ASIKHM001", "B&x=1"]])
    def test_check_filters_rejects_a_value_that_would_inject_a_parameter(
        self, value, schema
    ) -> None:
        with pytest.raises(ValueError, match="would change the request"):
            _queries.check_filters({"REF_AREA": value}, schema)

    def test_check_filters_accepts_a_value_containing_a_hash(self, schema) -> None:
        _queries.check_filters({"REF_AREA": "A#1"}, schema)


class TestCodesByComponent:
    def test_codes_by_component_lists_the_codes_of_a_coded_dimension(
        self, schema
    ) -> None:
        assert _queries.codes_by_component(schema)["FREQ"] == frozenset({"A"})

    def test_codes_by_component_leaves_out_uncoded_components(self, schema) -> None:
        assert set(_queries.codes_by_component(schema)) == {
            "REF_AREA",
            "UNIT_MEASURE",
            "FREQ",
        }


class TestCheckCodes:
    def test_check_codes_accepts_a_key_of_known_codes(self, schema) -> None:
        _queries.check_codes("ASIKHM005.TONES.A", None, schema)

    def test_check_codes_accepts_nothing_to_check(self, schema) -> None:
        _queries.check_codes(None, None, schema)

    @pytest.mark.parametrize("key", ["ASIKHM005..A", "ASIKHM005.*.A", "ASIKHM005"])
    def test_check_codes_treats_an_empty_or_star_part_as_a_wildcard(
        self, schema, key
    ) -> None:
        _queries.check_codes(key, None, schema)

    def test_check_codes_rejects_an_unknown_code_in_a_key(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match=r"REF_AREA: 'XXX' is not a code"):
            _queries.check_codes("XXX.TONES.A", None, schema)

    def test_check_codes_names_the_dimension_by_position(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="FREQ: 'M'") as info:
            _queries.check_codes("ASIKHM005.TONES.M", None, schema)
        assert info.value.component == "FREQ"

    def test_check_codes_checks_every_key_of_a_union(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA: 'XXX'") as info:
            _queries.check_codes("ASIKHM005.TONES.A,XXX.TONES.A", None, schema)
        assert info.value.codes == ("XXX",)

    def test_check_codes_reports_every_unknown_code_of_the_component(
        self, schema
    ) -> None:
        with pytest.raises(UnknownCodeError, match="are not codes") as info:
            _queries.check_codes("XXX.TONES.A,YYY.TONES.A,XXX..", None, schema)
        assert info.value.codes == ("XXX", "YYY")

    def test_check_codes_suggests_a_near_code(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match=r"did you mean .*'ASIKHM005'"):
            _queries.check_codes("ASIKHM05", None, schema)

    def test_check_codes_makes_no_suggestion_when_nothing_is_near(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA") as info:
            _queries.check_codes("XXX", None, schema)
        assert "did you mean" not in str(info.value)

    def test_check_codes_says_how_many_codes_the_component_has(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="It has 26 codes"):
            _queries.check_codes("XXX", None, schema)

    def test_check_codes_rejects_an_unknown_code_in_a_filter(self, schema) -> None:
        with pytest.raises(
            UnknownCodeError, match=r"REF_AREA: 'KENN' .* \(filters\['REF_AREA'\]\)"
        ):
            _queries.check_codes(None, {"REF_AREA": "KENN"}, schema)

    def test_check_codes_rejects_an_unknown_code_in_a_filter_list(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA") as info:
            _queries.check_codes(None, {"REF_AREA": ["ASIKHM001", "NOPE"]}, schema)
        assert info.value.codes == ("NOPE",)

    @pytest.mark.parametrize("value", ["ne:ASIKHM001", "sw:ASI", "co:KHM", "eq:XXX"])
    def test_check_codes_leaves_a_value_with_an_operator_alone(
        self, schema, value
    ) -> None:
        _queries.check_codes(None, {"REF_AREA": value}, schema)

    def test_check_codes_accepts_codes_joined_by_a_comma(self, schema) -> None:
        _queries.check_codes(None, {"REF_AREA": "ASIKHM001,ASIKHM002"}, schema)

    def test_check_codes_checks_each_code_joined_by_a_comma(self, schema) -> None:
        with pytest.raises(UnknownCodeError, match="REF_AREA: 'NOPE'") as info:
            _queries.check_codes(None, {"REF_AREA": "ASIKHM001,NOPE"}, schema)
        assert info.value.codes == ("NOPE",)

    def test_check_codes_leaves_an_operator_among_joined_values_alone(
        self, schema
    ) -> None:
        _queries.check_codes(None, {"REF_AREA": "ASIKHM001,sw:ASI"}, schema)

    def test_check_codes_leaves_an_uncoded_component_alone(self, schema) -> None:
        _queries.check_codes(None, {"SOURCE": "anything"}, schema)


class TestCheckComponentId:
    def test_check_component_id_accepts_a_component_of_the_dataflow(
        self, schema
    ) -> None:
        _queries.check_component_id("REF_AREA", schema)

    def test_check_component_id_accepts_none(self, schema) -> None:
        _queries.check_component_id(None, schema)

    def test_check_component_id_rejects_an_unknown_component(self, schema) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            _queries.check_component_id("NOSUCH", schema)


class TestBuildComponents:
    def test_build_components_returns_none_without_filters(self) -> None:
        assert _queries.build_components(None, None, None) is None

    def test_build_components_rejects_a_start_period_that_would_inject(self) -> None:
        with pytest.raises(ValueError, match="would change the request"):
            _queries.build_components(None, "2015&limit=1", None)

    def test_build_components_rejects_an_end_period_that_would_inject(self) -> None:
        with pytest.raises(ValueError, match="would change the request"):
            _queries.build_components(None, None, "2015&limit=1")


class TestCheckUrlSafe:
    def test_check_url_safe_accepts_an_ordinary_value(self) -> None:
        _queries.check_url_safe("ASIKHM001", "filters['REF_AREA']")

    def test_check_url_safe_names_the_offending_value(self) -> None:
        with pytest.raises(ValueError, match="filters\\['REF_AREA'\\]"):
            _queries.check_url_safe("A&b=1", "filters['REF_AREA']")


class TestCheckPathSafe:
    def test_check_path_safe_accepts_an_ordinary_value(self) -> None:
        _queries.check_path_safe("TN1", "agency")

    def test_check_path_safe_accepts_none(self) -> None:
        _queries.check_path_safe(None, "version")

    @pytest.mark.parametrize("value", ["TN1#x", "TN1/x", "TN1?x"])
    def test_check_path_safe_rejects_a_path_breaking_value(self, value) -> None:
        with pytest.raises(ValueError, match="cannot appear in a URL path segment"):
            _queries.check_path_safe(value, "agency")


class TestStructureQuery:
    @pytest.mark.parametrize(
        ("args", "kwargs", "expected"),
        [
            (("dataflow", "*", "*", None), {}, "/structure/dataflow"),
            (("dataflow", "TN1", "*", None), {}, "/structure/dataflow/TN1"),
            (
                ("codelist", "TN1", "CL_PROVINCES", None),
                {},
                "/structure/codelist/TN1/CL_PROVINCES",
            ),
            (
                ("dataflow", "TN1", "MILLED_RICE", "1.0"),
                {"references": "descendants"},
                "/structure/dataflow/TN1/MILLED_RICE/1.0?references=descendants",
            ),
            (
                ("dataflow", "*", "*", None),
                {"detail": "allstubs"},
                "/structure/dataflow?detail=allstubs",
            ),
            (
                ("dataflow", "TN1", "MILLED_RICE", "1.0"),
                {"references": "codelist"},
                "/structure/dataflow/TN1/MILLED_RICE/1.0?references=codelist",
            ),
        ],
    )
    def test_structure_query_renders(self, args, kwargs, expected) -> None:
        options = {"references": "none", "detail": "full", **kwargs}
        query = _queries.structure_query(*args, **options)
        assert _queries.render(query, ApiVersion.V2_0_0) == expected

    def test_structure_query_rejects_unknown_artefact_type(self) -> None:
        with pytest.raises(ValueError, match="unknown artefact type"):
            _queries.structure_query(
                "nosuchtype", "*", "*", None, references="none", detail="full"
            )

    def test_structure_query_rejects_unknown_references(self) -> None:
        with pytest.raises(ValueError, match="unknown references value"):
            _queries.structure_query(
                "dataflow", "*", "*", None, references="everything", detail="full"
            )

    @pytest.mark.parametrize(
        ("agency", "resource_id", "version"),
        [("TN1#x", "M", "1.0"), ("TN1", "M#x", "1.0"), ("TN1", "M", "1.0#x")],
    )
    def test_structure_query_rejects_path_breaking_values(
        self, agency, resource_id, version
    ) -> None:
        with pytest.raises(ValueError, match="cannot appear in a URL path segment"):
            _queries.structure_query(
                "dataflow",
                agency,
                resource_id,
                version,
                references="none",
                detail="full",
            )


class TestStructurePath:
    def test_structure_path_names_one_artefact(self) -> None:
        assert (
            _queries.structure_path("codelist", "PYXCORE_TEST", "CL_X", "1.0.0-draft")
            == "/structure/codelist/PYXCORE_TEST/CL_X/1.0.0-draft"
        )

    def test_structure_path_accepts_a_nested_agency(self) -> None:
        assert (
            _queries.structure_path("dataflow", "WB.DEC", "DF_WDI", "1.0")
            == "/structure/dataflow/WB.DEC/DF_WDI/1.0"
        )

    @pytest.mark.parametrize("artefact_type", ["nosuchtype", "*"])
    def test_structure_path_rejects_an_artefact_type_that_is_not_one_resource(
        self, artefact_type: str
    ) -> None:
        with pytest.raises(ValueError, match="artefact type"):
            _queries.structure_path(artefact_type, "A", "CL_X", "1.0")

    @pytest.mark.parametrize(
        ("agency", "resource_id", "version"),
        [
            ("*", "CL_X", "1.0"),
            ("A", "CL_*", "1.0"),
            ("A", "CL_X", "~"),
            ("A", "CL_X", "1.0+"),
            ("A,B", "CL_X", "1.0"),
            ("A", "CL/X", "1.0"),
            ("A", "", "1.0"),
            ("A", "CL_X", ""),
            ("A", "CL X", "1.0"),
        ],
    )
    def test_structure_path_rejects_anything_but_one_concrete_artefact(
        self, agency: str, resource_id: str, version: str
    ) -> None:
        with pytest.raises(ValueError, match="must name one artefact"):
            _queries.structure_path("codelist", agency, resource_id, version)


class TestDataQuery:
    def test_data_query_minimal(self, schema) -> None:
        assert (
            data_url(schema)
            == "/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions"
        )

    def test_data_query_with_key_and_paging(self, schema) -> None:
        assert data_url(schema, key="ASIKHM005.TONES.A", limit=10, offset=3) == (
            "/data/dataflow/TN1/MILLED_RICE/1.0/ASIKHM005.TONES.A"
            "?dimensionAtObservation=AllDimensions&offset=3&limit=10"
        )

    def test_data_query_with_filters_time_window_and_updated_after(
        self, schema
    ) -> None:
        url = data_url(
            schema,
            filters={"REF_AREA": ["ASIKHM001", "ASIKHM002"], "FREQ": "A"},
            start_period="2015",
            end_period="2016",
            updated_after=datetime(2020, 1, 1, tzinfo=UTC),
        )
        assert url == (
            "/data/dataflow/TN1/MILLED_RICE/1.0?c[REF_AREA]=ASIKHM001,ASIKHM002&c[FREQ]=A"
            "&c[TIME_PERIOD]=ge:2015+le:2016&updatedAfter=2020-01-01T00:00:00+00:00"
            "&dimensionAtObservation=AllDimensions"
        )

    def test_data_query_with_observation_counts_and_attributes(self, schema) -> None:
        url = data_url(
            schema, first_n_observations=1, last_n_observations=2, attributes="all"
        )
        assert url == (
            "/data/dataflow/TN1/MILLED_RICE/1.0?firstNObservations=1&lastNObservations=2"
            "&dimensionAtObservation=AllDimensions&attributes=all"
        )

    def test_data_query_with_as_of(self, schema) -> None:
        url = data_url(schema, as_of=datetime(2026, 11, 1, tzinfo=UTC))
        assert url == (
            "/data/dataflow/TN1/MILLED_RICE/1.0?dimensionAtObservation=AllDimensions"
            "&asOf=2026-11-01T00:00:00+00:00"
        )

    def test_data_query_as_of_needs_api_version_2_2(self, schema) -> None:
        with pytest.raises(QueryError, match="as_of is not supported"):
            data_url(schema, ApiVersion.V2_0_0, as_of=datetime(2026, 11, 1, tzinfo=UTC))

    def test_data_query_rejects_a_naive_as_of(self, schema) -> None:
        with pytest.raises(ValueError, match="as_of must be timezone-aware"):
            data_url(schema, as_of=datetime(2026, 11, 1))

    def test_data_query_offset_needs_api_version_2_2(self, schema) -> None:
        with pytest.raises(QueryError, match="offset is not supported"):
            data_url(schema, ApiVersion.V2_0_0, limit=5, offset=5)

    def test_data_query_runs_the_generic_checks(self, schema) -> None:
        with pytest.raises(ValueError, match="unknown component id"):
            data_url(schema, filters={"NOPE": "X"})

    def test_data_query_rejects_an_attributes_value_that_would_inject(
        self, schema
    ) -> None:
        with pytest.raises(ValueError, match="would change the request"):
            data_url(schema, attributes="dsd&limit=1")


class TestAvailabilityQuery:
    def test_availability_query_renders(self, schema) -> None:
        query = _queries.availability_query(
            schema,
            **FLOW,
            key=None,
            filters={"FREQ": "A"},
            start_period=None,
            end_period=None,
            updated_after=None,
            component_id=None,
            mode="available",
        )
        assert _queries.render(query, ApiVersion.V2_0_0) == (
            "/availability/dataflow/TN1/MILLED_RICE/1.0?c[FREQ]=A&mode=available"
        )

    def test_availability_query_with_key_and_component(self, schema) -> None:
        query = _queries.availability_query(
            schema,
            **FLOW,
            key="ASIKHM001.TONES.A",
            filters=None,
            start_period=None,
            end_period=None,
            updated_after=None,
            component_id="REF_AREA",
            mode="exact",
        )
        assert _queries.render(query, ApiVersion.V2_0_0) == (
            "/availability/dataflow/TN1/MILLED_RICE/1.0/ASIKHM001.TONES.A/REF_AREA"
        )
