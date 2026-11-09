"""Live contract tests for the write surface of the as-built xcore description.

Every test here sends writes to QA, so all of them are marked ``integration``
and ``writes``. Only ``make contract-write`` runs them, and they skip unless
``XCORE_TOKEN`` is set; ``make contract`` never selects them. Every write first
passes the sandbox guard (``scripts/_sandbox.py``), the one the probe runner
uses, so a test here can only touch the sandbox agency.

Every body is the deliberately unstorable id-less codelist the probes send, so
nothing can be stored whatever the service does with a request. The tests
assert what ``docs/api/openapi.yaml`` documents today, which is mostly failure
(D-62, D-63, D-64): when one starts failing, the service changed.
"""

from __future__ import annotations

import os

import httpx
import pytest

from _probe_manifest import expand, load_manifest
from _sandbox import check_write
from tests.fixtures.fxtr_openapi import PUBLISH_DIR, QA_BASE_URL

#: Where the token comes from, as for the probe runner.
CREDENTIAL_ENV: str = "XCORE_TOKEN"

#: The agency every write targets: probes.yaml's, so the runner and these tests
#: cannot disagree.
SANDBOX: str = str(load_manifest()["environment"]["sandbox"])

#: A codelist that never exists, for requests that must not change anything.
ABSENT: str = f"/structure/codelist/{SANDBOX}/PROBE_AUTH_ABSENT/1.0.0-draft"

#: The id-less codelist the probes send, expanded for the sandbox: a codelist
#: without an id cannot be stored, whatever the service does with it.
UNSTORABLE_BODY: bytes = expand(
    (PUBLISH_DIR / "invalid-codelist-without-id-sdmx-json-2.0.0.json").read_text(
        encoding="utf-8"
    ),
    {"sandbox": SANDBOX},
).encode()

#: The media type the probes send that body as.
SUBMIT_HEADERS: dict[str, str] = {
    "Content-Type": "application/vnd.sdmx.structure+json; version=2.0.0"
}

TIMEOUT = httpx.Timeout(60.0)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.writes,
    pytest.mark.skipif(
        not os.environ.get(CREDENTIAL_ENV), reason=f"needs {CREDENTIAL_ENV}"
    ),
]


def _credential() -> dict[str, str]:
    return {"Authorization": f"Bearer {os.environ[CREDENTIAL_ENV]}"}


def _write(
    method: str,
    path: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """Send one write to QA, once the sandbox guard allows it.

    Args:
        method: The HTTP method.
        path: The path relative to the server URL.
        body: The request body, if any.
        headers: Extra headers, e.g. from :func:`_credential`.

    Returns:
        The response.

    Raises:
        ValueError: If ``path`` does not start with exactly one ``/``:
            ``//host`` would name another host, not a path on the service.
        SandboxViolationError: If the write could touch anything outside the
            sandbox agency.
    """
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"path must start with exactly one '/': {path!r}")
    check_write(method, path, body, SANDBOX)
    return httpx.request(
        method,
        f"{QA_BASE_URL}{path}",
        content=body,
        headers=headers or {},
        timeout=TIMEOUT,
    )


class TestAuthentication:
    def test_a_write_without_a_token_is_refused(self) -> None:
        # submitStructures' documented no-token response.
        response = _write(
            "POST", "/structure", body=UNSTORABLE_BODY, headers=SUBMIT_HEADERS
        )
        assert response.status_code == 401

    def test_a_bearer_token_currently_fails_with_500(self) -> None:
        # D-62: when this starts failing, re-run slice 1 and update the spec.
        response = _write(
            "POST",
            "/structure",
            body=UNSTORABLE_BODY,
            headers={**SUBMIT_HEADERS, **_credential()},
        )
        assert response.status_code == 500

    def test_delete_is_blocked_at_the_gateway(self) -> None:
        # D-63
        response = _write("DELETE", ABSENT)
        assert response.status_code == 403
        assert response.headers["content-type"].startswith("text/html")
