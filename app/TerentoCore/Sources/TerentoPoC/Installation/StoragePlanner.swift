import Foundation

enum StorageGateStatus: String, Equatable, Sendable {
    case allowed = "ALLOWED"
    case blockedInsufficientSpace = "INSTALL_BLOCKED_INSUFFICIENT_SPACE"
    case blockedUnknownInstallSize = "INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE"
}

struct StoragePlan: Equatable, Sendable {
    let currentFreeSpace: UInt64
    let selectedMapBytes: UInt64
    let requiredTemporarySpace: UInt64
    let safetyReserve: UInt64
    let projectedFreeSpace: UInt64
    let status: StorageGateStatus
    let hasUnresolvedInstallSize: Bool

    var isAllowed: Bool {
        status == .allowed
    }
}

extension StoragePlan {
    /// Bytes still missing for the selection: the selected maps plus the
    /// reserve, minus the free space. 0 when the selection fits.
    var shortfallBytes: UInt64 {
        let needed = selectedMapBytes.addingReportingOverflow(safetyReserve)
        let required = needed.overflow ? UInt64.max : needed.partialValue
        return required > currentFreeSpace ? required - currentFreeSpace : 0
    }

    /// The storage shortfall in numbers. It names the reserve, which no other
    /// text shows: a selection smaller than the available space can still be
    /// refused because Terento keeps the reserve unused on the device.
    func insufficientSpaceMessage(formatBytes: (UInt64) -> String) -> String {
        let shortfall = shortfallBytes
        guard shortfall > 0 else {
            return "Not enough space available. Remove a map or select fewer maps."
        }
        let reserve = safetyReserve > 0
            ? " and Terento keeps \(formatBytes(safetyReserve)) unused on the device"
            : ""
        return "Not enough space: the selected maps need \(formatBytes(selectedMapBytes))\(reserve), "
            + "but \(formatBytes(currentFreeSpace)) is available. "
            + "Make \(formatBytes(shortfall)) more available or select fewer maps."
    }
}

struct StoragePlanner: Sendable {
    static let defaultSafetyReserve: UInt64 = 1 * 1024 * 1024 * 1024

    let safetyReserve: UInt64

    init(safetyReserve: UInt64 = StoragePlanner.defaultSafetyReserve) {
        self.safetyReserve = safetyReserve
    }

    /// The conservative update strategy keeps the old map until the new
    /// transfer is verified, so the selected package remains temporary space
    /// that must be available in full.
    func plan(currentFreeSpace: UInt64, selectedMapSizes: [UInt64]) -> StoragePlan {
        plan(
            currentFreeSpace: currentFreeSpace,
            selectedMapSizes: selectedMapSizes.map(Optional.some)
        )
    }

    /// A catalog download size is not a Garmin IMG install size. Unknown
    /// install sizes are therefore preserved as unknown and cannot pass the
    /// storage gate by using a package/archive-size fallback.
    func plan(currentFreeSpace: UInt64, selectedMapSizes: [UInt64?]) -> StoragePlan {
        let (selectedMapBytes, selectedOverflow) = selectedMapSizes.reduce(
            into: (UInt64(0), false)
        ) { result, optionalSize in
            guard let size = optionalSize else {
                return
            }

            let addition = result.0.addingReportingOverflow(size)
            result.0 = addition.overflow ? UInt64.max : addition.partialValue
            result.1 = result.1 || addition.overflow
        }

        let hasUnresolvedInstallSize = selectedMapSizes.contains { $0 == nil }

        let projectedFreeSpace = currentFreeSpace >= selectedMapBytes
            ? currentFreeSpace - selectedMapBytes
            : 0
        let hasReserve = !selectedOverflow && projectedFreeSpace >= safetyReserve
        let status: StorageGateStatus
        if hasUnresolvedInstallSize {
            status = .blockedUnknownInstallSize
        } else if hasReserve {
            status = .allowed
        } else {
            status = .blockedInsufficientSpace
        }

        return StoragePlan(
            currentFreeSpace: currentFreeSpace,
            selectedMapBytes: selectedMapBytes,
            requiredTemporarySpace: selectedMapBytes,
            safetyReserve: safetyReserve,
            projectedFreeSpace: projectedFreeSpace,
            status: status,
            hasUnresolvedInstallSize: hasUnresolvedInstallSize
        )
    }
}
