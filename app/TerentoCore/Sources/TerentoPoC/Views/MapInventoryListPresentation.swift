import Foundation

struct MapInventoryProviderOption: Identifiable, Equatable, Sendable {
    let id: String
    let title: String
}

/// Local read-only projection. Item identity, grouping and lifecycle authority
/// always come from the original inventory, never from search text.
struct MapInventoryListPresentationIndex: Sendable {
    private let inventory: MapLifecycleInventory
    private let searchByID: [String: String]
    private let providerByID: [String: String]
    let providerOptions: [MapInventoryProviderOption]

    init(inventory: MapLifecycleInventory) {
        self.inventory = inventory
        var search: [String: String] = [:]
        var providers: [String: String] = [:]
        var options: [String: String] = [:]
        for group in inventory.providerGroups where !group.items.isEmpty {
            let providerID = MapIdentity.normalizeProvider(group.providerId)
            guard !providerID.isEmpty else { continue }
            for item in group.items {
                let filterID = MapProviderDisplay.filterID(providerID: providerID, regionID: item.region)
                providers[item.id] = filterID
                options[filterID] = MapProviderDisplay.title(providerID: providerID,
                    regionID: item.region, fallback: group.title)
            }
        }
        for item in inventory.otherMaps where item.sourceKind == .provider
            && item.classification == .externalRecognized {
            guard let name = item.provider, !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { continue }
            let providerID = MapIdentity.normalizeProvider(name)
            guard !providerID.isEmpty else { continue }
            let filterID = MapProviderDisplay.filterID(providerID: providerID, regionID: item.region)
            providers[item.id] = filterID
            if options[filterID] == nil {
                options[filterID] = MapProviderDisplay.title(providerID: providerID,
                    regionID: item.region, fallback: name)
            }
        }
        for item in inventory.providerGroups.flatMap(\.items) + inventory.otherMaps {
            search[item.id] = Self.searchText(item)
        }
        searchByID = search
        providerByID = providers
        providerOptions = options.map { MapInventoryProviderOption(id: $0.key, title: $0.value) }
            .sorted {
                let order = $0.title.localizedCaseInsensitiveCompare($1.title)
                return order == .orderedSame ? $0.id < $1.id : order == .orderedAscending
            }
    }

    func filtered(query: String, providerID: String = "") -> MapLifecycleInventory {
        let terms = Self.fold(query).split(whereSeparator: \.isWhitespace).map(String.init)
        if terms.isEmpty && providerID.isEmpty { return inventory }
        let provider = MapIdentity.normalizeProvider(providerID)
        func matches(_ item: MapLifecycleItem) -> Bool {
            (providerID.isEmpty || providerByID[item.id] == provider)
                && terms.allSatisfy { searchByID[item.id, default: ""].contains($0) }
        }
        return MapLifecycleInventory(
            providerGroups: inventory.providerGroups.compactMap { group in
                let items = group.items.filter(matches)
                guard !items.isEmpty else { return nil }
                return MapLifecycleProviderGroup(id: group.id, providerId: group.providerId,
                    title: group.title, items: items)
            },
            otherMaps: inventory.otherMaps.filter(matches)
        )
    }

    private static func fold(_ value: String) -> String {
        value.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: Locale(identifier: "en_US_POSIX"))
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private static func searchText(_ item: MapLifecycleItem) -> String {
        // Imported maps keep their user-chosen display name. Never inspect
        // filenames, filesystem paths or opaque imported region identifiers.
        var title = item.title
        if title.lowercased().hasSuffix(".img") { title = String(title.dropLast(4)) }
        guard item.sourceKind == .provider else { return fold(title) }
        title = MapDisplayNameNormalizer.normalize(title, providerID: item.provider)
        if let provider = item.provider, !provider.isEmpty {
            title = title.replacingOccurrences(of: #"(?i)\b"# + NSRegularExpression.escapedPattern(for: provider) + #"\b"#,
                with: "", options: .regularExpression)
        }
        title = title.replacingOccurrences(of: #"(?i)\s*\([^)]*(?:contours?|IGN|latin1|UTF-?8|ASCII|style)[^)]*\)"#,
            with: "", options: .regularExpression)
        title = title.replacingOccurrences(of: #"(?i)\b(?:IGN|contours?|courbes|latin1|UTF-?8|ASCII|style)\b"#,
            with: "", options: .regularExpression)
        // Display metadata can contain a release suffix; it is not geography.
        for version in [item.rawVersion, item.version?.description].compactMap({ $0 }) where !version.isEmpty {
            title = title.replacingOccurrences(of: version, with: "", options: .caseInsensitive)
        }
        var terms = [title]
        // Only whole geographic country codes are accepted from region metadata.
        if let region = item.region, (region.count == 2 || region.count == 3),
           region.allSatisfy({ $0.isASCII && $0.isLetter }),
           let name = Locale(identifier: "en").localizedString(forRegionCode: region.uppercased()), name != region.uppercased() {
            terms += [region, name]
        }
        return fold(terms.joined(separator: " "))
    }
}

/// Text of the Install flow's Downloading step. It follows the step's own
/// state: acquisition and phase publish separately, so a finished step could
/// otherwise still read "Waiting to download" with "Zero KB of …".
enum InstallationDownloadStepPresentation {
    static func detail(customOnly: Bool, stepIsComplete: Bool, isDownloading: Bool,
                       downloadedSize: String? = nil) -> String {
        if customOnly { return "Custom map is already on this Mac" }
        if stepIsComplete { return downloadedSize.map { "\($0) downloaded" } ?? "Download complete" }
        if isDownloading { return "Downloading the map package to this Mac" }
        return "Waiting to download the selected map"
    }

    /// The phase the step list shows. Before a provider package downloads, the
    /// engine reports `.preparing` while it resolves the package, which drew
    /// Downloading as complete and then stepped back to it. While resolving, the
    /// list shows the Downloading step as current. The engine phase is unchanged.
    static func displayedPhase(_ phase: InstallationProcessPhase,
                               resolvingPackage: Bool,
                               customOnly: Bool) -> InstallationProcessPhase {
        guard !customOnly, phase == .preparing, resolvingPackage else { return phase }
        return .downloading
    }

    /// The byte line appears once bytes have arrived; ByteCountFormatter
    /// writes zero as "Zero KB".
    static func showsByteLine(current: UInt64, total: UInt64) -> Bool {
        total > 0 && current > 0
    }
}

/// The Finishing step's bar. While the transferred map is read back (the
/// "X of Y checked" line), the bar shows the checked bytes, 0-100 %. The other
/// Finishing waits are not measured, so the bar is indeterminate for them.
/// The bar never moves backwards: the engine's phase progress only grows
/// (0.05 + checked fraction × 0.20 during the read-back) and is its floor.
enum InstallationFinishingStepPresentation {
    /// The phase progress below which Finishing is still reading the map back.
    static let readBackPhaseLimit = 0.25
    static let readBackPhaseStart = 0.05
    static let readBackPhaseSpan = 0.20

    static func readBackFraction(phaseProgress: Double?,
                                 checkedBytes: UInt64?,
                                 totalBytes: UInt64?) -> Double? {
        let phase = phaseProgress ?? 0
        guard phase < readBackPhaseLimit,
              let checkedBytes, let totalBytes, totalBytes > 0 else { return nil }
        let checked = Double(checkedBytes) / Double(totalBytes)
        let reached = (phase - readBackPhaseStart) / readBackPhaseSpan
        return min(1, max(0, checked, reached))
    }
}
