"""Tests for the example module — DELETE ME.

Illustrates the conventions in .claude/rules/testing-conventions.md: one logical
assertion per test, ``test_<function>_<scenario>`` names, class-per-function
grouping, and ``pytest.raises(..., match=...)`` for expected errors.
"""

import pytest

from py_xcore.example import (
    DEFAULT_GREETING,
    greet,
    parse_names,
    summarise_lengths,
)


class TestGreet:
    def test_greet_uses_default_greeting(self) -> None:
        assert greet("world") == f"{DEFAULT_GREETING}, world!"

    def test_greet_accepts_custom_greeting(self) -> None:
        assert greet("world", greeting="Hei") == "Hei, world!"

    def test_greet_strips_surrounding_whitespace(self) -> None:
        assert greet("  world  ") == f"{DEFAULT_GREETING}, world!"

    @pytest.mark.parametrize("name", ["", "   ", "\t\n"])
    def test_greet_rejects_blank_name(self, name: str) -> None:
        with pytest.raises(ValueError, match="name must not be empty"):
            greet(name)


class TestSummariseLengths:
    def test_summarise_lengths_maps_each_item(self, sample_words: list[str]) -> None:
        assert summarise_lengths(sample_words) == {"alpha": 5, "be": 2, "gamma": 5}

    def test_summarise_lengths_empty_input(self) -> None:
        assert summarise_lengths([]) == {}

    def test_summarise_lengths_collapses_duplicates(self) -> None:
        assert summarise_lengths(["a", "a"]) == {"a": 1}

    def test_summarise_lengths_consumes_a_generator(self) -> None:
        assert summarise_lengths(w for w in ["ab"]) == {"ab": 2}


class TestParseNames:
    # No `# type: ignore` needed anywhere here: parse_names takes `object`, so
    # passing a str or an int to provoke the TypeError is type-correct — that
    # is the point of annotating a boundary honestly.
    def test_parse_names_returns_the_validated_names(self) -> None:
        assert parse_names(["ada", "grace"]) == ["ada", "grace"]

    def test_parse_names_returns_a_new_list(self) -> None:
        payload = ["ada"]
        assert parse_names(payload) is not payload

    def test_parse_names_rejects_a_non_list_payload(self) -> None:
        with pytest.raises(TypeError, match="expected a list of names, got str"):
            parse_names("ada")

    def test_parse_names_rejects_a_non_string_element(self) -> None:
        with pytest.raises(TypeError, match=r"names\[1\] must be a str, got int"):
            parse_names(["ada", 1])

    def test_parse_names_rejects_an_empty_list(self) -> None:
        with pytest.raises(ValueError, match="names must not be empty"):
            parse_names([])
