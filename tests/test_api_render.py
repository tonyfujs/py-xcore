"""Building the published Connect pages from the profiled description."""

import json
from pathlib import Path

import pytest

from _render import (
    SCRIPT_NAME,
    STYLE_NAME,
    CdnAssets,
    anchored_register,
    asset_url,
    inline_payload,
    load_cdn_assets,
    swagger_ui_block,
)
from tests.fixtures.fxtr_openapi import DEVIATIONS_PATH, deviation_entries

ASSETS = CdnAssets(
    version="5.32.15",
    script_integrity="sha384-script",
    style_integrity="sha384-style",
)


def write_cdn(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "cdn.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestAssetUrl:
    def test_url_pins_the_version(self) -> None:
        assert asset_url("5.32.15", SCRIPT_NAME) == (
            "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.32.15/swagger-ui-bundle.js"
        )

    def test_dataclass_derives_the_same_url(self) -> None:
        assert ASSETS.script_url == asset_url(ASSETS.version, SCRIPT_NAME)


class TestLoadCdnAssets:
    def test_reads_a_complete_file(self, tmp_path: Path) -> None:
        path = write_cdn(
            tmp_path,
            {
                "version": "5.32.15",
                "integrity": {SCRIPT_NAME: "sha384-a", STYLE_NAME: "sha384-b"},
            },
        )
        assert load_cdn_assets(path).script_integrity == "sha384-a"

    @pytest.mark.parametrize("missing", [SCRIPT_NAME, STYLE_NAME])
    def test_an_empty_digest_refuses_to_render(
        self, tmp_path: Path, missing: str
    ) -> None:
        integrity = {SCRIPT_NAME: "sha384-a", STYLE_NAME: "sha384-b"}
        integrity[missing] = ""
        path = write_cdn(tmp_path, {"version": "5.32.15", "integrity": integrity})
        with pytest.raises(RuntimeError, match="no integrity digest"):
            load_cdn_assets(path)

    def test_the_error_says_how_to_fix_it(self, tmp_path: Path) -> None:
        path = write_cdn(
            tmp_path,
            {"version": "5.32.15", "integrity": {SCRIPT_NAME: "", STYLE_NAME: ""}},
        )
        with pytest.raises(RuntimeError, match="make api-sri"):
            load_cdn_assets(path)

    def test_a_missing_version_is_rejected(self, tmp_path: Path) -> None:
        path = write_cdn(tmp_path, {"integrity": {}})
        with pytest.raises(RuntimeError, match="no pinned `version`"):
            load_cdn_assets(path)

    def test_a_non_object_file_is_rejected(self, tmp_path: Path) -> None:
        path = write_cdn(tmp_path, ["nope"])
        with pytest.raises(RuntimeError, match="not a JSON object"):
            load_cdn_assets(path)

    def test_truncated_json_raises_the_documented_error(self, tmp_path: Path) -> None:
        # The docstring promises RuntimeError for a malformed file; without the
        # guard a JSONDecodeError escapes and bypasses that contract.
        path = tmp_path / "cdn.json"
        path.write_text('{"version": "5.32.15", "integ', encoding="utf-8")
        with pytest.raises(RuntimeError, match="not valid JSON"):
            load_cdn_assets(path)

    def test_the_decode_error_names_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "cdn.json"
        path.write_text("not json at all", encoding="utf-8")
        with pytest.raises(RuntimeError, match=r"cdn\.json"):
            load_cdn_assets(path)

    def test_the_committed_file_pins_a_version(self) -> None:
        # The digests themselves are asserted in tests/test_api_sri.py; what
        # matters here is that the pinned version is present and parseable,
        # since every asset URL is built from it.
        committed = json.loads(
            (Path(__file__).resolve().parents[1] / "docs/api/cdn.json").read_text(
                encoding="utf-8"
            )
        )
        assert committed["version"]


class TestInlinePayload:
    def test_angle_brackets_cannot_close_the_script_element(self) -> None:
        assert "<" not in inline_payload({"a": "</script>"})

    def test_backticks_cannot_close_the_raw_block(self) -> None:
        assert "`" not in inline_payload({"a": "```"})

    def test_the_escaped_payload_is_still_valid_json(self) -> None:
        value = {"a": "</script> and ``` and $ref"}
        assert json.loads(inline_payload(value)) == value

    def test_non_ascii_survives(self) -> None:
        value = {"a": "deviation · data-loss"}
        assert json.loads(inline_payload(value)) == value


class TestSwaggerUiBlock:
    def test_block_opens_a_pandoc_raw_html_block(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False)
        assert block.startswith("```{=html}")

    def test_block_closes_the_raw_html_block(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False)
        assert block.endswith("```")

    @pytest.mark.parametrize("digest", ["sha384-script", "sha384-style"])
    def test_both_assets_carry_their_integrity_digest(self, digest: str) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False)
        assert f'integrity="{digest}"' in block

    def test_assets_are_loaded_from_the_pinned_version(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False)
        assert "swagger-ui-dist@5.32.15" in block

    def test_try_it_out_disabled_removes_every_submit_method(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False)
        assert '"supportedSubmitMethods": []' in block

    def test_try_it_out_alone_submits_reads_only(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=True)
        assert '"supportedSubmitMethods": ["get"]' in block

    def test_the_write_switch_submits_every_method(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=True, try_it_out_writes=True)
        assert (
            '"supportedSubmitMethods": ["get", "post", "put", "patch", "delete"]'
            in block
        )

    def test_the_write_switch_alone_submits_nothing(self) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=False, try_it_out_writes=True)
        assert '"supportedSubmitMethods": []' in block

    @pytest.mark.parametrize("writes", [False, True])
    def test_authorization_is_never_persisted(self, writes: bool) -> None:
        block = swagger_ui_block({}, ASSETS, try_it_out=True, try_it_out_writes=writes)
        assert '"persistAuthorization": false' in block

    def test_a_hostile_description_cannot_escape_the_script(self) -> None:
        block = swagger_ui_block(
            {"info": {"description": "</script><script>alert(1)</script>"}},
            ASSETS,
            try_it_out=False,
        )
        assert "</script><script>alert(1)" not in block


class TestAnchoredRegister:
    def test_entry_headings_gain_a_stable_anchor(self) -> None:
        source = "### D-11 — `attributes` fails open · data-loss"
        assert anchored_register(source) == f"{source} {{#d-11}}"

    def test_the_document_title_is_dropped(self) -> None:
        assert anchored_register("# Deviations\n\ntext") == "\ntext"

    def test_only_the_first_title_is_dropped(self) -> None:
        out = anchored_register("# One\n# Two")
        assert out == "# Two"

    def test_headings_inside_a_code_fence_are_left_alone(self) -> None:
        source = "```\n### D-11 — not a heading · data-loss\n```"
        assert anchored_register(source) == source

    def test_other_headings_are_untouched(self) -> None:
        assert anchored_register("## Baseline") == "## Baseline"

    def test_every_registered_entry_gets_an_anchor(self) -> None:
        # The links profile() writes are only useful if each one lands.
        rendered = anchored_register(DEVIATIONS_PATH.read_text(encoding="utf-8"))
        missing = [
            entry
            for entry in deviation_entries()
            if f"{{#{entry.lower()}}}" not in rendered
        ]
        assert not missing, f"entries with no anchor: {missing}"

    def test_the_real_register_keeps_every_entry(self) -> None:
        rendered = anchored_register(DEVIATIONS_PATH.read_text(encoding="utf-8"))
        assert rendered.count("{#d-") == len(deviation_entries())
