"""Build the published pages from the profiled description.

``index.qmd`` and ``deviations.qmd`` are deliberately thin. Everything with a
decision in it lives here, where it is importable and can be tested without a
Quarto render — which matters, because a mistake in this layer does not fail the
build, it quietly publishes a wrong page.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: Where the pinned Swagger UI assets are served from.
_CDN_TEMPLATE = "https://cdn.jsdelivr.net/npm/swagger-ui-dist@{version}/{name}"

#: Asset filenames, and the keys used in ``cdn.json``.
SCRIPT_NAME = "swagger-ui-bundle.js"
STYLE_NAME = "swagger-ui.css"


def asset_url(version: str, name: str) -> str:
    """Return the CDN URL of one pinned Swagger UI asset.

    Args:
        version: The pinned ``swagger-ui-dist`` version.
        name: An asset filename, e.g. ``SCRIPT_NAME``.

    Returns:
        The absolute URL the published page loads, and that ``_sri.py``
        digests. Both go through here so they cannot disagree.
    """
    return _CDN_TEMPLATE.format(version=version, name=name)


#: Methods Swagger UI may send from the page when only reads are switched on.
READ_SUBMIT_METHODS: tuple[str, ...] = ("get",)

#: Methods it may send when writes are switched on too (spec §5.3).
ALL_SUBMIT_METHODS: tuple[str, ...] = ("get", "post", "put", "patch", "delete")

#: Characters that would end the raw-HTML block or the ``<script>`` element
#: early if they survived into the inlined payload. Both are legal only inside
#: JSON string literals, so replacing them everywhere cannot corrupt the
#: structure — and both escapes are valid JSON.
_PAYLOAD_ESCAPES = {"<": "\\u003c", "`": "\\u0060"}

#: A register entry heading: ``### D-nn — <summary> · <severity>``.
_REGISTER_HEADING = re.compile(r"^### (D-\d{2}) — .*$")

#: The Swagger UI bootstrap. It carries no interpolation on purpose: the
#: description is full of ``$ref`` and backticks, so every varying value is
#: handed over as a JSON payload in the document instead of being formatted
#: into this string.
_BOOTSTRAP = """<script>
  window.addEventListener("load", function () {
    var readJson = function (id) {
      return JSON.parse(document.getElementById(id).textContent);
    };
    SwaggerUIBundle(Object.assign(
      { spec: readJson("openapi-spec") },
      readJson("swagger-ui-config")
    ));
  });
</script>"""


@dataclass(frozen=True)
class CdnAssets:
    """Pinned Swagger UI assets and their subresource-integrity digests."""

    version: str
    script_integrity: str
    style_integrity: str

    @property
    def script_url(self) -> str:
        """URL of the pinned Swagger UI bundle."""
        return asset_url(self.version, SCRIPT_NAME)

    @property
    def style_url(self) -> str:
        """URL of the pinned Swagger UI stylesheet."""
        return asset_url(self.version, STYLE_NAME)


def _digest(integrity: dict[str, Any], name: str, path: Path) -> str:
    """Return one integrity digest, or explain how to produce it.

    Raises:
        RuntimeError: If the digest is absent or empty.
    """
    value = integrity.get(name)
    if not isinstance(value, str) or not value:
        raise RuntimeError(
            f"{path} carries no integrity digest for {name}. The page is not "
            "rendered without one: Swagger UI is loaded from a CDN, and "
            "without `integrity` a tampered response would execute in every "
            "reader's browser. Run `make api-sri` on a machine that can reach "
            "cdn.jsdelivr.net, and commit the result."
        )
    return value


def load_cdn_assets(path: Path) -> CdnAssets:
    """Read the pinned asset version and digests from ``cdn.json``.

    Args:
        path: Location of ``cdn.json``.

    Returns:
        The pinned assets.

    Raises:
        RuntimeError: If the file is malformed, or a digest is missing — see
            ``_digest``. Failing closed is deliberate.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        # The docstring promises RuntimeError for a malformed file; a truncated
        # cdn.json would otherwise escape as JSONDecodeError and bypass it.
        raise RuntimeError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"{path} is not a JSON object")
    version = data.get("version")
    integrity = data.get("integrity")
    if not isinstance(version, str) or not version:
        raise RuntimeError(f"{path} has no pinned `version`")
    if not isinstance(integrity, dict):
        raise RuntimeError(f"{path} has no `integrity` object")
    return CdnAssets(
        version=version,
        script_integrity=_digest(integrity, SCRIPT_NAME, path),
        style_integrity=_digest(integrity, STYLE_NAME, path),
    )


def inline_payload(value: Any) -> str:
    """Serialise ``value`` for embedding in a raw HTML block.

    Args:
        value: Any JSON-serialisable object.

    Returns:
        JSON in which no ``<`` or backtick survives literally, so the payload
        can neither close the ``<script>`` element nor the pandoc raw block.
    """
    payload = json.dumps(value, ensure_ascii=False)
    for char, escape in _PAYLOAD_ESCAPES.items():
        payload = payload.replace(char, escape)
    return payload


def swagger_ui_block(
    spec: dict[str, Any],
    assets: CdnAssets,
    *,
    try_it_out: bool,
    try_it_out_writes: bool = False,
) -> str:
    """Return the pandoc raw-HTML block that draws the API console.

    Args:
        spec: The profiled description.
        assets: Pinned CDN assets and their integrity digests.
        try_it_out: Whether to offer the "Try it out" control. Off unless the
            service is known to send CORS headers — without them every request
            fails with an opaque "Failed to fetch". ``supportedSubmitMethods``
            is always present: emptied when this is off, so the control cannot
            be reached at all, and otherwise listing only the methods allowed.
        try_it_out_writes: Whether write operations get Execute too. Ignored
            unless ``try_it_out``: a page whose reads are off never sends
            writes.

    Returns:
        Markdown containing a ``{=html}`` block, ready to print from a
        ``output: asis`` cell.
    """
    config: dict[str, Any] = {
        "dom_id": "#swagger-ui",
        "deepLinking": True,
        "filter": True,
        "displayRequestDuration": True,
        "tryItOutEnabled": try_it_out,
    }
    if not try_it_out:
        methods: tuple[str, ...] = ()
    elif try_it_out_writes:
        methods = ALL_SUBMIT_METHODS
    else:
        methods = READ_SUBMIT_METHODS
    config["supportedSubmitMethods"] = list(methods)
    config["persistAuthorization"] = False

    parts = [
        "```{=html}",
        f'<link rel="stylesheet" href="{assets.style_url}"',
        f'      integrity="{assets.style_integrity}" crossorigin="anonymous">',
        f'<script src="{assets.script_url}"',
        f'        integrity="{assets.script_integrity}"',
        '        crossorigin="anonymous"></script>',
        '<script type="application/json" id="openapi-spec">',
        inline_payload(spec),
        "</script>",
        '<script type="application/json" id="swagger-ui-config">',
        inline_payload(config),
        "</script>",
        '<div id="swagger-ui"></div>',
        _BOOTSTRAP,
        "```",
    ]
    return "\n".join(parts)


def anchored_register(markdown: str) -> str:
    """Return the deviation register with a stable anchor on every entry.

    ``openapi.yaml``'s citations link to ``deviations.html#d-nn``, so the
    anchors have to be predictable. Quarto slugifies a whole heading, which
    would turn ``### D-11 — `attributes` fails open … · data-loss`` into
    something no link can guess, so an explicit pandoc heading attribute is
    appended here instead.

    The register file itself is never modified: adding ``{#d-11}`` to a heading
    on disk would break the ``### D-nn — <summary> · <severity>`` parse in
    ``tests/test_openapi_contract.py::TestDeviationRegister``.

    Args:
        markdown: The contents of ``DEVIATIONS.md``.

    Returns:
        The same document with anchors added and the leading level-1 heading
        dropped, since the page's own title already carries it.
    """
    out: list[str] = []
    in_fence = False
    title_dropped = False
    for line in markdown.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        if not in_fence:
            match = _REGISTER_HEADING.match(line)
            if match:
                out.append(f"{line} {{#{match.group(1).lower()}}}")
                continue
            if not title_dropped and line.startswith("# "):
                title_dropped = True
                continue
        out.append(line)
    return "\n".join(out)
