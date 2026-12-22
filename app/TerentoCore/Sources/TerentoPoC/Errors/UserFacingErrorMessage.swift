import AppKit
import Foundation

struct MTPRunningApplication {
    let bundleIdentifier: String?
    let displayName: String?
    /// A Dock or menu bar app the user can quit. App extensions and
    /// background-only processes are not.
    var isUserApplication: Bool = true
}

/// Read-only, local diagnostics for applications that are known to compete for
/// a camera/PTP/MTP USB interface. A running application is only a candidate:
/// macOS does not expose the actual interface owner through NSWorkspace.
enum MTPConnectionConflictDiagnostics {
    private struct Candidate {
        let exactBundleIdentifiers: Set<String>
        let exactNames: Set<String>
        let bundleIdentifierFragments: [String]
        let namePrefixes: [String]
        /// A fixed name for a background process of a known app. The process
        /// has no window of its own and its own name is not what the person
        /// can quit, so it is shown under the app's name. Only an exact
        /// bundle identifier is matched for such a candidate.
        var backgroundProcessLabel: String? = nil
        /// The closed code sent with a busy-session failure (snapshot -5),
        /// the raw value of `InstallationFailureContext.ConflictingApp`.
        let code: String
    }

    private static let candidates = [
        Candidate(
            exactBundleIdentifiers: ["com.garmin.renu.client"],
            exactNames: ["garmin express"],
            bundleIdentifierFragments: [],
            namePrefixes: [],
            code: "garmin_express"
        ),
        // Garmin Express keeps this service running, and holding the device,
        // after its window is closed. Whoever has Garmin Express installed
        // has it running all the time, so the finding says "is running",
        // never "is open": there may be no window to see.
        Candidate(
            exactBundleIdentifiers: ["com.garmin.renu.service"],
            exactNames: [],
            bundleIdentifierFragments: [],
            namePrefixes: [],
            backgroundProcessLabel: "Garmin Express",
            code: "garmin_express_service"
        ),
        Candidate(
            exactBundleIdentifiers: [],
            exactNames: ["openmtp"],
            bundleIdentifierFragments: ["openmtp"],
            namePrefixes: [],
            code: "openmtp"
        ),
        Candidate(
            exactBundleIdentifiers: [],
            exactNames: ["macdroid"],
            bundleIdentifierFragments: ["macdroid"],
            namePrefixes: [],
            code: "macdroid"
        ),
        Candidate(
            exactBundleIdentifiers: [],
            exactNames: ["android file transfer"],
            bundleIdentifierFragments: ["androidfiletransfer"],
            namePrefixes: [],
            code: "android_file_transfer"
        ),
        Candidate(
            exactBundleIdentifiers: ["com.apple.imagecapture"],
            exactNames: ["image capture"],
            bundleIdentifierFragments: [],
            namePrefixes: [],
            code: "image_capture"
        ),
    ]
    // Preview, Photos and Lightroom are not listed: they only claim a device
    // while their own import window is open, so "Close Preview" merely
    // because it is running would be wrong advice.

    static func runningApplicationNames() -> [String] {
        detectedApplicationNames(currentApplications())
    }

    private static func currentApplications() -> [MTPRunningApplication] {
        NSWorkspace.shared.runningApplications.map {
            MTPRunningApplication(
                bundleIdentifier: $0.bundleIdentifier,
                displayName: $0.localizedName,
                // MacDroid runs as a menu bar app (accessory policy).
                isUserApplication: $0.activationPolicy != .prohibited
                    && $0.bundleURL?.pathExtension.lowercased() != "appex"
            )
        }
    }

    /// The closed codes of the known apps that are running, for the
    /// installation failure context of a busy session (-5). Read only.
    static func runningApplicationCodes() -> [String] {
        detectedApplicationCodes(currentApplications())
    }

    /// Every code of the recognition list, in list order.
    static var knownCodes: [String] { candidates.map(\.code) }

    static func detectedApplicationNames(_ applications: [MTPRunningApplication]) -> [String] {
        let names = applications.compactMap { match($0)?.label }
        return Array(Set(names)).sorted { $0.localizedStandardCompare($1) == .orderedAscending }
    }

    /// The same recognition as the names, as closed codes in list order.
    static func detectedApplicationCodes(_ applications: [MTPRunningApplication]) -> [String] {
        let codes = Set(applications.compactMap { match($0)?.code })
        return knownCodes.filter { codes.contains($0) }
    }

    private static func match(_ application: MTPRunningApplication) -> (label: String, code: String)? {
        // An app extension can survive after its parent has quit. Do not turn
        // that into a claim that the main app is running. Labels come from the
        // actual running application, never from the candidate recognition
        // list; the one exception is a reviewed background process of a known
        // app, matched by its exact bundle identifier and shown under the
        // app's name.
        let exactIdentifier = normalize(application.bundleIdentifier)
        if !exactIdentifier.isEmpty,
           let candidate = candidates.first(where: {
               $0.backgroundProcessLabel != nil && $0.exactBundleIdentifiers.contains(exactIdentifier)
           }),
           let label = candidate.backgroundProcessLabel {
            return (label, candidate.code)
        }
        guard application.isUserApplication,
              let name = application.displayName?.trimmingCharacters(in: .whitespacesAndNewlines),
              !name.isEmpty else { return nil }
        let bundleIdentifier = normalize(application.bundleIdentifier)
        let displayName = normalize(name)
        let recognized = candidates.first { candidate in
            candidate.exactBundleIdentifiers.contains(bundleIdentifier)
                || candidate.exactNames.contains(displayName)
                || candidate.bundleIdentifierFragments.contains {
                    !bundleIdentifier.isEmpty && bundleIdentifier.contains($0)
                }
                || candidate.namePrefixes.contains { displayName.hasPrefix($0) }
        }
        return recognized.map { (name, $0.code) }
    }

    private static func normalize(_ value: String?) -> String {
        value?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
    }
}

/// One line in a Connect help box: an SF Symbol already used on the Connect
/// page (none in the "Still not showing up?" box) and a short instruction.
struct ConnectStep: Equatable, Sendable {
    let systemImage: String?
    let text: String
}

/// A connection problem on the Connect page, in the calm "Still not showing
/// up?" style: the cause as the title (one heading line at the minimum window
/// width), one short sentence saying what is wrong, then a light box that
/// leads with what Terento found, lists the steps with icons, links the guide
/// and ends with what Terento does meanwhile. A final failure's last step and
/// note say how to retry, because detection resumes only after the watch is
/// reconnected or Try again is clicked; after a final BUSY it also resumes
/// once when a detected app quits or Terento becomes active.
struct ConnectIssueMessage: Equatable, Sendable {
    /// The outcome the message explains; it selects the guide section.
    let outcome: DeviceConnectOutcome
    let title: String
    /// One short sentence: what is wrong.
    let reason: String
    /// What Terento found; the box's first line.
    let finding: String
    let steps: [ConnectStep]
    /// What Terento does meanwhile, or what makes it check again.
    let note: String

    /// The message as plain text: reason, finding, numbered steps and note.
    var text: String {
        ([reason, finding] + steps.enumerated().map { "\($0.offset + 1). \($0.element.text)" } + [note])
            .joined(separator: "\n")
    }
}

enum UserFacingErrorMessage {
    /// Final message after a detection episode ends without a connection.
    static func forDetectionFailure(
        _ outcome: DeviceConnectOutcome,
        garminUSBPresent: Bool,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> String {
        detectionFailure(outcome, garminUSBPresent: garminUSBPresent, detectedConflicts: detectedConflicts).text
    }

    /// The cause-specific message for a final detection failure. Only BUSY
    /// and a timeout with the watch on USB name a detected app.
    static func detectionFailure(
        _ outcome: DeviceConnectOutcome,
        garminUSBPresent: Bool,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> ConnectIssueMessage {
        switch outcome {
        case .busy:
            // The connection did not open. That is "in use" only when a
            // known app is running; no app is named without that.
            guard !detectedConflicts.isEmpty else {
                return ConnectIssueMessage(
                    outcome: .busy,
                    title: "Your device didn't connect",
                    reason: "Your Garmin is plugged in, but Terento couldn't connect to it.",
                    finding: "Try these steps",
                    steps: [unlockStep, quitOtherAppsStep, restartAndReconnectStep],
                    note: "Terento checks again when you return to it, reconnect or click Try again."
                )
            }
            return ConnectIssueMessage(
                outcome: .busy,
                title: "Your device may be in use",
                reason: "Another app may be using your device.",
                finding: busyFinding(detectedConflicts),
                steps: [
                    ConnectStep(systemImage: "xmark.app", text: "Quit \(joinedNames(detectedConflicts))"),
                    reconnectStep
                ],
                note: "Terento checks again when \(joinedNames(detectedConflicts)) "
                    + "\(detectedConflicts.count == 1 ? "quits" : "quit"), or after you reconnect or click Try again."
            )
        case .multipleDevices:
            return ConnectIssueMessage(
                outcome: .multipleDevices,
                title: "More than one Garmin",
                reason: "Terento works with one Garmin at a time.",
                finding: "More than one Garmin is plugged in",
                steps: [
                    ConnectStep(systemImage: "cable.connector", text: "Unplug every other Garmin device"),
                    reconnectStep
                ],
                note: retryNote
            )
        case .notMTPMode:
            return ConnectIssueMessage(
                outcome: .notMTPMode,
                title: "Not ready for file transfer",
                reason: "Your device didn't switch to file transfer within 2 minutes.",
                finding: notOfferingFileTransfer,
                steps: [unlockStep, usbModeStep, reconnectStep],
                note: retryNote
            )
        case .failed:
            return ConnectIssueMessage(
                outcome: .failed,
                title: "Your device isn't responding",
                reason: "The device stopped answering while Terento was checking it.",
                finding: "Your device stopped answering",
                steps: [
                    ConnectStep(systemImage: "cable.connector", text: "Unplug the device and wait 5 seconds"),
                    restartStep,
                    connectAgainStep
                ],
                note: retryNote
            )
        case .disconnected:
            return ConnectIssueMessage(
                outcome: .disconnected,
                title: "Your device was disconnected",
                reason: "The connection ended before your device was ready.",
                finding: "Your Garmin is no longer plugged in",
                steps: [cableStep, connectAgainStep],
                note: retryNote
            )
        case .timeoutNoUSB:
            return ConnectIssueMessage(
                outcome: .timeoutNoUSB,
                title: "Your device isn't showing up",
                reason: "Terento can't find your Garmin on this Mac.",
                finding: "Terento doesn't see a Garmin on USB yet",
                steps: [
                    ConnectStep(systemImage: "cable.connector", text: "Use a USB data cable, not a charge-only cable"),
                    ConnectStep(systemImage: "desktopcomputer", text: "Plug it directly into the Mac, not into a USB hub"),
                    allowAccessoryStep,
                    unlockStep,
                    connectAgainStep
                ],
                note: retryNote
            )
        case .timeoutUSBPresent, .connected:
            return connectionTimeout(garminUSBPresent: garminUSBPresent, detectedConflicts: detectedConflicts)
        }
    }

    /// Shown when a bounded device read reaches its deadline.
    static let stoppedResponding = "The device stopped responding. Unplug it, wait 5 seconds, plug it back in."

    /// The watch's USB Mode setting, hedged like the guide's #usb-mode section
    /// (usually under Settings › System; not every model has it). "MTP"
    /// appears only as the value to choose.
    static let usbModeStep = ConnectStep(
        systemImage: "gearshape",
        text: "If your device has USB Mode (usually under Settings › System), choose MTP"
    )

    /// After a final failure, detection resumes only on a replug or Try again.
    static let retryNote = "Terento checks again only after you reconnect or click Try again."

    private static let notOfferingFileTransfer = "Your Garmin is plugged in but isn't offering file transfer"
    private static let unlockStep = ConnectStep(systemImage: "lock.open", text: "Unlock the device")
    private static let quitOtherAppsStep = ConnectStep(systemImage: "xmark.app",
                                                       text: "Quit other apps that connect to your device")
    /// macOS on Apple silicon laptops asks before a new USB accessory may
    /// exchange data; declined, the device only charges and never shows up.
    static let allowAccessoryStep = ConnectStep(
        systemImage: "desktopcomputer",
        text: "If your Mac asks to allow the accessory to connect, click Allow"
    )
    private static let restartStep = ConnectStep(systemImage: "arrow.clockwise", text: "If it keeps happening, restart the device")
    private static let cableStep = ConnectStep(systemImage: "cable.connector",
                                               text: "Check that the cable is firmly plugged in at both ends")
    private static let otherPortStep = ConnectStep(systemImage: "cable.connector",
                                                   text: "Try another USB port or cable, plugged directly into the Mac")
    private static let reconnectStep = ConnectStep(systemImage: "arrow.triangle.2.circlepath",
                                                   text: "Unplug the device and connect it again, or click Try again")
    private static let replugAfterWaitStep = ConnectStep(systemImage: "arrow.triangle.2.circlepath",
                                                         text: "Unplug it for 5 seconds, then connect it again")
    private static let restartAndReconnectStep = ConnectStep(systemImage: "arrow.clockwise",
                                                             text: "Restart the device, then connect it again")
    private static let connectAgainStep = ConnectStep(systemImage: "arrow.triangle.2.circlepath",
                                                      text: "Connect the device again, or click Try again")

    private static func busyFinding(_ conflicts: [String]) -> String {
        "\(joinedNames(conflicts)) \(conflicts.count == 1 ? "is" : "are") running"
    }

    /// The live message while detection keeps polling. Only BUSY reads the
    /// running applications, and only when it is shown.
    static func detectionAttention(
        _ outcome: DeviceConnectOutcome,
        detectedConflicts: @autoclosure () -> [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> ConnectIssueMessage? {
        switch outcome {
        case .multipleDevices:
            return ConnectIssueMessage(
                outcome: .multipleDevices,
                title: "More than one Garmin found",
                reason: "Terento works with one Garmin at a time.",
                finding: "More than one Garmin is plugged in",
                steps: [ConnectStep(systemImage: "cable.connector", text: "Unplug the other Garmin devices")],
                note: "Terento continues as soon as only your device is connected."
            )
        case .busy:
            let conflicts = detectedConflicts()
            guard !conflicts.isEmpty else {
                return ConnectIssueMessage(
                    outcome: .busy,
                    title: "Your Garmin isn't connecting",
                    reason: "Your Garmin is plugged in, but hasn't connected yet.",
                    finding: "Try these steps",
                    steps: [unlockStep, quitOtherAppsStep],
                    note: "Terento connects automatically when the device answers."
                )
            }
            return ConnectIssueMessage(
                outcome: .busy,
                title: "Your Garmin is busy",
                reason: "Another app may be using your device.",
                finding: busyFinding(conflicts),
                steps: [ConnectStep(systemImage: "xmark.app", text: "Quit \(joinedNames(conflicts))")],
                note: "Terento connects automatically when the device is free."
            )
        case .notMTPMode:
            return ConnectIssueMessage(
                outcome: .notMTPMode,
                title: "Your Garmin isn't ready yet",
                reason: "Your device hasn't switched to file transfer yet.",
                finding: notOfferingFileTransfer,
                steps: [unlockStep, usbModeStep],
                note: "Terento keeps checking while you try these."
            )
        case .connected, .timeoutNoUSB, .timeoutUSBPresent, .disconnected, .failed:
            return nil
        }
    }

    static func forConnectionTimeout(
        garminUSBPresent: Bool,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> String {
        connectionTimeout(garminUSBPresent: garminUSBPresent, detectedConflicts: detectedConflicts).text
    }

    /// A Garmin was on USB during the connection window. Without USB at the
    /// end, it dropped off before it was ready. A detected app is named only
    /// while the watch is on USB; the replug step is kept either way.
    static func connectionTimeout(
        garminUSBPresent: Bool,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> ConnectIssueMessage {
        guard garminUSBPresent else {
            return ConnectIssueMessage(
                outcome: .timeoutUSBPresent,
                title: "Your device lost connection",
                reason: "The connection dropped before your device was ready.",
                finding: "Your Garmin was found, then disconnected",
                steps: [cableStep, otherPortStep, connectAgainStep],
                note: retryNote
            )
        }
        let named = !detectedConflicts.isEmpty
        return ConnectIssueMessage(
            outcome: .timeoutUSBPresent,
            title: "Your device didn't get ready",
            // The subtitle says what Terento saw; the box heading introduces
            // the steps, and Try again is said once, in the note and button.
            reason: "Your Garmin is plugged in but didn't respond within 2 minutes.",
            finding: named
                ? "\(joinedNames(detectedConflicts)) \(detectedConflicts.count == 1 ? "is" : "are") running and may be using the device"
                : "Try these steps",
            steps: named
                ? [ConnectStep(systemImage: "xmark.app", text: "Quit \(joinedNames(detectedConflicts))"),
                   unlockStep, replugAfterWaitStep]
                : [unlockStep, otherPortStep, restartAndReconnectStep],
            note: retryNote
        )
    }

    static func forDevice(
        _ error: Error,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> String {
        let message = error.localizedDescription.lowercased()

        if message.contains("no mtp device") || message.contains("no garmin") {
            return "No Garmin device was found. Connect it and try again."
        }

        if message.contains("more than one garmin") {
            return "More than one Garmin device is connected. Leave only one connected and try again."
        }

        if isBusyConnectionError(message) {
            return usbConflictMessage(detectedConflicts: detectedConflicts)
        }

        if message.contains("storage") {
            return "The device connected, but it was not ready yet. Reconnect it and try again."
        }

        return "The Garmin device could not be connected. Reconnect it and try again."
    }

    static func forMapScan(
        _ error: Error,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> String {
        let message = error.localizedDescription.lowercased()

        if message.contains("no mtp device") || message.contains("no garmin") {
            return "The Garmin device was disconnected while reading its maps. Reconnect it and try again."
        }

        if isBusyConnectionError(message) {
            return usbConflictMessage(detectedConflicts: detectedConflicts)
        }

        if message.contains("catalog") || message.contains("metadata") {
            return "Map information is temporarily unavailable. Choose Refresh and try again."
        }

        return mapReadStopped
    }

    /// A map read that ended without a result. Also shown when the read was
    /// stopped before it finished.
    static let mapReadStopped = "The device's installed maps could not be read. Reconnect it and try again."

    static func forInstallation(
        _ error: Error,
        detectedConflicts: [String] = MTPConnectionConflictDiagnostics.runningApplicationNames()
    ) -> String {
        let message = error.localizedDescription.lowercased()
        if message.contains("no mtp device")
            || message.contains("no garmin")
            || message.contains("disconnect") {
            return "The Garmin device disconnected. Reconnect it, refresh its maps, and try again."
        }
        if message.contains("space") || message.contains("storage") {
            return "There is not enough available storage to install this map safely."
        }
        if isBusyConnectionError(message) {
            return usbConflictMessage(detectedConflicts: detectedConflicts)
        }
        return "The map could not be installed safely. Reconnect the device, refresh its maps, and try again."
    }

    /// Installation stopped before the current write because the watch's
    /// file-transfer session could not be opened: the condition detection
    /// reports as busy. The advice follows what was running then: the known
    /// apps by name, or, when none was running, a restart of the watch (it
    /// is then the watch itself that does not answer). Without that check
    /// (nil) the general advice stays. "No map was written" holds only when
    /// no earlier component of the operation wrote.
    static func installationWatchBusy(
        afterEarlierWrite: Bool,
        conflictingAppNames: [String]? = nil
    ) -> String {
        let advice: String
        switch conflictingAppNames {
        case nil:
            advice = "Your device may be in use by another app. Quit Garmin Express and similar apps, then try again."
        case let names? where names.isEmpty:
            advice = watchNotAnsweringAdvice
        case let names?:
            advice = conflictingAppsAdvice(names) + ", then try again."
        }
        return afterEarlierWrite ? advice : advice + " No map was written."
    }

    /// A busy session with none of the known apps running.
    static let watchNotAnsweringAdvice = "Your device is not responding. Unplug it, restart it, plug it back in and try again."

    /// "Garmin Express may be using your device. Quit it" (no end mark), for
    /// the failure text and the reconnect wait.
    static func conflictingAppsAdvice(_ appNames: [String]) -> String {
        var names: [String] = []
        for name in appNames where !names.contains(name) { names.append(name) }
        return "\(joinedNames(names)) may be using your device. Quit \(names.count == 1 ? "it" : "them")"
    }

    private static func isBusyConnectionError(_ message: String) -> Bool {
        // A failed read/session is not evidence that another app owns USB.
        // Only an explicit busy/claim result can support this suggestion.
        message.contains("libusb_error_busy")
            || message.contains("resource busy")
            || message.contains("already opened for exclusive access")
            || message.contains("libusb_claim_interface() = -6")
    }

    private static func usbConflictMessage(detectedConflicts: [String]) -> String {
        guard !detectedConflicts.isEmpty else {
            return "Reconnect your Garmin and try connecting again."
        }
        return "Close \(joinedNames(detectedConflicts)) and try connecting again."
    }

    private static func joinedNames(_ names: [String]) -> String {
        switch names.count {
        case 0:
            return ""
        case 1:
            return names[0]
        case 2:
            return "\(names[0]) and \(names[1])"
        default:
            return names.dropLast().joined(separator: ", ") + ", and " + names[names.count - 1]
        }
    }
}
