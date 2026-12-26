#!/usr/bin/env python3
"""Select the minimum safe Terento test suites for changed repository paths."""

from __future__ import annotations

import json
import sys
from pathlib import PurePosixPath


ALL_SUITES = ("site", "app", "native", "backend", "release", "shared", "ci")
# Fallback for repository automation that the macOS app and native core never
# read: every other suite still runs, the long macOS app/native suites do not.
NON_MAC_FALLBACK = ("site", "backend", "release", "shared", "ci")

# Markdown documents that suite tests read as contracts. Other Markdown only
# needs the always-selected shared and CI documentation checks.
DOCUMENT_SUITES = {
    "README.md": ("release", "site"),
    "RELEASE_NOTES.md": ("release",),
    "THIRD_PARTY_NOTICES.md": ("release",),
    "VERSIONING.md": ("release",),
    "Packaging/README.md": ("release",),
    "Packaging/NativeDependencies/README.md": ("release",),
    "contracts/README.md": ("backend",),
    # Owns the backend and Admin statistics semantics. No Swift source, app
    # test or native test reads it (MapEngine.swift only names it in comments).
    "contracts/STATISTICS_CONTRACT.md": ("backend",),
    "site-deploy/README.md": ("site",),
}

# Repository files outside a suite's own prefix whose only CI readers are the
# listed suites. Each entry is checked against the runners in
# Tests/test-suites.json by Tests/ci-test-selection-tests.py.
PATH_SUITES = {
    "Tests/backend-python-runtime.sh": ("app", "native", "backend", "release", "ci"),
    # Run by Tests/run-ci-workflow-contract-tests.sh (and by the separate
    # deploy-catalog-api.yml workflow, which has its own path trigger).
    "Tests/admin-access-boundary-tests.py": ("ci",),
    # Loaded only by Tests/admin-access-boundary-tests.py and
    # deploy-catalog-api.yml.
    "scripts/infra/check-admin-boundary.py": ("ci",),
}

# Shared contract data, first matching prefix wins. Files not listed here are
# fixtures that Swift tests decode, so they select every suite. Schema and
# server changes are checked against the retained event fixtures on
# Linux; the macOS suites run when the app side changes.
CONTRACT_SUITES = (
    # Published client list for the live catalog monitor, and the dated
    # hardware gate decisions checked by Tests/release-documentation-tests.cjs.
    ("contracts/released-catalog-clients.json", ("release",)),
    ("contracts/release-hardware-gates.json", ("release",)),
    # Map style previews: catalog API tests and the Map styles pages.
    ("contracts/map-preview-", ("site", "backend")),
    ("contracts/fixtures/map-preview-", ("site", "backend")),
    # Read by the catalog API tests only.
    ("contracts/fixtures/web-installer-", ("backend",)),
    ("contracts/fixtures/device-display-labels.json", ("backend",)),
    ("contracts/fixtures/compatibility-event.", ("backend",)),
    ("contracts/fixtures/app-funnel-event.", ("backend",)),
    ("contracts/fixtures/support-report.", ("backend",)),
    ("contracts/compatibility-event.schema.json", ("backend",)),
    ("contracts/app-funnel-event.schema.json", ("backend",)),
    ("contracts/support-report.schema.json", ("backend",)),
    ("contracts/map-event.schema.json", ("backend",)),
    ("contracts/device-catalog.schema.json", ("backend",)),
    ("contracts/installation-policy.schema.json", ("backend",)),
    ("contracts/map-catalog.schema.json", ("site", "backend")),
)

# Packaging files that only the release suite reads. Everything else under
# Packaging/ takes part in building the app or its bundled native libraries.
RELEASE_ONLY_PACKAGING = {
    "Packaging/release-candidate.json",
    "Packaging/release.sh",
    "Packaging/validate-live-map-catalog.sh",
    "Packaging/validate-released-map-catalog.sh",
    "Packaging/verify-github-release-source.py",
    "Packaging/verify-release-test-isolation.py",
}

# The one view source a native runner reads; native runners compile every
# TerentoCore source except Views/.
CORE_VIEWS = "app/TerentoCore/Sources/TerentoPoC/Views/"
NATIVE_VIEWS = {CORE_VIEWS + "ConnectScreen.swift"}


def select_suites(paths: list[str]) -> list[str]:
    if not paths:
        return list(ALL_SUITES)

    selected = {"shared", "ci"}
    for raw_path in paths:
        path = PurePosixPath(raw_path.strip().replace("\\", "/"))
        text = path.as_posix().removeprefix("./")
        if not text:
            continue

        if text.endswith(".md") and "fixtures" not in {part.lower() for part in path.parts}:
            selected.update(DOCUMENT_SUITES.get(text, ()))
            if text.startswith("legal/"):
                selected.update(("site", "release"))
            if text.startswith("brand/"):
                selected.add("shared")
            continue

        if text in PATH_SUITES:
            selected.update(PATH_SUITES[text])
            continue

        if text == "Tests/test-suites.json":
            # The inventory check rejects a missing or unassigned runner, and a
            # new or changed macOS runner selects its suite by its own path.
            selected.update(NON_MAC_FALLBACK)
            continue
        if text.startswith("Tests/"):
            stem = path.name.removeprefix("run-")
            if stem.startswith(("ci-", "select-test-suites")):
                selected.add("ci")
                continue
            suite = next((item for item in ALL_SUITES if stem.startswith(item + "-")), None)
            if suite:
                selected.add(suite)
                continue
            # The macOS runners read only app-, native- and shared runtime files.
            if path.suffix in {".py", ".cjs"}:
                selected.update(NON_MAC_FALLBACK)
                continue
            return list(ALL_SUITES)
        if text in {".github/workflows/deploy-catalog-api.yml", ".github/workflows/reusable-catalog-api-quality.yml"}:
            selected.add("backend")
            continue
        if text in {".github/workflows/deploy-site.yml", ".github/indexnow/site-state.json"}:
            selected.add("site")
            continue
        contract_suites = next((suites for prefix, suites in CONTRACT_SUITES if text.startswith(prefix)), None)
        if contract_suites:
            selected.update(contract_suites)
            continue
        if text == ".github/workflows/swift-ci.yml" or text.startswith("contracts/"):
            return list(ALL_SUITES)
        if text.startswith(".github/"):
            selected.update(NON_MAC_FALLBACK)
            continue
        if text.startswith("site-deploy/"):
            selected.add("site")
            continue
        if text in RELEASE_ONLY_PACKAGING:
            selected.add("release")
            continue
        if text.startswith("Packaging/"):
            selected.update(("app", "release"))
            if path.name != "verify-release-label.sh" and not text.startswith("Packaging/AppStore/"):
                selected.add("native")
            continue
        if text.startswith("backend/catalog-api/"):
            selected.add("backend")
            continue
        if text.startswith("site/"):
            selected.add("site")
            if text.startswith(("site/updates/", "site/releases/")):
                selected.add("release")
            continue
        if text.startswith("ci_scripts/"):
            # Read only by Xcode Cloud, which runs them itself.
            selected.add("ci")
            continue
        if text.startswith("scripts/"):
            if "brand" in text:
                # A changed app token file selects the app suite by its own path.
                selected.add("site")
            elif any(
                token in text
                for token in (
                    "guide", "site", "public", "structured", "release", "about", "home",
                    "sitemap", "indexnow",
                )
            ):
                selected.update(("site", "release"))
            else:
                selected.update(NON_MAC_FALLBACK)
            continue
        if text == "app/TerentoCore/Tests/run-release-map-catalog-contract-gate-tests.sh":
            selected.add("release")
            continue
        if text.startswith("app/TerentoCore/Tests/run-app-") or (
            text.startswith(CORE_VIEWS) and text not in NATIVE_VIEWS
        ):
            selected.add("app")
            continue
        if text.startswith("app/TerentoCore/Tests/run-native-"):
            selected.add("native")
            continue
        if text.startswith("app/TerentoCore/"):
            selected.update(("app", "native"))
            continue
        if text.startswith("app/") or text.startswith("Terento.xcodeproj/"):
            selected.add("app")
            continue
        if text.startswith("brand/logo/"):
            selected.update(("site", "app", "release"))
            continue
        if text.startswith("brand/"):
            # Site, Admin and app outputs are generated from the tokens; the
            # shared suite rejects stale outputs, and a changed app token file
            # selects the app suite by its own path.
            selected.update(("site", "backend"))
            continue
        if text.startswith("internal/") or text.endswith(".md"):
            selected.add("release")
            continue
        if text in {"AGENTS.md", ".gitattributes", ".gitignore", "LICENSE"}:
            selected.add("release")
            continue
        return list(ALL_SUITES)

    return [suite for suite in ALL_SUITES if suite in selected]


def main() -> int:
    arguments = sys.argv[1:]
    as_json = False
    if arguments and arguments[0] == "--json":
        as_json = True
        arguments = arguments[1:]
    if arguments == ["--stdin"]:
        arguments = [line for line in sys.stdin.read().splitlines() if line.strip()]
    selected = select_suites(arguments)
    print(json.dumps(selected) if as_json else "\n".join(selected))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
