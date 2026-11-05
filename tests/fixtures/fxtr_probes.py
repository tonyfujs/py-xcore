"""Canned responses for the probe runner's offline tests.

Built from the payloads captured verbatim in ``docs/api/examples/``, so the
predicates and the decoder are exercised on what the service really sends —
including the malformed error body and the schema-invalid empty availability
result.
"""

from __future__ import annotations

from typing import Any

from _probe_manifest import Response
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
