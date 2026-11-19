"""The HTTP client the live write tests inject into ``XcoreClient``.

Two event hooks make it safe to point at QA:

- the request hook passes every write through ``scripts/_sandbox.check_write``,
  the guard the probe runner uses, before it leaves, so the client can touch
  nothing outside the sandbox agency, whatever a test asks of it;
- the response hook appends each write's outcome to an evidence file under
  ``.probe-evidence/`` (gitignored), for the record in ``docs/api/``.

Neither hook reads a request header, so the API key reaches no file.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from _probe_manifest import load_manifest
from _sandbox import SandboxViolationError, check_write, is_write_method
from py_xcore._transport import parse_server_message
from tests.fixtures.fxtr_openapi import QA_BASE_URL, REPO_ROOT

#: The agency every write targets: probes.yaml's, as for the probe runner.
SANDBOX: str = str(load_manifest()["environment"]["sandbox"])

#: Where the outcome of each live write is recorded.
EVIDENCE_DIR: Path = REPO_ROOT / ".probe-evidence"

#: The longest response body kept in the evidence file.
EVIDENCE_LIMIT: int = 4096


def service_path(url: httpx.URL, base_url: str = QA_BASE_URL) -> str:
    """The path of ``url`` below the service root, as the guard expects it.

    Args:
        url: The URL a request is about to be sent to.
        base_url: The service root.

    Returns:
        The path below the root, with its query string, e.g. ``/structure``.

    Raises:
        SandboxViolationError: If the URL is not below the service root.
    """
    root = httpx.URL(base_url)
    prefix = root.path.rstrip("/")
    if url.host != root.host or not url.path.startswith(f"{prefix}/"):
        raise SandboxViolationError(f"{url} is not below the service root {root}")
    query = f"?{url.query.decode()}" if url.query else ""
    return f"{url.path[len(prefix) :]}{query}"


def guard_request(request: httpx.Request) -> None:
    """Refuse a write that could touch anything outside the sandbox agency.

    Args:
        request: The request about to be sent.

    Raises:
        SandboxViolationError: If the request is a write outside the sandbox.
    """
    if is_write_method(request.method):
        check_write(
            request.method, service_path(request.url), request.content or None, SANDBOX
        )


class EvidenceLog:
    """A response hook that appends each write's outcome to a JSON-lines file.

    An HTML body is reduced to its title: the gateway's block page embeds the
    caller's IP address.

    Args:
        path: The file to append to; its directory is created if needed.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def __call__(self, response: httpx.Response) -> None:
        """Record the outcome of a write; ignore reads.

        Args:
            response: The response, before the client returns it.
        """
        request = response.request
        if not is_write_method(request.method):
            return
        body = response.read()
        content_type = response.headers.get("content-type", "")
        if "html" in content_type:
            kept = parse_server_message(body, response.status_code)
        else:
            kept = body[:EVIDENCE_LIMIT].decode("utf-8", errors="replace")
        record = {
            "when": datetime.now(UTC).isoformat(timespec="seconds"),
            "method": request.method,
            "url": str(request.url),
            "status": response.status_code,
            "content_type": content_type,
            "cf_ray": response.headers.get("cf-ray"),
            "body": kept,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")


def guarded_client(
    evidence: Path | None = None, transport: httpx.BaseTransport | None = None
) -> httpx.Client:
    """An HTTP client that guards every write and, optionally, records it.

    Args:
        evidence: The file to record write outcomes in, if any.
        transport: A transport to send through instead of the network (tests).

    Returns:
        The client; the caller closes it.
    """
    hooks: dict[str, list[Callable[..., Any]]] = {
        "request": [guard_request],
        "response": [],
    }
    if evidence is not None:
        hooks["response"].append(EvidenceLog(evidence))
    return httpx.Client(
        transport=transport,
        timeout=60.0,
        headers={"Accept-Encoding": "gzip"},
        follow_redirects=True,
        event_hooks=hooks,
    )
