import Foundation

@main
struct UserFacingErrorMessageTests {
    static func main() {
        let openError = SyntheticError(message: "Garmin MTP device could not be opened")
        let genericMessage = UserFacingErrorMessage.forDevice(openError, detectedConflicts: ["MacDroid"])
        expect(!genericMessage.contains("MacDroid"), "generic open failure does not blame a running app")
        for error in ["PTP_ERROR_IO: failed to open session", "LIBMTP PANIC: Unable to initialize device", "libusb read failed", "error returned by libusb_claim_interface() = -3"] {
            let scanMessage = UserFacingErrorMessage.forMapScan(SyntheticError(message: error), detectedConflicts: ["MacDroid"])
            let installMessage = UserFacingErrorMessage.forInstallation(SyntheticError(message: error), detectedConflicts: ["MacDroid"])
            expect(!scanMessage.contains("MacDroid") && !installMessage.contains("MacDroid"), "unrelated post-install I/O failure has no app-conflict attribution")
        }
        expect(UserFacingErrorMessage.forDevice(
            SyntheticError(message: "libusb_claim_interface() = -6"), detectedConflicts: ["MacDroid"]
        ) == "Close MacDroid and try connecting again.", "explicit busy evidence uses agreed short message with actual app name")
        expect(UserFacingErrorMessage.forDevice(
            SyntheticError(message: "LIBUSB_ERROR_BUSY"), detectedConflicts: []
        ) == "Reconnect your Garmin and try connecting again.", "no detected app means no canned list")

        let detected = MTPConnectionConflictDiagnostics.detectedApplicationNames([
            MTPRunningApplication(bundleIdentifier: "com.garmin.renu.client", displayName: "Garmin Express"),
            MTPRunningApplication(bundleIdentifier: "com.vendor.openmtp", displayName: nil),
            MTPRunningApplication(bundleIdentifier: "com.adobe.LightroomClassicCC7", displayName: "Lightroom Classic"),
            MTPRunningApplication(bundleIdentifier: "com.eltima.MacDroid.AFTFinderSync", displayName: "AFTFinderSync", isUserApplication: false),
            MTPRunningApplication(bundleIdentifier: "com.eltima.MacDroid", displayName: "MacDroid", isUserApplication: false),
            MTPRunningApplication(bundleIdentifier: "app.terento.mac", displayName: "Terento"),
            MTPRunningApplication(bundleIdentifier: "com.getdropbox.dropbox", displayName: "Dropbox")
        ])
        expect(detected == ["Garmin Express"], "only running main apps with actual names are shown; helpers, invented labels and import-only apps excluded")
        expect(MTPConnectionConflictDiagnostics.detectedApplicationNames([
            MTPRunningApplication(bundleIdentifier: "com.garmin.renu.service", displayName: "Garmin Express Service",
                                  isUserApplication: false)
        ]) == ["Garmin Express"]
            && MTPConnectionConflictDiagnostics.detectedApplicationNames([
                MTPRunningApplication(bundleIdentifier: "com.garmin.renu.service", displayName: nil, isUserApplication: false),
                MTPRunningApplication(bundleIdentifier: "com.garmin.renu.client", displayName: "Garmin Express")
            ]) == ["Garmin Express"],
               "the Garmin Express background service is reported once, under the app's name")
        expect(MTPConnectionConflictDiagnostics.detectedApplicationNames([
            MTPRunningApplication(bundleIdentifier: "com.garmin.renu.service.helper", displayName: "Helper",
                                  isUserApplication: false),
            MTPRunningApplication(bundleIdentifier: "com.other.renu.service", displayName: "Garmin Express Service",
                                  isUserApplication: false)
        ]).isEmpty, "only the exact service identifier counts; other background processes stay unnamed")
        // 1.3.1: the same recognition as closed codes for a busy install (-5).
        expect(MTPConnectionConflictDiagnostics.detectedApplicationCodes([
            MTPRunningApplication(bundleIdentifier: "com.vendor.openmtp", displayName: "OpenMTP"),
            MTPRunningApplication(bundleIdentifier: "com.garmin.renu.service", displayName: nil, isUserApplication: false),
            MTPRunningApplication(bundleIdentifier: "com.garmin.renu.client", displayName: "Garmin Express"),
            MTPRunningApplication(bundleIdentifier: "com.apple.Preview", displayName: "Preview"),
            MTPRunningApplication(bundleIdentifier: "com.eltima.MacDroid.AFTFinderSync", displayName: "AFTFinderSync", isUserApplication: false)
        ]) == ["garmin_express", "garmin_express_service", "openmtp"],
               "running apps become closed codes in list order; helpers and unknown apps never do")
        expect(MTPConnectionConflictDiagnostics.detectedApplicationCodes([]).isEmpty
            && MTPConnectionConflictDiagnostics.knownCodes == ["garmin_express", "garmin_express_service", "openmtp",
                                                               "macdroid", "android_file_transfer", "image_capture"],
               "the code list is closed")
        let unchecked = UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: false)
        expect(unchecked == "Your device may be in use by another app. Quit Garmin Express and similar apps, then try again. No map was written.",
               "a busy watch without the running-app check keeps the general advice")
        expect(UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: false, conflictingAppNames: ["Garmin Express", "Garmin Express"])
               == "Garmin Express may be using your device. Quit it, then try again. No map was written.",
               "a busy watch names the running app once")
        expect(UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: true, conflictingAppNames: ["Garmin Express", "OpenMTP"])
               == "Garmin Express and OpenMTP may be using your device. Quit them, then try again.",
               "two running apps are both named; after an earlier write nothing claims no map was written")
        expect(UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: false, conflictingAppNames: [])
               == "Your device is not responding. Unplug it, restart it, plug it back in and try again. No map was written.",
               "a busy watch with no known app running asks for a restart of the watch")
        expect(MTPConnectionConflictDiagnostics.detectedApplicationNames([
            MTPRunningApplication(bundleIdentifier: "com.apple.Preview", displayName: "Preview"),
            MTPRunningApplication(bundleIdentifier: "com.apple.Photos", displayName: "Photos")
        ]).isEmpty, "a running Preview or Photos is not advice to close it")
        expect(UserFacingErrorMessage.forDevice(
            SyntheticError(message: "No Garmin MTP device detected"), detectedConflicts: ["OpenMTP"]
        ) == "No Garmin device was found. Connect it and try again.", "absent device does not blame an app")
        let namedTimeout = UserFacingErrorMessage.connectionTimeout(garminUSBPresent: true, detectedConflicts: ["MacDroid"])
        expect(namedTimeout.finding == "MacDroid is running and may be using the device"
            && namedTimeout.steps.first?.text == "Quit MacDroid",
               "USB-present connection timeout names the detected app first")
        expect(namedTimeout.steps.last?.text == "Unplug it for 5 seconds, then connect it again",
               "USB-present timeout with a named app keeps the replug step")
        let plainTimeout = UserFacingErrorMessage.connectionTimeout(garminUSBPresent: true, detectedConflicts: [])
        expect(plainTimeout.title == "Your device didn't get ready"
            && plainTimeout.reason == "Your Garmin is plugged in but didn't respond within 2 minutes."
            && plainTimeout.finding == "Try these steps"
            && plainTimeout.steps.map(\.text) == ["Unlock the device",
                                                  "Try another USB port or cable, plugged directly into the Mac",
                                                  "Restart the device, then connect it again"]
            && !plainTimeout.steps.contains { $0.text.contains("Try again") },
               "USB-present timeout without conflicts gives three short steps; Try again is said only by the note and button")
        let absentTimeout = UserFacingErrorMessage.connectionTimeout(garminUSBPresent: false, detectedConflicts: ["MacDroid"])
        expect(absentTimeout.title == "Your device lost connection" && !absentTimeout.text.contains("MacDroid"),
               "a timeout after the device dropped off USB has its own title and no unrelated conflict")
        expect(!absentTimeout.text.contains("charge-only"),
               "a device that was already detected is not told to swap a charge-only cable")
        expect(UserFacingErrorMessage.forConnectionTimeout(garminUSBPresent: false, detectedConflicts: [])
            != UserFacingErrorMessage.forConnectionTimeout(garminUSBPresent: true, detectedConflicts: []),
               "USB-absent and USB-present timeouts stay distinguishable")
        expect(UserFacingErrorMessage.forConnectionTimeout(garminUSBPresent: true, detectedConflicts: []) == plainTimeout.text
            && plainTimeout.text.hasPrefix(plainTimeout.reason + "\n" + plainTimeout.finding + "\n1. Unlock the device\n2. ")
            && plainTimeout.text.hasSuffix("\n" + plainTimeout.note),
               "the plain text is the reason, the finding, the numbered steps and the note")
        expect(!plainTimeout.text.contains("Quit") && !plainTimeout.text.contains("Close"),
               "connection timeout does not invent a competing application")
        expect(MTPConnectionConflictDiagnostics.detectedApplicationNames([
            MTPRunningApplication(bundleIdentifier: "com.eltima.MacDroid", displayName: "MacDroid")
        ]) == ["MacDroid"], "actual running MacDroid main application is detected")
        for outcome in [DeviceConnectOutcome.multipleDevices, .notMTPMode] {
            let final = UserFacingErrorMessage.forDetectionFailure(outcome, garminUSBPresent: true, detectedConflicts: ["MacDroid"])
            expect(!final.contains("MacDroid"), "\(outcome) final message does not blame a running app")
            let attention = UserFacingErrorMessage.detectionAttention(outcome, detectedConflicts: ["MacDroid"])!
            expect(!attention.text.contains("MacDroid"), "\(outcome) live message does not blame a running app")
        }
        expect(UserFacingErrorMessage.detectionAttention(.connected) == nil, "connected has no attention copy")
        testBusyNamesTheDetectedApp()
        testEveryProblemFollowsTheHelpBoxPattern()
        testEveryFailureHasItsOwnMessage()
        testUSBModeNamesTheMenuPath()
        print("PASS: focused error attribution and running application diagnostics")
    }

    /// The failures a detection episode can report, each with its own message.
    static let failureOutcomes = DeviceConnectOutcome.allCases.filter { $0 != .connected }
    /// The live states shown while detection keeps polling.
    static let attentionOutcomes: [DeviceConnectOutcome] = [.busy, .multipleDevices, .notMTPMode]
    /// SF Symbols the Connect page already uses for its help rows.
    static let connectSymbols: Set<String> = [
        "cable.connector", "desktopcomputer", "lock.open", "arrow.clockwise", "xmark.app",
        "arrow.triangle.2.circlepath", "gearshape"
    ]

    static func testBusyNamesTheDetectedApp() {
        let named = UserFacingErrorMessage.detectionFailure(.busy, garminUSBPresent: true,
                                                            detectedConflicts: ["Android File Transfer"])
        expect(named.finding == "Android File Transfer is running"
            && named.steps.first?.text == "Quit Android File Transfer" && !named.text.contains("Garmin Express"),
               "BUSY names the app the scan detected instead of Garmin Express")
        let both = UserFacingErrorMessage.detectionFailure(.busy, garminUSBPresent: true,
                                                           detectedConflicts: ["OpenMTP", "Garmin Express"])
        expect(both.finding == "OpenMTP and Garmin Express are running" && both.steps.first?.text == "Quit OpenMTP and Garmin Express",
               "BUSY names every detected app")
        let unnamed = UserFacingErrorMessage.detectionFailure(.busy, garminUSBPresent: true, detectedConflicts: [])
        expect(unnamed.steps.map(\.text) == ["Unlock the device", "Quit other apps that connect to your device",
                                             "Restart the device, then connect it again"]
            && !unnamed.text.contains("Garmin Express") && !unnamed.text.contains("in use"),
               "a connection that did not open, with no known app running, names no app and claims no use")
        expect(unnamed.note == "Terento checks again when you return to it, reconnect or click Try again."
            && named.note == "Terento checks again when Android File Transfer quits, or after you reconnect or click Try again."
            && both.note == "Terento checks again when OpenMTP and Garmin Express quit, or after you reconnect or click Try again.",
               "BUSY says which events start the one new check")
        expect(named.steps.last?.text == "Unplug the device and connect it again, or click Try again",
               "BUSY keeps the replug step")
        let liveNamed = UserFacingErrorMessage.detectionAttention(.busy, detectedConflicts: ["Android File Transfer"])!
        expect(liveNamed.finding == "Android File Transfer is running"
            && liveNamed.steps.map(\.text) == ["Quit Android File Transfer"] && !liveNamed.text.contains("Garmin Express"),
               "the live BUSY state names the detected app")
        let liveUnnamed = UserFacingErrorMessage.detectionAttention(.busy, detectedConflicts: [])!
        expect(liveUnnamed.title == "Your Garmin isn't connecting"
            && liveUnnamed.steps.map(\.text) == ["Unlock the device", "Quit other apps that connect to your device"]
            && !liveUnnamed.text.contains("Garmin Express") && !liveUnnamed.text.contains("busy"),
               "the live state without a detected app names no app and does not call the device busy")
        var scanned = false
        _ = UserFacingErrorMessage.detectionAttention(.multipleDevices, detectedConflicts: { scanned = true; return [] }())
        expect(!scanned, "only the BUSY attention reads the running applications")
    }

    /// Every final message: each failure outcome, plus a timeout that ended
    /// after the watch dropped off USB (the reachable USB-absent case).
    static var failureMessages: [(name: String, message: ConnectIssueMessage)] {
        failureOutcomes.map {
            ($0.rawValue, UserFacingErrorMessage.detectionFailure($0, garminUSBPresent: $0 != .timeoutNoUSB, detectedConflicts: []))
        } + [("timeoutUSBPresent without USB",
              UserFacingErrorMessage.detectionFailure(.timeoutUSBPresent, garminUSBPresent: false, detectedConflicts: []))]
    }

    /// Every problem uses the calm help-box pattern: a one-line title, one
    /// short sentence of what is wrong, then a box with a finding, icon
    /// steps and a note. Measured at the 920 pt minimum window: 29
    /// characters fill one 42 pt heading line, 64 characters one 19 pt
    /// description line.
    static func testEveryProblemFollowsTheHelpBoxPattern() {
        let live = attentionOutcomes.map {
            ("live \($0.rawValue)", UserFacingErrorMessage.detectionAttention($0, detectedConflicts: [])!)
        }
        for (name, message) in failureMessages + live {
            expect(message.title.count <= 29, "\(name) title fits one heading line at the minimum window width")
            expect(message.reason.count <= 64 && message.reason.hasSuffix(".")
                && !message.reason.dropLast().contains(". "),
                   "\(name) says what is wrong in one short sentence: \(message.reason)")
            expect(!message.finding.isEmpty && !message.finding.hasSuffix(".") && message.finding.count <= 60,
                   "\(name) leads the box with a short finding")
            expect(!message.steps.isEmpty && message.steps.allSatisfy {
                    connectSymbols.contains($0.systemImage ?? "") && !$0.text.hasSuffix(".") && !$0.text.isEmpty
                }, "\(name) lists its steps as icon bullets using Connect symbols")
            expect(message.note.hasSuffix(".") && !message.note.isEmpty, "\(name) ends the box with a note")
            for text in [message.title, message.reason, message.finding, message.note]
                + message.steps.filter({ $0 != UserFacingErrorMessage.usbModeStep }).map(\.text) {
                expect(!text.contains("MTP"), "\(name) describes the outcome, not MTP: \(text)")
                expect(!text.contains("adapter"), "\(name) does not rule out the adapter a USB-C Mac needs")
            }
        }
    }

    static func testEveryFailureHasItsOwnMessage() {
        var titles = Set<String>()
        for (outcome, message) in failureMessages {
            expect(titles.insert(message.title).inserted, "\(outcome) has a distinct title: \(message.title)")
            expect(message.title != "Couldn't connect to Garmin", "\(outcome) names the cause instead of the generic title")
            expect(message.steps.count >= 2, "\(outcome) has actionable steps before the retry")
            // The last step reconnects; Try again may be said only by the note
            // and the button (owner 2026-12-05: short steps, Try again once).
            let last = message.steps.last
            expect(["arrow.triangle.2.circlepath", "arrow.clockwise"].contains(last?.systemImage ?? "")
                    && (last?.text.hasSuffix("click Try again") == true || last?.text.hasSuffix("connect it again") == true),
                   "\(outcome) ends with how to retry")
            expect(message.outcome == .busy
                    ? message.note.hasSuffix("reconnect or click Try again.")
                    : message.note == "Terento checks again only after you reconnect or click Try again.",
                   "\(outcome) says detection resumes only after a reconnect or Try again")
        }
        for outcome in failureOutcomes {
            expect(UserFacingErrorMessage.forDetectionFailure(outcome, garminUSBPresent: true, detectedConflicts: [])
                == UserFacingErrorMessage.detectionFailure(outcome, garminUSBPresent: true, detectedConflicts: []).text,
                   "\(outcome) stores the same text as its structured message")
        }
        let stalled = UserFacingErrorMessage.detectionFailure(.failed, garminUSBPresent: true, detectedConflicts: [])
        expect(stalled.title == "Your device isn't responding"
            && stalled.steps.first?.text == "Unplug the device and wait 5 seconds",
               "a stalled read is named and gives the replug recovery step")
        expect(UserFacingErrorMessage.detectionFailure(.timeoutNoUSB, garminUSBPresent: true, detectedConflicts: []).title
            == "Your device isn't showing up", "TIMEOUT_NO_USB never claims the device was detected")
        let busy = UserFacingErrorMessage.detectionFailure(.busy, garminUSBPresent: true, detectedConflicts: ["OpenMTP"])
        expect(busy.title == "Your device may be in use" && busy.reason == "Another app may be using your device.",
               "BUSY is inferred from session-open failures, so it is not stated as fact")
        let unopened = UserFacingErrorMessage.detectionFailure(.busy, garminUSBPresent: true, detectedConflicts: [])
        expect(unopened.title == "Your device didn't connect"
            && unopened.reason == "Your Garmin is plugged in, but Terento couldn't connect to it.",
               "a connection that did not open is not called in use without a running known app")
        let noUSB = UserFacingErrorMessage.detectionFailure(.timeoutNoUSB, garminUSBPresent: false, detectedConflicts: [])
        expect(noUSB.finding == "Terento doesn't see a Garmin on USB yet"
            && noUSB.steps.contains(UserFacingErrorMessage.allowAccessoryStep)
            && UserFacingErrorMessage.allowAccessoryStep.text == "If your Mac asks to allow the accessory to connect, click Allow",
               "TIMEOUT_NO_USB does not claim nothing is plugged in and names the macOS accessory prompt")
        let live = attentionOutcomes.map { UserFacingErrorMessage.detectionAttention($0, detectedConflicts: [])! }
        expect(live.allSatisfy { !$0.text.contains("Try again") },
               "live states have no Try again; detection keeps polling")
    }

    static func testUSBModeNamesTheMenuPath() {
        let final = UserFacingErrorMessage.detectionFailure(.notMTPMode, garminUSBPresent: true, detectedConflicts: [])
        expect(final.title == "Not ready for file transfer",
               "NOT_MTP_MODE describes the outcome in the guide's words")
        expect(final.steps.contains(UserFacingErrorMessage.usbModeStep)
            && UserFacingErrorMessage.usbModeStep.text
                == "If your device has USB Mode (usually under Settings › System), choose MTP"
            && UserFacingErrorMessage.usbModeStep.systemImage == "gearshape",
               "NOT_MTP_MODE names the USB Mode menu path, hedged for models without it")
        let live = UserFacingErrorMessage.detectionAttention(.notMTPMode)!
        expect(live.steps.contains(UserFacingErrorMessage.usbModeStep),
               "the live NOT_MTP_MODE state names the same menu path")
    }

    private static func expect(_ condition: Bool, _ message: String) {
        if condition {
            print("PASS: \(message)")
        } else {
            print("FAIL: \(message)")
            exit(1)
        }
    }
}

private struct SyntheticError: LocalizedError {
    let message: String

    var errorDescription: String? { message }
}
