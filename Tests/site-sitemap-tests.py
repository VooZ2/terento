#!/usr/bin/env python3
"""Regression tests for the sitemap, its page dates and the live site check."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sitemap = load("terento_generate_sitemap", "scripts/generate-sitemap.py")
live_site = load("terento_verify_live_site", "scripts/verify-live-site.py")


def test_live_page_cloudflare_email_equivalence() -> None:
    email = b'hello&#64;terento.app?subject=Terento%20installation%20issue'
    expected = b'<body><a href="mailto:' + email + b'">Support</a>  </body>'
    decoder = (b'<script data-cfasync="false" src="/cdn-cgi/scripts/5c5dd728/'
               b'cloudflare-static/email-decode.min.js"></script>')
    assert live_site.page_matches(expected, expected)
    marked = expected.replace(b'<a ', b'<!--email_off--><a ').replace(b'</a>', b'</a><!--/email_off-->')
    assert live_site.page_matches(marked, marked)
    assert live_site.page_matches(marked, expected)
    assert not live_site.page_matches(marked, expected.replace(b'Support', b'Wrong'))
    for key in (1, 14, 255):
        encoded = bytes([key] + [value ^ key for value in email]).hex().encode()
        live = expected.replace(b'mailto:' + email, b'/cdn-cgi/l/email-protection#' + encoded)
        live = live.replace(b'</body>', decoder + b'</body>')
        assert live_site.page_matches(expected, live)
        visible_email = b'hello@terento.app'
        text_encoded = bytes([key] + [value ^ key for value in visible_email]).hex().encode()
        protected_text = b'<span class="__cf_email__" data-cfemail="' + text_encoded + b'">[email&#160;protected]</span>'
        email_expected = expected.replace(b'Support', visible_email)
        email_live = live.replace(b'Support', protected_text)
        assert live_site.page_matches(email_expected, email_live)
        translations = b'<script type="application/json" id="shell-translations">{}</script>'
        assert live_site.page_matches(
            email_expected.replace(b'</body>', translations + b'</body>'),
            email_live.replace(decoder, decoder + translations),
        )
        assert not live_site.page_matches(email_expected, email_live.replace(text_encoded, b'0'))
        assert not live_site.page_matches(email_expected, email_live.replace(b'__cf_email__', b'unknown'))
        assert not live_site.page_matches(email_expected, email_live.replace(b'</body>', b'wrong</body>'))
        assert not live_site.page_matches(expected, live.replace(b'Support', b'Wrong release'))
        assert not live_site.page_matches(expected, live.replace(decoder, b''))
        assert not live_site.page_matches(expected, live.replace(decoder, decoder + decoder))
        assert not live_site.page_matches(expected, live.replace(b'/cdn-cgi/scripts/', b'https://evil.test/'))
        assert not live_site.page_matches(expected, live.replace(b'</body>', b'<script>bad()</script></body>'))
        assert not live_site.page_matches(expected, live.replace(encoded, b'0'))
        changed = bytes([key] + [value ^ key for value in b'wrong@example.test']).hex().encode()
        assert not live_site.page_matches(expected, live.replace(encoded, changed))
    assert not live_site.page_matches(expected, expected.replace(b'</body>', decoder + b'</body>'))
    assert not live_site.page_matches(b'<body>build35</body>', b'<body>build34</body>')


def test_live_site_compares_every_page() -> None:
    metadata = json.loads((ROOT / "site/metadata.json").read_text(encoding="utf-8"))
    base = "https://terento.app"
    good = {f"{base}/sitemap.xml": (ROOT / "site/sitemap.xml").read_bytes()}
    good.update({base + page["path"]: (ROOT / page["file"]).read_bytes() for page in metadata["pages"]})
    files = {file for page in metadata["pages"]
             for file in live_site.page_files((ROOT / page["file"]).read_text(encoding="utf-8"))}
    script = next(file for file in files if file.startswith("/map-styles/map-styles.js?v="))
    assert any(file.startswith("/styles.css?v=") for file in files)
    good.update({base + file: (ROOT / "site" / file.split("?")[0][1:]).read_bytes() for file in files})
    good.update({base + page["path"]: f'<link rel="canonical" href="{base}{page["path"]}">'.encode()
                 for page in metadata["externalPages"]})
    assert f"{base}/legal/" in good and f"{base}/privacy/" in good and f"{base}/de/install/" in good

    def run(changes: dict[str, bytes], code: int = 0) -> int:
        class Http:
            @staticmethod
            def request(label: str, arguments: list[str]) -> tuple[int, bytes]:
                return code, {**good, **changes}[arguments[-1]]

        original = live_site.load_http
        try:
            live_site.load_http = lambda: Http
            return live_site.main()
        finally:
            live_site.load_http = original

    assert run({}) == 0
    assert run({}, code=75) == 1
    # A stale page or script is found even when the sitemap did not change.
    for path in ("/sitemap.xml", "/", "/legal/", "/it/compatibility/", script):
        assert run({base + path: good[base + path] + b"stale"}) == 1, path
    assert run({f"{base}/de/install/": good[f"{base}/install/"]}) == 1


def test_sitemap_contract() -> None:
    manifest = sitemap.build_manifest()
    rendered = sitemap.render_sitemap(manifest)
    assert rendered == (ROOT / "site/sitemap.xml").read_text(encoding="utf-8")
    indexable = [page for page in manifest["pages"] if page["indexable"]]
    assert len(indexable) == 60
    # The web installer (another service on this host): listed with its reviewed lastmod.
    external = [page for page in indexable if page.get("external")]
    assert [page["path"] for page in external] == ["/install/", "/de/install/", "/fr/install/", "/pl/install/", "/cs/install/", "/it/install/"]
    assert all("file" not in page and page["lastmod"] for page in external)
    assert "<loc>https://terento.app/de/install/</loc>" in rendered
    entry = {"path": "/install/", "locale": "en", "title": "T", "description": "D", "lastmod": "2026-11-02"}
    for bad in ({**entry, "file": "site/x.html"}, {**entry, "path": "/install"}, {**entry, "lastmod": "soon"}, {**entry, "path": "/"}):
        try:
            sitemap.validate_external_page(bad, [*json.loads((ROOT / "site/metadata.json").read_text())["pages"], bad])
        except ValueError:
            pass
        else:
            raise AssertionError(f"external page accepted: {bad}")
    assert all(page.get("lastmod") or page.get("lastmodOmittedReason") ==
               "uncommitted content has no reliable Git date" for page in indexable)
    assert "https://terento.app/legal/" not in rendered
    assert "https://terento.app/privacy/" not in rendered
    assert all("?" not in page["url"] and "#" not in page["url"] for page in indexable)
    assert "Sitemap: https://terento.app/sitemap.xml" in (ROOT / "site/robots.txt").read_text()

    source = (ROOT / "site/index.html").read_text(encoding="utf-8")
    fingerprint, _ = sitemap.content_fingerprint(source)
    noisy = "<!-- ignored comment -->" + source.replace('class="site-header"', 'class="different-layout"', 1)
    noisy = noisy.replace("?v=20260912-bbbike-types-v1", "?v=unrelated-cache-version")
    assert sitemap.content_fingerprint(noisy)[0] == fingerprint
    assert sitemap.content_fingerprint(source.replace("Install free maps on your Garmin device", "Install free maps on any Garmin device", 1))[0] != fingerprint
    assert sitemap.content_fingerprint(source.replace("softwareVersion", "softwareVersionChanged", 1))[0] != fingerprint

    compatibility = (ROOT / "site/compatibility/index.html").read_text(encoding="utf-8")
    technical_timestamp = re.sub(r'"generatedAt":"[^"]+"', '"generatedAt":"2099-01-01T00:00:00Z"', compatibility, count=1)
    assert sitemap.content_fingerprint(technical_timestamp)[0] == sitemap.content_fingerprint(compatibility)[0]
    changed_snapshot, replacements = re.subn(
        r'("successfulInstallations":)(\d+)',
        lambda match: f'{match.group(1)}{int(match.group(2)) + 1}',
        compatibility,
        count=1,
    )
    assert replacements == 1
    assert sitemap.content_fingerprint(changed_snapshot)[0] != sitemap.content_fingerprint(compatibility)[0]


def test_sitemap_reproducibility_from_clean_git_history() -> None:
    with tempfile.TemporaryDirectory(prefix="terento-sitemap-clean-") as temporary:
        checkout = Path(temporary) / "checkout"
        shutil.copytree(ROOT / "site", checkout / "site")

        def git(*arguments: str, date: str | None = None) -> None:
            environment = dict(os.environ)
            if date:
                environment["GIT_AUTHOR_DATE"] = f"{date}T12:00:00Z"
                environment["GIT_COMMITTER_DATE"] = f"{date}T12:00:00Z"
            subprocess.run(["git", *arguments], cwd=checkout, env=environment, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        git("init", "-q")
        git("config", "user.email", "seo-tests@example.invalid")
        git("config", "user.name", "SEO tests")
        git("add", "site")
        git("commit", "-qm", "baseline", date="2026-01-01")

        old_root = sitemap.ROOT
        old_config = sitemap.CONFIG_PATH
        old_sitemap = sitemap.SITEMAP_PATH
        try:
            sitemap.ROOT = checkout
            sitemap.CONFIG_PATH = checkout / "site/metadata.json"
            sitemap.SITEMAP_PATH = checkout / "site/sitemap.xml"

            def render_and_write() -> dict[str, object]:
                manifest = sitemap.build_manifest()
                rendered = sitemap.render_sitemap(manifest)
                sitemap.SITEMAP_PATH.write_text(rendered, encoding="utf-8")
                assert sitemap.render_sitemap(sitemap.build_manifest()) == rendered
                return manifest

            baseline = render_and_write()
            baseline_dates = {page["path"]: page.get("lastmod") for page in baseline["pages"]}
            git("add", "site/sitemap.xml")
            git("commit", "-qm", "generated baseline sitemap", date="2026-01-01")

            home_path = checkout / "site/index.html"
            home_path.write_text(home_path.read_text(encoding="utf-8").replace(
                "Install free maps on your Garmin device", "Install free maps on any Garmin device", 1), encoding="utf-8")
            git("add", "site/index.html")
            git("commit", "-qm", "meaningful home content", date="2026-01-02")
            home_change = render_and_write()
            assert home_change["pages"][0]["lastmod"] == "2026-01-02"
            assert home_change["pages"][1]["lastmod"] == baseline_dates["/de/"]
            git("add", "site/sitemap.xml")
            git("commit", "-qm", "generated changed sitemap", date="2026-01-02")

            home_path.write_text(home_path.read_text(encoding="utf-8").replace(
                "<body>", '<body class="formatting-only">', 1), encoding="utf-8")
            git("add", "site/index.html")
            git("commit", "-qm", "layout-only change", date="2026-01-03")
            formatting_change = render_and_write()
            assert formatting_change["pages"][0]["lastmod"] == "2026-01-02"

            compatibility_path = checkout / "site/compatibility/index.html"
            compatibility_path.write_text(re.sub(
                r'"generatedAt":"[^"]+"', '"generatedAt":"2099-01-01T00:00:00Z"',
                compatibility_path.read_text(encoding="utf-8"), count=1), encoding="utf-8")
            git("add", "site/compatibility/index.html")
            git("commit", "-qm", "technical timestamp only", date="2026-01-04")
            timestamp_change = render_and_write()
            compatibility_dates = {page["path"]: page.get("lastmod") for page in timestamp_change["pages"]}
            assert compatibility_dates["/compatibility/"] == baseline_dates["/compatibility/"]

            changed_compatibility, replacements = re.subn(
                r'("successfulInstallations":)(\d+)',
                lambda match: f'{match.group(1)}{int(match.group(2)) + 1}',
                compatibility_path.read_text(encoding="utf-8"),
                count=1,
            )
            assert replacements == 1
            compatibility_path.write_text(changed_compatibility, encoding="utf-8")
            git("add", "site/compatibility/index.html")
            git("commit", "-qm", "meaningful snapshot change", date="2026-01-05")
            snapshot_change = render_and_write()
            assert snapshot_change["pages"][[page["path"] for page in snapshot_change["pages"]].index("/compatibility/")]["lastmod"] == "2026-01-05"
            assert snapshot_change["pages"][0]["lastmod"] == "2026-01-02"
            stable = sitemap.SITEMAP_PATH.read_bytes()
            assert sitemap.render_sitemap(sitemap.build_manifest()).encode("utf-8") == stable
        finally:
            sitemap.ROOT = old_root
            sitemap.CONFIG_PATH = old_config
            sitemap.SITEMAP_PATH = old_sitemap


if __name__ == "__main__":
    test_live_page_cloudflare_email_equivalence()
    test_live_site_compares_every_page()
    test_sitemap_contract()
    test_sitemap_reproducibility_from_clean_git_history()
    print("Sitemap and live site check tests passed.")
