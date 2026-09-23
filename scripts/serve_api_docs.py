"""Serve the as-built OpenAPI description in ``docs/api`` with Swagger UI.

``make api-docs`` runs this. It does two things: fetch the Swagger UI assets on
first use, then serve ``docs/api/`` over loopback so the viewer and the
description are same-origin and the browser will load the YAML.

The assets are fetched rather than committed. They are 1.7 MB of minified
third-party JavaScript, and the viewer is useless without a network anyway --
the API it calls is remote -- so a one-time download costs nothing real. The
version is pinned and every file is checked against a recorded SHA-256, so a
moved tag or a corrupted download fails loudly instead of serving surprise
JavaScript.

Swagger UI 5.x is required, not merely preferred: OpenAPI 3.1 support landed in
5.0, and docs/api/openapi.yaml uses 3.1-only constructs (``info.summary``,
``license.identifier``, ``type: 'null'``, ``examples:`` arrays).
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import mimetypes
import socket
import sys
import webbrowser
from pathlib import Path
from typing import Any, Final

import httpx

#: Pinned Swagger UI release. Bump this and the digests below together; the
#: digests are what make the bump reviewable.
SWAGGER_UI_VERSION: Final[str] = "5.32.15"

#: Upstream dist directory for that tag. raw.githubusercontent.com is used
#: because the usual CDNs (jsdelivr, unpkg) and the npm registry are blocked on
#: World Bank networks, while GitHub is reachable.
ASSET_BASE_URL: Final[str] = (
    f"https://raw.githubusercontent.com/swagger-api/swagger-ui/v{SWAGGER_UI_VERSION}/dist"
)

#: Filename -> SHA-256 of the file at :data:`SWAGGER_UI_VERSION`.
ASSET_DIGESTS: Final[dict[str, str]] = {
    "swagger-ui.css": (
        "d7f39f764aa18c7b47dd05b9af5613e373e4ac0f3557c2693d52d0abc2464d76"
    ),
    "swagger-ui-bundle.js": (
        "a7e344f2770b2f07527ce828e0951626983b8f2dcdb7a826689c0232023f995b"
    ),
}

REPO_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
API_DIR: Final[Path] = REPO_ROOT / "docs" / "api"
VENDOR_DIR: Final[Path] = API_DIR / "viewer" / "vendor"

DEFAULT_HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8080
DOWNLOAD_TIMEOUT: Final[float] = 120.0


def _sha256(payload: bytes) -> str:
    """Return the hex SHA-256 digest of ``payload``."""
    return hashlib.sha256(payload).hexdigest()


def _is_current(path: Path, expected_digest: str) -> bool:
    """Report whether ``path`` already holds the expected bytes."""
    return path.is_file() and _sha256(path.read_bytes()) == expected_digest


def ensure_assets(vendor_dir: Path = VENDOR_DIR) -> bool:
    """Make sure the pinned Swagger UI assets are present under ``vendor_dir``.

    Files already present with the right digest are left alone, so only the
    first run downloads anything.

    Args:
        vendor_dir: Directory the assets are cached in. Created if missing.

    Returns:
        ``True`` if anything was downloaded, ``False`` if the cache was current.

    Raises:
        RuntimeError: If a download does not match its recorded SHA-256.
        httpx.HTTPError: If the download itself fails.
    """
    missing = {
        name: digest
        for name, digest in ASSET_DIGESTS.items()
        if not _is_current(vendor_dir / name, digest)
    }
    if not missing:
        return False

    vendor_dir.mkdir(parents=True, exist_ok=True)
    print(f"Fetching Swagger UI {SWAGGER_UI_VERSION} into {vendor_dir}")

    with httpx.Client(timeout=DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
        for name, expected in missing.items():
            response = client.get(f"{ASSET_BASE_URL}/{name}")
            response.raise_for_status()
            actual = _sha256(response.content)
            if actual != expected:
                raise RuntimeError(
                    f"{name} does not match the pinned checksum for Swagger UI "
                    f"{SWAGGER_UI_VERSION}.\n"
                    f"  expected {expected}\n"
                    f"  actual   {actual}\n"
                    "Refusing to serve it. If you deliberately bumped the "
                    "version, update ASSET_DIGESTS in this script."
                )
            (vendor_dir / name).write_bytes(response.content)
            print(f"  {name} ({len(response.content):,} bytes)")

    return True


def _handler_for(directory: Path) -> type[http.server.SimpleHTTPRequestHandler]:
    """Build a request handler rooted at ``directory``.

    Args:
        directory: Directory to serve. Served as-is; nothing is written.

    Returns:
        A handler class bound to that directory.
    """

    class _ApiDocsHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(directory), **kwargs)

        def end_headers(self) -> None:
            # Edits to openapi.yaml should show up on a plain reload.
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    return _ApiDocsHandler


def serve(host: str, port: int, directory: Path, *, open_browser: bool = True) -> None:
    """Serve ``directory`` over HTTP until interrupted.

    Args:
        host: Interface to bind. Loopback by default; this is a local dev
            viewer and has no business listening on a routable address.
        port: TCP port to bind.
        directory: Directory to serve.
        open_browser: Whether to open the viewer in the default browser.

    Raises:
        OSError: If the port cannot be bound.
    """
    # Python maps no MIME type to .yaml, so the description would be served as
    # application/octet-stream. Swagger UI copes either way, but naming the type
    # keeps the browser's network pane readable. guess_type() falls back to the
    # mimetypes registry, so registering here is enough.
    mimetypes.add_type("text/yaml", ".yaml")
    mimetypes.add_type("text/yaml", ".yml")

    url = f"http://{host}:{port}/viewer/"
    with http.server.ThreadingHTTPServer(
        (host, port), _handler_for(directory)
    ) as httpd:
        print(f"\nSwagger UI on {url}")
        print("The spec describes the upstream xcore service, not this package.")
        print("Press Ctrl-C to stop.\n")
        if open_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``make api-docs``.

    Args:
        argv: Argument list, defaulting to ``sys.argv[1:]``.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"port to bind (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"interface to bind (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="do not open a browser window",
    )
    parser.add_argument(
        "--fetch-only",
        action="store_true",
        help="download the Swagger UI assets and exit without serving",
    )
    args = parser.parse_args(argv)

    try:
        downloaded = ensure_assets()
    except (RuntimeError, httpx.HTTPError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not downloaded:
        print(f"Swagger UI {SWAGGER_UI_VERSION} already cached in {VENDOR_DIR}")
    if args.fetch_only:
        return 0

    try:
        serve(
            args.host,
            args.port,
            API_DIR,
            open_browser=not args.no_browser,
        )
    except OSError as exc:
        if isinstance(exc, socket.error) and exc.errno in {48, 98, 10048}:
            print(
                f"error: port {args.port} is already in use. "
                f"Try `make api-docs PORT=...` or run this script with --port.",
                file=sys.stderr,
            )
            return 1
        raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
