import CryptoKit
import Foundation

enum MapInstallationStatus: String, Codable, Equatable, Sendable {
    case confirmationRequired = "CONFIRMATION_REQUIRED"
    case installVerified = "INSTALL_VERIFIED_SAMPLED_READBACK_V1"
    case blockedExistingMapConflict = "BLOCKED_EXISTING_MAP_CONFLICT"
    case blockedInsufficientSpace = "BLOCKED_INSUFFICIENT_SPACE"
    case blockedUnknownTarget = "BLOCKED_UNKNOWN_TARGET"
    case blockedUnsupportedDevice = "BLOCKED_UNSUPPORTED_DEVICE"
    case blockedInstallationAuthorization = "BLOCKED_TERENTO_DEVICE_SCOPE"
    case blockedSourceArtifact = "BLOCKED_SOURCE_ARTIFACT"
    case blockedAmbiguousMapIdentity = "BLOCKED_AMBIGUOUS_MAP_IDENTITY"
    case failed = "FAILED"
}

struct MapInstallationDiagnostics: Equatable, Sendable {
    let sourceSizeBytes: UInt64
    let sourceSHA256: String
    let targetPath: String?
    let bytesTransferred: UInt64
    let transferTotalBytes: UInt64
    let elapsedMilliseconds: UInt64
    let remoteObjectExists: Bool
    let remoteSizeBytes: UInt64?
    let remoteSHA256: String?
    let metadataProvider: String?
    let metadataRegion: String?
    let metadataVersion: MapVersion?
    let metadataWarning: String?
    let freeSpaceBefore: UInt64
    let freeSpaceAfter: UInt64?
    let projectedFreeSpace: UInt64?
    let existingFilesProtectionPassed: Bool
    let unrelatedFilesProtectionPassed: Bool
    let writeStarted: Bool
    let remoteObjectCreated: Bool
    let cleanupAttempted: Bool
    let cleanupSucceeded: Bool
    let nativeFailureCode: InstallationNativeFailureCode?
    var failureContext: InstallationFailureContext? = nil
    var originalFailureContext: InstallationFailureContext? = nil
    /// Pre/post-write inventory scope, object counts and durations only.
    var inventoryMetrics: InstallationInventoryMetrics? = nil

    static func initial(
        artifact: ValidatedMapArtifact?,
        freeSpaceBefore: UInt64
    ) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: artifact?.installSizeBytes ?? 0,
            sourceSHA256: artifact?.sha256 ?? "",
            targetPath: nil,
            bytesTransferred: 0,
            transferTotalBytes: artifact?.installSizeBytes ?? 0,
            elapsedMilliseconds: 0,
            remoteObjectExists: false,
            remoteSizeBytes: nil,
            remoteSHA256: nil,
            metadataProvider: nil,
            metadataRegion: nil,
            metadataVersion: nil,
            metadataWarning: nil,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: nil,
            projectedFreeSpace: nil,
            existingFilesProtectionPassed: true,
            unrelatedFilesProtectionPassed: true,
            writeStarted: false,
            remoteObjectCreated: false,
            cleanupAttempted: false,
            cleanupSucceeded: false,
            nativeFailureCode: nil
        )
    }
}

struct MapInstallationRequest: Sendable {
    let identity: DeviceIdentity
    let selectedMap: MapPackage
    let comparison: MapComparison
    let installedMaps: [InstalledMap]
    let inspectedFiles: [InstalledMapFile]
    let beforeDeviceFiles: [DeviceFile]
    let availableStorage: UInt64
    let profile: DeviceInstallProfile?
    let artifact: ValidatedMapArtifact?
    let userConfirmed: Bool
    let installationAuthorization: InstallationAuthorizationState
}

struct MapInstallationResult: Equatable, Sendable {
    let status: MapInstallationStatus
    let failure: InstallationFailure?
    let originalFailure: InstallationFailure?
    let cleanupFailure: InstallationFailure?
    let preflight: InstallationPreflightResult
    let transaction: InstallationTransaction
    let verification: TransferVerification?
    let diagnostics: MapInstallationDiagnostics
    let installedMap: InstalledMap?

    var isSuccess: Bool {
        status == .installVerified
    }

    var failureContext: InstallationFailureContext? { diagnostics.failureContext }
    var originalFailureContext: InstallationFailureContext? { diagnostics.originalFailureContext }

    /// The cause shown to the user. Automatic cleanup is declined by design,
    /// so a cleanup failure must not hide the failure that stopped the install.
    var primaryFailure: InstallationFailure? {
        cleanupFailure != nil ? (originalFailure ?? failure) : failure
    }

    /// A created object may remain on the watch; cleanup never removes it.
    var mayHaveLeftMapOnWatch: Bool {
        status == .failed && diagnostics.remoteObjectCreated && !diagnostics.cleanupSucceeded
    }
}

enum Stage42ArtifactValidationError: String, LocalizedError, Equatable, Sendable {
    case notExactValidatedArtifact
    case sourceUnavailable
    case sourceSizeMismatch
    case sourceHashMismatch
    case sourceFormatMismatch

    var errorDescription: String? {
        switch self {
        case .notExactValidatedArtifact:
            return "The source is not the exact validated catalog artifact."
        case .sourceUnavailable:
            return "The validated map IMG is no longer available locally."
        case .sourceSizeMismatch:
            return "The local map IMG size changed after validation."
        case .sourceHashMismatch:
            return "The local map IMG contents changed after validation."
        case .sourceFormatMismatch:
            return "The downloaded package format does not match the reviewed provider format."
        }
    }
}

protocol MapInstallationArtifactValidator: Sendable {
    func validate(artifact: ValidatedMapArtifact, package: MapPackage) throws
}

/// Catalog-driven artifact validator. It prevents an arbitrary local IMG from
/// reaching the write transport while allowing provider packages and
/// user-confirmed custom IMG files to use their own validated identity, size,
/// hash, and managed filename.
struct Stage42ArtifactValidator: MapInstallationArtifactValidator, Sendable {
    private let providerRegistry: MapProviderRegistry

    init(providerRegistry: MapProviderRegistry = .bundled) {
        self.providerRegistry = providerRegistry
    }

    func validate(artifact: ValidatedMapArtifact, package: MapPackage) throws {
        if package.sourceKind == .custom {
            try validateCustom(artifact: artifact, package: package)
            return
        }

        let expectedFilename = try TerentoManagedFilenameGenerator().filename(
            providerId: package.providerId,
            regionId: package.canonicalRegionId,
            artifactKind: artifact.artifactKind
        )
        let packageProvider = MapIdentity.normalizeProvider(package.providerId)
        let artifactProvider = MapIdentity.normalizeProvider(artifact.provider)

        guard !package.id.isEmpty,
              package.sourceKind == .provider,
              !packageProvider.isEmpty,
              let adapter = providerRegistry.adapter(for: packageProvider),
              !package.regionId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              artifact.catalogPackageID == package.id,
              artifactArtifactIDMatches(artifact, package: package),
              artifact.sourceKind == .provider,
              artifactProvider == packageProvider,
              let expectedIdentity = package.identity,
              MapIdentityMatcher.matches(
                  actual: MapIdentity(provider: artifact.provider, region: artifact.region),
                  expected: expectedIdentity,
                  providerRegionId: package.providerRegionId,
                  identifier: package.identifier
              ),
              artifact.version == package.version,
              artifact.targetFilename == expectedFilename,
              TerentoManagedFilenameGenerator().isValid(artifact.targetFilename),
              artifact.installSizeBytes > 0,
              !artifact.sha256.isEmpty,
              artifact.downloadSizeMatchesCatalog else {
            throw Stage42ArtifactValidationError.notExactValidatedArtifact
        }
        guard artifact.packageFormat == (adapter.usesRawIMGDownload ? .rawIMG : .zip) else {
            throw Stage42ArtifactValidationError.sourceFormatMismatch
        }

        let fileManager = FileManager.default
        guard fileManager.isReadableFile(atPath: artifact.localIMGURL.path) else {
            throw Stage42ArtifactValidationError.sourceUnavailable
        }

        let attributes = try fileManager.attributesOfItem(atPath: artifact.localIMGURL.path)
        guard let number = attributes[.size] as? NSNumber,
              number.uint64Value == artifact.installSizeBytes else {
            throw Stage42ArtifactValidationError.sourceSizeMismatch
        }

        if packageProvider == "bbbike" || packageProvider == "osmapa" || packageProvider == "openfietsmap"
            || packageProvider == "tmz" {
            let source = try MapSourceValidator().validate(fileURL: artifact.localIMGURL, expectedPackage: package)
            guard source.sha256 == artifact.sha256 else { throw Stage42ArtifactValidationError.sourceHashMismatch }
        }
        if packageProvider == "luckymaps" {
            // Main map or contour add-on: revalidate against that artifact's own proof.
            guard let catalogArtifact = package.artifacts.first(where: { $0.kind == artifact.artifactKind }) else {
                throw Stage42ArtifactValidationError.notExactValidatedArtifact
            }
            let source = try MapSourceValidator().validate(fileURL: artifact.localIMGURL,
                expectedPackage: package.acquisitionPackage(for: catalogArtifact))
            guard source.sha256 == artifact.sha256 else { throw Stage42ArtifactValidationError.sourceHashMismatch }
        }
        let actualHash = try localFileSHA256(of: artifact.localIMGURL)
        guard actualHash.caseInsensitiveCompare(artifact.sha256) == .orderedSame else {
            throw Stage42ArtifactValidationError.sourceHashMismatch
        }
    }

    private func artifactArtifactIDMatches(
        _ artifact: ValidatedMapArtifact,
        package: MapPackage
    ) -> Bool {
        guard let expected = package.artifacts.first(where: {
            $0.kind == artifact.artifactKind
        })?.id else {
            return artifact.artifactKind == .main
                && artifact.artifactID == package.id
        }

        if artifact.artifactKind == .main {
            return artifact.artifactID == expected || artifact.artifactID == package.id
        }
        return artifact.artifactID == expected
    }

    private func validateCustom(
        artifact: ValidatedMapArtifact,
        package: MapPackage
    ) throws {
        let expectedFilename = try TerentoManagedFilenameGenerator().filename(
            providerId: package.providerId,
            regionId: package.canonicalRegionId,
            artifactKind: artifact.artifactKind
        )

        guard !package.id.isEmpty,
              MapIdentity.normalizeProvider(package.providerId) == "custom",
              !package.regionId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              artifact.sourceKind == .custom,
              artifact.catalogPackageID == package.id,
              MapIdentity.normalizeProvider(artifact.provider) == "custom",
              let expectedIdentity = package.identity,
              MapIdentity.normalizeRegion(artifact.region) == expectedIdentity.region,
              artifact.version == package.version,
              artifact.targetFilename == expectedFilename,
              TerentoManagedFilenameGenerator().isValid(artifact.targetFilename),
              artifact.installSizeBytes > 0,
              artifact.sha256.count == 64,
              artifact.sha256.allSatisfy(\.isHexDigit),
              artifact.downloadSizeMatchesCatalog,
              artifact.packageFormat == .rawIMG else {
            throw Stage42ArtifactValidationError.notExactValidatedArtifact
        }

        let fileManager = FileManager.default
        guard fileManager.isReadableFile(atPath: artifact.localIMGURL.path) else {
            throw Stage42ArtifactValidationError.sourceUnavailable
        }

        let values = try artifact.localIMGURL.resourceValues(
            forKeys: [.isRegularFileKey, .isSymbolicLinkKey]
        )
        guard values.isRegularFile == true, values.isSymbolicLink != true else {
            throw Stage42ArtifactValidationError.sourceUnavailable
        }

        let attributes = try fileManager.attributesOfItem(atPath: artifact.localIMGURL.path)
        guard let number = attributes[.size] as? NSNumber,
              number.uint64Value == artifact.installSizeBytes else {
            throw Stage42ArtifactValidationError.sourceSizeMismatch
        }

        let actualHash = try localFileSHA256(of: artifact.localIMGURL)
        guard actualHash.caseInsensitiveCompare(artifact.sha256) == .orderedSame else {
            throw Stage42ArtifactValidationError.sourceHashMismatch
        }
    }
}

private final class TransferProgressState: @unchecked Sendable {
    var value: TransferProgress

    init(value: TransferProgress) {
        self.value = value
    }
}

/// The single domain-level Stage 4.2 write coordinator. It owns the safety
/// sequence, but remains independent of libmtp through injected protocols.
struct MapInstallationCoordinator: Sendable {
    private let preflightEngine: InstallationPreflightEngine
    private let artifactValidator: any MapInstallationArtifactValidator
    private let transport: any MapInstallationTransport
    private let deviceReader: any InstallationDeviceReader
    private let manifestStore: any TerentoManifestStore
    private let recoveryStore: any TerentoFailedInstallRecoveryStore
    private let transactionGate: InstallationTransactionGate
    private let now: @Sendable () -> Date
    private let diagnostic: @Sendable (String, String) -> Void

    init(
        preflightEngine: InstallationPreflightEngine = InstallationPreflightEngine(),
        artifactValidator: any MapInstallationArtifactValidator = Stage42ArtifactValidator(),
        transport: any MapInstallationTransport,
        deviceReader: any InstallationDeviceReader,
        manifestStore: any TerentoManifestStore,
        recoveryStore: any TerentoFailedInstallRecoveryStore = LocalTerentoFailedInstallRecoveryStore(),
        transactionGate: InstallationTransactionGate = .shared,
        now: @escaping @Sendable () -> Date = { Date() },
        diagnostic: @escaping @Sendable (String, String) -> Void = { _, _ in }
    ) {
        self.preflightEngine = preflightEngine
        self.artifactValidator = artifactValidator
        self.transport = transport
        self.deviceReader = deviceReader
        self.manifestStore = manifestStore
        self.recoveryStore = recoveryStore
        self.transactionGate = transactionGate
        self.now = now
        self.diagnostic = diagnostic
    }

    func run(
        _ request: MapInstallationRequest,
        onProgress: (@Sendable (TransferProgress) -> Void)? = nil,
        onPhase: (@Sendable (InstallationProcessPhase) -> Void)? = nil,
        onPhaseProgress: (@Sendable (InstallationProcessPhase, Double) -> Void)? = nil
    ) -> MapInstallationResult {
        guard request.installationAuthorization.canInstall,
              request.installationAuthorization.matches(identity: request.identity) else {
            let failure: InstallationFailure = request.installationAuthorization.blockReason == .catalogUnavailable
                ? .installationAuthorizationUnavailable
                : .installationAuthorization
            let preflight = preflightEngine.evaluate(
                identity: request.identity,
                selectedMap: request.selectedMap,
                comparison: request.comparison,
                installedMaps: request.installedMaps,
                inspectedFiles: request.inspectedFiles,
                availableStorage: request.availableStorage,
                profile: request.profile,
                artifactKind: request.artifact?.artifactKind ?? .main
            )
            return blocked(
                status: .blockedInstallationAuthorization,
                failure: failure,
                preflight: preflight,
                transaction: InstallationTransaction(),
                diagnostics: MapInstallationDiagnostics.initial(
                    artifact: request.artifact,
                    freeSpaceBefore: request.availableStorage
                )
            )
        }

        let planningMap = request.artifact.map {
            request.selectedMap.withInstallSize($0.installSizeBytes)
        } ?? request.selectedMap
        let preflight = preflightEngine.evaluate(
            identity: request.identity,
            selectedMap: planningMap,
            comparison: request.comparison,
            installedMaps: request.installedMaps,
            inspectedFiles: request.inspectedFiles,
            availableStorage: request.availableStorage,
            profile: request.profile,
            artifactKind: request.artifact?.artifactKind ?? .main
        )
        var transaction = InstallationTransaction()
        var diagnostics = MapInstallationDiagnostics.initial(
            artifact: request.artifact,
            freeSpaceBefore: request.availableStorage
        )

        guard let artifact = request.artifact else {
            return blocked(
                status: .blockedSourceArtifact,
                failure: .sourceArtifactInvalid,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        // MapEngine performs this before downloading. Repeat it at the
        // mutation coordinator so no alternate caller can write a map that
        // cannot be owned safely after reconnect.
        guard request.identity.localHardwareIdentifier?
            .trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false else {
            return blocked(
                status: .blockedUnsupportedDevice,
                failure: .stableWatchIdentityUnavailable,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        guard preflight.status == .readyNewInstall else {
            return blockedForPreflight(
                preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        guard let targetDirectory = preflight.installTarget,
              let targetFilename = preflight.proposedFilename else {
            return blocked(
                status: .blockedUnknownTarget,
                failure: .unknownInstallTarget,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        let targetPath = "\(targetDirectory)/\(targetFilename)"
        diagnostics = diagnostics.withTarget(
            targetPath: targetPath,
            projectedFreeSpace: preflight.storagePlan?.projectedFreeSpace
        )

        if request.beforeDeviceFiles.contains(where: { $0.path == targetPath }) {
            return blocked(
                status: .blockedAmbiguousMapIdentity,
                failure: .mapIdentityAmbiguous,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        do {
            try artifactValidator.validate(artifact: artifact, package: request.selectedMap)
        } catch {
            // Export only a reviewed reason, never a localized error containing a path.
            let reason = (error as? Stage42ArtifactValidationError)?.rawValue ?? "unknown"
            diagnostic("source_validation", "validation=\(reason)")
            return blocked(
                status: .blockedSourceArtifact,
                failure: .sourceArtifactInvalid,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        do {
            try Stage42TargetPolicy().validate(
                package: request.selectedMap,
                artifact: artifact,
                profile: request.profile,
                identity: request.identity,
                deviceFiles: request.beforeDeviceFiles,
                installedMaps: request.installedMaps,
                inspectedFiles: request.inspectedFiles,
                installationAuthorization: request.installationAuthorization
            )
        } catch let error as Stage42TargetPolicyError {
            if error == .installationAuthorizationRequired
                || error == .installationAuthorizationUnavailable {
                let failure: InstallationFailure = error == .installationAuthorizationUnavailable
                    ? .installationAuthorizationUnavailable
                    : .installationAuthorization
                return blocked(
                    status: .blockedInstallationAuthorization,
                    failure: failure,
                    preflight: preflight,
                    transaction: transaction,
                    diagnostics: diagnostics
                )
            }
            let failure: InstallationFailure = error == .unsupportedDeviceProfile
                ? .unknownInstallTarget
                : .sourceArtifactInvalid
            let status: MapInstallationStatus = error == .unsupportedDeviceProfile
                ? .blockedUnsupportedDevice
                : .blockedSourceArtifact
            return blocked(
                status: status,
                failure: failure,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        } catch {
            return blocked(
                status: .blockedSourceArtifact,
                failure: .sourceArtifactInvalid,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }

        guard request.userConfirmed else {
            try? transaction.begin()
            return MapInstallationResult(
                status: .confirmationRequired,
                failure: nil,
                originalFailure: nil,
                cleanupFailure: nil,
                preflight: preflight,
                transaction: transaction,
                verification: nil,
                diagnostics: diagnostics,
                installedMap: nil
            )
        }

        do {
            try transactionGate.acquire(transactionID: transaction.id)
        } catch {
            return blocked(
                status: .failed,
                failure: .transactionAlreadyRunning,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }
        defer { transactionGate.release(transactionID: transaction.id) }

        let preWriteInventoryStartedAt = ContinuousClock.now
        diagnostic("preflight_inventory_begin", "")
        do {
            let liveRead = try deviceReader.readMapScopeInventory()
            let liveBeforeWrite = liveRead.files
            let preWriteElapsed = elapsedMilliseconds(since: preWriteInventoryStartedAt)
            diagnostic(
                "preflight_inventory_end",
                "elapsed=\(preWriteElapsed)"
            )
            diagnostic("prewrite_inventory_metrics", InstallationInventoryMetrics.traceFields(
                liveRead, durationMilliseconds: preWriteElapsed, baseline: request.beforeDeviceFiles.count))
            diagnostics.inventoryMetrics = InstallationInventoryMetrics(
                prewrite: liveRead, durationMilliseconds: preWriteElapsed)
            // The scan baseline is a full walk. A map-scope live read is compared
            // with the same scope of that baseline; objects outside it are not.
            let preWriteCompared = MapInventoryScope.comparable(
                request.beforeDeviceFiles, scope: .full, liveBeforeWrite, scope: liveRead.scope)
            guard preWriteInventoryIsUnchanged(
                before: preWriteCompared.before,
                live: preWriteCompared.after,
                targetPath: targetPath
            ) else {
                return blocked(
                    status: .blockedAmbiguousMapIdentity,
                    failure: .protectionViolation,
                    preflight: preflight,
                    transaction: transaction,
                    diagnostics: diagnostics.withFailureContexts(Self.protectionContext(
                        before: preWriteCompared.before, after: preWriteCompared.after,
                        targetPath: targetPath, targetFilename: targetFilename,
                        expectedSize: artifact.installSizeBytes, prewrite: true
                    ))
                )
            }
            try transport.validateWriteTarget(identity: request.identity, files: liveBeforeWrite)
        } catch let reason as MapTargetResolutionError {
            diagnostic("target_resolution", "target_reason=\(reason.rawValue)")
            return blocked(status: .blockedUnknownTarget, failure: .unknownInstallTarget,
                preflight: preflight, transaction: transaction,
                diagnostics: diagnostics.withFailureContexts(Self.failureContext(
                    boundary: .prewriteInventory, operation: .inventory)))
        } catch {
            let elapsed = elapsedMilliseconds(since: preWriteInventoryStartedAt)
            diagnostic("preflight_inventory_failed", "elapsed=\(elapsed)")
            let timedDiagnostics = diagnostics
                .withElapsedMilliseconds(elapsed)
                .withNativeFailureCode(.preflightMTPReadFailed)
                .withFailureContexts(Self.failureContext(for: error, boundary: .prewriteInventory, operation: .inventory))
            return blocked(
                status: .failed,
                failure: Self.failure(for: error, during: .preWriteInventory),
                preflight: preflight,
                transaction: transaction,
                diagnostics: timedDiagnostics
            )
        }

        let recoveryRecord = TerentoFailedInstallRecoveryRecord(
            deviceKey: request.identity.localManifestDeviceKey,
            packageID: request.selectedMap.id,
            providerId: request.selectedMap.providerId,
            regionId: request.selectedMap.identity?.region ?? request.selectedMap.regionId,
            version: artifact.version,
            devicePath: targetPath,
            filename: targetFilename,
            sizeBytes: artifact.installSizeBytes,
            sha256: artifact.sha256,
            createdAt: now(),
            artifactID: artifact.artifactID,
            artifactKind: artifact.artifactKind,
            bbbikeMetadata: BBBikeMapMetadata(package: request.selectedMap)
        )

        let startedAt = ContinuousClock.now
        var activeBoundary = InstallationFailureContext.Boundary.preflightPolicyPassed
        // Once the device object exists, a later error must keep its recovery record.
        var writeCompleted = false
        do {
            try transaction.begin()
            try transaction.transition(to: .preparing)
            onPhase?(.preparing)
            onPhaseProgress?(.preparing, 0)
            activeBoundary = .sourceValidationComplete
            try transaction.recordSource(
                sizeBytes: artifact.installSizeBytes,
                sha256: artifact.sha256
            )
            try transaction.transition(to: .readyToWrite)
            onPhaseProgress?(.preparing, 1)
            activeBoundary = .write
            try transaction.transition(to: .writing)
            onPhase?(.installing)
            onPhaseProgress?(.installing, 0)

            do {
                try recoveryStore.record(recoveryRecord)
            } catch {
                // Local-only recovery bookkeeping failed before any device
                // call: this is not a started device write.
                return failureResult(
                    failure: .manifestFailed,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: diagnostics.withFailureContexts(Self.failureContext(for: error, boundary: .manifest, operation: .manifest)),
                    remoteObjectID: nil,
                    shouldCleanup: false
                )
            }

            let progressState = TransferProgressState(
                value: TransferProgress(
                    bytesTransferred: 0,
                    totalBytes: artifact.installSizeBytes
                )
            )
            let written: MTPWrittenMapObject
            // The real device write boundary. A transfer may still fail at
            // zero bytes; progress callbacks do not define this boundary.
            diagnostics = diagnostics.withLifecycle(writeStarted: true)
            do {
                written = try transport.write(
                    sourceURL: artifact.localIMGURL,
                    targetFilename: targetFilename,
                    progress: { progress in
                        let canonical = progress.normalized(sourceSize: artifact.installSizeBytes)
                        progressState.value = canonical
                        onProgress?(canonical)
                    }
                )
            } catch {
                let failure = Self.failure(for: error, during: .write)
                let createdItemID = Self.createdItemID(from: error)
                return failureResult(
                    failure: failure,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: diagnostics.withProgress(
                        progress: progressState.value,
                        elapsedMilliseconds: elapsedMilliseconds(since: startedAt)
                    ).withNativeFailureCode(Self.nativeFailureCode(for: error, during: .write))
                        .withFailureContexts(Self.failureContext(for: error, boundary: .write, operation: .write)),
                    remoteObjectID: createdItemID,
                    shouldCleanup: createdItemID != nil,
                    recoveryRecord: recoveryRecord
                )
            }

            writeCompleted = true
            // A successful native write has completed the write even when the
            // native library omitted its last callback. Read-back is a separate
            // phase and must never replace transfer diagnostics.
            progressState.value = TransferProgress(
                bytesTransferred: artifact.installSizeBytes,
                totalBytes: artifact.installSizeBytes
            )
            onProgress?(progressState.value)
            activeBoundary = .readback
            try transaction.transition(to: .verifying)
            onPhase?(.finishing)
            onPhaseProgress?(.finishing, 0.05)

            // Garmin devices may need a short settle after a large object is
            // committed and the write session is closed. This wait precedes
            // a new, read-only MTP session; the write is never retried.
            // fēnix firmware can keep the just-written object busy after the
            // write session closes. Give it a bounded settle window before a
            // fresh read-only verification session.
            Thread.sleep(forTimeInterval: 3.0)

            let readBack: MTPReadBackMapObject
            do {
                readBack = try transport.readBack(
                    sourceURL: artifact.localIMGURL,
                    targetFilename: targetFilename,
                    expectedItemID: written.itemID,
                    targetPath: targetPath,
                    expectedSizeBytes: artifact.installSizeBytes,
                    sampleOffsets: Self.verificationSampleOffsets(
                        fileSizeBytes: artifact.installSizeBytes,
                        sourceSHA256: artifact.sha256
                    ),
                    sampleLength: Self.verificationSampleLength,
                    progress: { progress in
                        onProgress?(progress)
                        onPhaseProgress?(.finishing, 0.05 + 0.20 * progress.fractionCompleted)
                    }
                )
            } catch {
                return failureResult(
                    failure: Self.failure(for: error, during: .verification),
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: diagnostics.withRemote(
                        exists: true,
                        size: written.sizeBytes,
                        hash: nil,
                        progress: progressState.value,
                        elapsedMilliseconds: elapsedMilliseconds(since: startedAt)
                    ).withNativeFailureCode(Self.nativeFailureCode(for: error, during: .verification))
                        .withFailureContexts(Self.failureContext(for: error, boundary: .readback, operation: .readback)),
                    remoteObjectID: written.itemID,
                    shouldCleanup: true,
                    recoveryRecord: recoveryRecord
                )
            }
            onPhaseProgress?(.finishing, 0.25)

            let verification = TransferVerification.sampled(
                sourceSizeBytes: artifact.installSizeBytes,
                sourceSHA256: artifact.sha256,
                remoteSizeBytes: readBack.reportedSizeBytes,
                sampledBytes: readBack.sampledBytes,
                sampleCount: readBack.sampleCount,
                matchedSampleCount: readBack.matchedSampleCount
            )
            try transaction.recordTransferVerification(verification)
            onPhaseProgress?(.finishing, 0.45)
            var verifiedDiagnostics = diagnostics.withRemote(
                exists: true,
                size: readBack.reportedSizeBytes,
                hash: nil,
                progress: progressState.value,
                elapsedMilliseconds: elapsedMilliseconds(since: startedAt)
            )

            guard verification.isVerified else {
                let failure: InstallationFailure = verification.status == .sizeMismatch
                    ? .sizeMismatch
                    : .hashMismatch
                return failureResult(
                    failure: failure,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withFailureContexts(Self.failureContext(boundary: .readback, operation: .readback)),
                    remoteObjectID: readBack.itemID,
                    shouldCleanup: true,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }

            let metadataResult = verifyMetadata(
                at: artifact.localIMGURL,
                expectedPackage: request.selectedMap,
                artifactKind: artifact.artifactKind
            )
            if let metadataFailure = metadataResult.failure {
                return failureResult(
                    failure: metadataFailure,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withMetadata(
                        provider: metadataResult.provider,
                        region: metadataResult.region,
                        version: metadataResult.version,
                        warning: metadataResult.warning
                    ).withFailureContexts(Self.failureContext(boundary: .readback, operation: .readback)),
                    remoteObjectID: readBack.itemID,
                    shouldCleanup: true,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }
            onPhaseProgress?(.finishing, 0.65)

            let afterFiles: [DeviceFile]
            let afterRead: DeviceInventoryRead
            let afterSnapshot: DeviceSnapshot
            var finalReadBoundary = InstallationFailureContext.Boundary.postwriteInventory
            let postWriteInventoryStartedAt = ContinuousClock.now
            do {
                let firstRead = try deviceReader.readMapScopeInventory()
                let firstInventory = firstRead.files
                recordInventory(firstInventory, targetPath: targetPath, targetFilename: targetFilename,
                                expectedSize: artifact.installSizeBytes, attempt: 1)
                // A freshly written, byte-verified object can be absent from a
                // transient directory listing. Retry that read once before
                // cleanup. A present-but-changed target is never retried into
                // acceptance; the success path performs no extra device call.
                if !firstInventory.contains(where: { $0.path == targetPath }) {
                    afterRead = try deviceReader.readMapScopeInventory()
                    recordInventory(afterRead.files, targetPath: targetPath, targetFilename: targetFilename,
                                    expectedSize: artifact.installSizeBytes, attempt: 2)
                } else {
                    afterRead = firstRead
                }
                afterFiles = afterRead.files
                let postWriteElapsed = elapsedMilliseconds(since: postWriteInventoryStartedAt)
                diagnostic("postwrite_inventory_metrics", InstallationInventoryMetrics.traceFields(
                    afterRead, durationMilliseconds: postWriteElapsed, baseline: request.beforeDeviceFiles.count))
                verifiedDiagnostics.inventoryMetrics = verifiedDiagnostics.inventoryMetrics?.withPostwrite(
                    afterRead, durationMilliseconds: postWriteElapsed)
                finalReadBoundary = .postwriteSnapshot
                afterSnapshot = try deviceReader.readSnapshot()
            } catch {
                return failureResult(
                    failure: Self.failure(for: error, during: .postVerification),
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withFailureContexts(Self.failureContext(
                        for: error, boundary: finalReadBoundary,
                        operation: finalReadBoundary == .postwriteSnapshot ? .snapshot : .inventory
                    )),
                    remoteObjectID: readBack.itemID,
                    shouldCleanup: true,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }

            let postWriteCompared = MapInventoryScope.comparable(
                request.beforeDeviceFiles, scope: .full, afterFiles, scope: afterRead.scope)
            let targetCandidates = afterFiles.filter { $0.path == targetPath }
            guard targetCandidates.count == 1, let targetObject = targetCandidates.first,
                  !targetObject.isFolder,
                  targetObject.itemID != 0,
                  targetObject.filename == targetFilename,
                  targetObject.sizeBytes == artifact.installSizeBytes else {
                return failureResult(
                    failure: .remoteFileMissing,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withFailureContexts(Self.protectionContext(
                        before: postWriteCompared.before, after: postWriteCompared.after,
                        targetPath: targetPath, targetFilename: targetFilename,
                        expectedSize: artifact.installSizeBytes, prewrite: false,
                        targetValidation: true
                    )),
                    remoteObjectID: readBack.itemID,
                    shouldCleanup: true,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }
            onPhaseProgress?(.finishing, 0.85)

            let protection = protectionResult(
                before: postWriteCompared.before,
                after: postWriteCompared.after,
                targetPath: targetPath,
                expectedFilename: targetFilename,
                expectedSizeBytes: artifact.installSizeBytes
            )
            guard protection.unrelatedFilesUnchanged else {
                return failureResult(
                    failure: .protectionViolation,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withProtection(
                        existingFilesUnchanged: protection.existingFilesUnchanged,
                        unrelatedUnchanged: false,
                        freeSpaceAfter: afterSnapshot.freeSpace
                    ).withFailureContexts(Self.protectionContext(
                        before: postWriteCompared.before, after: postWriteCompared.after,
                        targetPath: targetPath, targetFilename: targetFilename,
                        expectedSize: artifact.installSizeBytes, prewrite: false
                    )),
                    remoteObjectID: targetObject.itemID,
                    shouldCleanup: true,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }

            let installedMap = makeManagedMap(
                artifact: artifact,
                package: request.selectedMap,
                target: targetObject,
                metadata: metadataResult
            )
            // The written object passed sampled verification against this
            // local artifact. Record a sampled removal proof from the same
            // artifact (re-hashed in full while sampling); without it, removal
            // keeps the full content check.
            let removalProof = ManagedRemovalProof.make(
                localFileURL: artifact.localIMGURL,
                fileSizeBytes: artifact.installSizeBytes,
                fileSHA256: artifact.sha256
            )
            diagnostic("removal_proof", "recorded=\(removalProof == nil ? 0 : 1) regions=\(removalProof?.offsets.count ?? 0)")
            let manifestEntry = TerentoManifestEntry(
                deviceKey: request.identity.localManifestDeviceKey,
                devicePath: targetPath,
                filename: targetFilename,
                providerId: request.selectedMap.providerId,
                regionId: request.selectedMap.identity?.region ?? request.selectedMap.regionId,
                version: artifact.version,
                sizeBytes: artifact.installSizeBytes,
                sha256: artifact.sha256,
                installedAt: now(),
                packageID: request.selectedMap.id,
                artifactID: artifact.artifactID,
                artifactKind: artifact.artifactKind,
                bbbikeMetadata: BBBikeMapMetadata(package: request.selectedMap),
                removalProof: removalProof
            )

            do {
                try manifestStore.record(manifestEntry)
            } catch {
                return failureResult(
                    failure: .manifestFailed,
                    transaction: &transaction,
                    preflight: preflight,
                    diagnostics: verifiedDiagnostics.withProtection(
                        existingFilesUnchanged: protection.existingFilesUnchanged,
                        unrelatedUnchanged: true,
                        freeSpaceAfter: afterSnapshot.freeSpace
                    ).withFailureContexts(Self.failureContext(for: error, boundary: .manifest, operation: .manifest)),
                    remoteObjectID: nil,
                    shouldCleanup: false,
                    verification: verification,
                    recoveryRecord: recoveryRecord
                )
            }
            onPhaseProgress?(.finishing, 1)

            _ = try? recoveryStore.remove(
                deviceKey: recoveryRecord.deviceKey,
                devicePath: recoveryRecord.devicePath,
                filename: recoveryRecord.filename
            )

            activeBoundary = .manifest
            try transaction.transition(to: .completed)
            return MapInstallationResult(
                status: .installVerified,
                failure: nil,
                originalFailure: nil,
                cleanupFailure: nil,
                preflight: preflight,
                transaction: transaction,
                verification: verification,
                diagnostics: verifiedDiagnostics.withMetadata(
                    provider: metadataResult.provider,
                    region: metadataResult.region,
                    version: metadataResult.version,
                    warning: metadataResult.warning
                ).withProtection(
                    existingFilesUnchanged: protection.existingFilesUnchanged,
                    unrelatedUnchanged: true,
                    freeSpaceAfter: afterSnapshot.freeSpace
                ),
                installedMap: installedMap
            )
        } catch {
            let failure = Self.failure(for: error, during: .write)
            let createdItemID = Self.createdItemID(from: error)
            let keepRecoveryRecord = createdItemID != nil || writeCompleted
            if !keepRecoveryRecord {
                _ = try? recoveryStore.remove(
                    deviceKey: recoveryRecord.deviceKey,
                    devicePath: recoveryRecord.devicePath,
                    filename: recoveryRecord.filename
                )
            }
            return failureResult(
                failure: failure,
                transaction: &transaction,
                preflight: preflight,
                diagnostics: diagnostics.withProgress(
                    progress: TransferProgress(
                        bytesTransferred: 0,
                        totalBytes: artifact.installSizeBytes
                    ),
                    elapsedMilliseconds: elapsedMilliseconds(since: startedAt)
                ).withFailureContexts(Self.failureContext(for: error, boundary: activeBoundary, operation: nil)),
                remoteObjectID: createdItemID,
                shouldCleanup: createdItemID != nil,
                recoveryRecord: keepRecoveryRecord ? recoveryRecord : nil
            )
        }
    }

    private func blockedForPreflight(
        _ preflight: InstallationPreflightResult,
        transaction: InstallationTransaction,
        diagnostics: MapInstallationDiagnostics
    ) -> MapInstallationResult {
        switch preflight.status {
        case .readyWithExistingMapConflict:
            return blocked(
                status: .blockedExistingMapConflict,
                failure: .existingMapConflict,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .blockedInsufficientSpace:
            return blocked(
                status: .blockedInsufficientSpace,
                failure: .insufficientSpace,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .blockedUnknownInstallSize:
            return blocked(
                status: .blockedInsufficientSpace,
                failure: .unknownInstallSize,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .blockedUnknownTarget:
            return blocked(
                status: .blockedUnknownTarget,
                failure: .unknownInstallTarget,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .blockedUnsupportedDevice:
            return blocked(
                status: .blockedUnsupportedDevice,
                failure: .unknownInstallTarget,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .blockedAmbiguousMapIdentity, .blockedMapTypeConflict:
            return blocked(
                status: .blockedAmbiguousMapIdentity,
                failure: .mapIdentityAmbiguous,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .error:
            return blocked(
                status: .failed,
                failure: .sourceArtifactInvalid,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        case .readyNewInstall:
            return blocked(
                status: .failed,
                failure: .invalidStateTransition,
                preflight: preflight,
                transaction: transaction,
                diagnostics: diagnostics
            )
        }
    }

    private func blocked(
        status: MapInstallationStatus,
        failure: InstallationFailure,
        preflight: InstallationPreflightResult,
        transaction: InstallationTransaction,
        diagnostics: MapInstallationDiagnostics
    ) -> MapInstallationResult {
        MapInstallationResult(
            status: status,
            failure: failure,
            originalFailure: nil,
            cleanupFailure: nil,
            preflight: preflight,
            transaction: transaction,
            verification: nil,
            diagnostics: diagnostics,
            installedMap: nil
        )
    }

    private func failureResult(
        failure: InstallationFailure,
        transaction: inout InstallationTransaction,
        preflight: InstallationPreflightResult,
        diagnostics: MapInstallationDiagnostics,
        remoteObjectID: UInt32?,
        shouldCleanup: Bool,
        verification: TransferVerification? = nil,
        recoveryRecord: TerentoFailedInstallRecoveryRecord? = nil
    ) -> MapInstallationResult {
        diagnostic("installation_failure", "elapsed=\(diagnostics.elapsedMilliseconds)")
        var cleanupFailure: InstallationFailure?
        var cleanupContext: InstallationFailureContext?
        var cleanupDeclined = false
        if shouldCleanup, let remoteObjectID, remoteObjectID != 0 {
            do {
                let cleanupFilename = preflight.proposedFilename
                    ?? (try? TerentoManagedFilenameGenerator().filename(
                        providerId: preflight.selectedMap.providerId,
                        regionId: preflight.selectedMap.canonicalRegionId
                    ))
                guard let cleanupFilename else {
                    throw ManagedFilenameError.emptyComponent
                }
                try transport.deleteExact(
                    targetFilename: cleanupFilename,
                    expectedItemID: remoteObjectID,
                    expectedSizeBytes: recoveryRecord?.sizeBytes
                )
                if let recoveryRecord {
                    _ = try? recoveryStore.remove(
                        deviceKey: recoveryRecord.deviceKey,
                        devicePath: recoveryRecord.devicePath,
                        filename: recoveryRecord.filename
                    )
                }
            } catch is CleanupIdentityUnproven {
                // Declined before any device change: the map stays on the watch
                // and the failure that stopped the install remains the result.
                cleanupDeclined = true
            } catch {
                cleanupFailure = .cleanupFailed
                cleanupContext = Self.failureContext(for: error, boundary: .cleanup, operation: .cleanup)
            }
        }

        let cleanupAttempted = shouldCleanup && remoteObjectID != nil && remoteObjectID != 0 && !cleanupDeclined
        diagnostic("cleanup_result", "attempt=\(cleanupAttempted ? 1 : 0) succeeded=\(cleanupAttempted && cleanupFailure == nil ? 1 : 0) declined=\(cleanupDeclined ? 1 : 0)")
        let finalFailure = cleanupFailure ?? failure
        if transaction.state != .failed && transaction.state != .completed {
            try? transaction.fail(finalFailure)
        }

        return MapInstallationResult(
            status: .failed,
            failure: finalFailure,
            originalFailure: cleanupFailure == nil ? nil : failure,
            cleanupFailure: cleanupFailure,
            preflight: preflight,
            transaction: transaction,
            verification: verification,
            diagnostics: diagnostics.withLifecycle(
                remoteObjectCreated: diagnostics.remoteObjectExists || remoteObjectID != nil,
                cleanupAttempted: cleanupAttempted,
                cleanupSucceeded: cleanupAttempted && cleanupFailure == nil
            ).withNativeFailureCode(
                cleanupFailure == nil ? diagnostics.nativeFailureCode : .deleteFailed
            ).withFailureContexts(
                cleanupContext ?? diagnostics.failureContext,
                original: cleanupFailure == nil ? diagnostics.originalFailureContext : diagnostics.failureContext
            ),
            installedMap: nil
        )
    }

    private func recordInventory(_ files: [DeviceFile], targetPath: String,
                                 targetFilename: String, expectedSize: UInt64, attempt: Int) {
        let matches = files.filter { $0.path == targetPath }
        let target = matches.first
        diagnostic("final_inventory", "attempt=\(attempt) matches=\(matches.count) expected_size=\(expectedSize) actual_size=\(target?.sizeBytes ?? 0) folder=\(target?.isFolder == true ? 1 : 0) zero_id=\(target?.itemID == 0 ? 1 : 0) filename_match=\(target?.filename == targetFilename ? 1 : 0)")
    }

    private enum FailurePhase {
        case preWriteInventory
        case write
        case verification
        case postVerification
    }

    private static func failureContext(
        for error: Error? = nil,
        boundary: InstallationFailureContext.Boundary,
        operation: InstallationFailureContext.Operation?
    ) -> InstallationFailureContext {
        let transportError = error as? InstallationTransportError
        if let context = (error as? any InstallationFailureContextProviding)?.failureContext {
            return context.at(boundary)
        }
        return InstallationFailureContext(
            boundary: boundary, classificationSource: .derived,
            devicePresence: transportError?.isConfirmedDeviceDisconnected == true ? .absent : .unknown,
            operation: operation, resultKind: .appError
        )
    }

    /// The diagnostic name of a broken inventory coherence rule; never a path.
    private static func inventoryRule(of error: Error) -> InstallationProtectionContext.InventoryRule? {
        switch error as? ProtectedMapInventory.Invalid {
        case .malformedLocation?: return .malformedLocation
        case .ambiguousLocation?: return .ambiguousLocation
        case .ambiguousHandle?: return .ambiguousHandle
        case .missingAncestor?: return .missingAncestor
        case .ancestorIsNotDirectory?: return .ancestorIsNotDirectory
        case nil: return nil
        }
    }

    /// Observations of an already rejected inventory. This helper never authorizes
    /// a write, changes comparison results, or supplies a cleanup identity.
    private static func protectionContext(
        before: [DeviceFile], after: [DeviceFile], targetPath: String,
        targetFilename: String, expectedSize: UInt64, prewrite: Bool,
        targetValidation: Bool = false
    ) -> InstallationFailureContext {
        func bounded(_ count: Int) -> Int? { (0...16384).contains(count) ? count : nil }
        let candidates = after.filter { $0.path == targetPath }
        let target = candidates.count == 1 ? candidates.first : nil
        // Which coherence rule broke, and on which side, is recorded only as
        // a closed rule name (`InventoryRule`), never as a path.
        var brokenRule: (rule: InstallationProtectionContext.InventoryRule, side: InstallationProtectionContext.InventorySide)?
        let baseline: ProtectedMapInventory?
        do { baseline = try ProtectedMapInventory(files: before) } catch {
            baseline = nil
            brokenRule = Self.inventoryRule(of: error).map { ($0, .baseline) }
        }
        var current: ProtectedMapInventory?
        if let baseline {
            do { current = try ProtectedMapInventory(files: after, forcedLocations: baseline.protectedLocations) } catch {
                current = nil
                brokenRule = Self.inventoryRule(of: error).map { ($0, .live) }
            }
        }
        let beforeLocations = baseline?.protectedLocations ?? []
        let afterLocations = current?.protectedLocations ?? []
        let protectedBefore = before.filter { beforeLocations.contains(.init(storageID: $0.storageID, path: $0.path)) }
        let protectedAfter = after.filter { afterLocations.contains(.init(storageID: $0.storageID, path: $0.path)) }
        let beforeGroups = Dictionary(grouping: protectedBefore.filter { $0.path != targetPath }) {
            CrossSessionInventoryLocation(storageID: $0.storageID, path: $0.path)
        }
        let afterGroups = Dictionary(grouping: protectedAfter.filter { $0.path != targetPath }) {
            CrossSessionInventoryLocation(storageID: $0.storageID, path: $0.path)
        }
        let pairable = baseline != nil && current != nil
        let beforeKeys = Set(beforeGroups.keys)
        let afterKeys = Set(afterGroups.keys)
        let added = pairable ? afterKeys.subtracting(beforeKeys).count : nil
        let removed = pairable ? beforeKeys.subtracting(afterKeys).count : nil
        // A rewritten watch log file is not a protection difference.
        let changedKeys = pairable ? beforeKeys.intersection(afterKeys).filter {
            !(ProtectedMapInventory.isWatchLogFile(beforeGroups[$0]![0])
                && ProtectedMapInventory.isWatchLogFile(afterGroups[$0]![0]))
                && comparable(beforeGroups[$0]![0]) != comparable(afterGroups[$0]![0])
        } : []
        let changed = pairable ? changedKeys.count : nil
        let reason: InstallationProtectionContext.Reason
        if prewrite && !candidates.isEmpty { reason = .targetPresentBeforeWrite }
        else if targetValidation {
            if candidates.isEmpty { reason = .targetMissing }
            else if candidates.count != 1 { reason = .targetDuplicate }
            else if target!.isFolder || target!.itemID == 0 { reason = .targetInvalid }
            else if target!.filename != targetFilename { reason = .targetFilenameMismatch }
            else { reason = .targetSizeMismatch }
        } else if !pairable { reason = .inventoryAmbiguous }
        else if (changed ?? 0) > 0 { reason = .preexistingObjectChanged }
        else if (removed ?? 0) > 0 { reason = .preexistingObjectRemoved }
        else if (added ?? 0) > 0 { reason = .nonTargetObjectAdded }
        else { reason = .inventoryAmbiguous }
        let compared = !targetValidation && !(prewrite && !candidates.isEmpty)
        // The first object (in path order) of the set that decided the reason.
        let deciding: [DeviceFile]? = switch reason {
        case .preexistingObjectChanged: changedKeys.compactMap { beforeGroups[$0]?.first }
        case .preexistingObjectRemoved: beforeKeys.subtracting(afterKeys).compactMap { beforeGroups[$0]?.first }
        case .nonTargetObjectAdded: afterKeys.subtracting(beforeKeys).compactMap { afterGroups[$0]?.first }
        default: nil
        }
        let affectedFolder = deciding
            .flatMap(InstallationProtectionContext.AffectedFolder.decidingObject(in:))
            .map(InstallationProtectionContext.AffectedFolder.init(file:))
        let inventoryRule: InstallationProtectionContext.InventoryRule? = reason == .inventoryAmbiguous
            ? (brokenRule?.rule ?? .unresolvedDifference) : nil
        let inventorySide = reason == .inventoryAmbiguous ? brokenRule?.side : nil
        return InstallationFailureContext(
            boundary: prewrite ? .prewriteProtection : (targetValidation ? .targetValidation : .postwriteProtection),
            classificationSource: .derived, devicePresence: .unknown,
            operation: .protectionCheck, resultKind: .protectionFailed,
            protection: InstallationProtectionContext(
                protectionBoundary: prewrite ? .preWrite : .postWrite,
                protectionReason: reason, stableIdentityComparisonVersion: compared ? 2 : nil,
                beforeObjectCount: bounded(before.count), afterObjectCount: bounded(after.count),
                addedObjectCount: added.flatMap(bounded), removedObjectCount: removed.flatMap(bounded),
                changedObjectCount: changed.flatMap(bounded),
                affectedFolder: affectedFolder,
                inventoryRule: inventoryRule, inventorySide: inventorySide,
                targetPresent: !candidates.isEmpty, targetUnique: candidates.count == 1,
                targetKindMatches: target.map { !$0.isFolder },
                targetFilenameMatches: target.map { $0.filename == targetFilename },
                targetSizeMatches: target.map { $0.sizeBytes == expectedSize },
                targetPathMatches: target.map { $0.path == targetPath }
            )
        )
    }

    private static func failure(for error: Error, during phase: FailurePhase) -> InstallationFailure {
        if let error = error as? InstallationTransportError {
            if error.isConfirmedDeviceDisconnected { return .deviceDisconnected }
            switch error {
            case .remoteFileMissing:
                return .remoteFileMissing
            case .deviceDisconnected(_, _):
                return .deviceDisconnected
            case .targetAlreadyExists:
                return .existingMapConflict
            case .objectIdentityMismatch:
                return .remoteFileMissing
            case .unsupportedDevice:
                return .unknownInstallTarget
            case .liveIdentityMismatch:
                return .unknownInstallTarget
            case .operationFailed(_, _), .contextual:
                switch phase {
                case .preWriteInventory: return .preflightMTPReadFailed
                case .write: return .writeFailed
                case .verification, .postVerification: return .verificationRequired
                }
            }
        }

        switch phase {
        case .preWriteInventory: return .preflightMTPReadFailed
        case .write: return .writeFailed
        case .verification, .postVerification: return .verificationRequired
        }
    }

    private static func nativeFailureCode(
        for error: Error,
        during phase: FailurePhase
    ) -> InstallationNativeFailureCode? {
        guard let error = error as? InstallationTransportError else {
            switch phase {
            case .preWriteInventory: return .preflightMTPReadFailed
            case .write: return .sendObjectFailed
            case .verification, .postVerification: return .readbackFailed
            }
        }
        if error.isConfirmedDeviceDisconnected { return .deviceDisconnected }
        switch error {
        case .targetAlreadyExists: return .targetAlreadyExists
        case .remoteFileMissing: return .remoteFileMissing
        case .objectIdentityMismatch: return .objectIDMismatch
        case .unsupportedDevice: return .unsupportedDevice
        case .liveIdentityMismatch: return .liveIdentityMismatch
        case .deviceDisconnected: return .deviceDisconnected
        case .operationFailed, .contextual:
            switch phase {
            case .preWriteInventory: return .preflightMTPReadFailed
            case .write: return .sendObjectFailed
            case .verification, .postVerification: return .readbackFailed
            }
        }
    }

    private static func createdItemID(from error: Error) -> UInt32? {
        (error as? InstallationTransportError)?.createdItemID
    }

    private static let verificationSampleLength = SampledReadBackPlan.sampleLength

    private static func verificationSampleOffsets(
        fileSizeBytes: UInt64,
        sourceSHA256: String
    ) -> [UInt64] {
        SampledReadBackPlan.offsets(fileSizeBytes: fileSizeBytes, sourceSHA256: sourceSHA256)
    }

    private struct MetadataResult: Sendable {
        let provider: String?
        let region: String?
        let version: MapVersion?
        let rawVersion: String?
        let name: String?
        let family: String?
        let warning: String?
        let failure: InstallationFailure?
    }

    private func verifyMetadata(
        at url: URL,
        expectedPackage: MapPackage,
        artifactKind: MapArtifactKind
    ) -> MetadataResult {
        do {
            let prefix = try MapPackageFormat.readPrefix(
                from: url,
                maxLength: GarminIMGMetadataParser.prefixLength
            )
            let bbbikeMetadata = BBBikeMapMetadata(package: expectedPackage).flatMap {
                BBBikeIMGMetadata.metadata(prefix, context: $0, version: expectedPackage.version)
            }
            // A Lucky Maps header never names its provider: it is read against
            // the catalog region and the artifact kind, as source validation does.
            let luckyMapsMetadata = expectedPackage.sourceKind != .custom
                && MapIdentity.normalizeProvider(expectedPackage.providerId) == "luckymaps"
                ? LuckyMapsIMGMetadata.metadata(prefix, regionId: expectedPackage.canonicalRegionId, kind: artifactKind)
                : nil
            guard let metadata = bbbikeMetadata ?? luckyMapsMetadata ?? GarminIMGMetadataParser().parse(
                prefix,
                filename: url.lastPathComponent
            ) else {
                return MetadataResult(
                    provider: nil,
                    region: nil,
                    version: nil,
                    rawVersion: nil,
                    name: nil,
                    family: nil,
                    warning: expectedPackage.sourceKind == .custom
                        ? "The custom IMG could not be parsed during final verification."
                        : "The validated IMG could not be parsed during final verification.",
                    failure: expectedPackage.sourceKind == .custom
                        ? .metadataMismatch
                        : nil
                )
            }

            if expectedPackage.sourceKind == .custom {
                return MetadataResult(
                    provider: metadata.provider,
                    region: metadata.region,
                    version: metadata.version,
                    rawVersion: metadata.rawVersion,
                    name: metadata.name,
                    family: metadata.family,
                    warning: "Custom map structure verified. Provider updates are unavailable for this file.",
                    failure: nil
                )
            }

            let actualIdentity = MapIdentity(provider: metadata.provider, region: metadata.region)
            guard MapIdentityMatcher.matches(
                actual: actualIdentity,
                expected: expectedPackage.identity,
                providerRegionId: expectedPackage.providerRegionId,
                identifier: expectedPackage.identifier
            ) else {
                return MetadataResult(
                    provider: metadata.provider,
                    region: metadata.region,
                    version: metadata.version,
                    rawVersion: metadata.rawVersion,
                    name: metadata.name,
                    family: metadata.family,
                    warning: nil,
                    failure: .metadataMismatch
                )
            }

            // Contour add-ons carry no package release in their header
            // (MapSourceValidator applies the same rule).
            let isLuckyContours = luckyMapsMetadata != nil && artifactKind == .contours
            let warning = metadata.version == nil && !isLuckyContours
                ? "The verified IMG identity is correct, but its release version could not be parsed again."
                : nil
            if !isLuckyContours, let version = metadata.version, version != expectedPackage.version {
                return MetadataResult(
                    provider: metadata.provider,
                    region: metadata.region,
                    version: version,
                    rawVersion: metadata.rawVersion,
                    name: metadata.name,
                    family: metadata.family,
                    warning: nil,
                    failure: .metadataMismatch
                )
            }

            return MetadataResult(
                provider: metadata.provider,
                region: metadata.region,
                version: metadata.version,
                rawVersion: metadata.rawVersion,
                name: metadata.name,
                family: metadata.family,
                warning: warning,
                failure: nil
            )
        } catch {
            return MetadataResult(
                provider: nil,
                region: nil,
                version: nil,
                rawVersion: nil,
                name: nil,
                family: nil,
                warning: "The verified IMG metadata could not be read again.",
                failure: nil
            )
        }
    }

    private func makeManagedMap(
        artifact: ValidatedMapArtifact,
        package: MapPackage,
        target: DeviceFile,
        metadata: MetadataResult
    ) -> InstalledMap {
        let isCustom = package.sourceKind == .custom
        return InstalledMap(
            name: isCustom ? "Custom map" : (metadata.name ?? package.name),
            provider: isCustom ? nil : (metadata.provider ?? artifact.provider),
            region: isCustom ? nil : (metadata.region ?? artifact.region),
            family: isCustom
                ? (metadata.family ?? "Custom map")
                : (metadata.family ?? artifact.provider),
            rawVersion: metadata.rawVersion ?? artifact.rawRelease,
            version: metadata.version ?? artifact.version,
            identifier: package.identifier,
            productId: nil,
            familyId: nil,
            sizeBytes: target.sizeBytes,
            sourceFile: InstalledMapFile(
                path: target.path,
                filename: target.filename,
                sizeBytes: target.sizeBytes
            ),
            metadataStatus: .parsed,
            managementState: .managedByTerento
        )
    }

    private struct ProtectionResult: Sendable {
        let existingFilesUnchanged: Bool
        let unrelatedFilesUnchanged: Bool
    }

    private func protectionResult(
        before: [DeviceFile],
        after: [DeviceFile],
        targetPath: String,
        expectedFilename: String,
        expectedSizeBytes: UInt64
    ) -> ProtectionResult {
        // Validate raw inventories before excluding the target or forming sets:
        // duplicate identities must never disappear during comparison.
        guard Self.inventoryIsUnambiguous(before), Self.inventoryIsUnambiguous(after),
              !before.contains(where: { $0.path == targetPath }) else {
            return ProtectionResult(existingFilesUnchanged: false, unrelatedFilesUnchanged: false)
        }
        guard let baseline = try? ProtectedMapInventory(files: before),
              let current = try? ProtectedMapInventory(files: after, forcedLocations: baseline.protectedLocations) else {
            return ProtectionResult(existingFilesUnchanged: false, unrelatedFilesUnchanged: false)
        }
        recordToleratedDuplicates(after, event: "postwrite_inventory_duplicates")
        recordGlobalChanges(before: before, after: after, boundary: "postwrite")
        let beforeComparable = ProtectedMapInventory.comparable(baseline.protected)
        let afterComparable = ProtectedMapInventory.comparable(current.protected.filter { $0.path != targetPath })
        let targets = after.filter { $0.path == targetPath }
        let roots = before.filter { $0.path == "/GARMIN" && $0.isFolder }
        let targetUnchanged = roots.count == 1 && targets.count == 1 && targets.allSatisfy {
            $0.storageID == roots[0].storageID && !$0.isFolder
                && $0.itemID != 0
                && $0.filename == expectedFilename
                && $0.sizeBytes == expectedSizeBytes
                && $0.path == targetPath
        }

        return ProtectionResult(
            // This field is retained for compatibility with the Stage 4.2
            // diagnostics schema; it means protected metadata is unchanged,
            // not that every device file or every byte remained unchanged.
            existingFilesUnchanged: beforeComparable == afterComparable,
            unrelatedFilesUnchanged: beforeComparable == afterComparable && targetUnchanged
        )
    }

    private func preWriteInventoryIsUnchanged(
        before: [DeviceFile],
        live: [DeviceFile],
        targetPath: String
    ) -> Bool {
        // Every inventory read may use a different MTP session. Neither item
        // nor parent object handles are stable identity across those sessions.
        guard !before.contains(where: { $0.path == targetPath }),
              !live.contains(where: { $0.path == targetPath }),
              Self.inventoryIsUnambiguous(before), Self.inventoryIsUnambiguous(live) else {
            return false
        }

        guard let baseline = try? ProtectedMapInventory(files: before),
              let current = try? ProtectedMapInventory(files: live, forcedLocations: baseline.protectedLocations) else {
            return false
        }
        recordToleratedDuplicates(live, event: "prewrite_inventory_duplicates")
        recordGlobalChanges(before: before, after: live, boundary: "prewrite")
        return baseline.matches(current)
    }

    /// Local counts only. Firmware churn is an observation, not an attribution.
    private func recordGlobalChanges(before: [DeviceFile], after: [DeviceFile], boundary: String) {
        let old = Set(before.map(Self.comparable))
        let new = Set(after.map(Self.comparable))
        diagnostic("global_inventory_observation",
            "boundary=\(boundary) before=\(before.count) after=\(after.count) removedOrChanged=\(old.subtracting(new).count) addedOrChanged=\(new.subtracting(old).count)")
    }

    private struct CrossSessionInventoryKey: Hashable {
        let storageID: UInt32
        let path: String
        let filename: String
        let sizeBytes: UInt64
        let isFolder: Bool
    }

    private struct CrossSessionInventoryLocation: Hashable {
        let storageID: UInt32
        let path: String
    }

    private static func inventoryIsUnambiguous(_ files: [DeviceFile]) -> Bool {
        for file in files {
            guard !file.filename.isEmpty, !file.filename.contains("/"),
                  file.path.hasPrefix("/"),
                  file.hasMatchingPathFilename else {
                return false
            }
        }
        // A location must resolve to exactly one object even if duplicated
        // entries disagree on size or kind. The only exception is a plain
        // non-map file outside /GARMIN, which ProtectedMapInventory keeps
        // protected and compares as a multiset.
        return ProtectedMapInventory.toleratedDuplicateLocations(in: files) != nil
    }

    /// Local count only: tolerated duplicate locations outside the map scope.
    private func recordToleratedDuplicates(_ files: [DeviceFile], event: String) {
        guard let count = ProtectedMapInventory.toleratedDuplicateLocations(in: files), count > 0 else { return }
        diagnostic(event, "duplicates=\(count)")
    }

    private static func comparable(_ file: DeviceFile) -> CrossSessionInventoryKey {
        CrossSessionInventoryKey(
            storageID: file.storageID, path: file.path, filename: file.filename,
            sizeBytes: file.sizeBytes, isFolder: file.isFolder
        )
    }

    private func elapsedMilliseconds(since start: ContinuousClock.Instant) -> UInt64 {
        let components = start.duration(to: .now).components
        let milliseconds = Double(components.seconds) * 1_000
            + Double(components.attoseconds) / 1_000_000_000_000_000
        return UInt64(max(0, milliseconds))
    }
}

private extension MapInstallationDiagnostics {
    func withFailureContexts(
        _ failureContext: InstallationFailureContext?,
        original: InstallationFailureContext? = nil
    ) -> MapInstallationDiagnostics {
        var copy = self
        copy.failureContext = failureContext
        copy.originalFailureContext = original
        return copy
    }

    func withTarget(targetPath: String, projectedFreeSpace: UInt64?) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted,
            remoteObjectCreated: remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withProgress(progress: TransferProgress, elapsedMilliseconds: UInt64) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: progress.bytesTransferred,
            transferTotalBytes: progress.totalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted,
            remoteObjectCreated: remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withElapsedMilliseconds(_ elapsedMilliseconds: UInt64) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted,
            remoteObjectCreated: remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withRemote(
        exists: Bool,
        size: UInt64?,
        hash: String?,
        progress: TransferProgress,
        elapsedMilliseconds: UInt64
    ) -> MapInstallationDiagnostics {
        withProgress(progress: progress, elapsedMilliseconds: elapsedMilliseconds).withRemoteOnly(
            exists: exists,
            size: size,
            hash: hash
        )
    }

    private func withRemoteOnly(
        exists: Bool,
        size: UInt64?,
        hash: String?
    ) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: exists,
            remoteSizeBytes: size,
            remoteSHA256: hash,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted,
            remoteObjectCreated: exists || remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withMetadata(
        provider: String?,
        region: String?,
        version: MapVersion?,
        warning: String?
    ) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: provider,
            metadataRegion: region,
            metadataVersion: version,
            metadataWarning: warning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted,
            remoteObjectCreated: remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withProtection(
        existingFilesUnchanged: Bool,
        unrelatedUnchanged: Bool,
        freeSpaceAfter: UInt64?
    ) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesUnchanged,
            unrelatedFilesProtectionPassed: unrelatedUnchanged,
            writeStarted: writeStarted,
            remoteObjectCreated: remoteObjectCreated,
            cleanupAttempted: cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withLifecycle(
        writeStarted: Bool? = nil,
        remoteObjectCreated: Bool? = nil,
        cleanupAttempted: Bool? = nil,
        cleanupSucceeded: Bool? = nil
    ) -> MapInstallationDiagnostics {
        MapInstallationDiagnostics(
            sourceSizeBytes: sourceSizeBytes,
            sourceSHA256: sourceSHA256,
            targetPath: targetPath,
            bytesTransferred: bytesTransferred,
            transferTotalBytes: transferTotalBytes,
            elapsedMilliseconds: elapsedMilliseconds,
            remoteObjectExists: remoteObjectExists,
            remoteSizeBytes: remoteSizeBytes,
            remoteSHA256: remoteSHA256,
            metadataProvider: metadataProvider,
            metadataRegion: metadataRegion,
            metadataVersion: metadataVersion,
            metadataWarning: metadataWarning,
            freeSpaceBefore: freeSpaceBefore,
            freeSpaceAfter: freeSpaceAfter,
            projectedFreeSpace: projectedFreeSpace,
            existingFilesProtectionPassed: existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: unrelatedFilesProtectionPassed,
            writeStarted: writeStarted ?? self.writeStarted,
            remoteObjectCreated: remoteObjectCreated ?? self.remoteObjectCreated,
            cleanupAttempted: cleanupAttempted ?? self.cleanupAttempted,
            cleanupSucceeded: cleanupSucceeded ?? self.cleanupSucceeded,
            nativeFailureCode: nativeFailureCode,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }

    func withNativeFailureCode(_ code: InstallationNativeFailureCode?) -> MapInstallationDiagnostics {
        let copy = withLifecycle()
        return MapInstallationDiagnostics(
            sourceSizeBytes: copy.sourceSizeBytes, sourceSHA256: copy.sourceSHA256,
            targetPath: copy.targetPath, bytesTransferred: copy.bytesTransferred,
            transferTotalBytes: copy.transferTotalBytes, elapsedMilliseconds: copy.elapsedMilliseconds,
            remoteObjectExists: copy.remoteObjectExists, remoteSizeBytes: copy.remoteSizeBytes,
            remoteSHA256: copy.remoteSHA256, metadataProvider: copy.metadataProvider,
            metadataRegion: copy.metadataRegion, metadataVersion: copy.metadataVersion,
            metadataWarning: copy.metadataWarning, freeSpaceBefore: copy.freeSpaceBefore,
            freeSpaceAfter: copy.freeSpaceAfter, projectedFreeSpace: copy.projectedFreeSpace,
            existingFilesProtectionPassed: copy.existingFilesProtectionPassed,
            unrelatedFilesProtectionPassed: copy.unrelatedFilesProtectionPassed,
            writeStarted: copy.writeStarted, remoteObjectCreated: copy.remoteObjectCreated,
            cleanupAttempted: copy.cleanupAttempted, cleanupSucceeded: copy.cleanupSucceeded,
            nativeFailureCode: code,
            failureContext: failureContext,
            originalFailureContext: originalFailureContext,
            inventoryMetrics: inventoryMetrics
        )
    }
}

extension InstallationProtectionContext.AffectedFolder {
    private static let buckets: Set<Self> = [.mapFile, .garminRoot, .garminOther, .outsideGarmin]

    /// The first object in path order; the storage ID only breaks a tie.
    static func decidingObject(in files: [DeviceFile]) -> DeviceFile? {
        files.min { ($0.path, $0.storageID) < ($1.path, $1.storageID) }
    }

    init(file: DeviceFile) {
        if ProtectedMapInventory.isMapFile(file) { self = .mapFile; return }
        let parts = file.path.split(separator: "/", omittingEmptySubsequences: true)
        guard parts.first?.lowercased() == "garmin" else { self = .outsideGarmin; return }
        if parts.count == 1 || (parts.count == 2 && !file.isFolder) { self = .garminRoot; return }
        let folder = parts[1].lowercased()
        let named = Self.allCases.first { !Self.buckets.contains($0) && $0.rawValue.lowercased() == folder }
        self = named ?? .garminOther
    }
}
