"""Run the probe manifest against the live xcore service, and report on it.

``make api-probe`` runs both subcommands::

    uv run --group spec python scripts/run_api_probes.py run
    uv run --group spec python scripts/run_api_probes.py report

``run`` executes every request in ``docs/api/probes.yaml`` and writes
``docs/testing/reports/xcore-api-results-<date>.json``. For each request it
records the exact curl command, the status, headers and a body excerpt, and the
verdict of every ``observed:`` (does the service still behave as documented?)
and ``standard:`` (does it do what SDMX requires?) predicate. It then runs the
multi-request ``invariants:``, validates every JSON payload against the
vendored normative SDMX-JSON 2.0.0 schemas, and samples latency.

``report`` renders ``docs/testing/reports/xcore-api-issues-<date>.md`` — the
issue report for the service's developers — from that file, the manifest and
the register.

Requests go through **curl**, not an HTTP library. httpx and requests both
normalise URLs (``[`` -> ``%5B``, ``%2B`` -> ``%252B``), and this service
answers an encoded request differently from a raw one (D-04, D-23). Using curl
also means the command printed in the report is the command that ran, with two
exceptions. A credential header is printed with ``***`` for the token
(``x-api-key: ***``, or ``Authorization: Bearer ***`` in the probes showing
that xcore crashes on a bearer token, D-62): the real one is passed to curl in a
temporary file, so the token is never on a command line or in a process
listing. And a body is printed as its committed file, before ``{sandbox}`` is
expanded.

QA is a shared instance, so the runner is polite by construction: requests are
sequential with a delay, identical anonymous reads are served from a per-run
cache until the next write, the run stops at a request budget (keeping a small
reserve so the probe it stops in can still tear its fixtures down), and any
``/data`` request that could stream the ~3 M-row population flow unbounded is
refused before it is sent.

Writes are opt-in. ``run`` alone never sends a write or an authenticated
request: every probe that needs a token is reported ``skipped (needs token)``.
``run --writes`` (``make api-probe-writes``) reads the token -- the xcore API
key, sent as ``x-api-key`` -- from ``XCORE_TOKEN`` and sends them. Every write
first passes the sandbox guard (``scripts/_sandbox.py``), each probe runs
setup → requests → teardown, and the token is replaced by ``***`` in everything
recorded. Setup and teardown
exchanges are recorded with the probe's requests, flagged ``scaffolding``, so
the report can print a complete reproduction; they never set a verdict.
``cleanup`` (``make api-probe-cleanup``) deletes anything left under the
sandbox agency.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from _probe_invariants import KINDS, Outcome
from _probe_manifest import (
    DEVIATIONS_PATH,
    PUBLISH_DIR,
    REPO_ROOT,
    SKIPPED,
    Check,
    Response,
    build_url,
    credential_header,
    curl_argv,
    curl_display,
    deviation_headings,
    evaluate,
    expand,
    expected_statuses,
    group_ids,
    group_needs_token,
    is_cacheable,
    is_write,
    load_manifest,
    manifest_problems,
    needs_token,
    request_body,
    request_headers,
    schema_for,
    schema_validator,
    status_text,
)
from _sandbox import check_write

REPORTS_DIR: Final[Path] = REPO_ROOT / "docs" / "testing" / "reports"
EVIDENCE_DIR: Final[Path] = REPO_ROOT / ".probe-evidence"

USER_AGENT: Final[str] = "py-xcore-api-probe (+https://github.com/tonyfujs/py-xcore)"

#: Seconds between live requests, the request ceiling for one run, and the
#: per-request timeout. The budget is a safety net, not a target.
DELAY: Final[float] = 0.4
BUDGET: Final[int] = 900
TIMEOUT: Final[int] = 120

#: Requests a teardown may send past the budget. When the budget stops a run
#: mid-probe, only that probe's teardown is still owed, so a few requests are
#: enough; the reserve is a bound, not a second budget.
TEARDOWN_RESERVE: Final[int] = 20

#: Response headers dropped from the record: per-request noise (cookies,
#: dates) and the static security headers every response carries, which
#: would otherwise make up half of the results file. The headers the register
#: is about — Content-Type, Content-Range, ETag, Vary, Allow, CORS, Server,
#: CF-RAY, X-Powered-By — are all kept.
NOISY_HEADERS: Final[frozenset[str]] = frozenset(
    {
        "set-cookie",
        "date",
        "connection",
        "cf-cache-status",
        "content-security-policy",
        "cross-origin-opener-policy",
        "cross-origin-resource-policy",
        "origin-agent-cluster",
        "referrer-policy",
        "strict-transport-security",
        "x-content-type-options",
        "x-dns-prefetch-control",
        "x-download-options",
        "x-frame-options",
        "x-permitted-cross-domain-policies",
        "x-xss-protection",
    }
)

#: Excerpt length kept per response in the committed results file.
EXCERPT: Final[int] = 600

#: The one flow too large to fetch whole (~3.08 M observations), as
#: ``(agency, id fragment)``. A ``/data`` selection that could include it must
#: carry a key, a filter or a limit.
LARGE_FLOW: Final[tuple[str, str]] = ("WB.DEC", "POPULATION")

#: Requests re-timed for the latency table (by manifest name), and how often.
LATENCY_REQUESTS: Final[tuple[str, ...]] = (
    "structure-dataflow",
    "data-flat",
    "data-csv",
    "availability",
    "structure-references-all",
)
LATENCY_REPEATS: Final[int] = 5

#: Verdicts that are re-confirmed before they are believed (D-35: a single
#: response can be a sporadic empty read).
UNSETTLED: Final[frozenset[str]] = frozenset({"changed", "not reproduced", "error"})
CONFIRMATIONS: Final[int] = 2

#: Where the user's token comes from. Only ever an environment variable.
CREDENTIAL_ENV: Final[str] = "XCORE_TOKEN"

#: What the token is replaced with in everything the runner records.
REDACTED: Final[str] = "***"

#: Structure types the cleanup sweep visits, in deletion order (a dataflow
#: references a DSD, which references codelists and concept schemes), each with
#: the key its list sits under in an SDMX-JSON structure message.
CLEANUP_ORDER: Final[tuple[tuple[str, str], ...]] = (
    ("dataflow", "dataflows"),
    ("datastructure", "dataStructures"),
    ("codelist", "codelists"),
    ("conceptscheme", "conceptSchemes"),
)


class UnsafeRequestError(ValueError):
    """A request could stream an unbounded result from the shared QA service."""


class BudgetExceededError(RuntimeError):
    """The run reached its request budget."""


class MissingTokenError(RuntimeError):
    """A request needs the user's token and the run has none."""


class CleanupError(RuntimeError):
    """The cleanup sweep could not confirm the sandbox is empty.

    Attributes:
        problems: What went wrong, one entry per refused listing or DELETE.
        deleted: Every ``path -> status`` line for the DELETEs that were sent.
    """

    def __init__(self, problems: list[str], deleted: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems
        self.deleted = deleted


def redact(text: str, token: str | None) -> str:
    """Replace every occurrence of the token with ``***``.

    Args:
        text: Anything about to be recorded.
        token: The token, or ``None`` on a run without one.

    Returns:
        The text with the token removed.
    """
    return text.replace(token, REDACTED) if token else text


def redact_bytes(body: bytes, token: str | None) -> bytes:
    """Replace every occurrence of the token in a body with ``***``.

    Args:
        body: A response body.
        token: The token, or ``None`` on a run without one.

    Returns:
        The body with the token removed.
    """
    return body.replace(token.encode(), REDACTED.encode()) if token else body


def is_bounded(url: str) -> bool:
    """Whether a URL is safe to send to the shared QA instance.

    Only ``/data`` can be expensive, and only when the selection could include
    :data:`LARGE_FLOW` — an omitted or wildcarded agency or id counts. Such a
    request is bounded when it carries a limit, a ``c[...]`` filter, a
    first/last-N cap, or a key with at least one concrete code.

    Args:
        url: The absolute request URL.

    Returns:
        ``True`` when the request cannot stream an unbounded result.
    """
    path, _, query = url.partition("?")
    segments = path.split("/sdmx", 1)[-1].strip("/").split("/")
    if segments[0] != "data" or not _may_select_large_flow(segments):
        return True
    if re.search(r"(^|&)(limit|c\[|firstNObservations|lastNObservations)", query):
        return True
    return len(segments) > 5 and any(
        part not in ("", "*") for part in re.split(r"[.,]", segments[5])
    )


def _may_select_large_flow(segments: list[str]) -> bool:
    agency = segments[2] if len(segments) > 2 else ""
    flow = segments[3] if len(segments) > 3 else ""
    large_agency, large_flow = LARGE_FLOW
    agency_hit = agency in ("", "*") or large_agency in agency.split(",")
    flow_hit = flow in ("", "*") or large_flow in flow
    return agency_hit and flow_hit


@dataclass
class Captured:
    """One live exchange, with everything the report quotes about it."""

    response: Response
    url: str
    curl: str
    elapsed: float
    curl_exit: int
    retried: bool

    def record(self) -> dict[str, Any]:
        """Serialise for the results file, keeping only an excerpt of the body."""
        body = self.response.body
        return {
            "url": self.url,
            "curl": self.curl,
            "status": self.response.status,
            "content_type": self.response.content_type,
            "headers": {
                k: v for k, v in self.response.headers.items() if k not in NOISY_HEADERS
            },
            "size": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "excerpt": self.response.text[:EXCERPT],
            "elapsed": round(self.elapsed, 3),
            "curl_exit": self.curl_exit,
            "error": self.response.error,
            "retried": self.retried,
        }


def _parse_headers(raw: str) -> tuple[int | None, dict[str, str]]:
    blocks = [b for b in re.split(r"\r?\n\r?\n", raw) if b.startswith("HTTP/")]
    if not blocks:
        return None, {}
    lines = blocks[-1].splitlines()
    status = int(lines[0].split()[1]) if len(lines[0].split()) > 1 else None
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if sep:
            headers[name.strip().lower()] = value.strip()
    return status, headers


class Fetcher:
    """Sends manifest requests through curl, politely, with a per-run cache.

    Every request counts against :data:`BUDGET`. A request marked ``teardown``
    (the runner marks a probe's teardown entries) may draw on
    :data:`TEARDOWN_RESERVE` past it, so a run the budget stops still removes
    the fixtures of the probe it stopped in.

    Attributes:
        cache: Anonymous reads by ``(write_epoch, method, URL, headers)``.
        captures: Every exchange sent, in order (a retried read by its retry).
        write_epoch: How many writes have been sent. It is part of every cache
            key, so a read cached before a write is never served after it.
    """

    def __init__(
        self,
        environment: dict[str, str],
        evidence: Path,
        *,
        token: str | None = None,
        curl: str | None = None,
        publish_dir: Path = PUBLISH_DIR,
    ) -> None:
        found = curl or shutil.which("curl")
        if found is None:
            raise FileNotFoundError("curl is not on PATH; the runner needs it")
        self.curl = found
        self.environment = environment
        self.evidence = evidence
        self.token = token
        self.publish_dir = publish_dir
        self.cache: dict[tuple[int, str, str, str], Captured] = {}
        self.captures: list[Captured] = []
        self.write_epoch = 0
        self.sent = 0
        self.retries = 0
        self.teardown_failures: list[str] = []

    def __call__(self, request: dict[str, Any]) -> Response:
        """Fetch a request and return just its response (the invariants' view)."""
        return self.capture(request).response

    def capture(self, request: dict[str, Any]) -> Captured:
        """Fetch a request, from the cache when that is safe.

        Only anonymous reads are cached, and only unless marked ``fresh``. A
        write invalidates every cached read: the cache key carries the write
        epoch, so a read-back after a write is sent, not answered from before
        it.

        Args:
            request: A manifest request entry.

        Returns:
            The captured exchange.

        Raises:
            MissingTokenError: If the request needs a token and the run has none.
            SandboxViolationError: If a write could touch anything outside the
                sandbox agency.
            UnsafeRequestError: If the request could stream an unbounded result.
            BudgetExceededError: If the run has used its request budget.
        """
        if needs_token(request) and self.token is None:
            raise MissingTokenError(
                f"{request.get('name')}: needs {CREDENTIAL_ENV}; "
                "run `make api-probe-writes`"
            )
        argv = curl_argv(request, self.environment)
        key = (
            self.write_epoch,
            str(request.get("method", "GET")),
            argv[-1],
            json.dumps(request_headers(request), sort_keys=True),
        )
        cacheable = is_cacheable(request)
        if cacheable and key in self.cache and not request.get("fresh"):
            return self.cache[key]
        captured = self._send_checked(request, argv)
        if cacheable:
            self.cache[key] = captured
        return captured

    def _send_checked(self, request: dict[str, Any], argv: list[str]) -> Captured:
        """Refuse an unsafe request, else send it and record the exchange.

        A sent write starts a new write epoch. An empty reply to a read is
        retried once; a write never is, since an empty reply does not prove it
        was not applied.

        Args:
            request: A manifest request entry.
            argv: Its display command, from :func:`curl_argv`.

        Returns:
            The captured exchange, also appended to :attr:`captures`.

        Raises:
            SandboxViolationError: If a write could touch anything outside the
                sandbox agency.
            UnsafeRequestError: If the request could stream an unbounded result.
            BudgetExceededError: If the run has used its request budget.
        """
        if not is_bounded(argv[-1]):
            raise UnsafeRequestError(f"refusing an unbounded /data request: {argv[-1]}")
        body = request_body(request, self.environment, self.publish_dir)
        check_write(
            str(request.get("method", "GET")),
            expand(str(request["path"]), self.environment),
            body,
            self.environment.get("sandbox"),
        )
        captured = self._send(request, argv, body)
        if is_write(request):
            self.write_epoch += 1
        elif captured.response.status is None and captured.curl_exit in (0, 52, 56):
            self.retries += 1
            time.sleep(1.0)
            captured = self._send(request, argv, body)
            captured.retried = True
        self.captures.append(captured)
        return captured

    def _send(
        self, request: dict[str, Any], display_argv: list[str], body: bytes | None
    ) -> Captured:
        """Send one request, keeping the token and the expanded body in files.

        The budget is enforced here, before anything is written to disk, so a
        stand-in for :meth:`_execute` is held to it too. The temporary
        directory is private to this user (``mkdtemp`` creates it mode 0700)
        and is deleted as soon as curl returns.

        Raises:
            BudgetExceededError: If the run has used its request budget, or a
                teardown request has used the reserve as well.
            MissingTokenError: If the request has an ``auth`` mode and the run
                has no token.
        """
        limit = BUDGET + TEARDOWN_RESERVE if request.get("teardown") else BUDGET
        if self.sent >= limit:
            raise BudgetExceededError(f"request budget of {limit} reached")
        with tempfile.TemporaryDirectory() as tmp:
            auth_header = None
            if request.get("auth") is not None:
                if self.token is None:
                    raise MissingTokenError(
                        f"{request.get('name')}: needs {CREDENTIAL_ENV}"
                    )
                header_file = Path(tmp) / "auth-header"
                header_file.write_text(
                    credential_header(str(request["auth"]), self.token) + "\n",
                    encoding="utf-8",
                )
                auth_header = f"@{header_file}"
            body_path = None
            if body is not None:
                body_path = Path(tmp) / "body"
                body_path.write_bytes(body)
            transfer = curl_argv(
                request,
                self.environment,
                auth_header=auth_header,
                body_path=None if body_path is None else str(body_path),
            )[3:]
            return self._execute(display_argv, transfer)

    def _execute(self, display_argv: list[str], transfer: list[str]) -> Captured:
        self.sent += 1
        with tempfile.TemporaryDirectory() as tmp:
            head, out = Path(tmp) / "headers", Path(tmp) / "body"
            argv = [
                self.curl, "-sS", "-g", "--path-as-is", "-D", str(head), "-o",
                str(out), "-w", "%{json}", "--max-time", str(TIMEOUT), "-A",
                USER_AGENT, *transfer,
            ]  # fmt: skip
            started = time.monotonic()
            # argv is a list (no shell), and every URL comes from the committed
            # manifest; see the S603 note in pyproject.toml.
            done = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
            elapsed = time.monotonic() - started
            status, headers = _parse_headers(
                head.read_text(encoding="latin-1") if head.exists() else ""
            )
            body = out.read_bytes() if out.exists() else b""
        if "--head" in display_argv:
            body = b""  # curl writes the header block to -o for HEAD
        body = redact_bytes(body, self.token)
        self._keep(body)
        time.sleep(DELAY)
        error = (
            (redact(done.stderr.strip(), self.token) or None)
            if done.returncode
            else None
        )
        return Captured(
            Response(
                status,
                {k: redact(v, self.token) for k, v in headers.items()},
                body,
                error,
                url=display_argv[-1],
            ),
            display_argv[-1],
            redact(curl_display(display_argv), self.token),
            elapsed,
            done.returncode,
            retried=False,
        )

    def _keep(self, body: bytes) -> None:
        self.evidence.mkdir(parents=True, exist_ok=True)
        target = self.evidence / f"{hashlib.sha256(body).hexdigest()[:20]}.body"
        if not target.exists():
            target.write_bytes(body)

    def curl_version(self) -> str:
        """Return the curl version line, e.g. ``curl 8.4.0``."""
        done = subprocess.run(  # noqa: S603 -- fixed argv, no shell
            [self.curl, "--version"], capture_output=True, text=True, check=False
        )
        lines = [line for line in done.stdout.splitlines() if line.startswith("curl ")]
        return lines[0].split(" (")[0] if lines else "unknown"


# ----------------------------------------------------------------------
# Verdicts
# ----------------------------------------------------------------------


def _checks(checks: list[Check]) -> list[dict[str, Any]]:
    return [
        {
            "predicate": c.predicate,
            "expected": c.expected,
            "actual": c.actual,
            "passed": c.passed,
        }
        for c in checks
    ]


def request_result(
    group: str, request: dict[str, Any], captured: Captured
) -> dict[str, Any]:
    """Evaluate one request's blocks against its captured response.

    Args:
        group: ``baseline`` or the probe's ``D-nn`` id.
        request: The manifest request entry.
        captured: Its live exchange.

    Returns:
        The request's entry in the results file.
    """
    standard = request.get("standard") or {}
    observed = evaluate(request.get("observed"), captured.response)
    conforms = evaluate(standard, captured.response)
    return {
        "group": group,
        "name": str(request["name"]),
        "method": str(request.get("method", "GET")),
        "expect": str(request.get("expect", "")),
        "basis": standard.get("basis"),
        "rule": standard.get("rule"),
        "observed": _checks(observed),
        "standard": _checks(conforms),
        "observed_ok": all(c.passed for c in observed),
        "standard_ok": all(c.passed for c in conforms) if conforms else None,
        **captured.record(),
    }


def _assessed(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The results that set a verdict: a group's requests, not its scaffolding."""
    return [r for r in results if not r.get("scaffolding")]


def probe_verdict(results: list[dict[str, Any]], invariants: list[bool]) -> str:
    """Classify a deviation from its requests' results and linked invariants.

    Args:
        results: The probe's results, in the order they ran. Setup and
            teardown results (flagged ``scaffolding``) are evidence for the
            report, not for the verdict: only a setup step that did not return
            its expected status counts, and it makes the verdict ``error``.
        invariants: ``holds`` of every invariant linked to this deviation.

    Returns:
        ``reproduced`` — still behaves as registered, and still non-conformant;
        ``changed`` — behaves differently from the register, but still
        non-conformant; ``not reproduced`` — every assertion now conforms;
        ``not assessed`` — nothing a single run can assert (D-35);
        ``error`` — a request failed at the transport level, or a setup step
        did not return its expected status.
    """
    if any(r.get("setup_failed") for r in results):
        return "error"
    assessed = _assessed(results)
    if any(r["error"] and r["status"] is None for r in assessed):
        return "error"
    if not invariants and all(r["basis"] in (None, "none") for r in assessed):
        return "not assessed"
    failing = [
        r for r in assessed if r["standard_ok"] is False and r["basis"] != "none"
    ] + [False for holds in invariants if not holds]
    if not failing:
        return "not reproduced"
    return "reproduced" if all(r["observed_ok"] for r in assessed) else "changed"


# ----------------------------------------------------------------------
# Schema validation and latency
# ----------------------------------------------------------------------


def validate_payloads(captures: list[Captured]) -> list[dict[str, Any]]:
    """Validate every distinct 2xx JSON payload against SDMX-JSON 2.0.0.

    Args:
        captures: Every exchange the run sent (:attr:`Fetcher.captures`),
            authenticated reads and writes included.

    Returns:
        One entry per payload that has violations, with the violations grouped
        by instance path (indices replaced by ``*``) so a defect repeated on
        every series is reported once.
    """
    seen: set[str] = set()
    findings = []
    for captured in captures:
        response, schema = captured.response, schema_for(captured.url)
        document = response.json()
        digest = hashlib.sha256(response.body).hexdigest()
        if schema is None or digest in seen or not isinstance(document, dict):
            continue
        if not (200 <= (response.status or 0) < 300) or "data" not in document:
            continue
        seen.add(digest)
        grouped: dict[str, list[str]] = {}
        for error in schema_validator(schema).iter_errors(document):
            where = re.sub(r"/\d+", "/*", error.json_path.replace(".", "/"))
            grouped.setdefault(where, []).append(error.message[:160])
        if grouped:
            findings.append(
                {
                    "url": captured.url,
                    "curl": captured.curl,
                    "schema": schema,
                    "violations": {
                        k: {"count": len(v), "example": v[0]}
                        for k, v in sorted(grouped.items())
                    },
                }
            )
    return findings


def sample_latency(
    fetcher: Fetcher, baseline: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Time a few representative requests, sequentially and uncached."""
    rows = []
    for name in LATENCY_REQUESTS:
        if name not in baseline:
            continue
        times = sorted(
            fetcher.capture({**baseline[name], "fresh": True}).elapsed
            for _ in range(LATENCY_REPEATS)
        )
        rows.append(
            {
                "name": name,
                "url": build_url(baseline[name], fetcher.environment),
                "p50": round(times[len(times) // 2], 3),
                "max": round(times[-1], 3),
                "samples": [round(t, 3) for t in times],
            }
        )
    return rows


# ----------------------------------------------------------------------
# The run
# ----------------------------------------------------------------------


def _gate(fetcher: Fetcher, gate: dict[str, Any]) -> None:
    response = fetcher(gate)
    if response.status != 200 or str(gate["contains"]) not in response.text:
        raise SystemExit(
            f"gate failed: {build_url(gate, fetcher.environment)} returned "
            f"{response.status}. The service is unreachable from here (it is "
            "network-gated), so no other result would mean anything."
        )


def _run_invariant(spec: dict[str, Any], fetcher: Fetcher) -> dict[str, Any]:
    try:
        outcome = KINDS[str(spec["kind"])](spec, fetcher)
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        outcome = Outcome(False, f"could not evaluate: {type(exc).__name__}: {exc}")
    expected = str(spec.get("observed", "holds"))
    return {
        "id": str(spec["id"]),
        "title": str(spec.get("title", "")),
        "deviation": spec.get("deviation"),
        "holds": outcome.holds,
        "observed_ok": ("holds" if outcome.holds else "violated") == expected,
        "detail": outcome.detail,
        "evidence": outcome.evidence,
        "curl": [
            curl_display(curl_argv(r, fetcher.environment))
            for r in spec.get("requests") or []
        ],
    }


def _probe_results(
    probe: dict[str, Any], fetcher: Fetcher, *, fresh: bool = False
) -> list[dict[str, Any]]:
    """Run one group: setup, then its requests, then teardown.

    Teardown runs even when setup or a request fails, or raises. A setup step
    that does not return its expected status stops the group before its
    requests are sent. It becomes a result flagged ``setup_failed``, which
    makes the group's verdict ``error``.

    Returns:
        One result per exchange, in the order they ran. Setup and teardown
        results carry ``scaffolding: "setup"`` or ``"teardown"``, so the
        report can print the whole reproduction while the verdict functions
        leave them out.
    """
    group = str(probe["id"])
    results: list[dict[str, Any]] = []
    try:
        if _setup(group, probe, fetcher, results):
            results += [
                request_result(
                    group, r, fetcher.capture({**r, "fresh": fresh or r.get("fresh")})
                )
                for r in probe.get("requests") or []
            ]
    finally:
        _teardown(probe, fetcher, results)
    return results


def _scaffolding_result(
    group: str, entry: dict[str, Any], captured: Captured, stage: str
) -> dict[str, Any]:
    """A setup or teardown exchange as a result, flagged with its stage."""
    result = request_result(group, entry, captured)
    result["scaffolding"] = stage
    return result


def _setup(
    group: str, probe: dict[str, Any], fetcher: Fetcher, results: list[dict[str, Any]]
) -> bool:
    """Run the setup steps, recording each; ``False`` once one fails."""
    for entry in probe.get("setup") or []:
        captured = fetcher.capture({**entry, "fresh": True})
        result = _scaffolding_result(group, entry, captured, "setup")
        results.append(result)
        if captured.response.status not in expected_statuses(entry):
            result["setup_failed"] = True
            result["error"] = (
                f"setup step {entry['name']!r} returned "
                f"{captured.response.status}, expected {status_text(entry)}"
            )
            return False
    return True


def _teardown(
    probe: dict[str, Any], fetcher: Fetcher, results: list[dict[str, Any]]
) -> None:
    """Run the teardown steps, recording each, drawing on the budget reserve."""
    group = str(probe["id"])
    for entry in probe.get("teardown") or []:
        captured = fetcher.capture({**entry, "fresh": True, "teardown": True})
        results.append(_scaffolding_result(group, entry, captured, "teardown"))
        if captured.response.status not in expected_statuses(entry):
            fetcher.teardown_failures.append(
                f"{group} / {entry['name']}: {captured.response.status}"
            )


def _confirm(
    probe: dict[str, Any], fetcher: Fetcher, linked: list[bool], first: str
) -> list[str]:
    """Re-run an unsettled probe so a one-off response cannot set its verdict."""
    verdicts = [first]
    for _ in range(CONFIRMATIONS):
        verdicts.append(
            probe_verdict(_probe_results(probe, fetcher, fresh=True), linked)
        )
    return verdicts


def _run_probes(
    manifest: dict[str, Any],
    fetcher: Fetcher,
    invariants: list[dict[str, Any]],
    only: set[str] | None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    probes: dict[str, dict[str, Any]] = {}
    requests: list[dict[str, Any]] = []
    for probe in manifest.get("probes") or []:
        probe_id = str(probe["id"])
        if only is not None and probe_id not in only:
            continue
        if fetcher.token is None and group_needs_token(probe):
            probes[probe_id] = {"verdict": SKIPPED, "confirmations": []}
            continue
        results = _probe_results(probe, fetcher)
        linked = [i["holds"] for i in invariants if i["deviation"] == probe_id]
        verdict = probe_verdict(results, linked)
        confirmations = (
            _confirm(probe, fetcher, linked, verdict) if verdict in UNSETTLED else []
        )
        probes[probe_id] = {"verdict": verdict, "confirmations": confirmations}
        requests += results
    return probes, requests


def _run_groups(
    groups: list[dict[str, Any]],
    fetcher: Fetcher,
    judge: Callable[[list[dict[str, Any]]], str],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    states: dict[str, dict[str, Any]] = {}
    requests: list[dict[str, Any]] = []
    for group in groups:
        group_id, title = str(group["id"]), str(group.get("title", ""))
        if fetcher.token is None and group_needs_token(group):
            states[group_id] = {"title": title, "verdict": SKIPPED}
            continue
        results = _probe_results(group, fetcher)
        states[group_id] = {"title": title, "verdict": judge(results)}
        requests += results
    return states, requests


def _control_verdict(results: list[dict[str, Any]]) -> str:
    if any(r.get("setup_failed") for r in results):
        return "error"
    holds = all(
        r["observed_ok"] and r["standard_ok"] is not False for r in _assessed(results)
    )
    return "holds" if holds else "regressed"


def _observation_verdict(results: list[dict[str, Any]]) -> str:
    if any(r.get("setup_failed") for r in results):
        return "error"
    present = all(r["observed_ok"] for r in _assessed(results))
    return "present" if present else "changed"


def _selected(
    groups: list[dict[str, Any]] | None, only: set[str] | None
) -> list[dict[str, Any]]:
    """The groups a run visits: all of them, or the ones ``--only`` names."""
    return [g for g in groups or [] if only is None or str(g["id"]) in only]


def run(
    manifest: dict[str, Any],
    *,
    only: set[str] | None = None,
    token: str | None = None,
    fetcher: Fetcher | None = None,
) -> dict[str, Any]:
    """Execute the manifest against the live service.

    Args:
        manifest: Parsed ``probes.yaml``.
        only: Restrict to these ids: ``D-nn`` probes, controls and
            observations (the gate and the baseline still run).
        token: The user's token. Without one, every probe, control and
            observation that needs it is reported ``skipped (needs token)``
            and none of its requests is sent.
        fetcher: The fetcher to send through; built from the manifest when
            omitted. Tests pass a fake.

    Returns:
        The results document written to the results file. Its ``requests``
        hold every exchange of every group in the order it ran, setup and
        teardown included (flagged ``scaffolding``).
    """
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    fetcher = fetcher or Fetcher(environment, EVIDENCE_DIR, token=token)
    started = dt.datetime.now(dt.UTC)
    _gate(fetcher, manifest["gate"])

    baseline_requests = [
        request_result("baseline", r, fetcher.capture(r))
        for r in manifest.get("baseline") or []
    ]
    invariants = [
        _run_invariant(spec, fetcher)
        for spec in manifest.get("invariants") or []
        if only is None or spec.get("deviation") in only
    ]
    probes, probe_requests = _run_probes(manifest, fetcher, invariants, only)
    controls, control_requests = _run_groups(
        _selected(manifest.get("controls"), only), fetcher, _control_verdict
    )
    observations, observation_requests = _run_groups(
        _selected(manifest.get("observations"), only), fetcher, _observation_verdict
    )

    baseline = {str(r["name"]): r for r in manifest.get("baseline") or []}
    return {
        "run": {
            "started": started.isoformat(timespec="seconds"),
            "finished": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "base_url": environment["base_url"],
            "git_commit": _git_commit(),
            "curl_version": fetcher.curl_version(),
            "user_agent": USER_AGENT,
            "requests_sent": fetcher.sent,
            "empty_reply_retries": fetcher.retries,
            "writes": fetcher.token is not None,
            "teardown_failures": fetcher.teardown_failures,
        },
        "requests": [
            *baseline_requests,
            *probe_requests,
            *control_requests,
            *observation_requests,
        ],
        "probes": probes,
        "controls": controls,
        "observations": observations,
        "invariants": invariants,
        "schema": validate_payloads(fetcher.captures),
        "latency": sample_latency(fetcher, baseline),
    }


def _artefacts(document: object, key: str) -> list[dict[str, Any]]:
    """Narrow a decoded structure listing to its artefacts of one type."""
    data = document.get("data") if isinstance(document, dict) else None
    listed = data.get(key) if isinstance(data, dict) else None
    if not isinstance(listed, list):
        return []
    return [
        a
        for a in listed
        if isinstance(a, dict)
        and isinstance(a.get("id"), str)
        and isinstance(a.get("version"), str)
    ]


def _is_success(status: int | None) -> bool:
    return status is not None and 200 <= status < 300


def _sweep(
    fetcher: Fetcher,
    sandbox: str,
    artefact_type: tuple[str, str],
    deleted: list[str],
    problems: list[str],
) -> None:
    """Delete every sandbox artefact of one type, noting what went wrong.

    Lists ``/*/*``, not the bare agency: an omitted version resolves only the
    latest one (D-04), so older versions would survive the sweep. The listing
    still names the agency, which is what keeps it clear of the gateway's
    wildcard rule (D-55).
    """
    kind, key = artefact_type
    listing = fetcher.capture(
        {
            "name": f"cleanup — list {kind}",
            "path": f"/structure/{kind}/{sandbox}/*/*",
            "auth": "api_key",
        }
    )
    status = listing.response.status
    if status == 404:  # SDMX's "no results": nothing of this type is left
        return
    if status != 200:
        problems.append(f"list {kind} -> {status}")
        return
    for artefact in _artefacts(listing.response.json(), key):
        if artefact.get("agencyID") != sandbox:
            continue
        path = f"/structure/{kind}/{sandbox}/{artefact['id']}/{artefact['version']}"
        done = fetcher.capture(
            {
                "name": f"cleanup — delete {path}",
                "path": path,
                "method": "DELETE",
                "auth": "api_key",
            }
        )
        deleted.append(f"{path} -> {done.response.status}")
        if not _is_success(done.response.status):
            problems.append(f"delete {path} -> {done.response.status}")


def cleanup(fetcher: Fetcher) -> list[str]:
    """Delete every structure left under the sandbox agency.

    Visits :data:`CLEANUP_ORDER`, so nothing is deleted while something else
    still references it, and lists every version of every artefact. A sweep
    that returns has emptied the sandbox; one that cannot say so raises, so a
    refused listing or DELETE is never mistaken for an empty sandbox. Either
    way it is safe to run again: the next sweep lists what is left, and after a
    complete one it sends no DELETE.

    Args:
        fetcher: A fetcher holding the user's token.

    Returns:
        One ``path -> status`` line per DELETE sent. Each is a 2xx, since any
        other status raises.

    Raises:
        ValueError: If the environment defines no ``sandbox``.
        MissingTokenError: If the fetcher holds no token.
        CleanupError: If a listing returned anything but 200 or 404, or a
            DELETE returned anything but 2xx. The sweep still visits every
            type first; the error carries every problem and every DELETE sent.
    """
    sandbox = fetcher.environment.get("sandbox")
    if not sandbox:
        raise ValueError("probes.yaml: the environment block defines no sandbox")
    deleted: list[str] = []
    problems: list[str] = []
    for artefact_type in CLEANUP_ORDER:
        _sweep(fetcher, sandbox, artefact_type, deleted, problems)
    if problems:
        raise CleanupError(problems, deleted)
    return deleted


def _git_commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    done = subprocess.run(  # noqa: S603 -- fixed argv, no shell
        [git, "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
        cwd=REPO_ROOT,
    )
    return done.stdout.strip() or "unknown"


def results_path(date: str, *, writes: bool = False) -> Path:
    """Where the results file for a run date lives.

    A writes run gets a ``-writes`` suffix, so a read-only run on the same day
    does not overwrite its evidence.
    """
    suffix = "-writes" if writes else ""
    return REPORTS_DIR / f"xcore-api-results-{date}{suffix}.json"


def report_path(date: str, *, writes: bool = False) -> Path:
    """Where the issue report for a run date lives."""
    suffix = "-writes" if writes else ""
    return REPORTS_DIR / f"xcore-api-issues-{date}{suffix}.md"


def _safe_manifest() -> dict[str, Any] | None:
    """Load the manifest, or print every safety rule it breaks.

    Returns:
        The parsed manifest, or ``None`` when it breaks any rule of
        :func:`manifest_problems`: then nothing may be sent.
    """
    manifest = load_manifest()
    problems = manifest_problems(manifest, PUBLISH_DIR)
    for problem in problems:
        print(f"error: probes.yaml: {problem}", file=sys.stderr)
    return None if problems else manifest


def _run(date: str, only: str | None, token: str | None, *, writes: bool) -> int:
    manifest = _safe_manifest()
    if manifest is None:
        return 2
    selected = set(only.split(",")) if only else None
    unknown = sorted((selected or set()) - group_ids(manifest))
    if unknown:
        print(
            "error: --only names nothing in probes.yaml: " + ", ".join(unknown),
            file=sys.stderr,
        )
        return 2
    results = run(manifest, only=selected, token=token)
    target = results_path(date, writes=writes)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(results, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    verdicts = [p["verdict"] for p in results["probes"].values()]
    summary = {v: verdicts.count(v) for v in sorted(set(verdicts))}
    print(
        f"Wrote {target.relative_to(REPO_ROOT)}: "
        f"{results['run']['requests_sent']} requests; verdicts {summary}"
    )
    if results["run"]["teardown_failures"]:
        print(
            "warning: teardown failed for "
            + "; ".join(results["run"]["teardown_failures"])
            + ". Run `make api-probe-cleanup`.",
            file=sys.stderr,
        )
    return 0


def _report(date: str, *, writes: bool) -> int:
    from _probe_report import render  # deferred: only `report` needs it

    results = json.loads(results_path(date, writes=writes).read_text(encoding="utf-8"))
    headings = deviation_headings(DEVIATIONS_PATH.read_text(encoding="utf-8"))
    target = report_path(date, writes=writes)
    target.write_text(
        render(results, load_manifest(), headings), encoding="utf-8", newline="\n"
    )
    print(f"Wrote {target.relative_to(REPO_ROOT)}")
    return 0


def _cleanup(token: str | None) -> int:
    manifest = _safe_manifest()
    if manifest is None:
        return 2
    environment = {str(k): str(v) for k, v in manifest["environment"].items()}
    try:
        lines = cleanup(Fetcher(environment, EVIDENCE_DIR, token=token))
    except CleanupError as error:
        for line in error.deleted:
            print(line)
        print(
            f"error: cleanup incomplete: {error}. "
            "Fix the cause and re-run make api-probe-cleanup.",
            file=sys.stderr,
        )
        return 1
    for line in lines:
        print(line)
    sandbox = environment["sandbox"]
    print(f"cleanup: {len(lines)} DELETE requests sent under {sandbox}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``api-probe`` make targets.

    Args:
        argv: Command-line arguments; ``sys.argv[1:]`` when omitted.

    Returns:
        A process exit status: ``2`` when a token is needed and absent, when
        ``run`` or ``cleanup`` finds the manifest breaks a safety rule, or when
        ``run --only`` names an id the manifest does not have (nothing is sent
        in any of these cases).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "report", "cleanup"))
    parser.add_argument("--date", default=dt.date.today().isoformat())
    parser.add_argument(
        "--only",
        help=(
            "comma-separated ids to run: D-nn, or a control or observation id "
            "such as API-AUTH-01"
        ),
    )
    parser.add_argument(
        "--writes",
        action="store_true",
        help=f"also send writes and authenticated requests (needs {CREDENTIAL_ENV})",
    )
    args = parser.parse_args(argv)
    if args.command == "report":
        return _report(args.date, writes=args.writes)
    needs_credential = args.writes or args.command == "cleanup"
    credential = (
        (os.environ.get(CREDENTIAL_ENV, "").strip() or None)
        if needs_credential
        else None
    )
    if needs_credential and credential is None:
        print(
            f"error: `{args.command}{' --writes' if args.writes else ''}` needs a "
            f"token. Set {CREDENTIAL_ENV} in your shell; never write it to a file "
            "in this repository.",
            file=sys.stderr,
        )
        return 2
    if args.command == "cleanup":
        return _cleanup(credential)
    return _run(args.date, args.only, credential, writes=args.writes)


if __name__ == "__main__":
    sys.exit(main())
