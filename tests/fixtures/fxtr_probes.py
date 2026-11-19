"""Canned responses for the probe runner's offline tests.

Built from the payloads captured verbatim in ``docs/api/examples/``, so the
predicates and the decoder are exercised on what the service really sends —
including the malformed error body and the schema-invalid empty availability
result.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

from _probe_manifest import Response, curl_display
from run_api_probes import Captured, Fetcher
from tests.fixtures.fxtr_openapi import EXAMPLES_DIR

#: Request URLs for the canned responses. Only the resource segment matters:
#: it selects the normative schema for ``schema_valid``.
DATA_URL: str = "https://xcore.test/sdmx/data/dataflow/TN1/MILLED_RICE/1.0"
AVAILABILITY_URL: str = (
    "https://xcore.test/sdmx/availability/dataflow/TN1/MILLED_RICE/1.0"
)

JSON: str = "application/json; charset=utf-8"
CSV: str = "application/vnd.sdmx.data+csv"

#: A manifest environment for URL-building tests.
ENVIRONMENT: dict[str, str] = {
    "base_url": "https://xcore.test/sdmx",
    "agency": "TN1",
    "flow": "TN1/MILLED_RICE/1.0",
    "population": "WB.DEC/DF_WDI_POPULATION/1.0",
    "sandbox": "PYXCORE_TEST",
}

#: A stand-in for the user's token. Named so that ruff's S105/S106 (which flag
#: literals bound to names containing "token") stay quiet: it is not a secret.
CREDENTIAL: str = "probe-credential-0123456789"

#: The body file every write test sends, as committed: `{sandbox}` unexpanded.
CODELIST_FILE: str = "codelist.xml"
CODELIST_BODY: str = (
    '<str:Codelist agencyID="{sandbox}" id="PROBE_CL" version="1.0.0-draft"/>\n'
)


def example_response(
    name: str,
    *,
    status: int = 200,
    content_type: str | None = JSON,
    url: str = DATA_URL,
    headers: dict[str, str] | None = None,
) -> Response:
    """Wrap one captured example as a response.

    Args:
        name: File name within ``docs/api/examples``.
        status: The status to attach.
        content_type: The ``Content-Type`` to attach, or ``None`` for none.
        url: The request URL to attach.
        headers: Further response headers (lower-case names).

    Returns:
        A fresh :class:`Response`.
    """
    all_headers = dict(headers or {})
    if content_type is not None:
        all_headers["content-type"] = content_type
    body = (EXAMPLES_DIR / name).read_bytes()
    return Response(status, all_headers, body, url=url)


def bare_response(
    status: int | None, body: bytes = b"", headers: dict[str, str] | None = None
) -> Response:
    """A response built from literal parts, for edge cases."""
    return Response(status, dict(headers or {}), body, url=DATA_URL)


def request_result(**overrides: Any) -> dict[str, Any]:
    """One request entry shaped like the runner's results file.

    Args:
        **overrides: Fields to replace in the default entry.

    Returns:
        A results-file request entry.
    """
    entry: dict[str, Any] = {
        "group": "D-99",
        "name": "deviation — something",
        "method": "GET",
        "expect": "",
        "basis": "normative",
        "rule": "it conforms",
        "observed": [],
        "standard": [],
        "observed_ok": True,
        "standard_ok": False,
        "url": DATA_URL,
        "curl": f"curl -g -i {DATA_URL}",
        "status": 200,
        "content_type": JSON,
        "headers": {},
        "size": 10,
        "sha256": "0" * 64,
        "excerpt": "{}",
        "elapsed": 0.1,
        "curl_exit": 0,
        "error": None,
        "retried": False,
    }
    entry.update(overrides)
    return entry


#: A register heading for the synthetic write probe.
WRITE_HEADINGS: dict[str, tuple[str, str]] = {"D-01": ("a write breaks", "breaking")}

STRUCTURE_URL: str = "https://xcore.test/sdmx/structure"
CODELIST_URL: str = (
    "https://xcore.test/sdmx/structure/codelist/PYXCORE_TEST/PROBE_CL/1.0.0-draft"
)


def write_manifest() -> dict[str, Any]:
    """A minimal manifest holding one write probe with setup and teardown.

    Returns:
        A fresh manifest; callers may mutate it.
    """
    headers = {"Content-Type": "application/vnd.sdmx.structure+xml;version=3.0.0"}
    return {
        "environment": dict(ENVIRONMENT),
        "gate": {"name": "gate", "path": "/structure", "contains": "{"},
        "baseline": [],
        "probes": [
            {
                "id": "D-01",
                "report": {"summary": "A write breaks."},
                "setup": [
                    {
                        "name": "create the codelist",
                        "path": "/structure",
                        "method": "POST",
                        "auth": "api_key",
                        "body": CODELIST_FILE,
                        "headers": headers,
                        "status": 201,
                    }
                ],
                "requests": [
                    {
                        "name": "deviation — replace it",
                        "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
                        "method": "PUT",
                        "auth": "api_key",
                        "body": CODELIST_FILE,
                        "headers": headers,
                        "expect": "200",
                        "observed": {"status": 200},
                        "standard": {"basis": "normative", "status": 200},
                    }
                ],
                "teardown": [
                    {
                        "name": "delete the codelist",
                        "path": "/structure/codelist/{sandbox}/PROBE_CL/1.0.0-draft",
                        "method": "DELETE",
                        "auth": "api_key",
                        "status": 200,
                    }
                ],
            }
        ],
        "controls": [],
        "observations": [],
        "invariants": [],
    }


def _method(display_argv: list[str]) -> str:
    if display_argv[3] == "-X":
        return display_argv[4]
    return "HEAD" if display_argv[3] == "--head" else "GET"


class FakeFetcher(Fetcher):
    """A fetcher that records what it would send instead of starting curl.

    Responses default to ``200`` with body ``{}``; ``statuses`` and ``bodies``
    override them per ``(method, url)``.
    """

    def __init__(
        self,
        environment: dict[str, str],
        *,
        token: str | None = None,
        publish_dir: Path | None = None,
        statuses: dict[tuple[str, str], int] | None = None,
        bodies: dict[tuple[str, str], bytes] | None = None,
    ) -> None:
        super().__init__(
            environment,
            Path("unused-evidence"),
            token=token,
            curl="curl",
            publish_dir=publish_dir or Path("unused-publish"),
        )
        self.statuses = dict(statuses or {})
        self.bodies = dict(bodies or {})
        self.sent_requests: list[tuple[list[str], list[str]]] = []
        self.header_files: list[str] = []
        self.bodies_sent: list[bytes] = []

    @property
    def methods_sent(self) -> list[str]:
        """The method of every request sent, in order."""
        return [_method(display) for display, _ in self.sent_requests]

    def curl_version(self) -> str:
        """Never start curl."""
        return "curl (fake)"

    def _execute(self, display_argv: list[str], transfer: list[str]) -> Captured:
        self.sent += 1
        self.sent_requests.append((display_argv, transfer))
        for flag, value in itertools.pairwise(transfer):
            if flag == "-H" and value.startswith("@"):
                self.header_files.append(Path(value[1:]).read_text(encoding="utf-8"))
            if flag == "--data-binary":
                self.bodies_sent.append(Path(value[1:]).read_bytes())
        key = (_method(display_argv), display_argv[-1])
        response = Response(
            self.statuses.get(key, 200),
            {},
            self.bodies.get(key, b"{}"),
            url=display_argv[-1],
        )
        return Captured(
            response,
            display_argv[-1],
            curl_display(display_argv),
            0.0,
            0,
            retried=False,
        )
