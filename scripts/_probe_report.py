"""Render the developer issue report from a live probe run.

``run_api_probes.py report`` calls :func:`render`. Everything in the report
comes from three committed sources, so a re-run regenerates it rather than
someone editing it by hand:

- the results file of the run (what the service did, request by request);
- ``docs/api/probes.yaml`` (each issue's developer-facing ``report:`` block,
  its requests, and the report's framing);
- ``docs/api/DEVIATIONS.md`` (titles and severities).

The audience is the xcore service team, so each issue reads as "what happens,
what SDMX requires, how to reproduce it, what to change" — not as the
client-side advice the register gives.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, Final

from _probe_manifest import SKIPPED, describe_block, status_text

GITHUB: Final[str] = "https://github.com/tonyfujs/py-xcore/blob/main"

#: Severity -> what it means for the service team, in fix order.
SEVERITIES: Final[dict[str, str]] = {
    "data-loss": "Returns wrong or incomplete data with a `2xx`; no client can tell.",
    "breaking": "Correct SDMX clients fail, or must special-case this service.",
    "unimplemented": "Standard surface that is absent. Honest, but incomplete.",
    "cosmetic": "Wrong, but harmless once known.",
}

VERDICTS: Final[dict[str, str]] = {
    "reproduced": "reproduced",
    "changed": "reproduced, with different evidence from the register",
    "not reproduced": "**not reproduced** — appears fixed",
    "not assessed": "not observable in a single run",
    "error": "could not be tested (transport error)",
    SKIPPED: "skipped — needs a token (`make api-probe-writes`)",
}

#: The verdict of a probe whose confirmation passes did not agree.
INCONSISTENT: Final[str] = "inconsistent"

#: The stages of a group's reproduction, in the order they run.
STAGES: Final[tuple[str, ...]] = ("setup", "requests", "teardown")

HOW_TO_REPRODUCE: Final[str] = """\
Read requests are plain, anonymous `GET`s (or `HEAD`/`OPTIONS`) — no
credentials. Write probes (`POST`, `PUT`, `PATCH`, `DELETE`) need the API key,
sent as `x-api-key`, run only with `make api-probe-writes`, and touch nothing
outside the sandbox agency. Their commands show the token as `***` and read the
body from the committed file under `docs/api/examples/publish/`, where
`{sandbox}` stands for the sandbox agency id. A write issue's reproduction
lists its setup and teardown requests too, in the order they ran: run all of
them. The service is reachable only from the World Bank network; off it, every
path answers `404`.

- **curl.** Each issue lists the exact commands this run executed (minus `-sS`,
  output files and the user agent). They work as printed in bash, zsh and
  PowerShell — in Windows PowerShell type `curl.exe`, not `curl`, which is an
  alias there. Keep `-g`: without it curl reads the brackets of `c[...]` as a
  glob range.
- **Never let a tool re-encode the URL.** The service matches path segments
  before percent-decoding them (D-04), so an encoded `*`, `,` or `[` changes
  what is being tested — usually into a `200` with zero rows.
- **Insomnia** (`docs/api/insomnia/py-xcore-deviations.insomnia_v4.json`):
  Import → From File. Every request has URL encoding disabled and an
  after-response test asserting what SDMX requires (Insomnia 9 or later runs
  them; use the Collection Runner to run a folder).
- **Postman** (`docs/api/postman/py-xcore-deviations.postman_collection.json`):
  Import → File. Every request has *Encode URL automatically* disabled and a
  test script with the same assertions.
- Both tools also import any single curl command from this report (Import →
  paste the command).

In both collections the tests in folders 1 to 4 **fail on today's service** — a
deviation's test is its definition of done. Folders 0 and 5 should pass.

To regenerate this report after a fix: `make api-probe` (it needs the network
and takes about four minutes).
"""


def _anchor(issue_id: str) -> str:
    return issue_id.lower()


def _link(issue_id: str) -> str:
    return f"[{issue_id}](#{_anchor(issue_id)})"


def _md_inline(text: str) -> str:
    """Collapse a folded YAML block into one Markdown paragraph."""
    return re.sub(r"\s+", " ", str(text)).strip()


def _resources(requests: list[dict[str, Any]]) -> str:
    seen: list[str] = []
    for request in requests:
        if str(request["name"]).startswith("control"):
            continue
        resource = "/" + str(request["path"]).strip("/").split("/")[0]
        if resource not in seen:
            seen.append(resource)
    return ", ".join(f"`{r}`" for r in seen) or "—"


def _by_name(results: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """First result per (group, request name) — confirmations repeat requests."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for result in results["requests"]:
        out.setdefault((result["group"], result["name"]), result)
    return out


def _passes(state: dict[str, Any]) -> list[str]:
    """Every verdict a probe received: its first pass and the confirmations."""
    confirmations = [str(v) for v in state.get("confirmations") or []]
    return confirmations or [str(state.get("verdict", "not run"))]


def _effective(state: dict[str, Any]) -> str:
    """The verdict to count and index: the one every pass agreed on, or not."""
    passes = _passes(state)
    return passes[0] if len(set(passes)) == 1 else INCONSISTENT


def _verdict_text(state: dict[str, Any]) -> str:
    """The verdict as the issue states it, and how firmly it was established.

    A verdict is confirmed only when every pass returned it. Passes that
    disagree are listed, so a one-off response is never reported as settled.
    """
    passes = _passes(state)
    if len(set(passes)) > 1:
        return f"**{INCONSISTENT}** across {len(passes)} passes: {', '.join(passes)}"
    text = VERDICTS.get(passes[0], passes[0])
    return text + (f" (confirmed on {len(passes)} passes)" if len(passes) > 1 else "")


# ----------------------------------------------------------------------
# Per-request evidence
# ----------------------------------------------------------------------


def _observed_line(result: dict[str, Any]) -> str:
    parts = [f"`{result['status']}`"]
    if result.get("content_type"):
        parts.append(f"`{result['content_type'].split(';')[0]}`")
    parts.append(f"{result['size']:,} bytes")
    for check in result["observed"]:
        if check["predicate"] in ("status", "content_type", "body_empty"):
            continue
        name = check["predicate"].replace("_", " ")
        actual = (
            check["actual"]
            if len(check["actual"]) < 140
            else check["actual"][:137] + "…"
        )
        parts.append(f"{name}: {actual}")
    return " · ".join(parts)


def _excerpt(result: dict[str, Any]) -> str:
    """A short body or header excerpt, when it is evidence in itself."""
    text = result.get("excerpt") or ""
    if "text/html" in (result.get("content_type") or ""):
        title = re.search(r"<title>([^<]*)</title>", text)
        ray = result["headers"].get("cf-ray", "?")
        server = result["headers"].get("server", "?")
        return (
            f'HTML page "{title.group(1) if title else "?"}" · Server: {server} · '
            f"CF-RAY: {ray}"
        )
    if result["size"] and result["size"] <= 400:
        return text.strip()
    return ""


def _request_block(
    request: dict[str, Any], result: dict[str, Any] | None, stage: str = "requests"
) -> list[str]:
    standard = request.get("standard") or {}
    name = str(request["name"]).replace("*", "\\*")
    label = f"- *{name}*"
    if stage != "requests":
        label += f" — {stage}, expects `{status_text(request)}`"
    lines = [label, "", "  ```bash"]
    lines.append(f"  {result['curl'] if result else '(not run)'}")
    lines += ["  ```", ""]
    if result is None:
        return lines
    lines.append(f"  Observed: {_observed_line(result)}")
    excerpt = _excerpt(result)
    if excerpt:
        lines += ["", "  ```text", f"  {excerpt}", "  ```"]
    if standard.get("basis") not in (None, "none"):
        verdict = "holds" if result["standard_ok"] else "**fails**"
        rule = standard.get("rule") or describe_block(standard)
        lines += ["", f"  SDMX ({standard['basis']}): {rule} — {verdict}."]
    lines.append("")
    return lines


def _reproduction(
    group: dict[str, Any], evidence: dict[tuple[str, str], dict[str, Any]]
) -> list[str]:
    """Every exchange of a group in the order it ran: setup, requests, teardown."""
    group_id = str(group["id"])
    lines: list[str] = []
    for stage in STAGES:
        for request in group.get(stage) or []:
            result = evidence.get((group_id, str(request["name"])))
            lines += _request_block(request, result, stage)
    return lines


# ----------------------------------------------------------------------
# Sections
# ----------------------------------------------------------------------


def _header(results: dict[str, Any], framing: dict[str, Any]) -> list[str]:
    run = results["run"]
    return [
        f"# {framing.get('title', 'xcore SDMX API — issue report')}",
        "",
        f"**For:** {framing.get('audience', 'the xcore service team')} · "
        f"**Run:** {run['started'].replace('T', ' ').removesuffix('+00:00')} UTC · "
        f"**Instance:** `{run['base_url']}` · "
        f"**Requests sent:** {run['requests_sent']} · "
        f"**Probe commit:** `{run['git_commit']}`",
        "",
        "**Baseline:** SDMX 3.0 — [SDMX-REST v2.0.0]"
        "(https://github.com/sdmx-twg/sdmx-rest/tree/v2.0.0) and [SDMX-JSON 2.0.0]"
        "(https://github.com/sdmx-twg/sdmx-json/tree/2.0.x). `limit`, `offset` and "
        "`sort` post-date that baseline and are judged against SDMX-REST v2.2.0.",
        "",
        _md_inline(framing.get("intro", "")),
        "",
        _md_inline(framing.get("balance", "")),
        "",
    ]


def _summary(
    results: dict[str, Any], manifest: dict[str, Any], headings: dict[str, Any]
) -> list[str]:
    verdicts = {k: _effective(v) for k, v in results["probes"].items()}
    counts = Counter(headings[i][1] for i in verdicts)
    lines = ["## Summary", "", "| Severity | Issues | Meaning |", "|---|---|---|"]
    for severity, meaning in SEVERITIES.items():
        lines.append(f"| **{severity}** | {counts.get(severity, 0)} | {meaning} |")
    skipped = sum(1 for v in verdicts.values() if v == SKIPPED)
    assessed = {k: v for k, v in verdicts.items() if v != SKIPPED}
    total = len(assessed)
    reproduced = sum(1 for v in assessed.values() if v in ("reproduced", "changed"))
    lines += [
        "",
        f"{reproduced} of {total} registered issues reproduced on this run"
        + (
            "; "
            + ", ".join(
                f"{k} {v}"
                for k, v in sorted(assessed.items())
                if v not in ("reproduced", "changed")
            )
            if reproduced < total
            else ""
        )
        + "."
        + (
            f" Not run without a token: {skipped} (`make api-probe-writes`)."
            if skipped
            else ""
        )
        + " Any verdict other than a plain reproduction is re-checked on two "
        "further passes before it is reported.",
        "",
        "### Where to start",
        "",
    ]
    framing = manifest.get("report") or {}
    for theme in framing.get("themes") or []:
        ids = ", ".join(_link(i) for i in theme["ids"])
        lines.append(f"- **{theme['title']}** ({ids}). {_md_inline(theme['text'])}")
    if framing.get("changes"):
        lines += ["", "### What changed", "", _md_inline(framing["changes"])]
    return [*lines, ""]


def _index(
    results: dict[str, Any], manifest: dict[str, Any], headings: dict[str, Any]
) -> list[str]:
    lines = [
        "## Issue index",
        "",
        "| ID | Issue | Severity | Resource | This run |",
        "|---|---|---|---|---|",
    ]
    for probe in _ordered(manifest, headings):
        probe_id = str(probe["id"])
        title, severity = headings[probe_id]
        verdict = _effective(results["probes"].get(probe_id, {}))
        lines.append(
            f"| {_link(probe_id)} | {title} | {severity} | "
            f"{_resources(probe.get('requests') or [])} | {verdict} |"
        )
    return [*lines, ""]


def _ordered(
    manifest: dict[str, Any], headings: dict[str, Any]
) -> list[dict[str, Any]]:
    order = list(SEVERITIES)
    return sorted(
        manifest.get("probes") or [],
        key=lambda p: (order.index(headings[str(p["id"])][1]), str(p["id"])),
    )


def _issue(
    probe: dict[str, Any],
    headings: dict[str, Any],
    results: dict[str, Any],
    evidence: dict[tuple[str, str], dict[str, Any]],
) -> list[str]:
    probe_id = str(probe["id"])
    title, severity = headings[probe_id]
    report = probe.get("report") or {}
    verdict = _verdict_text(results["probes"].get(probe_id, {}))
    lines = [
        f'<a id="{_anchor(probe_id)}"></a>',
        "",
        f"### {probe_id} — {title}",
        "",
        f"**Severity:** {severity} · **Resource:** "
        f"{_resources(probe.get('requests') or [])} · **This run:** {verdict} · "
        f"[register entry]({GITHUB}/docs/api/DEVIATIONS.md#{_anchor(probe_id)})",
        "",
        f"**What happens.** {_md_inline(report.get('summary', ''))}",
        "",
        f"**What the standard requires.** {_md_inline(report.get('requires', ''))}",
    ]
    refs = report.get("refs") or []
    if refs:
        lines += ["", "References: " + " · ".join(f"<{r}>" for r in refs)]
    lines += ["", "**Reproduce.**", "", *_reproduction(probe, evidence)]
    linked = [i for i in results["invariants"] if i.get("deviation") == probe_id]
    for inv in linked:
        state_text = "holds" if inv["holds"] else "**violated**"
        lines += [
            f"**Integrity check {inv['id']}** — {state_text}: {inv['detail']}",
            "",
        ]
    lines += [
        f"**Impact.** {_md_inline(report.get('impact', ''))}",
        "",
        f"**Suggested fix.** {_md_inline(report.get('fix', ''))}",
        "",
    ]
    return lines


def _issues(
    results: dict[str, Any], manifest: dict[str, Any], headings: dict[str, Any]
) -> list[str]:
    evidence = _by_name(results)
    lines = ["## Issues", ""]
    current = ""
    for probe in _ordered(manifest, headings):
        severity = headings[str(probe["id"])][1]
        if severity != current:
            current = severity
            lines += [
                f"## {severity.capitalize()} issues",
                "",
                SEVERITIES[severity],
                "",
            ]
        lines += _issue(probe, headings, results, evidence)
    return lines


def _invariants(results: dict[str, Any]) -> list[str]:
    lines = [
        "## Integrity checks",
        "",
        "Each check compares several responses that a correct service must make "
        "agree, decoding every response against its own `structures` block. None "
        "needs to know the true data, which is what makes them catch silent loss.",
        "",
        "| Check | What is compared | Result | Detail |",
        "|---|---|---|---|",
    ]
    for inv in results["invariants"]:
        result = "holds" if inv["holds"] else f"**violated** ({inv.get('deviation')})"
        detail = inv["detail"].replace("|", "\\|")
        lines.append(f"| {inv['id']} | {inv['title']} | {result} | {detail} |")
    return [*lines, ""]


def _schema(results: dict[str, Any]) -> list[str]:
    lines = [
        "## Schema validation",
        "",
        "Every distinct `2xx` JSON payload of the run was validated against the "
        "normative SDMX-JSON 2.0.0 schemas. These failed:",
        "",
        "| Request | Violation | Count |",
        "|---|---|---|",
    ]
    for finding in results["schema"]:
        request = finding["url"].split("/sdmx", 1)[-1]
        for where, detail in finding["violations"].items():
            message = detail["example"].replace("|", "\\|")
            lines.append(f"| `{request}` | `{where}`: {message} | {detail['count']} |")
    return [*lines, ""]


def _groups_section(
    title: str,
    blurb: str,
    groups: list[dict[str, Any]],
    states: dict[str, Any],
    evidence: dict[tuple[str, str], dict[str, Any]],
) -> list[str]:
    lines = [f"## {title}", "", blurb, ""]
    for group in groups:
        group_id = str(group["id"])
        verdict = states.get(group_id, {}).get("verdict", "not run")
        lines += [
            f'<a id="{_anchor(group_id)}"></a>',
            "",
            f"### {group_id} — {group.get('title', '')} ({verdict})",
            "",
        ]
        if group.get("summary"):
            lines += [_md_inline(group["summary"]), ""]
        if group.get("fix"):
            lines += [f"**Suggested fix.** {_md_inline(group['fix'])}", ""]
        lines += _reproduction(group, evidence)
    return lines


def _latency(results: dict[str, Any]) -> list[str]:
    run = results["run"]
    lines = [
        "## Appendix — run details",
        "",
        f"- Requests sent: {run['requests_sent']}, sequentially, with "
        f"`User-Agent: {run['user_agent']}`.",
        f"- Empty replies retried (D-35): {run['empty_reply_retries']}.",
        f"- Client: {run['curl_version']}. Started {run['started']}, finished "
        f"{run['finished']} (UTC).",
        "- Every request, with its status, headers, size, SHA-256 and a body "
        "excerpt, is in the results file next to this report.",
        "",
        "| Request | p50 (s) | max (s) | Samples |",
        "|---|---|---|---|",
    ]
    for row in results.get("latency") or []:
        samples = ", ".join(f"{s:.2f}" for s in row["samples"])
        lines.append(
            f"| {row['name']} | {row['p50']:.2f} | {row['max']:.2f} | {samples} |"
        )
    return [*lines, ""]


def _asks(manifest: dict[str, Any]) -> list[str]:
    asks = (manifest.get("report") or {}).get("asks") or []
    lines = ["## Not tested — and what would let us test it", ""]
    lines += [f"- {_md_inline(ask)}" for ask in asks]
    return [*lines, ""]


def render(
    results: dict[str, Any],
    manifest: dict[str, Any],
    headings: dict[str, tuple[str, str]],
) -> str:
    """Render the issue report.

    Args:
        results: A results file written by ``run_api_probes.py run``.
        manifest: Parsed ``probes.yaml``.
        headings: Deviation id to ``(title, severity)`` from the register.

    Returns:
        The report as Markdown.
    """
    framing = manifest.get("report") or {}
    evidence = _by_name(results)
    lines = _header(results, framing)
    lines += _summary(results, manifest, headings)
    lines += ["## How to reproduce", "", HOW_TO_REPRODUCE]
    lines += _index(results, manifest, headings)
    lines += _issues(results, manifest, headings)
    lines += _groups_section(
        "Other observations",
        "Problems outside SDMX and HTTP-semantics conformance. No register id, "
        "same evidence standard.",
        manifest.get("observations") or [],
        results.get("observations") or {},
        evidence,
    )
    lines += _invariants(results)
    lines += _schema(results)
    lines += _groups_section(
        "Verified correct",
        "Behaviours this service gets right, re-checked on this run so that a "
        "regression would show. Every assertion below should hold.",
        manifest.get("controls") or [],
        results.get("controls") or {},
        evidence,
    )
    lines += _asks(manifest)
    lines += _latency(results)
    return "\n".join(lines).rstrip() + "\n"
