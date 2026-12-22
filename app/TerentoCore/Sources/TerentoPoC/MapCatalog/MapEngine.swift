import Foundation

struct MapInventoryResult: Sendable, Equatable {
    let scan: MapScanResult
    /// Complete pre-install inventory. `scan.files` intentionally contains
    /// only files inspected as map candidates; installation protection needs
    /// the complete device inventory.
    let deviceFiles: [DeviceFile]
    let comparisons: [MapComparison]

    var comparisonEvidence: EvidenceResult {
        guard !comparisons.isEmpty else {
            return .pending
        }

        return comparisons.allSatisfy { $0.status != .unknown } ? .pass : .fail
    }

    func unifiedMapInventory(selectedCatalogPackageID: String? = nil) -> UnifiedMapInventory {
        MapInventoryListBuilder().build(
            scan: scan,
            comparisons: comparisons,
            selectedCatalogPackageID: selectedCatalogPackageID
        )
    }
}

/// Acquisition state and download progress reach the engine as separate main
/// actor jobs, so they can arrive after Cancel or another stop has already
/// reset the engine. Each relay belongs to one acquisition run and drops what
/// arrives once that run was stopped: the cancelled download's own `.failed`
/// must not turn a cancelled install into "Installation stopped".
private final class MapEngineAcquisitionRelay: @unchecked Sendable {
    weak var engine: MapEngine?
    let generation: Int

    init(engine: MapEngine, generation: Int) {
        self.engine = engine
        self.generation = generation
    }

    func send(_ state: MapAcquisitionState) {
        let engine = self.engine
        let generation = self.generation
        Task { @MainActor in
            guard let engine, engine.acquisitionRunGeneration == generation else { return }
            engine.receiveAcquisitionState(state)
        }
    }
}

private final class MapEngineProgressRelay: @unchecked Sendable {
    private let relay: MainActorProgressRelay<TransferProgress>

    init(engine: MapEngine) {
        relay = MainActorProgressRelay { [weak engine] in engine?.receiveInstallationProgress($0) }
    }

    func send(_ progress: TransferProgress) {
        relay.send(progress, fraction: progress.fractionCompleted,
                   isFinal: progress.totalBytes > 0 && progress.bytesTransferred >= progress.totalBytes)
    }
}

private final class MapEnginePhaseRelay: @unchecked Sendable {
    weak var engine: MapEngine?

    init(engine: MapEngine) {
        self.engine = engine
    }

    func send(_ phase: InstallationProcessPhase) {
        let engine = self.engine
        Task { @MainActor in
            engine?.receiveInstallationPhase(phase)
        }
    }
}

private final class MapEnginePhaseProgressRelay: @unchecked Sendable {
    private let relay: MainActorProgressRelay<(InstallationProcessPhase, Double)>

    init(engine: MapEngine) {
        relay = MainActorProgressRelay { [weak engine] in
            engine?.receiveInstallationPhaseProgress($0.0, progress: $0.1)
        }
    }

    func send(_ phase: InstallationProcessPhase, _ progress: Double) {
        relay.send((phase, progress), fraction: progress, key: phase.rawValue, isFinal: progress >= 1)
    }
}

private final class MapEngineDownloadProgressRelay: @unchecked Sendable {
    private let relay: MainActorProgressRelay<MapDownloadProgress>

    init(engine: MapEngine, generation: Int) {
        relay = MainActorProgressRelay { [weak engine] in
            guard let engine, engine.acquisitionRunGeneration == generation else { return }
            engine.receiveDownloadProgress($0)
        }
    }

    func send(_ progress: MapDownloadProgress) {
        relay.send(progress, fraction: progress.fractionCompleted,
                   isFinal: progress.totalBytes > 0 && progress.bytesDownloaded >= progress.totalBytes)
    }
}

/// Component results observed inside one installation batch, kept outside
/// the detached closure so a thrown boundary read cannot discard results of
/// maps that were already written in the same batch.
private final class InstallationComponentLog: @unchecked Sendable {
    private let lock = NSLock()
    private var components: [Int: [(kind: MapArtifactKind, result: MapInstallationResult)]] = [:]

    func record(index: Int, kind: MapArtifactKind, result: MapInstallationResult) {
        lock.withLock { components[index, default: []].append((kind, result)) }
    }

    func snapshot() -> [Int: [(kind: MapArtifactKind, result: MapInstallationResult)]] {
        lock.withLock { components }
    }

    var wroteAnyComponent: Bool {
        MapEngine.wroteAnyComponent(snapshot().values.joined().map { $0.result })
    }
}

private final class InstallationMapIndexState: @unchecked Sendable {
    private let lock = NSLock()
    private var storedValue = 0

    var value: Int {
        lock.withLock { storedValue }
    }

    func set(_ value: Int) {
        lock.withLock { storedValue = value }
    }
}

struct MapInventoryEngine<Reader: DeviceFileReader>: Sendable {
    let reader: Reader
    let catalog: MapCatalog
    let ownershipRecords: [MapOwnershipRecord]
    let additionalPackages: [MapPackage]

    init(
        reader: Reader,
        catalog: MapCatalog,
        ownershipRecords: [MapOwnershipRecord] = [],
        additionalPackages: [MapPackage] = []
    ) {
        self.reader = reader
        self.catalog = catalog
        self.ownershipRecords = ownershipRecords
        self.additionalPackages = additionalPackages
    }

    func scan() throws -> MapInventoryResult {
        let files = try reader.readFileInventory()
        let scan = GarminMapScanner().scan(
            files: files,
            reader: reader,
            ownershipRecords: ownershipRecords,
            recognizedProviderIDs: Set(
                catalog.providers.map { MapIdentity.normalizeProvider($0.id) }
            )
        )
        let packages = catalog.packages + additionalPackages.filter { additional in
            !catalog.packages.contains(where: { $0.id == additional.id })
        }
        let comparisons = packages.compactMap { package -> MapComparison? in
            if package.sourceKind == .custom {
                return MapComparison(
                    providerName: "Custom map",
                    regionName: "Custom map",
                    catalogMap: package,
                    installedMap: nil,
                    status: .notInstalled
                )
            }

            guard let provider = catalog.provider(for: package.providerId),
                  let region = catalog.region(
                      for: package.regionId,
                      providerId: package.providerId
                  ) else {
                return nil
            }

            return MapComparisonEngine().compare(
                installedMaps: scan.installedMaps,
                provider: provider,
                region: region,
                catalogMap: package
            )
        }

        return MapInventoryResult(
            scan: scan,
            deviceFiles: files,
            comparisons: comparisons
        )
    }
}

enum MapEngineState: Equatable {
    case idle
    case loadingCatalog
    case scanning
    case acquiringArtifact
    case preparingInstallation
    case installing
    case scanned
    case failed
}

struct FreshInstallationAuthorization: Equatable, Sendable {
    let id = UUID()
    let identity: DeviceIdentity
    let state: InstallationAuthorizationState
}

private struct MapInventoryScanOutput: Sendable {
    let inventory: MapInventoryResult
    let ownershipManifestDeviceKeys: Set<String>
    let preferredOwnershipManifestDeviceKey: String?
    /// Storage read by this scan's snapshot of the same watch.
    var liveStorage: DeviceStorageObservation?
}

/// Storage observed by a map scan, tied to the watch it was read from.
struct DeviceStorageObservation: Equatable, Sendable {
    let id = UUID()
    let vendorID: UInt16
    let productID: UInt16
    let serialNumber: String?
    let storages: [StorageInfo]

    var freeSpace: UInt64 {
        storages.reduce(UInt64(0)) { total, storage in
            let sum = total.addingReportingOverflow(storage.freeSpace)
            return sum.overflow ? UInt64.max : sum.partialValue
        }
    }

    static func == (lhs: Self, rhs: Self) -> Bool { lhs.id == rhs.id }
}

private struct InstallationRunBatch: Sendable {
    let componentResults: [MapInstallationResult]
    let packageOutcomes: [MapPackageInstallationOutcome]
}

@MainActor
final class MapEngine: ObservableObject {
    /// Garmin may briefly keep its MTP object database busy after accepting
    /// and indexing a map. Opening the next MTP session immediately can block
    /// indefinitely on affected firmware, even though the completed map was
    /// already verified and recorded locally. Keep this provider-neutral:
    /// every successful item in a multi-map batch receives the same bounded
    /// settle window before the next device inventory is opened.
    @Published private(set) var state: MapEngineState = .idle
    @Published private(set) var result: MapInventoryResult?
    @Published private(set) var selectedPreflight: InstallationPreflightResult?
    @Published private(set) var validatedArtifacts: [String: ValidatedMapArtifact] = [:]
    @Published private(set) var validatedArtifactSets: [String: [String: ValidatedMapArtifact]] = [:]
    @Published private(set) var acquisitionState: MapAcquisitionState = .idle
    @Published private(set) var acquisitionProgress: MapDownloadProgress?
    @Published private(set) var acquisitionErrorMessage: String?
    @Published private(set) var customMapImportState: CustomMapImportState = .idle
    @Published private(set) var customMapImportCandidate: CustomMapImportCandidate?
    @Published private(set) var customMapImportErrorMessage: String?
    @Published private(set) var customMapImportWarning: CustomMapImportWarning?
    @Published private(set) var customMapImportRisk: CustomMapImportRisk?
    @Published private(set) var installationResult: MapInstallationResult?
    @Published private(set) var installationBatchResults: [MapInstallationResult] = []
    @Published private(set) var packageInstallationOutcomes: [MapPackageInstallationOutcome] = []
    @Published private(set) var installationProgress: TransferProgress?
    @Published private(set) var finishingTransferProgress: TransferProgress?
    @Published private(set) var installationPhase: InstallationProcessPhase = .idle
    @Published private(set) var installationPhaseProgress: Double?
    @Published private(set) var installationPhaseProgressIsMeasured = false
    @Published private(set) var installationErrorMessage: String?
    @Published private(set) var evidenceFailureStage: EvidenceFailureStage?
    @Published private(set) var evidenceFailure: InstallationFailure?
    @Published private(set) var evidenceNativeFailureCode: EvidenceNativeFailureCode?
    @Published private(set) var evidenceFailureContext: InstallationFailureContext?
    @Published private(set) var evidenceOriginalFailureContext: InstallationFailureContext?
    @Published private(set) var evidencePrimaryFailureMapIndex: Int?
    /// The typed acquisition error behind the last stopped installation, used
    /// only to choose the matching troubleshooting guide section.
    @Published private(set) var installationFailureAcquisitionError: MapAcquisitionError?
    @Published private(set) var catalogSource: MapCatalogSource?
    @Published private(set) var catalogUpdatedAt: Date?
    /// Remote packages this app version could not accept and omitted.
    @Published private(set) var catalogDroppedPackageCount = 0
    /// Why the built-in catalog copy is in use; `nil` with any other source.
    private(set) var catalogFallbackReason: MapCatalogFallbackReason?
    @Published private(set) var errorMessage: String?
    @Published private(set) var userErrorMessage: String?
    @Published private(set) var mapStatisticsEvents: [MapStatisticsEvent] = []
    /// Latest authorization decision fetched at download time. The device
    /// engine applies it so one source of truth drives every page.
    @Published private(set) var freshInstallationAuthorization: FreshInstallationAuthorization?
    /// Free space read after each scan (including post-operation refreshes);
    /// the device engine and the storage planner use it instead of the value
    /// captured at connect.
    @Published private(set) var latestDeviceStorage: DeviceStorageObservation?

    private let statisticsController: MapStatisticsEventController?
    private let evidenceController: InstallationEvidenceController?
    private let funnel: AppFunnelTelemetryController?
    private var operationDiagnostics: InstallationOperationDiagnostics?
    private var activeAcquisition: MapStatisticsEvent?
    private let reader: MTPTransport
    private let operationGate: MTPOperationGate
    private let catalogLoader: MapCatalogLoader
    private let installationAuthorizationClient: InstallationAuthorizationClient
    private var activeTask: Task<Void, Never>?
    private var loadedCatalog: MapCatalog?
    private var currentIdentity: DeviceIdentity?
    private var currentAvailableStorage: UInt64?
    /// Object count of the last inventory of the connected watch; scales worker bounds.
    private(set) var lastObservedInventoryCount: Int?
    private var ownershipManifestDeviceKeys: Set<String> = []
    private var preferredOwnershipManifestDeviceKey: String?
    private var installationSpeedEstimator = TransferSpeedEstimator()
    /// Time left for the measured download, write and read-back steps. They
    /// change together with the published progress they are derived from.
    private(set) var downloadTimeRemaining: RemainingTimeEstimate?
    private(set) var installTimeRemaining: RemainingTimeEstimate?
    private(set) var finishingTimeRemaining: RemainingTimeEstimate?
    private var downloadTimeEstimator = RemainingTimeEstimator()
    private let downloadSpeedHistory = DownloadSpeedHistory()
    /// Median of recently measured download speeds on this Mac, for the
    /// first-map download estimate. Local only.
    private(set) lazy var recentDownloadBytesPerSecond: Double? = downloadSpeedHistory.recentBytesPerSecond()

    /// No map on the connected watch is managed by Terento yet.
    var isFirstMapSelection: Bool {
        guard let scan = result?.scan else { return false }
        return FirstMapGuidance.isFirstMapSelection(installedMaps: scan.installedMaps + scan.otherMaps)
    }
    private var installTimeEstimator = RemainingTimeEstimator()
    private var finishingTimeEstimator = RemainingTimeEstimator()
    private var installationAuthorizationGranted = false
    private var deviceInstallationAuthorization: InstallationAuthorizationState = .blocked(.catalogUnavailable)
    private var customMapImportAcknowledged = false
    private var selectedInstallationPlan: InstallationPlan?
    private var mapStatisticsOperationID = UUID()
    // Failure reports keep the operation device even after a disconnect clears inventory.
    private var diagnosticInstallationIdentity: DeviceIdentity?

    var validatedArtifact: ValidatedMapArtifact? {
        guard let firstPackageID = selectedInstallationPlan?.installItems.first?.package.id else {
            return nil
        }
        return validatedArtifacts[firstPackageID]
    }

    var customMapImportReadyForInstallation: Bool {
        customMapImportCandidate == nil || customMapImportAcknowledged
    }

    init(
        reader: MTPTransport = MTPTransport(),
        catalogLoader: MapCatalogLoader = MapCatalogLoader(),
        operationGate: MTPOperationGate = .shared,
        statisticsController: MapStatisticsEventController? = nil,
        evidenceController: InstallationEvidenceController? = nil,
        installationAuthorizationClient: InstallationAuthorizationClient = InstallationAuthorizationClient(),
        funnel: AppFunnelTelemetryController? = nil
    ) {
        self.reader = reader
        self.statisticsController = statisticsController
        self.evidenceController = evidenceController
        self.funnel = funnel
        self.catalogLoader = catalogLoader
        self.operationGate = operationGate
        self.installationAuthorizationClient = installationAuthorizationClient
    }

    #if TERENTO_TESTING
    private var preflightRunForTesting: (@Sendable (MapInstallationRequest) -> MapInstallationResult)?
    func preparePreflightForTesting(plan: InstallationPlan, identity: DeviceIdentity,
        artifacts: [String: [String: ValidatedMapArtifact]],
        run: @escaping @Sendable (MapInstallationRequest) -> MapInstallationResult) async {
        currentIdentity = identity
        currentAvailableStorage = 20_000_000_000
        selectedInstallationPlan = plan
        validatedArtifactSets = artifacts
        result = MapInventoryResult(scan: MapScanResult(files: [], installedMaps: [], otherMaps: [],
            parsingFailures: 0, skippedUnrecognizedProviderFiles: 0), deviceFiles: [],
            comparisons: plan.installItems.map { $0.comparison })
        preflightRunForTesting = run
        if let operationDiagnostics { mapStatisticsOperationID = operationDiagnostics.operationID }
        prepareInstallationConfirmation()
        await activeTask?.value
        await waitForDiagnosticDeliveryForTesting()
    }
    /// Seed read-only inventory state without scanning or touching a device.
    func waitForDiagnosticDeliveryForTesting() async {
        await operationDiagnostics?.waitForDeliveryForTesting()
    }
    func setDiagnosticTestIdentity(_ identity: DeviceIdentity, phase: InstallationProcessPhase? = nil, files: [DeviceFile]? = nil) {
        if let files {
            result = MapInventoryResult(scan: MapScanResult(files: [], installedMaps: [], otherMaps: [],
                parsingFailures: 0, skippedUnrecognizedProviderFiles: 0), deviceFiles: files, comparisons: [])
        }
        currentIdentity = identity
        state = .scanned
        if let phase { installationPhase = phase }
    }

    func setOperationDiagnosticsForTesting(_ diagnostics: InstallationOperationDiagnostics) {
        operationDiagnostics = diagnostics
    }

    /// Puts the engine in the download phase with a long-running local task
    /// and, optionally, a provider download that has started.
    func beginPreparationForTesting(acquisition: MapStatisticsEvent? = nil) {
        activeAcquisition = acquisition
        activeTask = Task { try? await Task.sleep(for: .seconds(60)) }
        state = .acquiringArtifact
        installationPhase = .downloading
        acquisitionState = .downloading
    }

    var hasActiveTaskForTesting: Bool { activeTask != nil }

    /// Sends acquisition state and download progress the way the running
    /// download relays them, for the acquisition run active now.
    func acquisitionRelaysForTesting() -> (state: (MapAcquisitionState) -> Void,
                                           progress: (MapDownloadProgress) -> Void) {
        let stateRelay = MapEngineAcquisitionRelay(engine: self, generation: acquisitionRunGeneration)
        let progressRelay = MapEngineDownloadProgressRelay(engine: self, generation: acquisitionRunGeneration)
        return ({ stateRelay.send($0) }, { progressRelay.send($0) })
    }

    /// Stops the current work the way an unrelated action would, without
    /// changing the page state itself.
    func cancelActiveTaskForTesting() {
        cancelActiveTaskAndCleanupWorkspaces()
    }

    func setValidatedArtifactSetsForTesting(_ sets: [String: [String: ValidatedMapArtifact]]) {
        validatedArtifactSets = sets
    }

    func holdCustomMapImportForTesting(_ candidate: CustomMapImportCandidate, watchKey: String) {
        holdCustomMapImportForReconnect(candidate, packageIDs: [candidate.package.id], watchKey: watchKey)
    }

    /// The watch's maps were read again (an empty list).
    func setScannedInventoryForTesting() {
        result = MapInventoryResult(scan: MapScanResult(files: [], installedMaps: [], otherMaps: [],
            parsingFailures: 0, skippedUnrecognizedProviderFiles: 0), deviceFiles: [], comparisons: [])
        state = .scanned
    }

    func setStoppedBeforeWriteForWatchReconnectForTesting(_ value: Bool) {
        stoppedBeforeWriteForWatchReconnect = value
    }

    func setFailedInstallationForTesting(_ failure: InstallationFailure?) {
        evidenceFailure = failure
        installationPhase = .failed
        state = .failed
    }

    func retainArtifactsForTesting(_ sets: [String: [String: ValidatedMapArtifact]]) {
        retainArtifactsForRetry(sets)
    }

    func releaseRetainedArtifactsForTesting(notIn packageIDs: Set<String>) -> Bool {
        releaseRetainedArtifacts(notIn: packageIDs)
    }

    func takeRetainedArtifactForTesting(packageID: String, artifactID: String, version: MapVersion) -> ValidatedMapArtifact? {
        takeRetainedArtifact(packageID: packageID, artifactID: artifactID, version: version)
    }
    #endif

    /// Invalidates all device-derived map state after a disconnect or eject.
    /// This only cancels local work and clears memory; it never calls an MTP
    /// write, delete, move, or rename operation.
    func resetForDisconnectedDevice(presence: InstallationFailureContext.DevicePresence = .unknown) {
        if presence == .absent { operationDiagnostics?.deviceDisconnected() }
        operationGate.invalidateLifecycleOperations()
        finishAcquisition(.downloadInterrupted)
        retainDownloadsBeforeDisconnectCleanup()
        cancelActiveTaskAndCleanupWorkspaces()
        discardCustomMapImport(removeWorkspace: false)
        state = .idle
        result = nil
        deviceMapsMayHaveChanged = false
        selectedPreflight = nil
        validatedArtifacts = [:]
        validatedArtifactSets = [:]
        acquisitionState = .idle
        acquisitionProgress = nil
        acquisitionErrorMessage = nil
        installationResult = nil
        installationBatchResults = []
        packageInstallationOutcomes = []
        evidenceFailureStage = nil
        evidenceFailureContext = nil
        evidenceOriginalFailureContext = nil
        evidenceFailure = nil
        evidenceNativeFailureCode = nil
        evidencePrimaryFailureMapIndex = nil
        installationProgress = nil
        finishingTransferProgress = nil
        installationPhase = .idle
        installationPhaseProgress = nil
        installationPhaseProgressIsMeasured = false
        installationErrorMessage = nil
        catalogSource = nil
        catalogUpdatedAt = nil
        catalogDroppedPackageCount = 0
        errorMessage = nil
        userErrorMessage = nil
        loadedCatalog = nil
        currentIdentity = nil
        currentAvailableStorage = nil
        lastObservedInventoryCount = nil
        latestDeviceStorage = nil
        ownershipManifestDeviceKeys.removeAll()
        preferredOwnershipManifestDeviceKey = nil
        installationSpeedEstimator.reset()
        installationAuthorizationGranted = false
        stoppedBeforeWriteForWatchReconnect = false
        deviceInstallationAuthorization = .blocked(.catalogUnavailable)
        selectedInstallationPlan = nil
        mapStatisticsEvents = []
    }

    /// Device authorization is intentionally supplied by the live device
    /// engine, not inferred from map capability, public compatibility, or a
    /// remembered plan. A transition back to a blocked state invalidates any
    /// already-prepared artifacts before another operation can reach MTP.
    func setInstallationAuthorization(_ authorization: InstallationAuthorizationState) {
        let wasApproved = deviceInstallationAuthorization.canInstall
        deviceInstallationAuthorization = authorization
        guard wasApproved, !authorization.canInstall else { return }
        guard state == .acquiringArtifact || state == .preparingInstallation || state == .installing
            || (state == .scanned && installationPhase == .awaitingConfirmation) else {
            return
        }
        cancelActiveTaskAndCleanupWorkspaces()
        validatedArtifacts = [:]
        validatedArtifactSets = [:]
        selectedPreflight = nil
        installationResult = nil
        selectedInstallationPlan = nil
        installationAuthorizationGranted = false
        installationPhase = .idle
        installationPhaseProgress = nil
        state = .scanned
    }

    func scanDeviceMaps(
        deviceIdentity: DeviceIdentity? = nil,
        availableStorage: UInt64? = nil,
        preservingInstallationResult: Bool = false
    ) {
        guard state != .loadingCatalog, state != .scanning else {
            return
        }

        cancelActiveTaskAndCleanupWorkspaces()
        discardCustomMapImport(removeWorkspace: false)

        let preservedInstallationResult = preservingInstallationResult ? installationResult : nil
        let preservedInstallationPhase = preservingInstallationResult ? installationPhase : .idle
        let preservedInstallationPhaseProgress = preservingInstallationResult
            ? installationPhaseProgress
            : nil

        state = .loadingCatalog
        result = nil
        selectedPreflight = nil
        validatedArtifacts = [:]
        validatedArtifactSets = [:]
        acquisitionState = .idle
        acquisitionProgress = nil
        acquisitionErrorMessage = nil
        if !preservingInstallationResult {
            installationResult = nil
        }
        installationProgress = nil
        finishingTransferProgress = nil
        if !preservingInstallationResult {
            installationPhase = .idle
            installationPhaseProgress = nil
            installationErrorMessage = nil
        }
        catalogSource = nil
        catalogUpdatedAt = nil
        errorMessage = nil
        userErrorMessage = nil
        loadedCatalog = nil
        currentIdentity = deviceIdentity
        currentAvailableStorage = availableStorage
        installationAuthorizationGranted = false
        installationPhaseProgressIsMeasured = false

        let operationGate = self.operationGate
        let catalogLoader = self.catalogLoader
        ownershipManifestDeviceKeys = Self.manifestDeviceKeys(for: deviceIdentity)
        activeTask?.cancel()
        activeTask = Task { [weak self] in
            var deviceScanStarted = false
            do {
                let loaded = try await CancellableDetached.run(priority: .userInitiated) {
                    try await operationGate.withAsyncOperation(kind: .catalog) {
                        try await catalogLoader.loadRemoteThenFallback()
                    }
                }

                guard !Task.isCancelled else { self?.endStoppedMapRead(); return }

                self?.loadedCatalog = loaded.catalog
                // The dropped count precedes the source: observers of the
                // source read both (first-run funnel CATALOG stage).
                self?.catalogDroppedPackageCount = loaded.droppedPackageCount
                self?.catalogFallbackReason = loaded.fallbackReason
                self?.catalogSource = loaded.source
                self?.catalogUpdatedAt = loaded.catalog.updatedAt
                self?.state = .scanning
                deviceScanStarted = true

                let expectedObjectCount = self?.lastObservedInventoryCount
                let scanOutput = try await CancellableDetached.run(priority: .userInitiated) {
                    let lease = try await operationGate.beginLifecycleAsync()
                    defer { operationGate.endLifecycle(lease) }

                    // Bounded worker reads: a stalled watch ends this scan with
                    // a recovery message instead of holding the gate forever,
                    // after one repeat in a new session. Each step is logged.
                    let scanStarted = ProcessInfo.processInfo.systemUptime
                    MapReadLog.record("step=scan_begin" + (expectedObjectCount.map { " baseline=\($0)" } ?? ""))
                    let lifecycleReader = BoundedMapScanReader(
                        operationGate: operationGate,
                        lifecycleLease: lease,
                        expectedObjectCount: expectedObjectCount,
                        worker: MapReadLog.helper(.scan),
                        onRepeat: { MapReadLog.record("step=scan_repeat") }
                    )
                    var scanSucceeded = false
                    defer {
                        let outcome = scanSucceeded ? "ok"
                            : lifecycleReader.stoppedRespondingError.map(MapReadLog.outcome) ?? "failed"
                        MapReadLog.record("step=scan_end outcome=\(outcome) elapsed=\(MapReadLog.elapsed(since: scanStarted))"
                            + (lifecycleReader.observedObjectCount.map { " objects=\($0)" } ?? ""))
                    }

                    // Automatic ownership requires one physical namespace across
                    // both observations. Missing live identity or a changed watch
                    // cannot widen lookup into a model-only legacy manifest.
                    let liveSnapshot = try? lifecycleReader.readSnapshot()
                    if let stalled = lifecycleReader.stoppedRespondingError { throw stalled }
                    let liveIdentity = liveSnapshot
                        .map { CompatibilityEngine().evaluate(snapshot: $0).identity }
                    let manifestKeys = Self.manifestDeviceKeys(
                        for: [deviceIdentity, liveIdentity]
                    )
                    let ownershipRecords = Self.loadOwnershipRecords(
                        forDeviceKeys: manifestKeys,
                        recoveryIdentities: [deviceIdentity, liveIdentity]
                    )
                    let inventory = try MapInventoryEngine(
                        reader: lifecycleReader,
                        catalog: loaded.catalog,
                        ownershipRecords: ownershipRecords
                    ).scan()
                    // Header reads are best-effort inside the scanner; a stalled
                    // watch must not turn into a silently incomplete map list.
                    if let stalled = lifecycleReader.stoppedRespondingError { throw stalled }
                    scanSucceeded = true
                    return MapInventoryScanOutput(
                        inventory: inventory,
                        ownershipManifestDeviceKeys: manifestKeys,
                        preferredOwnershipManifestDeviceKey: manifestKeys.first,
                        liveStorage: liveSnapshot.map {
                            DeviceStorageObservation(vendorID: $0.vendorID, productID: $0.productID,
                                serialNumber: $0.serialNumber, storages: $0.storages)
                        }
                    )
                }

                guard !Task.isCancelled else { self?.endStoppedMapRead(); return }

                self?.lastObservedInventoryCount = scanOutput.inventory.deviceFiles.count
                if let liveStorage = scanOutput.liveStorage, !liveStorage.storages.isEmpty {
                    self?.currentAvailableStorage = liveStorage.freeSpace
                    self?.latestDeviceStorage = liveStorage
                }
                self?.ownershipManifestDeviceKeys = scanOutput.ownershipManifestDeviceKeys
                self?.preferredOwnershipManifestDeviceKey = scanOutput.preferredOwnershipManifestDeviceKey
                self?.result = scanOutput.inventory
                self?.deviceMapsMayHaveChanged = false
                TerentoDiagnosticLog.recordMapInventoryScan(
                    scanOutput.inventory,
                    trigger: preservingInstallationResult
                        ? "post-operation-refresh"
                        : "device-or-navigation-refresh"
                )
                if preservingInstallationResult {
                    self?.installationResult = preservedInstallationResult
                    self?.installationPhase = preservedInstallationPhase
                    self?.installationPhaseProgress = preservedInstallationPhaseProgress
                    self?.installationPhaseProgressIsMeasured = preservedInstallationPhaseProgress != nil
                }
                self?.state = .scanned
            } catch {
                guard !Task.isCancelled else { self?.endStoppedMapRead(); return }

                self?.state = .failed
                self?.errorMessage = error.localizedDescription
                let failureClass = DeviceDetectionErrorClassifier.classify(error)
                let userMessage = failureClass == .stoppedResponding
                    ? UserFacingErrorMessage.stoppedResponding
                    : UserFacingErrorMessage.forMapScan(error)
                self?.userErrorMessage = userMessage
                if let report = Self.mapScanFailureReport(error: error, identity: deviceIdentity,
                    userMessage: userMessage, deviceScanStarted: deviceScanStarted,
                    preservingInstallationResult: preservingInstallationResult) {
                    TerentoDiagnosticLog.saveFailureReport(report)
                }
            }
        }
    }

    /// A map read stopped by anything other than a newer read or a reset
    /// must not leave "Reading your maps" with every button locked: when no
    /// other work owns the page, it shows the read as failed, with Refresh.
    private func endStoppedMapRead() {
        guard activeTask == nil, state == .loadingCatalog || state == .scanning else { return }
        state = .failed
        userErrorMessage = UserFacingErrorMessage.mapReadStopped
    }

    /// Only a failed read of the watch becomes the latest saved report. A
    /// catalog that could not load is not a watch problem, and a refresh after
    /// an install or update keeps that operation's report.
    static func mapScanFailureReport(
        error: Error,
        identity: DeviceIdentity?,
        userMessage: String?,
        deviceScanStarted: Bool,
        preservingInstallationResult: Bool
    ) -> InstallationIssueDraft? {
        guard deviceScanStarted, !preservingInstallationResult else { return nil }
        return InstallationIssueReport.mapScanFailure(identity: identity, error: error,
            errorCategory: DeviceDetectionErrorClassifier.classify(error).mapScanReportCategory,
            userMessage: userMessage)
    }

    /// Validates and stages a user-selected raw IMG without changing the
    /// device. A ready candidate is added to the same selection/preflight
    /// model as provider maps, so the later installation path stays shared.
    func importCustomMap(fileURL: URL) {
        guard deviceInstallationAuthorization.canInstall,
              currentIdentity.map({ deviceInstallationAuthorization.matches(identity: $0) }) == true else {
            customMapImportErrorMessage = deviceInstallationAuthorization.userMessage
                ?? "Map installation is not available for this device in Terento."
            return
        }
        guard state == .scanned,
              installationPhase == .idle,
              !isBusy else {
            return
        }

        do {
            guard let identity = currentIdentity, let inventory = result else {
                throw MapTargetResolutionError.missingRoot
            }
            _ = try Self.resolveWriteProfile(identity: identity, files: inventory.deviceFiles)
        } catch {
            customMapImportErrorMessage = MapTargetResolutionError.missingRoot.localizedDescription
            return
        }

        cancelActiveTaskAndCleanupWorkspaces()
        discardCustomMapImport(removeWorkspace: false)
        customMapImportState = .validating
        customMapImportErrorMessage = nil
        customMapImportRisk = nil
        customMapImportWarning = nil

        let acquirer = CustomMapSourceAcquirer()
        activeTask?.cancel()
        activeTask = Task { [weak self] in
            do {
                let candidate = try await CancellableDetached.run(priority: .userInitiated) {
                    try acquirer.prepare(fileURL: fileURL)
                }

                guard !Task.isCancelled, self != nil else {
                    try? MapAcquisitionWorkspace.cleanup(rootURL: candidate.workspaceRootURL)
                    return
                }
                self?.customMapImportCandidate = candidate
                self?.customMapImportState = .ready
                self?.customMapImportErrorMessage = nil
                self?.appendCustomComparison(candidate.package)
                self?.customMapImportRisk = CustomMapImportRisk(
                    filename: candidate.originalFilename,
                    message: "Garmin IMG structure was detected, but Terento cannot verify who produced this file, whether its map data is complete, or guarantee that it is free from malicious content. Terento will not execute it or upload it. Continue only if you trust the source."
                )
            } catch {
                guard !Task.isCancelled else { return }
                self?.customMapImportState = .failed
                self?.customMapImportErrorMessage = error.localizedDescription
                if let acquisitionError = error as? MapAcquisitionError,
                   case .customMapNotConfirmed = acquisitionError {
                    self?.customMapImportWarning = CustomMapImportWarning(
                        filename: fileURL.lastPathComponent,
                        message: error.localizedDescription
                    )
                }
            }
        }
    }

    /// Discards only a local staged import. It never touches the Garmin.
    /// A map read is not part of the import: it already discarded the import
    /// when it started, and closing the custom map warning must not stop it.
    func clearCustomMapImport() {
        guard state != .loadingCatalog, state != .scanning else { return }
        cancelActiveTaskAndCleanupWorkspaces()
        discardCustomMapImport(removeWorkspace: false)
    }

    func dismissCustomMapImportWarning() {
        customMapImportWarning = nil
    }

    func acknowledgeCustomMapImportRisk() {
        guard customMapImportCandidate != nil else { return }
        customMapImportAcknowledged = true
        customMapImportRisk = nil
    }

    func dismissCustomMapImportRisk() {
        customMapImportRisk = nil
    }

    private func appendCustomComparison(_ package: MapPackage) {
        guard let result else { return }
        guard !result.comparisons.contains(where: { $0.catalogMap.id == package.id }) else {
            return
        }

        let customComparison = MapComparison(
            providerName: "Custom map",
            regionName: "Custom map",
            catalogMap: package,
            installedMap: nil,
            status: .notInstalled
        )
        self.result = MapInventoryResult(
            scan: result.scan,
            deviceFiles: result.deviceFiles,
            comparisons: result.comparisons + [customComparison]
        )
    }

    private func discardCustomMapImport(removeWorkspace: Bool = true) {
        if removeWorkspace, let workspaceRootURL = customMapImportCandidate?.workspaceRootURL {
            try? MapAcquisitionWorkspace.cleanup(rootURL: workspaceRootURL)
        }
        customMapImportCandidate = nil
        customMapImportState = .idle
        customMapImportErrorMessage = nil
        customMapImportWarning = nil
        customMapImportRisk = nil
        customMapImportAcknowledged = false
        if let result {
            self.result = MapInventoryResult(
                scan: result.scan,
                deviceFiles: result.deviceFiles,
                comparisons: result.comparisons.filter {
                    $0.catalogMap.sourceKind != .custom
                }
            )
        }
    }

    private nonisolated static func workspaceRoots(_ sets: [String: [String: ValidatedMapArtifact]]) -> Set<URL> {
        Set(sets.values.flatMap { $0.values.compactMap(\.workspaceRootURL) })
    }

    private nonisolated static func cleanupAcquisitionWorkspaces(at roots: Set<URL>) {
        for root in roots { try? MapAcquisitionWorkspace.cleanup(rootURL: root) }
    }

    private func releaseAcquisitionWorkspaces(at roots: Set<URL>) {
        // A cancelled older task must not erase a newer task's prepared state.
        validatedArtifacts = validatedArtifacts.filter { $0.value.workspaceRootURL.map { !roots.contains($0) } ?? true }
        validatedArtifactSets = validatedArtifactSets.mapValues { artifacts in
            artifacts.filter { $0.value.workspaceRootURL.map { !roots.contains($0) } ?? true }
        }.filter { !$0.value.isEmpty }
        if let root = customMapImportCandidate?.workspaceRootURL, roots.contains(root) {
            discardCustomMapImport(removeWorkspace: false)
        }
    }

    /// Stops the active work. `downloadTerminal` is the statistics outcome of a
    /// provider download that is still running. `DOWNLOAD_CANCELLED` is
    /// reserved for the person pressing Cancel; every stop the app makes
    /// itself (a new map read, a withdrawn authorization, a custom import, a
    /// disconnect) is `DOWNLOAD_INTERRUPTED`, so a cancelled download in the
    /// statistics always means the person stopped it.
    private func cancelActiveTaskAndCleanupWorkspaces(
        downloadTerminal: MapStatisticsEventType = .downloadInterrupted
    ) {
        acquisitionRunGeneration &+= 1
        finishAcquisition(downloadTerminal)
        let task = activeTask
        task?.cancel()
        activeTask = nil
        var roots = Self.workspaceRoots(validatedArtifactSets)
        roots.formUnion(validatedArtifacts.values.compactMap(\.workspaceRootURL))
        if let root = customMapImportCandidate?.workspaceRootURL { roots.insert(root) }
        // Downloads kept for Try again survive a disconnect, so the same
        // watch can continue after it is plugged back in.
        roots.subtract(retainedWorkspaceRoots)
        guard !roots.isEmpty else { return }
        // CancellableDetached waits for native work to exit, including Finishing
        // and device cleanup. Never unlink a source still being verified.
        Task { [weak self] in
            if let task { await task.value }
            Self.cleanupAcquisitionWorkspaces(at: roots)
            self?.releaseAcquisitionWorkspaces(at: roots)
        }
    }

    nonisolated static func manifestDeviceKeys(
        for identity: DeviceIdentity?
    ) -> Set<String> {
        guard let identity else {
            return []
        }

        return manifestDeviceKeys(for: [identity])
    }

    nonisolated static func manifestDeviceKeys(
        for identities: [DeviceIdentity?]
    ) -> Set<String> {
        guard let latest = identities.last ?? nil,
              let liveKey = latest.physicalManifestDeviceKey else { return [] }
        let keys = Set(identities.compactMap { $0?.physicalManifestDeviceKey })
        return keys == Set([liveKey]) ? keys : []
    }

    private nonisolated static func loadOwnershipRecords(
        for identity: DeviceIdentity?
    ) -> [MapOwnershipRecord] {
        guard let identity else {
            return []
        }

        return loadOwnershipRecords(
            forDeviceKeys: manifestDeviceKeys(for: identity),
            recoveryIdentities: [identity]
        )
    }

    private nonisolated static func loadOwnershipRecords(
        forDeviceKeys deviceKeys: Set<String>,
        recoveryIdentities: [DeviceIdentity?] = []
    ) -> [MapOwnershipRecord] {
        let manifestRecords = deviceKeys.sorted().flatMap { deviceKey in
            let manifest = try? LocalTerentoManifestStore().read(
                deviceKey: deviceKey
            )
            return (manifest?.entries ?? []).filter { $0.deviceKey == deviceKey }.map { entry in
                MapOwnershipRecord(
                    devicePath: entry.devicePath,
                    filename: entry.filename,
                    providerId: entry.providerId,
                    regionId: entry.regionId,
                    version: entry.version,
                    sizeBytes: entry.sizeBytes,
                    packageID: entry.packageID,
                    artifactID: entry.artifactID,
                    artifactKind: entry.artifactKind,
                    bbbikeMetadata: entry.bbbikeMetadata
                )
            }
        }

        let recoveryRecords = recoveryIdentities
            .compactMap { $0 }
            .filter { identity in
                identity.physicalManifestDeviceKey.map { deviceKeys.contains($0) } == true
            }
            .flatMap { identity in
                loadFailedInstallRecoveryRecords(for: identity)
            }
            .map { record in
                MapOwnershipRecord(
                    devicePath: record.devicePath,
                    filename: record.filename,
                    providerId: record.providerId,
                    regionId: record.regionId,
                    version: record.version,
                    sizeBytes: record.sizeBytes,
                    packageID: record.packageID,
                    artifactID: record.artifactID,
                    artifactKind: record.artifactKind,
                    bbbikeMetadata: record.bbbikeMetadata
                )
            }

        return manifestRecords + recoveryRecords
    }

    private nonisolated static func loadFailedInstallRecoveryRecords(
        for identity: DeviceIdentity?
    ) -> [TerentoFailedInstallRecoveryRecord] {
        guard let key = identity?.physicalManifestDeviceKey else { return [] }
        return ((try? LocalTerentoFailedInstallRecoveryStore().read(deviceKey: key)) ?? [])
            .filter { $0.deviceKey == key }
    }

    private nonisolated static func failedInstallRecoveryRecords(
        for inventory: UnifiedMapInventory,
        identity: DeviceIdentity
    ) -> [TerentoFailedInstallRecoveryRecord] {
        guard let physicalKey = identity.physicalManifestDeviceKey else { return [] }
        // Recovery records are the only safe source for an incomplete write.
        // An unknown or legacy device object must remain read-only; it must
        // never be reconstructed from a filename or a heuristic size.
        let manifestEntries = (try? LocalTerentoManifestStore().read(
            deviceKey: physicalKey
        ))?.entries ?? []
        var records = loadFailedInstallRecoveryRecords(for: identity)
        records.removeAll { recoveryRecord in
            manifestEntries.contains { entry in
                recoveryRecord.matches(
                    deviceKey: physicalKey,
                    path: entry.devicePath,
                    filename: entry.filename,
                    sizeBytes: entry.sizeBytes,
                    providerId: entry.providerId,
                    regionId: entry.regionId,
                    version: entry.version
                )
            }
        }
        return records
    }

    var catalogRecordCount: Int {
        loadedCatalog?.packages.count ?? 0
    }

    var availableMapProviders: [MapProvider] {
        guard let loadedCatalog else { return [] }
        return loadedCatalog.sortedProviders
    }

    /// The canonical, catalog-backed list for the Choose screen. Unlike the
    /// diagnostic inventory, this list contains one row per provider/region
    /// and never adds a second row for an installed file.
    var mapSelectionItems: [MapSelectionItem] {
        guard let inventory = result,
              let identity = currentIdentity,
              let availableStorage = currentAvailableStorage else {
            return []
        }

        let preflightEngine = InstallationPreflightEngine()
        var preflightStatuses: [String: InstallationPreflightStatus] = [:]
        var preflightReasons: [String: String] = [:]
        let profile = DeviceInstallProfileRegistry.local.profile(
            for: identity,
            deviceFiles: inventory.deviceFiles
        )

        for comparison in inventory.comparisons {
            let preflight = preflightEngine.evaluate(
                identity: identity,
                selectedMap: comparison.catalogMap,
                comparison: comparison,
                installedMaps: inventory.scan.installedMaps,
                inspectedFiles: inventory.scan.files,
                availableStorage: availableStorage,
                profile: profile
            )
            preflightStatuses[comparison.id] = preflight.status
            preflightReasons[comparison.id] = preflight.reason
        }

        let recommendedRegionID = MapRegionRecommendation.regionID(
            systemRegionCode: Locale.current.region?.identifier,
            comparisons: inventory.comparisons
        )

        return MapSelectionPlanner().items(
            comparisons: inventory.comparisons,
            preflightStatuses: preflightStatuses,
            recommendedRegionID: recommendedRegionID,
            preflightReasons: preflightReasons,
            recommendedCountryCode: MapRegionRecommendation.countryCode(
                systemRegionCode: Locale.current.region?.identifier
            )
        )
    }

    func installationPlan(
        for selectedIDs: Set<String>,
        selectedOptionalArtifactIDs: [String: Set<String>] = [:]
    ) -> InstallationPlan? {
        guard let availableStorage = currentAvailableStorage,
              result != nil else {
            return nil
        }

        return MapSelectionPlanner().plan(
            items: mapSelectionItems,
            selectedIDs: selectedIDs,
            currentFreeSpace: availableStorage,
            selectedOptionalArtifactIDs: selectedOptionalArtifactIDs
        )
    }

    /// Garmin-installed images for the read-only Manage section. They are
    /// never part of `mapLifecycleInventory()`, so no action can target them.
    func garminSystemMaps() -> [GarminSystemMap] {
        result?.scan.garminMaps ?? []
    }

    /// Builds the single inventory used by the lifecycle screen. The view
    /// must not rebuild ownership or comparison state independently because
    /// doing so could make a destructive action disagree with the scanner.
    func mapLifecycleInventory() -> MapLifecycleInventory? {
        guard let result else {
            return nil
        }

        let inventory = result.unifiedMapInventory()
        let recoveryRecords = currentIdentity.flatMap { identity in
            hasBoundOwnership(for: identity)
                ? Self.failedInstallRecoveryRecords(for: inventory, identity: identity) : nil
        } ?? []
        return MapLifecycleInventoryBuilder().build(
            from: inventory,
            recoveryRecords: recoveryRecords
        )
    }

    /// Resolves one lifecycle item together with the exact local integrity
    /// records needed by delete/update. Manifest entries are matched by
    /// path, filename, size, identity, and version; a filename alone never
    /// grants an operation.
    func lifecycleContext(for itemID: String) -> MapLifecycleContext? {
        guard let result,
              let identity = currentIdentity,
              let availableStorage = currentAvailableStorage else {
            return nil
        }

        let inventory = result.unifiedMapInventory()
        let recoveryRecords = hasBoundOwnership(for: identity)
            ? Self.failedInstallRecoveryRecords(for: inventory, identity: identity) : []
        let lifecycleInventory = MapLifecycleInventoryBuilder().build(
            from: inventory,
            recoveryRecords: recoveryRecords
        )
        guard let item = lifecycleInventory.item(id: itemID) else {
            return nil
        }

        let manifestEntries = ownershipManifestEntries(for: identity)
        let itemManifestEntry = item.installedMaps.compactMap { installedMap in
            manifestEntries.first { entry in
                entry.devicePath == installedMap.sourceFile.path
                    && entry.filename == installedMap.sourceFile.filename
                    && entry.sizeBytes == installedMap.sourceFile.sizeBytes
            }
        }.first
        let itemDeviceKey = itemManifestEntry?.deviceKey ?? identity.localManifestDeviceKey
        let itemMapIdentity = MapIdentity(provider: item.provider, region: item.region)
        let manifestMapIdentity = itemMapIdentity == nil
            ? item.installedMaps
                .compactMap { installedMap in
                    manifestEntries.first { entry in
                        entry.devicePath == installedMap.sourceFile.path
                            && entry.filename == installedMap.sourceFile.filename
                            && entry.sizeBytes == installedMap.sourceFile.sizeBytes
                            && MapIdentity.normalizeProvider(entry.providerId) == "custom"
                    }
                }
                .compactMap { MapIdentity(provider: $0.providerId, region: $0.regionId) }
                .first
            : nil
        // Integrity per live object: the manifest hash with its bound sampled
        // removal proof, or a recovery record hash (never a proof).
        let integrity = Dictionary(uniqueKeysWithValues: item.installedMaps.compactMap {
            installedMap -> (UInt32, (sha256: String, removalProof: ManagedRemovalProof?))? in
            guard let objectID = installedMap.sourceFile.itemID else {
                return nil
            }

            if installedMap.provider == nil,
               installedMap.region == nil,
               let manifestEntry = manifestEntries.first(where: { entry in
                   return entry.devicePath == installedMap.sourceFile.path
                       && entry.filename == installedMap.sourceFile.filename
                       && entry.sizeBytes == installedMap.sourceFile.sizeBytes
                       && MapIdentity.normalizeProvider(entry.providerId) == "custom"
                       && (installedMap.version == nil || entry.version == installedMap.version)
               }),
               !manifestEntry.sha256.isEmpty {
                return (objectID, (manifestEntry.sha256, manifestEntry.boundRemovalProof))
            }

            if let provider = installedMap.provider,
               let region = installedMap.region,
               let manifestEntry = manifestEntries.first(where: { entry in
                   guard let entryIdentity = MapIdentity(
                       provider: entry.providerId,
                       region: entry.regionId
                   ), let installedIdentity = MapIdentity(
                       provider: provider,
                       region: region
                   ) else {
                       return false
                   }

                   return entry.devicePath == installedMap.sourceFile.path
                       && entry.filename == installedMap.sourceFile.filename
                       && entry.sizeBytes == installedMap.sourceFile.sizeBytes
                       && MapIdentityMatcher.matches(
                           actual: installedIdentity,
                           expected: entryIdentity,
                           providerRegionId: entry.regionId
                       )
                       && MapOwnershipMatcher.lifecycleVersionMatches(
                           scanned: installedMap.version, recorded: entry.version,
                           provider: entry.providerId, filename: entry.filename,
                           artifactKind: entry.artifactKind
                       )
               }),
               !manifestEntry.sha256.isEmpty {
                return (objectID, (manifestEntry.sha256, manifestEntry.boundRemovalProof))
            }

            guard let recoveryRecord = recoveryRecords.first(where: { record in
                record.matches(
                    deviceKey: identity.localManifestDeviceKey,
                    path: installedMap.sourceFile.path,
                    filename: installedMap.sourceFile.filename,
                    sizeBytes: installedMap.sourceFile.sizeBytes,
                    providerId: installedMap.provider,
                    regionId: installedMap.region,
                    version: installedMap.version
                )
            }), !recoveryRecord.sha256.isEmpty else {
                return nil
            }

            return (objectID, (recoveryRecord.sha256, nil))
        })
        let hashes = integrity.mapValues(\.sha256)
        let removalProofs = integrity.compactMapValues(\.removalProof)

        guard let resolved = try? Self.resolveWriteProfile(identity: identity, files: result.deviceFiles) else {
            return nil
        }
        return MapLifecycleContext(
            item: item,
            comparison: inventory.allEntries.first(where: { $0.key == itemID })?.comparison,
            selectedMap: inventory.allEntries.first(where: { $0.key == itemID })?.catalogPackage,
            identity: identity,
            availableStorage: availableStorage,
            profile: resolved.installProfile,
            deviceKey: itemDeviceKey,
            expectedSHA256ByItemID: hashes,
            mapIdentity: itemMapIdentity ?? manifestMapIdentity,
            failedInstallRecovery: item.failedInstallRecovery,
            recoveryRecords: recoveryRecords.filter { record in
                item.installedMaps.contains { installedMap in
                    record.matches(
                        deviceKey: record.deviceKey,
                        path: installedMap.sourceFile.path,
                        filename: installedMap.sourceFile.filename,
                        sizeBytes: installedMap.sourceFile.sizeBytes,
                        providerId: installedMap.provider,
                        regionId: installedMap.region,
                        version: installedMap.version
                    )
                }
            },
            expectedStorageID: resolved.target.root.storageID,
            removalProofByItemID: removalProofs
        )
    }

    private func hasBoundOwnership(for identity: DeviceIdentity) -> Bool {
        guard let key = identity.physicalManifestDeviceKey else { return false }
        return ownershipManifestDeviceKeys == Set([key])
    }

    private func ownershipManifestEntries(for identity: DeviceIdentity) -> [TerentoManifestEntry] {
        Self.ownershipManifestEntries(for: identity, scanDeviceKeys: ownershipManifestDeviceKeys)
    }

    /// Shared scan-to-lifecycle authority resolution. Injectable local storage
    /// lets regression tests exercise the actual namespace selection path.
    nonisolated static func ownershipManifestEntries(
        for identity: DeviceIdentity,
        scanDeviceKeys: Set<String>,
        store: LocalTerentoManifestStore = LocalTerentoManifestStore()
    ) -> [TerentoManifestEntry] {
        guard let key = identity.physicalManifestDeviceKey,
              scanDeviceKeys == Set([key]) else { return [] }
        return ((try? store.read(deviceKey: key))?.entries ?? []).filter { $0.deviceKey == key }
    }

    /// Refresh metadata without touching or rescanning the connected device.
    /// Uses the connect-time load path (per-package acceptance plus the
    /// bundled supplement), so a refresh never drops bundled-only providers
    /// or optional contour artifacts.
    func refreshCatalogAvailability() async {
        guard !isBusy, !operationGate.isBusy, let original = result else { return }
        let refreshed: Result<MapCatalogLoadResult, Error>
        do { refreshed = .success(try await catalogLoader.loadCurrentMerged()) }
        catch { refreshed = .failure(error) }
        guard !Task.isCancelled, !isBusy, !operationGate.isBusy, result == original else { return }
        let catalog: MapCatalog
        let source: MapCatalogSource
        switch refreshed {
        case .success(let loaded):
            catalog = loaded.catalog
            source = .remote
            catalogDroppedPackageCount = loaded.droppedPackageCount
        case .failure(let error):
            guard let loadedCatalog else { return }
            if (error as? MapCatalogRemoteFailure) == .incompatible {
                catalog = loadedCatalog.withAppUpdateRequiredDownloadAvailability()
                source = .appUpdateRequired
            } else {
                catalog = loadedCatalog.withUnverifiedDownloadAvailability()
                source = catalogSource == .bundledFallback || catalogSource == .appUpdateRequired
                    ? (catalogSource ?? .cachedRemote) : .cachedRemote
            }
        }
        let comparisons = catalog.packages.compactMap { package -> MapComparison? in
            guard let provider = catalog.provider(for: package.providerId),
                  let region = catalog.region(for: package.regionId, providerId: package.providerId) else { return nil }
            return MapComparisonEngine().compare(installedMaps: original.scan.installedMaps,
                provider: provider, region: region, catalogMap: package)
        }
        loadedCatalog = catalog
        catalogSource = source
        catalogUpdatedAt = catalog.updatedAt
        result = MapInventoryResult(scan: original.scan, deviceFiles: original.deviceFiles,
            comparisons: comparisons + original.comparisons.filter { $0.catalogMap.sourceKind == .custom })
    }

    /// True from the moment an install, update or removal may write to the
    /// watch until the next completed map read.
    private var deviceMapsMayHaveChanged = false

    /// The last map read still describes the watch, so opening Install maps
    /// shows it instead of reading the watch again: it finished for this
    /// connection (a disconnect or a new read clears it) and nothing was
    /// written since. Refresh always reads again.
    func hasFreshInventory(for identity: DeviceIdentity?) -> Bool {
        guard state == .scanned, result != nil, !isBusy, !operationGate.isBusy,
              !deviceMapsMayHaveChanged, let identity else { return false }
        return currentIdentity == identity
    }

    /// Called before a Manage maps update or removal starts.
    func noteDeviceMapsMayChange() {
        deviceMapsMayHaveChanged = true
    }

    /// Refreshes the device inventory after a completed lifecycle operation.
    func refreshCurrentDeviceMaps() {
        guard let identity = currentIdentity,
              let availableStorage = currentAvailableStorage else {
            return
        }

        scanDeviceMaps(
            deviceIdentity: identity,
            availableStorage: availableStorage,
            preservingInstallationResult: true
        )
    }

    var isPreparingArtifact: Bool {
        state == .acquiringArtifact
    }

    /// The device inventory could not be read (as opposed to a failed install,
    /// which keeps the last inventory).
    var mapScanFailed: Bool {
        state == .failed && result == nil
    }

    /// Cancel is offered only while maps are downloaded and checked on the Mac
    /// or the no-write preflight runs. The install step itself is never
    /// cancellable here: once `installSelectedMaps` owns the device, it runs
    /// to its own verified or failed end.
    /// Advanced each time the active work is stopped; relays of a stopped
    /// acquisition run no longer change the engine (MapEngineAcquisitionRelay).
    private(set) var acquisitionRunGeneration = 0

    var canCancelInstallationPreparation: Bool {
        state == .acquiringArtifact || state == .preparingInstallation
    }

    /// Stops download/preparation through the existing cancellation and
    /// workspace cleanup path. Nothing has been written to the watch.
    func cancelInstallationPreparation() {
        guard canCancelInstallationPreparation else { return }
        // The cancelled task records its own cancelled diagnostic. The person
        // pressed Cancel, so a running download ends as cancelled.
        cancelActiveTaskAndCleanupWorkspaces(downloadTerminal: .downloadCancelled)
        resetTimeRemaining()
        state = .scanned
        installationPhase = .idle
        installationPhaseProgress = nil
        installationPhaseProgressIsMeasured = false
        acquisitionState = .idle
        acquisitionProgress = nil
        acquisitionErrorMessage = nil
        installationErrorMessage = nil
        installationResult = nil
        selectedPreflight = nil
        selectedInstallationPlan = nil
        installationAuthorizationGranted = false
    }

    /// The last installation stopped before its first write because the
    /// watch was busy or no longer visible, and nothing of that operation
    /// reached the watch (`WatchReconnectWaitPolicy`). The app then waits for
    /// the same watch to be reconnected and starts the flow again.
    private(set) var stoppedBeforeWriteForWatchReconnect = false

    /// Try again is offered for transient failures where nothing was written.
    /// It restarts the normal flow; every safety check runs again.
    var canRetryFailedInstallation: Bool {
        guard installationPhase == .failed else { return false }
        if installationResult?.diagnostics.remoteObjectCreated == true { return false }
        guard let failure = evidenceFailure else { return false }
        return Self.retryableFailures.contains(failure)
    }

    nonisolated static let retryableFailures: Set<InstallationFailure> = [
        .downloadFailed, .deviceDisconnected, .preflightMTPReadFailed, .writeFailed,
        .installationAuthorizationUnavailable, .transactionAlreadyRunning
    ]

    /// Validated provider artifacts kept after a failure in which nothing was
    /// written, or after the device disappeared before any write, so Try
    /// again does not download them again. Large maps take one to two hours to
    /// download, and people come back to them days later, so they are kept
    /// for 7 days or until installed, also across a quit (ADR 0035). They are
    /// keyed by package and artifact, carry their SHA-256, and are revalidated
    /// (identity, version, size, hash) before any write.
    nonisolated static let retainedArtifactLifetime: TimeInterval = KeptDownloadStore.lifetime
    private struct RetainedArtifactKey: Hashable {
        let packageID: String
        let artifactID: String
    }
    private var retainedArtifacts: [RetainedArtifactKey: (artifact: ValidatedMapArtifact, expiresAt: Date)] = [:]

    /// Where kept downloads survive a quit (ADR 0035). Nil until the app
    /// hands over the launch check's records, so tests stay in memory.
    private var keptDownloadStore: KeptDownloadStore?
    /// Disk space that kept downloads use, for the Delete row.
    @Published private(set) var keptDownloadBytes: UInt64 = 0

    /// Takes over the validated downloads that the launch check accepted.
    /// They are input to the unchanged installation path and nothing more.
    func restoreKeptDownloads(from store: KeptDownloadStore, records: [KeptDownloadRecord]) {
        keptDownloadStore = store
        for record in records {
            let key = RetainedArtifactKey(packageID: record.packageID, artifactID: record.artifactID)
            guard let kept = record.validated, let sourceURL = URL(string: record.sourceURL),
                  retainedArtifacts[key] == nil else { continue }
            let artifact = ValidatedMapArtifact(
                artifactID: record.artifactID, artifactKind: kept.artifactKind, provider: kept.provider,
                region: kept.region, canonicalRegion: kept.canonicalRegion, rawRelease: kept.rawRelease,
                version: kept.version, localIMGURL: store.imgURL(kept),
                workspaceRootURL: store.workspaceURL(kept.workspace), installSizeBytes: kept.installSizeBytes,
                sha256: kept.sha256, sourcePackageURL: sourceURL, catalogPackageID: record.packageID,
                targetFilename: kept.targetFilename, downloadSizeBytes: kept.downloadSizeBytes,
                catalogDownloadSizeBytes: kept.catalogDownloadSizeBytes,
                downloadSizeMatchesCatalog: kept.downloadSizeMatchesCatalog, packageFormat: kept.packageFormat)
            retainedArtifacts[key] = (artifact, record.keptAt.addingTimeInterval(Self.retainedArtifactLifetime))
        }
        persistRetainedArtifacts()
    }

    /// Makes the records on disk match the retained artifacts, applies the
    /// size limit and refreshes the size that the Delete row shows.
    fileprivate func persistRetainedArtifacts() {
        guard let store = keptDownloadStore else { return }
        dropRetainedArtifactsWithoutFiles()
        store.replaceValidated(with: retainedArtifacts.values.compactMap {
            KeptDownloadRecord(artifact: $0.artifact,
                               keptAt: $0.expiresAt.addingTimeInterval(-Self.retainedArtifactLifetime))
        })
        store.enforceLimit()
        dropRetainedArtifactsWithoutFiles()
        let bytes = store.totalBytes()
        if bytes != keptDownloadBytes { keptDownloadBytes = bytes }
    }

    private func dropRetainedArtifactsWithoutFiles() {
        for (key, entry) in retainedArtifacts
        where !FileManager.default.fileExists(atPath: entry.artifact.localIMGURL.path) {
            retainedArtifacts[key] = nil
        }
    }

    /// Quitting keeps downloads for the next launch (ADR 0035): the bytes of
    /// a running download are confirmed on disk, and validated downloads
    /// that were not written yet are recorded. A custom import is never kept.
    func keepDownloadsForNextLaunch() {
        guard keptDownloadStore != nil else { return purgeRetainedArtifacts() }
        releaseHeldCustomMapImport()
        MapDownloadResumeStore.shared.checkpointActiveDownloads()
        retainDownloadsBeforeDisconnectCleanup()
        persistRetainedArtifacts()
    }

    /// Not while a download or installation runs or waits for confirmation:
    /// its files may be kept downloads.
    var canDeleteKeptDownloads: Bool {
        !isBusy && installationPhase != .awaitingConfirmation
    }

    /// Delete on the Install maps page: every kept download with its files.
    /// It touches nothing on the watch.
    func deleteKeptDownloads() {
        guard canDeleteKeptDownloads else { return }
        purgeExpiredRetainedArtifacts(now: .distantFuture)
        MapDownloadResumeStore.shared.purgeAll()
        keptDownloadStore?.removeAll()
        persistRetainedArtifacts()
    }

    var retainedWorkspaceRoots: Set<URL> {
        var roots = Set(retainedArtifacts.values.compactMap(\.artifact.workspaceRootURL))
        if let held = heldCustomMapImport { roots.formUnion(held.workspaceRoots) }
        return roots
    }

    /// A custom map import kept for the "Reconnect your device" wait after a
    /// stop before any write (`WatchReconnectWaitPolicy`). Without it the
    /// unplug the wait asks for would drop the imported file, so a custom map
    /// could never wait. It belongs to one physical watch, lives no longer
    /// than the wait, and comes back only for that watch after it was read
    /// again; the file is revalidated (size, SHA-256) before any write, like
    /// every import. It never touches the watch.
    private struct HeldCustomMapImport {
        let candidate: CustomMapImportCandidate
        let watchKey: String
        let expiresAt: Date
        /// The import's workspace as the candidate and as its validated
        /// artifact name it (the artifact's may end with a slash), so no
        /// cleanup path misses it.
        var workspaceRoots: Set<URL> {
            Set([candidate.workspaceRootURL] + [candidate.artifact.workspaceRootURL].compactMap { $0 })
        }
    }
    private var heldCustomMapImport: HeldCustomMapImport?
    nonisolated static let heldCustomMapImportLifetime: TimeInterval = WatchReconnectWait.timeout + 60

    /// Keeps the import of the stopped installation; called only when that
    /// installation stopped before any write and may wait for the watch.
    fileprivate func holdCustomMapImportForReconnect(_ candidate: CustomMapImportCandidate?,
                                                     packageIDs: Set<String>, watchKey: String?) {
        guard let candidate, packageIDs.contains(candidate.package.id), let watchKey else { return }
        releaseHeldCustomMapImport()
        heldCustomMapImport = HeldCustomMapImport(candidate: candidate, watchKey: watchKey,
            expiresAt: Date().addingTimeInterval(Self.heldCustomMapImportLifetime))
    }

    /// Whether the import of these packages is kept for this watch.
    func holdsCustomMapImport(for packageIDs: Set<String>, watchKey: String) -> Bool {
        guard let held = heldCustomMapImport, held.expiresAt > Date() else { return false }
        return held.watchKey == watchKey && packageIDs.contains(held.candidate.package.id)
    }

    /// The same watch is back and its maps were read again: the kept import
    /// is the selected custom map again, as the person confirmed it before.
    /// Returns false (and keeps nothing) for another watch, after the wait,
    /// or when the page has another import or no map list.
    @discardableResult
    func restoreHeldCustomMapImport(forWatchKey watchKey: String) -> Bool {
        guard let held = heldCustomMapImport, held.expiresAt > Date(), held.watchKey == watchKey,
              state == .scanned, result != nil, customMapImportCandidate == nil else {
            releaseHeldCustomMapImport()
            return false
        }
        heldCustomMapImport = nil
        customMapImportCandidate = held.candidate
        customMapImportState = .ready
        customMapImportErrorMessage = nil
        customMapImportAcknowledged = true
        appendCustomComparison(held.candidate.package)
        return true
    }

    /// The wait ended without continuing: the kept import is removed unless
    /// it is still the page's own import.
    func releaseHeldCustomMapImport() {
        guard let held = heldCustomMapImport else { return }
        heldCustomMapImport = nil
        let root = held.candidate.workspaceRootURL
        guard customMapImportCandidate?.workspaceRootURL != root else { return }
        try? MapAcquisitionWorkspace.cleanup(rootURL: root)
    }

    nonisolated static func retainsArtifactsForRetry(after failure: InstallationFailure?) -> Bool {
        guard let failure else { return true }
        // A source that failed validation is never reused.
        return ![.sourceArtifactInvalid, .sourceValidationFailed, .hashMismatch,
                 .sizeMismatch, .metadataMismatch].contains(failure)
    }

    fileprivate func retainArtifactsForRetry(_ sets: [String: [String: ValidatedMapArtifact]]) {
        purgeExpiredRetainedArtifacts()
        let expiresAt = Date().addingTimeInterval(Self.retainedArtifactLifetime)
        for artifact in sets.values.flatMap(\.values)
        where artifact.sourceKind == .provider && artifact.workspaceRootURL != nil {
            let key = RetainedArtifactKey(packageID: artifact.catalogPackageID, artifactID: artifact.artifactID)
            if let previous = retainedArtifacts[key]?.artifact.workspaceRootURL,
               previous != artifact.workspaceRootURL {
                retainedArtifacts[key] = nil
                if !retainedWorkspaceRoots.contains(previous) {
                    try? MapAcquisitionWorkspace.cleanup(rootURL: previous)
                }
            }
            retainedArtifacts[key] = (artifact, expiresAt)
        }
        persistRetainedArtifacts()
    }

    /// Downloads validated so far by the running download task, so a device
    /// that disappears during a long multi-map download does not lose the
    /// maps that already finished.
    private var validatedArtifactSetsInFlight: [String: [String: ValidatedMapArtifact]] = [:]
    /// The download task that owns `validatedArtifactSetsInFlight`; a
    /// cancelled older task never clears a newer task's downloads.
    private var validatedArtifactSetsInFlightOwner: UUID?

    private func recordValidatedArtifactSetsInFlight(_ sets: [String: [String: ValidatedMapArtifact]], owner: UUID) {
        guard validatedArtifactSetsInFlightOwner == owner else { return }
        validatedArtifactSetsInFlight = sets
    }

    /// Phases before any write of the current operation: a device that
    /// disappears now leaves the validated downloads usable for Try again.
    nonisolated static func keepsDownloadsAfterDisconnect(during phase: InstallationProcessPhase) -> Bool {
        switch phase {
        case .idle, .downloading, .preparing, .awaitingConfirmation: return true
        case .installing, .finishing, .completed, .failed: return false
        }
    }

    /// Keeps the validated downloads before a disconnect reset removes the
    /// operation's workspaces. A failed operation already decided on its own.
    private func retainDownloadsBeforeDisconnectCleanup() {
        guard Self.keepsDownloadsAfterDisconnect(during: installationPhase) else { return }
        var sets = validatedArtifactSetsInFlight
        for (packageID, artifacts) in validatedArtifactSets {
            sets[packageID, default: [:]].merge(artifacts) { _, current in current }
        }
        guard !sets.isEmpty else { return }
        retainArtifactsForRetry(sets)
    }

    /// Frees kept downloads, validated and partial, that the next operation
    /// does not use, when the Mac has too little space for it. Returns
    /// whether any were removed.
    fileprivate func freeKeptDownloads(notIn packageIDs: Set<String>) -> Bool {
        let artifacts = releaseRetainedArtifacts(notIn: packageIDs)
        let partials = MapDownloadResumeStore.shared.discardAll(notIn: packageIDs)
        return artifacts || partials
    }

    /// Frees retained downloads that the next operation does not use, when
    /// the Mac has too little space for it. Returns whether any were removed.
    fileprivate func releaseRetainedArtifacts(notIn packageIDs: Set<String>) -> Bool {
        let unused = retainedArtifacts.filter { !packageIDs.contains($0.key.packageID) }
        guard !unused.isEmpty else { return false }
        for key in unused.keys { retainedArtifacts[key] = nil }
        let stillRetained = retainedWorkspaceRoots
        for root in Set(unused.values.compactMap(\.artifact.workspaceRootURL)) where !stillRetained.contains(root) {
            try? MapAcquisitionWorkspace.cleanup(rootURL: root)
        }
        persistRetainedArtifacts()
        return true
    }

    fileprivate func hasRetainedArtifact(packageID: String, artifactID: String) -> Bool {
        retainedArtifacts[RetainedArtifactKey(packageID: packageID, artifactID: artifactID)] != nil
    }

    /// Volumes that hold downloads (temporary directory) and workspaces (Caches).
    nonisolated static var acquisitionStorageLocations: [URL] {
        [FileManager.default.temporaryDirectory]
            + (FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first.map { [$0] } ?? [])
    }

    fileprivate func takeRetainedArtifact(packageID: String, artifactID: String, version: MapVersion) -> ValidatedMapArtifact? {
        purgeExpiredRetainedArtifacts()
        let key = RetainedArtifactKey(packageID: packageID, artifactID: artifactID)
        guard let entry = retainedArtifacts.removeValue(forKey: key) else { return nil }
        let size = (try? FileManager.default.attributesOfItem(atPath: entry.artifact.localIMGURL.path)[.size]) as? NSNumber
        guard entry.artifact.version == version, size?.uint64Value == entry.artifact.installSizeBytes else {
            if let root = entry.artifact.workspaceRootURL, !retainedWorkspaceRoots.contains(root) {
                try? MapAcquisitionWorkspace.cleanup(rootURL: root)
            }
            persistRetainedArtifacts()
            return nil
        }
        // The record on disk stays until the operation ends, so a crash in
        // between does not lose the download.
        return entry.artifact
    }

    private func purgeExpiredRetainedArtifacts(now: Date = Date()) {
        let expired = retainedArtifacts.filter { $0.value.expiresAt <= now }
        guard !expired.isEmpty else { return }
        for key in expired.keys { retainedArtifacts[key] = nil }
        let stillRetained = retainedWorkspaceRoots
        for root in Set(expired.values.compactMap(\.artifact.workspaceRootURL)) where !stillRetained.contains(root) {
            try? MapAcquisitionWorkspace.cleanup(rootURL: root)
        }
        persistRetainedArtifacts()
    }

    /// Reports the "Reconnect your device" wait to the funnel. Telemetry only:
    /// it never changes the wait, the installation or the device.
    func recordReconnectWait(_ outcome: AppFunnelReconnectWaitOutcome) {
        funnel?.recordReconnectWait(outcome)
    }

    /// Removes every retained artifact and partial download.
    func purgeRetainedArtifacts() {
        releaseHeldCustomMapImport()
        purgeExpiredRetainedArtifacts(now: .distantFuture)
        MapDownloadResumeStore.shared.purgeAll()
    }

    var isInstalling: Bool {
        state == .installing
    }

    /// True while any map lifecycle work owns the workflow, including the
    /// catalog/inventory phase before a native session is opened. Eject must
    /// remain unavailable for the whole operation, not only during transfer.
    var isBusy: Bool {
        if customMapImportState == .validating {
            return true
        }

        switch state {
        case .loadingCatalog, .scanning, .acquiringArtifact,
             .preparingInstallation, .installing:
            return true
        case .idle, .scanned, .failed:
            return false
        }
    }

    var isPreparingInstallation: Bool {
        state == .preparingInstallation
    }

    fileprivate func receiveAcquisitionState(_ state: MapAcquisitionState) {
        if state == .validatingDownload, acquisitionState == .downloading, let progress = acquisitionProgress {
            // The transfer's own measured rate, independent of resumed bytes.
            downloadSpeedHistory.record(bytesPerSecond: progress.bytesPerSecond,
                                        downloadedBytes: progress.bytesDownloaded)
            recentDownloadBytesPerSecond = downloadSpeedHistory.recentBytesPerSecond()
        }
        if state != .downloading { resetTimeRemaining() }
        acquisitionState = state
        installationPhaseProgressIsMeasured = false

        switch state {
        case .resolvingPackage:
            installationPhase = .preparing
            installationPhaseProgress = 0
        case .downloading:
            installationPhase = .downloading
            installationPhaseProgress = nil
        case .validatingDownload:
            installationPhase = .preparing
            installationPhaseProgress = 0.2
        case .extracting:
            installationPhase = .preparing
            installationPhaseProgress = 0.4
        case .inspectingIMG:
            installationPhase = .preparing
            installationPhaseProgress = 0.6
        case .validatingIdentity:
            installationPhase = .preparing
            installationPhaseProgress = 0.75
        case .hashing:
            installationPhase = .preparing
            installationPhaseProgress = 0.9
        case .validated:
            installationPhase = .preparing
            installationPhaseProgress = 1
        case .failed:
            installationPhase = .failed
            installationPhaseProgress = nil
        case .idle:
            break
        }
    }

    fileprivate func receiveDownloadProgress(_ progress: MapDownloadProgress) {
        guard installationPhase != .completed, installationPhase != .failed else { return }
        downloadTimeRemaining = installationPhase == .downloading
            ? downloadTimeEstimator.update(completed: Double(progress.bytesDownloaded),
                                           total: Double(progress.totalBytes))
            : nil
        acquisitionProgress = progress
    }

    private func resetTimeRemaining() {
        downloadTimeEstimator.reset()
        installTimeEstimator.reset()
        finishingTimeEstimator.reset()
        downloadTimeRemaining = nil
        installTimeRemaining = nil
        finishingTimeRemaining = nil
    }

    fileprivate func receiveInstallationProgress(_ progress: TransferProgress) {
        // A throttled value flushed after the end must not replace the final totals.
        guard installationPhase != .completed, installationPhase != .failed else { return }
        let updatedProgress = TransferProgress(
            bytesTransferred: progress.bytesTransferred,
            totalBytes: progress.totalBytes,
            bytesPerSecond: installationSpeedEstimator.update(bytes: progress.bytesTransferred)
        )
        if installationPhase == .finishing {
            finishingTimeRemaining = finishingTimeEstimator.update(
                completed: Double(progress.bytesTransferred), total: Double(progress.totalBytes))
            finishingTransferProgress = updatedProgress
            if progress.totalBytes > 0 {
                let readBackFraction = progress.fractionCompleted
                let readBackProgress = 0.05 + (readBackFraction * 0.20)
                installationPhaseProgress = max(
                    installationPhaseProgress ?? 0.05,
                    min(0.25, readBackProgress)
                )
                installationPhaseProgressIsMeasured = true
            }
        } else {
            installTimeRemaining = installationPhase == .installing
                ? installTimeEstimator.update(completed: Double(progress.bytesTransferred),
                                              total: Double(progress.totalBytes))
                : nil
            installationProgress = updatedProgress
        }
    }

    fileprivate func receiveInstallationPhase(_ phase: InstallationProcessPhase) {
        if phase != installationPhase { resetTimeRemaining() }
        installationPhase = phase
        installationPhaseProgressIsMeasured = false

        switch phase {
        case .preparing:
            installationPhaseProgress = 0
        case .finishing:
            installationPhaseProgress = 0
            finishingTransferProgress = nil
            installationSpeedEstimator.reset()
        case .completed:
            installationPhaseProgress = 1
            finishingTransferProgress = nil
        default:
            installationPhaseProgress = nil
            if phase != .finishing {
                finishingTransferProgress = nil
            }
        }
    }

    fileprivate func receiveInstallationPhaseProgress(
        _ phase: InstallationProcessPhase,
        progress: Double
    ) {
        guard installationPhase == phase else {
            return
        }

        installationPhaseProgress = min(1, max(0, progress))
        installationPhaseProgressIsMeasured = true
    }

    /// Starts a catalog-driven installation. One or more selected maps are
    /// downloaded and validated first; device writes then run sequentially in
    /// one guarded operation. No second map is written if its own validation
    /// or preflight fails.
    func beginInstallation(plan: InstallationPlan, operationId: UUID = UUID()) {
        guard deviceInstallationAuthorization.canInstall,
              currentIdentity.map({ deviceInstallationAuthorization.matches(identity: $0) }) == true else {
            installationErrorMessage = deviceInstallationAuthorization.userMessage
                ?? "Map installation is not available for this device in Terento."
            installationPhase = .failed
            funnel?.recordInstallBlocked(.authorization)
            return
        }
        guard state == .scanned,
              installationPhase == .idle,
              plan.canContinue,
              customMapImportReadyForInstallation,
              !plan.installItems.isEmpty else {
            return
        }

        evidenceController?.resetLatestDeliveryStatus()
        operationDiagnostics = currentIdentity.flatMap { identity in
            evidenceController.map { controller in
                InstallationOperationDiagnostics(operationID: operationId, identity: identity,
                    plan: plan, controller: controller)
            }
        }
        let selectedPackages = plan.installItems.map(\.package)
        let existingMaps = (result?.scan.installedMaps ?? []) + (result?.scan.otherMaps ?? [])
        let existingFiles = result?.scan.files ?? []
        let installedTypeConflict = selectedPackages.first(where: { package in
            existingMaps.contains { BBBikeProviderAdapter.conflicts(package, provider: $0.provider, region: $0.region) }
                || existingFiles.contains { BBBikeProviderAdapter.conflicts(package, filename: $0.filename) }
        })
        let osmapaConflict = selectedPackages.lazy.compactMap { package in
            OSMapaProviderAdapter.installedConflict(for: package, installedMaps: existingMaps, inspectedFiles: existingFiles)
                .map { OSMapaProviderAdapter.installedConflictMessage(for: package, conflict: $0) }
        }.first ?? OSMapaProviderAdapter.selectionConflictReason(selectedPackages)
            ?? selectedPackages.lazy.compactMap { package in
                TMZProviderAdapter.installedConflict(for: package, installedMaps: existingMaps, inspectedFiles: existingFiles)
                    .map { TMZProviderAdapter.installedConflictMessage(for: package, conflict: $0) }
            }.first ?? TMZProviderAdapter.selectionConflictReason(selectedPackages)
        if BBBikeProviderAdapter.selectionConflicts(selectedPackages) || installedTypeConflict != nil || osmapaConflict != nil {
            installationErrorMessage = installedTypeConflict.map { BBBikeProviderAdapter.typeConflictMessage(for: $0, installedMaps: existingMaps, inspectedFiles: existingFiles) }
                ?? osmapaConflict ?? BBBikeProviderAdapter.coexistenceReason
            installationPhase = .failed
            state = .failed
            operationDiagnostics?.failed(index: 0, stage: .preflight, failure: .existingMapConflict)
            funnel?.recordInstallBlocked(.other)
            return
        }
        installationAuthorizationGranted = true
        stoppedBeforeWriteForWatchReconnect = false
        mapStatisticsOperationID = operationId
        diagnosticInstallationIdentity = currentIdentity
        mapStatisticsEvents = []
        selectedInstallationPlan = plan
        selectedPreflight = nil
        installationResult = nil
        installationBatchResults = []
        packageInstallationOutcomes = []
        evidenceFailureStage = nil
        evidenceFailureContext = nil
        evidenceOriginalFailureContext = nil
        evidenceFailure = nil
        evidenceNativeFailureCode = nil
        evidencePrimaryFailureMapIndex = nil
        installationFailureAcquisitionError = nil
        TerentoDiagnosticLog.recordInstallationStarted(
            maps: plan.installItems.map(\.package)
        )
        let preflightIdentity = currentIdentity
        guard let identity = preflightIdentity,
              identity.localHardwareIdentifier?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false else {
            evidenceFailureStage = .preflight
            evidenceFailure = .stableWatchIdentityUnavailable
            if let identity = preflightIdentity,
               identity.garminDeviceXMLStatus == .ambiguous
                || identity.garminDeviceXMLStatus == .oversized
                || identity.garminDeviceXMLStatus == .readFailed {
                evidenceNativeFailureCode = .garminDeviceXMLInvalid
            } else {
                evidenceNativeFailureCode = .stableWatchIdentityUnavailable
            }
            installationErrorMessage = InstallationFailure.stableWatchIdentityUnavailable.userLabel
            installationPhase = .failed
            installationPhaseProgress = nil
            state = .failed
            // No device write was reached: the map stream records no
            // INSTALL_FAILED result (STATISTICS_CONTRACT pre-install rule).
            operationDiagnostics?.failed(index: 0, stage: .preflight,
                failure: evidenceFailure, native: evidenceNativeFailureCode)
            funnel?.recordInstallBlocked(.localCapability)
            recordInstallationFailure(installationErrorMessage)
            discardCustomMapImport()
            return
        }
        guard validateAcquisitionTarget() else { return }
        guard manifestIsUsableBeforeInstall(identity: identity) else { return }
        prepareInstallationArtifacts()
    }

    /// Fails before any download or write when the local ownership record for
    /// this watch cannot be read; the record is set aside so a retry starts a
    /// fresh one. Ownership of earlier maps then falls back to the external
    /// (unowned) lifecycle, which never widens removal or update authority.
    private func manifestIsUsableBeforeInstall(identity: DeviceIdentity) -> Bool {
        // An unreadable failed-install record only loses recovery candidates
        // (never widens authority), so it is set aside (and logged), not fatal.
        _ = try? LocalTerentoFailedInstallRecoveryStore().quarantineUnreadableRecovery()
        let store = LocalTerentoManifestStore()
        let message: String
        do {
            guard let quarantined = try store.quarantineUnreadableManifest(deviceKey: identity.localManifestDeviceKey) else {
                return true
            }
            message = "Terento couldn't read its record of maps on this device, so it set the record aside. Nothing was written. Install the map again."
            recordInstallationFailure(message, technicalError: "Unreadable local manifest quarantined as \(quarantined.lastPathComponent)")
        } catch {
            message = "Terento couldn't read its record of maps on this device. Nothing was written."
            recordInstallationFailure(message, technicalError: String(reflecting: error))
        }
        installationErrorMessage = message
        installationPhase = .failed
        installationPhaseProgress = nil
        state = .failed
        discardCustomMapImport()
        return false
    }

    private func validateAcquisitionTarget() -> Bool {
        do {
            guard let identity = currentIdentity, let inventory = result else {
                throw MapTargetResolutionError.missingRoot
            }
            _ = try Self.resolveWriteProfile(identity: identity, files: inventory.deviceFiles)
            return true
        } catch {
            evidenceFailureStage = .preflight
            evidenceFailure = .unknownInstallTarget
            evidenceNativeFailureCode = nil
            installationErrorMessage = MapTargetResolutionError.missingRoot.localizedDescription
            installationPhase = .failed
            state = .failed
            operationDiagnostics?.failed(index: 0, stage: .preflight, failure: .unknownInstallTarget)
            funnel?.recordInstallBlocked(.localCapability)
            recordInstallationFailure(installationErrorMessage)
            return false
        }
    }

    nonisolated private static func resolveWriteProfile(identity: DeviceIdentity, files: [DeviceFile]) throws -> ResolvedMapWriteProfile {
        do { return try ResolvedMapWriteProfile.resolve(identity: identity, files: files) }
        catch let reason as MapTargetResolutionError {
            FinishingTrace.event("target_resolution", "target_reason=\(reason.rawValue)")
            throw reason
        }
    }

    private func prepareInstallationArtifacts() {
        guard deviceInstallationAuthorization.canInstall,
              let authorizationIdentity = currentIdentity,
              deviceInstallationAuthorization.matches(identity: authorizationIdentity),
              state == .scanned,
              let plan = selectedInstallationPlan,
              plan.canContinue,
              customMapImportReadyForInstallation else {
            return
        }

        state = .acquiringArtifact
        resetTimeRemaining()
        installationPhase = .preparing
        installationPhaseProgress = 0
        acquisitionState = .resolvingPackage
        acquisitionProgress = MapDownloadProgress(
            bytesDownloaded: 0,
            totalBytes: plan.selectedPackagePlans
                .flatMap(\.artifactPlan.selectedArtifacts)
                .compactMap { $0.downloadSizeBytes ?? $0.sizeBytes }
                .reduce(0, +),
            bytesPerSecond: 0
        )
        acquisitionErrorMessage = nil
        validatedArtifacts = [:]
        installationResult = nil
        installationErrorMessage = nil

        let installPackageIDs = Set(plan.installItems.map { $0.package.id })
        let packagePlans = plan.selectedPackagePlans.filter {
            installPackageIDs.contains($0.item.package.id)
        }
        let acquirer = MapPackageAcquirer(
            availabilityCheck: { try await MapCatalogLoader().validateCurrentAvailability(package: $0) },
            providerHealthChecker: FoundationMapProviderHealthChecker()
        )
        // Only artifacts that must be downloaded need Mac storage; retained
        // ones are already on disk.
        let downloadBytes = packagePlans.reduce(UInt64(0)) { total, packagePlan in
            guard packagePlan.item.package.sourceKind == .provider else { return total }
            return packagePlan.artifactPlan.selectedArtifacts.reduce(total) { subtotal, artifact in
                hasRetainedArtifact(packageID: packagePlan.item.package.id, artifactID: artifact.id)
                    ? subtotal
                    : subtotal + (artifact.downloadSizeBytes ?? artifact.sizeBytes ?? 0)
            }
        }
        let customAcquirer = CustomMapSourceAcquirer()
        let customCandidate = customMapImportCandidate
        let authorizationClient = installationAuthorizationClient
        activeTask?.cancel()
        // A new run: whatever an earlier run still relays is dropped.
        acquisitionRunGeneration &+= 1
        let stateRelay = MapEngineAcquisitionRelay(engine: self, generation: acquisitionRunGeneration)
        let progressRelay = MapEngineDownloadProgressRelay(engine: self, generation: acquisitionRunGeneration)
        let diagnostics = operationDiagnostics
        let inFlightOwner = UUID()
        validatedArtifactSetsInFlight = [:]
        validatedArtifactSetsInFlightOwner = inFlightOwner
        keptDownloadStore?.protect(packageIDs: installPackageIDs)
        activeTask = Task { [weak self] in
            var artifactSets: [String: [String: ValidatedMapArtifact]] = [:]
            var handedOff = false
            var retainForRetry = false
            defer {
                self?.recordValidatedArtifactSetsInFlight([:], owner: inFlightOwner)
                if !handedOff {
                    if retainForRetry, !Task.isCancelled {
                        self?.retainArtifactsForRetry(artifactSets)
                    }
                    var roots = Self.workspaceRoots(artifactSets)
                    if let root = customCandidate?.workspaceRootURL { roots.insert(root) }
                    let retained = self?.retainedWorkspaceRoots ?? []
                    Self.cleanupAcquisitionWorkspaces(at: roots.subtracting(retained))
                    self?.releaseAcquisitionWorkspaces(at: roots)
                    self?.persistRetainedArtifacts()
                }
            }
            var activePackageIndex = 0
            do {
                do {
                    try MacStorageCheck.preflight(
                        downloadBytes: downloadBytes,
                        locations: Self.acquisitionStorageLocations
                    )
                } catch MapAcquisitionError.insufficientMacStorage(_)
                    where self?.freeKeptDownloads(notIn: installPackageIDs) == true {
                    // Kept downloads of other maps make room before the
                    // person is told to free space.
                    try MacStorageCheck.preflight(
                        downloadBytes: downloadBytes,
                        locations: Self.acquisitionStorageLocations
                    )
                }
                try await InstallationAuthorizationAcquisitionGate.run(
                    identity: authorizationIdentity,
                    client: authorizationClient,
                    onAuthorized: { [weak self] authorization in
                        self?.setInstallationAuthorization(authorization)
                        self?.freshInstallationAuthorization = FreshInstallationAuthorization(
                            identity: authorizationIdentity, state: authorization)
                    }
                ) {
                    for (index, packagePlan) in packagePlans.enumerated() {
                        let package = packagePlan.item.package
                        activePackageIndex = index
                        try Task.checkCancellation()
                        for selectedArtifact in packagePlan.artifactPlan.selectedArtifacts {
                            let artifact: ValidatedMapArtifact
                            if package.sourceKind == .custom {
                                guard selectedArtifact.kind == .main,
                                      let customCandidate,
                                      customCandidate.package.id == package.id else {
                                    throw MapAcquisitionError.invalidPackage(
                                        "The selected custom map is no longer available."
                                    )
                                }
                                stateRelay.send(.validatingDownload)
                                artifact = try await CancellableDetached.run(priority: .userInitiated) {
                                    try customAcquirer.revalidate(customCandidate)
                                }
                                stateRelay.send(.inspectingIMG)
                                stateRelay.send(.hashing)
                                stateRelay.send(.validated)
                            } else if let retained = self?.takeRetainedArtifact(
                                packageID: package.id, artifactID: selectedArtifact.id, version: package.version
                            ) {
                                // Kept after a failure in which nothing was written.
                                // Availability is rechecked now; identity, size and
                                // SHA-256 are revalidated before any write.
                                artifactSets[package.id, default: [:]][selectedArtifact.id] = retained
                                stateRelay.send(.validatingDownload)
                                try await MapCatalogLoader().validateCurrentAvailability(package: package)
                                stateRelay.send(.validated)
                                artifact = retained
                            } else {
                                let start = MapStatisticsEvent(operationId: self?.mapStatisticsOperationID ?? UUID(),
                                    package: package, eventType: .downloadStarted, outcome: .unknown,
                                    acquisitionId: UUID(), acquisitionPurpose: .install, componentKind: selectedArtifact.kind,
                                    mapResultIndex: index)
                                let statistics = self?.statisticsController
                                let downloadStart: @Sendable () async -> Void = { [weak self] in
                                    guard let self else { return }
                                    await MainActor.run {
                                        self.activeAcquisition = start
                                        statistics?.record(start.phase(.downloadStarted))
                                    }
                                }
                                do {
                                    artifact = try await CancellableDetached.run(priority: .userInitiated) {
                                        try await acquirer.acquire(
                                            package: package,
                                            artifact: selectedArtifact,
                                            canonicalRegion: package.canonicalRegionId,
                                            onDownloadStart: downloadStart,
                                            onStateChange: { state in
                                                stateRelay.send(state)
                                                if state == .validatingDownload {
                                                    // Durable and ordered before the terminal.
                                                    statistics?.recordFromAnyContext(start.phase(.downloadProcessing))
                                                }
                                            },
                                            onDownloadProgress: { progress in progressRelay.send(progress) }
                                        )
                                    }
                                    try Task.checkCancellation()
                                    statistics?.record(start.phase(.downloadSucceeded))
                                } catch {
                                    if self?.activeAcquisition?.acquisitionId == start.acquisitionId {
                                        statistics?.record(start.phase(Task.isCancelled || error is CancellationError ? .downloadCancelled : .downloadFailed,
                                                                       failureReason: MapDownloadFailureReason(error).rawValue))
                                        self?.activeAcquisition = nil
                                    }
                                    throw error
                                }
                                if self?.activeAcquisition?.acquisitionId == start.acquisitionId {
                                    self?.activeAcquisition = nil
                                }
                            }
                            artifactSets[package.id, default: [:]][selectedArtifact.id] = artifact
                            self?.recordValidatedArtifactSetsInFlight(artifactSets, owner: inFlightOwner)
                        }
                    }
                }

                guard !Task.isCancelled, self != nil else { return }
                handedOff = true
                self?.validatedArtifactSets = artifactSets
                self?.validatedArtifacts = Dictionary(uniqueKeysWithValues: packagePlans.compactMap { packagePlan in
                    guard let mainArtifact = packagePlan.artifactPlan.mainArtifact,
                          let validated = artifactSets[packagePlan.item.package.id]?[mainArtifact.id] else {
                        return nil
                    }
                    return (packagePlan.item.package.id, validated)
                })
                self?.acquisitionState = .validated
                self?.state = .scanned
                Task { @MainActor [weak self] in
                    self?.prepareInstallationConfirmation()
                }
            } catch let authorizationError as InstallationAuthorizationAcquisitionError {
                guard !Task.isCancelled, let self else { return }
                retainForRetry = authorizationError.authorization.blockReason?.isRetryable == true
                self.funnel?.recordInstallBlocked(.authorization)
                self.setInstallationAuthorization(authorizationError.authorization)
                self.freshInstallationAuthorization = FreshInstallationAuthorization(
                    identity: authorizationIdentity, state: authorizationError.authorization)
                let userMessage = DeviceAuthorizationPresentation(authorizationError.authorization).reviewReason
                    ?? "Terento could not verify this device's installation authorization right now."
                self.acquisitionState = .failed
                self.acquisitionErrorMessage = userMessage
                self.installationErrorMessage = userMessage
                self.installationPhase = .idle
                self.installationPhaseProgress = nil
                self.state = .scanned
                return
            } catch {
                let known = (error as? MapAcquisitionError).map(Self.evidenceDiagnostic)
                diagnostics?.failed(index: activePackageIndex, stage: known?.stage ?? .download,
                    failure: known?.failure ?? (error is URLError ? .downloadFailed : nil),
                    cancelled: Task.isCancelled || error is CancellationError)
                guard !Task.isCancelled else { return }
                // Provider download errors are acquisition facts, not install
                // blocks; only availability/catalog and Mac workspace refusals are.
                if case .acquisitionWithheld = error as? MapAcquisitionError {
                    self?.funnel?.recordInstallBlocked(AppFunnelInstallBlockedReason.forAcquisition(error))
                } else if case .workspaceFailed = error as? MapAcquisitionError {
                    self?.funnel?.recordInstallBlocked(.macStorage)
                }
                self?.evidencePrimaryFailureMapIndex = activePackageIndex
                self?.installationFailureAcquisitionError = error as? MapAcquisitionError
                if let acquisitionError = error as? MapAcquisitionError {
                    let diagnostic = Self.evidenceDiagnostic(for: acquisitionError)
                    self?.evidenceFailureStage = diagnostic.stage
                    self?.evidenceFailure = diagnostic.failure
                } else {
                    self?.evidenceFailureStage = .download
                    self?.evidenceFailure = .downloadFailed
                }
                self?.acquisitionState = .failed
                let userMessage = (error as? MapAcquisitionError)?.userMessage
                    ?? (error as? MapTargetResolutionError)?.errorDescription
                    ?? UserFacingErrorMessage.forInstallation(error)
                self?.acquisitionErrorMessage = userMessage
                self?.installationErrorMessage = userMessage
                self?.installationPhase = .failed
                self?.state = .failed
                retainForRetry = Self.retainsArtifactsForRetry(after: self?.evidenceFailure)
                self?.recordInstallationFailure(
                    error.localizedDescription,
                    technicalError: String(reflecting: error)
                )
            }
        }
    }

    /// Runs a no-write preflight for every selected package. The actual device
    /// write is reachable only after all selected packages pass this phase.
    private func prepareInstallationConfirmation() {
        guard deviceInstallationAuthorization.canInstall,
              currentIdentity.map({ deviceInstallationAuthorization.matches(identity: $0) }) == true,
              let plan = selectedInstallationPlan,
              let inventory = result,
              let identity = currentIdentity,
              let availableStorage = currentAvailableStorage,
              !validatedArtifactSets.isEmpty else {
            return
        }

        state = .preparingInstallation
        installationPhase = .preparing
        installationPhaseProgress = 0
        installationErrorMessage = nil
        let artifacts = validatedArtifactSets
        let installPackageIDs = Set(plan.installItems.map { $0.package.id })
        let packagePlans = plan.selectedPackagePlans.filter {
            installPackageIDs.contains($0.item.package.id)
        }
        let profile = DeviceInstallProfileRegistry.local.profile(
            for: identity,
            deviceFiles: inventory.deviceFiles
        )
        let coordinator = MapInstallationCoordinator.live()
        #if TERENTO_TESTING
        let runPreflight = preflightRunForTesting ?? { coordinator.run($0) }
        #else
        let runPreflight: @Sendable (MapInstallationRequest) -> MapInstallationResult = { coordinator.run($0) }
        #endif
        let installationAuthorization = deviceInstallationAuthorization
        let activeMapIndex = InstallationMapIndexState()
        activeTask?.cancel()
        let diagnostics = operationDiagnostics
        activeTask = Task { [weak self] in
            var handedOff = false
            var retainForRetry = false
            defer {
                if !handedOff {
                    if retainForRetry, !Task.isCancelled {
                        self?.retainArtifactsForRetry(artifacts)
                    }
                    let roots = Self.workspaceRoots(artifacts)
                    let retained = self?.retainedWorkspaceRoots ?? []
                    Self.cleanupAcquisitionWorkspaces(at: roots.subtracting(retained))
                    self?.releaseAcquisitionWorkspaces(at: roots)
                    self?.persistRetainedArtifacts()
                }
            }
            do {
                let results = try await CancellableDetached.run(priority: .userInitiated) {
                    var results: [MapInstallationResult] = []
                    var shouldStop = false
                    for (index, packagePlan) in packagePlans.enumerated() {
                        activeMapIndex.set(index)
                        let item = packagePlan.item
                        for selectedArtifact in packagePlan.artifactPlan.selectedArtifacts {
                            guard let artifact = artifacts[item.package.id]?[selectedArtifact.id],
                              let comparison = inventory.comparisons.first(where: {
                                  $0.catalogMap.id == item.package.id
                              }) else {
                                throw MapAcquisitionError.invalidPackage(
                                    "The validated source for the selected map is unavailable."
                                )
                            }

                            let request = MapInstallationRequest(
                                identity: identity,
                                selectedMap: comparison.catalogMap,
                                comparison: comparison,
                                installedMaps: inventory.scan.installedMaps,
                                inspectedFiles: inventory.scan.files,
                                beforeDeviceFiles: inventory.deviceFiles,
                                availableStorage: availableStorage,
                                profile: profile,
                                artifact: artifact,
                                userConfirmed: false,
                                installationAuthorization: installationAuthorization
                            )
                            let result = runPreflight(request)
                            diagnostics?.record(result, packageID: item.package.id, artifactID: selectedArtifact.id)
                            results.append(result)
                            guard result.status == .confirmationRequired else {
                                shouldStop = true
                                break
                            }
                        }
                        if shouldStop { break }
                    }
                    return results
                }

                guard !Task.isCancelled, let first = results.first else { return }
                let expectedComponentCount = packagePlans.reduce(0) {
                    $0 + $1.artifactPlan.selectedArtifacts.count
                }
                let allReady = results.count == expectedComponentCount
                    && results.allSatisfy { $0.status == .confirmationRequired }
                let finalResult = allReady ? first : (results.last ?? first)
                self?.installationResult = finalResult
                self?.evidenceFailureContext = finalResult.failureContext
                self?.evidenceOriginalFailureContext = finalResult.originalFailureContext
                self?.selectedPreflight = first.preflight
                self?.installationProgress = TransferProgress(
                    bytesTransferred: 0,
                    totalBytes: artifacts.values
                        .flatMap(\.values)
                        .reduce(UInt64(0)) { $0 + $1.installSizeBytes }
                )
                var batchResults: [MapInstallationResult] = []
                var resultCursor = 0
                for packagePlan in packagePlans {
                    let componentCount = packagePlan.artifactPlan.selectedArtifacts.count
                    guard resultCursor < results.count else { break }
                    let end = min(results.count, resultCursor + componentCount)
                    batchResults.append(results[resultCursor])
                    resultCursor = end
                }
                self?.installationBatchResults = batchResults
                self?.installationErrorMessage = finalResult.failure?.userLabel
                self?.installationPhase = allReady ? .awaitingConfirmation : .failed
                self?.installationPhaseProgress = allReady ? 1 : nil
                self?.state = .scanned

                if !allReady {
                    // Preflight never writes, so it creates no INSTALL_FAILED map result.
                    self?.funnel?.recordInstallBlocked(AppFunnelInstallBlockedReason.forPreflight(finalResult.failure))
                    let failureIndex = activeMapIndex.value
                    self?.evidencePrimaryFailureMapIndex = failureIndex
                    self?.evidenceFailureStage = InstallationFailureStageResolver.stage(
                        for: finalResult.failure, context: finalResult.failureContext,
                        writeStarted: finalResult.diagnostics.writeStarted)
                    self?.evidenceFailure = finalResult.failure
                    retainForRetry = Self.retainsArtifactsForRetry(after: finalResult.failure)
                    self?.recordInstallationFailure(finalResult.failure?.userLabel)
                }

                handedOff = allReady && !Task.isCancelled && self != nil
                let shouldContinue = InstallationFlowPresentation.shouldContinueAfterPreflight(
                    userAuthorized: self?.installationAuthorizationGranted == true,
                    preflightSucceeded: allReady
                )
                if shouldContinue {
                    Task { @MainActor [weak self] in
                        self?.installSelectedMaps()
                    }
                }
            } catch let thrownError {
                let error = Self.addingConflictingApps(to: thrownError)
                let known = (error as? MapAcquisitionError).map(Self.evidenceDiagnostic)
                let readFailure = Self.readFailureDiagnostic(error)
                self?.retainReadFailureContext(error)
                diagnostics?.failed(index: activeMapIndex.value, stage: known?.stage ?? .preflight,
                    failure: readFailure?.failure ?? known?.failure,
                    native: readFailure?.native,
                    cancelled: Self.isObservedCancellation(error),
                    context: readFailure?.context)
                guard !Task.isCancelled else { return }
                // A preflight failure is before the device write boundary.
                self?.funnel?.recordInstallBlocked(error is MapTargetResolutionError ? .localCapability : .other)
                let failureIndex = activeMapIndex.value
                self?.evidencePrimaryFailureMapIndex = failureIndex
                if let acquisitionError = error as? MapAcquisitionError {
                    let diagnostic = Self.evidenceDiagnostic(for: acquisitionError)
                    self?.evidenceFailureStage = diagnostic.stage
                    self?.evidenceFailure = diagnostic.failure
                } else {
                    self?.evidenceFailureStage = .preflight
                    self?.evidenceFailure = readFailure?.failure
                }
                self?.evidenceNativeFailureCode = readFailure?.native
                self?.installationErrorMessage = (error as? MapTargetResolutionError)?.errorDescription
                    ?? Self.watchBusyMessage(readFailure)
                    ?? Self.watchNotVisibleMessage(readFailure)
                    ?? readFailure?.failure.userLabel
                    ?? (error as? MapAcquisitionError)?.userMessage
                    ?? UserFacingErrorMessage.forInstallation(error)
                self?.installationPhase = .failed
                self?.installationPhaseProgress = nil
                self?.state = .failed
                self?.recordInstallationFailure(
                    error.localizedDescription,
                    technicalError: String(reflecting: error)
                )
            }
        }
    }

    /// Re-reads the device before each selected map write and executes the
    /// shared coordinator sequentially. A successful batch refreshes the
    /// catalog-backed inventory so Install and Manage show the same state.
    func installSelectedMaps() {
        guard deviceInstallationAuthorization.canInstall,
              currentIdentity.map({ deviceInstallationAuthorization.matches(identity: $0) }) == true,
              let plan = selectedInstallationPlan else {
            installationErrorMessage = deviceInstallationAuthorization.userMessage
                ?? "Map installation is not available for this device in Terento."
            return
        }
        let installPackageIDs = Set(plan.installItems.map { $0.package.id })
        guard installationResult?.status == .confirmationRequired,
              validatedArtifactSets.count == installPackageIDs.count,
              state != .installing else {
            return
        }

        deviceMapsMayHaveChanged = true
        state = .installing
        installationBatchResults = []
        installationPhase = .preparing
        installationPhaseProgress = nil
        installationSpeedEstimator.reset()
        installationProgress = TransferProgress(
            bytesTransferred: 0,
            totalBytes: validatedArtifactSets.values
                .flatMap { $0.values }
                .reduce(UInt64(0)) { $0 + $1.installSizeBytes }
        )
        installationErrorMessage = nil

        let operationGate = self.operationGate
        let artifacts = validatedArtifactSets
        let packagePlans = plan.selectedPackagePlans.filter {
            installPackageIDs.contains($0.item.package.id)
        }
        let sessionIdentity = currentIdentity
        let customPackages = plan.installItems
            .map(\.package)
            .filter { $0.sourceKind == .custom }
        let customCandidate = customMapImportCandidate
        let customPackageIDs = Set(customPackages.map(\.id))
        let watchKey = sessionIdentity?.physicalManifestDeviceKey
        let catalog = loadedCatalog
        let authorizationClient = installationAuthorizationClient
        let progressRelay = MapEngineProgressRelay(engine: self)
        let phaseRelay = MapEnginePhaseRelay(engine: self)
        let phaseProgressRelay = MapEnginePhaseProgressRelay(engine: self)
        let activeMapIndex = InstallationMapIndexState()
        let componentLog = InstallationComponentLog()
        activeTask?.cancel()
        let diagnostics = operationDiagnostics
        activeTask = Task { [weak self] in
            var retainForRetry = false
            defer {
                if retainForRetry, !Task.isCancelled {
                    self?.retainArtifactsForRetry(artifacts)
                }
                let roots = Self.workspaceRoots(artifacts)
                let retained = self?.retainedWorkspaceRoots ?? []
                Self.cleanupAcquisitionWorkspaces(at: roots.subtracting(retained))
                self?.releaseAcquisitionWorkspaces(at: roots)
                self?.persistRetainedArtifacts()
            }
            do {
                guard let catalog else {
                    throw MapAcquisitionError.invalidPackage("The selected map catalog is unavailable.")
                }

                let batch = try await CancellableDetached.run(priority: .userInitiated) {
                    let lease = try await operationGate.beginLifecycleAsync()
                    defer { operationGate.endLifecycle(lease) }

                    var componentResults: [MapInstallationResult] = []
                    var packageOutcomes: [MapPackageInstallationOutcome] = []
                    var shouldStopBatch = false
                    for (index, packagePlan) in packagePlans.enumerated() {
                        activeMapIndex.set(index)
                        var packageComponents: [MapInstallationComponentOutcome] = []
                        var packageResults: [MapInstallationResult] = []
                        for selectedArtifact in packagePlan.artifactPlan.selectedArtifacts {
                            guard let artifact = artifacts[packagePlan.item.package.id]?[selectedArtifact.id] else {
                                throw MapAcquisitionError.invalidPackage(
                                    "The validated source for the selected map is unavailable."
                                )
                            }

                            let lifecycleReader = MTPTransport(
                                operationGate: operationGate,
                                lifecycleLease: lease
                            )
                            let component = InstallationFailureContext.ComponentKind(rawValue: selectedArtifact.kind.rawValue)
                            let snapshot = try await Self.readInitialSnapshot(componentKind: component) {
                                try lifecycleReader.readSnapshot()
                            }
                            let identity = CompatibilityEngine().evaluate(snapshot: snapshot).identity
                            let inventory = try Self.readAtInstallationBoundary(.initialInventory,
                                lastSuccessfulBoundary: .initialSnapshot, componentKind: component) {
                              try MapInventoryEngine(
                                reader: UnresponsiveWatchReadGuard(reader: lifecycleReader),
                                catalog: catalog,
                                ownershipRecords: Self.loadOwnershipRecords(
                                    forDeviceKeys: Self.manifestDeviceKeys(for: [sessionIdentity, identity]),
                                    recoveryIdentities: [sessionIdentity, identity]
                                ),
                                additionalPackages: customPackages
                              ).scan()
                            }
                            guard let comparison = inventory.comparisons.first(where: {
                                $0.catalogMap.id == packagePlan.item.package.id
                            }) else {
                                throw MapAcquisitionError.invalidPackage(
                                    "The selected catalog entry is unavailable."
                                )
                            }

                            let liveAuthorization = await authorizationClient.resolve(identity: identity)
                            let resolved = try Self.resolveWriteProfile(identity: identity, files: inventory.deviceFiles)
                            let installProfile = resolved.installProfile
                            let operationProfile = resolved.operationProfile

                            let request = MapInstallationRequest(
                                identity: identity,
                                selectedMap: comparison.catalogMap,
                                comparison: comparison,
                                installedMaps: inventory.scan.installedMaps,
                                inspectedFiles: inventory.scan.files,
                                beforeDeviceFiles: inventory.deviceFiles,
                                availableStorage: snapshot.freeSpace,
                                profile: installProfile,
                                artifact: artifact,
                                userConfirmed: true,
                                installationAuthorization: liveAuthorization
                            )

                            let result = MapInstallationCoordinator.live(
                                operationProfile: operationProfile,
                                operationGate: operationGate,
                                lifecycleLease: lease,
                                expectedInventoryCount: inventory.deviceFiles.count
                            ).run(
                                request,
                                onProgress: { progress in progressRelay.send(progress) },
                                onPhase: { phase in phaseRelay.send(phase) },
                                onPhaseProgress: { phase, progress in
                                    phaseProgressRelay.send(phase, progress)
                                }
                            )
                            diagnostics?.record(result, packageID: packagePlan.item.package.id, artifactID: selectedArtifact.id)
                            componentLog.record(index: index, kind: selectedArtifact.kind, result: result)
                            packageResults.append(result)
                            componentResults.append(result)
                            packageComponents.append(
                                MapInstallationComponentOutcome(
                                    artifactID: selectedArtifact.id,
                                    artifactKind: selectedArtifact.kind,
                                    succeeded: result.isSuccess,
                                    failure: result.failure
                                )
                            )
                            guard result.isSuccess else {
                                shouldStopBatch = true
                                break
                            }
                        }

                        let packageStatus: MapPackageInstallationStatus
                        if packageComponents.allSatisfy(\.isSuccess)
                            && packageComponents.count == packagePlan.artifactPlan.selectedArtifacts.count {
                            packageStatus = .completed
                        } else if packageComponents.contains(where: { $0.artifactKind == .main && $0.isSuccess }) {
                            packageStatus = .completedWithWarnings
                        } else {
                            packageStatus = .failed
                        }
                        packageOutcomes.append(
                            MapPackageInstallationOutcome(
                                packageID: packagePlan.item.package.id,
                                status: packageStatus,
                                components: packageComponents
                            )
                        )

                        if !packageResults.isEmpty,
                           packageResults.allSatisfy(\.isSuccess),
                           index + 1 < plan.installItems.count,
                           !shouldStopBatch {
                            // Move away from a misleading Finishing 100% state
                            // while the watch commits/indexes the completed
                            // object. No MTP call or device write is active
                            // during this bounded wait.
                            phaseRelay.send(.preparing)
                            phaseProgressRelay.send(.preparing, 0)
                            try await Task.sleep(for: .seconds(5))
                        }
                        if shouldStopBatch { break }
                    }
                    return InstallationRunBatch(
                        componentResults: componentResults,
                        packageOutcomes: packageOutcomes
                    )
                }

                guard !Task.isCancelled, let finalResult = batch.componentResults.last else { return }
                let batchSucceeded = batch.packageOutcomes.count == packagePlans.count
                    && batch.packageOutcomes.allSatisfy { $0.status == .completed }
                let hasPartialSuccess = batch.packageOutcomes.contains { $0.hasWarnings }
                self?.emitInstallStatistics(componentLog.snapshot(), plan: plan)
                self?.installationResult = finalResult
                self?.evidenceFailureContext = finalResult.failureContext
                self?.evidenceOriginalFailureContext = finalResult.originalFailureContext
                self?.installationBatchResults = batch.packageOutcomes.compactMap { outcome in
                    guard let index = packagePlans.firstIndex(where: {
                        $0.item.package.id == outcome.packageID
                    }) else { return nil }
                    let componentOffset = packagePlans[..<index]
                        .reduce(0) { $0 + $1.artifactPlan.selectedArtifacts.count }
                    guard componentOffset < batch.componentResults.count else { return nil }
                    return batch.componentResults[componentOffset]
                }
                self?.packageInstallationOutcomes = batch.packageOutcomes
                self?.selectedPreflight = finalResult.preflight
                self?.installationProgress = TransferProgress(
                    bytesTransferred: finalResult.diagnostics.bytesTransferred,
                    totalBytes: finalResult.diagnostics.transferTotalBytes,
                    bytesPerSecond: 0
                )
                self?.installationErrorMessage = finalResult.primaryFailure?.userLabel
                self?.stoppedBeforeWriteForWatchReconnect = !(batchSucceeded || hasPartialSuccess)
                    && WatchReconnectWaitPolicy.qualifies(failure: finalResult.failure,
                        context: finalResult.failureContext,
                        wroteAnyComponent: Self.wroteAnyComponent(batch.componentResults))
                if self?.stoppedBeforeWriteForWatchReconnect == true {
                    self?.holdCustomMapImportForReconnect(customCandidate, packageIDs: customPackageIDs, watchKey: watchKey)
                }
                self?.installationPhase = (batchSucceeded || hasPartialSuccess) ? .completed : .failed
                self?.installationPhaseProgress = (batchSucceeded || hasPartialSuccess) ? 1 : nil
                self?.state = (batchSucceeded || hasPartialSuccess) ? .scanned : .failed
                if batchSucceeded || hasPartialSuccess {
                    if hasPartialSuccess {
                        self?.installationErrorMessage = "The main map was installed, but an optional contour component needs attention."
                    }
                    self?.refreshCurrentDeviceMaps()
                } else {
                    self?.evidenceFailureStage = InstallationFailureStageResolver.stage(
                        for: finalResult.failure, context: finalResult.failureContext,
                        writeStarted: finalResult.diagnostics.writeStarted)
                    self?.evidenceFailure = finalResult.failure
                    retainForRetry = !finalResult.diagnostics.remoteObjectCreated
                        && Self.retainsArtifactsForRetry(after: finalResult.failure)
                    self?.recordInstallationFailure(finalResult.failure?.userLabel)
                    if finalResult.diagnostics.remoteObjectCreated {
                        self?.refreshCurrentDeviceMaps()
                    }
                }
            } catch let thrownError {
                let error = Self.addingConflictingApps(to: thrownError)
                let known = (error as? MapAcquisitionError).map(Self.evidenceDiagnostic)
                let readFailure = Self.readFailureDiagnostic(error)
                self?.retainReadFailureContext(error)
                diagnostics?.failed(index: activeMapIndex.value, stage: known?.stage ?? .preflight,
                    failure: readFailure?.failure ?? known?.failure,
                    native: readFailure?.native,
                    cancelled: Self.isObservedCancellation(error),
                    context: readFailure?.context)
                // A thrown boundary read is before the current component's
                // write. Report every map result that reached its own write
                // boundary, including maps completed earlier in this batch,
                // also when a disconnect cancelled the remaining work.
                self?.emitInstallStatistics(componentLog.snapshot(), plan: plan)
                guard !Task.isCancelled else { return }
                let failureIndex = activeMapIndex.value
                self?.evidencePrimaryFailureMapIndex = failureIndex
                self?.evidenceFailureStage = known?.stage ?? .preflight
                self?.evidenceFailure = readFailure?.failure ?? known?.failure
                self?.evidenceNativeFailureCode = readFailure?.native
                // Reads before the coordinator ran the current component;
                // earlier components of the batch may already be written.
                retainForRetry = Self.retainsArtifactsForRetry(after: readFailure?.failure ?? known?.failure)
                self?.installationErrorMessage = (error as? MapTargetResolutionError)?.errorDescription
                    ?? Self.watchBusyMessage(readFailure, afterEarlierWrite: componentLog.wroteAnyComponent)
                    ?? Self.watchNotVisibleMessage(readFailure, afterEarlierWrite: componentLog.wroteAnyComponent)
                    ?? readFailure?.failure.userLabel
                    ?? (error as? MapAcquisitionError)?.userMessage
                    ?? UserFacingErrorMessage.forInstallation(error)
                self?.stoppedBeforeWriteForWatchReconnect = WatchReconnectWaitPolicy.qualifies(
                    failure: readFailure?.failure, context: readFailure?.context,
                    wroteAnyComponent: componentLog.wroteAnyComponent)
                if self?.stoppedBeforeWriteForWatchReconnect == true {
                    self?.holdCustomMapImportForReconnect(customCandidate, packageIDs: customPackageIDs, watchKey: watchKey)
                }
                self?.installationPhase = .failed
                self?.installationPhaseProgress = nil
                self?.state = .failed
                self?.recordInstallationFailure(
                    error.localizedDescription,
                    technicalError: String(reflecting: error)
                )
            }
        }
    }

    /// Retain the same concrete observation used by upload, even if a later task
    /// cancellation prevents further UI transitions. No coordinator result exists yet.
    func retainReadFailureContext(_ error: Error) {
        guard let read = Self.readFailureDiagnostic(error) else { return }
        evidenceFailureContext = read.context
        evidenceOriginalFailureContext = nil
        evidenceFailureStage = InstallationFailureStageResolver.stage(for: read.context.boundary)
        evidenceFailure = read.failure
        evidenceNativeFailureCode = read.native
    }

    nonisolated static func isObservedCancellation(_ error: Error) -> Bool {
        error is CancellationError
            || (error as? any InstallationFailureContextProviding)?.failureContext?.resultKind == .cancelled
    }

    /// Testable boundary seam; it observes one existing read and performs no recovery.
    nonisolated static func readAtInstallationBoundary<T>(
        _ boundary: InstallationFailureContext.Boundary,
        lastSuccessfulBoundary: InstallationFailureContext.Boundary? = nil,
        componentKind: InstallationFailureContext.ComponentKind? = nil,
        read: () throws -> T
    ) throws -> T {
        do { return try read() }
        catch {
            if error is CancellationError { throw error }
            let native = (error as? MTPTransportError)?.failureContext
                ?? (error as? InstallationTransportError)?.failureContext
            let presence = (error as? MTPTransportError)?.devicePresence
                ?? native?.devicePresence ?? .unknown
            let context = (native ?? InstallationFailureContext(
                boundary: boundary, classificationSource: .derived, devicePresence: presence,
                operation: boundary == .initialSnapshot ? .snapshot : .inventory,
                executionMode: .inProcess, resultKind: .appError, retryCount: 0))
                .at(boundary, lastSuccessfulBoundary: lastSuccessfulBoundary,
                    componentKind: componentKind, classificationSource: .derived)
            throw InstallationTransportError.contextual(
                failure: presence == .absent ? .deviceDisconnected : .operationFailed,
                message: error.localizedDescription, createdItemID: nil, context: context)
        }
    }

    /// Snapshot -5 right after connect is usually short: detection retries
    /// it every 2 s and then connects. Each component's initial snapshot
    /// (every map and contour of a batch) waits it out the same way a bounded
    /// number of times. The read comes before that component touches the
    /// watch, so a wait changes nothing there; without it a busy watch after
    /// an earlier component's write stops the rest of the batch. Each
    /// component has its own retry budget. Any other failure, or a session
    /// still busy after the last retry, is reported as before with the
    /// retries counted.
    ///
    /// A busy watch refuses the session at once. A failed open that took
    /// `busySnapshotSlowAttemptLimit` or longer means the watch did not answer
    /// at all (libmtp waits up to 60 s per request while it opens a session),
    /// so it is reported with the retries so far instead of being repeated:
    /// seven such opens would keep "Preparing" for about seven minutes.
    nonisolated static let busySnapshotRetryLimit: UInt8 = 6
    nonisolated static let busySnapshotRetryInterval: Duration = .seconds(2)
    nonisolated static let busySnapshotSlowAttemptLimit: Duration = .seconds(10)

    nonisolated static func readInitialSnapshot<T>(
        componentKind: InstallationFailureContext.ComponentKind?,
        retryLimit: UInt8 = busySnapshotRetryLimit,
        slowAttemptLimit: Duration = busySnapshotSlowAttemptLimit,
        now: () -> ContinuousClock.Instant = { ContinuousClock.now },
        wait: (Duration) async throws -> Void = { try await Task.sleep(for: $0) },
        read: () throws -> T
    ) async throws -> T {
        var retries: UInt8 = 0
        while true {
            let attemptStartedAt = now()
            do {
                return try readAtInstallationBoundary(.initialSnapshot, componentKind: componentKind, read: read)
            } catch let error as InstallationTransportError {
                guard case .contextual(let failure, let message, let createdItemID, let context) = error,
                      context.isWatchSessionBusy else { throw error }
                let refusedAtOnce = attemptStartedAt.duration(to: now()) < slowAttemptLimit
                guard retries < retryLimit, refusedAtOnce else {
                    throw InstallationTransportError.contextual(failure: failure, message: message,
                        createdItemID: createdItemID, context: context.retried(retries))
                }
                retries += 1
                try await wait(busySnapshotRetryInterval)
            }
        }
    }

    /// A busy session (-5) records which known apps that can hold a Garmin
    /// were running at that moment (closed codes; an empty list means none).
    /// It only observes: it never changes the failure or what happens next.
    static func addingConflictingApps(
        to error: Error,
        running: () -> [InstallationFailureContext.ConflictingApp] = {
            MTPConnectionConflictDiagnostics.runningApplicationCodes()
                .compactMap(InstallationFailureContext.ConflictingApp.init(rawValue:))
        }
    ) -> Error {
        guard let transport = error as? InstallationTransportError,
              case .contextual(let failure, let message, let createdItemID, let context) = transport,
              context.isWatchSessionBusy else { return error }
        return InstallationTransportError.contextual(failure: failure, message: message,
            createdItemID: createdItemID, context: context.withConflictingApps(running()))
    }

    nonisolated static func readFailureDiagnostic(_ error: Error) -> (
        failure: InstallationFailure, native: EvidenceNativeFailureCode?,
        context: InstallationFailureContext
    )? {
        if error is MapTargetResolutionError {
            return (.unknownInstallTarget, nil, InstallationFailureContext(
                boundary: .prewriteInventory, classificationSource: .derived,
                devicePresence: .unknown, operation: .inventory, resultKind: .appError))
        }
        guard let transport = error as? InstallationTransportError,
              let context = transport.failureContext,
              [.initialSnapshot, .initialInventory, .prewriteInventory].contains(context.boundary)
        else { return nil }
        return (transport.isConfirmedDeviceDisconnected ? .deviceDisconnected : .preflightMTPReadFailed,
                transport.isConfirmedDeviceDisconnected ? .deviceDisconnected : .preflightMTPReadFailed,
                context)
    }

    /// A pre-write read that could not open the watch's session gets the
    /// busy-watch advice detection gives. The current component was not
    /// written; earlier components of the same operation may have been.
    nonisolated static func watchBusyMessage(
        _ read: (failure: InstallationFailure, native: EvidenceNativeFailureCode?, context: InstallationFailureContext)?,
        afterEarlierWrite: Bool = false
    ) -> String? {
        guard let read, read.failure == .preflightMTPReadFailed, read.context.isWatchSessionBusy else { return nil }
        return UserFacingErrorMessage.installationWatchBusy(afterEarlierWrite: afterEarlierWrite,
                                                            conflictingAppNames: read.context.conflictingApps?.map(\.displayName))
    }

    /// A pre-write read that found no Garmin with file transfer any more
    /// (-2/-3), typically after a long download: plain words, not the generic
    /// "could not finish checking".
    nonisolated static let watchNotVisibleText = "Terento can no longer see your device. Check the cable, wake the device, plug it back in and try again."

    nonisolated static func watchNotVisibleMessage(
        _ read: (failure: InstallationFailure, native: EvidenceNativeFailureCode?, context: InstallationFailureContext)?,
        afterEarlierWrite: Bool = false
    ) -> String? {
        guard let read, read.failure == .preflightMTPReadFailed, read.context.isWatchNoLongerVisible else { return nil }
        return afterEarlierWrite ? watchNotVisibleText : watchNotVisibleText + " No map was written."
    }

    /// True when any recorded component reached the device: a write started
    /// or a remote object was created.
    nonisolated static func wroteAnyComponent(_ results: [MapInstallationResult]) -> Bool {
        results.contains { $0.diagnostics.writeStarted || $0.diagnostics.remoteObjectCreated }
    }

    nonisolated private static func evidenceDiagnostic(
        for error: MapAcquisitionError
    ) -> (stage: EvidenceFailureStage, failure: InstallationFailure) {
        switch error {
        case .acquisitionWithheld:
            return (.preflight, .sourceArtifactInvalid)
        case .downloadFailed, .providerUnavailable, .providerConnectionFailed, .downloadIncomplete, .untrustedSourceURL:
            return (.download, .downloadFailed)
        case .workspaceFailed, .unsafeArchivePath, .extractionFailed, .insufficientMacStorage:
            return (.extract, .sourceValidationFailed)
        case .unsupportedPackageFormat, .invalidPackage, .providerSourceUpdated, .sourceIdentityMismatch,
             .sourceVersionMismatch, .noIMGFound, .ambiguousIMG:
            return (.sourceValidation, .sourceValidationFailed)
        case .customMapNotConfirmed, .customMapTooLarge:
            return (.sourceValidation, .sourceValidationFailed)
        }
    }

    /// First-run funnel: the review step shows a blocked Install action.
    /// An authorization that is still resolving is not reported.
    func recordInstallReviewBlocked(plan: InstallationPlan, authorization: InstallationAuthorizationState,
                                    supportedInstallFlow: Bool) {
        guard authorization != .resolving,
              let reason = AppFunnelInstallBlockedReason.forReview(plan: plan,
                  installationAuthorization: authorization,
                  supportedInstallFlow: supportedInstallFlow) else { return }
        funnel?.recordInstallBlocked(reason)
    }

    /// The map-stream result for one selected map, per STATISTICS_CONTRACT:
    /// a verified main map is INSTALL_SUCCEEDED even when an optional
    /// component failed (that stays a diagnostic fact); a main map that
    /// reached its device write boundary and failed is INSTALL_FAILED; a map
    /// that never reached the write boundary has no install result.
    nonisolated static func installStatisticsEventType(
        components: [(kind: MapArtifactKind, result: MapInstallationResult)]
    ) -> MapStatisticsEventType? {
        guard let main = components.first(where: { $0.kind == .main })?.result,
              main.status != .blockedInstallationAuthorization else { return nil }
        if main.isSuccess { return .installSucceeded }
        return main.diagnostics.writeStarted ? .installFailed : nil
    }

    private func emitInstallStatistics(
        _ components: [Int: [(kind: MapArtifactKind, result: MapInstallationResult)]],
        plan: InstallationPlan
    ) {
        for index in components.keys.sorted() where plan.installItems.indices.contains(index) {
            guard let type = Self.installStatisticsEventType(components: components[index] ?? []) else { continue }
            emitMapStatisticsEvent(
                package: plan.installItems[index].package,
                type: type,
                outcome: type == .installSucceeded ? .succeeded : .failed,
                mapResultIndex: index
            )
        }
    }

    private func emitMapStatisticsEvent(
        package: MapPackage,
        type: MapStatisticsEventType,
        outcome: MapStatisticsEventOutcome,
        mapResultIndex: Int? = nil
    ) {
        // Custom local files have no registered provider catalog identity and
        // are intentionally outside provider-popularity statistics.
        guard package.sourceKind == .provider else { return }
        let event = MapStatisticsEvent(
                operationId: mapStatisticsOperationID,
                package: package,
                eventType: type,
                outcome: outcome,
                mapResultIndex: mapResultIndex
            )
        statisticsController?.record(event)
        mapStatisticsEvents.append(event)
    }

    /// Records a lifecycle update separately from a first installation. The
    /// update path is coordinated by MapLifecycleViewModel, so it needs an
    /// explicit entry point rather than reusing the install event emitter.
    @MainActor
    func recordMapUpdateStatistics(
        package: MapPackage,
        operationID: UUID,
        outcome: MapStatisticsEventOutcome
    ) {
        guard package.sourceKind == .provider else { return }
        let event = MapStatisticsEvent(
            operationId: operationID,
            package: package,
            eventType: outcome == .succeeded ? .mapUpdateSucceeded : .mapUpdateFailed,
            outcome: outcome
        )
        statisticsController?.record(event)
        mapStatisticsEvents.append(event)
    }

    @MainActor
    func updateAcquisitionObserver(package: MapPackage, operationID: UUID)
        -> @Sendable (SafeUpdateAcquisitionEvent) -> Void {
        let start = MapStatisticsEvent(operationId: operationID, package: package,
            eventType: .downloadStarted, outcome: .unknown,
            acquisitionId: UUID(), acquisitionPurpose: .update, componentKind: .main)
        let controller = statisticsController
        return { phase in
            let type: MapStatisticsEventType
            switch phase {
            case .started: type = .downloadStarted
            case .processing: type = .downloadProcessing
            case .succeeded: type = .downloadSucceeded
            case .failed: type = .downloadFailed
            case .cancelled: type = .downloadCancelled
            }
            var reason: MapDownloadFailureReason?
            if case .failed(let failure) = phase { reason = failure }
            // Timestamp the actual boundary, not observer creation.
            let event = start.phase(type, failureReason: reason?.rawValue)
            // Persist in callback order from the download context. Separate
            // main-actor tasks could reorder a fast terminal before its start.
            controller?.recordFromAnyContext(event)
        }
    }

    @MainActor
    func recordUpdateDiagnostic(identity: DeviceIdentity, package: MapPackage,
                                operationID: UUID, result: SafeUpdateResult) {
        let stage: EvidenceFailureStage
        switch result.status {
        case .failedAcquisition:
            switch result.acquisitionFailureStage ?? .preflight {
            case .preflight: stage = .preflight
            case .download: stage = .download
            case .extract: stage = .extract
            case .sourceValidation: stage = .sourceValidation
            }
        case .failedSourceValidation: stage = .sourceValidation
        case .failedManifestReconciliation: stage = .manifest
        case .failedCleanup, .failedCommit: stage = .cleanup
        case .failedPostVerify, .failedRemoteMissing, .failedSizeMismatch, .failedHashMismatch, .failedMetadataMismatch: stage = .verify
        default: stage = result.writeStarted ? .write : .preflight
        }
        var event = InstallationEvidenceEvent(identity: identity, package: package,
            outcome: result.isSuccess ? .succeeded : result.writeStarted ? .failed : .notStarted,
            finishingResult: result.isSuccess ? .verified : result.writeStarted ? .failed : .notReached,
            operationId: operationID, failureStage: result.isSuccess ? nil : stage,
            failureCode: result.isSuccess ? nil : result.status.rawValue,
            writeStarted: result.writeStarted, remoteObjectCreated: result.newObject != nil,
            cleanupAttempted: result.cleanupAttempted, cleanupSucceeded: result.cleanupSucceeded,
            transferProgressBucket: nil)
        event.operationKind = "update"
        event.oldMapPreserved = result.oldMapPreserved
        event.inventoryMetrics = result.inventoryMetrics
        evidenceController?.record(event)
    }

    private func finishAcquisition(_ type: MapStatisticsEventType) {
        guard let start = activeAcquisition else { return }
        statisticsController?.record(start.phase(type))
        activeAcquisition = nil
    }

    private static func evidenceStage(for failure: InstallationFailure?) -> EvidenceFailureStage {
        switch failure {
        case .manifestFailed: return .manifest
        case .cleanupFailed: return .cleanup
        case .sizeMismatch, .hashMismatch, .remoteFileMissing, .metadataMismatch, .verificationRequired:
            return .verify
        case .writeFailed, .deviceDisconnected: return .write
        case .preflightMTPReadFailed: return .preflight
        case .sourceArtifactInvalid, .sourceValidationFailed: return .sourceValidation
        default: return .preflight
        }
    }

    private func recordInstallationFailure(
        _ message: String?,
        technicalError: String? = nil
    ) {
        TerentoDiagnosticLog.recordInstallationFailure(
            identity: diagnosticInstallationIdentity ?? currentIdentity,
            operationID: mapStatisticsOperationID,
            failureStage: evidenceFailureStage?.rawValue,
            failureCode: evidenceFailure?.rawValue,
            maps: selectedInstallationPlan?.installItems.map(\.package) ?? [],
            phase: installationPhase,
            engineState: state,
            acquisitionState: acquisitionState,
            message: message,
            technicalError: technicalError,
            acquisitionError: acquisitionErrorMessage,
            preflight: selectedPreflight,
            result: installationResult,
            inventory: result
        )
    }
}

/// A stop before the first write because the watch was busy or no longer
/// visible (-5, -2/-3, or confirmed unplugged). Instead of ending there,
/// Terento asks for the same watch to be unplugged and plugged back in, waits
/// up to `timeout`, and then starts the normal installation again, exactly
/// like Try again: every identity, authorization, inventory, storage and
/// preflight check runs from the start, and the download kept for Try again
/// is revalidated before any write. The wait itself never reads, writes,
/// removes or renames anything on the watch.
struct WatchReconnectWait: Identifiable, Equatable, Sendable {
    static let timeout: TimeInterval = 5 * 60

    let id: UUID
    /// The local physical key of the watch that stopped. Never sent.
    let watchKey: String
    let selectedMapIDs: Set<String>
    let selectedOptionalArtifactIDs: [String: Set<String>]
    let mapTitle: String?
    /// The original failure text, shown if the wait ends after a disconnect
    /// cleared the engine's failure state.
    let failureReason: String
    let watchWasBusy: Bool
    /// Only for a busy watch: the known apps running then (nil: not checked).
    let conflictingApps: [InstallationFailureContext.ConflictingApp]?
    /// The waiting installation is a custom map import kept by the engine.
    let mapWasImported: Bool
    let deadline: Date
    /// The stopped session ended (unplug seen). Only a new connection after
    /// that can continue the installation.
    var watchWasDisconnected = false

    init(watchKey: String, selectedMapIDs: Set<String>,
         selectedOptionalArtifactIDs: [String: Set<String>], mapTitle: String?,
         failureReason: String, watchWasBusy: Bool,
         conflictingApps: [InstallationFailureContext.ConflictingApp]? = nil,
         mapWasImported: Bool = false, now: Date = Date()) {
        id = UUID()
        self.conflictingApps = conflictingApps
        self.mapWasImported = mapWasImported
        self.watchKey = watchKey
        self.selectedMapIDs = selectedMapIDs
        self.selectedOptionalArtifactIDs = selectedOptionalArtifactIDs
        self.mapTitle = mapTitle
        self.failureReason = failureReason
        self.watchWasBusy = watchWasBusy
        deadline = now.addingTimeInterval(Self.timeout)
    }
}

enum WatchReconnectWaitPolicy: Sendable {
    enum Decision: Equatable, Sendable {
        case keepWaiting
        case resume
        case differentWatch
        case timedOut
    }

    static let differentWatchMessage = "A different device was connected, so Terento stopped. Nothing was written. Connect the device you chose and install the map again."
    static let timedOutMessage = "Your device did not come back within 5 minutes. Nothing was written. Connect it and install the map again."
    static let timedOutAfterReconnectMessage = "Your device came back, but Terento could not finish checking it within 5 minutes. Nothing was written. Unplug it, plug it back in and install the map again."

    /// The text when the wait ends: the original failure while the watch
    /// never left (the caller then shows the engine's own failure), otherwise
    /// what happened during the wait.
    static func endMessage(for wait: WatchReconnectWait, decision: Decision, deviceConnected: Bool) -> String {
        switch decision {
        case .differentWatch:
            return differentWatchMessage
        case .timedOut:
            guard wait.watchWasDisconnected else { return wait.failureReason }
            return deviceConnected ? timedOutAfterReconnectMessage : timedOutMessage
        case .keepWaiting, .resume:
            return wait.failureReason
        }
    }

    /// The funnel outcome of a finished wait (`RECONNECT_WAIT`). Cancel ends
    /// the wait with `.keepWaiting`, so it is reported as cancelled.
    static func funnelOutcome(for decision: Decision) -> AppFunnelReconnectWaitOutcome {
        switch decision {
        case .resume: return .resumed
        case .differentWatch: return .differentDevice
        case .timedOut: return .timedOut
        case .keepWaiting: return .cancelled
        }
    }

    /// Only a read before the current component's write, with nothing of
    /// this operation written, may wait: a busy session (-5), a watch that is
    /// no longer visible (-2/-3), or a confirmed unplug.
    static func qualifies(
        failure: InstallationFailure?,
        context: InstallationFailureContext?,
        wroteAnyComponent: Bool
    ) -> Bool {
        guard !wroteAnyComponent, let failure, let context,
              [.initialSnapshot, .initialInventory, .prewriteInventory].contains(context.boundary) else {
            return false
        }
        switch failure {
        case .deviceDisconnected:
            return true
        case .preflightMTPReadFailed:
            return context.devicePresence == .absent
                || context.isWatchSessionBusy
                || context.isWatchNoLongerVisible
        default:
            return false
        }
    }

    /// A different or unidentifiable watch never continues the installation;
    /// the same watch continues only after it was unplugged, reconnected,
    /// read again and its authorization resolved.
    static func decision(
        for wait: WatchReconnectWait,
        now: Date,
        deviceConnected: Bool,
        connectedWatchKey: String?,
        mapScanReady: Bool,
        authorizationResolved: Bool
    ) -> Decision {
        guard now < wait.deadline else { return .timedOut }
        guard wait.watchWasDisconnected, deviceConnected else { return .keepWaiting }
        guard let connectedWatchKey, connectedWatchKey == wait.watchKey else { return .differentWatch }
        guard mapScanReady, authorizationResolved else { return .keepWaiting }
        return .resume
    }
}
