#!/bin/zsh
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
build_dir="$(mktemp -d "${TMPDIR:-/tmp}/terento-stage7-navigation-tests.XXXXXX")"
binary_path="$build_dir/stage7-navigation-tests"

swiftc \
    -module-name TerentoStage7NavigationTests \
    "$project_root/Sources/TerentoPoC/Views/NavigationPresentation.swift" \
    "$project_root/Sources/TerentoPoC/Views/WindowPresentation.swift" \
    "$project_root/Tests/TerentoPoCTests/Stage7NavigationTests.swift" \
    -o "$binary_path"

"$binary_path"

connect_screen="$project_root/Sources/TerentoPoC/Views/ConnectScreen.swift"
sidebar="$project_root/Sources/TerentoPoC/Views/NavigationPresentation.swift"

if ! grep -Fq 'case installMaps = "Install maps"' "$sidebar" \
    || ! grep -Fq 'case manageMaps = "Manage maps"' "$sidebar" \
    || ! grep -Fq 'TerentoSection.installMaps' "$connect_screen" \
    || ! grep -Fq 'TerentoSection.manageMaps' "$connect_screen"; then
    print -u2 "FAIL: sidebar does not expose the expected product destinations"
    exit 1
fi

if grep -Fq 'case about = "About"' "$sidebar" \
    || grep -Fq 'private var aboutContent' "$connect_screen" \
    || ! grep -Fq 'Window("About Terento", id: "about")' "$project_root/Sources/TerentoPoC/TerentoPoCApp.swift" \
    || ! grep -Fq 'openWindow(id: "about")' "$project_root/Sources/TerentoPoC/TerentoPoCApp.swift"; then
    print -u2 "FAIL: About is not consolidated into the app-menu window"
    exit 1
fi

if grep -Fq 'Settings' "$connect_screen" "$sidebar" \
    || grep -Fq 'case settings' "$connect_screen" "$sidebar"; then
    print -u2 "FAIL: Settings navigation remains in the primary app"
    exit 1
fi

if grep -Eq 'case maps|\.maps\b|showingManagedMaps' "$connect_screen" "$sidebar"; then
    print -u2 "FAIL: old standalone Maps navigation or managed-map toggle remains"
    exit 1
fi

if ! grep -Fq 'return Image(systemName: "arrow.down.circle")' "$connect_screen" \
    || ! grep -Fq 'return Image(systemName: "square.stack.3d.up")' "$connect_screen"; then
    print -u2 "FAIL: Install maps and Manage maps do not use distinct sidebar icons"
    exit 1
fi

if ! grep -Fq 'navigationLocked: installationOperationIsActive' "$connect_screen" \
    || ! grep -Fq 'isLifecycleBusy: mapManagementActionsBusy' "$connect_screen" \
    || ! grep -Fq '.onChange(of: mapEngine.installationPhase)' "$connect_screen" \
    || ! grep -Fq 'InstallationFlowPresentation.isActive' "$connect_screen" \
    || ! grep -Fq 'navigate(to: .installMaps)' "$connect_screen" \
    || ! grep -Fq 'navigate(to: .manageMaps)' "$connect_screen"; then
    print -u2 "FAIL: routing or active-operation navigation safety is incomplete"
    exit 1
fi

if ! grep -Fq 'defaultWidth' "$project_root/Sources/TerentoPoC/TerentoPoCApp.swift" \
    || ! grep -Fq 'defaultHeight' "$project_root/Sources/TerentoPoC/TerentoPoCApp.swift" \
    || ! grep -Fq 'minimumWidth' "$connect_screen" \
    || ! grep -Fq 'minimumHeight' "$connect_screen"; then
    print -u2 "FAIL: default or minimum window sizing is not wired to the app"
    exit 1
fi

if ! grep -Fq 'mapEngine.beginInstallation(plan: plan, operationId: operationID)' "$connect_screen" \
    || ! grep -Fq 'shouldContinueAfterPreflight' \
        "$project_root/Sources/TerentoPoC/MapCatalog/MapEngine.swift" \
    || grep -Fq 'else if mapEngine.installationPhase == .awaitingConfirmation' "$connect_screen"; then
    print -u2 "FAIL: Review does not own the single authorization or active state still offers a second CTA"
    exit 1
fi

# From "Map installed" every sidebar item opens its own page (owner 2026-11-22).
python3 - "$connect_screen" "$project_root/Sources/TerentoPoC/MapCatalog/MapSelectionPresentation.swift" <<'PYSUCCESS'
import sys
screen, presentation = (open(p).read() for p in sys.argv[1:3])
nav = screen[screen.index("private func navigate(to section: TerentoSection) {"):screen.index("private func updatePresenceMonitoring")]
assert "InstallationFlowPresentation.sidebarLeavesSuccessPage(" in nav, "navigation does not know the success page"
assert "guard selectedSection != section || leavesSuccessPage else" in nav, "Install maps on the success page does nothing"
assert nav.index("if leavesSuccessPage {") < nav.index("selectedSection = section"), "the success page is not left before the new page opens"
assert "localInstallStep = .choose" in nav[nav.index("if leavesSuccessPage {"):], "Install maps does not open a new selection"
assert "let shouldRefreshMapInventory = leavesSuccessPage" in nav, "leaving the success page does not read the watch again"
finish = screen[screen.index("private var finishContent"):screen.index("private var successfullyInstalledItems")]
assert "navigate(to: .manageMaps)" in finish, "Manage maps on the success page and the sidebar take different paths"
rule = presentation[presentation.index("static func sidebarLeavesSuccessPage("):presentation.index("static func isActive(")]
assert "onInstallMaps && showsSuccess && !isActive(phase)" in rule
print("PASS: every sidebar item leaves the Map installed page")
PYSUCCESS

# Opening Install maps or Manage maps reuses a fresh read of the same watch.
if ! grep -Fq '|| ((section == .manageMaps' "$connect_screen" \
    || ! grep -Fq '&& !mapEngine.hasFreshInventory(for: identity)' "$connect_screen" \
    || ! grep -Fq 'refreshMapInventory()' "$connect_screen"; then
    print -u2 "FAIL: map navigation does not refresh the device-backed inventory"
    exit 1
fi

if ! grep -Fq 'ProgressView()' "$connect_screen" \
    || ! grep -Fq 'Eject is unavailable while installing maps.' "$connect_screen" \
    || ! grep -Fq 'installationPhaseProgressIsMeasured' "$connect_screen"; then
    print -u2 "FAIL: active progress/eject presentation is incomplete"
    exit 1
fi

if ! grep -Fq 'ManageActionButton' "$connect_screen" \
    || grep -Fq 'ManageAdvancedActionTrigger' "$connect_screen" \
    || grep -Fq 'Image(systemName: "ellipsis")' "$connect_screen" \
    || ! grep -Fq 'ManageActionGroup' "$connect_screen" \
    || ! grep -Fq '.buttonStyle(TerentoKeyIndependentButtonStyle())' "$connect_screen" \
    || ! grep -Fq '@FocusState' "$connect_screen" \
    || ! grep -Fq '.onHover' "$connect_screen" \
    || ! grep -Fq 'action == .update ? 84 : 76' "$connect_screen" \
    || ! grep -Fq 'ManageOperationProgress' "$connect_screen" \
    || ! grep -Fq 'TerentoProgressBar(value: progress.fractionCompleted' \
        "$project_root/Sources/TerentoPoC/Views/ConnectScreen.swift"; then
    print -u2 "FAIL: Manage map actions or real-progress presentation is incomplete"
    exit 1
fi

# QA 1.3.0-local: Remove and Refresh keep AA contrast in an inactive window.
python3 - "$connect_screen" <<'PYKEY'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
style = text[text.index("private struct TerentoKeyIndependentButtonStyle: ButtonStyle"):]
style = style[:style.index("\n}\n")]
assert "configuration.label" in style and ".opacity(configuration.isPressed" in style, "key-independent style draws the label as coloured"
action = text[text.index("private struct ManageActionButton: View"):]
action = action[:action.index("\n}\n")]
assert ".buttonStyle(TerentoKeyIndependentButtonStyle())" in action, "Remove/Update use the key-independent style"
quiet = text[text.index("private struct TerentoQuietButtonChrome: View"):]
quiet = quiet[:quiet.index("\n}\n")]
assert "configuration.label" in quiet and ".opacity(configuration.isPressed" in quiet, "quiet header style draws the label as coloured"
refreshes = [m.start() for m in re.finditer(r'Label\("Refresh", systemImage: "arrow.clockwise"\)', text)]
assert len(refreshes) == 2, "two Refresh buttons"
for start in refreshes:
    block = text[start:start + 500]
    assert ".buttonStyle(TerentoQuietButtonStyle())" in block and ".buttonStyle(.plain)" not in block, "Refresh keeps its colour when the window is not key"
print("PASS: Remove and Refresh are drawn without inactive-window fading")
PYKEY

if ! grep -Fq 'TerentoPageShell' "$connect_screen" \
    || ! grep -Fq 'TerentoPageFooter' "$connect_screen" \
    || ! grep -Fq 'TerentoFooterPageShell' "$connect_screen" \
    || ! grep -Fq 'TerentoInstallFooterPageShell' "$connect_screen" \
    || ! grep -Fq 'TerentoPageHeader' "$connect_screen" \
    || ! grep -Fq 'TerentoMapSection' "$connect_screen" \
    || ! grep -Fq 'TerentoMapSectionHeader' "$connect_screen" \
    || grep -Fq 'TerentoContentGrid' "$connect_screen" \
    || grep -Fq 'frame(maxWidth: 980)' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.maxWidth' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.horizontalPadding' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.titleSubtitleSpacing' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.firstSectionTopPadding' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.sectionSpacing' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.footerMinHeight' "$connect_screen" \
    || ! grep -Fq 'TerentoPageLayout.footerBottomPadding' "$connect_screen"; then
    print -u2 "FAIL: primary screens do not use one shared page-grid shell"
    exit 1
fi

if grep -Fq 'LocalInstallProgress' "$connect_screen" \
    || grep -Fq 'LocalInstallStepperLayout' "$connect_screen" \
    || grep -Fq 'WorkflowProgress' "$connect_screen" \
    || ! grep -Fq 'topPadding: TerentoPageLayout.primaryTopPadding' "$connect_screen"; then
    print -u2 "FAIL: Install Maps still has a stepper or a special title offset"
    exit 1
fi

if ! awk '
    /private var managedMapsContent/ { capture = 1 }
    /private func connectedDeviceContent/ { capture = 0 }
    capture { print }
' "$connect_screen" | grep -F 'TerentoFooterPageShell' >/dev/null \
    || ! awk '
        /private var mapsContent/ { capture = 1 }
        /private var unifiedMapInventory/ { capture = 0 }
        capture { print }
    ' "$connect_screen" | grep -F 'TerentoInstallFooterPageShell' >/dev/null \
    || ! awk '
        /private func reviewInstallContent/ { capture = 1 }
        /private func activeInstallationContent/ { capture = 0 }
        capture { print }
    ' "$connect_screen" | grep -F 'TerentoPageFooter' >/dev/null \
    || ! awk '
        /private var finishContent/ { capture = 1 }
        /private func storageFillRatio/ { capture = 0 }
        capture { print }
' "$connect_screen" | grep -F 'TerentoPageFooter' >/dev/null; then
    print -u2 "FAIL: footer shell migration is incomplete across Manage, Choose, Review, or Done"
    exit 1
fi

finish_content="$(awk '
    /private var finishContent/ { capture = 1 }
    /private func storageFillRatio/ { capture = 0 }
    capture { print }
' "$connect_screen")"
if [[ "$finish_content" != *'TerentoPageHeader'* \
    || "$finish_content" != *'InstallationNextStepsCard('* \
    || "$finish_content" != *'Eject device'* \
    || "$finish_content" != *'InstallationResultCallout('* \
    || "$finish_content" == *'Installation was verified successfully'* \
    || "$finish_content" == *'.padding(.top, 14)'* ]]; then
    print -u2 "FAIL: completion screen is not using the shared header, map row, and calm completion copy"
    exit 1
fi

if grep -Fq 'title: "Freizeitkarte maps"' "$connect_screen" \
    || grep -Fq 'title: "Managed maps"' "$connect_screen" \
    || ! grep -Fq 'managedMapRow(item, provider: group.title)' "$connect_screen" \
    || ! grep -Fq 'let count = filteredAvailableSelectionItems.count' "$connect_screen" \
    || grep -Fq 'availableMapsExpanded' "$connect_screen" \
    || grep -Fq 'title: "Available maps"' "$connect_screen" \
    || grep -Eiq 'community maps?' "$connect_screen" \
    || ! grep -Fq 'title: "Imported maps"' "$connect_screen" \
    || ! grep -Fq 'title: "External maps"' "$connect_screen" \
    || grep -Fq 'DisclosureGroup(isExpanded: $freizeitkarteMapsExpanded)' "$connect_screen"; then
    print -u2 "FAIL: Manage Maps section taxonomy or shared section presentation is incomplete"
    exit 1
fi

if ! grep -Fq 'detail: item.manageRowMetadata,' "$connect_screen" \
    || grep -Fq 'availability.reason ?? item.noteLabel' "$connect_screen" \
    || ! grep -Fq 'Installation not finished' \
        "$project_root/Sources/TerentoPoC/Installation/MapLifecycle.swift"; then
    print -u2 "FAIL: Manage rows still use repetitive diagnostic copy"
    exit 1
fi

if ! grep -Fq 'tracking(-0.66)' "$connect_screen" \
    || ! grep -Fq 'Terento.windowGeometry.v2' \
        "$project_root/Sources/TerentoPoC/TerentoPoCApp.swift"; then
    print -u2 "FAIL: brand lockup or window geometry migration is incomplete"
    exit 1
fi

brand_lockup="$(awk '
    /private struct TerentoBrandLockup/ { capture = 1; depth = 0 }
    capture {
        print
        line = $0
        opens = gsub(/\{/, "", line)
        closes = gsub(/\}/, "", line)
        depth += opens - closes
        if (depth == 0) exit
    }
' "$connect_screen")"
if [[ "$brand_lockup" != *'.frame(maxWidth: .infinity, alignment: .leading)'* ]]; then
    print -u2 "FAIL: sidebar brand lockup does not start in the menu icon column"
    exit 1
fi
if [[ "$brand_lockup" != *'Text("Terento")'* \
    || "$brand_lockup" != *'.foregroundStyle(TerentoColors.graphite)'* \
    || "$brand_lockup" == *'.foregroundStyle(TerentoColors.sky)'* ]]; then
    print -u2 "FAIL: sidebar wordmark is not the approved Graphite brand color"
    exit 1
fi

print "PASS: Stage 7 sidebar navigation static checks"
