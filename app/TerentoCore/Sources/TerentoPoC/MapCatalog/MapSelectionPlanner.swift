import Foundation

enum MapSelectionAction: String, Equatable, Sendable {
    case install
    case update
    case noAction
    case blocked
}

enum InstallationPlanStatus: String, Equatable, Sendable {
    case noSelection = "NO_SELECTION"
    case ready = "READY"
    case blocked = "BLOCKED"
}

/// The single catalog-backed row used by the Choose screen. It deliberately
/// contains presentation-ready outcomes, rather than device ownership or
/// transport details.
struct MapSelectionItem: Identifiable, Equatable, Sendable {
    let id: String
    let package: MapPackage
    let comparison: MapComparison
    let displayName: String
    let installSizeBytes: UInt64?
    let lifecycleAction: MapSelectionAction
    let canonicalRegionIdentity: CanonicalMapRegionIdentity?
    let acquisitionAvailability: MapAcquisitionAvailability
    let preflightStatus: InstallationPreflightStatus?
    let isRecommended: Bool
    var preflightReason: String? = nil

    var title: String {
        displayName
    }

    /// Provider rows always expose the provider and catalog release together.
    /// This keeps the country title provider-neutral while retaining enough
    /// context to distinguish identical regions in an `All providers` view.
    var providerVersionLabel: String? {
        guard package.sourceKind == .provider else { return nil }
        let providerName = comparison.providerName.trimmingCharacters(
            in: .whitespacesAndNewlines
        )
        var parts: [String] = []
        if !providerName.isEmpty {
            parts.append(MapProviderDisplay.title(providerID: package.providerId, regionID: package.canonicalRegionId, fallback: providerName))
        }
        if let versionLabel = package.displayVersionLabel {
            parts.append(versionLabel)
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    /// Install-list status of a catalog row that is already on the device.
    /// Update itself stays in Manage maps. `updateOffered` is true only when
    /// Manage maps really offers a safe Update for this map.
    func alreadyInstalledDetail(updateOffered: Bool) -> String {
        guard comparison.status == .updateAvailable, let installed = comparison.installedMap else {
            return "Already installed"
        }
        let installedLabel = installed.version.map { "Installed \($0.description)" } ?? "Installed"
        return updateOffered
            ? "\(installedLabel) · Update in Manage maps"
            : "\(installedLabel) · Newer release available"
    }

    var action: MapSelectionAction { lifecycleAction }

    /// Optional artifacts are exposed only after they have an independently
    /// validated source and exact install size. A provider without such an
    /// artifact keeps the normal one-row experience.
    var usableOptionalArtifacts: [MapArtifact] {
        package.optionalArtifacts.filter(\.isUsableOptionalSelection)
    }

    var acquisitionAccessibilityLabel: String? {
        guard acquisitionAvailability != .available,
              let explanation = acquisitionAvailability.detailedExplanation else {
            return nil
        }
        return "\(title). Map download unavailable. \(explanation)"
    }

    var installedVersionLabel: String? {
        guard let installedMap = comparison.installedMap else {
            return nil
        }

        return installedMap.version?.description ?? installedMap.rawVersion
    }

    var userStatus: String {
        switch comparison.status {
        case .notInstalled:
            return installSizeBytes == nil ? "Size calculated before installation" : ""
        case .updateAvailable:
            return "Update available · \(installedVersionLabel ?? "Version unavailable") → \(package.displayVersionLabel ?? "Version unavailable")"
        case .upToDate:
            return "Installed · Up to date"
        case .newerInstalled:
            return "Newer version installed"
        case .unknown:
            return "Version unavailable"
        }
    }

    var isSelectable: Bool {
        guard package.mainArtifact?.validationState != .unavailable,
              package.mainArtifact?.validationState != .failed else { return false }
        guard acquisitionAvailability == .available else { return false }
        switch action {
        case .install:
            return preflightStatus == .readyNewInstall
                || preflightStatus == .blockedUnknownInstallSize
        case .update:
            return false
        case .noAction, .blocked:
            return false
        }
    }
}

struct SelectedMapPackagePlan: Equatable, Sendable {
    let item: MapSelectionItem
    let selection: MapPackageSelection
    let artifactPlan: MapArtifactPlan

    init(
        item: MapSelectionItem,
        selectedOptionalArtifactIDs: Set<String> = []
    ) throws {
        let selection = try MapPackageSelection(
            package: item.package,
            selectedOptionalArtifactIDs: selectedOptionalArtifactIDs
        )
        self.item = item
        self.selection = selection
        self.artifactPlan = item.package.artifactPlan(
            includingOptionalArtifactIDs: selection.selectedOptionalArtifactIDs
        )
    }
}

/// A domain result passed from Choose to the next workflow step. The view does
/// not calculate sizes, conflicts, or whether a selection may continue.
struct InstallationPlan: Equatable, Sendable {
    /// One installation operation reports at most this many map results.
    /// Must equal the server's `selectedMapCount <= 100` diagnostic bound
    /// (backend `compatibility_evidence.py`); a larger batch would make every
    /// diagnostic of the operation invalid.
    static let maximumMapsPerOperation = 100
    static let tooManyMapsReason = "Select up to 100 maps at a time."

    let selectedItems: [MapSelectionItem]
    let selectedPackagePlans: [SelectedMapPackagePlan]
    let installItems: [MapSelectionItem]
    let updateItems: [MapSelectionItem]
    let noActionItems: [MapSelectionItem]
    let blockedItems: [MapSelectionItem]
    let storagePlan: StoragePlan
    let status: InstallationPlanStatus
    let reason: String

    var canContinue: Bool {
        status == .ready
            && !installItems.isEmpty
            && updateItems.isEmpty
            && blockedItems.isEmpty
            && storagePlan.isAllowed
    }
}

struct MapRegionRecommendation: Sendable {
    private static let alpha2ToAlpha3: [String: String] = [
        "AT": "AUT",
        "BE": "BEL",
        "CZ": "CZE",
        "DE": "DEU",
        "DK": "DNK",
        "EE": "EST",
        "FI": "FIN",
        "FR": "FRA",
        "GB": "GBR",
        "IE": "IRL",
        "LT": "LTU",
        "LU": "LUX",
        "LV": "LVA",
        "NL": "NLD",
        "NO": "NOR",
        "PL": "POL",
        "SE": "SWE",
        "SK": "SVK"
    ]

    /// Uses only the Mac's locale region. It never asks for location access,
    /// reads GPS data, or sends the region anywhere.
    static func regionID(
        systemRegionCode: String?,
        comparisons: [MapComparison]
    ) -> String? {
        guard let systemRegionCode else {
            return nil
        }

        let normalized = systemRegionCode.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        let candidate = alpha2ToAlpha3[normalized] ?? normalized

        return comparisons.first {
            MapIdentity.normalizeRegion($0.catalogMap.regionId) == candidate
        }?.catalogMap.regionId
    }

    /// The ISO 3166-1 alpha-2 country of the Mac's locale region, or nil for
    /// a region that is not a country (for example "419" or "001").
    static func countryCode(systemRegionCode: String?) -> String? {
        guard let code = systemRegionCode?
            .trimmingCharacters(in: .whitespacesAndNewlines).uppercased(),
              code.count == 2, code.allSatisfy({ $0.isASCII && $0.isLetter }) else {
            return nil
        }
        return code
    }

    /// Names providers use for a country where the English locale name
    /// differs. Metadata only: it never changes identity, policy or ownership.
    private static let countryNameAliases: [String: [String]] = [
        "BA": ["Bosnia-Herzegovina", "Bosnia and Herzegovina"],
        "CI": ["Ivory Coast"],
        "CZ": ["Czech Republic", "Czechia"],
        "GB": ["Great Britain", "United Kingdom"],
        "KR": ["South Korea"],
        "MK": ["Macedonia", "North Macedonia"],
        "RU": ["Russia"],
        "TR": ["Turkey", "Türkiye"],
        "US": ["United States", "USA"]
    ]

    private static func nameKey(_ value: String) -> String {
        value.folding(options: [.caseInsensitive, .diacriticInsensitive],
                      locale: Locale(identifier: "en_US_POSIX"))
            .filter { $0.isLetter || $0.isNumber }
    }

    /// True when the package is one provider's map of exactly that whole
    /// country, so every provider's map of the user's country is recommended,
    /// not only the provider whose region id happens to be an ISO code.
    /// - A catalog row with country codes must be a `country` row for exactly
    ///   that one country; subregions and multi-country maps never match.
    /// - A row without country codes (as several providers publish them)
    ///   matches only when its displayed name is the country's own name, so
    ///   "Germany North" or "Alps" never match.
    static func isWholeCountryMap(
        _ package: MapPackage,
        displayName: String,
        countryCode: String
    ) -> Bool {
        guard package.sourceKind == .provider else { return false }
        let country = countryCode.uppercased()
        let codes = package.countryCodes
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).uppercased() }
            .filter { !$0.isEmpty }
        if !codes.isEmpty {
            return package.regionKind == .country && codes == [country]
        }
        let key = nameKey(displayName)
        guard !key.isEmpty else { return false }
        var names = countryNameAliases[country] ?? []
        if let localized = Locale(identifier: "en_US_POSIX").localizedString(forRegionCode: country) {
            names.append(localized)
        }
        return names.contains { nameKey($0) == key }
    }
}

struct MapSelectionPlanner: Sendable {
    private let storagePlanner: StoragePlanner
    private let acquisitionPolicy = MapPackageAcquisitionPolicyResolver()

    init(storagePlanner: StoragePlanner = StoragePlanner()) {
        self.storagePlanner = storagePlanner
    }

    func items(
        comparisons: [MapComparison],
        preflightStatuses: [String: InstallationPreflightStatus],
        recommendedRegionID: String?,
        providerIDs: Set<String>? = nil,
        preflightReasons: [String: String] = [:],
        recommendedCountryCode: String? = nil
    ) -> [MapSelectionItem] {
        var uniqueComparisons: [String: MapComparison] = [:]
        let normalizedProviderIDs = providerIDs.map {
            Set($0.map(MapIdentity.normalizeProvider))
        }
        let displayNames = MapDisplayNameNormalizer.displayNames(
            for: comparisons.map(\.catalogMap)
        )

        for comparison in comparisons {
            if let normalizedProviderIDs,
               !normalizedProviderIDs.contains(
                   MapIdentity.normalizeProvider(comparison.catalogMap.providerId)
               ) {
                continue
            }

            let identityKey = MapCatalogIdentityKey.make(
                provider: comparison.catalogMap.providerId,
                region: comparison.catalogMap.regionId,
                identifier: comparison.catalogMap.identifier,
                fallback: comparison.catalogMap.id,
                namespace: "selection"
            )

            // Collapse only exact package duplicates. Regional variants with
            // real identifiers remain distinct rows.
            uniqueComparisons[identityKey] = uniqueComparisons[identityKey] ?? comparison
        }

        return uniqueComparisons.values
            .map { comparison in
                let package = comparison.catalogMap
                let identity = acquisitionPolicy.canonicalIdentity(for: package)
                let availability = acquisitionPolicy.availability(for: package)
                let displayName = availability == .withheldCrimea
                    ? "Crimea"
                    : displayNames[package.id]
                        ?? MapDisplayNameNormalizer.normalize(
                            package.name,
                            providerID: package.providerId
                        )
                let matchesRegionID = recommendedRegionID.map {
                    MapIdentity.normalizeRegion(comparison.catalogMap.regionId)
                        == MapIdentity.normalizeRegion($0)
                } ?? false
                let matchesCountry = recommendedCountryCode.map {
                    MapRegionRecommendation.isWholeCountryMap(
                        package, displayName: displayName, countryCode: $0)
                } ?? false
                return MapSelectionItem(
                    id: package.id,
                    package: package,
                    comparison: comparison,
                    displayName: displayName,
                    installSizeBytes: package.defaultArtifactPlan.installSizeBytes
                        ?? package.installSizeBytes,
                    lifecycleAction: action(for: comparison.status),
                    canonicalRegionIdentity: identity,
                    acquisitionAvailability: availability,
                    preflightStatus: preflightStatuses[comparison.id],
                    isRecommended: matchesRegionID || matchesCountry,
                    preflightReason: preflightReasons[comparison.id]
                )
            }
            .sorted { lhs, rhs in
                let lhsInstalled = lhs.comparison.installedMap != nil
                let rhsInstalled = rhs.comparison.installedMap != nil
                if lhsInstalled != rhsInstalled {
                    return lhsInstalled
                }

                if lhs.isRecommended != rhs.isRecommended {
                    return lhs.isRecommended
                }

                return lhs.title.localizedCaseInsensitiveCompare(rhs.title) == .orderedAscending
            }
    }

    func plan(
        items: [MapSelectionItem],
        selectedIDs: Set<String>,
        currentFreeSpace: UInt64,
        selectedOptionalArtifactIDs: [String: Set<String>] = [:]
    ) -> InstallationPlan {
        let selectedItems = items.filter { selectedIDs.contains($0.id) }
        let selectedItemIDs = Set(selectedItems.map(\.id))
        var selectedPackagePlans: [SelectedMapPackagePlan] = []
        var hasInvalidOptionalSelection = selectedOptionalArtifactIDs.keys.contains {
            !selectedItemIDs.contains($0)
        }
        for item in selectedItems {
            do {
                selectedPackagePlans.append(try SelectedMapPackagePlan(
                    item: item,
                    selectedOptionalArtifactIDs: selectedOptionalArtifactIDs[item.id] ?? []
                ))
            } catch {
                hasInvalidOptionalSelection = true
            }
        }
        let selectedProviderIDs = Set(
            selectedItems
                .filter { $0.package.sourceKind == .provider }
                .map { MapIdentity.normalizeProvider($0.package.providerId) }
        )
        let installItems = selectedItems.filter {
            $0.action == .install && $0.acquisitionAvailability == .available
        }
        let updateItems = selectedItems.filter { $0.action == .update }
        let noActionItems = selectedItems.filter { $0.action == .noAction }

        let blockedItems = selectedItems.filter { item in
            guard item.acquisitionAvailability == .available else { return true }
            switch item.action {
            case .install:
                return item.preflightStatus != .readyNewInstall
            case .update, .blocked, .noAction:
                return true
            }
        }

        // Install owns only new map additions. An update item can still be
        // represented in a defensive plan for lifecycle tests, but it must
        // never consume the Install screen's storage projection.
        let selectedSizes = selectedPackagePlans
            .filter {
                $0.item.action == .install
                    && $0.item.acquisitionAvailability == .available
            }
            .map { $0.artifactPlan.installSizeBytes }
        let storagePlan = storagePlanner.plan(
            currentFreeSpace: currentFreeSpace,
            selectedMapSizes: selectedSizes
        )

        let status: InstallationPlanStatus
        let reason: String

        if BBBikeProviderAdapter.selectionConflicts(selectedItems.map(\.package)) {
            status = .blocked
            reason = BBBikeProviderAdapter.coexistenceReason
        } else if let osmapaReason = OSMapaProviderAdapter.selectionConflictReason(selectedItems.map(\.package)) {
            status = .blocked
            reason = osmapaReason
        } else if let tmzReason = TMZProviderAdapter.selectionConflictReason(selectedItems.map(\.package)) {
            status = .blocked
            reason = tmzReason
        } else if hasInvalidOptionalSelection {
            status = .blocked
            reason = "One selected map component is no longer available. Refresh the catalog and try again."
        } else if selectedItems.isEmpty {
            status = .noSelection
            reason = "Select a map to continue."
        } else if selectedItems.count > InstallationPlan.maximumMapsPerOperation {
            status = .blocked
            reason = InstallationPlan.tooManyMapsReason
        } else if selectedProviderIDs.count > 1 {
            status = .blocked
            reason = "Select maps from one provider at a time."
        } else if selectedItems.contains(where: { $0.acquisitionAvailability != .available }) {
            status = .blocked
            reason = "Downloads are not offered for this region under Terento's current policy."
        } else if !updateItems.isEmpty {
            status = .blocked
            reason = "Map updates require a separate safe replacement step."
        } else if storagePlan.status == .blockedUnknownInstallSize {
            status = .blocked
            reason = "The selected map size will be calculated before installation approval."
        } else if storagePlan.status == .blockedInsufficientSpace {
            status = .blocked
            reason = "There is not enough space available for this selection."
        } else if !noActionItems.isEmpty || !blockedItems.isEmpty {
            status = .blocked
            reason = "Choose a map that is ready to install."
        } else if !storagePlan.isAllowed {
            status = .blocked
            reason = "There is not enough space available for this selection."
        } else {
            status = .ready
            reason = "The selected maps are ready for the next step."
        }

        return InstallationPlan(
            selectedItems: selectedItems,
            selectedPackagePlans: selectedPackagePlans,
            installItems: installItems,
            updateItems: updateItems,
            noActionItems: noActionItems,
            blockedItems: blockedItems,
            storagePlan: storagePlan,
            status: status,
            reason: reason
        )
    }

    private func action(for status: MapStatus) -> MapSelectionAction {
        switch status {
        case .notInstalled:
            return .install
        case .updateAvailable:
            return .update
        case .upToDate, .newerInstalled:
            return .noAction
        case .unknown:
            return .blocked
        }
    }
}
