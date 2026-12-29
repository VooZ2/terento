#!/usr/bin/env python3
"""Verify that the live site serves the sitemap, pages, scripts and styles of this revision."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://terento.app"
METADATA_PATH = ROOT / "site" / "metadata.json"
SITEMAP_PATH = ROOT / "site" / "sitemap.xml"


def page_matches(expected: bytes, live: bytes) -> bool:
    """Compare exact HTML, undoing only observed Cloudflare email rewrites.

    Every decoded href must already occur in the expected source. Other edge
    injections, changed content and unexpected decoder shapes still fail closed.
    """
    # Cloudflare may strip the <!--email_off--> markers it honours.
    unmarked = expected.replace(b"<!--email_off-->", b"").replace(b"<!--/email_off-->", b"")
    if live in (expected, unmarked):
        return True
    restored = 0

    def restore_href(match: re.Match[bytes]) -> bytes:
        nonlocal restored
        try:
            encoded = bytes.fromhex(match.group(1).decode("ascii"))
            decoded = bytes(value ^ encoded[0] for value in encoded[1:])
        except (ValueError, IndexError):
            return match.group(0)
        href = b'href="mailto:' + decoded + b'"'
        if not decoded or href not in expected:
            return match.group(0)
        restored += 1
        return href

    normalized = re.sub(
        rb'href="/cdn-cgi/l/email-protection#([0-9a-fA-F]+)"',
        restore_href, live,
    )
    def restore_text(match: re.Match[bytes]) -> bytes:
        nonlocal restored
        try:
            encoded = bytes.fromhex(match.group(1).decode("ascii"))
            decoded = bytes(value ^ encoded[0] for value in encoded[1:])
        except (ValueError, IndexError):
            return match.group(0)
        if not decoded or decoded not in expected:
            return match.group(0)
        restored += 1
        return decoded

    normalized = re.sub(
        rb'<span class="__cf_email__" data-cfemail="([0-9a-fA-F]+)">'
        rb'\[email&#160;protected\]</span>', restore_text, normalized,
    )
    if not restored:
        return False
    # Match the observed decoder before </body> or the shell translation data.
    # Do not discard arbitrary script tags or normalize other HTML differences.
    normalized, decoder_count = re.subn(
        rb'<script data-cfasync="false" src="/cdn-cgi/scripts/5c5dd728/'
        rb'cloudflare-static/email-decode\.min\.js"></script>'
        rb'(?=</body>|<script type="application/json" id="shell-translations">)',
        b'', normalized,
    )
    return decoder_count == 1 and normalized == expected


def load_http():
    spec = importlib.util.spec_from_file_location("terento_ci_http", ROOT / "scripts" / "ci_http.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load CI HTTP helper")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fetch(http, label: str, url: str) -> bytes:
    code, body = http.request(
        label,
        ["--fail", "--connect-timeout", "5", "--max-time", "20", url],
    )
    if code:
        raise RuntimeError(f"{label} failed with transport/status code {code}")
    return body


def page_files(html: str) -> list[str]:
    """The site's own scripts and styles that a page loads, with their version."""
    return re.findall(r'(?:src|href)="(/[^"?]+\.(?:css|js)(?:\?[^"]*)?)"', html)


def verify(http) -> int:
    """Compare the sitemap, every page in site/metadata.json and the files they load."""
    if fetch(http, "live sitemap", f"{BASE_URL}/sitemap.xml") != SITEMAP_PATH.read_bytes():
        raise RuntimeError("live sitemap differs from the tested sitemap")
    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    files = set()
    for page in metadata["pages"]:
        url = f"{BASE_URL}{page['path']}"
        if not page_matches((ROOT / page["file"]).read_bytes(), fetch(http, "live public page", url)):
            raise RuntimeError(f"live page differs from the tested public page: {url}")
        files.update(page_files((ROOT / page["file"]).read_text(encoding="utf-8")))
    for file in sorted(files):
        # An edge cache can hold old content under the version a new page names.
        url = f"{BASE_URL}{file}"
        if fetch(http, "live page file", url) != (ROOT / "site" / file.split("?")[0].lstrip("/")).read_bytes():
            raise RuntimeError(f"live file differs from the tested file, give it a new version: {url}")
    for page in metadata.get("externalPages", []):
        # Served by another service on this host (the web installer): it must
        # answer and name itself as canonical.
        url = f"{BASE_URL}{page['path']}"
        canonical = f'<link rel="canonical" href="{url}">'.encode()
        if canonical not in fetch(http, "live external public page", url):
            raise RuntimeError(f"live external page does not name itself canonical: {url}")
    return len(metadata["pages"]) + len(metadata.get("externalPages", []))


def main() -> int:
    try:
        checked = verify(load_http())
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(f"live public-site verification failed: {error}", file=sys.stderr)
        return 1
    print(f"Live sitemap and {checked} public page(s) with their scripts and styles match the tested output.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
