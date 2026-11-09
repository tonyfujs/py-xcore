"""Profile the as-built xcore API description for one published environment.

Every Posit Connect content item renders this same ``openapi.yaml``. What
differs between them arrives as Connect environment variables and is applied
here: the server the console points at, the page title, and a banner naming the
environment and the limits of the evidence behind the document.

Nothing in this module reads a file or the environment, so each transformation
can be tested without rendering the site. See ``index.qmd`` for the caller.
"""

import copy
import re
from collections.abc import Callable, Mapping
from typing import Any

#: Page the published register lands on, relative to the console page.
DEVIATIONS_PAGE = "deviations.html"

#: The register link ``openapi.yaml`` carries for readers of the repository.
#: It resolves for someone browsing ``docs/api/`` and nowhere else, so the
#: published page rewrites it.
_REPO_REGISTER_LINK = "](./DEVIATIONS.md)"

#: A ``D-nn`` citation in prose. Every prose citation in the description is
#: written inside a code span; the bare form appears only in
#: ``x-sdmx-deviation`` lists, which are machine-readable and are what
#: ``tests/test_openapi_contract.py::TestDeviationRegister`` parses. Requiring
#: the backticks is what keeps those lists intact.
#:
#: The lookaround skips a citation that is already the text of a link, which
#: makes the rewrite idempotent — profiling an already-profiled description
#: would otherwise nest one link inside another.
_CITATION = re.compile(r"(?<!\[)`(D-\d{2})`(?!\])")

#: Keys whose string values are prose written for a reader. Restricting the
#: rewrite to these is the second guard on the extension lists above.
_PROSE_KEYS = frozenset({"description", "summary"})

#: Added to the banner when the page can execute writes: unlike the probe
#: tooling, a browser has no sandbox guard in front of the service.
_WRITES_LIVE_WARNING = (
    "**Write operations on this page are live.** With a token in Authorize, "
    "Execute on a POST, PUT or DELETE changes data on this environment. The "
    "page has none of the sandbox guard the probe tooling applies."
)

#: Stated on every published page regardless of environment. The QA instance
#: holds test data (MILLED_RICE was annotated ``NonProductionDataflow=true``
#: when first probed); without this, a reader has no way to tell a verified
#: claim from an unverified one.
_EVIDENCE_CAVEAT = (
    "This description is **as-built** — reconstructed from probe requests "
    "against the QA instance, the only instance it was ever verified against. "
    "The probes are read-only, except for a few writes (2026-11-09) confined "
    "to the sandbox agency `PYXCORE_TEST`, which created nothing. The QA data "
    "is test data: `TN1:MILLED_RICE(1.0)` was annotated "
    "`NonProductionDataflow=true` when first probed, and the two `WB.DEC` "
    "dataflows are test loads, so anything that depends on production data is "
    "unverified. Re-check against the service you are targeting before "
    "reporting any of this as a product defect."
)


def deviation_anchor(deviation_id: str) -> str:
    """Return the published page anchor for a deviation id.

    Args:
        deviation_id: An id of the form ``D-nn``.

    Returns:
        The anchor, without its leading ``#``.
    """
    return deviation_id.lower()


def link_citations(text: str) -> str:
    """Turn every ``D-nn`` code span into a link to the published register.

    Args:
        text: Prose that may cite deviation ids.

    Returns:
        The same prose with each citation wrapped in a markdown link. Swagger
        UI renders markdown in descriptions, so the reader reaches the register
        entry from the operation that suffers it.
    """
    return _CITATION.sub(
        lambda match: (
            f"[`{match.group(1)}`]"
            f"({DEVIATIONS_PAGE}#{deviation_anchor(match.group(1))})"
        ),
        text,
    )


def _rewrite_prose(node: object, rewrite: Callable[[str], str]) -> None:
    """Apply ``rewrite`` to every prose string in ``node``, in place."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _PROSE_KEYS and isinstance(value, str):
                node[key] = rewrite(value)
            else:
                _rewrite_prose(value, rewrite)
    elif isinstance(node, list):
        for item in node:
            _rewrite_prose(item, rewrite)


def effective_base_url(spec: dict[str, Any], base_url: str | None) -> str:
    """Return the service URL this deployment targets.

    Args:
        spec: The parsed ``openapi.yaml``.
        base_url: Value of ``XCORE_BASE_URL``, or ``None`` when it is unset.

    Returns:
        ``base_url`` when set, otherwise the server declared in the
        description. Every published page resolves the environment through
        this, so the console and the register cannot disagree about which
        service they describe.
    """
    if base_url:
        return base_url
    declared: str = spec["servers"][0]["url"]
    return declared


def try_it_out_switches(environ: Mapping[str, str]) -> tuple[bool, bool]:
    """Return whether the page may execute reads, and writes, from Connect's variables.

    Writes need both ``XCORE_TRY_IT_OUT`` and ``XCORE_TRY_IT_OUT_WRITES``:
    a page whose reads are off never sends a write (spec §5.3).

    Args:
        environ: The process environment, or any mapping standing in for it.

    Returns:
        ``(reads, writes)``.
    """

    def on(name: str) -> bool:
        return environ.get(name, "").strip().lower() == "true"

    reads = on("XCORE_TRY_IT_OUT")
    return reads, reads and on("XCORE_TRY_IT_OUT_WRITES")


def environment_banner(
    base_url: str, label: str | None, *, writes_live: bool = False
) -> str:
    """Return the markdown blockquote that heads every published page.

    Shared by the console and the register rather than belonging to either:
    a reader who follows a ``D-nn`` link lands on the register directly, and
    would otherwise be told neither which environment this is nor how far the
    evidence behind it goes.

    Args:
        base_url: The service this deployment targets, from
            ``effective_base_url``.
        label: Value of ``XCORE_ENV_LABEL``, e.g. ``"QA"``. When ``None`` the
            environment is simply not named.
        writes_live: Whether the page can execute write operations, from
            ``try_it_out_switches``. When true the banner says so, so a reader
            of either page knows that Execute changes data.

    Returns:
        A markdown blockquote, suitable both for ``info.description`` and for
        printing at the top of a page.
    """
    where = f"the **{label}** environment" if label else "this environment"
    lines = [f"This documentation describes {where}: `{base_url}`.", ""]
    if writes_live:
        lines += [_WRITES_LIVE_WARNING, ""]
    lines.append(_EVIDENCE_CAVEAT)
    return "\n".join(f"> {line}".rstrip() for line in lines)


def profile(
    spec: dict[str, Any],
    *,
    base_url: str | None,
    label: str | None,
    writes_live: bool = False,
) -> dict[str, Any]:
    """Return a copy of ``spec`` prepared for one published environment.

    Args:
        spec: The parsed ``openapi.yaml``. Not modified.
        base_url: Value of ``XCORE_BASE_URL``. When ``None`` the server already
            declared in the description is kept, and the banner names it.
        label: Value of ``XCORE_ENV_LABEL``, e.g. ``"QA"``. When ``None`` the
            title and banner simply omit it.
        writes_live: Whether the page can execute write operations. Passed to
            ``environment_banner``, so the console carries the same warning as
            the register page.

    Returns:
        A new description with the server, title, banner and register links
        resolved for this environment.
    """
    profiled: dict[str, Any] = copy.deepcopy(spec)
    info = profiled["info"]

    # Resolve before overwriting: with no XCORE_BASE_URL the effective URL is
    # the one the description already declares.
    effective_url = effective_base_url(profiled, base_url)
    if base_url or label:
        # Rebuilt when *either* value is set. Keying this on base_url alone left
        # a label-only deployment titled "(staging)" while its server block
        # still read "QA instance." - the page contradicting itself.
        profiled["servers"] = [
            {
                "url": effective_url,
                "description": (
                    f"{label} instance."
                    if label
                    else "Set by XCORE_BASE_URL at deploy time."
                ),
            }
        ]

    if label:
        info["title"] = f"{info['title']} ({label})"

    info["description"] = info["description"].replace(
        _REPO_REGISTER_LINK, f"]({DEVIATIONS_PAGE})"
    )
    _rewrite_prose(profiled, link_citations)

    info["description"] = (
        f"{environment_banner(effective_url, label, writes_live=writes_live)}"
        f"\n\n{info['description']}"
    )
    return profiled
