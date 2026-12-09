import Foundation

enum SafeUpdateState: String, Equatable, Sendable {
    case idle = "IDLE"
    case validating = "VALIDATING"
    case revalidating = "REVALIDATING"
    case acquiring = "ACQUIRING"
    case preparing = "PREPARING"
    case writing = "WRITING"
    case verifying = "VERIFYING"
    case committing = "COMMITTING"
    case postVerifying = "POST_VERIFYING"
    case reconcilingManifest = "RECONCILING_MANIFEST"
    case completed = "COMPLETED"
    case failed = "FAILED"
}

struct SafeUpdateProgress: Equatable, Sendable {
    let state: SafeUpdateState
    let bytesCompleted: UInt64
    let totalBytes: UInt64
    let bytesPerSecond: Double

    // Non-byte work reports completed checks; never elapsed-time estimates.
    var phaseFraction: Double? = nil
    var detail: String? = nil

    var fractionCompleted: Double {
        if let phaseFraction { return phaseFraction.isFinite ? min(1, max(0, phaseFraction)) : 0 }
        guard totalBytes > 0 else { return 0 }
        return min(1, Double(bytesCompleted) / Double(totalBytes))
    }
}

/// Stage 5.3 is deliberately separate from SwiftUI. It coordinates the
/// update order, but the transport remains an injected boundary so automated
/// tests can prove that no device mutation happens before every safety gate.
/// Update does not create a local copy of the old map: the old device object
/// remains in place until the new object has been transferred and verified.
enum SafeUpdateStatus: String, Equatable, Sendable {
    case success = "UPDATE_SUCCESS"
    case blockedNotManaged = "UPDATE_BLOCKED_NOT_MANAGED"
    case blockedNoUpdate = "UPDATE_BLOCKED_NO_UPDATE"
    case blockedNewerInstalled = "UPDATE_BLOCKED_NEWER_INSTALLED"
    case blockedUnknownState = "UPDATE_BLOCKED_UNKNOWN_STATE"
    case blockedAmbiguousMapIdentity = "UPDATE_BLOCKED_AMBIGUOUS_MAP_IDENTITY"
    case blockedCurrentObjectChanged = "UPDATE_BLOCKED_CURRENT_OBJECT_CHANGED"
    case blockedInsufficientSpace = "UPDATE_BLOCKED_INSUFFICIENT_SPACE"
    case blockedUnknownTarget = "UPDATE_BLOCKED_UNKNOWN_TARGET"
    case blockedUnsupportedDevice = "UPDATE_BLOCKED_UNSUPPORTED_DEVICE"
    case blockedInstallationAuthorization = "UPDATE_BLOCKED_TERENTO_DEVICE_SCOPE"
    case blockedConfirmationRequired = "UPDATE_BLOCKED_CONFIRMATION_REQUIRED"
    case blockedTransactionAlreadyRunning = "UPDATE_BLOCKED_TRANSACTION_ALREADY_RUNNING"
    case failedAcquisition = "UPDATE_FAILED_ACQUISITION"
    case failedSourceValidation = "UPDATE_FAILED_SOURCE_VALIDATION"
    case failedDeviceDisconnected = "UPDATE_FAILED_DEVICE_DISCONNECTED"
    case failedWrite = "UPDATE_FAILED_WRITE"
    case failedRemoteMissing = "UPDATE_FAILED_REMOTE_MISSING"
    case failedSizeMismatch = "UPDATE_FAILED_SIZE_MISMATCH"
    case failedHashMismatch = "UPDATE_FAILED_HASH_MISMATCH"
    case failedMetadataMismatch = "UPDATE_FAILED_METADATA_MISMATCH"
    case failedCommit = "UPDATE_FAILED_COMMIT"
    case failedPostVerify = "UPDATE_FAILED_POST_VERIFY"
    case failedManifestReconciliation = "UPDATE_FAILED_MANIFEST_RECONCILIATION"
    case failedCleanup = "UPDATE_FAILED_CLEANUP"

    var isSuccess: Bool { self == .success }
}

struct SafeUpdateRemoteObject: Equatable, Sendable {
    let file: InstalledMapFile
    let identity: MapIdentity
    let version: MapVersion?
    let ownership: MapManagementState
    let sha256: String?
    /// The manifest's sampled removal proof for the current map, or the proof
    /// recorded for the verified new map. Nil keeps the full content check.
    var removalProof: ManagedRemovalProof? = nil
}

struct SafeUpdateSourceArtifact: Equatable, Sendable {
    let provider: String
    let region: String
    let version: MapVersion
    let localIMGURL: URL
    let installSizeBytes: UInt64
    let sha256: String
    let sourcePackageURL: URL
    let catalogPackageID: String
    let targetFilename: String
    let workspaceRootURL: URL?

    init(
        provider: String,
        region: String,
        version: MapVersion,
        localIMGURL: URL,
        installSizeBytes: UInt64,
        sha256: String,
        sourcePackageURL: URL,
        catalogPackageID: String,
        targetFilename: String,
        workspaceRootURL: URL? = nil
    ) {
        self.provider = provider
        self.region = region
        self.version = version
        self.localIMGURL = localIMGURL
        self.installSizeBytes = installSizeBytes
        self.sha256 = sha256
        self.sourcePackageURL = sourcePackageURL
        self.catalogPackageID = catalogPackageID
        self.targetFilename = targetFilename
        self.workspaceRootURL = workspaceRootURL
    }

    init(_ artifact: ValidatedMapArtifact) {
        self.init(
            provider: artifact.provider,
            region: artifact.region,
            version: artifact.version,
            localIMGURL: artifact.localIMGURL,
            installSizeBytes: artifact.installSizeBytes,
            sha256: artifact.sha256,
            sourcePackageURL: artifact.sourcePackageURL,
            catalogPackageID: artifact.catalogPackageID,
            targetFilename: artifact.targetFilename,
            workspaceRootURL: artifact.workspaceRootURL
        )
    }
}

enum SafeUpdateAcquisitionStage: String, Equatable, Sendable {
    case preflight, download, extract
    case sourceValidation = "source-validation"
}

enum SafeUpdateAcquisitionError: LocalizedError, Equatable, Sendable {
    case failed(String, stage: SafeUpdateAcquisitionStage = .preflight)
    case acquisition(MapAcquisitionError, stage: SafeUpdateAcquisitionStage)

    var errorDescription: String? {
        switch self {
        case .failed(let message, _): return message
        case .acquisition(let error, _): return error.localizedDescription
        }
    }

    var userMessage: String {
        switch self {
        case .acquisition(let error, _): return error.userMessage
        case .failed: return "The selected map could not be acquired from its provider."
        }
    }

    var stage: SafeUpdateAcquisitionStage {
        switch self {
        case .failed(_, let stage), .acquisition(_, let stage): return stage
        }
    }
}

protocol SafeUpdateArtifactProvider: Sendable {
    func acquire(
        package: MapPackage,
        onProgress: (@Sendable (SafeUpdateProgress) -> Void)?
    ) async throws -> SafeUpdateSourceArtifact
}

enum SafeUpdateAcquisitionEvent: Equatable, Sendable {
    case started, processing, succeeded, cancelled
    case failed(MapDownloadFailureReason)
}

/// Tracks the real acquisition boundary without exposing provider errors or paths.
private final class SafeUpdateAcquisitionObserver: @unchecked Sendable {
    private let lock = NSLock()
    private var started = false
    private var processing = false
    private var finished = false
    private let observer: (@Sendable (SafeUpdateAcquisitionEvent) -> Void)?

    init(_ observer: (@Sendable (SafeUpdateAcquisitionEvent) -> Void)?) {
        self.observer = observer
    }

    func state(_ state: MapAcquisitionState) {
        lock.lock()
        var event: SafeUpdateAcquisitionEvent?
        if !finished && state == .downloading && !started {
            started = true
            event = .started
        } else if !finished && state == .validatingDownload && started && !processing {
            processing = true
            event = .processing
        }
        lock.unlock()
        if let event { observer?(event) }
    }

    func failureStage(for error: Error) -> SafeUpdateAcquisitionStage {
        lock.lock()
        let reachedDownload = started
        lock.unlock()
        guard reachedDownload, let error = error as? MapAcquisitionError else { return .preflight }
        switch error {
        case .downloadFailed, .providerUnavailable, .providerConnectionFailed, .downloadIncomplete, .untrustedSourceURL:
            return .download
        case .extractionFailed, .unsafeArchivePath:
            return .extract
        case .invalidPackage, .providerSourceUpdated, .unsupportedPackageFormat, .sourceIdentityMismatch,
             .sourceVersionMismatch, .noIMGFound, .ambiguousIMG, .customMapNotConfirmed, .customMapTooLarge:
            return .sourceValidation
        case .workspaceFailed, .acquisitionWithheld, .insufficientMacStorage:
            return .preflight
        }
    }

    func finish(_ event: SafeUpdateAcquisitionEvent) {
        lock.lock()
        let shouldEmit = started && !finished
        finished = true
        lock.unlock()
        if shouldEmit { observer?(event) }
    }
}

/// Production adapter for the existing Stage 4.1 acquisition pipeline. It
/// does not introduce a second download path or a hardcoded provider URL.
struct MapPackageAcquisitionProvider: SafeUpdateArtifactProvider, Sendable {
    private let acquirer: MapPackageAcquirer
    private let onAcquisition: (@Sendable (SafeUpdateAcquisitionEvent) -> Void)?

    init(
        acquirer: MapPackageAcquirer = MapPackageAcquirer(
            availabilityCheck: { try await MapCatalogLoader().validateCurrentAvailability(package: $0) },
            providerHealthChecker: FoundationMapProviderHealthChecker()
        ),
        onAcquisition: (@Sendable (SafeUpdateAcquisitionEvent) -> Void)? = nil
    ) {
        self.acquirer = acquirer
        self.onAcquisition = onAcquisition
    }

    func acquire(
        package: MapPackage,
        onProgress: (@Sendable (SafeUpdateProgress) -> Void)? = nil
    ) async throws -> SafeUpdateSourceArtifact {
        let evidence = SafeUpdateAcquisitionObserver(onAcquisition)
        do {
            let artifact = try await acquirer.acquire(
                package: package,
                onStateChange: { state in
                    evidence.state(state)
                    let fraction: Double
                    let detail: String
                    switch state {
                    case .validatingDownload: (fraction, detail) = (0, "Checking the downloaded package")
                    case .extracting: (fraction, detail) = (0.2, "Unpacking the map")
                    case .inspectingIMG: (fraction, detail) = (0.4, "Finding the map")
                    case .validatingIdentity: (fraction, detail) = (0.6, "Checking the selected map")
                    case .hashing: (fraction, detail) = (0.8, "Checking map contents")
                    case .validated: (fraction, detail) = (1, "Map prepared")
                    case .idle, .resolvingPackage, .downloading, .failed: return
                    }
                    onProgress?(SafeUpdateProgress(state: .preparing,
                        bytesCompleted: 0, totalBytes: 0, bytesPerSecond: 0,
                        phaseFraction: fraction, detail: detail))
                },
                onDownloadProgress: { progress in
                    onProgress?(SafeUpdateProgress(
                        state: .acquiring,
                        bytesCompleted: progress.bytesDownloaded,
                        totalBytes: progress.totalBytes,
                        bytesPerSecond: progress.bytesPerSecond
                    ))
                },
                onValidationProgress: { fraction in
                    onProgress?(SafeUpdateProgress(state: .preparing,
                        bytesCompleted: 0, totalBytes: 0, bytesPerSecond: 0,
                        phaseFraction: 0.8 + 0.19 * fraction, detail: "Checking map contents"))
                }
            )
            evidence.finish(.succeeded)
            return SafeUpdateSourceArtifact(artifact)
        } catch {
            evidence.finish(Task.isCancelled || error is CancellationError
                || (error as? URLError)?.code == .cancelled ? .cancelled : .failed(MapDownloadFailureReason(error)))
            let stage = evidence.failureStage(for: error)
            if let acquisitionError = error as? MapAcquisitionError {
                throw SafeUpdateAcquisitionError.acquisition(acquisitionError, stage: stage)
            }
            throw SafeUpdateAcquisitionError.failed(error.localizedDescription, stage: stage)
        }
    }
}

protocol SafeUpdateSourceValidator: Sendable {
    func validate(artifact: SafeUpdateSourceArtifact, package: MapPackage,
                  onProgress: (@Sendable (Double) -> Void)?) throws
    func validate(
        artifact: SafeUpdateSourceArtifact,
        package: MapPackage
    ) throws
}

extension SafeUpdateSourceValidator {
    func validate(artifact: SafeUpdateSourceArtifact, package: MapPackage,
                  onProgress: (@Sendable (Double) -> Void)?) throws {
        try validate(artifact: artifact, package: package)
        onProgress?(1)
    }
}

enum SafeUpdateSourceValidationError: LocalizedError, Equatable, Sendable {
    case mismatch(String)

    var errorDescription: String? {
        switch self {
        case .mismatch(let message): return message
        }
    }
}

/// Re-checks the locally acquired IMG immediately before any device write.
/// Stage 4.1 already validates the source; this second check protects the
/// update transaction from a changed or replaced local artifact.
struct DefaultSafeUpdateSourceValidator: SafeUpdateSourceValidator, Sendable {
    func validate(
        artifact: SafeUpdateSourceArtifact,
        package: MapPackage
    ) throws {
        try validate(artifact: artifact, package: package, onProgress: nil)
    }

    func validate(artifact: SafeUpdateSourceArtifact, package: MapPackage,
                  onProgress: (@Sendable (Double) -> Void)?) throws {
        guard let expectedIdentity = package.identity,
              MapIdentityMatcher.matches(
                  actual: MapIdentity(provider: artifact.provider, region: artifact.region),
                  expected: expectedIdentity,
                  providerRegionId: package.providerRegionId,
                  identifier: package.identifier
              ) else {
            throw SafeUpdateSourceValidationError.mismatch("The source provider or region does not match the selected map.")
        }

        guard artifact.version == package.version,
              artifact.catalogPackageID == package.id,
              artifact.installSizeBytes > 0,
              artifact.sha256.count == 64,
              artifact.sha256.allSatisfy({ $0.isHexDigit }) else {
            throw SafeUpdateSourceValidationError.mismatch("The source version or integrity record is incomplete.")
        }

        let expectedFilename = try TerentoManagedFilenameGenerator().filename(
            providerId: package.providerId,
            regionId: package.canonicalRegionId
        )
        guard artifact.targetFilename == expectedFilename else {
            throw SafeUpdateSourceValidationError.mismatch("The source target filename is not the approved Terento name.")
        }

        do {
            let validated = try MapSourceValidator().validate(
                fileURL: artifact.localIMGURL,
                expectedPackage: package,
                onProgress: onProgress
            )
            guard validated.sizeBytes == artifact.installSizeBytes,
                  normalized(validated.sha256) == normalized(artifact.sha256) else {
                throw SafeUpdateSourceValidationError.mismatch("The local source file changed after acquisition.")
            }
        } catch let error as SafeUpdateSourceValidationError {
            throw error
        } catch {
            throw SafeUpdateSourceValidationError.mismatch("The acquired IMG failed its final validation.")
        }
    }

    private func normalized(_ value: String) -> String {
        value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    }
}

enum SafeUpdateTransportError: LocalizedError, Equatable, Sendable {
    case deviceDisconnected(String)
    case writeFailed(String)
    case remoteMissing
    case sizeMismatch
    case hashMismatch
    case metadataMismatch
    case operationFailed(String)

    var errorDescription: String? {
        switch self {
        case .deviceDisconnected(let message),
             .writeFailed(let message),
             .operationFailed(let message):
            return message
        case .remoteMissing: return "The new map was not found after transfer."
        case .sizeMismatch: return "The transferred map size did not match the source."
        case .hashMismatch: return "The transferred map contents did not match the source."
        case .metadataMismatch: return "The transferred map metadata did not match the selected map."
        }
    }
}

/// A complete inventory read in a session validated against the operation's
/// physical device profile. Storage is the immutable operation destination.
struct SafeUpdateInventorySnapshot: Sendable {
    let storageID: UInt32
    let files: [DeviceFile]
    /// What the read covers; injected transports default to the full inventory.
    var scope: DeviceInventoryScope = .full
    var fallback: DeviceInventoryFallback = .none
}

/// The Stage 5.3 transport includes only operations needed by this
/// coordinator. Device adapters must implement transaction cleanup only for
/// the exact object returned by this transaction, never by filename alone.
protocol SafeUpdateTransport: SafeDeleteTransport, Sendable {
    func inspectCurrentObject(_ expected: SafeUpdateRemoteObject,
                              onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject
    func verifyTransactionObject(_ object: SafeUpdateRemoteObject, expected: SafeUpdateSourceArtifact,
                                 onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject
    func readProtectedInventory() throws -> SafeUpdateInventorySnapshot
    func inspectCurrentObject(_ expected: SafeUpdateRemoteObject) throws -> SafeUpdateRemoteObject

    func writeTransactionObject(
        sourceURL: URL,
        targetPath: String,
        onProgress: (@Sendable (TransferProgress) -> Void)?
    ) throws -> SafeUpdateRemoteObject

    func verifyTransactionObject(
        _ object: SafeUpdateRemoteObject,
        expected: SafeUpdateSourceArtifact
    ) throws -> SafeUpdateRemoteObject

    func cleanupTransactionObject(_ object: SafeUpdateRemoteObject) throws
    func readFreeSpace() throws -> UInt64
    func rescanObjects() throws -> [SafeUpdateRemoteObject]
}

extension SafeUpdateTransport {
    func inspectCurrentObject(_ expected: SafeUpdateRemoteObject,
                              onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        let result = try inspectCurrentObject(expected)
        onProgress?(1)
        return result
    }

    func verifyTransactionObject(_ object: SafeUpdateRemoteObject, expected: SafeUpdateSourceArtifact,
                                 onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        let result = try verifyTransactionObject(object, expected: expected)
        onProgress?(1)
        return result
    }
}

protocol SafeUpdateManifestReconciler: Sendable {
    func reconcile(
        deviceKey: String,
        oldObject: SafeUpdateRemoteObject,
        newObject: SafeUpdateRemoteObject,
        package: MapPackage,
        finalObjects: [SafeUpdateRemoteObject]
    ) throws
}

/// Post-delete inventories come from a new MTP session. They establish current
/// stable coordinates and metadata, not continuity of numeric object handles.
/// The earlier full verification remains the content/ownership proof: the live
/// rescan intentionally reports nil hash and unknown ownership.
private enum UpdatePostDeleteSnapshot {
    static func containsVerifiedReplacement(
        old: SafeUpdateRemoteObject,
        verified: SafeUpdateRemoteObject,
        objects: [SafeUpdateRemoteObject]
    ) -> Bool {
        let paths = objects.map { $0.file.path.lowercased() }
        let handles = objects.compactMap { $0.file.itemID }
        guard handles.count == objects.count, !handles.contains(0),
              Set(handles).count == handles.count,
              Set(paths).count == paths.count,
              !objects.contains(where: { $0.file.path.lowercased() == old.file.path.lowercased() }),
              verified.file.path != old.file.path,
              verified.ownership == .managedByTerento,
              verified.version != nil,
              let verifiedHash = verified.sha256?.lowercased(),
              verifiedHash.count == 64,
              verifiedHash.allSatisfy({ $0.isASCII && $0.isHexDigit }) else { return false }

        let candidates = objects.filter { $0.file.path.lowercased() == verified.file.path.lowercased() }
        guard candidates.count == 1, let current = candidates.first,
              current.file.path == verified.file.path,
              current.file.filename == verified.file.filename,
              current.file.path.split(separator: "/").last.map(String.init) == current.file.filename,
              current.file.sizeBytes == verified.file.sizeBytes,
              current.file.itemID != nil, current.file.itemID != 0,
              current.identity == verified.identity,
              current.version == verified.version,
              current.ownership == .unknown || current.ownership == .managedByTerento else { return false }
        // A richer injected/current snapshot may carry content evidence; it
        // must not contradict the verified replacement. Missing live hashes
        // do not pretend that this metadata scan read the file again.
        return current.sha256.map { $0.lowercased() == verifiedHash } ?? true
    }
}

struct LocalSafeUpdateManifestReconciler: SafeUpdateManifestReconciler, Sendable {
    private let store: any TerentoManifestUpdateStore
    private let now: @Sendable () -> Date

    init(
        store: any TerentoManifestUpdateStore = LocalTerentoManifestStore(),
        now: @escaping @Sendable () -> Date = { Date() }
    ) {
        self.store = store
        self.now = now
    }

    func reconcile(
        deviceKey: String,
        oldObject: SafeUpdateRemoteObject,
        newObject: SafeUpdateRemoteObject,
        package: MapPackage,
        finalObjects: [SafeUpdateRemoteObject]
    ) throws {
        guard UpdatePostDeleteSnapshot.containsVerifiedReplacement(
                old: oldObject, verified: newObject, objects: finalObjects
              ),
              let identity = package.identity,
              MapIdentityMatcher.matches(actual: newObject.identity, expected: identity,
                  providerRegionId: package.providerRegionId, identifier: package.identifier),
              let hash = newObject.sha256,
              newObject.version == package.version,
              newObject.ownership == .managedByTerento else {
            throw TerentoManifestStoreError.cleanupFailed
        }

        let entry = TerentoManifestEntry(
            deviceKey: deviceKey,
            devicePath: newObject.file.path,
            filename: newObject.file.filename,
            providerId: identity.provider,
            regionId: identity.region,
            version: package.version,
            sizeBytes: newObject.file.sizeBytes,
            sha256: hash,
            installedAt: now(),
            packageID: package.id,
            artifactID: package.mainArtifact?.id,
            artifactKind: .main,
            bbbikeMetadata: BBBikeMapMetadata(package: package),
            removalProof: newObject.removalProof.flatMap {
                $0.isBound(toFileSizeBytes: newObject.file.sizeBytes, fileSHA256: hash) ? $0 : nil
            }
        )
        try store.replaceAfterUpdate(
            deviceKey: deviceKey,
            oldDevicePath: oldObject.file.path,
            oldFilename: oldObject.file.filename,
            newEntry: entry
        )
    }
}

struct SafeUpdateRequest: Sendable {
    let deviceKey: String
    let identity: DeviceIdentity
    let profile: DeviceInstallProfile?
    let selectedMap: MapPackage
    let comparison: MapComparison
    let currentItem: MapLifecycleItem
    let currentObject: SafeUpdateRemoteObject
    let confirmed: Bool
    let deviceConnected: Bool
    let installationAuthorization: InstallationAuthorizationState
    let deviceConnectionCheck: (@Sendable () -> Bool)?
    let authorizationRefresh: (@Sendable (DeviceIdentity) async -> InstallationAuthorizationState)?
    let currentIdentity: (@Sendable () async -> DeviceIdentity?)?

    init(
        deviceKey: String,
        identity: DeviceIdentity,
        profile: DeviceInstallProfile?,
        selectedMap: MapPackage,
        comparison: MapComparison,
        currentItem: MapLifecycleItem,
        currentObject: SafeUpdateRemoteObject,
        confirmed: Bool,
        deviceConnected: Bool,
        installationAuthorization: InstallationAuthorizationState,
        deviceConnectionCheck: (@Sendable () -> Bool)? = nil,
        authorizationRefresh: (@Sendable (DeviceIdentity) async -> InstallationAuthorizationState)? = nil,
        currentIdentity: (@Sendable () async -> DeviceIdentity?)? = nil
    ) {
        self.deviceKey = deviceKey
        self.identity = identity
        self.profile = profile
        self.selectedMap = selectedMap
        self.comparison = comparison
        self.currentItem = currentItem
        self.currentObject = currentObject
        self.confirmed = confirmed
        self.deviceConnected = deviceConnected
        self.installationAuthorization = installationAuthorization
        self.deviceConnectionCheck = deviceConnectionCheck
        self.authorizationRefresh = authorizationRefresh
        self.currentIdentity = currentIdentity
    }

    func isDeviceConnectedNow() -> Bool {
        deviceConnected && (deviceConnectionCheck?() ?? true)
    }
}

struct SafeUpdateResult: Equatable, Sendable {
    let status: SafeUpdateStatus
    let state: SafeUpdateState
    let message: String
    let storagePlan: StoragePlan?
    let newObject: SafeUpdateRemoteObject?
    let finalObjects: [SafeUpdateRemoteObject]
    let oldMapPreserved: Bool
    var writeStarted: Bool = false
    var cleanupAttempted: Bool = false
    var cleanupSucceeded: Bool = false
    var acquisitionFailureStage: SafeUpdateAcquisitionStage? = nil
    /// Pre/post-write protected inventory scope, counts and durations only.
    var inventoryMetrics: InstallationInventoryMetrics? = nil
    /// The operation stopped before the transaction was entered because the
    /// user or app cancelled it. Nothing was attempted, so it is not reported.
    var cancelledBeforeStart: Bool = false

    var isSuccess: Bool { status.isSuccess }

    /// Classifies the only failures that can occur before the nonthrowing
    /// transaction is entered: lifecycle lease acquisition and the pre-entry
    /// operation-token check. A disconnect/eject invalidates the token or the
    /// lease; a cancellation with a still-current token was not a disconnect.
    static func preEntryInterruption(_ error: Error, lifecycleBusy: Bool,
                                     operationStillCurrent: Bool) -> SafeUpdateResult {
        if lifecycleBusy {
            return SafeUpdateResult(status: .blockedTransactionAlreadyRunning, state: .failed,
                message: "Another Garmin operation is already in progress. Nothing was changed.",
                storagePlan: nil, newObject: nil, finalObjects: [], oldMapPreserved: true)
        }
        if error is CancellationError && operationStillCurrent {
            return SafeUpdateResult(status: .blockedConfirmationRequired, state: .failed,
                message: "The map update was cancelled before it started. Nothing was changed.",
                storagePlan: nil, newObject: nil, finalObjects: [], oldMapPreserved: true,
                cancelledBeforeStart: true)
        }
        return SafeUpdateResult(
            status: .failedDeviceDisconnected,
            state: .failed,
            message: "The Garmin connection changed before the update could finish. The result must be checked again.",
            storagePlan: nil,
            newObject: nil,
            finalObjects: [],
            oldMapPreserved: true
        )
    }
}

struct SafeUpdateTransaction: Sendable {
    private let gate: InstallationTransactionGate
    private let sourceValidator: any SafeUpdateSourceValidator
    private let manifestReconciler: any SafeUpdateManifestReconciler
    /// Records the new device object before the write and keeps the record
    /// until the manifest is reconciled, like a fresh install. Nil (tests
    /// that inject no store) skips this local bookkeeping.
    private let recoveryStore: (any TerentoFailedInstallRecoveryStore)?

    init(
        gate: InstallationTransactionGate = .shared,
        sourceValidator: any SafeUpdateSourceValidator = DefaultSafeUpdateSourceValidator(),
        manifestReconciler: any SafeUpdateManifestReconciler = LocalSafeUpdateManifestReconciler(),
        recoveryStore: (any TerentoFailedInstallRecoveryStore)? = nil
    ) {
        self.gate = gate
        self.sourceValidator = sourceValidator
        self.manifestReconciler = manifestReconciler
        self.recoveryStore = recoveryStore
    }

    func run(
        request: SafeUpdateRequest,
        provider: any SafeUpdateArtifactProvider,
        transport: any SafeUpdateTransport,
        onProgress: (@Sendable (SafeUpdateProgress) -> Void)? = nil
    ) async -> SafeUpdateResult {
        var writeStarted = false
        var cleanupAttempted = false
        var cleanupSucceeded = false
        var inventoryMetrics: InstallationInventoryMetrics?
        var recoveryRecord: TerentoFailedInstallRecoveryRecord?
        func removeRecoveryRecord() {
            guard let recoveryRecord else { return }
            _ = try? recoveryStore?.remove(deviceKey: recoveryRecord.deviceKey,
                devicePath: recoveryRecord.devicePath, filename: recoveryRecord.filename)
        }
        func cleanup(_ object: SafeUpdateRemoteObject, transport: any SafeUpdateTransport) -> SafeUpdateStatus {
            cleanupAttempted = true
            let status = self.cleanup(object, transport: transport)
            cleanupSucceeded = status != .failedCleanup
            if cleanupSucceeded { removeRecoveryRecord() }
            return status
        }
        func failure(_ status: SafeUpdateStatus, _ message: String,
                     storagePlan: StoragePlan? = nil, newObject: SafeUpdateRemoteObject? = nil,
                     oldMapPreserved: Bool = true, finalObjects: [SafeUpdateRemoteObject] = []) -> SafeUpdateResult {
            var result = self.failure(status, message, storagePlan: storagePlan, newObject: newObject,
                                      oldMapPreserved: oldMapPreserved, finalObjects: finalObjects)
            result.writeStarted = writeStarted
            result.cleanupAttempted = cleanupAttempted
            result.cleanupSucceeded = cleanupSucceeded
            result.inventoryMetrics = inventoryMetrics
            return result
        }
        let transactionID = UUID()

        guard request.authorizationRefresh != nil, request.currentIdentity != nil else {
            return failure(.blockedInstallationAuthorization,
                InstallationFailure.installationAuthorizationUnavailable.userLabel)
        }

        func freshAuthorization() async -> InstallationAuthorizationState {
            if let currentIdentity = request.currentIdentity,
               await currentIdentity() != request.identity {
                return .blocked(.pending)
            }
            let decision = await request.authorizationRefresh!(request.identity)
            if let currentIdentity = request.currentIdentity,
               await currentIdentity() != request.identity {
                return .blocked(.pending)
            }
            return decision
        }

        let initialAuthorization = await freshAuthorization()
        guard initialAuthorization.canInstall,
              initialAuthorization.matches(identity: request.identity) else {
            let message = initialAuthorization.blockReason == .catalogUnavailable
                ? InstallationFailure.installationAuthorizationUnavailable.userLabel
                : InstallationFailure.installationAuthorization.userLabel
            return failure(.blockedInstallationAuthorization, message)
        }
        guard request.isDeviceConnectedNow() else {
            return failure(.failedDeviceDisconnected, "The Garmin device is not connected. Nothing was changed.")
        }
        guard request.confirmed else {
            return failure(.blockedConfirmationRequired, "Explicit confirmation is required before replacing the installed map.")
        }
        guard request.currentItem.classification == .terentoManaged,
              request.currentObject.ownership == .managedByTerento else {
            return failure(.blockedNotManaged, "The installed map is not proven to be managed by Terento. It was left untouched.")
        }
        guard let selectedIdentity = request.selectedMap.identity,
              MapIdentityMatcher.matches(
                  actual: request.currentObject.identity,
                  expected: selectedIdentity,
                  providerRegionId: request.selectedMap.providerRegionId,
                  identifier: request.selectedMap.identifier
              ),
              request.currentItem.provider == selectedIdentity.provider,
              MapIdentityMatcher.matches(
                  actual: MapIdentity(
                      provider: request.currentItem.provider,
                      region: request.currentItem.region
                  ),
                  expected: selectedIdentity,
                  providerRegionId: request.selectedMap.providerRegionId,
                  identifier: request.selectedMap.identifier
              ) else {
            return failure(.blockedAmbiguousMapIdentity, "The installed map does not match the selected catalog map. It was left untouched.")
        }
        guard request.currentItem.isInstalled,
              request.currentItem.installedMaps.count == 1,
              request.currentItem.installedMaps.first?.sourceFile == request.currentObject.file,
              request.currentObject.file.itemID != nil,
              request.currentObject.sha256?.count == 64 else {
            return failure(.blockedUnknownState, "The installed map does not have one complete exact identity record.")
        }
        guard let profile = request.profile else {
            return failure(.blockedUnsupportedDevice, "This device has no validated update profile.")
        }
        guard profile.matches(request.identity), profile.supportsMapWrite else {
            return failure(.blockedUnsupportedDevice, "This device is not enabled for the validated map update path.")
        }
        guard profile.targetDirectory == "/GARMIN" else {
            return failure(.blockedUnknownTarget, "The device profile does not provide the validated Garmin map target.")
        }

        func deviceIsConnected() -> Bool {
            request.isDeviceConnectedNow()
        }

        switch request.comparison.status {
        case .updateAvailable:
            break
        case .upToDate, .notInstalled:
            return failure(.blockedNoUpdate, "There is no older Terento-managed map to update.")
        case .newerInstalled:
            return failure(.blockedNewerInstalled, "A newer map is already installed. Terento will not downgrade it.")
        case .unknown:
            return failure(.blockedUnknownState, "The installed map version could not be compared safely.")
        }

        do {
            try gate.acquire(transactionID: transactionID)
        } catch {
            return failure(.blockedTransactionAlreadyRunning, "Another map operation is already in progress.")
        }
        defer { gate.release(transactionID: transactionID) }

        guard let installedVersion = request.currentObject.version,
              installedVersion < request.selectedMap.version else {
            return failure(.blockedNoUpdate, "The installed version is not older than the selected catalog version.")
        }

        emit(.acquiring, onProgress)
        let artifact: SafeUpdateSourceArtifact
        do {
            artifact = try await provider.acquire(
                package: request.selectedMap,
                onProgress: onProgress
            )
        } catch {
            var result = failure(.failedAcquisition, (error as? SafeUpdateAcquisitionError)?.userMessage
                ?? "The selected map could not be acquired from its provider.")
            result.acquisitionFailureStage = (error as? SafeUpdateAcquisitionError)?.stage ?? .preflight
            return result
        }

        defer {
            if let root = artifact.workspaceRootURL { try? MapAcquisitionWorkspace.cleanup(rootURL: root) }
        }
        emit(.validating, onProgress)
        do {
            try sourceValidator.validate(artifact: artifact, package: request.selectedMap,
                onProgress: { fraction in
                    onProgress?(SafeUpdateProgress(state: .validating, bytesCompleted: 0,
                        totalBytes: 0, bytesPerSecond: 0, phaseFraction: fraction * 0.25,
                        detail: "Checking the prepared map"))
                })
        } catch {
            return failure(.failedSourceValidation, error.localizedDescription)
        }

        report(.revalidating, fraction: 0.25, detail: "Checking the installed map", onProgress)
        let current: SafeUpdateRemoteObject
        do {
            current = try transport.inspectCurrentObject(request.currentObject, onProgress: { fraction in
                onProgress?(SafeUpdateProgress(state: .revalidating, bytesCompleted: 0,
                    totalBytes: 0, bytesPerSecond: 0, phaseFraction: 0.25 + 0.7 * fraction,
                    detail: "Checking the installed map"))
            })
        } catch let error as SafeUpdateTransportError {
            return failure(status(for: error), error.localizedDescription)
        } catch {
            return failure(.failedDeviceDisconnected, "The Garmin device could not be revalidated before the update.")
        }

        guard matches(current, request.currentObject),
              current.version == installedVersion,
              current.ownership == .managedByTerento else {
            return failure(.blockedCurrentObjectChanged, "The installed map changed while the new version was being prepared. Nothing was changed.")
        }

        guard let currentItemID = current.file.itemID,
              let currentHash = current.sha256 else {
            return failure(.failedMetadataMismatch, "The current map integrity record is incomplete. Nothing was changed.")
        }

        guard deviceIsConnected() else {
            return failure(.failedDeviceDisconnected, "The Garmin device was disconnected before the update could continue. Nothing was changed.")
        }

        let freeSpace: UInt64
        do {
            freeSpace = try transport.readFreeSpace()
        } catch {
            return failure(.failedDeviceDisconnected, "Current device storage could not be read safely.")
        }
        let storagePlan = StoragePlanner().plan(
            currentFreeSpace: freeSpace,
            selectedMapSizes: [artifact.installSizeBytes]
        )
        guard storagePlan.isAllowed else {
            return failure(
                .blockedInsufficientSpace,
                "There isn't enough space available on the device to keep the old map while the new one is checked. Remove another map, or remove the old map in Manage maps and then install the new version. Nothing was changed.",
                storagePlan: storagePlan
            )
        }

        guard deviceIsConnected() else {
            return failure(.failedDeviceDisconnected, "The Garmin device was disconnected before the new map could be written. The old map remains installed.", storagePlan: storagePlan)
        }

        let targetFilename: String
        do {
            targetFilename = try TerentoManagedFilenameGenerator().versionedFilename(
                providerId: request.selectedMap.providerId,
                regionId: request.selectedMap.canonicalRegionId,
                version: artifact.version
            )
        } catch {
            return failure(.failedWrite, "A safe versioned target filename could not be generated.", storagePlan: storagePlan)
        }
        let targetPath = "/GARMIN/\(targetFilename)"

        let protectedBaseline: ProtectedMapInventory
        let baselineSnapshot: SafeUpdateInventorySnapshot
        let oldKey: ProtectedMapInventory.Key
        let newKey: ProtectedMapInventory.Key
        do {
            let baselineStartedAt = ContinuousClock.now
            let snapshot = try transport.readProtectedInventory()
            inventoryMetrics = InstallationInventoryMetrics(
                prewrite: DeviceInventoryRead(files: snapshot.files, scope: snapshot.scope, fallback: snapshot.fallback),
                durationMilliseconds: Self.milliseconds(since: baselineStartedAt))
            baselineSnapshot = snapshot
            guard snapshot.storageID != 0 else { throw ProtectedMapInventory.Invalid.malformedLocation }
            oldKey = ProtectedMapInventory.Key(storageID: snapshot.storageID,
                path: current.file.path, filename: current.file.filename,
                sizeBytes: current.file.sizeBytes, isFolder: false)
            newKey = ProtectedMapInventory.Key(storageID: snapshot.storageID,
                path: targetPath, filename: targetFilename,
                sizeBytes: artifact.installSizeBytes, isFolder: false)
            protectedBaseline = try ProtectedMapInventory(files: snapshot.files,
                forcedLocations: [oldKey.location, newKey.location])
            guard protectedBaseline.protected.contains(oldKey),
                  !snapshot.files.contains(where: {
                      $0.storageID == snapshot.storageID
                          && $0.path.lowercased() == targetPath.lowercased()
                  }) else {
                return failure(.blockedCurrentObjectChanged,
                    "The installed map or replacement location changed. Nothing was changed.", storagePlan: storagePlan)
            }
        } catch {
            return failure(.failedPostVerify,
                "Existing device content could not be checked safely. Nothing was changed.", storagePlan: storagePlan)
        }

        // This is the last policy gate before the first remote mutation. Once
        // writing starts, verification and cleanup must work without network.
        let writeAuthorization = await freshAuthorization()
        guard writeAuthorization.canInstall,
              writeAuthorization.matches(identity: request.identity) else {
            let message = writeAuthorization.blockReason == .catalogUnavailable
                ? InstallationFailure.installationAuthorizationUnavailable.userLabel
                : InstallationFailure.installationAuthorization.userLabel
            return failure(.blockedInstallationAuthorization, message, storagePlan: storagePlan)
        }
        guard deviceIsConnected() else {
            return failure(.failedDeviceDisconnected, "The Garmin connection changed before writing. Nothing was changed.", storagePlan: storagePlan)
        }

        report(.revalidating, fraction: 1, detail: "Map and device checked", onProgress)
        emit(.writing, onProgress)
        let written: SafeUpdateRemoteObject
        let transferProgress: (@Sendable (TransferProgress) -> Void)?
        if let callback = onProgress {
            transferProgress = { progress in
                callback(SafeUpdateProgress(
                    state: .writing,
                    bytesCompleted: progress.bytesTransferred,
                    totalBytes: progress.totalBytes,
                    bytesPerSecond: progress.bytesPerSecond
                ))
            }
        } else {
            transferProgress = nil
        }
        let newRecoveryRecord = TerentoFailedInstallRecoveryRecord(
            deviceKey: request.deviceKey,
            packageID: request.selectedMap.id,
            providerId: request.selectedMap.providerId,
            regionId: request.selectedMap.identity?.region ?? request.selectedMap.regionId,
            version: artifact.version,
            devicePath: targetPath,
            filename: targetFilename,
            sizeBytes: artifact.installSizeBytes,
            sha256: artifact.sha256,
            createdAt: Date(),
            artifactID: request.selectedMap.mainArtifact?.id,
            artifactKind: .main,
            bbbikeMetadata: BBBikeMapMetadata(package: request.selectedMap)
        )
        do {
            try recoveryStore?.record(newRecoveryRecord)
            recoveryRecord = newRecoveryRecord
        } catch {
            // Local bookkeeping failed before any device call: nothing was changed.
            // Same classification as a fresh install's recovery-record failure (manifest stage).
            return failure(.failedManifestReconciliation, "Terento could not record the update safely. Nothing was changed.", storagePlan: storagePlan)
        }
        do {
            writeStarted = true
            written = try transport.writeTransactionObject(
                sourceURL: artifact.localIMGURL,
                targetPath: targetPath,
                onProgress: transferProgress
            )
        } catch let error as SafeUpdateTransportError {
            // A failed write may still have created a partial object, so the record stays.
            return failure(status(for: error), error.localizedDescription, storagePlan: storagePlan)
        } catch {
            return failure(.failedWrite, "The new map could not be written. The old map remains installed.", storagePlan: storagePlan)
        }

        guard written.file.path == targetPath,
              written.file.filename == targetFilename,
              written.file.itemID != nil else {
            let cleanupStatus = cleanup(written, transport: transport)
            return failure(cleanupStatus, "The write returned an unsafe object identity. The old map remains installed.", storagePlan: storagePlan, newObject: written)
        }

        emit(.verifying, onProgress)
        let verified: SafeUpdateRemoteObject
        do {
            verified = try transport.verifyTransactionObject(written, expected: artifact, onProgress: { fraction in
                onProgress?(SafeUpdateProgress(state: .verifying, bytesCompleted: 0,
                    totalBytes: 0, bytesPerSecond: 0, phaseFraction: min(0.99, fraction),
                    detail: "Reading back and checking the new map"))
            })
        } catch let error as SafeUpdateTransportError {
            let cleanupStatus = cleanup(written, transport: transport)
            return failure(
                cleanupStatus == .failedCleanup ? .failedCleanup : status(for: error),
                error.localizedDescription,
                storagePlan: storagePlan,
                newObject: written
            )
        } catch {
            let cleanupStatus = cleanup(written, transport: transport)
            return failure(
                cleanupStatus == .failedCleanup ? .failedCleanup : .failedWrite,
                "The new map could not be verified. The old map remains installed.",
                storagePlan: storagePlan,
                newObject: written
            )
        }

        guard verified.file.sizeBytes == artifact.installSizeBytes else {
            let cleanupStatus = cleanup(verified, transport: transport)
            return failure(cleanupStatus == .failedCleanup ? .failedCleanup : .failedSizeMismatch, "The new map size did not match the validated source.", storagePlan: storagePlan, newObject: verified)
        }
        guard normalized(verified.sha256) == normalized(artifact.sha256) else {
            let cleanupStatus = cleanup(verified, transport: transport)
            return failure(cleanupStatus == .failedCleanup ? .failedCleanup : .failedHashMismatch, "The new map hash did not match the validated source.", storagePlan: storagePlan, newObject: verified)
        }
        guard MapIdentityMatcher.matches(
                  actual: verified.identity,
                  expected: request.selectedMap.identity,
                  providerRegionId: request.selectedMap.providerRegionId,
                  identifier: request.selectedMap.identifier
              ),
              verified.version == artifact.version,
              verified.ownership == .managedByTerento else {
            let cleanupStatus = cleanup(verified, transport: transport)
            return failure(cleanupStatus == .failedCleanup ? .failedCleanup : .failedMetadataMismatch, "The new map metadata did not match the selected map.", storagePlan: storagePlan, newObject: verified)
        }

        report(.verifying, fraction: 1, detail: "New map verified", onProgress)
        emit(.committing, onProgress)
        let filenameGenerator = TerentoManagedFilenameGenerator()
        let expectedOldVersion: MapVersion? = {
            guard let version = current.version,
                  let baseFilename = try? filenameGenerator.filename(
                    providerId: request.currentObject.identity.provider,
                    regionId: request.currentObject.identity.region
                  ) else {
                return nil
            }

            return current.file.filename == baseFilename ? nil : version
        }()
        guard deviceIsConnected() else {
            return failure(.failedDeviceDisconnected, "The Garmin device was disconnected before the old map could be removed. The verified new map was not reported as complete.", storagePlan: storagePlan, newObject: verified)
        }
        let deleteTarget = SafeDeleteTarget(
            deviceKey: request.deviceKey,
            mapIdentity: request.currentObject.identity,
            ownership: request.currentObject.ownership,
            objectID: currentItemID,
            expectedPath: current.file.path,
            expectedFilename: current.file.filename,
            expectedSizeBytes: current.file.sizeBytes,
            expectedSHA256: currentHash,
            expectedVersion: expectedOldVersion,
            // The native delete uses it only when it is the exact plan for
            // this old map's recorded size and SHA-256.
            removalProof: request.currentObject.removalProof
        )
        let deleteResult = SafeDeleteAdapter().delete(
            target: deleteTarget,
            confirmed: true,
            deviceConnected: deviceIsConnected(),
            rescan: {
                try transport.rescanObjects().map(\.file)
            },
            transport: transport,
            onProgress: { progress in
                onProgress?(SafeUpdateProgress(state: .committing, bytesCompleted: 0,
                    totalBytes: 0, bytesPerSecond: 0, phaseFraction: progress.fractionCompleted,
                    detail: progress.detail))
            }
            // The new object has already passed remote size/hash/metadata
            // verification. Delete the old object only after that gate,
            // without a redundant local full-file copy or backup.
        )
        guard deleteResult.isSuccess else {
            return failure(.failedCommit, "The new map is verified, but removal of the previous map could not be confirmed. The update was not recorded as complete.", storagePlan: storagePlan, newObject: verified,
                oldMapPreserved: false)
        }

        emit(.postVerifying, onProgress)
        let finalObjects: [SafeUpdateRemoteObject]
        do {
            let finalStartedAt = ContinuousClock.now
            let snapshot = try transport.readProtectedInventory()
            inventoryMetrics = inventoryMetrics?.withPostwrite(
                DeviceInventoryRead(files: snapshot.files, scope: snapshot.scope, fallback: snapshot.fallback),
                durationMilliseconds: Self.milliseconds(since: finalStartedAt))
            // Compare in the narrowest scope both reads cover. Objects outside
            // the map scope are not compared when either read is scoped.
            let compared = MapInventoryScope.comparable(baselineSnapshot.files, scope: baselineSnapshot.scope,
                                                        snapshot.files, scope: snapshot.scope)
            let comparableBaseline = compared.scope == baselineSnapshot.scope ? protectedBaseline
                : try ProtectedMapInventory(files: compared.before, forcedLocations: [oldKey.location, newKey.location])
            let finalInventory = try ProtectedMapInventory(files: compared.after,
                forcedLocations: comparableBaseline.protectedLocations.union([newKey.location]))
            guard snapshot.storageID == oldKey.storageID,
                  verified.file.path == newKey.path,
                  verified.file.filename == newKey.filename,
                  verified.file.sizeBytes == newKey.sizeBytes,
                  finalInventory.isExactReplacement(of: comparableBaseline,
                      removing: oldKey, adding: newKey) else {
                return failure(.failedPostVerify,
                    "Existing device content changed during the update. The update was not recorded as complete.",
                    storagePlan: storagePlan, newObject: verified, oldMapPreserved: false)
            }
            report(.postVerifying, fraction: 1.0 / 3, detail: "Checking the remaining maps", onProgress)
            finalObjects = try transport.rescanObjects()
        } catch {
            return failure(.failedPostVerify, "The device could not be rescanned after the update.", storagePlan: storagePlan, newObject: verified, oldMapPreserved: false)
        }
        guard UpdatePostDeleteSnapshot.containsVerifiedReplacement(
            old: current, verified: verified, objects: finalObjects
        ) else {
            return failure(.failedPostVerify, "The final device state did not match the verified update.", storagePlan: storagePlan, newObject: verified, oldMapPreserved: false, finalObjects: finalObjects)
        }

        report(.reconcilingManifest, fraction: 2.0 / 3, detail: "Saving the update record", onProgress)
        // The new map was verified in full against this local artifact; record
        // its sampled removal proof from the same bytes (nil keeps full checks).
        var recordedObject = verified
        recordedObject.removalProof = ManagedRemovalProof.make(
            localFileURL: artifact.localIMGURL,
            fileSizeBytes: artifact.installSizeBytes,
            fileSHA256: artifact.sha256
        )
        do {
            try manifestReconciler.reconcile(
                deviceKey: request.deviceKey,
                oldObject: current,
                newObject: recordedObject,
                package: request.selectedMap,
                finalObjects: finalObjects
            )
        } catch {
            return failure(.failedManifestReconciliation, "The device update finished, but local ownership could not be reconciled safely.", storagePlan: storagePlan, newObject: verified, oldMapPreserved: false, finalObjects: finalObjects)
        }
        removeRecoveryRecord()

        emit(.completed, onProgress)
        return SafeUpdateResult(
            status: .success,
            state: .completed,
            message: "The map was updated, verified, and recorded as managed by Terento.",
            storagePlan: storagePlan,
            newObject: verified,
            finalObjects: finalObjects,
            oldMapPreserved: false,
            writeStarted: true,
            inventoryMetrics: inventoryMetrics
        )
    }

    private static func milliseconds(since start: ContinuousClock.Instant) -> UInt64 {
        let components = start.duration(to: .now).components
        let value = Double(components.seconds) * 1_000
            + Double(components.attoseconds) / 1_000_000_000_000_000
        return UInt64(max(0, value))
    }

    private func matches(_ lhs: SafeUpdateRemoteObject, _ rhs: SafeUpdateRemoteObject) -> Bool {
        lhs.file == rhs.file
            && lhs.identity == rhs.identity
            && lhs.ownership == rhs.ownership
            && normalized(lhs.sha256) == normalized(rhs.sha256)
    }

    private func cleanup(_ object: SafeUpdateRemoteObject, transport: any SafeUpdateTransport) -> SafeUpdateStatus {
        do {
            try transport.cleanupTransactionObject(object)
            return .failedWrite
        } catch {
            return .failedCleanup
        }
    }

    private func status(for error: SafeUpdateTransportError) -> SafeUpdateStatus {
        switch error {
        case .deviceDisconnected: return .failedDeviceDisconnected
        case .remoteMissing: return .failedRemoteMissing
        case .sizeMismatch: return .failedSizeMismatch
        case .hashMismatch: return .failedHashMismatch
        case .metadataMismatch: return .failedMetadataMismatch
        case .writeFailed, .operationFailed: return .failedWrite
        }
    }

    private func normalized(_ value: String?) -> String {
        value?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? ""
    }

    private func report(_ state: SafeUpdateState, fraction: Double, detail: String?,
                        _ callback: (@Sendable (SafeUpdateProgress) -> Void)?) {
        callback?(SafeUpdateProgress(state: state, bytesCompleted: 0, totalBytes: 0,
            bytesPerSecond: 0, phaseFraction: fraction, detail: detail))
    }

    private func emit(
        _ state: SafeUpdateState,
        _ callback: (@Sendable (SafeUpdateProgress) -> Void)?
    ) {
        report(state, fraction: state == .completed ? 1 : 0, detail: nil, callback)
    }

    private func failure(
        _ status: SafeUpdateStatus,
        _ message: String,
        storagePlan: StoragePlan? = nil,
        newObject: SafeUpdateRemoteObject? = nil,
        oldMapPreserved: Bool = true,
        finalObjects: [SafeUpdateRemoteObject] = []
    ) -> SafeUpdateResult {
        SafeUpdateResult(
            status: status,
            state: .failed,
            message: message,
            storagePlan: storagePlan,
            newObject: newObject,
            finalObjects: finalObjects,
            oldMapPreserved: oldMapPreserved
        )
    }
}

// MARK: - Content checks

/// How Safe Update checks the installed map's content before it writes. The
/// method is chosen from the local record before any device read; once
/// chosen, every mismatch or read failure blocks the update and is never
/// retried as the other method.
enum SafeUpdateCurrentMapCheck: Equatable, Sendable {
    /// A Terento-managed map whose manifest entry carries a sampled proof
    /// bound to the recorded size and SHA-256: exact same-session identity plus
    /// the recorded regions and their digest.
    case recordedProof(ManagedRemovalProof)
    /// Entries without a proof (installed by earlier versions), unbound
    /// proofs and anything else: the whole object is read and its SHA-256
    /// compared with the record.
    case fullContent

    static func method(for expected: SafeUpdateRemoteObject) -> SafeUpdateCurrentMapCheck {
        guard expected.ownership == .managedByTerento,
              let hash = expected.sha256?.lowercased(), hash.count == 64,
              hash.allSatisfy({ $0.isASCII && $0.isHexDigit }),
              hash != String(repeating: "0", count: 64),
              let itemID = expected.file.itemID, itemID != 0,
              expected.file.path == "/GARMIN/\(expected.file.filename)",
              let proof = ManagedRemovalProof.forNativeRemoval(expected.removalProof, managed: true,
                  fileSizeBytes: expected.file.sizeBytes, fileSHA256: hash) else {
            return .fullContent
        }
        return .recordedProof(proof)
    }

    var traceName: String {
        switch self {
        case .recordedProof: return "sampled"
        case .fullContent: return "full"
        }
    }

    /// Bytes this check reads over MTP for the installed map (excluding the
    /// small IMG header read used for the identity and version).
    func contentBytes(fileSizeBytes: UInt64) -> UInt64 {
        switch self {
        case .recordedProof(let proof): return proof.sampledBytes(fileSizeBytes: fileSizeBytes)
        case .fullContent: return fileSizeBytes
        }
    }
}

/// A recorded sampled proof that did not verify. Both block the update.
enum SafeUpdateRecordedProofError: Error, Equatable, Sendable {
    case contentMismatch
    case identityMismatch
}

/// The whole-object read of the installed map and its SHA-256.
struct SafeUpdateFullContentRead: Equatable, Sendable {
    let itemID: UInt32
    let sourcePath: String
    let reportedSizeBytes: UInt64
    let sha256: String
    /// IMG metadata parsed from the hashed bytes, when the reader has them.
    var metadata: GarminIMGMetadata? = nil
}

/// The recorded-proof read of the installed map in one device session.
struct SafeUpdateRecordedProofRead: Equatable, Sendable {
    let itemID: UInt32
    let sampledBytes: UInt64
}

/// The install-equivalent sampled read-back of the new map.
struct SafeUpdateSampledReadBack: Equatable, Sendable {
    let itemID: UInt32
    let reportedSizeBytes: UInt64
    let sampledBytes: UInt64
    let sampleCount: Int
    let matchedSampleCount: Int
}

/// Read-only device operations behind Safe Update's content checks.
protocol SafeUpdateContentReader: Sendable {
    func readFullContent(_ file: InstalledMapFile,
                         onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateFullContentRead
    /// Throws `SafeUpdateRecordedProofError` for a content or identity mismatch.
    func readRecordedProof(_ file: InstalledMapFile, sha256: String, proof: ManagedRemovalProof,
                           onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRecordedProofRead
    func readMetadata(_ file: InstalledMapFile) throws -> GarminIMGMetadata
    /// Compares the regions of `offsets` of the written object with the
    /// validated local artifact (the fresh-install read-back).
    func readInstallSamples(_ file: InstalledMapFile, artifact: SafeUpdateSourceArtifact,
                            offsets: [UInt64], sampleLength: UInt32,
                            onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateSampledReadBack
}

/// Safe Update's two content checks, independent of the transport.
struct SafeUpdateContentVerifier: Sendable {
    let reader: any SafeUpdateContentReader

    /// The installed map before writing: the recorded proof for a managed
    /// entry that has one, otherwise the full read and SHA-256.
    func inspectCurrent(_ expected: SafeUpdateRemoteObject,
                        onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        guard let itemID = expected.file.itemID, itemID != 0 else {
            throw SafeUpdateTransportError.operationFailed(
                "The installed map does not have an exact device object identity."
            )
        }
        switch SafeUpdateCurrentMapCheck.method(for: expected) {
        case .recordedProof(let proof):
            return try inspectCurrentByProof(expected, proof: proof, onProgress: onProgress)
        case .fullContent:
            return try inspectCurrentFully(expected, onProgress: onProgress)
        }
    }

    private func inspectCurrentFully(_ expected: SafeUpdateRemoteObject,
                                     onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        let transfer = try reader.readFullContent(expected.file, onProgress: { onProgress?(0.99 * $0) })
        guard transfer.itemID != 0,
              transfer.sourcePath == expected.file.path,
              transfer.reportedSizeBytes == expected.file.sizeBytes else {
            throw SafeUpdateTransportError.operationFailed(
                "The installed map identity changed during validation."
            )
        }
        let identity = try checkedIdentity(of: expected.file, expected: expected.identity, version: expected.version,
                                           metadata: transfer.metadata)
        if let expectedHash = expected.sha256 {
            guard transfer.sha256.caseInsensitiveCompare(expectedHash) == .orderedSame else {
                throw SafeUpdateTransportError.metadataMismatch
            }
        }
        onProgress?(1)
        return SafeUpdateRemoteObject(file: expected.file, identity: identity.identity, version: identity.version,
                                      ownership: expected.ownership, sha256: transfer.sha256)
    }

    private func inspectCurrentByProof(_ expected: SafeUpdateRemoteObject, proof: ManagedRemovalProof,
                                       onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        guard let hash = expected.sha256 else { throw SafeUpdateTransportError.metadataMismatch }
        let read: SafeUpdateRecordedProofRead
        do {
            read = try reader.readRecordedProof(expected.file, sha256: hash, proof: proof,
                                                onProgress: { onProgress?(0.95 * $0) })
        } catch SafeUpdateRecordedProofError.contentMismatch {
            // Exactly as a full SHA-256 mismatch: the update is blocked.
            throw SafeUpdateTransportError.metadataMismatch
        } catch SafeUpdateRecordedProofError.identityMismatch {
            throw SafeUpdateTransportError.operationFailed(
                "The installed map identity changed during validation."
            )
        }
        guard read.itemID != 0 else {
            throw SafeUpdateTransportError.operationFailed(
                "The installed map identity changed during validation."
            )
        }
        guard read.sampledBytes == proof.sampledBytes(fileSizeBytes: expected.file.sizeBytes) else {
            throw SafeUpdateTransportError.metadataMismatch
        }
        let identity = try checkedIdentity(of: expected.file, expected: expected.identity, version: expected.version)
        onProgress?(1)
        // The recorded SHA-256 is the one the proof is bound to; the live
        // regions reproduced its recorded digest in this session.
        return SafeUpdateRemoteObject(file: expected.file, identity: identity.identity, version: identity.version,
                                      ownership: expected.ownership, sha256: hash)
    }

    /// The new map after writing: the fresh-install sampled read-back against
    /// the validated local artifact, with its size and sample-count rules,
    /// then the IMG identity and version of the written object.
    func verifyNew(_ object: SafeUpdateRemoteObject, expected artifact: SafeUpdateSourceArtifact,
                   onProgress: (@Sendable (Double) -> Void)?) throws -> SafeUpdateRemoteObject {
        guard let expectedIdentity = MapIdentity(provider: artifact.provider, region: artifact.region) else {
            throw SafeUpdateTransportError.metadataMismatch
        }
        guard let itemID = object.file.itemID, itemID != 0,
              object.file.sizeBytes == artifact.installSizeBytes else {
            throw SafeUpdateTransportError.metadataMismatch
        }
        let offsets = SampledReadBackPlan.offsets(fileSizeBytes: artifact.installSizeBytes,
                                                  sourceSHA256: artifact.sha256)
        let readBack = try reader.readInstallSamples(object.file, artifact: artifact, offsets: offsets,
            sampleLength: SampledReadBackPlan.sampleLength, onProgress: { onProgress?(0.95 * $0) })
        let verification = TransferVerification.sampled(
            sourceSizeBytes: artifact.installSizeBytes,
            sourceSHA256: artifact.sha256,
            remoteSizeBytes: readBack.reportedSizeBytes,
            sampledBytes: readBack.sampledBytes,
            sampleCount: readBack.sampleCount,
            matchedSampleCount: readBack.matchedSampleCount
        )
        guard verification.isVerified, readBack.sampleCount == offsets.count else {
            throw verification.status == .sizeMismatch
                ? SafeUpdateTransportError.sizeMismatch : SafeUpdateTransportError.hashMismatch
        }
        guard readBack.itemID != 0 else { throw SafeUpdateTransportError.metadataMismatch }
        let identity = try checkedIdentity(of: object.file, expected: expectedIdentity, version: artifact.version)
        onProgress?(1)
        // Verified as fresh installation verifies: the written object's
        // sampled regions equal the validated artifact of this SHA-256.
        return SafeUpdateRemoteObject(file: object.file, identity: identity.identity, version: identity.version,
                                      ownership: .managedByTerento, sha256: artifact.sha256)
    }

    private func checkedIdentity(of file: InstalledMapFile, expected: MapIdentity, version: MapVersion?,
                                 metadata parsed: GarminIMGMetadata? = nil) throws -> (identity: MapIdentity, version: MapVersion?) {
        let metadata = try parsed ?? reader.readMetadata(file)
        guard let identity = MapIdentity(provider: metadata.provider, region: metadata.region),
              MapIdentityMatcher.matches(actual: identity, expected: expected),
              metadata.version == version else {
            throw SafeUpdateTransportError.metadataMismatch
        }
        return (identity, metadata.version)
    }
}
