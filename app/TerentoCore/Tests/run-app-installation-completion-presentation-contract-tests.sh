#!/bin/zsh
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
screen="$project_root/Sources/TerentoPoC/Views/ConnectScreen.swift"
finish="$(sed -n '/private var finishContent/,/private func storageFillRatio/p' "$screen")"

require_finish() {
  grep -Fq "$1" <<< "$finish" || { print -u2 "FAIL: $2"; exit 1; }
}

require_source() {
  grep -Fq "$1" "$screen" || { print -u2 "FAIL: $2"; exit 1; }
}

reject_source() {
  if grep -Fq "$1" "$screen"; then
    print -u2 "FAIL: $2"
    exit 1
  fi
}

require_finish 'title: installedCount == 1 ? "Map installed" : "Maps installed"' 'Done title is not singular for one map'
require_finish 'installedCount == 1' 'Done copy is not driven by the successful result count'
reject_source 'Installation complete.' 'Done repeats its title in a subtitle'
require_finish 'subtitle: ""' 'Done still shows a subtitle under its title'
require_source 'if !subtitle.isEmpty {' 'an empty page subtitle still takes space'
reject_source 'An optional contour component needs attention.' 'Done still words missing contours as a problem with the map'
reject_source 'InstalledMapsSectionHeader' 'Done still repeats "installed" in a section header'
require_source 'private static let visibleRowCapacity = 3' 'shared list no longer shows up to three complete rows'
require_source '.scrollIndicators(items.count > Self.visibleRowCapacity ? .automatic : .hidden)' '4+ row scroll behavior is missing'
require_finish 'InstallationResultCallout(' 'Done has no result callout'
callout="$(sed -n '/private struct InstallationResultCallout/,/private struct InstallationMapsList/p' "$screen")"
require_callout() {
  grep -Fq "$1" <<< "$callout" || { print -u2 "FAIL: $2"; exit 1; }
}
require_callout 'checkmark.circle.fill' 'success result has no semantic checkmark'
require_callout '.foregroundStyle(TerentoColors.lichenDark)' 'the success check is not Lichen Dark'
if grep -Fq 'TerentoColors.error' <<< "$callout"; then
  print -u2 'FAIL: a map that was installed is shown with an error colour'; exit 1
fi
require_callout 'InstallationMapsList(items: items, accessibilityLabel: "Installed maps")' 'several maps are not listed with the shared map rows'
require_callout 'items.count > 1 || items.count < plannedCount' 'one complete map still repeats its name in a list'
require_callout 'of \(plannedCount) maps are on your Garmin' 'an installation that stopped early does not say how many maps made it'
require_callout '"Not installed: \(notInstalledTitles.joined(separator: ", "))"' 'an installation that stopped early does not name the maps that were not installed'
require_callout '"Contour lines were not added"' 'missing contours have no notice'
require_callout '"The map works without them."' 'the contour notice does not say the map works'
require_callout '.foregroundStyle(TerentoColors.warning)' 'the contour notice icon is not the warning colour'
require_callout '.accessibilityHidden(true)' 'decorative success icon is announced redundantly'
require_callout 'private static let iconColumnWidth: CGFloat = 24' 'the result check is not in the map icon column'
require_callout 'private static let iconTextGap: CGFloat = 9' 'the result text does not start at the map titles'
if grep -Fq 'Rectangle()' <<< "$callout"; then
  print -u2 'FAIL: the result card draws a line'; exit 1
fi
require_callout 'is on your Garmin' 'one-map result is missing'
require_callout 'maps are on your Garmin' 'multi-map result is missing'
require_callout '"On your Garmin"' 'numbered next steps have no title'
require_callout '"Eject it here, then unplug it."' 'eject step is missing'
reject_source 'Disconnect it from the Mac.' 'Done still says disconnect instead of eject'
require_callout '"Open map settings and turn the new map on."' 'one-map turn-on step is missing'
require_callout '"Open map settings and turn the new maps on."' 'multi-map turn-on step is missing'
require_callout '"Not in the list? Restart the device."' 'restart step is missing'
require_callout '.terentoCard()' 'result callout does not use the shared card'
reject_source 'Image(systemName: "switch.2")' 'Done still uses a settings toggle icon for a next step'
reject_source 'InstallSharingDialog' 'the sharing question is still a dialog'
require_finish 'InstallSharingCallout(onDecide: decideSharing)' 'the sharing question is not on the Done page'
require_finish 'Link("Donate ↗", destination: TerentoAppLinks.donate)' 'Donate button is missing'
reject_source 'If it saved you time, you can support it' 'the Donate line is still on the page beside the Donate button'
python3 - "$screen" <<'PYDONATE'
import sys
finish = open(sys.argv[1], encoding="utf-8").read()
finish = finish[finish.index("private var finishContent"):finish.index("private var successfullyInstalledItems")]
gate = finish[finish.index("#if !TERENTO_APP_STORE"):]
gate = gate[:gate.index("#endif")]
assert "if !hasPartialInstallation {" in gate and "TerentoAppLinks.donate" in gate, "Donate shows in App Store builds or after a partial installation"
assert ".buttonStyle(TerentoButtonStyle())" in gate, "Donate is not the secondary button style"
PYDONATE
reject_source 'ready and verified' 'Done still says verified, which reads as a promise that the device shows the map'
reject_source 'Compatibility report sent.' 'telemetry status remains visible on Done'
reject_source 'Compatibility reports sent.' 'plural telemetry status remains visible on Done'
require_finish 'PrimaryButton(title: "Eject device", systemImage: "eject")' 'Eject device is not the primary trailing action'
require_finish 'performSafeEject()' 'Eject device does not use the safe eject path'
require_finish '.disabled(!canSafelyEject)' 'Eject device ignores the safe eject policy'
reject_source 'Back to device' 'Done still leads back instead of to the next step'
require_source 'zip(plan.installItems, mapEngine.installationBatchResults)' 'Done can render requested maps without their own successful result'
require_source '.filter { $0.status != .failed }' 'Done can list a map whose package failed'
require_source '.filter { $0.1.isSuccess }' 'Done list is not filtered by actual successful results'
require_source 'return plan.selectedItems.filter' 'provider/custom map rows are not preserved from the selected item model'
require_source 'refreshMapInventory()' 'leaving Done does not refresh device state'

print 'PASS: Maps installed final UX polish contract'
