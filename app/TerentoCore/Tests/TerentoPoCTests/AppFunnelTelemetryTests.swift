import Foundation

// Whole-app test binaries have no SwiftPM resource bundle.
extension Bundle { static var module: Bundle { .main } }

private actor FunnelUploadRecorder: AppFunnelEventUploading {
    private let rejected: [AppFunnelStage: Int]
    private var failuresRemaining: Int
    private(set) var attempts: [AppFunnelEvent] = []
    private(set) var delivered: [AppFunnelEvent] = []

    init(rejected: [AppFunnelStage: Int] = [:], failuresRemaining: Int = 0) {
        self.rejected = rejected
        self.failuresRemaining = failuresRemaining
    }

    func upload(_ event: AppFunnelEvent) async throws {
        attempts.append(event)
        if failuresRemaining > 0 {
            failuresRemaining -= 1
            throw URLError(.notConnectedToInternet)
        }
        if let status = rejected[event.stage] { throw AppFunnelUploadError.httpStatus(status) }
        delivered.append(event)
    }

    func deliveredEvents() -> [AppFunnelEvent] { delivered }
    func attemptedEvents() -> [AppFunnelEvent] { attempts }
}

private final class SharingSwitch: @unchecked Sendable {
    private let lock = NSLock()
    private var value = true
    var enabled: Bool { lock.lock(); defer { lock.unlock() }; return value }
    func set(_ newValue: Bool) { lock.lock(); value = newValue; lock.unlock() }
}

@main
struct AppFunnelTelemetryTests {
    static let allowedKeys: Set<String> = [
        "schemaVersion", "id", "sessionId", "occurredAt", "appBuild", "releaseLabel",
        "stage", "outcome", "baseModel", "droppedPackageCount",
        "conflictingApps", "holderKind", "usbProductId", "usbInterfaceClass", "catalogFailureReason"
    ]

    @MainActor
    static func main() async throws {
        let watchdog = Task.detached {
            try await Task.sleep(nanoseconds: 20_000_000_000)
            fputs("FAIL: app funnel tests exceeded 20 seconds\n", stderr)
            exit(1)
        }
        defer { watchdog.cancel() }
        try testPayloadShapeAndFixtures()
        testOutcomeMappings()
        testMeasurementFields()
        testConnectTransitionInference()
        try await testSessionDeduplicationAndDurableQueue()
        try await testConsentGovernsTheFunnel()
        try await testParkingAndRetryableDelivery()
        print("PASS: app funnel payload, mapping, session de-duplication, consent and delivery tests")
    }

    static func root() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    }

    static func context() -> AppFunnelEventContext {
        AppFunnelEventContext(sessionID: UUID(uuidString: "11111111-2222-4333-8444-555555555555")!,
            now: Date(timeIntervalSince1970: 1_790_000_000), appBuild: "41-local",
            releaseLabel: "1.0.0-beta.19-local")
    }

    static func testPayloadShapeAndFixtures() throws {
        let ctx = context()
        var events: [AppFunnelEvent] = []
        // Every field is offered to every outcome; the event keeps only its own.
        let measurement = AppFunnelConnectMeasurement(conflictingApps: ["garmin_express_service"],
            holderKind: .registryOwner, usbProductId: 20920, usbInterfaceClass: .massStorage)
        for outcome in AppFunnelDeviceConnectOutcome.allCases {
            events.append(.deviceConnect(outcome, baseModel: "Garmin fēnix 8", measurement: measurement, context: ctx))
        }
        for outcome in AppFunnelAuthorizationOutcome.allCases {
            events.append(.authorization(outcome, baseModel: "Forerunner 965", context: ctx))
        }
        for outcome in AppFunnelCatalogOutcome.allCases {
            events.append(.catalog(outcome, droppedPackageCount: 3, failureReason: .offline, context: ctx))
        }
        for reason in AppFunnelInstallBlockedReason.allCases {
            events.append(.installBlocked(reason, context: ctx))
        }
        for outcome in AppFunnelReconnectWaitOutcome.allCases {
            events.append(.reconnectWait(outcome, context: ctx))
        }
        let encoder = AppFunnelEventEncoding.encoder()
        for event in events {
            let json = try JSONSerialization.jsonObject(with: encoder.encode(event)) as! [String: Any]
            expect(Set(json.keys).isSubset(of: allowedKeys), "payload uses only schema-v1 fields")
            expect(json["schemaVersion"] as? Int == 1 && json["sessionId"] as? String == ctx.sessionID.uuidString,
                "schema version and the memory-only session ID are present")
            expect((json["occurredAt"] as? String)?.hasSuffix("Z") == true,
                "occurredAt is an RFC 3339 UTC timestamp")
            expect(json["releaseLabel"] as? String == "1.0.0-beta.19-local" && json["appBuild"] as? String == "41-local",
                "local builds keep the -local release label that excludes them from statistics")
            let mayCarryModel = event.stage == .authorization
                || (event.stage == .deviceConnect && event.outcome == "CONNECTED")
            expect((json["baseModel"] != nil) == mayCarryModel,
                "baseModel appears only for a successful connection and authorization")
            expect((json["droppedPackageCount"] != nil) == (event.outcome == "REMOTE_PARTIAL"),
                "droppedPackageCount appears only for a partial remote catalog")
            let busy = event.stage == .deviceConnect && event.outcome == "BUSY"
            let notMTP = event.stage == .deviceConnect && event.outcome == "NOT_MTP_MODE"
            expect((json["conflictingApps"] != nil) == busy && (json["holderKind"] != nil) == busy,
                "conflictingApps and holderKind appear only for a busy connection")
            expect((json["usbProductId"] != nil) == notMTP && (json["usbInterfaceClass"] != nil) == notMTP,
                "usbProductId and usbInterfaceClass appear only for a Garmin that is not in file-transfer mode")
            expect((json["catalogFailureReason"] != nil) == (event.outcome == "BUNDLED_FALLBACK"),
                "catalogFailureReason appears only for the bundled fallback")
            let text = String(decoding: try encoder.encode(event), as: UTF8.self).lowercased()
            for forbidden in ["serial", "unit", "/users/", "path", "account", "deviceid"] {
                expect(!text.contains(forbidden), "payload excludes \(forbidden)")
            }
        }
        expect(events.first?.baseModel == "garmin fenix 8"
            && AppFunnelEvent.sanitizedBaseModel(String(repeating: "a", count: 120))?.count == 80
            && AppFunnelEvent.sanitizedBaseModel("  ") == nil,
            "base models are normalized and bounded to 80 characters")
        if let path = ProcessInfo.processInfo.environment["TERENTO_APP_FUNNEL_EVENT_FIXTURES"] {
            try encoder.encode(events).write(to: URL(fileURLWithPath: path), options: .atomic)
        }
    }

    static func testOutcomeMappings() {
        expect(AppFunnelAuthorizationOutcome(.resolving) == nil, "resolving authorization is not an outcome")
        let pairs: [(InstallationAuthorizationBlockReason, AppFunnelAuthorizationOutcome)] = [
            (.pending, .pending), (.outOfScope, .outOfScope), (.notAuthorized, .outOfScope),
            (.unknownModel, .unknownModel), (.ambiguousCatalogMatch, .ambiguous),
            (.catalogUnavailable, .catalogUnavailable), (.updateRequired, .updateRequired)
        ]
        for (reason, outcome) in pairs {
            expect(AppFunnelAuthorizationOutcome(.blocked(reason)) == outcome, "\(reason) maps to \(outcome.rawValue)")
        }
        expect(AppFunnelCatalogOutcome(source: .remote, droppedPackageCount: 0) == .remote
            && AppFunnelCatalogOutcome(source: .remote, droppedPackageCount: 2) == .remotePartial
            && AppFunnelCatalogOutcome(source: .bundledFallback, droppedPackageCount: 0) == .bundledFallback
            && AppFunnelCatalogOutcome(source: .appUpdateRequired, droppedPackageCount: 0) == .updateRequired
            && AppFunnelCatalogOutcome(source: .cachedRemote, droppedPackageCount: 0) == nil,
            "catalog load results map to REMOTE, REMOTE_PARTIAL, BUNDLED_FALLBACK and UPDATE_REQUIRED")
        for (name, outcome) in [("connected", AppFunnelDeviceConnectOutcome.connected),
                                ("timeoutNoUSB", .timeoutNoUSB), ("timeoutUSBPresent", .timeoutUSBPresent),
                                ("busy", .busy), ("multipleDevices", .multipleDevices),
                                ("notMTPMode", .notMTPMode), ("disconnected", .disconnected), ("failed", .failed)] {
            expect(AppFunnelDeviceConnectOutcome(deviceConnectOutcome: name) == outcome,
                "connect classifier case \(name) forwards to \(outcome.rawValue)")
        }
        expect(AppFunnelDeviceConnectOutcome(deviceConnectOutcome: "unknown") == nil, "unknown connect names are ignored")
        expect(AppFunnelInstallBlockedReason.forPreflight(.insufficientSpace) == .deviceStorage
            && AppFunnelInstallBlockedReason.forPreflight(.installationAuthorization) == .authorization
            && AppFunnelInstallBlockedReason.forPreflight(.stableWatchIdentityUnavailable) == .localCapability
            && AppFunnelInstallBlockedReason.forPreflight(.existingMapConflict) == .other,
            "preflight blocks map to the funnel reasons")
        expect(AppFunnelInstallBlockedReason.forAcquisition(MapAcquisitionError.acquisitionWithheld(
                .blocked(provider: "X", reason: "APP_UPDATE_REQUIRED"))) == .catalogUnverified
            && AppFunnelInstallBlockedReason.forAcquisition(MapAcquisitionError.acquisitionWithheld(
                .blocked(provider: "X", reason: "STATUS_UNVERIFIED"))) == .catalogUnverified
            && AppFunnelInstallBlockedReason.forAcquisition(MapAcquisitionError.workspaceFailed("disk")) == .macStorage
            && AppFunnelInstallBlockedReason.forAcquisition(InstallationAuthorizationAcquisitionError(
                authorization: .blocked(.pending))) == .authorization,
            "acquisition refusals map to the funnel reasons")
    }

    static func testMeasurementFields() {
        let express = GarminUSBRegistryDevice(productID: 20920, interfaceClasses: [255],
            exclusiveOwners: ["pid 77, Garmin Express Service"])
        let ownOnly = GarminUSBRegistryDevice(productID: 20920, interfaceClasses: [255], exclusiveOwners: ["pid 5, Terento"])
        let free = GarminUSBRegistryDevice(productID: 20920, interfaceClasses: [255])
        let odd = GarminUSBRegistryDevice(productID: 20920, interfaceClasses: [255], exclusiveOwners: ["someone"])
        func busy(_ codes: [String], _ devices: [GarminUSBRegistryDevice]?) -> AppFunnelConnectMeasurement {
            .busy(runningCodes: codes, devices: devices, ownPID: 5)
        }
        expect(MTPConnectionConflictDiagnostics.knownCodes == ["garmin_express", "garmin_express_service",
                "openmtp", "macdroid", "android_file_transfer", "image_capture"],
            "the conflicting-app codes are the closed list of the contract")
        expect(busy(["openmtp", "private_app", "garmin_express", "openmtp"], [free]).conflictingApps
                == ["garmin_express", "openmtp"]
            && busy([], [free]).conflictingApps == [],
            "conflictingApps keeps only closed codes, once each; an empty list means none was running")
        expect(busy([], [express]).holderKind == .registryOwner
            && busy(["openmtp"], [free, express]).holderKind == .registryOwner,
            "another process on the watch's USB interface is registry_owner")
        expect(busy(["openmtp"], [ownOnly]).holderKind == .candidateRunning
            && busy(["openmtp"], [free]).holderKind == .candidateRunning,
            "no other owner but a listed app running is candidate_running; Terento itself is not a holder")
        expect(busy([], [free]).holderKind == .noHolder, "no owner and no listed app is none")
        expect(busy(["openmtp"], nil).holderKind == .unknown && busy([], []).holderKind == .unknown
            && busy([], [odd]).holderKind == .unknown,
            "an unreadable device list, no Garmin in it or an owner in another form is unknown")
        expect(GarminUSBRegistryDevice.ownerPID("pid 77, Garmin Express Service") == 77
            && GarminUSBRegistryDevice.ownerPID("Garmin Express Service") == nil,
            "only the process number of an owner value is read")

        func notMTP(_ classes: [Int], product: Int? = 3) -> AppFunnelConnectMeasurement {
            .notMTPMode(devices: [GarminUSBRegistryDevice(productID: product, interfaceClasses: classes)])
        }
        expect(notMTP([8]) == AppFunnelConnectMeasurement(usbProductId: 3, usbInterfaceClass: .massStorage)
            && notMTP([8, 8]).usbInterfaceClass == .massStorage
            && notMTP([6]).usbInterfaceClass == .stillImage && notMTP([255]).usbInterfaceClass == .vendor
            && notMTP([8, 255]).usbInterfaceClass == .mixed
            && notMTP([]).usbInterfaceClass == .unknown && notMTP([3]).usbInterfaceClass == .unknown,
            "interface classes map to the closed kinds; several kinds are mixed, anything else unknown")
        expect(notMTP([8], product: 70000).usbProductId == nil && notMTP([8], product: nil).usbProductId == nil
            && AppFunnelConnectMeasurement.notMTPMode(devices: nil)
                == AppFunnelConnectMeasurement(usbInterfaceClass: .unknown)
            && AppFunnelConnectMeasurement.notMTPMode(devices: [free, free])
                == AppFunnelConnectMeasurement(usbInterfaceClass: .unknown),
            "the product ID is sent only in range and only when exactly one Garmin is on USB")

        expect(MapCatalogFallbackReason.allCases.map(\.rawValue) == ["unavailable", "incompatible", "offline",
                "timeout", "http_error", "invalid_response"]
            && MapCatalogFallbackReason(requestError: URLError(.notConnectedToInternet)) == .offline
            && MapCatalogFallbackReason(requestError: URLError(.timedOut)) == .timeout
            && MapCatalogFallbackReason(requestError: URLError(.cannotFindHost)) == .unavailable
            && MapCatalogFallbackReason(requestError: MapCatalogError.remoteUnavailable) == .unavailable
            && MapCatalogFallbackReason(requestError: MapCatalogFallbackReason.httpError) == .httpError,
            "a failed catalog request is reduced to its closed reason")
    }

    static func testConnectTransitionInference() {
        let noUSB = UserFacingErrorMessage.forConnectionTimeout(garminUSBPresent: false, detectedConflicts: [])
        let timeout = AppFunnelConnectTransition.timeoutReadingMessage
        expect(AppFunnelConnectTransition.outcome(from: .detecting, to: .ready, readingMessage: "", userErrorMessage: nil) == .connected,
            "a completed detection is CONNECTED")
        expect(AppFunnelConnectTransition.outcome(from: .detecting, to: .failed, readingMessage: timeout, userErrorMessage: noUSB) == .timeoutNoUSB,
            "a timeout without a Garmin on USB is TIMEOUT_NO_USB")
        expect(AppFunnelConnectTransition.outcome(from: .detecting, to: .failed, readingMessage: timeout,
                userErrorMessage: UserFacingErrorMessage.forConnectionTimeout(garminUSBPresent: true, detectedConflicts: [])) == .timeoutUSBPresent,
            "a timeout with a Garmin on USB is TIMEOUT_USB_PRESENT")
        expect(AppFunnelConnectTransition.outcome(from: .detecting, to: .failed, readingMessage: "x", userErrorMessage: "y") == .failed,
            "another detection failure is FAILED")
        expect(AppFunnelConnectTransition.outcome(from: .ready, to: .disconnected,
                readingMessage: AppFunnelConnectTransition.disconnectReadingMessage, userErrorMessage: nil) == .disconnected,
            "an unexpected disconnect is DISCONNECTED")
        expect(AppFunnelConnectTransition.outcome(from: .detecting, to: .disconnected, readingMessage: "stopped", userErrorMessage: nil) == nil
            && AppFunnelConnectTransition.outcome(from: .ready, to: .ejecting, readingMessage: "", userErrorMessage: nil) == nil
            && AppFunnelConnectTransition.outcome(from: .safeToDisconnect, to: .disconnected, readingMessage: "", userErrorMessage: nil) == nil,
            "user cancellation and safe eject are not connect outcomes")
    }

    @MainActor
    static func testSessionDeduplicationAndDurableQueue() async throws {
        let directory = root()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LocalAppFunnelEventStore(rootURL: directory)
        let uploader = FunnelUploadRecorder(failuresRemaining: 100)
        let session = UUID()
        let funnel = AppFunnelTelemetryController(store: store, uploader: uploader, sharingEnabled: { true },
            retryDelays: [], appBuild: "41-local", releaseLabel: "1.0.0-beta.19-local", sessionID: session)
        funnel.recordDeviceConnect(.connected, baseModel: "fenix 8")
        funnel.recordDeviceConnect(.connected, baseModel: "fenix 8")
        funnel.recordDeviceConnect(.connected, baseModel: "Forerunner 965")
        funnel.recordAuthorization(.blocked(.pending), baseModel: "fenix 8")
        funnel.recordAuthorization(.blocked(.pending), baseModel: "fenix 8")
        funnel.recordAuthorization(.resolving, baseModel: "fenix 8")
        funnel.recordCatalog(source: .remote, droppedPackageCount: 4)
        funnel.recordCatalog(source: .remote, droppedPackageCount: 4)
        funnel.recordInstallBlocked(.authorization)
        funnel.recordInstallBlocked(.authorization)
        let pending = store.pendingEvents()
        expect(pending.count == 5, "one event per (stage, outcome, baseModel) per session is queued durably")
        expect(Set(pending.map(\.sessionId)) == [session], "every event of a launch carries one session ID")
        expect(pending.first { $0.stage == .catalog }?.droppedPackageCount == 4,
            "the partial catalog event carries the dropped package count")
        let restarted = LocalAppFunnelEventStore(rootURL: directory)
        expect(restarted.pendingEvents().map(\.id) == pending.map(\.id),
            "queued funnel events survive a restart while delivery is unavailable")
        let nextLaunch = AppFunnelTelemetryController(store: restarted, uploader: FunnelUploadRecorder(),
            sharingEnabled: { true }, retryDelays: [], sessionID: UUID())
        nextLaunch.recordDeviceConnect(.connected, baseModel: "fenix 8")
        expect(restarted.pendingEvents().filter { $0.stage == .deviceConnect }.count >= 3,
            "a new launch is a new session and may report the same outcome again")
    }

    @MainActor
    static func testConsentGovernsTheFunnel() async throws {
        let directory = root()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LocalAppFunnelEventStore(rootURL: directory)
        let sharing = SharingSwitch()
        let uploader = FunnelUploadRecorder(failuresRemaining: 100)
        let funnel = AppFunnelTelemetryController(store: store, uploader: uploader,
            sharingEnabled: { sharing.enabled }, retryDelays: [])
        funnel.recordCatalog(source: .bundledFallback, droppedPackageCount: 0, failureReason: .timeout)
        expect(store.pendingEvents().count == 1 && store.pendingEvents().first?.catalogFailureReason == "timeout",
            "enabled device-compatibility reporting queues funnel events with their measurement field")
        sharing.set(false)
        funnel.sharingDeclined()
        expect(store.pendingEvents().isEmpty, "declining device-compatibility reporting clears the funnel queue")
        funnel.recordInstallBlocked(.deviceStorage)
        expect(store.pendingEvents().isEmpty, "nothing is recorded while reporting is declined")

        let evidenceRoot = root()
        defer { try? FileManager.default.removeItem(at: evidenceRoot) }
        let evidence = InstallationEvidenceController(store: LocalInstallationEvidenceStore(rootURL: evidenceRoot),
            automaticRetryDelays: [])
        let evidenceStore = evidence.store
        let shared = AppFunnelTelemetryController(store: store, uploader: FunnelUploadRecorder(failuresRemaining: 100),
            sharingEnabled: { evidenceStore.consent()?.choice != .declined }, retryDelays: [])
        evidence.onSharingDeclined = { [weak shared] in shared?.sharingDeclined() }
        shared.recordDeviceConnect(.busy)
        expect(store.pendingEvents().count == 1, "the funnel follows the shared compatibility preference")
        evidence.decideConsent(.declined)
        expect(store.pendingEvents().isEmpty, "the compatibility opt-out also clears funnel events")
    }

    @MainActor
    static func testParkingAndRetryableDelivery() async throws {
        let directory = root()
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = LocalAppFunnelEventStore(rootURL: directory)
        let uploader = FunnelUploadRecorder(rejected: [.deviceConnect: 404])
        let funnel = AppFunnelTelemetryController(store: store, uploader: uploader, sharingEnabled: { true },
            retryDelays: [0])
        funnel.recordDeviceConnect(.timeoutUSBPresent)
        funnel.recordAuthorization(.blocked(.updateRequired), baseModel: "fenix 8")
        funnel.recordCatalog(source: .appUpdateRequired, droppedPackageCount: 0)
        await funnel.flushPendingEvents()
        let delivered = await uploader.deliveredEvents()
        expect(delivered.map(\.stage) == [.authorization, .catalog],
            "a rejected funnel event is parked and later events are still delivered in order")
        expect(store.pendingEvents().isEmpty && store.parkedEvents().map(\.event.stage) == [.deviceConnect]
            && store.parkedEvents().first?.rejection.statusCode == 404,
            "the rejected event is parked with its status before the API route exists")

        let offlineRoot = root()
        defer { try? FileManager.default.removeItem(at: offlineRoot) }
        let offlineStore = LocalAppFunnelEventStore(rootURL: offlineRoot)
        let offline = AppFunnelTelemetryController(store: offlineStore, uploader: FunnelUploadRecorder(failuresRemaining: 100),
            sharingEnabled: { true }, retryDelays: [])
        offline.recordInstallBlocked(.macStorage)
        await offline.flushPendingEvents()
        expect(offlineStore.pendingEvents().count == 1 && offlineStore.parkedEvents().isEmpty,
            "retryable network failures keep the event pending and never park it")
    }

    static func expect(_ condition: @autoclosure () -> Bool, _ message: String) {
        guard condition() else {
            fputs("FAIL: \(message)\n", stderr)
            exit(1)
        }
        print("PASS: \(message)")
    }
}
