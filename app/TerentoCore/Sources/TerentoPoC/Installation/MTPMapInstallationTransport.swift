import Foundation
#if canImport(LibMTPBridge)
import LibMTPBridge
#endif
extension MTPTransport: InstallationDeviceReader {}

private final class MTPProgressBox: @unchecked Sendable {
    let callback: @Sendable (TransferProgress) -> Void

    init(callback: @escaping @Sendable (TransferProgress) -> Void) {
        self.callback = callback
    }
}

private func terentoMTPProgressCallback(
    _ sent: UInt64,
    _ total: UInt64,
    _ context: UnsafeRawPointer?
) -> Int32 {
    guard let context else {
        return 0
    }

    let box = Unmanaged<MTPProgressBox>
        .fromOpaque(UnsafeMutableRawPointer(mutating: context))
        .takeUnretainedValue()
    box.callback(TransferProgress(bytesTransferred: sent, totalBytes: total))
    return 0
}

struct MTPMapInstallationTransport: MapInstallationTransport, Sendable {
    private static let errorCapacity = 2048
    private static let targetDirectory = "/GARMIN"
    private let operationGate: MTPOperationGate
    private let lifecycleLease: MTPOperationLease?
    private let operationProfile: DeviceMapOperationProfile?
    private let mutationPurpose: MapMutationPurpose
    private let mutationOperation: NativeMutationOperation

    init(
        operationProfile: DeviceMapOperationProfile? = nil,
        operationGate: MTPOperationGate = .shared,
        lifecycleLease: MTPOperationLease? = nil,
        mutationPurpose: MapMutationPurpose = .install
    ) {
        self.operationProfile = operationProfile
        self.mutationPurpose = mutationPurpose
        self.mutationOperation = NativeMutationOperation(mode: mutationPurpose)
        self.operationGate = operationGate
        self.lifecycleLease = lifecycleLease
    }

    func validateWriteTarget(identity: DeviceIdentity, files: [DeviceFile]) throws {
        do {
            let resolved = try ResolvedMapWriteProfile.resolve(identity: identity, files: files)
            guard resolved.operationProfile == operationProfile else {
                throw MapTargetResolutionError.profileMismatch
            }
        } catch let reason as MapTargetResolutionError {
            FinishingTrace.event("target_resolution", "target_reason=\(reason.rawValue)")
            throw reason
        }
    }

    func write(
        sourceURL: URL,
        targetFilename: String,
        progress: @escaping @Sendable (TransferProgress) -> Void
    ) throws -> MTPWrittenMapObject {
        try operationGate.withOperation(
            kind: .install,
            lifecycleLease: lifecycleLease
        ) {
            try writeUncoordinated(
                sourceURL: sourceURL,
                targetFilename: targetFilename,
                progress: progress
            )
        }
    }

    private func writeUncoordinated(
        sourceURL: URL,
        targetFilename: String,
        progress: @escaping @Sendable (TransferProgress) -> Void
    ) throws -> MTPWrittenMapObject {
        guard let operationProfile else {
            throw InstallationTransportError.unsupportedDevice
        }
        var itemID: UInt32 = 0
        var sizeBytes: UInt64 = 0
        var writeFailure = TerentoMTPWriteFailure()
        var errorBuffer = [CChar](repeating: 0, count: Self.errorCapacity)
        let validatedSourceSize: UInt64? = {
            guard let attributes = try? FileManager.default.attributesOfItem(atPath: sourceURL.path),
                  let fileSize = attributes[.size] as? NSNumber else {
                return nil
            }
            return fileSize.uint64Value
        }()
        let progressBox = MTPProgressBox { transfer in
            guard let validatedSourceSize, validatedSourceSize > 0 else {
                progress(transfer)
                return
            }

            // libmtp progress callbacks are not consistent across all
            // Garmin firmware versions. Keep the UI and diagnostics tied to
            // the validated source artifact, never to an invalid callback
            // total or a value beyond the file being transferred.
            progress(TransferProgress(
                bytesTransferred: min(transfer.bytesTransferred, validatedSourceSize),
                totalBytes: validatedSourceSize,
                bytesPerSecond: transfer.bytesPerSecond
            ))
        }

        // The C bridge invokes the callback synchronously and does not retain
        // its context. Keep the box alive for the complete C call anyway so
        // this remains safe if the bridge implementation changes later.
        let result: Int32 = try withExtendedLifetime(progressBox) {
            try withNativeMapOperationProfile(operationProfile) { nativeProfile in
                try sourceURL.path.withCString { sourcePath in
                    try targetFilename.withCString { filename in
                        try errorBuffer.withUnsafeMutableBufferPointer { errorPointer in
                            try authorizedMutation(purpose: mutationPurpose, filename: targetFilename,
                                size: validatedSourceSize ?? 0, sha256: nil) { authorization, record in
                            terento_mtp_install_map_file_authorized(
                                nativeProfile, authorization, record, &writeFailure,
                                sourcePath,
                                filename,
                                &itemID,
                                &sizeBytes,
                                terentoMTPProgressCallback,
                                UnsafeRawPointer(Unmanaged.passUnretained(progressBox).toOpaque()),
                                errorPointer.baseAddress,
                                errorPointer.count
                            )
                            }
                        }
                    }
                }
            }
        }

        guard result == 0 else {
            throw Self.writeError(
                result: result,
                message: errorMessage(from: errorBuffer),
                createdItemID: itemID == 0 ? nil : itemID,
                writeFailure: writeFailure
            )
        }

        guard itemID != 0 else {
            throw InstallationTransportError.operationFailed(
                "The Garmin device did not return a safe object identity.",
                createdItemID: nil
            )
        }

        return MTPWrittenMapObject(itemID: itemID, sizeBytes: sizeBytes)
    }

    func readBack(
        sourceURL: URL,
        targetFilename: String,
        expectedItemID: UInt32,
        targetPath: String,
        expectedSizeBytes: UInt64,
        sampleOffsets: [UInt64],
        sampleLength: UInt32,
        progress: @escaping @Sendable (TransferProgress) -> Void
    ) throws -> MTPReadBackMapObject {
        // Only the parent may repeat the check, never inside one session:
        // every attempt is a new bounded worker and so a new USB session.
        // `SampledReadBackRetryPolicy.run` owns the count and the time bound:
        // at most one repeat in total, after a metadata lookup that did not
        // find the exact object or after a sample that could not be read.
        // Every other failure, a mismatch and any second failure end the
        // verification as before and may require a reconnect.
        // A repeated check restarts its byte count; the bar must not go back.
        let monotonicProgress = MonotonicTransferProgress(progress)
        return try SampledReadBackRetryPolicy.run(
            isWorker: MTPFinishingWorker.isWorker,
            now: { ProcessInfo.processInfo.systemUptime },
            sleep: { Thread.sleep(forTimeInterval: $0) },
            trace: { FinishingTrace.event($0, $1) }
        ) { remaining in
            try operationGate.withOperation(
                kind: .install,
                lifecycleLease: lifecycleLease
            ) {
                try readBackUncoordinated(
                    sourceURL: sourceURL,
                    targetFilename: targetFilename,
                    expectedItemID: expectedItemID,
                    targetPath: targetPath,
                    expectedSizeBytes: expectedSizeBytes,
                    sampleOffsets: sampleOffsets,
                    sampleLength: sampleLength,
                    remainingTime: remaining,
                    progress: { monotonicProgress.report($0) }
                )
            }
        }
    }

    fileprivate static func traceError(_ error: Error) -> String {
        SampledReadBackRetryPolicy.traceName(of: error)
    }

    private func readBackUncoordinated(
        sourceURL: URL,
        targetFilename: String,
        expectedItemID: UInt32,
        targetPath: String,
        expectedSizeBytes: UInt64,
        sampleOffsets: [UInt64],
        sampleLength: UInt32,
        remainingTime: TimeInterval,
        progress: @escaping @Sendable (TransferProgress) -> Void
    ) throws -> MTPReadBackMapObject {
        guard let operationProfile else {
            throw InstallationTransportError.unsupportedDevice
        }
        if !MTPFinishingWorker.isWorker {
            let response = try MTPFinishingWorker.perform(.init(
                operation: .samples, profile: operationProfile, sourceURL: sourceURL,
                filename: targetFilename, itemID: expectedItemID, size: expectedSizeBytes,
                offsets: sampleOffsets, length: sampleLength
            ), progress: progress, sampleTimeout: remainingTime)
            guard let object = response.object, object.targetPath == targetPath else {
                throw InstallationTransportError.objectIdentityMismatch
            }
            progress(TransferProgress(bytesTransferred: object.sampledBytes, totalBytes: object.sampledBytes))
            return object
        }
        guard targetPath == "\(Self.targetDirectory)/\(targetFilename)" else {
            throw InstallationTransportError.operationFailed(
                "The managed map target path is invalid.",
                createdItemID: nil
            )
        }

        var sampledBytes: UInt64 = 0
        var matchedSamples: UInt32 = 0
        var resolvedItemID: UInt32 = 0
        let requestedSampleCount = sampleOffsets.count
        var errorBuffer = [CChar](repeating: 0, count: Self.errorCapacity)
        let progressBox = MTPProgressBox(callback: progress)

        let result: Int32 = withExtendedLifetime(progressBox) {
            withNativeMapOperationProfile(operationProfile) { nativeProfile in
                sampleOffsets.withUnsafeBufferPointer { offsetsBuffer in
                    sourceURL.path.withCString { sourcePath in
                        targetFilename.withCString { filename in
                            errorBuffer.withUnsafeMutableBufferPointer { errorPointer in
                                terento_mtp_verify_managed_map_samples(
                                    nativeProfile,
                                    sourcePath,
                                    filename,
                                    expectedItemID,
                                    expectedSizeBytes,
                                    &resolvedItemID,
                                    offsetsBuffer.baseAddress,
                                    offsetsBuffer.count,
                                    sampleLength,
                                    &sampledBytes,
                                    &matchedSamples,
                                    terentoMTPProgressCallback,
                                    UnsafeRawPointer(Unmanaged.passUnretained(progressBox).toOpaque()),
                                    errorPointer.baseAddress,
                                    errorPointer.count
                                )
                            }
                        }
                    }
                }
            }
        }

        guard result == 0 else {
            throw Self.verifyError(
                result: result,
                message: errorMessage(from: errorBuffer)
            )
        }

        guard resolvedItemID != 0 else {
            throw InstallationTransportError.objectIdentityMismatch
        }

        return MTPReadBackMapObject(
            itemID: resolvedItemID,
            targetPath: targetPath,
            reportedSizeBytes: expectedSizeBytes,
            sampledBytes: sampledBytes,
            sampleCount: requestedSampleCount,
            matchedSampleCount: Int(matchedSamples)
        )
    }

    /// Upload sessions have ended by this point. Neither a historical handle nor
    /// filename/size proves creation provenance, so automatic cleanup cannot delete.
    func deleteExact(targetFilename: String, expectedItemID: UInt32, expectedSizeBytes: UInt64?) throws {
        throw CleanupIdentityUnproven()
    }

    func deleteAuthorized(targetFilename: String, expectedItemID: UInt32,
                          expectedSizeBytes: UInt64, expectedSHA256: String,
                          purpose: MapMutationPurpose,
                          removalProof: ManagedRemovalProof? = nil,
                          onProgress: (@Sendable (TransferProgress) -> Void)? = nil) throws {
        guard [.removeManaged, .removeExternal, .updateOld].contains(purpose),
              expectedSHA256.count == 64, expectedSHA256.allSatisfy({ $0.isHexDigit }),
              expectedSHA256 != String(repeating: "0", count: 64) else {
            throw InstallationTransportError.operationFailed("Removal evidence is incomplete. Nothing was removed.", createdItemID: nil)
        }
        let sampledProof = ManagedRemovalProof.forNativeRemoval(removalProof,
            managed: purpose == .removeManaged || purpose == .updateOld,
            fileSizeBytes: expectedSizeBytes, fileSHA256: expectedSHA256)
        FinishingTrace.event("removal_check", "method=\(sampledProof == nil ? "full" : "sampled") "
            + "bytes=\(sampledProof?.sampledBytes(fileSizeBytes: expectedSizeBytes) ?? expectedSizeBytes)")
        try operationGate.withOperation(kind: .remove, lifecycleLease: lifecycleLease) {
            guard let operationProfile else { throw InstallationTransportError.unsupportedDevice }
            var errorBuffer = [CChar](repeating: 0, count: Self.errorCapacity)
            let progressBox = MTPProgressBox(callback: onProgress ?? { _ in })
            let result = try withExtendedLifetime(progressBox) {
                try withNativeMapOperationProfile(operationProfile) { nativeProfile in
                    try targetFilename.withCString { filename in
                        try errorBuffer.withUnsafeMutableBufferPointer { errorPointer in
                            try authorizedMutation(purpose: purpose, filename: targetFilename,
                                size: expectedSizeBytes, sha256: expectedSHA256,
                                removalProof: sampledProof) { authorization, record in
                                if purpose == .removeExternal {
                                    return terento_mtp_delete_external_map_authorized(nativeProfile, authorization, record,
                                        filename, expectedItemID, expectedSizeBytes, terentoMTPProgressCallback,
                                        UnsafeRawPointer(Unmanaged.passUnretained(progressBox).toOpaque()),
                                        errorPointer.baseAddress, errorPointer.count)
                                }
                                return terento_mtp_delete_managed_map_authorized(nativeProfile, authorization, record,
                                    filename, expectedItemID, expectedSizeBytes, terentoMTPProgressCallback,
                                        UnsafeRawPointer(Unmanaged.passUnretained(progressBox).toOpaque()),
                                        errorPointer.baseAddress, errorPointer.count)
                            }
                        }
                    }
                }
            }
            guard result == 0 else { throw Self.mapError(result: result, message: errorMessage(from: errorBuffer)) }
        }
    }

    func bindUpdateOldTarget(filename: String, size: UInt64, sha256: String) throws {
        try mutationOperation.bindOldTarget(scope: mutationScope(filename: filename, size: size, sha256: sha256))
    }

    func markUpdateVerified(filename: String, size: UInt64, sha256: String) throws {
        try mutationOperation.markUpdateVerified(filename: filename, size: size, sha256: sha256)
    }

    private func mutationScope(filename: String, size: UInt64, sha256: String?) throws -> NativeMutationLedger.Scope {
        guard let profile = operationProfile else { throw InstallationTransportError.unsupportedDevice }
        return NativeMutationLedger.Scope(physicalIdentifierSource: profile.physicalIdentifierSource,
            physicalIdentifier: profile.physicalIdentifier, expectedStorageID: profile.expectedStorageID,
            filename: filename, size: size, sha256: sha256)
    }

    private func authorizedMutation(purpose: MapMutationPurpose, filename: String,
                                    size: UInt64, sha256: String?,
                                    removalProof: ManagedRemovalProof? = nil,
                                    body: (UnsafePointer<TerentoMTPMutationAuthorization>,
                                           UnsafeMutablePointer<TerentoMTPMutationRecord>) -> Int32) throws -> Int32 {
        var ledger = try mutationOperation.begin(purpose: purpose,
            scope: mutationScope(filename: filename, size: size, sha256: sha256))
        try ledger.dispatch()
        var record = TerentoMTPMutationRecord()
        guard let profile = operationProfile else { throw InstallationTransportError.unsupportedDevice }
        let result = ledger.operationID.withCString { operationID in
            ledger.claimPath.withCString { claimPath in
                filename.withCString { filenamePointer in
                    (sha256 ?? "").withCString { hashPointer in
                        profile.physicalIdentifier.withCString { physicalIdentifier in
                            profile.targetDirectory.withCString { targetDirectory in
                                var authorization = TerentoMTPMutationAuthorization()
                                authorization.version = 1
                                authorization.operation_id = operationID
                                authorization.claim_path = claimPath
                                authorization.sequence = ledger.sequence
                                authorization.purpose = purpose.rawValue
                                authorization.mutation_kind = purpose.kind
                                authorization.expected_filename = filenamePointer
                                authorization.expected_size = size
                                authorization.expected_sha256 = hashPointer
                                authorization.expected_physical_identifier = physicalIdentifier
                                authorization.expected_physical_identifier_source = profile.physicalIdentifierSource
                                authorization.expected_storage_id = profile.expectedStorageID
                                authorization.expected_target_directory = targetDirectory
                                guard let removalProof else {
                                    return withUnsafePointer(to: &authorization) { body($0, &record) }
                                }
                                // The native delete validates the plan geometry
                                // and digest itself and reads only these regions.
                                return removalProof.offsets.withUnsafeBufferPointer { offsets in
                                    removalProof.sha256.withCString { sampleHash in
                                        authorization.removal_sample_offsets = offsets.baseAddress
                                        authorization.removal_sample_count = UInt32(offsets.count)
                                        authorization.removal_sample_length = removalProof.regionLength
                                        authorization.removal_sample_sha256 = sampleHash
                                        return withUnsafePointer(to: &authorization) { body($0, &record) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        try ledger.finish(.init(authorized: record.authorized != 0, attempted: record.attempted != 0,
            completed: record.completed != 0, nativeResult: record.native_result,
            resultingObjectID: record.resulting_object_id, sessionID: record.session_id,
            sequence: record.sequence, purpose: record.purpose, kind: record.mutation_kind), returnedResult: result)
        return result
    }

    private static func mapError(
        result: Int32,
        message: String,
        createdItemID: UInt32? = nil
    ) -> InstallationTransportError {
        switch result {
        case Int32(TERENTO_MTP_MAP_TARGET_EXISTS):
            return .targetAlreadyExists
        case Int32(TERENTO_MTP_MAP_REMOTE_FILE_MISSING):
            return .remoteFileMissing
        case Int32(TERENTO_MTP_MAP_OBJECT_ID_MISMATCH):
            return .objectIdentityMismatch
        case Int32(TERENTO_MTP_MAP_UNSUPPORTED_DEVICE):
            return .unsupportedDevice
        case Int32(TERENTO_MTP_MAP_IDENTITY_MISMATCH):
            return .liveIdentityMismatch
        default:
            let readable = message.isEmpty ? "The native MTP map operation failed." : message
            return .operationFailed(readable, createdItemID: createdItemID)
        }
    }

    /// A generic write failure keeps the native write result for diagnostics
    /// (`terento_map_write`), e.g. -4 when no single watch session opened, -7
    /// when libmtp attempted the send and it failed (with its step and PTP
    /// response) and -25 when the final authorization gate refused it.
    /// Specific results keep their cases.
    static func writeError(
        result: Int32,
        message: String,
        createdItemID: UInt32?,
        writeFailure: TerentoMTPWriteFailure? = nil
    ) -> InstallationTransportError {
        let mapped = mapError(result: result, message: message, createdItemID: createdItemID)
        guard case .operationFailed(let readable, let createdID) = mapped else { return mapped }
        let step = result == -7 ? writeFailure.map(Self.writeFailureStep) : nil
        let ptpResponse: UInt16? = {
            guard let writeFailure, step == .objectInfo || step == .objectData,
                  (1...0xFFFF).contains(writeFailure.ptp_response) else { return nil }
            return UInt16(writeFailure.ptp_response)
        }()
        return .contextual(
            failure: .operationFailed,
            message: readable,
            createdItemID: createdID,
            context: InstallationFailureContext(
                boundary: .write, classificationSource: .native, devicePresence: .unknown,
                operation: .write, executionMode: .inProcess, resultKind: .nativeError,
                nativeCodeNamespace: .terentoMapWrite, nativeResultCode: result,
                writeFailureStep: step, ptpResponseCode: ptpResponse
            )
        )
    }

    static func writeFailureStep(_ failure: TerentoMTPWriteFailure) -> InstallationFailureContext.WriteFailureStep {
        switch failure.step {
        case Int32(TERENTO_WRITE_STEP_SOURCE_OPEN): return .sourceOpen
        case Int32(TERENTO_WRITE_STEP_OBJECT_INFO): return .objectInfo
        case Int32(TERENTO_WRITE_STEP_OBJECT_DATA): return .objectData
        case Int32(TERENTO_WRITE_STEP_CANCELLED): return .cancelled
        case Int32(TERENTO_WRITE_STEP_OBJECT_METADATA): return .objectMetadata
        default: return .unknown
        }
    }

    /// A generic sampled read-back failure keeps the native result for
    /// diagnostics (`terento_map_verify`), e.g. -8 when the fresh watch session
    /// did not open, -9 when a sample could not be read and -11 when sampled
    /// bytes differ from the validated source. Specific results keep their cases.
    static func verifyError(
        result: Int32,
        message: String
    ) -> InstallationTransportError {
        let mapped = mapError(result: result, message: message)
        guard case .operationFailed(let readable, let createdID) = mapped else { return mapped }
        return .contextual(
            failure: .operationFailed,
            message: readable,
            createdItemID: createdID,
            context: InstallationFailureContext(
                boundary: .readback, classificationSource: .native, devicePresence: .unknown,
                operation: .readback, executionMode: MTPFinishingWorker.isWorker ? .worker : .inProcess,
                resultKind: .nativeError, nativeCodeNamespace: .terentoMapVerify, nativeResultCode: result
            )
        )
    }

    private func errorMessage(from buffer: [CChar]) -> String {
        buffer.withUnsafeBufferPointer { buffer in
            let bytes = buffer.prefix { $0 != 0 }.map { UInt8(bitPattern: $0) }
            return String(decoding: bytes, as: UTF8.self)
        }
    }
}

extension MapInstallationCoordinator {
    static func live(
        operationProfile: DeviceMapOperationProfile? = nil,
        manifestStore: any TerentoManifestStore = LocalTerentoManifestStore(),
        recoveryStore: any TerentoFailedInstallRecoveryStore = LocalTerentoFailedInstallRecoveryStore(),
        operationGate: MTPOperationGate = .shared,
        lifecycleLease: MTPOperationLease? = nil,
        expectedInventoryCount: Int? = nil
    ) -> MapInstallationCoordinator {
        MapInstallationCoordinator(
            transport: MTPMapInstallationTransport(
                operationProfile: operationProfile,
                operationGate: operationGate,
                lifecycleLease: lifecycleLease
            ),
            deviceReader: BoundedInstallationDeviceReader(
                operationProfile: operationProfile,
                operationGate: operationGate,
                lifecycleLease: lifecycleLease,
                expectedObjectCount: expectedInventoryCount
            ),
            manifestStore: manifestStore,
            recoveryStore: recoveryStore,
            diagnostic: { event, details in FinishingTrace.event(event, details) }
        )
    }
}

/// IPC is local to a fresh private (0700) temporary directory that is removed
/// when the operation ends. It never contains manifests or map bytes. Only the
/// detection snapshot carries the Garmin device descriptor and serial the
/// in-process read already returned, and scan prefixes carry the same 4 KiB
/// map headers; both exist so a stalled read can be ended without wedging the
/// operation gate. Physical binding remains private local IPC. No worker can
/// upload or delete maps.
enum MTPFinishingWorker {
    enum Operation: String, Codable {
        case samples, inventory, snapshot
        /// Full read-only detection snapshot, including identity fields.
        case deviceSnapshot
        /// Read-only map-scan inventory (initial-inventory boundary).
        case scanInventory
        /// Read-only map header prefixes for the map scan.
        case prefixes
    }

    /// A full file-tree walk costs roughly one MTP round-trip per object. The
    /// bound scales with the object count last observed for this watch:
    /// 60 s plus 30 ms per object, at most 600 s. Without an observation (the
    /// first scan after connect) the maximum is used, which covers the native
    /// 16,384-object inventory limit. libmtp's own per-operation timeout is
    /// unchanged.
    static let inventoryBaseTimeout: TimeInterval = 60
    static let inventoryPerObjectTimeout: TimeInterval = 0.030
    static let inventoryMaximumTimeout: TimeInterval = 600
    static let deviceSnapshotTimeout: TimeInterval = 90

    static func inventoryTimeout(expectedObjectCount: Int?) -> TimeInterval {
        guard let expectedObjectCount else { return inventoryMaximumTimeout }
        let count = max(0, expectedObjectCount)
        let scaled = inventoryBaseTimeout + Double(count) * inventoryPerObjectTimeout
        return min(inventoryMaximumTimeout, max(inventoryBaseTimeout, scaled))
    }

    /// Prefix sessions resolve handles with the same full walk before reading
    /// a 4 KiB header per map.
    static func prefixTimeout(expectedObjectCount: Int?, fileCount: Int) -> TimeInterval {
        min(inventoryMaximumTimeout,
            inventoryTimeout(expectedObjectCount: expectedObjectCount) + 5 * Double(max(1, fileCount)))
    }

    static func failure(
        for operation: Operation, kind: InstallationFailureContext.ResultKind,
        native: InstallationFailureContext? = nil
    ) -> InstallationTransportError {
        let boundary: InstallationFailureContext.Boundary
        let contextOperation: InstallationFailureContext.Operation
        switch operation {
        case .samples: boundary = .readback; contextOperation = .readback
        case .inventory: boundary = .prewriteInventory; contextOperation = .inventory
        case .snapshot: boundary = .postwriteSnapshot; contextOperation = .snapshot
        case .deviceSnapshot: boundary = .initialSnapshot; contextOperation = .snapshot
        case .scanInventory: boundary = .initialInventory; contextOperation = .inventory
        case .prefixes: boundary = .initialInventory; contextOperation = .filePrefix
        }
        let context = InstallationFailureContext(boundary: boundary,
            classificationSource: native?.classificationSource ?? .derived,
            devicePresence: native?.devicePresence ?? .unknown, operation: contextOperation,
            executionMode: .worker, resultKind: kind, nativeCategory: native?.nativeCategory,
            nativeCodeNamespace: native?.nativeCodeNamespace, nativeResultCode: native?.nativeResultCode)
        return .contextual(failure: context.devicePresence == .absent ? .deviceDisconnected : .operationFailed,
            message: "The device operation could not be completed.", createdItemID: nil, context: context)
    }

    /// Remove's confirm step uses the same bound as the inventory read before
    /// the delete: 60 s plus 30 ms per object last seen, at most 600 s.
    static func removalConfirmTimeLimit(expectedObjectCount: Int?) -> TimeInterval {
        timeout(for: Request(operation: .inventory, expectedObjectCount: expectedObjectCount), sampleTimeout: 0)
    }

    static func timeout(for request: Request, sampleTimeout: TimeInterval) -> TimeInterval {
        let bound = operationTimeout(for: request, sampleTimeout: sampleTimeout)
        // A caller's own deadline can only shorten the bound, never extend it.
        guard let timeLimit = request.timeLimit, timeLimit.isFinite else { return bound }
        return min(bound, max(0, timeLimit))
    }

    private static func operationTimeout(for request: Request, sampleTimeout: TimeInterval) -> TimeInterval {
        switch request.operation {
        case .samples:
            return min(600, sampleTimeout)
        case .inventory:
            // Keep the worker bound finite; do not turn this into an unbounded
            // wait or alter any device-specific USB flags. Without a baseline
            // count the historical 60 s bound applies.
            return request.expectedObjectCount.map { inventoryTimeout(expectedObjectCount: $0) }
                ?? inventoryBaseTimeout
        case .scanInventory:
            return inventoryTimeout(expectedObjectCount: request.expectedObjectCount)
        case .prefixes:
            return prefixTimeout(expectedObjectCount: request.expectedObjectCount,
                                 fileCount: request.files?.count ?? 1)
        case .deviceSnapshot:
            return deviceSnapshotTimeout
        case .snapshot:
            return 45
        }
    }

    struct Request: Codable {
        var operation: Operation
        var profile: DeviceMapOperationProfile? = nil
        var sourceURL: URL? = nil
        var filename: String? = nil
        var itemID: UInt32? = nil
        var size: UInt64? = nil
        var offsets: [UInt64]? = nil
        var length: UInt32? = nil
        /// Objects seen by the previous inventory of this watch; scales the bound.
        var expectedObjectCount: Int? = nil
        /// Stable descriptors for `.prefixes`; handles are re-resolved natively.
        var files: [DeviceFile]? = nil
        /// `.inventory` only: read the map scope (storage roots + GARMIN subtree).
        var mapScope: Bool? = nil
        /// Time left in the caller's own step (Remove's confirm step). It only
        /// shortens the operation's bound.
        var timeLimit: TimeInterval? = nil
    }
    struct PrefixResult: Codable, Equatable {
        var index: Int
        var bytes: Data
    }
    struct Response: Codable {
        var object: MTPReadBackMapObject? = nil
        var files: [DeviceFile]? = nil
        var snapshot: DeviceSnapshot? = nil
        var prefixes: [PrefixResult]? = nil
        var error: InstallationTransportError? = nil
        /// Scope actually returned for a map-scope `.inventory` request.
        var inventoryScope: DeviceInventoryScope? = nil
        var inventoryFallback: DeviceInventoryFallback? = nil
    }
    /// Bounded request size; prefix requests carry one descriptor per map.
    static let maximumRequestBytes = 256 * 1024

    static func decodeResponse(_ data: Data, operation: Operation) throws -> Response {
        let response: Response
        do { response = try JSONDecoder().decode(Response.self, from: data) }
        catch { throw failure(for: operation, kind: .decodeError) }
        if response.error == nil {
            let valid: Bool
            switch operation {
            case .inventory, .scanInventory: valid = response.files != nil
            case .snapshot, .deviceSnapshot: valid = response.snapshot != nil
            case .prefixes: valid = response.prefixes != nil
            case .samples: valid = response.object != nil
            }
            guard valid else { throw failure(for: operation, kind: .invalidResponse) }
        }
        return response
    }
    static var isWorker: Bool { CommandLine.arguments.dropFirst().first == "--terento-finishing-worker" }

    #if TERENTO_APP_STORE
    /// Under App Sandbox a child cannot be the app's own executable: it must be
    /// a separate executable signed with only app-sandbox + inherit. The App
    /// Store build embeds a copy of this binary under that name in
    /// Contents/MacOS (Packaging/AppStore/embed-sandbox-helper.sh).
    static let sandboxHelperName = "TerentoFinishingWorker"
    #endif

    static func perform(_ request: Request, progress: (@Sendable (TransferProgress) -> Void)? = nil, sampleTimeout: TimeInterval = 600) throws -> Response {
        #if TERENTO_APP_STORE
        let workerExecutable = Bundle.main.url(forAuxiliaryExecutable: sandboxHelperName)
        #else
        let workerExecutable = Bundle.main.executableURL
        #endif
        guard let executable = workerExecutable else {
            throw failure(for: request.operation, kind: .processLaunchError)
        }
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        do {
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                   attributes: [.posixPermissions: 0o700])
        } catch { throw failure(for: request.operation, kind: .requestIOError) }
        defer { try? FileManager.default.removeItem(at: directory) }
        let operationStarted = ProcessInfo.processInfo.systemUptime
        let output = directory.appendingPathComponent("result.json")
        FinishingTrace.event("operation_begin", "operation=\(request.operation.rawValue) trace=\(directory.lastPathComponent)")
        let progressURL = directory.appendingPathComponent("progress.json")
        var lastProgress: [UInt64] = []
        var verifiedBytes: UInt64?
        var progressTotal: UInt64?
        let traceURL = directory.appendingPathComponent("finishing.trace")
        do {
            defer { FinishingTrace.captureWorker(traceURL) }
            try BoundedNativeProcess.run(executable: executable,
                arguments: ["--terento-finishing-worker", output.path],
                input: JSONEncoder().encode(request),
                timeout: Self.timeout(for: request, sampleTimeout: sampleTimeout),
                inactivityTimeout: request.operation == .samples ? 120 : nil,
                verifiedProgress: { verifiedBytes },
                diagnosticFile: traceURL,
                onPoll: {
                    guard request.operation == .samples,
                          let data = try? Data(contentsOf: progressURL),
                          let values = try? JSONDecoder().decode([UInt64].self, from: data),
                          values.count == 2, values[1] > 0, values[0] <= values[1],
                          let length = request.length, let offsets = request.offsets,
                          values[1] <= UInt64(length) * UInt64(offsets.count),
                          progressTotal == nil || progressTotal == values[1],
                          values[0] > (verifiedBytes ?? 0),
                          values != lastProgress else { return }
                    progressTotal = values[1]
                    verifiedBytes = values[0]
                    lastProgress = values
                    progress?(TransferProgress(bytesTransferred: values[0], totalBytes: values[1]))
                })
        } catch {
            FinishingTrace.event("operation_worker_failed", "operation=\(request.operation.rawValue) elapsed=\(ProcessInfo.processInfo.systemUptime - operationStarted) trace=\(directory.lastPathComponent)")
            let kind: InstallationFailureContext.ResultKind
            switch error as? NativeProcessFailure {
            case .timeout: kind = .timeout
            case .cancelled: kind = .cancelled
            case .launchFailed: kind = .processLaunchError
            case .requestIOFailed: kind = .requestIOError
            case .processExit: kind = .processExit
            default: kind = .appError
            }
            throw failure(for: request.operation, kind: kind)
        }
        let data: Data
        do { data = try Data(contentsOf: output) }
        catch { throw failure(for: request.operation, kind: .responseIOError) }
        let response = try decodeResponse(data, operation: request.operation)
        if let error = response.error {
            FinishingTrace.event("operation_failed", "operation=\(request.operation.rawValue) elapsed=\(ProcessInfo.processInfo.systemUptime - operationStarted) error=\(MTPMapInstallationTransport.traceError(error)) trace=\(directory.lastPathComponent)")
            throw error
        }
        FinishingTrace.event("operation_complete", "operation=\(request.operation.rawValue) elapsed=\(ProcessInfo.processInfo.systemUptime - operationStarted) trace=\(directory.lastPathComponent)")
        return response
    }

    static func runIfRequested() -> Bool {
        #if TERENTO_APP_STORE
        // The embedded helper copy only ever runs as the worker, never as a second app.
        if !isWorker, URL(fileURLWithPath: CommandLine.arguments[0]).lastPathComponent == sandboxHelperName { return true }
        #endif
        guard isWorker else { return false }
        guard CommandLine.arguments.count == 3 else { return true }
        #if TERENTO_APP_STORE
        exitWhenParentExits()
        #endif
        let output = URL(fileURLWithPath: CommandLine.arguments[2])
        var response = Response()
        var operation: Operation?
        do {
            let input = try FileHandle.standardInput.read(upToCount: maximumRequestBytes + 1) ?? Data()
            guard input.count <= maximumRequestBytes else { throw NativeProcessFailure.failed }
            let request = try JSONDecoder().decode(Request.self, from: input)
            operation = request.operation
            FinishingTrace.event("worker_operation_begin", "operation=\(request.operation.rawValue) trace=\(output.deletingLastPathComponent().lastPathComponent)")
            let transport = MTPMapInstallationTransport(operationProfile: request.profile)
            switch request.operation {
            case .samples:
                guard let source = request.sourceURL, let filename = request.filename,
                      let itemID = request.itemID, let size = request.size,
                      let offsets = request.offsets, let length = request.length else {
                    throw NativeProcessFailure.failed
                }
                response.object = try transport.readBack(sourceURL: source, targetFilename: filename,
                    expectedItemID: itemID, targetPath: "/GARMIN/\(filename)", expectedSizeBytes: size,
                    sampleOffsets: offsets, sampleLength: length,
                    progress: SampleProgressWriter(url: output.deletingLastPathComponent()
                        .appendingPathComponent("progress.json")).report)
            case .inventory:
                if request.mapScope == true {
                    let read = try MTPTransport(operationProfile: request.profile).readMapScopeInventory()
                    response.files = read.files
                    response.inventoryScope = read.scope
                    response.inventoryFallback = read.fallback
                } else {
                    response.files = try MTPTransport(operationProfile: request.profile).readFileInventory()
                }
            case .snapshot:
                let snapshot = try MTPTransport().readSnapshot()
                response.snapshot = DeviceSnapshot(manufacturer: snapshot.manufacturer, model: snapshot.model,
                    deviceVersion: snapshot.deviceVersion, vendorID: snapshot.vendorID, productID: snapshot.productID,
                    storages: snapshot.storages)
            case .deviceSnapshot:
                // The same read the app performed in-process before; identity
                // fields are required to bind the connected watch.
                response.snapshot = try MTPTransport().readSnapshot()
            case .scanInventory:
                response.files = try MTPTransport().readFileInventory()
            case .prefixes:
                guard let files = request.files, let length = request.length, !files.isEmpty else {
                    throw NativeProcessFailure.failed
                }
                let prefixes = try MTPTransport().readFilePrefixes(for: files, maxLength: Int(length))
                response.prefixes = files.enumerated().compactMap { index, file in
                    prefixes[file.stableIdentity].map { PrefixResult(index: index, bytes: Data($0)) }
                }
            }
        } catch let error as InstallationTransportError {
            FinishingTrace.event("worker_operation_failed", "error=\(MTPMapInstallationTransport.traceError(error))")
            response.error = error
        } catch let error as MTPTransportError {
            if let operation {
                response.error = failure(for: operation, kind: .nativeError, native: error.failureContext)
            } else {
                response.error = .operationFailed("Native finishing operation failed.", createdItemID: nil)
            }
        } catch {
            response.error = .operationFailed("Native finishing operation failed.", createdItemID: nil)
        }
        try? JSONEncoder().encode(response).write(to: output, options: .atomic)
        return true
    }
}

#if TERENTO_APP_STORE
extension MTPFinishingWorker {
    /// The sandboxed helper must not outlive the app (App Store plan A5): after
    /// Quit, Quit anyway, a crash or a force quit it is re-parented, and it exits.
    /// The app never signals a helper by PID, so a reused PID is never hit.
    /// The app passes its own PID, so a helper whose app died before this check
    /// exits at once instead of watching its new parent.
    /// It only reads from the watch, so ending it cannot change a map.
    static func exitWhenParentExits() {
        guard let value = ProcessInfo.processInfo.environment["TERENTO_PARENT_PID"],
              let parent = pid_t(value), parent > 1, getppid() == parent else { _exit(1) }
        let watchdog = Thread {
            while getppid() == parent { usleep(200_000) }
            _exit(1)
        }
        watchdog.start()
    }
}
#endif

private struct BoundedInstallationDeviceReader: InstallationDeviceReader {
    let operationProfile: DeviceMapOperationProfile?
    let operationGate: MTPOperationGate
    let lifecycleLease: MTPOperationLease?
    /// Objects in the baseline inventory; the worker bound scales with it.
    let expectedObjectCount: Int?
    func readFileInventory() throws -> [DeviceFile] {
        try operationGate.withOperation(kind: .inventory, lifecycleLease: lifecycleLease) {
            guard let files = try MTPFinishingWorker.perform(.init(operation: .inventory, profile: operationProfile,
                                                                  expectedObjectCount: expectedObjectCount)).files else {
                throw MTPFinishingWorker.failure(for: .inventory, kind: .invalidResponse)
            }
            return files
        }
    }
    /// Same bounded worker and bound; the native session falls back to the full
    /// walk itself, so a scoped answer always states the scope it covers.
    func readMapScopeInventory() throws -> DeviceInventoryRead {
        try operationGate.withOperation(kind: .inventory, lifecycleLease: lifecycleLease) {
            let response = try MTPFinishingWorker.perform(.init(operation: .inventory, profile: operationProfile,
                                                                expectedObjectCount: expectedObjectCount, mapScope: true))
            guard let files = response.files else {
                throw MTPFinishingWorker.failure(for: .inventory, kind: .invalidResponse)
            }
            return DeviceInventoryRead(files: files, scope: response.inventoryScope ?? .full,
                                       fallback: response.inventoryFallback ?? .none)
        }
    }
    func readSnapshot() throws -> DeviceSnapshot {
        try operationGate.withOperation(kind: .inventory, lifecycleLease: lifecycleLease) {
            guard let snapshot = try MTPFinishingWorker.perform(.init(operation: .snapshot)).snapshot else {
                throw MTPFinishingWorker.failure(for: .snapshot, kind: .invalidResponse)
            }
            return snapshot
        }
    }
}

/// Owner decision 2026-11-22: a read-only connect or Manage maps read whose
/// watch stopped answering inside an open session (a USB transfer that timed
/// out, `TERENTO_MTP_READ_STALLED`) is repeated once in a new helper and USB
/// session, after a short wait, before the user is asked to unplug. Only these
/// reads: never a write, a delete, a map read-back or an install-path read.
/// Opening the repeat's session is the ordinary native open, which may reset
/// the USB link on models other than USB product `51b8` (ADR 0026 addendum).
///
/// A helper that reached its own bound is not repeated (2026-12-05): inside a
/// session a silent watch ends the read as `TERENTO_MTP_READ_STALLED` after
/// 20 s, so the bound is reached only while the session is being opened,
/// where libmtp's 60 s per request applies. A second helper would wait the
/// same bound again and be ended in the middle of a transfer once more.
enum StalledReadRepeat {
    static let delay: TimeInterval = 2

    static func isStall(_ error: Error) -> Bool {
        (error as? any InstallationFailureContextProviding)?.failureContext?.isReadStalled == true
    }

    /// `body` runs once, and once more only after a stall when `mayRepeat`
    /// allows it and the caller was not cancelled. When the repeat fails too,
    /// the first stall is reported: a watch that stopped answering often
    /// refuses the next session (busy), and the user must see that it stopped.
    static func run<T>(mayRepeat: () -> Bool = { true },
                       onRepeat: () -> Void = {},
                       sleep: (TimeInterval) -> Void = { Thread.sleep(forTimeInterval: $0) },
                       cancelled: () -> Bool = { Task<Never, Never>.isCancelled },
                       _ body: () throws -> T) throws -> T {
        do {
            return try body()
        } catch {
            guard isStall(error), !cancelled(), mayRepeat() else { throw error }
            onRepeat()
            sleep(delay)
            guard !cancelled() else { throw error }
            do {
                return try body()
            } catch let repeatError {
                if repeatError is CancellationError || cancelled() { throw repeatError }
                throw error
            }
        }
    }
}

/// Default detection transport: USB-only probes stay in-process (libusb device
/// list, no session); the libmtp detection snapshot runs in the bounded worker
/// so a stalled watch cannot hold the operation gate indefinitely.
struct BoundedDeviceTransport: DeviceSnapshotReader, DevicePresenceReader,
    GarminUSBPresenceReader, GarminUSBDeviceCounter, Sendable {
    typealias WorkerCall = @Sendable (MTPFinishingWorker.Request) throws -> MTPFinishingWorker.Response
    let operationGate: MTPOperationGate
    private let worker: WorkerCall
    private let onRepeat: @Sendable () -> Void
    private let sleep: @Sendable (TimeInterval) -> Void

    init(operationGate: MTPOperationGate = .shared,
         worker: @escaping WorkerCall = { try MTPFinishingWorker.perform($0) },
         onRepeat: @escaping @Sendable () -> Void = {},
         sleep: @escaping @Sendable (TimeInterval) -> Void = { Thread.sleep(forTimeInterval: $0) }) {
        self.operationGate = operationGate
        self.worker = worker
        self.onRepeat = onRepeat
        self.sleep = sleep
    }

    /// One repeat in a new helper after a stall (`StalledReadRepeat`). The
    /// wait happens outside the operation gate.
    func readSnapshot() throws -> DeviceSnapshot {
        try StalledReadRepeat.run(onRepeat: onRepeat, sleep: sleep) {
            try operationGate.withOperation(kind: .presence) {
                guard let snapshot = try worker(.init(operation: .deviceSnapshot)).snapshot else {
                    throw MTPFinishingWorker.failure(for: .deviceSnapshot, kind: .invalidResponse)
                }
                return snapshot
            }
        }
    }

    func readPresence() throws -> DevicePresence {
        try MTPTransport(operationGate: operationGate).readPresence()
    }

    func hasGarminUSBDevice() throws -> Bool {
        try MTPTransport(operationGate: operationGate).hasGarminUSBDevice()
    }

    func countGarminUSBDevices() throws -> Int {
        try MTPTransport(operationGate: operationGate).countGarminUSBDevices()
    }
}

/// Read-only map-scan reader. Snapshot, inventory and header reads use the
/// bounded worker under the scan's lifecycle lease; what is read is unchanged.
/// The first read whose watch stopped answering is repeated once in a new
/// helper (`StalledReadRepeat`); one repeat per scan. After a read stalls
/// again, later reads fail immediately so a stalled watch is reported once
/// instead of retried file by file.
final class BoundedMapScanReader: DeviceFileReader, @unchecked Sendable {
    private let operationGate: MTPOperationGate
    private let lifecycleLease: MTPOperationLease?
    private let worker: BoundedDeviceTransport.WorkerCall
    private let onRepeat: @Sendable () -> Void
    private let sleep: @Sendable (TimeInterval) -> Void
    private let lock = NSLock()
    private var expectedObjectCount: Int?
    private var deadlineError: Error?
    private var repeatUsed = false

    init(operationGate: MTPOperationGate, lifecycleLease: MTPOperationLease?, expectedObjectCount: Int?,
         worker: @escaping BoundedDeviceTransport.WorkerCall = { try MTPFinishingWorker.perform($0) },
         onRepeat: @escaping @Sendable () -> Void = {},
         sleep: @escaping @Sendable (TimeInterval) -> Void = { Thread.sleep(forTimeInterval: $0) }) {
        self.operationGate = operationGate
        self.lifecycleLease = lifecycleLease
        self.expectedObjectCount = expectedObjectCount
        self.worker = worker
        self.onRepeat = onRepeat
        self.sleep = sleep
    }

    /// Object count observed by this scan's inventory (or the expected count).
    var observedObjectCount: Int? { lock.withLock { expectedObjectCount } }

    /// The first deadline error observed by this scan, if any.
    var stoppedRespondingError: Error? { lock.withLock { deadlineError } }

    func readSnapshot() throws -> DeviceSnapshot {
        try perform(.init(operation: .deviceSnapshot)) { response in
            guard let snapshot = response.snapshot else {
                throw MTPFinishingWorker.failure(for: .deviceSnapshot, kind: .invalidResponse)
            }
            return snapshot
        }
    }

    func readFileInventory() throws -> [DeviceFile] {
        let expected = lock.withLock { expectedObjectCount }
        let files = try perform(.init(operation: .scanInventory, expectedObjectCount: expected)) { response in
            guard let files = response.files else {
                throw MTPFinishingWorker.failure(for: .scanInventory, kind: .invalidResponse)
            }
            return files
        }
        lock.withLock { expectedObjectCount = files.count }
        return files
    }

    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8] {
        try readFilePrefixes(for: [file], maxLength: maxLength)[file.stableIdentity] ?? []
    }

    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]] {
        guard Set(files.map(\.stableIdentity)).count == files.count else {
            throw MTPTransportError.readFailed("File prefix requests contain duplicate identities")
        }
        guard maxLength > 0, maxLength <= Int(UInt32.max) else {
            throw MTPTransportError.readFailed("File prefix length is invalid")
        }
        guard !files.isEmpty else { return [:] }
        let expected = lock.withLock { expectedObjectCount }
        return try perform(.init(operation: .prefixes, length: UInt32(maxLength),
                                 expectedObjectCount: expected, files: files)) { response in
            guard let results = response.prefixes else {
                throw MTPFinishingWorker.failure(for: .prefixes, kind: .invalidResponse)
            }
            var prefixes: [DeviceFileIdentity: [UInt8]] = [:]
            for result in results where files.indices.contains(result.index) && !result.bytes.isEmpty {
                guard result.bytes.count <= maxLength else {
                    throw MTPFinishingWorker.failure(for: .prefixes, kind: .invalidResponse)
                }
                prefixes[files[result.index].stableIdentity] = Array(result.bytes)
            }
            return prefixes
        }
    }

    private func perform<T>(_ request: MTPFinishingWorker.Request,
                            _ decode: (MTPFinishingWorker.Response) throws -> T) throws -> T {
        if let deadlineError = stoppedRespondingError { throw deadlineError }
        do {
            return try StalledReadRepeat.run(
                mayRepeat: { lock.withLock { () -> Bool in
                    defer { repeatUsed = true }
                    return !repeatUsed
                } },
                onRepeat: onRepeat, sleep: sleep
            ) {
                try operationGate.withOperation(kind: .inventory, lifecycleLease: lifecycleLease) {
                    try decode(worker(request))
                }
            }
        } catch {
            if DeviceDetectionErrorClassifier.classify(error) == .stoppedResponding {
                lock.withLock { if deadlineError == nil { deadlineError = error } }
            }
            throw error
        }
    }
}

/// Install-path map reads run in the app process. When the header read of all
/// map files fails, `MapInventoryEngine` repeats it file by file, and every
/// repeat opens a new session that lists the whole watch. Once a read showed
/// that the watch is not answering, this reader fails the remaining reads at
/// once with that first error, like `BoundedMapScanReader` does after a
/// stall: a USB transfer that timed out (`TERENTO_MTP_READ_STALLED`), or a
/// session that could not be opened after `slowOpenLimit` or longer (a busy
/// watch refuses at once; libmtp waits up to 60 s per request on a silent
/// one). What is read, and how, is unchanged; any other failure (one
/// unreadable header, a session refused at once) still gets the file-by-file
/// read.
final class UnresponsiveWatchReadGuard: DeviceFileReader, @unchecked Sendable {
    static let slowOpenLimit: Duration = .seconds(10)

    private let reader: any DeviceFileReader
    private let slowOpenLimit: Duration
    private let now: @Sendable () -> ContinuousClock.Instant
    private let lock = NSLock()
    private var firstError: Error?

    init(reader: any DeviceFileReader,
         slowOpenLimit: Duration = UnresponsiveWatchReadGuard.slowOpenLimit,
         now: @escaping @Sendable () -> ContinuousClock.Instant = { ContinuousClock.now }) {
        self.reader = reader
        self.slowOpenLimit = slowOpenLimit
        self.now = now
    }

    /// The read that showed the watch is not answering, if any.
    var unresponsiveError: Error? { lock.withLock { firstError } }

    static func showsUnresponsiveWatch(_ error: Error, elapsed: Duration, slowOpenLimit: Duration) -> Bool {
        guard let context = (error as? any InstallationFailureContextProviding)?.failureContext else {
            return false
        }
        if context.isReadStalled { return true }
        return context.nativeCategory == .sessionOpen && elapsed >= slowOpenLimit
    }

    func readFileInventory() throws -> [DeviceFile] {
        try guarded { try reader.readFileInventory() }
    }

    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8] {
        try guarded { try reader.readFilePrefix(for: file, maxLength: maxLength) }
    }

    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]] {
        try guarded { try reader.readFilePrefixes(for: files, maxLength: maxLength) }
    }

    private func guarded<T>(_ read: () throws -> T) throws -> T {
        if let error = unresponsiveError { throw error }
        let startedAt = now()
        do {
            return try read()
        } catch {
            if Self.showsUnresponsiveWatch(error, elapsed: startedAt.duration(to: now()),
                                           slowOpenLimit: slowOpenLimit) {
                lock.withLock { if firstError == nil { firstError = error } }
            }
            throw error
        }
    }
}

/// Local progress only; throttled independently of USB reads and never fatal.
private final class SampleProgressWriter: @unchecked Sendable {
    let url: URL
    private let lock = NSLock()
    private var lastWrite: TimeInterval = -.infinity
    init(url: URL) { self.url = url }
    func report(_ progress: TransferProgress) {
        lock.lock()
        defer { lock.unlock() }
        let now = ProcessInfo.processInfo.systemUptime
        guard now - lastWrite >= 0.25 || progress.bytesTransferred == progress.totalBytes else { return }
        lastWrite = now
        if let data = try? JSONEncoder().encode([progress.bytesTransferred, progress.totalBytes]) {
            try? data.write(to: url, options: .atomic)
        }
    }
}
