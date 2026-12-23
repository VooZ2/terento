#!/usr/bin/env python3
"""Static contract for the AppStore build configuration (App Store plan, stage 1).

The macOS CI job builds the configuration and inspects the signed bundle
(Packaging/AppStore/verify-app-store-build.sh). This test runs anywhere and
checks the sources that decide that bundle: entitlements, Xcode settings,
container migration manifests, that update and donation code is compiled out
of the AppStore configuration but still present in the DMG configuration, and
that the AppStore configuration sends diagnostics only after an explicit
opt-in and a support report only when the person sends it after a failure.
"""

from __future__ import annotations

import plistlib
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "Terento.xcodeproj" / "project.pbxproj"
APP_STORE_DIR = ROOT / "Packaging" / "AppStore"
SWIFT_SOURCES = ROOT / "app" / "TerentoCore" / "Sources" / "TerentoPoC"

APP_ENTITLEMENTS = {
    "com.apple.security.app-sandbox": True,
    "com.apple.security.device.usb": True,
    "com.apple.security.files.user-selected.read-write": True,
    "com.apple.security.network.client": True,
}
HELPER_ENTITLEMENTS = {
    "com.apple.security.app-sandbox": True,
    "com.apple.security.inherit": True,
}
# Plan section 1a: migrate these DMG items unchanged; mixed JSON files are copied
# whole because the manifest cannot filter file content.
MIGRATED_ITEMS = [
    ".device-key-secret",
    "devices",
    "failed-install-recovery.json",
    "MutationEvidence",
    "installation-evidence.json",
    "update-evidence.json",
    "map-statistics-events.json",
]
NOT_MIGRATED = [
    "app-funnel-events.json",
    "compatibility-status.json",
    "DeviceAssets",
    "support-report-unsent.json",
]
# The App Store build sends a support report only when the person sends the
# one shown after a failed installation, so the endpoint is not listed here.
FORBIDDEN_IN_APP_STORE = [
    "updates/macos-arm64.json",
    "buymeacoffee",
]
DMG_ONLY = {"RELEASE", "TERENTO_BUNDLED_MTP"}
APP_STORE_ONLY = DMG_ONLY | {"TERENTO_APP_STORE"}
# Settings in which the AppStore target configuration may differ from Release.
APP_STORE_DIFFERENCES = {
    "CODE_SIGN_ENTITLEMENTS",
    "CODE_SIGN_IDENTITY",
    "ENABLE_HARDENED_RUNTIME",
    "SWIFT_ACTIVE_COMPILATION_CONDITIONS",
    "TERENTO_APP_STORE_SANDBOX",
    "TERENTO_CONTAINER_MIGRATION_MANIFEST",
}


def load_plist(path: Path):
    with path.open("rb") as handle:
        return plistlib.load(handle)


def configurations(project: str) -> dict[str, list[dict[str, str]]]:
    """Map configuration name to the parsed settings of each such block."""
    found: dict[str, list[dict[str, str]]] = {}
    pattern = re.compile(
        r"^\t\t[0-9A-Fa-f]{24} /\* (\w+) \*/ = \{\n\t\t\tisa = XCBuildConfiguration;\n"
        r"\t\t\tbuildSettings = \{\n(.*?)\n\t\t\t\};\n\t\t\tname = (\w+);",
        re.M | re.S,
    )
    for match in pattern.finditer(project):
        comment, body, name = match.groups()
        assert comment == name, f"configuration comment {comment} differs from name {name}"
        settings: dict[str, str] = {}
        for setting in re.finditer(r"^\t\t\t\t(\w+) = (\(.*?\)|[^;]*);", body, re.M | re.S):
            settings[setting.group(1)] = re.sub(r"\s+", " ", setting.group(2)).strip()
        found.setdefault(name, []).append(settings)
    return found


def target_configuration(project: str, name: str) -> dict[str, str]:
    blocks = [block for block in configurations(project)[name] if "PRODUCT_BUNDLE_IDENTIFIER" in block]
    assert len(blocks) == 1, f"expected one target configuration named {name}"
    return blocks[0]


def condition_is_true(expression: str, defined: set[str]) -> bool:
    python = re.sub(r"\b(canImport|os|arch|compiler|swift|targetEnvironment)\([^)]*\)", "False", expression)
    python = python.replace("&&", " and ").replace("||", " or ")
    python = re.sub(r"!(?!=)", " not ", python)
    python = re.sub(
        r"\b[A-Za-z_]\w*\b",
        lambda token: token.group(0)
        if token.group(0) in {"and", "or", "not", "False", "True"}
        else str(token.group(0) in defined),
        python,
    )
    return bool(eval(python, {"__builtins__": {}}, {}))  # noqa: S307 - sanitized boolean only


def active_source(text: str, defined: set[str]) -> str:
    """Swift source with inactive #if branches removed."""
    stack: list[tuple[bool, bool]] = []  # (branch active, some branch taken)
    active_lines: list[str] = []
    for line in text.splitlines():
        directive = re.match(r"\s*#(if|elseif|else|endif)\b(.*)", line)
        enclosing = all(active for active, _ in stack)
        if directive:
            kind, expression = directive.group(1), directive.group(2).strip()
            if kind == "if":
                value = condition_is_true(expression, defined)
                stack.append((value, value))
            elif kind == "elseif":
                _, taken = stack.pop()
                value = not taken and condition_is_true(expression, defined)
                stack.append((value, taken or value))
            elif kind == "else":
                _, taken = stack.pop()
                stack.append((not taken, True))
            else:
                stack.pop()
            continue
        if enclosing:
            active_lines.append(line)
    assert not stack, "unbalanced #if"
    return "\n".join(active_lines)


class AppStoreConfigurationContract(unittest.TestCase):
    def setUp(self) -> None:
        self.project = PROJECT.read_text(encoding="utf-8")

    def test_entitlements_are_exact(self) -> None:
        self.assertEqual(load_plist(ROOT / "app/Terento/Terento-AppStore.entitlements"), APP_ENTITLEMENTS)
        self.assertEqual(
            load_plist(ROOT / "app/Terento/TerentoFinishingWorker-AppStore.entitlements"), HELPER_ENTITLEMENTS
        )
        # The DMG/GitHub build keeps its empty entitlements.
        self.assertEqual(load_plist(ROOT / "app/Terento/Terento.entitlements"), {})

    def test_app_store_configuration_mirrors_release(self) -> None:
        release = target_configuration(self.project, "Release")
        app_store = target_configuration(self.project, "AppStore")
        for key in sorted(set(release) | set(app_store)):
            if key not in APP_STORE_DIFFERENCES:
                self.assertEqual(app_store.get(key), release.get(key), f"AppStore must match Release for {key}")
        self.assertEqual(app_store["CODE_SIGN_ENTITLEMENTS"], '"app/Terento/Terento-AppStore.entitlements"')
        self.assertIn("TERENTO_APP_STORE", app_store["SWIFT_ACTIVE_COMPILATION_CONDITIONS"].strip('"').split())
        self.assertEqual(app_store["TERENTO_APP_STORE_SANDBOX"], "YES")
        self.assertEqual(app_store["CODE_SIGN_INJECT_BASE_ENTITLEMENTS"], "NO")
        self.assertEqual(app_store["PRODUCT_BUNDLE_IDENTIFIER"], "app.terento.mac")
        self.assertEqual(app_store["TERENTO_CONTAINER_MIGRATION_MANIFEST"], '""')
        self.assertEqual(len(configurations(self.project)["AppStore"]), 2, "project and target need AppStore")
        for list_name in ('PBXProject "Terento"', 'PBXNativeTarget "Terento"'):
            configuration_list = re.search(
                r"/\* Build configuration list for " + re.escape(list_name) + r" \*/ = \{(.*?)\};",
                self.project,
                re.S,
            )
            self.assertIsNotNone(configuration_list)
            self.assertIn("/* AppStore */", configuration_list.group(1))

    def test_dmg_configurations_are_unchanged(self) -> None:
        for name in ("Debug", "Release"):
            settings = target_configuration(self.project, name)
            self.assertEqual(settings["CODE_SIGN_ENTITLEMENTS"], "app/Terento/Terento.entitlements")
            self.assertNotIn("TERENTO_APP_STORE", settings["SWIFT_ACTIVE_COMPILATION_CONDITIONS"])
            self.assertNotIn("TERENTO_APP_STORE_SANDBOX", settings)
        release_config = (ROOT / "Packaging/release-config.sh").read_text(encoding="utf-8")
        self.assertIn('RELEASE_CONFIGURATION="Release"', release_config)
        self.assertIn('RELEASE_ENTITLEMENTS="app/Terento/Terento.entitlements"', release_config)

    def test_helper_phase_runs_last_and_only_for_app_store(self) -> None:
        phases = re.search(r"buildPhases = \((.*?)\);", self.project, re.S).group(1)
        names = re.findall(r"/\* (.*?) \*/", phases)
        self.assertEqual(names[-2:], ["Frameworks", "Embed App Store sandbox helper"])
        script = (APP_STORE_DIR / "embed-sandbox-helper.sh").read_text(encoding="utf-8")
        self.assertIn('if [ "${TERENTO_APP_STORE_SANDBOX:-NO}" != "YES" ]; then\n    exit 0\nfi', script)
        self.assertIn('helper_name="TerentoFinishingWorker"', script)
        self.assertIn('[ "${ACTION:-build}" = "install" ]', script)
        worker = (SWIFT_SOURCES / "Installation/MTPMapInstallationTransport.swift").read_text(encoding="utf-8")
        self.assertIn('static let sandboxHelperName = "TerentoFinishingWorker"', worker)

    def test_production_migration_lists_exact_dmg_items(self) -> None:
        manifest = load_plist(APP_STORE_DIR / "container-migration.plist")
        self.assertEqual(set(manifest), {"Move"})
        self.assertEqual(manifest["Move"], [f"${{ApplicationSupport}}/Terento/{item}" for item in MIGRATED_ITEMS])
        for item in NOT_MIGRATED:
            self.assertFalse(any(item in path for path in manifest["Move"]), item)

    def test_local_test_migration_never_reads_real_data(self) -> None:
        manifest = load_plist(APP_STORE_DIR / "container-migration.sandboxtest.plist")
        self.assertEqual(set(manifest), {"Move"})
        self.assertEqual(
            manifest["Move"],
            [
                [
                    f"${{ApplicationSupport}}/TerentoSandboxTestSeed/{item}",
                    f"${{ApplicationSupport}}/Terento/{item}",
                ]
                for item in MIGRATED_ITEMS
            ],
        )
        script = (APP_STORE_DIR / "build-local-sandbox-test.sh").read_text(encoding="utf-8")
        self.assertIn('test_bundle_id="app.terento.mac.sandboxtest"', script)
        self.assertIn('PRODUCT_BUNDLE_IDENTIFIER="$test_bundle_id"', script)
        self.assertIn('TERENTO_CONTAINER_MIGRATION_MANIFEST="$test_manifest"', script)
        self.assertNotIn("container-migration.plist\"", script.replace("Resources/container-migration.plist", ""))
        # The output folder is fixed: an override could point the build and
        # the printed cleanup command at the real DMG data.
        self.assertIn('output="$HOME/TerentoSandboxTest"', script)
        self.assertNotIn("TERENTO_SANDBOX_TEST_OUTPUT", script)
        # A symbolic link at the output, seed or container is refused before
        # any write, and the output is a new folder on every run.
        guard = script.index('for path in "$output" "$seed" "$container"; do')
        self.assertIn('[ ! -L "$path" ] || die', script[guard:guard + 200])
        first_write = min(script.index('rm -rf "$seed"'), script.index('mkdir -m 700 "$seed"'), script.index('rm -rf "$output"'))
        self.assertLess(guard, first_write)
        self.assertNotIn("mkdir -p", script)
        fresh = script.index('rm -rf "$output"\nmkdir -m 700 "$output"\n')
        self.assertLess(fresh, script.index("xcodebuild \\"))

    def test_local_test_refuses_paths_that_reach_real_data(self) -> None:
        """Runs the script's path checks (they run before the macOS check)."""
        script = APP_STORE_DIR / "build-local-sandbox-test.sh"

        def run(layout) -> str:
            with tempfile.TemporaryDirectory() as home_name:
                home = Path(home_name)
                support = home / "Library" / "Application Support"
                (support / "Terento").mkdir(parents=True)
                (support / "Terento" / "devices").write_text("real", encoding="utf-8")
                layout(home, support)
                result = subprocess.run(["sh", str(script)], env={**os.environ, "HOME": str(home)},
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual((support / "Terento" / "devices").read_text(encoding="utf-8"), "real")
                self.assertNotEqual(result.returncode, 0)
                return result.stderr

        def nothing(home: Path, support: Path) -> None:
            pass

        def containers_into_real_data(home: Path, support: Path) -> None:
            (home / "Library" / "Containers").symlink_to(support / "Terento")
            (support / "Terento" / "app.terento.mac.sandboxtest").mkdir()

        def output_link(home: Path, support: Path) -> None:
            (home / "TerentoSandboxTest").symlink_to(support / "Terento")

        def output_holds_real_data(home: Path, support: Path) -> None:
            moved = home / "TerentoSandboxTest" / "data"
            moved.mkdir(parents=True)
            (support / "Terento" / "devices").rename(moved / "devices")
            (support / "Terento").rmdir()
            (support / "Terento").symlink_to(moved)

        def other_support_folder(home: Path, support: Path) -> None:
            elsewhere = home / "elsewhere"
            elsewhere.mkdir()
            (support / "TerentoSandboxTestSeed").mkdir()
            (home / "Library" / "Containers").symlink_to(elsewhere)

        self.assertIn("leads into the real Terento data", run(containers_into_real_data))
        self.assertIn("is a symbolic link", run(output_link))
        self.assertIn("contains the real Terento data", run(output_holds_real_data))
        # APFS ignores case, so paths are compared in lower case.
        self.assertIn("tr '[:upper:]' '[:lower:]'", script.read_text(encoding="utf-8"))
        # Safe layouts pass the checks; on macOS the script would go on to build.
        if os.uname().sysname != "Darwin":
            for layout in (nothing, other_support_folder):
                self.assertIn("Run this on macOS", run(layout), layout.__name__)

    def test_testflight_script_checks_the_package_before_uploading(self) -> None:
        script = (APP_STORE_DIR / "archive-for-testflight.sh").read_text(encoding="utf-8")
        self.assertIn("-configuration AppStore", script)
        self.assertIn('. "$repo_root/Packaging/release-config.sh"', script)
        self.assertIn("<string>app-store-connect</string>", script)
        self.assertIn("<key>destination</key>\n    <string>export</string>", script)
        # Xcode's own upload with the signed-in Apple ID: no API key or
        # password in the script, and only after every package check.
        self.assertNotRegex(script, r"altool|notarytool|--upload|apiKey|authenticationKey")
        upload = script.index('-exportOptionsPlist "$upload_options"')
        self.assertLess(script.index('print("PASS: app and helper entitlements are exact")'), upload)
        self.assertEqual(script.count("-exportArchive"), 2)
        self.assertIn('output="$HOME/TerentoAppStoreArchive"', script)
        # The exported package, not only the archive, is checked.
        checks = script.index('/usr/sbin/pkgutil --expand-full "$pkg" "$check"')
        for needle in ('embedded.provisionprofile', 'container-migration.plist',
                       '"$output/helper-entitlements.plist"',
                       "TerentoFinishingWorker-AppStore.entitlements"):
            self.assertGreater(script.index(needle, checks), checks, needle)
        self.assertTrue(os.access(APP_STORE_DIR / "archive-for-testflight.sh", os.X_OK))
        # A repeat upload keeps the Release build number as its first part.
        self.assertIn('build_override="CURRENT_PROJECT_VERSION=$release_build.$sequence"', script)
        self.assertIn("    $build_override \\\n    archive", script)
        self.assertIn("Print :ITSAppUsesNonExemptEncryption", script[checks:])
        # Only the AppStore build phase adds the key; the DMG Info.plist stays as it is.
        embed = (APP_STORE_DIR / "embed-sandbox-helper.sh").read_text(encoding="utf-8")
        self.assertIn('"Add :ITSAppUsesNonExemptEncryption bool false"', embed)
        self.assertLess(embed.index('!= "YES" ]; then\n    exit 0'), embed.index('"Add :ITSAppUsesNonExemptEncryption'))
        self.assertNotIn("ITSAppUsesNonExemptEncryption", (ROOT / "app" / "Terento" / "Info.plist").read_text(encoding="utf-8"))

    def test_testflight_script_refuses_a_local_release_label(self) -> None:
        # Owner 2026-11-22: a -local, "development" or empty label never reaches
        # App Store Connect. The label comes from the archived app, never from
        # the environment, and is checked before the first export and upload.
        script = (APP_STORE_DIR / "archive-for-testflight.sh").read_text(encoding="utf-8")
        self.assertNotIn("TERENTO_RELEASE_LABEL", script)
        read_archive = script.index(
            "archived_label=\"$(/usr/libexec/PlistBuddy -c 'Print :TerentoReleaseLabel' \"$archived_app/Contents/Info.plist\"")
        self.assertGreater(read_archive, script.index('archived_app="$archive/Products/Applications/Terento.app"'))
        refuse_archive = script.index('refuse_unpublishable_label "$archived_label"')
        self.assertLess(read_archive, refuse_archive)
        self.assertLess(refuse_archive, script.index("-exportArchive"))
        checks = script.index('/usr/sbin/pkgutil --expand-full "$pkg" "$check"')
        refuse_package = script.index('refuse_unpublishable_label "$package_label"')
        self.assertLess(checks, refuse_package)
        self.assertLess(refuse_package, script.index('-exportOptionsPlist "$upload_options"'))
        self.assertIn('[ "$package_label" = "$archived_label" ] || die', script)
        # The rule itself, run with real labels.
        start = script.index("die() {")
        die = script[start:script.index("}\n", start) + 2]
        start = script.index("refuse_unpublishable_label() {")
        refuse = script[start:script.index("\n}\n", start) + 3]
        for label, allowed in (("", False), ("development", False), ("1.3.0-local", False),
                               ("1.3.0-local.2", False), ("1.3.0", True), ("1.3.1", True)):
            result = subprocess.run(["sh", "-c", f'{die}{refuse}refuse_unpublishable_label "$1"', "sh", label],
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode == 0, allowed, (label, result.stderr))
            if not allowed:
                self.assertIn("Only a public label", result.stderr, label)

    def test_release_label_guard_covers_the_app_store_configuration(self) -> None:
        # Owner 2026-11-22: the Xcode build phase applies the Release rule to
        # every AppStore build that can reach App Store Connect: an archive
        # (ACTION=install) or a build signed with a real identity. Only the
        # ad-hoc signed local test build keeps its -local label.
        guard = ROOT / "Packaging" / "verify-release-label.sh"
        project = PROJECT.read_text(encoding="utf-8")
        self.assertIn('\\"${SRCROOT}/Packaging/verify-release-label.sh\\"', project)
        # The guard runs for every configuration of the app target, AppStore included.
        self.assertIn("/* Verify public release label */ = {", project)
        self.assertNotIn("CONFIGURATION\" = \"AppStore\" ]; then\n    exit 0", guard.read_text(encoding="utf-8"))

        def run(configuration: str, label: str, action: str = "build", identity: str = "-") -> int:
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "CONFIGURATION": configuration,
                   "TERENTO_RELEASE_LABEL": label, "ACTION": action, "CODE_SIGN_IDENTITY": identity}
            return subprocess.run(["sh", str(guard)], env=env, capture_output=True, check=False).returncode

        for label in ("", "development", "1.3.0-local", "1.3.0-local.2"):
            self.assertNotEqual(run("AppStore", label, action="install", identity="Apple Development"), 0, label)
            self.assertNotEqual(run("AppStore", label, action="install"), 0, label)
            self.assertNotEqual(run("AppStore", label, identity="Apple Development"), 0, label)
            self.assertNotEqual(run("AppStore", label, identity="Apple Distribution"), 0, label)
            self.assertNotEqual(run("Release", label), 0, label)
        for label in ("", "development"):
            self.assertNotEqual(run("AppStore", label), 0, label)
        # The ad-hoc local test build (build-local-sandbox-test.sh) stays possible.
        self.assertEqual(run("AppStore", "1.3.0-local"), 0)
        local_test = (APP_STORE_DIR / "build-local-sandbox-test.sh").read_text(encoding="utf-8")
        self.assertIn("CODE_SIGN_IDENTITY=- \\\n", local_test)
        self.assertIn('TERENTO_RELEASE_LABEL="$marketing_version-local"', local_test)
        for configuration in ("AppStore", "Release"):
            self.assertEqual(run(configuration, "1.3.0", action="install", identity="Apple Development"), 0)
            self.assertEqual(run(configuration, "1.3.0"), 0)
        self.assertEqual(run("Debug", "1.3.0-local"), 0)
        self.assertNotEqual(run("Debug", "1.3.0"), 0)
        # The archive overrides the ad-hoc identity, so the guard sees a real one.
        archive = (APP_STORE_DIR / "archive-for-testflight.sh").read_text(encoding="utf-8")
        self.assertIn('CODE_SIGN_IDENTITY="Apple Development"', archive)

    def test_ci_scan_covers_all_bundle_code(self) -> None:
        verify = (APP_STORE_DIR / "verify-app-store-build.sh").read_text(encoding="utf-8")
        # Debug builds keep app code in Terento.debug.dylib and the libraries
        # live in Frameworks, so both folders are scanned file by file.
        self.assertIn('find "$app/Contents/MacOS" "$app/Contents/Frameworks" -type f >"$work/bundle-code.txt"', verify)
        self.assertIn('"$control_app/Contents/MacOS/"*', verify)

    def test_docs_say_migration_moves_the_dmg_data(self) -> None:
        # Apple documents a copy, but a real first launch moved the files
        # (2026-10-29), so every instruction plans for a move and a backup.
        readme = (APP_STORE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("so treat it as\na move.", readme)
        self.assertNotIn("The originals stay where they were.", readme)
        script = (APP_STORE_DIR / "archive-for-testflight.sh").read_text(encoding="utf-8")
        self.assertIn("MOVES ~/Library/Application Support/Terento", script)
        self.assertIn('ditto \\"$HOME/Library/Application Support/Terento\\" \\"$backup\\"', script)
        self.assertIn('if [ -e "$container" ]; then', script)

    def test_helper_exits_unless_the_app_is_its_parent(self) -> None:
        app_store = {"RELEASE", "TERENTO_BUNDLED_MTP", "TERENTO_APP_STORE"}
        launcher = active_source((SWIFT_SOURCES / "MTPTransport" / "BoundedNativeProcess.swift").read_text(encoding="utf-8"), app_store)
        self.assertIn('helperEnvironment["TERENTO_PARENT_PID"] = String(getpid())', launcher)
        worker = active_source((SWIFT_SOURCES / "Installation" / "MTPMapInstallationTransport.swift").read_text(encoding="utf-8"), app_store)
        guard = worker.index('ProcessInfo.processInfo.environment["TERENTO_PARENT_PID"]')
        self.assertIn("getppid() == parent else { _exit(1) }", worker[guard:guard + 300])
        # The parent check runs before the request is read, and the watchdog
        # that ends the helper with the app is started.
        self.assertLess(worker.index("exitWhenParentExits()\n"), worker.index("FileHandle.standardInput.read"))
        watchdog = worker.index("let watchdog = Thread {")
        self.assertIn("while getppid() == parent { usleep(200_000) }\n            _exit(1)", worker[watchdog:watchdog + 200])
        self.assertIn("watchdog.start()", worker[watchdog:watchdog + 300])
        # The helper copy never starts as a second app without the worker arguments.
        self.assertLess(worker.index("if !isWorker, URL(fileURLWithPath: CommandLine.arguments[0]).lastPathComponent == sandboxHelperName { return true }"),
                        worker.index("guard isWorker else { return false }"))
        # The app never signals a helper by PID at quit (a reused PID could
        # belong to another process); the watchdog alone ends the helper.
        app = active_source((SWIFT_SOURCES / "TerentoPoCApp.swift").read_text(encoding="utf-8"), app_store)
        self.assertNotIn("BoundedNativeChildren", launcher + app)
        self.assertNotIn("terminateAll", launcher + app)

    def test_sharing_is_opt_in_and_ignores_migrated_choices(self) -> None:
        for path, consent, dmg_version, queue in (
            ("Compatibility/InstallationEvidence.swift", "VersionedEvidenceConsent", 4, "file.pendingUploadEventIDs"),
            ("Statistics/MapStatisticsEvent.swift", "VersionedMapStatisticsConsent", 2, "file.pendingEvents"),
        ):
            source = (SWIFT_SOURCES / path).read_text(encoding="utf-8")
            app_store, dmg = active_source(source, APP_STORE_ONLY), active_source(source, DMG_ONLY)
            # Notice numbers never overlap, so a copied DMG choice is recognisable.
            # 1.3.0 raised the App Store notice to 101 (AppStoreConsentNotice).
            self.assertIn("static let currentNoticeVersion = AppStoreConsentNotice.currentVersion", app_store)
            self.assertIn(f"static let currentNoticeVersion = {dmg_version}", dmg)
            self.assertIn("return consent?.choice == .accepted && consent?.noticeVersion == currentNoticeVersion", app_store)
            self.assertIn("return consent?.choice != .declined", dmg)
            # Every opt-out test in the store and controller goes through the policy.
            self.assertNotIn("consent()?.choice != .declined", app_store)
            self.assertNotIn("guard file.consent?.choice != .declined,\n                  !file", app_store)
            # Start-up migration follows the one shared rule; a 1.2.x refusal
            # becomes undecided and every queue without a standing opt-in goes.
            migration = app_store[app_store.index("func migrateConsentToCurrentNotice() throws {"):]
            migration = migration[:migration.index("\n    }\n")]
            self.assertIn("let migration = AppStoreConsentNotice.migration(\n                noticeVersion: file.consent?.noticeVersion, declined: file.consent?.choice == .declined)", migration)
            undecided = migration[migration.index("case .undecided:"):]
            self.assertIn("file.consent = nil", undecided)
            self.assertIn(queue + ".removeAll()", undecided)
            kept = migration[migration.index("case .keepDeclined:"):migration.index("case .undecided:")]
            self.assertIn("choice: .declined", kept)
            self.assertIn(queue + ".removeAll()", kept)
            accepted = migration[migration.index("case .keepAccepted:"):migration.index("case .keepDeclined:")]
            self.assertIn("choice: .accepted", accepted)
            self.assertNotIn(".removeAll()", accepted)
            self.assertIn("try? store.migrateConsentToCurrentNotice()", app_store)
            self.assertIn(f"{consent}.permitsSharing(", app_store)
        app = active_source((SWIFT_SOURCES / "TerentoPoCApp.swift").read_text(encoding="utf-8"), APP_STORE_ONLY)
        self.assertIn("VersionedEvidenceConsent.permitsSharing(evidenceStore.consent())", app)

    def test_app_store_events_are_labelled(self) -> None:
        metadata = (SWIFT_SOURCES / "Telemetry" / "TerentoTelemetryMetadata.swift").read_text(encoding="utf-8")
        self.assertIn("return appStoreEventReleaseLabel(releaseLabel)", active_source(metadata, APP_STORE_ONLY))
        self.assertIn('label + (label.contains("+") ? ".appstore" : "+appstore")', metadata)
        # Local test builds keep "-local" last, so the server still purges them.
        self.assertIn("guard !label.isEmpty, !isLocalReleaseLabel(label) else { return label }", metadata)
        for path in ("Compatibility/InstallationEvidence.swift", "Statistics/MapStatisticsEvent.swift",
                     "Telemetry/AppFunnelTelemetry.swift"):
            source = (SWIFT_SOURCES / path).read_text(encoding="utf-8")
            self.assertIn("= TerentoTelemetryMetadata.eventReleaseLabel", source, path)
            self.assertNotIn("= TerentoTelemetryMetadata.releaseLabel", source, path)

    def test_app_store_shows_the_same_device_photo_as_the_direct_download(self) -> None:
        registry = (SWIFT_SOURCES / "Compatibility" / "DeviceAssetRegistry.swift").read_text(encoding="utf-8")
        # One rule for both distributions: no App Store branch hides the photo.
        self.assertIn("static let allowsOfficialProductMedia = true", registry)
        self.assertNotIn("TERENTO_APP_STORE", registry)
        self.assertEqual(active_source(registry, APP_STORE_ONLY), active_source(registry, DMG_ONLY))
        # The gate stays in one place, so the decision can be reversed there.
        self.assertIn("} else if Self.allowsOfficialProductMedia,", registry)
        self.assertIn("|| match.asset.source?.sourceType != .officialProductMedia else {", registry)

    def test_help_menu_order_per_build(self) -> None:
        source = (SWIFT_SOURCES / "TerentoPoCApp.swift").read_text(encoding="utf-8")

        def help_items(defined: set[str]) -> list[str]:
            active = active_source(source, defined)
            block = active[active.index("CommandGroup(replacing: .help) {"):]
            block = block[:block.index("\n            }\n")]
            items = re.findall(r'Button\("([^"]+)"\)|(Divider\(\))', block)
            return [label or divider for label, divider in items]

        common_head = ["Terento Website", "Troubleshooting", "Documentation", "Divider()", "Send Feedback…"]
        self.assertEqual(help_items(APP_STORE_ONLY), common_head + [
            "Rate on App Store", "Divider()", "Report an Issue", "Star on GitHub"])
        self.assertEqual(help_items(DMG_ONLY), common_head + [
            "Divider()", "Report an Issue", "Send Report…", "Star on GitHub"])
        app_store = active_source(source, APP_STORE_ONLY)
        self.assertIn("openExternalURL(TerentoAppLinks.appStoreReview)", app_store)
        for defined in (APP_STORE_ONLY, DMG_ONLY):
            self.assertIn('Button("Star on GitHub") {\n                    openExternalURL(TerentoAppLinks.repository)',
                          active_source(source, defined))
        self.assertEqual(source.count("TerentoAppLinks.feedbackMail("), 1)
        links = (SWIFT_SOURCES / "Views" / "AppLinks.swift").read_text(encoding="utf-8")
        self.assertIn('static let feedbackAddress = "hello@terento.app"', links)
        # The mail draft carries only the version and build.
        mail = links[links.index("static func feedbackMail("):]
        mail = mail[:mail.index("\n    }\n")]
        self.assertIn('encode("Terento \\(version) (\\(build))")', mail)
        for forbidden in ("serial", "Unit", "model", "device", "identity"):
            self.assertNotIn(forbidden, mail)
        # A mailto link opened with NSWorkspace needs no sandbox entitlement.
        self.assertEqual(load_plist(ROOT / "app/Terento/Terento-AppStore.entitlements"), APP_ENTITLEMENTS)

    def test_sharing_prompt_and_review_request_are_app_store_only(self) -> None:
        source = (SWIFT_SOURCES / "Views" / "ConnectScreen.swift").read_text(encoding="utf-8")
        app_store, dmg = active_source(source, APP_STORE_ONLY), active_source(source, DMG_ONLY)
        for needle in ("InstallSharingCallout(onDecide: decideSharing)", "requestReview()",
                       '"Help improve Terento"',
                       '"Share whether installs work on your watch, so we can fix problems faster. No serial numbers or files. "', 'SecondaryButton(title: "Share") { onDecide(.share) }',
                       'SecondaryButton(title: "Not now") { onDecide(.notNow) }',
                       'SecondaryButton(title: "Don\'t share") { onDecide(.dontShare) }'):
            self.assertIn(needle, app_store)
            self.assertNotIn(needle, dmg)
        # A question on the Done page, not a dialog; nothing is pre-selected:
        # two equal buttons, no checkbox and no default (Return) action.
        self.assertNotIn("InstallSharingDialog", source)
        self.assertNotIn("isPresented: $isShowingInstallSharingPrompt", source)
        callout = app_store[app_store.index("private struct InstallSharingCallout"):]
        callout = callout[:callout.index("private struct TerentoConfirmationDialog")]
        for forbidden in ("Toggle(", ".defaultAction", "PrimaryButton", "@State"):
            self.assertNotIn(forbidden, callout)
        # Not now records no sharing choice; Share and Don't share do, for both
        # streams, and Share also queues the operation the question followed.
        decide = app_store[app_store.index("private func decideSharing("):]
        decide = decide[:decide.index("private var mainContent")]
        self.assertLess(decide.index("guard decision != .notNow else { return }"),
                        decide.index("evidenceController.decideConsent("))
        self.assertIn("evidenceController.decideConsent(share ? .accepted : .declined)", decide)
        self.assertIn("if mapStatisticsController.store.consent() == nil {\n            mapStatisticsController.decideConsent(share ? .accepted : .declined)", decide)
        self.assertIn("if share { evidenceController.shareOperation(question.operationID) }", decide)
        # One success, one prompt: the policy returns either the question or
        # the rating request, and a completed installation and a verified
        # update both go through it. A partial installation does not.
        self.assertIn("case .sharingQuestion:\n            sharingQuestion = SharingQuestion(operationID: operationID, isUpdate: isUpdate)", app_store)
        # The rating request never runs inside the view update that opens
        # Map installed (the 2026-11-21 local test lost the Done page that way): the
        # success handler only marks it, and a task asks after a delay.
        handler = app_store[app_store.index("private func handleSuccessfulOperation("):]
        handler = handler[:handler.index("private func decideSharing(")]
        self.assertIn("case .review:\n            sharingQuestion = nil\n", handler)
        self.assertIn("pendingReviewRequest = operationID", handler)
        self.assertNotIn("requestReview()", handler)
        self.assertEqual(app_store.count("requestReview()"), 1)
        task = app_store[app_store.index(".task(id: pendingReviewRequest) {"):]
        task = task[:task.index("requestReview()") + len("requestReview()")]
        self.assertIn("try? await Task.sleep(for: AppStoreReviewPolicy.requestDelay)", task)
        self.assertLess(task.index("Task.sleep"), task.index("pendingReviewRequest = nil"))
        for forbidden in ("selectedSection", "localInstallStep", "selectedInstallationPlan"):
            self.assertNotIn(forbidden, task)
        links = (SWIFT_SOURCES / "Views" / "AppLinks.swift").read_text(encoding="utf-8")
        self.assertIn("static let requestDelay: Duration = .seconds(1)", links)
        self.assertIn("if hasPartialInstallation {\n                    sharingQuestion = nil\n                } else {\n                    handleSuccessfulOperation(operationID: evidenceOperationID, isUpdate: false)", app_store)
        self.assertIn("#if TERENTO_APP_STORE\n        // A verified map update counts like a completed installation.\n        .onChange(of: lifecycleViewModel.lastSuccessfulUpdate) { update in\n            if let update { handleSuccessfulOperation(operationID: update.operationID, isUpdate: true) }", source)
        # The definition and its two callers: installation and update.
        self.assertEqual(app_store.count("handleSuccessfulOperation(operationID:"), 3)
        # Only a verified update is published; a failed one never counts.
        lifecycle = (SWIFT_SOURCES / "Installation" / "MapLifecycleViewModel.swift").read_text(encoding="utf-8")
        self.assertEqual(lifecycle.count("lastSuccessfulUpdate = "), 1)
        success = lifecycle[:lifecycle.index("lastSuccessfulUpdate = SuccessfulMapUpdate(operationID: mapStatisticsOperationID)")]
        success = success[success.rindex("            if result.isSuccess {"):]
        self.assertIn("action: .update,\n                    phase: .completed,", success)
        self.assertIn('message: "The map was updated and verified."', success)
        self.assertNotIn("} else {", success)
        # After a failure the dialog offers this one report while results are
        # not shared; sending it changes no sharing choice.
        self.assertIn("return !evidenceController.compatibilitySharingEnabled", app_store)
        self.assertIn("onSendSupportReport: offersInstallationSupportReport", source)
        send = source[source.index("private func sendInstallationSupportReport("):]
        send = send[:send.index("\n    }\n")]
        self.assertNotIn("decideConsent", send)
        # An undecided App Store build shows both Diagnostics boxes unticked;
        # a same-value set from SwiftUI must not turn that into "declined".
        diagnostics = (SWIFT_SOURCES / "Views" / "DiagnosticsView.swift").read_text(encoding="utf-8")
        self.assertIn("guard enabled != evidenceController.compatibilitySharingEnabled else { return }", diagnostics)
        self.assertIn("guard enabled != mapStatisticsController.sharingEnabled else { return }", diagnostics)
        about = active_source((SWIFT_SOURCES / "Views" / "AboutTerentoView.swift").read_text(encoding="utf-8"), APP_STORE_ONLY)
        self.assertIn("TerentoAppLinks.appStoreReview", about)
        links = (SWIFT_SOURCES / "Views" / "AppLinks.swift").read_text(encoding="utf-8")
        self.assertIn("https://apps.apple.com/app/id6828556832?action=write-review", active_source(links, APP_STORE_ONLY))

    def test_uploads_update_check_and_donation_are_compiled_out(self) -> None:
        dmg, app_store = DMG_ONLY, APP_STORE_ONLY
        dmg_text = []
        for source in sorted(SWIFT_SOURCES.rglob("*.swift")):
            text = source.read_text(encoding="utf-8")
            app_store_text = active_source(text, app_store)
            for needle in FORBIDDEN_IN_APP_STORE:
                self.assertFalse(needle in app_store_text, f"{source.relative_to(ROOT)} keeps {needle!r}")
            dmg_text.append(active_source(text, dmg))
        dmg_source = "\n".join(dmg_text)
        for needle in FORBIDDEN_IN_APP_STORE:
            self.assertTrue(needle in dmg_source, f"DMG build lost {needle!r}; the check would prove nothing")

    def test_preprocessor_evaluator(self) -> None:
        sample = "a\n#if !X\nb\n#else\nc\n#endif\n#if X && Y\nd\n#elseif canImport(Z)\ne\n#endif"
        self.assertEqual(active_source(sample, {"X"}), "a\nc")
        self.assertEqual(active_source(sample, {"X", "Y"}), "a\nc\nd")
        self.assertEqual(active_source(sample, set()), "a\nb")


if __name__ == "__main__":
    unittest.main()
