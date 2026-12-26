#!/usr/bin/env python3
"""Validate documentation links, release references and the documentation standard in AGENTS.md.

`--repository PATH` checks links, wording and length in another repository with the same
rules. `--allow REASON` leaves out one wording rule there; reasons are the STANDARD keys.
"""
import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent

PUBLIC_COPY_SOURCES = (
    "README.md",
    "scripts/templates/home-copy.json",
    "scripts/templates/home.html",
    "scripts/templates/download-copy.json",
    "site/metadata.json",
    "scripts/add-guide-links.py",
    "scripts/build-about-pages.py",
    "scripts/build-compatibility-pages.py",
    "scripts/build-guide-pages.py",
    "scripts/normalize-home-ia.py",
    "scripts/generate-llms.py",
)
INVALID_PUBLIC_COPY = (
    # A released part of Terento is not "still being tested", in any site language.
    re.compile(r"\bstill (?:being |in |under )?test(?:ed|ing)?\b", re.I),
    re.compile(r"\bnoch (?:im test|in der test\w*|getestet)\b", re.I),
    re.compile(r"\bencore en (?:phase de )?test", re.I),
    re.compile(r"\bjeszcze (?:testowan\w*|w fazie test\w*)", re.I),
    re.compile(r"\bse ještě testuje|\bve zkušebním provozu", re.I),
    re.compile(r"\bancora in (?:fase di )?(?:test|prova)\b", re.I),
    re.compile(r"\bv?0\.\d+\.\d+-(?:beta|rc)\.\d+|\b(?:terento|installer)\W{1,3}beta\b", re.I),
    re.compile(r"The Compatibility page is the official public list", re.I),
    re.compile(r"official[^.]{0,100}(?:single|only|unique) public list", re.I),
    re.compile(r"offizielle[^.]{0,120}einzige öffentliche Liste", re.I),
    re.compile(r"liste publique unique", re.I),
    re.compile(r"jedyną publiczną listą", re.I),
    re.compile(r"jediným veřejným seznamem", re.I),
    re.compile(r"unico elenco pubblico", re.I),
    re.compile(r"\*\*(?:Tested|Supported|Verified)\*\*\s*[—-]\s*\d", re.I),
)

# Places that name every map provider.
PROVIDER_LISTS = ("README.md", "site/llms.txt", "site/map-styles/index.html", "site/index.html",
                  "legal/web/LEGAL-PAGE-EN.md", "legal/web/PRIVACY-PAGE-EN.md")
# Provider IDs whose maps are not in the public catalog yet. The change that makes a
# provider public takes its ID out of here and adds its name to every place above.
PROVIDERS_NOT_PUBLIC = ()

# The documentation standard in AGENTS.md, as far as wording can show a break of it.
STANDARD = (
    ("product-status", re.compile(
        r"\bterento(?: app| project)? is (?:still )?(?:an? |in )?(?:early |public |private |working )*"
        r"(?:proof[- ]of[- ]concept|poc|prototype|beta|alpha|experiment(?:al)?|test version|hobby|amateur)\b", re.I)),
    ("rollout-status", re.compile(
        r"(?<!that is )\bnot (?:yet |been )*(?:deployed|released|implemented)(?: yet)?\b(?! (?:first|before|without|together|unless|until|when|while|if|by)\b)", re.I)),
    ("owner-note", re.compile(
        r"\bowner(?:'s)? (?:decisions?|requests?|approv\w+|qa|test|accepted|said)?,? ?(?:of |on |from )?20\d\d-\d\d", re.I)),
    ("private-path", re.compile(r"/(?:Users|home)/[a-z][\w.-]*/", re.I)),
    ("personal-email", re.compile(
        r"\b[\w.+-]+@(?!\d+x\.|terento\.app\b|example\.(?:com|org)\b|users\.noreply\.github\.com\b|github\.com\b)[\w-]+\.[a-z]{2,}\b", re.I)),
)
STANDARD_EXEMPT = ("history/", "THIRD_PARTY_NOTICES.md", "AGENTS.md")
# A longer document is split or shortened. Published legal text and release notes only grow.
WORD_LIMIT = 3000
WORD_LIMIT_EXEMPT = ("history/", "site/", "legal/", "RELEASE_NOTES.md", "THIRD_PARTY_NOTICES.md")


def standard_errors(name, source, allowed=()):
    if name.startswith(STANDARD_EXEMPT) or "/Fixtures/" in name:
        return []
    words = len(source.split())
    long = words > WORD_LIMIT and not name.startswith(WORD_LIMIT_EXEMPT)
    flat = source.replace("\n", " ")  # same length, so a phrase across two lines is found at its line
    return ([f"{name}: {words} words, the limit is {WORD_LIMIT}"] if long else []) + [
            f"{name}:{source.count(chr(10), 0, match.start()) + 1}: {reason}: {match.group()}"
            for reason, pattern in STANDARD if reason not in allowed for match in pattern.finditer(flat)]


def copy_errors(name, source):
    return [f"{name}: known-invalid public copy: {pattern.pattern}" for pattern in INVALID_PUBLIC_COPY if pattern.search(source)]


def provider_list_errors(definitions, sources, not_public=PROVIDERS_NOT_PUBLIC):
    providers = re.findall(r'^    id="([a-z0-9-]+)",\s+name="([^"]+)"', definitions, flags=re.M)
    return [f"{name}: map provider {provider} is missing" for name, source in sources.items()
            for provider_id, provider in providers if provider_id not in not_public and provider not in source]


def link_errors(root, name, source):
    errors = []
    for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", source):
        target = target.split("#", 1)[0].split("?", 1)[0]
        if not target or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", target):
            continue
        target = unquote(target.strip("<>"))
        destination = root / "site" / target.lstrip("/") if target.startswith("/") else (root / name).parent / target
        if not destination.exists():
            errors.append(f"{name}: missing local link {target}")
    return errors


def tracked_markdown(root):
    # Tracked source only: caches and downloaded historical clients are not documentation.
    names = subprocess.check_output(["git", "ls-files", "*.md"], cwd=root, text=True).splitlines()
    return [name for name in names if (root / name).exists()]  # a staged cleanup can remove a file


def check_repository(root, allowed):
    errors = []
    for name in tracked_markdown(root):
        source = (root / name).read_text()
        errors.extend(standard_errors(name, source, allowed) + link_errors(root, name, source))
    return errors


def verify_standard():
    for text in ("Terento is a proof of concept.", "Terento is still in public beta.", "The route is not yet\ndeployed.",
                 "Owner decision 2026-01-05", "see /Users/someone/Documents/", "mail someone@gmail.com", "word " * (WORD_LIMIT + 1)):
        assert len(standard_errors("a.md", text)) == 1, text[:60]
    for text in ("Terento is a macOS app.", "It is not released before the API accepts it.", "nothing that is not released",
                 "The USB interface is not released when another app holds it.", "not implemented by this provider",
                 "hello@terento.app", "AppIcon@2x.png", "word " * WORD_LIMIT):
        assert not standard_errors("a.md", text), text[:60]


    for text in ("on Linux, where it is still being tested", "Linux is still in testing", "noch im Test", "encore en test",
                 "jeszcze w fazie testów", "kde se ještě testuje", "ancora in fase di test", "v0.1.0-beta.1 or commit SHA", "Web installer · Beta"):
        assert len(copy_errors("a.html", text)) == 1, text
    assert not copy_errors("a.html", "On Linux, read the Linux guide first. Terento is tested on a watch.")
    definitions = 'A = ProviderDefinition(\n    id="one", name="One",\n)\nB = ProviderDefinition(\n    id="two",\n    name="Two Maps",\n)\n'
    assert provider_list_errors(definitions, {"a.md": "One"}) == ["a.md: map provider Two Maps is missing"]
    assert not provider_list_errors(definitions, {"a.md": "One"}, ("two",))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path)
    parser.add_argument("--allow", action="append", default=[], choices=[reason for reason, _ in STANDARD])
    options = parser.parse_args()
    if options.repository:
        errors = check_repository(options.repository, options.allow)
        if errors:
            raise SystemExit("\n".join(errors))
        return print("PASS: documentation links, wording and length")
    verify_standard()
    current = json.loads((ROOT / "site/updates/macos-arm64.json").read_text())["releaseLabel"].split("-", 1)[-1]
    errors = []
    paths = tracked_markdown(ROOT)
    for name in paths:
        source = (ROOT / name).read_text()
        errors.extend(standard_errors(name, source) + link_errors(ROOT, name, source))
        if not name.startswith("history/") and "/Fixtures/" not in name:
            for label in re.findall(r"\bcurrent\s+((?:beta|rc)\.\d+)\b", source, flags=re.I):
                if label.lower() != current.lower():
                    errors.append(f"{name}: current release reference {label} differs from {current}")

    public_paths = [ROOT / name for name in PUBLIC_COPY_SOURCES]
    tracked_site_files = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "site"], cwd=ROOT,
    ).decode().split("\0")
    public_paths.extend(
        ROOT / name for name in tracked_site_files if name.endswith((".html", ".js", ".txt"))
    )
    public_paths.extend(sorted((ROOT / "scripts/templates").glob("*")))
    public_paths.extend(sorted((ROOT / "legal/web").glob("*.md")))
    public_paths.extend(sorted((ROOT / ".github/ISSUE_TEMPLATE").glob("*.yml")))
    for file in public_paths:
        if not file.exists():
            continue
        errors.extend(copy_errors(file.relative_to(ROOT), file.read_text()))
    definitions = (ROOT / "backend/catalog-api/src/terento_catalog/provider_catalog.py").read_text()
    assert definitions.count("= ProviderDefinition(") == len(re.findall(r'^    id="[a-z0-9-]+",\s+name="', definitions, flags=re.M)) > 0
    errors.extend(provider_list_errors(definitions, {name: (ROOT / name).read_text() for name in PROVIDER_LISTS}))
    if errors:
        raise AssertionError("\n".join(errors))
    print(
        f"PASS: {len(paths)} tracked Markdown paths and {len(public_paths)} public copy files "
        "checked for links, release references, the documentation standard, map provider lists and known-invalid copy",
    )

if __name__ == "__main__":
    main()
