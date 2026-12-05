import Foundation
import AppKit
import SwiftUI
import LibMTPBridge

extension Bundle { static var module: Bundle { .main } }
private actor DiagnosticUploadRecorder: InstallationEvidenceUploading {
    private(set) var received: [InstallationEvidenceEvent] = []
    private(set) var attempts: [UUID] = []
    var failuresRemaining: Int
    var afterFirstUpload: (@Sendable () async -> Void)?
    func onFirstUpload(_ action: @escaping @Sendable () async -> Void) { afterFirstUpload = action }
    init(failuresRemaining: Int = 0) { self.failuresRemaining = failuresRemaining }
    func upload(_ event: InstallationEvidenceEvent) async throws {
        attempts.append(event.id)
        if failuresRemaining > 0 { failuresRemaining -= 1; throw URLError(.cannotConnectToHost) }
        received.append(event)
        if received.count == 1 { await afterFirstUpload?() }
    }
}
private struct NoNetworkStatisticsUploader: MapStatisticsEventUploading {
    func upload(_ event: MapStatisticsEvent) async throws {}
}
private struct AuthorizationSnapshotReader: DeviceSnapshotReader {
    func readSnapshot() throws -> DeviceSnapshot {
        DeviceSnapshot(manufacturer: "Garmin", model: "fenix 8 - 47mm", deviceVersion: "fixture",
            vendorID: 0x091e, productID: 0x51b8, storages: [], serialNumber: "1234567890")
    }
}

private actor DelayedAuthorizationResponse {
    private var released = false
    func release() { released = true }
    func wait() async throws {
        while !released { try await Task.sleep(for: .milliseconds(10)) }
    }
}

@main struct InstallationOperationDiagnosticsTests {
    @MainActor static var emittedFixtures: [InstallationEvidenceEvent] = []
    @MainActor static func main() async throws {
        try await testDelayedAuthorizationThroughConnectScreen()
        try testAwaitingConfirmationActionParity()
        try await testInvalidWriteProfileBeforeAcquisition()
        try await testEngineWithoutScreen()
        try await testReadBoundaryAndPresence()
        try await testBusySnapshotRetry()
        try await testObservedReadSurvivesCancellation()
        try testRetainedReadReport()
        try await testContextFreeContourPreflight()
        try await testContextualContours()
        try await testResultsAndPrivacy()
        try await testNativeWriteResultCode()
        try testNativeReadBackResultCode()
        try testSampledReadBackRetryPolicy()
        try await testPartialBatchAndPreflight()
        try await testEngineContourPreflightAttribution()
        try await testDisconnectAndCancellation()
        try await testRetryRestartAndConsent()
        try await testOptOutDuringUpload()
        try testInstallStatisticsFollowWriteBoundary()
        try await testCatalogRefreshUsesSharedMergedLoad()
        try await testInstallBlockedFunnel()
        if let output = ProcessInfo.processInfo.environment["TERENTO_DIAGNOSTIC_FIXTURE_OUTPUT"] {
            let encoder = JSONEncoder(); encoder.dateEncodingStrategy = .iso8601
            try encoder.encode(emittedFixtures).write(to: URL(fileURLWithPath: output))
        }
        print("PASS: operation diagnostic creation, persisted delivery, privacy and per-map outcomes")
    }
    static func check(_ condition: @autoclosure () -> Bool, _ message: String) {
        guard condition() else { fatalError(message) }
        print("PASS: \(message)")
    }
    static let identity = DeviceIdentity(manufacturer: "Garmin", model: "fenix 8 - 47mm", family: "fenix", variant: "47mm",
        usbVendorId: 0x091e, usbProductId: 0x51b8, firmware: "2244", storageCapacity: 32_000_000_000, freeSpace: 20_000_000_000,
        localHardwareIdentifier: "PRIVATE-UNIT-SERIAL", garminModelDescription: "fenix 8 - 47mm", garminModelPartNumber: "006-B4536-00")
    @MainActor static func testDelayedAuthorizationThroughConnectScreen() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policyData = try Data(contentsOf: policyURL)
        let delayed = DelayedAuthorizationResponse()
        let gate = MTPOperationGate()
        let device = DeviceEngine(transport: AuthorizationSnapshotReader(), operationGate: gate,
            compatibilityStatusClient: CompatibilityStatusClient(
                cache: CompatibilityStatusCache(fileURL: root.appendingPathComponent("compatibility.json")),
                dataLoader: { _ in throw URLError(.notConnectedToInternet) }),
            installationAuthorizationClient: InstallationAuthorizationClient(dataLoader: { request in
                try await delayed.wait()
                return (policyData, HTTPURLResponse(url: request.url!, statusCode: 200,
                    httpVersion: nil, headerFields: ["Content-Type": "application/json"])!)
            }))
        device.setPresenceMonitoringEnabled(false)
        device.readDevice()
        for _ in 0..<200 where !device.hasConnectedDevice {
            try await Task.sleep(for: .milliseconds(10))
        }
        guard let identity = device.currentInstallationIdentity else {
            fatalError("fixture device must become connected before mounting ConnectScreen")
        }
        check(device.hasConnectedDevice && !device.installationAuthorization.canInstall,
            "delayed policy leaves the connected Garmin initially unauthorized")
        let store = LocalInstallationEvidenceStore(rootURL: root)
        let evidence = InstallationEvidenceController(store: store, uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        let stats = MapStatisticsEventController(store: LocalMapStatisticsEventStore(rootURL: root),
            uploader: NoNetworkStatisticsUploader(), retryDelays: [0])
        let engine = MapEngine(operationGate: gate, statisticsController: stats, evidenceController: evidence,
            installationAuthorizationClient: InstallationAuthorizationClient(dataLoader: { _ in
                throw URLError(.cancelled)
            }))
        let lifecycle = MapLifecycleViewModel(deviceEngine: device, mapEngine: engine, operationGate: gate)
        // Mount the actual view after connection: its state observer must not
        // initiate a real MTP scan. Only the existing read-only inventory seam is used.
        _ = NSApplication.shared
        let window = NSWindow(contentRect: NSRect(x: -10000, y: -10000, width: 1100, height: 800),
            styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(rootView: ConnectScreen(deviceEngine: device, mapEngine: engine,
            lifecycleViewModel: lifecycle, evidenceController: evidence, mapStatisticsController: stats,
            appUpdateController: AppUpdateController()))
        window.orderFront(nil)
        defer {
            window.orderOut(nil)
            window.contentView = nil
            window.close()
            engine.resetForDisconnectedDevice()
            device.setPresenceMonitoringEnabled(false)
        }
        try await Task.sleep(for: .milliseconds(100))
        engine.setDiagnosticTestIdentity(identity, files: [garminRoot])
        let selection = plan()
        func availability() -> InstallReviewAvailability {
            InstallReviewAvailabilityResolver().resolve(plan: selection,
                deviceConnected: device.hasConnectedDevice,
                installationAuthorization: device.installationAuthorization,
                deviceIdentity: device.currentInstallationIdentity,
                mapScanReady: engine.state == .scanned, supportedInstallFlow: !selection.installItems.isEmpty,
                installationPhase: engine.installationPhase,
                hasValidatedArtifact: engine.validatedArtifact != nil, operationBusy: engine.isBusy || lifecycle.isBusy)
        }
        check(!availability().isEnabled && availability().userReason?.isEmpty == false,
            "ready scan with delayed authorization keeps Install blocked with a visible reason")
        await delayed.release()
        for _ in 0..<200 where !device.installationAuthorization.canInstall {
            try await Task.sleep(for: .milliseconds(10))
        }
        // Give SwiftUI its update pass; never call MapEngine's authorization
        // setter here. Removing ConnectScreen's onChange must break this test.
        try await Task.sleep(for: .milliseconds(100))
        check(device.currentInstallationIdentity == identity
            && device.installationAuthorization.matches(identity: identity),
            "delayed approval belongs to the same connected identity")
        check(availability() == .ready(.prepare), "delayed approval makes the real review resolver ready")
        engine.beginInstallation(plan: selection)
        check(engine.installationPhase == .preparing && engine.state == .acquiringArtifact
            && engine.installationErrorMessage == nil,
            "REGRESSION: production ConnectScreen propagation clears stale engine authorization and Install starts preparation")
        check(engine.mapStatisticsEvents.isEmpty && store.events().isEmpty,
            "authorization waiting and preparation start add no fresh-install failure evidence")
        // Cancel synchronously before the acquisition task gets a turn: this
        // regression stops at preparation and never downloads or touches USB.
        engine.resetForDisconnectedDevice()
    }

    @MainActor static func testAwaitingConfirmationActionParity() throws {
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policy = try JSONDecoder().decode(InstallationAuthorizationDocument.self,
            from: Data(contentsOf: policyURL))
        let authorization = InstallationAuthorizationState.approved(
            record: policy.devices[0], policyVersion: policy.policyVersion)
        let engine = MapEngine()
        engine.setDiagnosticTestIdentity(identity, phase: .awaitingConfirmation)
        engine.setInstallationAuthorization(authorization)
        let selection = plan()
        check(authorization.matches(identity: identity) && !engine.isBusy && selection.canContinue,
            "action-parity fixture has approved matching identity, ready scan and no busy operation")
        let availability = InstallReviewAvailabilityResolver().resolve(plan: selection,
            deviceConnected: true, installationAuthorization: authorization, deviceIdentity: identity,
            mapScanReady: engine.state == .scanned, supportedInstallFlow: true,
            installationPhase: engine.installationPhase, hasValidatedArtifact: true, operationBusy: engine.isBusy)
        // ConnectScreen routes both ready actions through beginInstallationAfterConsent
        // to this same engine entry point. Its idle guard must remain intact.
        engine.beginInstallation(plan: selection)
        check(engine.installationPhase == .awaitingConfirmation && engine.state == .scanned
            && engine.installationErrorMessage == nil && engine.mapStatisticsEvents.isEmpty,
            "review's beginInstallation route silently rejects the already-started phase without mutation or statistics")
        check(!availability.isEnabled && availability.userReason?.isEmpty == false,
            "REGRESSION: awaitingConfirmation cannot expose an executable CTA to the silently rejecting beginInstallation route")
    }

    static let garminRoot = DeviceFile(itemID: 1, parentID: 0, storageID: 7,
        path: "/GARMIN", filename: "Garmin", sizeBytes: 0, isFolder: true)

    @MainActor static func testInvalidWriteProfileBeforeAcquisition() async throws {
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policy = try JSONDecoder().decode(InstallationAuthorizationDocument.self, from: Data(contentsOf: policyURL))
        let authorization = InstallationAuthorizationState.approved(record: policy.devices[0], policyVersion: policy.policyVersion)
        let zeroStorage = DeviceFile(itemID: 1, parentID: 0, storageID: 0,
            path: "/GARMIN", filename: "GARMIN", sizeBytes: 0, isFolder: true)
        for files in [[], [zeroStorage], [garminRoot, garminRoot]] as [[DeviceFile]] {
            let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: root) }
            let store = LocalInstallationEvidenceStore(rootURL: root)
            let evidence = InstallationEvidenceController(store: store, uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
            let stats = MapStatisticsEventController(store: LocalMapStatisticsEventStore(rootURL: root),
                uploader: NoNetworkStatisticsUploader(), retryDelays: [0])
            let engine = MapEngine(statisticsController: stats, evidenceController: evidence)
            engine.setDiagnosticTestIdentity(identity, files: files)
            engine.setInstallationAuthorization(authorization)
            engine.beginInstallation(plan: plan())
            check(engine.state == .failed && engine.installationPhase == .failed && engine.acquisitionState == .idle,
                "invalid target stops the actual engine before acquisition")
            await engine.waitForDiagnosticDeliveryForTesting()
            check(store.events().count == 1 && store.events()[0].writeStarted == false
                && store.events()[0].failureStage == .preflight
                && store.events()[0].failureCode == InstallationFailure.unknownInstallTarget.rawValue,
                "invalid profile reports preparation failure with no write using the existing schema")
            emittedFixtures += store.events()
        }
    }

    @MainActor static func testEngineWithoutScreen() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LocalInstallationEvidenceStore(rootURL: root)
        let uploader = DiagnosticUploadRecorder()
        let evidence = InstallationEvidenceController(store: store, uploader: uploader, automaticRetryDelays: [0])
        let stats = MapStatisticsEventController(store: LocalMapStatisticsEventStore(rootURL: root), uploader: NoNetworkStatisticsUploader(), retryDelays: [0])
        let engine = MapEngine(statisticsController: stats, evidenceController: evidence)
        // Missing stable identity reaches a real pre-write failure, without device access.
        let unstable = DeviceIdentity(manufacturer: "Garmin", model: identity.model, family: identity.family, variant: identity.variant,
            usbVendorId: identity.usbVendorId, usbProductId: identity.usbProductId, firmware: identity.firmware,
            storageCapacity: identity.storageCapacity, freeSpace: identity.freeSpace)
        engine.setDiagnosticTestIdentity(unstable)
        let operationID = UUID()
        // Authorization precedes diagnostic-producing installation preflight.
        engine.beginInstallation(plan: plan(), operationId: operationID)
        check(engine.mapStatisticsEvents.isEmpty && store.events().isEmpty,
              "unavailable authorization blocks before installation diagnostics")
        check(engine.installationPhase == .failed
                && engine.installationErrorMessage?.contains("try again") == true,
              "authorization rejection surfaces a visible failure instead of a silent return")
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policy = try JSONDecoder().decode(InstallationAuthorizationDocument.self,
            from: Data(contentsOf: policyURL))
        let authorization = InstallationAuthorizationState.approved(
            record: policy.devices[0], policyVersion: policy.policyVersion)
        check(authorization.matches(identity: unstable), "catalog fixture matches diagnostic test identity")
        engine.resetForDisconnectedDevice()
        engine.setDiagnosticTestIdentity(unstable)
        engine.setInstallationAuthorization(authorization)
        engine.beginInstallation(plan: plan(), operationId: operationID)
        check(engine.installationPhase == .failed && engine.evidenceFailure == .stableWatchIdentityUnavailable
                && !engine.mapStatisticsEvents.contains { $0.eventType == .installFailed },
              "a pre-write identity failure creates no INSTALL_FAILED map result")
        // Reset all engine/view state before the queued upload gets a main-actor turn.
        engine.resetForDisconnectedDevice()
        await engine.waitForDiagnosticDeliveryForTesting()
        check(store.events().count == 1 && store.events()[0].operationId == operationID && store.events()[0].phaseOutcome == .failed,
              "REGRESSION: real engine creates a correlated device report without ConnectScreen, even after reset")
        check(store.events()[0].model == unstable.presentationModel && store.events()[0].writeStarted == false,
              "original model and observed pre-write facts survive reset")
        let received = await uploader.received
        check(received.count == 1 && store.pendingUploads().isEmpty, "actual controller sends the stored failure")
    }
    @MainActor static func testResultsAndPrivacy() async throws {
        var fixtures: [InstallationEvidenceEvent] = []
        for failure in [InstallationFailure.insufficientSpace, .preflightMTPReadFailed, .writeFailed, .hashMismatch, .deviceDisconnected] {
            let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: root) }
            let store = LocalInstallationEvidenceStore(rootURL: root)
            let upload = DiagnosticUploadRecorder()
            let controller = InstallationEvidenceController(store: store, uploader: upload, automaticRetryDelays: [0])
            let selection = plan()
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: selection, controller: controller)
            let package = selection.installItems[0].package
            let artifact = selection.selectedPackagePlans[0].artifactPlan.selectedArtifacts[0]
            let wrote = failure != .insufficientSpace && failure != .preflightMTPReadFailed
            let result = result(package: package, failure: failure, wrote: wrote)
            operation.record(result, packageID: package.id, artifactID: artifact.id)
            operation.record(result, packageID: package.id, artifactID: artifact.id)
            await operation.waitForDeliveryForTesting()
            let events = store.events()
            check(events.count == 1 && events[0].failureCode == failure.rawValue && events[0].phaseOutcome == .failed,
                  "one report for repeated \(failure.rawValue) callback")
            check(events[0].writeStarted == wrote, "writeStarted comes only from result diagnostics")
            check(events[0].failureStage == (failure == .hashMismatch ? .verify : ((failure == .insufficientSpace || failure == .preflightMTPReadFailed) ? .preflight : .write)),
                  "failure stage matches the failed operation")
            let received = await upload.received
            check(received == events, "persisted and uploaded reports match exactly")
            let payload = String(decoding: try JSONEncoder().encode(events), as: UTF8.self)
            check(!payload.contains("PRIVATE") && !payload.contains("/GARMIN") && !payload.contains("/Users") && !payload.contains("SECRET-RAW"),
                  "private identity, paths, hashes and native log text never enter the queue payload")
            fixtures += events
        }
        // Optional transport to the backend regression: actual encoded Swift reports.
        emittedFixtures += fixtures
    }
    @MainActor static func testNativeWriteResultCode() async throws {
        let error = MTPMapInstallationTransport.writeError(
            result: -7, message: "The selected map could not be transferred", createdItemID: nil)
        let context = error.failureContext
        check(context?.boundary == .write && context?.operation == .write
              && context?.classificationSource == .native && context?.resultKind == .nativeError
              && context?.nativeCodeNamespace == .terentoMapWrite && context?.nativeResultCode == -7
              && !error.isConfirmedDeviceDisconnected,
              "a generic native write failure keeps its write result code")
        check(context?.writeFailureStep == nil && context?.ptpResponseCode == nil,
              "without a native write observation no step or PTP response is invented")
        check(MTPMapInstallationTransport.writeError(
                result: Int32(TERENTO_MTP_MAP_TARGET_EXISTS), message: "", createdItemID: nil) == .targetAlreadyExists,
              "specific native write results keep their own failure")
        var failure = TerentoMTPWriteFailure()
        failure.step = Int32(TERENTO_WRITE_STEP_OBJECT_INFO)
        failure.ptp_response = 0x2019
        let rejected = MTPMapInstallationTransport.writeError(
            result: -7, message: "The selected map could not be transferred", createdItemID: nil, writeFailure: failure
        ).failureContext
        check(rejected?.nativeResultCode == -7 && rejected?.writeFailureStep == .objectInfo
              && rejected?.ptpResponseCode == 0x2019,
              "a send the device rejected before any data keeps its step and PTP response")
        failure.step = Int32(TERENTO_WRITE_STEP_OBJECT_DATA)
        failure.ptp_response = 0x02FF
        let data = MTPMapInstallationTransport.writeError(result: -7, message: "", createdItemID: 9, writeFailure: failure).failureContext
        check(data?.writeFailureStep == .objectData && data?.ptpResponseCode == 0x02FF,
              "a failed data phase keeps the Mac's PTP-layer error")
        failure.step = Int32(TERENTO_WRITE_STEP_SOURCE_OPEN)
        let opened = MTPMapInstallationTransport.writeError(result: -7, message: "", createdItemID: nil, writeFailure: failure).failureContext
        check(opened?.writeFailureStep == .sourceOpen && opened?.ptpResponseCode == nil,
              "a PTP response is kept only for the object-info and object-data steps")
        failure.step = 99
        check(MTPMapInstallationTransport.writeError(result: -7, message: "", createdItemID: nil, writeFailure: failure)
                .failureContext?.writeFailureStep == .unknown,
              "an unrecognized native step stays unknown")
        failure.step = Int32(TERENTO_WRITE_STEP_OBJECT_INFO)
        let refused = MTPMapInstallationTransport.writeError(
            result: Int32(TERENTO_MTP_MUTATION_REFUSED), message: "", createdItemID: nil, writeFailure: failure
        ).failureContext
        check(refused?.nativeResultCode == Int32(TERENTO_MTP_MUTATION_REFUSED)
              && refused?.writeFailureStep == nil && refused?.ptpResponseCode == nil,
              "an authorization refusal keeps its own code and never a send step")
        let encoded = String(decoding: try JSONEncoder().encode(rejected), as: UTF8.self)
        check(encoded.contains("\"writeFailureStep\":\"object_info\"") && encoded.contains("\"ptpResponseCode\":8217"),
              "the step and PTP response use the shared contract keys")
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LocalInstallationEvidenceStore(rootURL: root)
        let controller = InstallationEvidenceController(store: store, uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        let selection = plan()
        let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: selection, controller: controller)
        let package = selection.installItems[0].package
        let artifact = selection.selectedPackagePlans[0].artifactPlan.selectedArtifacts[0]
        operation.record(result(package: package, failure: .writeFailed, wrote: true, context: rejected),
                         packageID: package.id, artifactID: artifact.id)
        await operation.waitForDeliveryForTesting()
        let events = store.events()
        check(events.count == 1 && events[0].failureStage == .write
              && events[0].failureContext?.nativeCodeNamespace == .terentoMapWrite
              && events[0].failureContext?.nativeResultCode == -7
              && events[0].failureContext?.writeFailureStep == .objectInfo
              && events[0].failureContext?.ptpResponseCode == 0x2019,
              "the native write result, step and PTP response reach the installation report")
        emittedFixtures += events
    }

    static func testNativeReadBackResultCode() throws {
        let error = MTPMapInstallationTransport.verifyError(
            result: -11, message: "A sampled map region did not match the validated source")
        let context = error.failureContext
        check(context?.boundary == .readback && context?.operation == .readback
              && context?.classificationSource == .native && context?.resultKind == .nativeError
              && context?.nativeCodeNamespace == .terentoMapVerify && context?.nativeResultCode == -11
              && !error.isConfirmedDeviceDisconnected,
              "a generic native read-back failure keeps its read-back result code")
        check(MTPMapInstallationTransport.verifyError(
                result: Int32(TERENTO_MTP_MAP_REMOTE_FILE_MISSING), message: "") == .remoteFileMissing
              && MTPMapInstallationTransport.verifyError(
                result: Int32(TERENTO_MTP_MAP_OBJECT_ID_MISMATCH), message: "") == .objectIdentityMismatch,
              "specific native read-back results keep their own failure and retry behaviour")
        check(MTPMapInstallationTransport.verifyError(
                result: Int32(TERENTO_MTP_MAP_UNSUPPORTED_DEVICE), message: "") == .unsupportedDevice
              && MTPMapInstallationTransport.verifyError(
                result: Int32(TERENTO_MTP_MAP_IDENTITY_MISMATCH), message: "") == .liveIdentityMismatch,
              "unsupported-device and identity-mismatch read-back results keep their own failure")
        // The sampled read-back runs in the finishing worker; its error crosses
        // the JSON response file to the parent before the coordinator sees it.
        let encoded = try JSONEncoder().encode(MTPFinishingWorker.Response(error: error))
        let decoded = try MTPFinishingWorker.decodeResponse(encoded, operation: .samples)
        check(decoded.error == error && decoded.error?.failureContext == context
              && decoded.error?.failureContext?.nativeCodeNamespace == .terentoMapVerify
              && decoded.error?.failureContext?.nativeResultCode == -11,
              "the native read-back result survives the worker response round trip unchanged")
    }

    /// The one automatic second attempt after a sample read failure (-9).
    static func testSampledReadBackRetryPolicy() throws {
        typealias Policy = SampledReadBackRetryPolicy
        let readFailure = MTPMapInstallationTransport.verifyError(
            result: -9, message: "The sampled map could not be read.")
        let mismatch = MTPMapInstallationTransport.verifyError(
            result: -11, message: "A sampled map region did not match the validated source")
        let sessionNotOpened = MTPMapInstallationTransport.verifyError(
            result: -8, message: "The Garmin device session could not be opened.")
        func next(_ error: Error, worker: Bool = false, made: Int = 0, remaining: TimeInterval = 600) -> Policy.Repeat? {
            Policy.nextRepeat(after: error, isWorker: worker, repeatsMade: made, remainingVerificationTime: remaining)
        }
        check(readFailure.failureContext?.isSampledReadBackReadFailure == true
              && next(readFailure) == .sampleRead(timeout: 115),
              "a sample that could not be read is repeated once by the parent")
        check(next(readFailure, worker: true) == nil && next(InstallationTransportError.remoteFileMissing, worker: true) == nil,
              "a worker never repeats the read-back itself")
        check(next(readFailure, made: 1) == nil && next(InstallationTransportError.remoteFileMissing, made: 1) == nil
              && Policy.maximumRetries == 1,
              "after one repeat of either kind every failure is final")
        check(next(mismatch) == nil && mismatch.failureContext?.isSampledReadBackReadFailure == false,
              "a sampled mismatch is never repeated")
        check(next(sessionNotOpened) == nil, "an unopened read-back session is not repeated")
        let otherBoundary = InstallationTransportError.contextual(
            failure: .operationFailed, message: "write", createdItemID: nil,
            context: InstallationFailureContext(
                boundary: .write, classificationSource: .native, devicePresence: .unknown,
                operation: .write, executionMode: .inProcess, resultKind: .nativeError,
                nativeCodeNamespace: .terentoMapWrite, nativeResultCode: -9))
        check(next(otherBoundary) == nil
              && next(InstallationTransportError.deviceDisconnected("gone", createdItemID: nil)) == nil
              && next(InstallationTransportError.operationFailed("other", createdItemID: nil)) == nil
              && next(InstallationTransportError.liveIdentityMismatch) == nil,
              "only the read-back result -9 and a metadata lookup miss qualify")
        check(next(InstallationTransportError.remoteFileMissing) == .metadataLookup
              && next(InstallationTransportError.objectIdentityMismatch) == .metadataLookup
              && Policy.Repeat.metadataLookup.delay == 1,
              "a completed metadata lookup that missed the exact object is repeated after 1 s")
        check(Policy.delay == 5 && Policy.totalBudget == 120
              && Policy.retryTimeout(remainingVerificationTime: 600) == 115
              && Policy.retryTimeout(remainingVerificationTime: 60) == 55
              && Policy.retryTimeout(remainingVerificationTime: 5.5) == nil
              && next(readFailure, remaining: 5.5) == nil,
              "the wait and the second attempt stay within two minutes and within the verification budget")
        let afterRetry = Policy.failureAfterRetry(readFailure, retriesMade: 1) as? InstallationTransportError
        let unchanged = Policy.failureAfterRetry(readFailure, retriesMade: 0) as? InstallationTransportError
        let mismatchAfterRetry = Policy.failureAfterRetry(mismatch, retriesMade: 1) as? InstallationTransportError
        check(afterRetry?.failureContext?.retryCount == 1
              && afterRetry?.failureContext?.nativeResultCode == -9
              && afterRetry?.failureContext?.nativeCodeNamespace == .terentoMapVerify
              && afterRetry?.errorDescription == readFailure.errorDescription
              && unchanged == readFailure
              && mismatchAfterRetry?.failureContext?.nativeResultCode == -11
              && mismatchAfterRetry?.failureContext?.retryCount == 1,
              "a failure after the second attempt keeps its own result and records the retry")
        check((Policy.failureAfterRetry(
                InstallationTransportError.remoteFileMissing, retriesMade: 1) as? InstallationTransportError)
              == .remoteFileMissing,
              "a failure without a context is reported unchanged after the second attempt")

        // The loop itself, with a scripted device and a manual clock.
        final class Script {
            var outcomes: [Result<String, InstallationTransportError>]
            var clock: TimeInterval = 1_000
            var sleeps: [TimeInterval] = []
            var budgets: [TimeInterval] = []
            var events: [String] = []
            /// Every trace line as the finishing trace would receive it.
            var lines: [String] = []
            /// Seconds one attempt takes on the manual clock.
            var attemptDuration: TimeInterval = 2
            init(_ outcomes: [Result<String, InstallationTransportError>]) { self.outcomes = outcomes }
            var sessions: Int { budgets.count }
            func run(worker: Bool = false) -> Result<String, Error> {
                Result {
                    try SampledReadBackRetryPolicy.run(
                        isWorker: worker,
                        now: { self.clock },
                        sleep: { self.sleeps.append($0); self.clock += $0 },
                        trace: { event, details in
                            self.events.append(event)
                            self.lines.append("FINISH_TRACE swift event=\(event) \(details)")
                        }
                    ) { remaining in
                        self.budgets.append(remaining)
                        self.clock += self.attemptDuration
                        return try self.outcomes.removeFirst().get()
                    }
                }
            }
        }
        func failure(_ result: Result<String, Error>) -> InstallationTransportError? {
            if case .failure(let error) = result { return error as? InstallationTransportError }
            return nil
        }
        func value(_ result: Result<String, Error>) -> String? { try? result.get() }

        let firstTry = Script([.success("ok")])
        check(value(firstTry.run()) == "ok" && firstTry.sessions == 1 && firstTry.sleeps.isEmpty
              && firstTry.budgets == [600] && !firstTry.events.contains("readback_repeat_succeeded"),
              "a read-back that passes uses one session, no wait and the whole verification budget")

        let recovered = Script([.failure(readFailure), .success("ok")])
        check(value(recovered.run()) == "ok" && recovered.sessions == 2 && recovered.sleeps == [5]
              && recovered.budgets == [600, 115]
              && recovered.events == ["readback_attempt", "readback_failed", "readback_retry",
                                      "readback_attempt", "readback_repeat_succeeded"],
              "a sample read failure waits 5 s, repeats once within 120 s and records a repeat that passed")
        check(recovered.lines.count == 5
              && recovered.lines.allSatisfy { FinishingTrace.safeLine($0) == $0 }
              && recovered.lines[2] == "FINISH_TRACE swift event=readback_retry attempt=1 delay=5.0"
              && recovered.lines[4] == "FINISH_TRACE swift event=readback_repeat_succeeded attempt=2",
              "the finishing trace keeps every line of a repeated read-back, including the repeat that passed")

        let twice = Script([.failure(readFailure), .failure(readFailure), .success("never")])
        let twiceFailure = failure(twice.run())
        check(twice.sessions == 2 && twice.sleeps == [5] && twice.outcomes.count == 1
              && twiceFailure?.failureContext?.nativeResultCode == -9
              && twiceFailure?.failureContext?.retryCount == 1,
              "a second sample read failure is final after two sessions and reports one retry")

        let thenMismatch = Script([.failure(readFailure), .failure(mismatch)])
        let thenMismatchFailure = failure(thenMismatch.run())
        check(thenMismatch.sessions == 2 && thenMismatchFailure?.failureContext?.nativeResultCode == -11
              && thenMismatchFailure?.failureContext?.retryCount == 1,
              "a mismatch found by the repeat blocks as a mismatch")

        let mismatchFirst = Script([.failure(mismatch), .success("never")])
        check(failure(mismatchFirst.run())?.failureContext?.nativeResultCode == -11
              && mismatchFirst.sessions == 1 && mismatchFirst.sleeps.isEmpty
              && failure(Script([.failure(mismatch)]).run())?.failureContext?.retryCount == nil,
              "a mismatch is never repeated")

        let unopened = Script([.failure(sessionNotOpened), .success("never")])
        check(failure(unopened.run())?.failureContext?.nativeResultCode == -8 && unopened.sessions == 1,
              "an unopened session is never repeated")

        let lookupThenRead = Script([.failure(.remoteFileMissing), .failure(readFailure), .success("never")])
        let lookupThenReadFailure = failure(lookupThenRead.run())
        check(lookupThenRead.sessions == 2 && lookupThenRead.sleeps == [1]
              && lookupThenReadFailure?.failureContext?.nativeResultCode == -9
              && lookupThenReadFailure?.failureContext?.retryCount == 1,
              "a metadata repeat followed by a sample read failure ends after two sessions, not three")

        let readThenLookup = Script([.failure(readFailure), .failure(.remoteFileMissing), .success("never")])
        check(failure(readThenLookup.run()) == .remoteFileMissing && readThenLookup.sessions == 2
              && readThenLookup.sleeps == [5],
              "a sample repeat followed by a metadata miss ends after two sessions, not three")

        let lookupRecovered = Script([.failure(.objectIdentityMismatch), .success("ok")])
        check(value(lookupRecovered.run()) == "ok" && lookupRecovered.sessions == 2 && lookupRecovered.sleeps == [1]
              && lookupRecovered.budgets == [600, 597],
              "the metadata repeat keeps the original verification budget")

        let worker = Script([.failure(readFailure), .success("never")])
        let workerFailure = failure(worker.run(worker: true))
        check(worker.sessions == 1 && worker.sleeps.isEmpty && workerFailure == readFailure,
              "inside the worker a sample read failure is returned unchanged and never repeated")

        let late = Script([.failure(readFailure), .success("never")])
        late.attemptDuration = 596
        check(failure(late.run()) == readFailure && late.sessions == 1 && late.sleeps.isEmpty,
              "no repeat starts when the verification budget cannot hold the wait and an attempt")

        let slowRepeat = Script([.failure(readFailure), .failure(readFailure)])
        slowRepeat.attemptDuration = 100
        _ = slowRepeat.run()
        check(slowRepeat.budgets == [600, 115] && slowRepeat.clock == 1_000 + 100 + 5 + 100,
              "the repeat is told its own bound: the wait and the repeat end within 120 s of the failure")

        final class Recorder: @unchecked Sendable { var values: [UInt64] = [] }
        let recorder = Recorder()
        let monotonic = MonotonicTransferProgress { recorder.values.append($0.bytesTransferred) }
        for bytes in [0, 10, 20, 0, 5, 20, 25] as [UInt64] {
            monotonic.report(TransferProgress(bytesTransferred: bytes, totalBytes: 30))
        }
        check(recorder.values == [0, 10, 20, 25],
              "progress of a repeated read-back never moves backwards")

        let transportSource = try String(
            contentsOf: URL(fileURLWithPath: #filePath)
                .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
                .appendingPathComponent("Sources/TerentoPoC/Installation/MTPMapInstallationTransport.swift"),
            encoding: .utf8)
        check(transportSource.contains("return try SampledReadBackRetryPolicy.run(")
              && !transportSource.contains("readFailureRetriesMade")
              && !transportSource.contains("metadataRetriesMade"),
              "the read-back transport has no repeat count of its own")
    }

    @MainActor static func testEngineContourPreflightAttribution() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LocalInstallationEvidenceStore(rootURL: root)
        let controller = InstallationEvidenceController(store: store, uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        let selection = plan(regions: ["FRA", "LTU"], contours: true)
        let operationID = UUID()
        let operation = InstallationOperationDiagnostics(operationID: operationID, identity: identity,
            plan: selection, controller: controller)
        let engine = MapEngine(evidenceController: controller)
        engine.setOperationDiagnosticsForTesting(operation)
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policy = try JSONDecoder().decode(InstallationAuthorizationDocument.self, from: Data(contentsOf: policyURL))
        engine.setInstallationAuthorization(.approved(record: policy.devices[0], policyVersion: policy.policyVersion))
        let artifacts = Dictionary(uniqueKeysWithValues: selection.selectedPackagePlans.map { entry in
            (entry.item.package.id, Dictionary(uniqueKeysWithValues: entry.artifactPlan.selectedArtifacts.map { artifact in
                (artifact.id, ValidatedMapArtifact(artifactID: artifact.id, artifactKind: artifact.kind,
                    provider: entry.item.package.providerId, region: entry.item.package.regionId,
                    canonicalRegion: entry.item.package.canonicalRegionId, rawRelease: "2026-09",
                    version: entry.item.package.version, localIMGURL: root.appendingPathComponent(artifact.id),
                    installSizeBytes: 100, sha256: "fixture", sourcePackageURL: URL(string: "https://example.invalid/map.img")!,
                    catalogPackageID: entry.item.package.id, targetFilename: "terento-fixture.img",
                    downloadSizeBytes: 100, catalogDownloadSizeBytes: 100, downloadSizeMatchesCatalog: true,
                    packageFormat: .rawIMG))
            }))
        })
        await engine.preparePreflightForTesting(plan: selection, identity: identity, artifacts: artifacts) { request in
            result(package: request.selectedMap,
                failure: request.artifact?.artifactKind == .contours ? .insufficientSpace : nil,
                wrote: false, confirmation: request.artifact?.artifactKind == .main)
        }
        check(!engine.mapStatisticsEvents.contains { $0.eventType == .installFailed },
            "a preflight failure never reached the device write boundary and creates no INSTALL_FAILED")
        let events = store.events().sorted { $0.mapResultIndex! < $1.mapResultIndex! }
        check(events.count == 2 && events[0].mapResultIndex == 0 && events[0].phaseOutcome == .failed
            && events[1].mapResultIndex == 1 && events[1].phaseOutcome == .notStarted,
            "actual engine diagnostics attribute contour preparation failure to A and leave B not started")
    }

    @MainActor static func testPartialBatchAndPreflight() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root), uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        let selection = plan(regions: ["FRA", "LTU", "DEU"], contours: true)
        let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: selection, controller: controller)
        let a = selection.selectedPackagePlans[0], b = selection.selectedPackagePlans[1]
        for artifact in a.artifactPlan.selectedArtifacts {
            operation.record(result(package: a.item.package, failure: nil, wrote: true), packageID: a.item.package.id, artifactID: artifact.id)
        }
        operation.record(result(package: b.item.package, failure: nil, wrote: true), packageID: b.item.package.id, artifactID: b.artifactPlan.selectedArtifacts[0].id)
        operation.record(result(package: b.item.package, failure: .hashMismatch, wrote: true), packageID: b.item.package.id, artifactID: b.artifactPlan.selectedArtifacts[1].id)
        check(controller.store.events().count == 3,
              "finished results are durable before the delivery task runs, so a quit cannot lose them")
        await operation.waitForDeliveryForTesting()
        let events = controller.store.events().sorted { $0.mapResultIndex! < $1.mapResultIndex! }
        check(events.map(\.phaseOutcome) == [.succeeded, .succeeded, .notStarted], "main success survives context-free failed contour; later map NOT_STARTED")
        check(events[1].optionalComponentFailureCode == InstallationFailure.hashMismatch.rawValue
            && events[1].optionalComponentFailureStage == .verify && events[1].failureStage == nil,
              "failed contour details are retained instead of successful main-component details")
        check(events[2].writeStarted == false && events[2].nativeFailureCode == nil,
              "NOT_STARTED never inherits another map's native error or write evidence")
        check(Set(events.map(\.operationId)).count == 1 && events.allSatisfy { $0.selectedMapCount == 3 },
              "batch retains one operation and original per-map indices")
        let preflight = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: selection, controller: controller)
        preflight.record(result(package: a.item.package, failure: nil, wrote: false, confirmation: true), packageID: a.item.package.id, artifactID: a.artifactPlan.selectedArtifacts[0].id)
        preflight.failed(index: 1, stage: .preflight, failure: .insufficientSpace)
        await preflight.waitForDeliveryForTesting()
        let beforeWrite = controller.store.events().filter { $0.operationId == preflight.operationID }.sorted { $0.mapResultIndex! < $1.mapResultIndex! }
        check(beforeWrite.map(\.phaseOutcome) == [.notStarted, .failed, .notStarted],
              "successful preflight does not become a failed or successful installation")
        let afterSuccess = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: plan(regions: ["FRA", "LTU"]), controller: controller)
        let pair = plan(regions: ["FRA", "LTU"])
        afterSuccess.record(result(package: pair.installItems[0].package, failure: nil, wrote: true), packageID: pair.installItems[0].package.id,
            artifactID: pair.selectedPackagePlans[0].artifactPlan.selectedArtifacts[0].id)
        afterSuccess.failed(index: 1, stage: .preflight, failure: .preflightMTPReadFailed,
            native: .preflightMTPReadFailed,
            context: InstallationFailureContext(boundary: .initialInventory,
                classificationSource: .derived, devicePresence: .unknown, operation: .inventory))
        await afterSuccess.waitForDeliveryForTesting()
        let unexpected = controller.store.events().filter { $0.operationId == afterSuccess.operationID }
        check(unexpected.contains { $0.phaseOutcome == .succeeded } && unexpected.contains { $0.failureCode == "INSTALL_FAILED_PREFLIGHT_MTP_READ" && $0.writeStarted == false },
              "later read failure preserves earlier success and does not guess a disconnect")
    }
    @MainActor static func testContextFreeContourPreflight() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root),
            uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        for thrownFailure in [false, true] {
            let selection = plan(contours: true)
            let packagePlan = selection.selectedPackagePlans[0]
            let package = packagePlan.item.package
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                plan: selection, controller: controller)
            operation.record(result(package: package, failure: nil, wrote: true),
                packageID: package.id, artifactID: packagePlan.artifactPlan.mainArtifact!.id)
            if thrownFailure {
                operation.failed(index: 0, stage: .preflight, failure: .insufficientSpace,
                    componentKind: .contours)
            } else {
                operation.record(result(package: package, failure: .insufficientSpace, wrote: false),
                    packageID: package.id, artifactID: packagePlan.artifactPlan.optionalArtifacts[0].id)
            }
            await operation.waitForDeliveryForTesting()
            let event = controller.store.events().first { $0.operationId == operation.operationID }!
            check(event.phaseOutcome == .succeeded && event.failureStage == nil && event.failureCode == nil
                && event.optionalComponentOutcome == "FAILED" && event.optionalComponentSelected == true
                && event.optionalComponentFailureStage == .preflight
                && event.optionalComponentFailureCode == InstallationFailure.insufficientSpace.rawValue
                && event.failureContext == nil && event.originalFailureContext == nil
                && event.writeStarted == true,
                "context-free contours preflight failure preserves main success without fabricated context")
            emittedFixtures.append(event)
        }
    }

    @MainActor static func testRetainedReadReport() throws {
        let observed = InstallationFailureContext(boundary: .initialSnapshot, classificationSource: .derived,
            devicePresence: .unknown, operation: .snapshot, executionMode: .inProcess,
            resultKind: .nativeError, nativeCategory: .detection,
            nativeCodeNamespace: .terentoSnapshot, nativeResultCode: -2, componentKind: .main)
        let error = InstallationTransportError.contextual(failure: .operationFailed,
            message: "PRIVATE-NATIVE-TEXT /Users/private/map.img", createdItemID: nil, context: observed)
        let engine = MapEngine()
        engine.retainReadFailureContext(error)
        check(engine.installationResult == nil && engine.evidenceFailureContext == observed
            && engine.evidenceFailure == .preflightMTPReadFailed && engine.evidenceFailureStage == .preflight
            && engine.evidenceNativeFailureCode == .preflightMTPReadFailed
            && engine.evidenceOriginalFailureContext == nil,
            "initial read evidence is retained without a coordinator result")
        let report = InstallationIssueReport.generate(identity: identity, maps: [], stage: "preflight",
            error: engine.evidenceFailure?.userLabel, operationID: UUID(),
            failureStages: [engine.evidenceFailureStage!.rawValue],
            errorCodes: [engine.evidenceFailure!.rawValue], writeStarted: false,
            failureContext: engine.evidenceFailureContext,
            originalFailureContext: engine.evidenceOriginalFailureContext)
        check(report.body.contains("initial_snapshot") && report.body.contains("detection")
            && report.body.contains("terento_snapshot") && report.body.contains("-2")
            && !report.body.contains("PRIVATE-NATIVE-TEXT") && !report.body.contains("/Users/private"),
            "local initial-read report uses retained bounded native evidence")
        check(!MapEngine.isObservedCancellation(error) && MapEngine.isObservedCancellation(CancellationError()),
            "actual error provenance distinguishes concrete failure from CancellationError")
        let cancelled = MTPFinishingWorker.failure(for: .inventory, kind: .cancelled)
        check(MapEngine.isObservedCancellation(cancelled), "native cancellation remains an observed cancellation")
    }

    @MainActor static func testObservedReadSurvivesCancellation() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root),
            uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        let observed = InstallationFailureContext(boundary: .initialSnapshot, classificationSource: .derived,
            devicePresence: .unknown, operation: .snapshot, executionMode: .inProcess,
            resultKind: .nativeError, nativeCategory: .detection,
            nativeCodeNamespace: .terentoSnapshot, nativeResultCode: -2, componentKind: .main)
        for laterAbsence in [false, true] {
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                plan: plan(), controller: controller)
            if laterAbsence { operation.deviceDisconnected() }
            operation.failed(index: 0, stage: .preflight, failure: .preflightMTPReadFailed,
                native: .preflightMTPReadFailed, cancelled: true, context: observed)
            await operation.waitForDeliveryForTesting()
            let event = controller.store.events().first { $0.operationId == operation.operationID }!
            check(event.failureCode == InstallationFailure.preflightMTPReadFailed.rawValue
                && event.nativeFailureCode == .preflightMTPReadFailed && event.errorCategory == .transport
                && event.failureContext == observed && event.failureStage == .preflight
                && event.writeStarted == false && event.cleanupAttempted == false,
                "concrete native read failure survives later task cancellation and presence invalidation")
            emittedFixtures.append(event)
        }
        let cancelled = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
            plan: plan(), controller: controller)
        cancelled.failed(index: 0, stage: .preflight, failure: .preflightMTPReadFailed,
            native: .preflightMTPReadFailed, cancelled: true,
            context: InstallationFailureContext(boundary: .prewriteInventory, classificationSource: .derived,
                devicePresence: .unknown, operation: .inventory, resultKind: .cancelled))
        await cancelled.waitForDeliveryForTesting()
        check(!controller.store.events().contains { $0.operationId == cancelled.operationID },
              "actual native cancellation remains cancellation despite preflight mapping")
    }

    @MainActor static func testContextualContours() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root),
            uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        for cleanupFailed in [false, true] {
            let selection = plan(contours: true)
            let packagePlan = selection.selectedPackagePlans[0]
            let package = packagePlan.item.package
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                plan: selection, controller: controller)
            operation.record(result(package: package, failure: nil, wrote: true, cleanupSucceeded: cleanupFailed),
                packageID: package.id, artifactID: packagePlan.artifactPlan.mainArtifact!.id)
            let protection = InstallationFailureContext(boundary: .postwriteProtection,
                classificationSource: .derived, devicePresence: .unknown, operation: .protectionCheck,
                resultKind: .protectionFailed,
                protection: InstallationProtectionContext(protectionBoundary: .postWrite,
                    protectionReason: .preexistingObjectChanged, stableIdentityComparisonVersion: 1,
                    beforeObjectCount: 3, afterObjectCount: 4, changedObjectCount: 1))
            let terminal = cleanupFailed ? InstallationFailureContext(boundary: .cleanup,
                classificationSource: .derived, devicePresence: .unknown, operation: .cleanup,
                executionMode: .worker, resultKind: .timeout) : protection
            operation.record(result(package: package, failure: cleanupFailed ? .cleanupFailed : .protectionViolation,
                wrote: true, context: terminal, original: cleanupFailed ? protection : nil),
                packageID: package.id, artifactID: packagePlan.artifactPlan.optionalArtifacts[0].id)
            await operation.waitForDeliveryForTesting()
            let event = controller.store.events().first { $0.operationId == operation.operationID }!
            check(event.phaseOutcome == .succeeded && event.failureStage == nil
                && event.optionalComponentSelected == true && event.optionalComponentOutcome == "FAILED"
                && event.failureContext?.componentKind == .contours
                && event.optionalComponentFailureStage == (cleanupFailed ? .cleanup : .verify),
                "successful main retains explicit failing-contours boundary and outcome")
            check(event.originalFailureContext?.protection == (cleanupFailed ? protection.protection : nil),
                "cleanup retains original protection observation")
            if cleanupFailed {
                check(event.cleanupSucceeded == true && event.originalFailureContext?.componentKind == .contours,
                      "aggregate cleanup success does not erase contour cleanup failure")
            }
            emittedFixtures.append(event)
        }
    }

    /// Install-start snapshot -5 is retried like detection; nothing else is.
    @MainActor static func testBusySnapshotRetry() async throws {
        func nativeError(_ code: Int32, category: Int32) -> Error {
            MTPTransport.nativeReadError(message: "Garmin MTP device could not be opened", result: code,
                operation: .snapshot, namespace: .terentoSnapshot, boundary: .initialSnapshot, category: category)
        }
        var calls = 0
        var waits: [Duration] = []
        let value: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
            wait: { waits.append($0) }) {
            calls += 1
            if calls < 3 { throw nativeError(-5, category: 2) }
            return 7
        }
        check(value == 7 && calls == 3 && waits == [.seconds(2), .seconds(2)],
              "a busy session that frees up within the retries is read after 2 s waits")

        calls = 0; waits = []
        do {
            let _: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
                wait: { waits.append($0) }) {
                calls += 1
                throw nativeError(-5, category: 2)
            }
            fatalError("read unexpectedly succeeded")
        } catch {
            let classified = MapEngine.readFailureDiagnostic(error)
            check(calls == Int(MapEngine.busySnapshotRetryLimit) + 1 && waits.count == Int(MapEngine.busySnapshotRetryLimit),
                  "a session still busy is read once plus the retry limit, never more")
            check(classified?.failure == .preflightMTPReadFailed && classified?.context.isWatchSessionBusy == true
                  && classified?.context.retryCount == MapEngine.busySnapshotRetryLimit
                  && classified?.context.boundary == .initialSnapshot && classified?.context.componentKind == .main,
                  "the final busy failure keeps its classification and counts the retries")
            check(MapEngine.watchBusyMessage(classified) != nil, "the final busy failure keeps the busy-watch message")
        }

        // A -5 that took 10 s or more means the watch did not answer while
        // the session opened: no 2 s retries that would each wait as long.
        for (attemptSeconds, busyFirst) in [(15, 0), (10, 0), (15, 2)] {
            calls = 0; waits = []
            let base = ContinuousClock.now
            var clockReads = 0
            do {
                let _: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
                    wait: { waits.append($0) },
                    now: {
                        // Start/end per attempt: fast busy attempts take 1 s, the slow one takes attemptSeconds.
                        clockReads += 1
                        let attempt = (clockReads - 1) / 2
                        let seconds = attempt < busyFirst ? 1 : attemptSeconds
                        return base.advanced(by: Duration.seconds(clockReads % 2 == 0 ? seconds : 0) + Duration.seconds(100 * attempt))
                    }) {
                    calls += 1
                    throw nativeError(-5, category: 2)
                }
                fatalError("read unexpectedly succeeded")
            } catch {
                let classified = MapEngine.readFailureDiagnostic(error)
                check(calls == busyFirst + 1 && waits.count == busyFirst,
                      "a busy attempt of \(attemptSeconds) s after \(busyFirst) quick ones is not retried")
                check(classified?.context.isWatchSessionBusy == true
                      && classified?.context.retryCount == UInt8(busyFirst)
                      && MapEngine.watchBusyMessage(classified) != nil,
                      "a watch that did not answer keeps the busy classification, retries so far and message")
            }
        }
        calls = 0; waits = []
        var quickClockReads = 0
        let quickBase = ContinuousClock.now
        let quick: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
            wait: { waits.append($0) },
            now: { quickClockReads += 1; return quickBase.advanced(by: .milliseconds(9_999 * (quickClockReads % 2 == 0 ? 1 : 0))) }) {
            calls += 1
            if calls < 3 { throw nativeError(-5, category: 2) }
            return 3
        }
        check(quick == 3 && calls == 3 && waits.count == 2, "a busy attempt under 10 s is still retried")

        for code in [Int32(-2), -3, -10] {
            calls = 0; waits = []
            do {
                let _: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
                    wait: { waits.append($0) }) {
                    calls += 1
                    throw nativeError(code, category: 1)
                }
                fatalError("read unexpectedly succeeded")
            } catch {
                check(calls == 1 && waits.isEmpty && MapEngine.readFailureDiagnostic(error)?.context.retryCount == nil,
                      "snapshot \(code) is not retried")
            }
        }

        // The batch reads an initial snapshot per component; each one has its
        // own budget, so a busy contour read after the main map is not cut short.
        var readsByComponent: [InstallationFailureContext.ComponentKind: Int] = [:]
        waits = []
        for component in [InstallationFailureContext.ComponentKind.main, .contours] {
            let value: Int = try await MapEngine.readInitialSnapshot(componentKind: component,
                wait: { waits.append($0) }) {
                readsByComponent[component, default: 0] += 1
                if readsByComponent[component]! <= 4 { throw nativeError(-5, category: 2) }
                return 1
            }
            check(value == 1, "the \(component) snapshot is read after its own busy retries")
        }
        check(readsByComponent == [.main: 5, .contours: 5] && waits.count == 8,
              "retries are counted per component, not across the batch")
        readsByComponent = [:]
        do {
            let _: Int = try await MapEngine.readInitialSnapshot(componentKind: .contours, wait: { _ in }) {
                readsByComponent[.contours, default: 0] += 1
                throw nativeError(-5, category: 2)
            }
            fatalError("read unexpectedly succeeded")
        } catch {
            let classified = MapEngine.readFailureDiagnostic(error)
            check(classified?.context.componentKind == .contours
                  && classified?.context.retryCount == MapEngine.busySnapshotRetryLimit,
                  "a contour snapshot still busy names the contours and its own retries")
        }

        // Cancelling the operation ends the wait: no further read, and the
        // cancellation is reported as such, not as a busy watch.
        calls = 0
        do {
            let _: Int = try await MapEngine.readInitialSnapshot(componentKind: .main,
                wait: { _ in throw CancellationError() }) {
                calls += 1
                throw nativeError(-5, category: 2)
            }
            fatalError("read unexpectedly succeeded")
        } catch {
            check(calls == 1 && error is CancellationError && MapEngine.isObservedCancellation(error),
                  "a cancelled wait stops the retries as a cancellation")
        }
        let reads = BusyReadCounter()
        let cancelled = Task { () -> Int in
            try await MapEngine.readInitialSnapshot(componentKind: .main) {
                reads.increment()
                throw nativeError(-5, category: 2)
            }
        }
        cancelled.cancel()
        do {
            _ = try await cancelled.value
            fatalError("read unexpectedly succeeded")
        } catch {
            check(error is CancellationError && reads.value == 1,
                  "a cancelled install does not sleep through the remaining retries")
        }
    }

    private final class BusyReadCounter: @unchecked Sendable {
        private let lock = NSLock()
        private var count = 0
        func increment() { lock.lock(); count += 1; lock.unlock() }
        var value: Int { lock.lock(); defer { lock.unlock() }; return count }
    }

    @MainActor static func testReadBoundaryAndPresence() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root),
            uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        var category: Int32 = 0
        let snapshotResult = terento_mtp_read_snapshot_diagnostic(nil, nil, 0, &category)
        check(snapshotResult == -1
            && category == TERENTO_READ_INVALID_ARGUMENT,
            "native invalid snapshot argument retains category without opening a device")
        check(terento_mtp_read_file_inventory_diagnostic(nil, nil, 0, &category) == -1
            && category == TERENTO_READ_INVALID_ARGUMENT,
            "native invalid inventory argument retains category without opening a device")
        let observedNative = MTPTransport.nativeReadError(message: "PRIVATE-NATIVE-TEXT",
            result: snapshotResult, operation: .snapshot, namespace: .terentoSnapshot,
            boundary: .initialSnapshot, category: category)
        let nativeOperation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
            plan: plan(), controller: controller)
        let nativePlan = plan().selectedPackagePlans[0]
        nativeOperation.record(result(package: nativePlan.item.package, failure: .preflightMTPReadFailed,
            wrote: false, context: observedNative.failureContext),
            packageID: nativePlan.item.package.id, artifactID: nativePlan.artifactPlan.mainArtifact!.id)
        await nativeOperation.waitForDeliveryForTesting()
        let nativeEvent = controller.store.events().first { $0.operationId == nativeOperation.operationID }!
        check(nativeEvent.failureContext?.classificationSource == .native
            && nativeEvent.failureContext?.nativeCategory == .invalidArgument
            && nativeEvent.failureContext?.nativeResultCode == snapshotResult
            && nativeEvent.failureContext?.componentKind == .main,
            "actual C category survives Swift error, component wrapper and persisted evidence")
        emittedFixtures.append(nativeEvent)
        let categories: [InstallationFailureContext.NativeCategory] = [
            .detection, .sessionOpen, .storageRead, .inventoryRead, .objectRead, .allocation, .invalidArgument
        ]
        for (index, expected) in categories.enumerated() {
            let error = MTPTransport.nativeReadError(message: "PRIVATE-NATIVE-TEXT", result: -2,
                operation: .snapshot, namespace: .terentoSnapshot, boundary: .initialSnapshot,
                category: Int32(index + 1))
            check(error.failureContext?.nativeCategory == expected
                && error.failureContext?.classificationSource == .native
                && error.failureContext?.nativeResultCode == -2,
                "observed category is retained independently of overloaded native result")
        }
        for boundary in [InstallationFailureContext.Boundary.initialSnapshot, .initialInventory, .prewriteInventory] {
            var calls = 0
            do {
                let _: Int = try MapEngine.readAtInstallationBoundary(boundary, componentKind: .main) {
                    calls += 1
                    throw MTPTransportError.readFailed("No such file; private native text")
                }
                fatalError("read unexpectedly succeeded")
            } catch {
                guard let classified = MapEngine.readFailureDiagnostic(error) else { fatalError("lost read context") }
                check(classified.failure == .preflightMTPReadFailed && classified.context.devicePresence == .unknown,
                      "known read boundary is transport failure without inferred disconnect")
                let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                    plan: plan(), controller: controller)
                operation.failed(index: 0, stage: .preflight, failure: classified.failure,
                    native: classified.native, context: classified.context)
                await operation.waitForDeliveryForTesting()
                let event = controller.store.events().first { $0.operationId == operation.operationID }!
                emittedFixtures.append(event)
                check(event.failureCode == classified.failure.rawValue && event.errorCategory == .transport
                    && event.failureStage == .preflight && event.writeStarted == false
                    && event.cleanupAttempted == false && event.remoteObjectCreated == false,
                    "local classification equals uploaded classification with no write or cleanup facts")
                let encoded = try JSONEncoder().encode(event)
                let decoded = try JSONDecoder().decode(InstallationEvidenceEvent.self, from: encoded)
                check(decoded.failureContext == classified.context && !String(decoding: encoded, as: UTF8.self).contains("private native"),
                      "structured context survives queue serialization without native text")
            }
            check(calls == 1, "read observation adds no probe or retry")
        }
        for (code, category, busy) in [(Int32(-5), Int32(2), true), (-10, 3, false)] {
            do {
                let _: Int = try MapEngine.readAtInstallationBoundary(.initialSnapshot, componentKind: .main) {
                    throw MTPTransport.nativeReadError(message: "Garmin MTP device could not be opened", result: code,
                        operation: .snapshot, namespace: .terentoSnapshot, boundary: .initialSnapshot, category: category)
                }
                fatalError("read unexpectedly succeeded")
            } catch {
                let classified = MapEngine.readFailureDiagnostic(error)
                check(classified?.failure == .preflightMTPReadFailed && classified?.context.isWatchSessionBusy == busy,
                      "only snapshot -5 is a busy device session at the install boundary")
                check(MapEngine.watchBusyMessage(classified) == (busy ? UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: false) : nil),
                      "a busy device session gets the busy-watch message; other read failures keep theirs")
                if busy {
                    check(MapEngine.watchBusyMessage(classified)?.contains("No map was written") == true,
                          "a busy session before any write says no map was written")
                    // First component written, then the next snapshot returns -5.
                    let package = plan().installItems[0].package
                    let earlier = [Self.result(package: package, failure: nil, wrote: true)]
                    let wrote = MapEngine.wroteAnyComponent(earlier)
                    check(wrote && !MapEngine.wroteAnyComponent([Self.result(package: package, failure: .insufficientSpace, wrote: false)]),
                          "only a component that reached the device counts as an earlier write")
                    let message = MapEngine.watchBusyMessage(classified, afterEarlierWrite: wrote)
                    check(message?.contains("in use by another app") == true && message?.contains("No map was written") == false,
                          "a busy session after an earlier component was written does not claim no map was written")
                    // 1.3.1: the failure records which known apps were running.
                    let named = MapEngine.readFailureDiagnostic(MapEngine.addingConflictingApps(to: error,
                        running: { [.garminExpressService, .garminExpressService] }))
                    check(named?.context.conflictingApps == [.garminExpressService]
                          && named?.context.retryCount == classified?.context.retryCount
                          && named?.failure == classified?.failure,
                          "a busy failure records the running apps once and keeps every other fact")
                    check(MapEngine.watchBusyMessage(named) == "Garmin Express may be using your device. Quit it, then try again. No map was written.",
                          "the busy failure names the running app")
                    let none = MapEngine.readFailureDiagnostic(MapEngine.addingConflictingApps(to: error, running: { [] }))
                    check(none?.context.conflictingApps == [] && MapEngine.watchBusyMessage(none)?.contains("restart it") == true,
                          "with no known app running the failure asks for a restart of the watch")
                } else {
                    var asked = false
                    let other = MapEngine.readFailureDiagnostic(MapEngine.addingConflictingApps(to: error,
                        running: { asked = true; return [.openMTP] }))
                    check(!asked && other?.context.conflictingApps == nil,
                          "only a busy session records running apps")
                }
            }
        }
        for (code, visible) in [(Int32(-2), false), (-3, false), (-10, true)] {
            do {
                let _: Int = try MapEngine.readAtInstallationBoundary(.initialSnapshot, componentKind: .main) {
                    throw MTPTransport.nativeReadError(message: "No Garmin MTP device found", result: code,
                        operation: .snapshot, namespace: .terentoSnapshot, boundary: .initialSnapshot, category: 1)
                }
                fatalError("read unexpectedly succeeded")
            } catch {
                let classified = MapEngine.readFailureDiagnostic(error)
                let message = MapEngine.watchNotVisibleMessage(classified)
                check(visible ? message == nil : message == MapEngine.watchNotVisibleText + " No map was written.",
                      "only snapshot -2/-3 at the install boundary says Terento can no longer see the device")
                if !visible {
                    check(MapEngine.watchNotVisibleMessage(classified, afterEarlierWrite: true) == MapEngine.watchNotVisibleText,
                          "after an earlier component was written it does not claim no map was written")
                    check(MapEngine.watchNotVisibleText.hasPrefix("Terento can no longer see your device."),
                          "the plain words the owner asked for")
                }
            }
        }
        for presence in [InstallationFailureContext.DevicePresence.unknown, .absent] {
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                plan: plan(), controller: controller)
            let engine = MapEngine(evidenceController: controller)
            engine.setOperationDiagnosticsForTesting(operation)
            engine.resetForDisconnectedDevice(presence: presence)
            operation.failed(index: 0, stage: .preflight, failure: nil, cancelled: true)
            await operation.waitForDeliveryForTesting()
            let event = controller.store.events().first { $0.operationId == operation.operationID }
            check(presence == .absent ? event?.failureCode == InstallationFailure.deviceDisconnected.rawValue : event == nil,
                  "only confirmed absence converts reset cancellation into disconnect")
        }
        check(MTPTransportError.deviceAbsent.devicePresence == .absent
            && MTPTransportError.readFailed("No Garmin connected").devicePresence == .unknown,
            "typed presence evidence never comes from error text")
        for (payload, expected) in [
            ("not JSON", InstallationFailureContext.ResultKind.decodeError),
            ("{}", .invalidResponse)
        ] {
            do {
                _ = try MTPFinishingWorker.decodeResponse(Data(payload.utf8), operation: .inventory)
                fatalError("invalid response accepted")
            } catch let error as InstallationTransportError {
                check(error.failureContext?.resultKind == expected && !error.isConfirmedDeviceDisconnected,
                      "actual worker decoder distinguishes malformed and incomplete responses")
            }
        }
        for kind in [InstallationFailureContext.ResultKind.timeout, .cancelled, .processLaunchError, .requestIOError,
                     .processExit, .responseIOError, .decodeError, .invalidResponse, .nativeError] {
            let error = MTPFinishingWorker.failure(for: .inventory, kind: kind)
            check(error.failureContext?.resultKind == kind && !error.isConfirmedDeviceDisconnected,
                  "worker category survives without inferred disconnect")
            let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
                plan: plan(), controller: controller)
            operation.failed(index: 0, stage: .preflight, failure: .preflightMTPReadFailed,
                native: .preflightMTPReadFailed, cancelled: kind == .cancelled,
                context: error.failureContext)
            await operation.waitForDeliveryForTesting()
            let events = controller.store.events().filter { $0.operationId == operation.operationID }
            check(kind == .cancelled ? events.isEmpty : events.count == 1,
                  "worker cancellation stays separate from failed reports")
            emittedFixtures += events
        }
    }

    @MainActor static func testDisconnectAndCancellation() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root), uploader: DiagnosticUploadRecorder(), automaticRetryDelays: [0])
        var screenPlan: InstallationPlan? = plan()
        var screenIdentity: DeviceIdentity? = identity
        let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: screenIdentity!, plan: screenPlan!, controller: controller)
        screenPlan = nil; screenIdentity = nil
        operation.deviceDisconnected()
        operation.failed(index: 0, stage: .preflight, failure: nil, cancelled: true)
        await operation.waitForDeliveryForTesting()
        check(controller.store.events().first?.failureCode == InstallationFailure.deviceDisconnected.rawValue && controller.store.events().first?.writeStarted == false,
              "observed disconnect records original device after view state disappears without inventing a write")
        let cancelled = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: plan(), controller: controller)
        cancelled.failed(index: 0, stage: .download, failure: .downloadFailed, cancelled: true)
        await cancelled.waitForDeliveryForTesting()
        check(controller.store.events().count == 1, "user cancellation is not FAILED or an earlier-failure NOT_STARTED event")
        let batchPlan = plan(regions: ["FRA", "LTU"])
        let batchID = UUID()
        let betweenMaps = InstallationOperationDiagnostics(operationID: batchID, identity: identity, plan: batchPlan, controller: controller)
        let first = batchPlan.selectedPackagePlans[0]
        betweenMaps.record(result(package: first.item.package, failure: nil, wrote: true),
                           packageID: first.item.package.id, artifactID: first.artifactPlan.selectedArtifacts[0].id)
        betweenMaps.deviceDisconnected()
        betweenMaps.failed(index: 0, stage: .preflight, failure: nil, cancelled: true)
        await betweenMaps.waitForDeliveryForTesting()
        let batchEvents = controller.store.events().filter { $0.operationId == batchID }.sorted { $0.mapResultIndex! < $1.mapResultIndex! }
        check(batchEvents.map(\.phaseOutcome) == [.succeeded, .notStarted] && batchEvents[1].writeStarted == false,
              "disconnect between maps preserves success and records the untouched map without a fictitious failure")
    }
    @MainActor static func testRetryRestartAndConsent() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = LocalInstallationEvidenceStore(rootURL: root)
        let failing = DiagnosticUploadRecorder(failuresRemaining: 2)
        let controller = InstallationEvidenceController(store: store, uploader: failing, automaticRetryDelays: [0])
        let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: plan(), controller: controller)
        operation.failed(index: 0, stage: .download, failure: .downloadFailed)
        await operation.waitForDeliveryForTesting()
        await controller.scheduledUploadForTesting()?.value
        check(store.events().count == 1 && store.pendingUploads().count == 1, "failed initial send and automatic retry retain the durable outbox")
        let persistedID = store.events()[0].id
        let retry = DiagnosticUploadRecorder()
        let restarted = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root), uploader: retry, automaticRetryDelays: [0])
        await restarted.scheduledUploadForTesting()?.value
        let received = await retry.received
        check(received.map(\.id) == [persistedID] && store.pendingUploads().isEmpty, "restart sends exactly the original report ID")
        restarted.decideConsent(.declined)
        let optedOut = InstallationOperationDiagnostics(operationID: UUID(), identity: identity, plan: plan(), controller: restarted)
        optedOut.failed(index: 0, stage: .preflight, failure: .insufficientSpace)
        await optedOut.waitForDeliveryForTesting()
        check(store.events().count == 2 && store.pendingUploads().isEmpty && restarted.latestDeliveryStatus == .notShared,
              "sharing off keeps local evidence without queuing or uploading it")
        let afterOptOut = await retry.received
        check(afterOptOut.count == 1, "opt-out does not send a second report")
    }
    @MainActor static func testOptOutDuringUpload() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let uploader = DiagnosticUploadRecorder()
        let controller = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: root), uploader: uploader, automaticRetryDelays: [0])
        await uploader.onFirstUpload { @MainActor in controller.decideConsent(.declined) }
        let operation = InstallationOperationDiagnostics(operationID: UUID(), identity: identity,
            plan: plan(regions: ["FRA", "LTU"]), controller: controller)
        operation.failed(index: 0, stage: .preflight, failure: .insufficientSpace)
        await operation.waitForDeliveryForTesting()
        let sent = await uploader.received
        check(sent.count == 1 && controller.store.pendingUploads().isEmpty,
              "opt-out during first upload prevents the remaining queued snapshot from being sent")
        check(controller.latestDeliveryStatus == .notShared, "delivery UI reflects changed sharing preference")
    }

    static func plan(regions: [String] = ["FRA"], contours: Bool = false) -> InstallationPlan {
        let comparisons = regions.map { region in
            let package = MapPackage(id: "freizeitkarte-" + region, providerId: "freizeitkarte", regionId: region, name: region,
                version: MapVersion(year: 2026, month: 9)!, sizeBytes: 100, sourceURL: nil, releaseDate: nil, identifier: nil, installSizeBytes: 100,
                artifacts: contours ? [
                    MapArtifact(id: region + "-main", kind: .main, required: true, sizeBytes: 100, validationState: .validated),
                    MapArtifact(id: region + "-contours", kind: .contours, required: false, sourceURL: URL(string: "https://example.com/contours.img"), sizeBytes: 100, validationState: .validated)
                ] : nil)
            return MapComparison(providerName: "Freizeitkarte", regionName: region, catalogMap: package, installedMap: nil, status: .notInstalled)
        }
        let planner = MapSelectionPlanner()
        let items = planner.items(comparisons: comparisons, preflightStatuses: Dictionary(uniqueKeysWithValues: comparisons.map { ($0.id, .readyNewInstall) }), recommendedRegionID: nil)
        return planner.plan(items: items, selectedIDs: Set(items.map(\.id)), currentFreeSpace: 20_000_000_000,
            selectedOptionalArtifactIDs: contours ? Dictionary(uniqueKeysWithValues: items.map { ($0.id, Set([$0.package.regionId + "-contours"])) }) : [:])
    }
    private actor OfflineFunnelUploader: AppFunnelEventUploading {
        func upload(_ event: AppFunnelEvent) async throws { throw URLError(.notConnectedToInternet) }
    }

    @MainActor static func testInstallBlockedFunnel() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let funnelStore = LocalAppFunnelEventStore(rootURL: root)
        let funnel = AppFunnelTelemetryController(store: funnelStore, uploader: OfflineFunnelUploader(),
            sharingEnabled: { true }, retryDelays: [])
        let engine = MapEngine(funnel: funnel)
        engine.setDiagnosticTestIdentity(identity)
        engine.beginInstallation(plan: plan())
        check(funnelStore.pendingEvents().map(\.stage) == [.installBlocked]
              && funnelStore.pendingEvents().first?.outcome == "AUTHORIZATION",
              "an Install press refused by authorization records one INSTALL_BLOCKED=AUTHORIZATION funnel event")
        let unstable = DeviceIdentity(manufacturer: "Garmin", model: identity.model, family: identity.family, variant: identity.variant,
            usbVendorId: identity.usbVendorId, usbProductId: identity.usbProductId, firmware: identity.firmware,
            storageCapacity: identity.storageCapacity, freeSpace: identity.freeSpace)
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        let policy = try JSONDecoder().decode(InstallationAuthorizationDocument.self, from: Data(contentsOf: policyURL))
        engine.resetForDisconnectedDevice()
        engine.setDiagnosticTestIdentity(unstable)
        engine.setInstallationAuthorization(.approved(record: policy.devices[0], policyVersion: policy.policyVersion))
        engine.beginInstallation(plan: plan())
        check(funnelStore.pendingEvents().map(\.outcome) == ["AUTHORIZATION", "LOCAL_CAPABILITY"],
              "a missing stable device identity records INSTALL_BLOCKED=LOCAL_CAPABILITY")
        let reviewStore = LocalAppFunnelEventStore(rootURL: root.appendingPathComponent("review"))
        let reviewFunnel = AppFunnelTelemetryController(store: reviewStore, uploader: OfflineFunnelUploader(),
            sharingEnabled: { true }, retryDelays: [])
        let reviewEngine = MapEngine(funnel: reviewFunnel)
        reviewEngine.recordInstallReviewBlocked(plan: plan(), authorization: .resolving, supportedInstallFlow: true)
        reviewEngine.recordInstallReviewBlocked(plan: plan(), authorization: .approved(record: policy.devices[0],
            policyVersion: policy.policyVersion), supportedInstallFlow: true)
        check(reviewStore.pendingEvents().isEmpty, "resolving or approved review states are not install blocks")
        reviewEngine.recordInstallReviewBlocked(plan: plan(), authorization: .blocked(.pending), supportedInstallFlow: true)
        check(reviewStore.pendingEvents().map(\.outcome) == ["AUTHORIZATION"],
              "a review step blocked by authorization records INSTALL_BLOCKED=AUTHORIZATION")
    }

    private final class CatalogResponse: @unchecked Sendable {
        private let lock = NSLock()
        private var body = Data()
        func set(_ data: Data) { lock.lock(); body = data; lock.unlock() }
        func get() -> Data { lock.lock(); defer { lock.unlock() }; return body }
    }

    @MainActor static func testCatalogRefreshUsesSharedMergedLoad() async throws {
        let catalogURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../Sources/TerentoPoC/Resources/Maps/catalog.json")
        var document = try JSONSerialization.jsonObject(with: Data(contentsOf: catalogURL)) as! [String: Any]
        document["providers"] = (document["providers"] as! [[String: Any]]).filter { ($0["id"] as? String) == "freizeitkarte" }
        let response = CatalogResponse()
        response.set(try JSONSerialization.data(withJSONObject: document))
        let loader = MapCatalogLoader(endpoint: URL(string: "https://catalog.example/refresh-\(UUID().uuidString).json")!,
            dataLoader: { request in
                (response.get(), HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
            })
        let engine = MapEngine(catalogLoader: loader)
        engine.setDiagnosticTestIdentity(identity, files: [])
        await engine.refreshCatalogAvailability()
        let providers = Set(engine.result?.comparisons.map { MapIdentity.normalizeProvider($0.catalogMap.providerId) } ?? [])
        check(engine.catalogSource == .remote && providers.isSuperset(of: ["freizeitkarte", "bbbike", "maprando"]),
              "the 5-minute refresh merges bundled-only providers like the connect-time load")
        check(engine.result?.comparisons.contains { $0.catalogMap.artifacts.contains { $0.kind == .contours } } == true,
              "the refresh keeps bundled optional contour artifacts, so selected contours are not pruned")
        response.set(try JSONSerialization.data(withJSONObject: ["catalogVersion": 1, "providers": "future"]))
        await engine.refreshCatalogAvailability()
        check(engine.catalogSource == .appUpdateRequired
              && engine.result?.comparisons.contains { $0.catalogMap.downloadBlockReason == "APP_UPDATE_REQUIRED" } == true,
              "an incompatible refreshed catalog asks for a Terento update instead of a connection check")
    }

    static func testInstallStatisticsFollowWriteBoundary() throws {
        let package = plan().installItems[0].package
        let verified = result(package: package, failure: nil, wrote: true)
        let failedWrite = result(package: package, failure: .writeFailed, wrote: true)
        let notStarted = result(package: package, failure: .insufficientSpace, wrote: false)
        func type(_ components: [(MapArtifactKind, MapInstallationResult)]) -> MapStatisticsEventType? {
            MapEngine.installStatisticsEventType(components: components.map { (kind: $0.0, result: $0.1) })
        }
        check(type([(.main, verified), (.contours, failedWrite)]) == .installSucceeded,
              "main verified with failed optional contours is INSTALL_SUCCEEDED; the warning stays diagnostic")
        check(type([(.main, verified), (.contours, verified)]) == .installSucceeded, "complete map is INSTALL_SUCCEEDED")
        check(type([(.main, failedWrite)]) == .installFailed, "a started main-map write failure is INSTALL_FAILED")
        check(type([(.main, notStarted)]) == nil, "a main map that never reached the write boundary has no install result")
        check(type([]) == nil && type([(.contours, failedWrite)]) == nil, "no main result means no install result")
        let blocked = MapInstallationResult(status: .blockedInstallationAuthorization, failure: .installationAuthorization,
            originalFailure: nil, cleanupFailure: nil, preflight: notStarted.preflight, transaction: InstallationTransaction(),
            verification: nil, diagnostics: notStarted.diagnostics, installedMap: nil)
        check(type([(.main, blocked)]) == nil, "an authorization block creates no install result")
    }

    static func result(package: MapPackage, failure: InstallationFailure?, wrote: Bool, confirmation: Bool = false,
                       context: InstallationFailureContext? = nil,
                       original: InstallationFailureContext? = nil,
                       cleanupSucceeded: Bool = false) -> MapInstallationResult {
        var diagnostics = MapInstallationDiagnostics(sourceSizeBytes: 100, sourceSHA256: "PRIVATE-HASH", targetPath: "/GARMIN/PRIVATE.img",
            bytesTransferred: wrote ? 60 : 0, transferTotalBytes: 100, elapsedMilliseconds: 1,
            remoteObjectExists: wrote, remoteSizeBytes: nil, remoteSHA256: nil,
            metadataProvider: nil, metadataRegion: nil, metadataVersion: nil, metadataWarning: "SECRET-RAW-LOG /Users/private",
            freeSpaceBefore: 1000, freeSpaceAfter: nil, projectedFreeSpace: nil, existingFilesProtectionPassed: true,
            unrelatedFilesProtectionPassed: true, writeStarted: wrote, remoteObjectCreated: wrote,
            cleanupAttempted: wrote && failure != nil, cleanupSucceeded: cleanupSucceeded, nativeFailureCode: nil)
        diagnostics.failureContext = context
        diagnostics.originalFailureContext = original
        let preflight = InstallationPreflightResult(selectedMap: package, installedMatch: nil, ownership: .unknown,
            comparisonStatus: .notInstalled, installTarget: nil, proposedFilename: nil, storagePlan: nil,
            replacementRequired: false, replacementConfirmationRequired: false,
            status: .readyNewInstall, reason: "test")
        return MapInstallationResult(status: confirmation ? .confirmationRequired : (failure == nil ? .installVerified : .failed),
            failure: failure, originalFailure: failure, cleanupFailure: nil, preflight: preflight,
            transaction: InstallationTransaction(), verification: nil, diagnostics: diagnostics, installedMap: nil)
    }
}
