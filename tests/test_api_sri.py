"""Fetching and verifying the pinned Swagger UI integrity digests.

No test here touches the network: every one drives ``_sri`` through an
``httpx.MockTransport`` client, the same idiom ``tests/fixtures/fxtr_client.py``
uses for the service. The guards being exercised — the size and marker checks,
and the promise that ``--check`` never writes — exist precisely because a CDN or
proxy error page arrives with a ``200``, so they have to hold for bodies that
look superficially fine.
"""

import json
from pathlib import Path

import httpx
import pytest

from _render import SCRIPT_NAME, STYLE_NAME
from _sri import digest, fetch, main

#: A body large enough to clear the size guard, carrying the right marker.
GOOD = {
    SCRIPT_NAME: b"x" * 600_000 + b"SwaggerUIBundle",
    STYLE_NAME: b"y" * 60_000 + b".swagger-ui",
}

API_DIR = Path(__file__).resolve().parents[1] / "docs" / "api"


def client_serving(bodies: dict[str, bytes], status: int = 200) -> httpx.Client:
    """An httpx client answering any asset URL from ``bodies`` by filename."""

    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(status, content=bodies.get(name, b""))

    return httpx.Client(transport=httpx.MockTransport(handler))


def write_cdn(tmp_path: Path, integrity: dict[str, str]) -> Path:
    path = tmp_path / "cdn.json"
    path.write_text(
        json.dumps({"version": "5.32.15", "integrity": integrity}), encoding="utf-8"
    )
    return path


class TestDigest:
    def test_digest_is_sha384_prefixed(self) -> None:
        assert digest(b"abc").startswith("sha384-")

    def test_digest_matches_the_committed_bundle_value(self) -> None:
        # A fixed vector: the digest of the empty string is a constant, so this
        # catches an algorithm or encoding change without needing the asset.
        assert digest(b"") == (
            "sha384-OLBgp1GsljhM2TJ+sbHjaiH9txEUvgdDTAzHv2P24donTt6/529l+9Ua0vFImLlb"
        )

    def test_a_single_byte_changes_the_digest(self) -> None:
        assert digest(b"abc") != digest(b"abd")


class TestFetch:
    def test_returns_the_body_on_a_good_response(self) -> None:
        with client_serving(GOOD) as client:
            assert fetch("5.32.15", SCRIPT_NAME, client=client) == GOOD[SCRIPT_NAME]

    @pytest.mark.parametrize("name", [SCRIPT_NAME, STYLE_NAME])
    def test_both_assets_can_be_fetched(self, name: str) -> None:
        with client_serving(GOOD) as client:
            assert fetch("5.32.15", name, client=client) == GOOD[name]

    def test_an_undersized_body_is_rejected(self) -> None:
        # What a proxy or CDN error page served with a 200 looks like.
        with (
            client_serving({SCRIPT_NAME: b"<html>Forbidden</html>"}) as client,
            pytest.raises(ValueError, match="expected at least"),
        ):
            fetch("5.32.15", SCRIPT_NAME, client=client)

    def test_a_body_without_its_marker_is_rejected(self) -> None:
        # Right size, wrong content — e.g. the stylesheet served at the JS URL.
        with (
            client_serving({SCRIPT_NAME: b"z" * 600_000}) as client,
            pytest.raises(ValueError, match="does not contain"),
        ):
            fetch("5.32.15", SCRIPT_NAME, client=client)

    def test_an_http_error_is_raised(self) -> None:
        with (
            client_serving(GOOD, status=404) as client,
            pytest.raises(httpx.HTTPStatusError),
        ):
            fetch("5.32.15", SCRIPT_NAME, client=client)

    def test_the_pinned_version_reaches_the_url(self) -> None:
        seen: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            return httpx.Response(200, content=GOOD[SCRIPT_NAME])

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            fetch("9.9.9", SCRIPT_NAME, client=client)
        assert "swagger-ui-dist@9.9.9" in seen[0]


class TestMainCheck:
    def test_matching_digests_succeed(self, tmp_path: Path, monkeypatch) -> None:
        integrity = {name: digest(body) for name, body in GOOD.items()}
        write_cdn(tmp_path, integrity)
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            assert main(["--check"], client=client) == 0

    def test_a_mismatch_fails(self, tmp_path: Path, monkeypatch) -> None:
        write_cdn(tmp_path, {SCRIPT_NAME: "sha384-wrong", STYLE_NAME: "nope"})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            assert main(["--check"], client=client) == 1

    def test_empty_digests_fail(self, tmp_path: Path, monkeypatch) -> None:
        # The state this PR started in: cdn.json committed with no digests.
        write_cdn(tmp_path, {SCRIPT_NAME: "", STYLE_NAME: ""})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            assert main(["--check"], client=client) == 1

    def test_check_never_writes(self, tmp_path: Path, monkeypatch) -> None:
        # --check is what CI runs; it must not mutate a tracked file, and it
        # must not "fix" a mismatch into existence.
        path = write_cdn(tmp_path, {SCRIPT_NAME: "sha384-wrong", STYLE_NAME: "nope"})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        before = path.read_bytes()
        with client_serving(GOOD) as client:
            main(["--check"], client=client)
        assert path.read_bytes() == before


class TestMainWrite:
    def test_digests_are_written(self, tmp_path: Path, monkeypatch) -> None:
        path = write_cdn(tmp_path, {SCRIPT_NAME: "", STYLE_NAME: ""})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            main([], client=client)
        written = json.loads(path.read_text(encoding="utf-8"))
        assert written["integrity"][SCRIPT_NAME] == digest(GOOD[SCRIPT_NAME])

    def test_the_pinned_version_is_preserved(self, tmp_path: Path, monkeypatch) -> None:
        path = write_cdn(tmp_path, {SCRIPT_NAME: "", STYLE_NAME: ""})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            main([], client=client)
        assert json.loads(path.read_text(encoding="utf-8"))["version"] == "5.32.15"

    def test_a_write_then_check_round_trips(self, tmp_path: Path, monkeypatch) -> None:
        write_cdn(tmp_path, {SCRIPT_NAME: "", STYLE_NAME: ""})
        monkeypatch.setattr("_sri.__file__", str(tmp_path / "_sri.py"))
        with client_serving(GOOD) as client:
            main([], client=client)
            assert main(["--check"], client=client) == 0


class TestCommittedDigests:
    def test_the_committed_file_has_both_digests(self) -> None:
        # Guards the regression this PR's review caught: cdn.json shipped with
        # empty values, which fails the build rather than the page.
        integrity = json.loads((API_DIR / "cdn.json").read_text(encoding="utf-8"))[
            "integrity"
        ]
        missing = sorted(name for name, value in integrity.items() if not value)
        assert not missing, f"no integrity digest committed for: {missing}"

    @pytest.mark.parametrize("name", [SCRIPT_NAME, STYLE_NAME])
    def test_committed_digests_are_well_formed(self, name: str) -> None:
        integrity = json.loads((API_DIR / "cdn.json").read_text(encoding="utf-8"))[
            "integrity"
        ]
        assert integrity[name].startswith("sha384-")
