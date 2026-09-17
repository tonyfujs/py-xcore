"""Fetch and verify the Swagger UI subresource-integrity digests.

The published console loads Swagger UI from jsDelivr rather than vendoring it.
That is only safe with a pinned version and an ``integrity`` attribute, so the
digests are committed data — ``cdn.json`` — rather than something the page
trusts the CDN to supply at load time. This script writes and checks them.

Run it by hand whenever the pinned version changes::

    make api-sri          # fetch, digest, rewrite cdn.json
    make api-sri-check    # verify the committed digests, changing nothing

Both need outbound access to cdn.jsdelivr.net. Neither runs during a render:
the page reads the committed digests and nothing else.
"""

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

import httpx

from _render import SCRIPT_NAME, STYLE_NAME, asset_url

#: Smallest plausible size for each asset. A proxy or CDN error page arrives
#: with a 200 and would otherwise be digested as if it were the real thing.
_MIN_BYTES = {SCRIPT_NAME: 500_000, STYLE_NAME: 50_000}

#: A string that must appear in each asset, for the same reason.
_MARKER = {SCRIPT_NAME: b"SwaggerUIBundle", STYLE_NAME: b".swagger-ui"}

_TIMEOUT = 60.0


def digest(content: bytes) -> str:
    """Return the subresource-integrity value for ``content``.

    Args:
        content: The asset bytes exactly as the browser will receive them.

    Returns:
        A ``sha384-`` prefixed, base64-encoded digest.
    """
    return "sha384-" + base64.b64encode(hashlib.sha384(content).digest()).decode(
        "ascii"
    )


def _validated(response: httpx.Response, url: str, name: str) -> bytes:
    """Return the response body, having checked it is really the asset.

    Raises:
        ValueError: If the body is too small or lacks its marker.
    """
    response.raise_for_status()
    content = response.content
    if len(content) < _MIN_BYTES[name]:
        raise ValueError(
            f"{url} returned {len(content)} bytes, expected at least "
            f"{_MIN_BYTES[name]}; this is not the asset"
        )
    if _MARKER[name] not in content:
        raise ValueError(
            f"{url} does not contain {_MARKER[name]!r}; this is not {name}"
        )
    return content


def fetch(version: str, name: str, *, client: httpx.Client | None = None) -> bytes:
    """Download one pinned asset and sanity-check it.

    Args:
        version: The pinned ``swagger-ui-dist`` version.
        name: The asset filename.
        client: HTTP client to use. Defaults to a short-lived one; the tests
            pass an ``httpx.MockTransport`` client so the size and marker
            guards can be exercised without the network, the same way
            ``SdmxClient`` takes ``http_client``.

    Returns:
        The asset bytes.

    Raises:
        ValueError: If the response is too small or lacks its marker, which is
            what an error page served with a 200 looks like.
    """
    url = asset_url(version, name)
    if client is not None:
        return _validated(client.get(url), url, name)
    with httpx.Client(timeout=_TIMEOUT, follow_redirects=True) as owned:
        return _validated(owned.get(url), url, name)


def main(
    argv: list[str] | None = None,
    *,
    client: httpx.Client | None = None,
) -> int:
    """Refresh or verify ``cdn.json``.

    Args:
        argv: Command-line arguments, for testing. Defaults to ``sys.argv``.
        client: HTTP client to use, passed through to ``fetch``.

    Returns:
        A process exit status: ``0`` on success, ``1`` if ``--check`` found a
        mismatch. ``--check`` never writes to ``cdn.json``.
    """
    parser = argparse.ArgumentParser(description="Swagger UI integrity digests")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the committed digests and change nothing",
    )
    args = parser.parse_args(argv)

    path = Path(__file__).resolve().parent / "cdn.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    version = data["version"]
    fresh = {
        name: digest(fetch(version, name, client=client))
        for name in (SCRIPT_NAME, STYLE_NAME)
    }

    if args.check:
        stale = {
            name: (data["integrity"].get(name), value)
            for name, value in fresh.items()
            if data["integrity"].get(name) != value
        }
        if stale:
            for name, (committed, actual) in stale.items():
                print(
                    f"MISMATCH {name}\n  committed: {committed}\n  actual:    {actual}"
                )
            print(f"\nswagger-ui-dist {version} no longer matches {path}.")
            return 1
        print(f"OK — swagger-ui-dist {version} matches {path}")
        return 0

    data["integrity"] = fresh
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path} for swagger-ui-dist {version}")
    for name, value in fresh.items():
        print(f"  {name}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
