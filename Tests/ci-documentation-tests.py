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
)
INVALID_PUBLIC_COPY = (
    re.compile(r"The Compatibility page is the official public list", re.I),
    re.compile(r"official[^.]{0,100}(?:single|only|unique) public list", re.I),
    re.compile(r"offizielle[^.]{0,120}einzige öffentliche Liste", re.I),
    re.compile(r"liste publique unique", re.I),
    re.compile(r"jedyną publiczną listą", re.I),
    re.compile(r"jediným veřejným seznamem", re.I),
    re.compile(r"unico elenco pubblico", re.I),
    re.compile(r"\*\*(?:Tested|Supported|Verified)\*\*\s*[—-]\s*\d", re.I),
)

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
        ROOT / name for name in tracked_site_files if name.endswith((".html", ".js"))
    )
    for file in public_paths:
        if not file.exists():
            continue
        source = file.read_text()
        for pattern in INVALID_PUBLIC_COPY:
            if pattern.search(source):
                errors.append(f"{file.relative_to(ROOT)}: known-invalid public compatibility copy: {pattern.pattern}")
    if errors:
        raise AssertionError("\n".join(errors))
    print(
        f"PASS: {len(paths)} tracked Markdown paths and {len(public_paths)} public copy files "
        "checked for links, release references, the documentation standard, and known-invalid compatibility copy",
    )

if __name__ == "__main__":
    main()
