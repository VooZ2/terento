import Foundation

/// User-facing actions exposed by the map lifecycle screen. The availability
/// decision is kept outside SwiftUI so a button can never become a second
/// implementation of the lifecycle safety rules.
enum MapLifecycleAction: String, CaseIterable, Equatable, Hashable, Sendable {
    case transferOwnership
    case recoverOwnership
    case remove
    case update
}

struct MapLifecycleActionAvailability: Equatable, Sendable {
    let actions: Set<MapLifecycleAction>
    let status: String
    let reason: String?
    var updateBlocked: Bool = false
    /// Set when the catalog has a newer release but Update is not offered,
    /// so the row can say why instead of showing only Remove.
    var updateNotice: String? = nil
    /// A provider-wide reason (provider down, paused, limiting, or the check
    /// failed). Manage maps says it once under the provider group header
    /// instead of on every row.
    var groupNotice: String? = nil
    /// The acquisition block code, so a reason the whole catalog shares can be
    /// said once for the page instead.
    var blockReason: String? = nil

    /// The page says a catalog-wide reason once; the row and its provider
    /// group then say nothing about it (Update stays unavailable).
    func removingCatalogWideReason(_ sharedBlockReason: String?) -> MapLifecycleActionAvailability {
        guard let sharedBlockReason, blockReason == sharedBlockReason else { return self }
        return MapLifecycleActionAvailability(
            actions: actions, status: status, reason: nil, updateBlocked: updateBlocked,
            updateNotice: updateNotice, groupNotice: nil, blockReason: blockReason)
    }

    func allows(_ action: MapLifecycleAction) -> Bool {
        actions.contains(action)
    }
}

/// Keeps the compact Manage Maps action group in a stable product order while
/// the resolver remains the only authority for which actions are available.
enum ManageMapRowActionPresentation: Sendable {
    static let displayOrder: [MapLifecycleAction] = [
        .update, .transferOwnership, .recoverOwnership, .remove
    ]

    static func actions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        displayOrder.filter(availability.allows)
    }

    static func primaryActions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        [.update, .remove].filter(availability.allows)
    }

    static func advancedActions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        [.transferOwnership, .recoverOwnership].filter(availability.allows)
    }

    /// Production Manage Maps deliberately exposes only product actions.
    /// Ownership export/recovery remain internal lifecycle capabilities and
    /// cannot leak into the normal release action surface.
    static func productionActions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        [.update, .remove].filter(availability.allows)
    }

    static func productionPrimaryActions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        [.update, .remove].filter(availability.allows)
    }

    static func productionMenuActions(
        for availability: MapLifecycleActionAvailability
    ) -> [MapLifecycleAction] {
        return []
    }
}

struct MapLifecyclePresentationResolver: Sendable {
    func resolve(
        item: MapLifecycleItem,
        comparison: MapComparison?,
        hasIntegrityRecord: Bool,
        hasValidatedUpdateProfile: Bool,
        acquisitionAvailability: MapAcquisitionAvailability = .available,
        hasStableWatchIdentity: Bool = false,
        failedInstallRecovery: Bool = false
    ) -> MapLifecycleActionAvailability {
        guard item.isInstalled else {
            return MapLifecycleActionAvailability(
                actions: [],
                status: "Not installed",
                reason: "There is no installed map to manage."
            )
        }

        if failedInstallRecovery {
            guard item.hasExactObjectIdentity, hasIntegrityRecord else {
                return MapLifecycleActionAvailability(
                    actions: [],
                    status: "Needs verification",
                    reason: "Only this exact map can be removed."
                )
            }

            return MapLifecycleActionAvailability(
                actions: [.remove],
                status: "Failed install recovery",
                reason: "Only this exact map can be removed."
            )
        }

        if item.classification == .externalRecognized,
           item.hasExactObjectIdentity,
           item.installedMaps.count == 1,
           hasValidatedUpdateProfile,
           hasStableWatchIdentity {
            let hasTerentoManagedFilename = item.installedMaps.allSatisfy {
                TerentoManagedFilenameGenerator().isValid($0.sourceFile.filename)
            }

            if hasTerentoManagedFilename {
                return MapLifecycleActionAvailability(
                    actions: [.remove, .recoverOwnership],
                    status: "Recovery available",
                    reason: "Remove only this map after confirmation, or verify it to restore management.",
                    updateNotice: comparison?.status == .updateAvailable
                        ? Self.externalUpdateNotice : nil
                )
            }

            return MapLifecycleActionAvailability(
                actions: [.remove],
                status: "External map",
                reason: "Installed outside Terento. Remove only this map after confirmation.",
                updateNotice: comparison?.status == .updateAvailable
                    ? Self.externalUpdateNotice : nil
            )
        }

        guard item.classification == .terentoManaged else {
            return MapLifecycleActionAvailability(
                actions: [],
                status: item.classification.userLabel,
                reason: "This map is read-only and will be left unchanged.",
                updateNotice: item.classification == .externalRecognized && comparison?.status == .updateAvailable
                    ? Self.externalUpdateNotice : nil
            )
        }

        guard item.hasExactObjectIdentity, hasIntegrityRecord else {
            return MapLifecycleActionAvailability(
                actions: [],
                status: "Read-only",
                reason: "Terento needs to verify this map before changing it."
            )
        }

        var actions: Set<MapLifecycleAction> = [.remove]
        if hasStableWatchIdentity {
            actions.insert(.transferOwnership)
        }

        if item.sourceKind == .custom {
            return MapLifecycleActionAvailability(
                actions: actions,
                status: "Custom map",
                reason: "Imported from this Mac. Terento can remove it after confirmation."
            )
        }

        var status = comparison?.status.userLabel ?? "Installed"
        var reason: String?

        if let comparison {
            switch comparison.status {
            case .updateAvailable where acquisitionAvailability != .available:
                status = "Updates are not offered for this map"
                reason = acquisitionAvailability.manageRowReason
            case .updateAvailable where hasValidatedUpdateProfile:
                actions.insert(.update)
                status = "Update available"
            case .updateAvailable:
                status = "Update available"
                reason = Self.noProfileUpdateReason
            case .upToDate:
                status = "Up to date"
                reason = "The installed map is current. Replacing it still requires explicit confirmation."
            case .newerInstalled:
                status = "Newer version installed"
                reason = "Terento will not downgrade a newer map."
            case .notInstalled, .unknown:
                break
            }
        }

        return MapLifecycleActionAvailability(
            actions: actions,
            status: status,
            reason: acquisitionAvailability.manageRowReason ?? reason,
            updateBlocked: acquisitionAvailability != .available,
            updateNotice: comparison?.status == .updateAvailable
                && acquisitionAvailability == .available
                && !actions.contains(.update)
                ? "Newer release available. \(Self.noProfileUpdateReason)" : nil,
            groupNotice: acquisitionAvailability.manageGroupNotice,
            blockReason: acquisitionAvailability.blockReason
        )
    }

    static let noProfileUpdateReason = "Safe update is not available for this device yet."
    /// Update needs this Mac's ownership record; the file was written elsewhere
    /// (another Mac, the web installer or another app), so only Remove applies.
    static let externalUpdateNotice = "Newer release available. Terento can only update maps it installed from this Mac."

}

struct MapLifecycleContext: Sendable {
    let item: MapLifecycleItem
    let comparison: MapComparison?
    let selectedMap: MapPackage?
    let identity: DeviceIdentity
    let availableStorage: UInt64
    let expectedStorageID: UInt32
    let profile: DeviceInstallProfile?
    let deviceKey: String
    let expectedSHA256ByItemID: [UInt32: String]
    /// Sampled removal proofs from the same manifest entries that supplied
    /// the hashes. Missing entries keep the full content check.
    let removalProofByItemID: [UInt32: ManagedRemovalProof]
    /// Custom maps have no provider metadata in the IMG header. The exact
    /// manifest identity is carried separately for safe lifecycle operations.
    let mapIdentity: MapIdentity?
    let failedInstallRecovery: TerentoFailedInstallRecoveryRecord?
    /// Every recovery record that matches one of the item's objects (a main
    /// map and its contours can each carry one).
    let recoveryRecords: [TerentoFailedInstallRecoveryRecord]

    init(
        item: MapLifecycleItem,
        comparison: MapComparison?,
        selectedMap: MapPackage?,
        identity: DeviceIdentity,
        availableStorage: UInt64,
        profile: DeviceInstallProfile?,
        deviceKey: String,
        expectedSHA256ByItemID: [UInt32: String],
        mapIdentity: MapIdentity? = nil,
        failedInstallRecovery: TerentoFailedInstallRecoveryRecord? = nil,
        recoveryRecords: [TerentoFailedInstallRecoveryRecord]? = nil,
        expectedStorageID: UInt32 = 0,
        removalProofByItemID: [UInt32: ManagedRemovalProof] = [:]
    ) {
        self.item = item
        self.comparison = comparison
        self.selectedMap = selectedMap
        self.identity = identity
        self.expectedStorageID = expectedStorageID
        self.availableStorage = availableStorage
        self.profile = profile
        self.deviceKey = deviceKey
        self.expectedSHA256ByItemID = expectedSHA256ByItemID
        self.removalProofByItemID = removalProofByItemID
        self.mapIdentity = mapIdentity ?? failedInstallRecovery.flatMap {
            guard MapIdentity.normalizeProvider($0.providerId) == "custom" else { return nil }
            return MapIdentity(provider: $0.providerId, region: $0.regionId)
        }
        self.failedInstallRecovery = failedInstallRecovery
        self.recoveryRecords = recoveryRecords ?? failedInstallRecovery.map { [$0] } ?? []
    }

    /// The objects Remove may delete. An incomplete installation removes only
    /// objects a recovery record covers exactly; a managed sibling in the same
    /// item (for example the old map of an unconfirmed update) is kept.
    var removalComponents: [InstalledMap] {
        guard failedInstallRecovery != nil else { return item.installedMaps }
        return item.installedMaps.filter { map in
            recoveryRecords.contains { record in
                record.devicePath == map.sourceFile.path
                    && record.filename == map.sourceFile.filename
                    && record.sizeBytes == map.sourceFile.sizeBytes
            }
        }
    }

    var hasIntegrityRecord: Bool {
        !item.installedMaps.isEmpty
            && item.installedMaps.allSatisfy { file in
                guard let itemID = file.sourceFile.itemID else { return false }
                let hash = expectedSHA256ByItemID[itemID] ?? ""
                return hash.count == 64 && hash.allSatisfy(\.isHexDigit)
            }
    }
}

enum MapLifecycleOperationPhase: Equatable, Sendable {
    case idle
    case awaitingConfirmation
    case removing
    case updating
    case verifying
    case downloading
    case preparing
    case checking
    case installing
    case removingOld
    case finishing
    case completed
    case failed

    var userLabel: String {
        switch self {
        case .idle: return "Ready"
        case .awaitingConfirmation: return "Confirmation required"
        case .removing: return "Removing"
        case .updating: return "Updating"
        case .verifying: return "Verifying"
        case .downloading: return "Downloading"
        case .preparing: return "Preparing"
        case .checking: return "Checking"
        case .installing: return "Installing"
        case .removingOld: return "Removing old"
        case .finishing: return "Finishing"
        case .completed: return "Complete"
        case .failed: return "Could not complete"
        }
    }
}

struct MapLifecycleOperationState: Equatable, Sendable {
    let itemID: String
    let action: MapLifecycleAction
    let phase: MapLifecycleOperationPhase
    let progress: SafeUpdateProgress?
    let message: String
}

/// Decides when the Mac must stay awake and when quitting would interrupt a
/// device write. Pure presentation policy; it starts or stops nothing itself.
enum DeviceOperationActivityPolicy {
    /// Download, preparation, write, verification, Update and Remove keep the
    /// Mac from idle-sleeping; a sleeping Mac interrupts USB transfers.
    static func keepsMacAwake(
        installationPhase: InstallationProcessPhase,
        mapPreparationActive: Bool,
        lifecyclePhases: [MapLifecycleOperationPhase]
    ) -> Bool {
        let installActive: Bool
        switch installationPhase {
        case .downloading, .preparing, .awaitingConfirmation, .installing, .finishing:
            installActive = true
        case .idle, .completed, .failed:
            installActive = false
        }
        return installActive || mapPreparationActive || lifecyclePhases.contains { phase in
            switch phase {
            case .removing, .updating, .verifying, .downloading, .preparing, .checking,
                 .installing, .removingOld, .finishing:
                return true
            case .idle, .awaitingConfirmation, .completed, .failed:
                return false
            }
        }
    }

    /// True while quitting could leave an incomplete map on the watch.
    static func writesToDevice(
        mapInstallActive: Bool,
        lifecycleOperations: [(action: MapLifecycleAction, phase: MapLifecycleOperationPhase)]
    ) -> Bool {
        mapInstallActive || lifecycleOperations.contains { action, phase in
            switch phase {
            case .removing, .updating, .verifying, .installing, .removingOld, .finishing:
                return true
            case .checking:
                // Remove's Checking comes after the delete (post-check and
                // manifest); Update's Checking is before anything is written.
                return action == .remove
            case .idle, .awaitingConfirmation, .downloading, .preparing, .completed, .failed:
                return false
            }
        }
    }
}

/// What to tell the user when the watch disconnects during Remove or Update.
/// Pure: derived from the last reported phase and progress, so the message
/// only promises what the safety order guarantees at that point.
enum MapLifecycleInterruption {
    /// Removal sends the delete command only after the full content check
    /// (reported up to 0.90); before that nothing can have been removed.
    static let removalDeleteBoundary = 0.90

    /// `fraction` is the operation's last reported completed fraction (0...1).
    static func notice(action: MapLifecycleAction, phase: MapLifecycleOperationPhase, fraction: Double) -> String? {
        switch phase {
        case .idle, .awaitingConfirmation, .completed, .failed:
            return nil
        default:
            break
        }
        switch action {
        case .remove:
            if fraction < removalDeleteBoundary {
                return "Removal didn't finish because your Garmin was disconnected. Nothing was removed, so the map is still on your device."
            }
            return "Your Garmin was disconnected while Terento was confirming the removal. Plug it back in and open Manage maps to check whether the map was removed."
        case .update:
            switch phase {
            case .downloading, .preparing, .checking, .removing, .updating:
                return "The update didn't finish because your Garmin was disconnected. Your current map is unchanged."
            case .installing, .verifying:
                return "The update didn't finish because your Garmin was disconnected. Your current map is kept. Plug the device back in and open Manage maps to check for an unfinished copy."
            case .removingOld, .finishing:
                return "Your Garmin was disconnected after the new version was installed. Plug it back in and open Manage maps to check whether the old version is still there."
            case .idle, .awaitingConfirmation, .completed, .failed:
                return nil
            }
        case .transferOwnership, .recoverOwnership:
            return "Your Garmin was disconnected before Terento finished. No map was changed. Plug it back in and try again."
        }
    }
}

/// Remove dialog copy: the map name in the title, and one body line with
/// provider, release and size before what Remove does.
enum MapLifecycleConfirmationCopy {
    static func removeTitle(mapName: String?) -> String {
        guard let mapName, !mapName.isEmpty else { return "Remove this map?" }
        return "Remove \(mapName)?"
    }

    static func updateTitle(mapName: String?) -> String {
        guard let mapName, !mapName.isEmpty else { return "Update this map?" }
        return "Update \(mapName)?"
    }

    /// Owner 2026-12-07: "Remove Andorra?" was ambiguous with Andorra from two
    /// providers on the watch. When another map on the watch has the same
    /// name, the dialog names this map's provider or style under the title,
    /// as its Manage row does ("BBBike (OpenTopoMap)"); otherwise nothing.
    static func providerSubtitle(for item: MapLifecycleItem, among items: [MapLifecycleItem]) -> String {
        let sameName = items.contains { other in
            other.id != item.id
                && other.title.compare(item.title, options: [.caseInsensitive, .diacriticInsensitive]) == .orderedSame
        }
        guard sameName else { return "" }
        if let provider = item.manageProviderTitle { return provider }
        return item.sourceKind == .custom ? "Imported map" : ""
    }

    /// The one line Update keeps: the safety order in plain words.
    static let updateMessage = "The current map stays until the new one is verified."

    // Owner 2026-12-05: a dialog has one short title and at most one
    // essential line. Remove names the map in its title and adds nothing (no
    // provider, release or size); no "can't be undone": a removed map can be
    // installed again (owner 2026-11-22).
}
