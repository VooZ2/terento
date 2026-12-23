import Foundation

enum MapRegionKind: String, Codable, Equatable, Sendable {
    case country
    case multiCountry
    case subregion
    case custom

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer().decode(String.self)
        let normalized = value
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
        let kind: MapRegionKind?
        switch normalized {
        case "country": kind = .country
        case "multicountry", "multi-country", "multi_country": kind = .multiCountry
        case "subregion": kind = .subregion
        case "custom": kind = .custom
        default: kind = nil
        }
        guard let kind else {
            throw DecodingError.dataCorruptedError(
                in: try decoder.singleValueContainer(),
                debugDescription: "Unknown map region kind: \(value)"
            )
        }
        self = kind
    }
}

enum MapSourceKind: String, Codable, Equatable, Sendable {
    case provider
    case custom
}

enum MapArtifactKind: String, Codable, Equatable, Hashable, Sendable {
    case main
    case contours

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer().decode(String.self)
        guard let kind = Self(rawValue: value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()) else {
            throw DecodingError.dataCorruptedError(
                in: try decoder.singleValueContainer(),
                debugDescription: "Unknown map artifact kind: \(value)"
            )
        }
        self = kind
    }
}

enum MapArtifactValidationState: String, Codable, Equatable, Sendable {
    case notValidated
    case validating
    case validated
    case unavailable
    case failed
}

/// Provider-native release information is intentionally string-based. A
/// provider may publish a date, a build identifier, or a semantic release
/// label; none of those formats should be forced into Freizeitkarte's
/// year/month comparison model.
struct MapReleaseMetadata: Codable, Equatable, Sendable {
    let releaseId: String?
    let versionLabel: String?
    let generatedAt: String?
    let sourceUpdatedAt: String?
}

/// One downloadable or locally staged map payload. `required` allows a
/// package to expose an optional contours companion without making the main
/// map unavailable when that companion is missing.
struct MapArtifact: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let source: MapSourceKind
    let kind: MapArtifactKind
    let required: Bool
    let providerId: String?
    let providerRegionId: String?
    let canonicalRegionId: String?
    let version: MapVersion?
    let releaseMetadata: MapReleaseMetadata?
    let sourceURL: URL?
    let localURL: URL?
    let sizeBytes: UInt64?
    let downloadSizeBytes: UInt64?
    let checksum: String?
    let validationState: MapArtifactValidationState
    let sourceProof: BBBikeSourceProof?
    let osmapaSourceProof: OSMapaSourceProof?
    let luckyMapsSourceProof: LuckyMapsSourceProof?
    let openFietsMapSourceProof: OpenFietsMapSourceProof?
    let tmzSourceProof: TMZSourceProof?
    /// The catalog sent a non-null `sourceProof`, even one neither proof type
    /// could decode. An unavailable artifact must not carry one at all.
    let carriesSourceProof: Bool

    init(
        id: String,
        source: MapSourceKind = .provider,
        kind: MapArtifactKind,
        required: Bool,
        providerId: String? = nil,
        providerRegionId: String? = nil,
        canonicalRegionId: String? = nil,
        version: MapVersion? = nil,
        releaseMetadata: MapReleaseMetadata? = nil,
        sourceURL: URL? = nil,
        localURL: URL? = nil,
        sizeBytes: UInt64? = nil,
        downloadSizeBytes: UInt64? = nil,
        checksum: String? = nil,
        validationState: MapArtifactValidationState = .notValidated,
        sourceProof: BBBikeSourceProof? = nil,
        osmapaSourceProof: OSMapaSourceProof? = nil,
        luckyMapsSourceProof: LuckyMapsSourceProof? = nil,
        openFietsMapSourceProof: OpenFietsMapSourceProof? = nil,
        tmzSourceProof: TMZSourceProof? = nil,
        carriesSourceProof: Bool? = nil
    ) {
        self.id = id
        self.source = source
        self.kind = kind
        self.required = required
        self.providerId = providerId
        self.providerRegionId = providerRegionId
        self.canonicalRegionId = canonicalRegionId
        self.version = version
        self.releaseMetadata = releaseMetadata
        self.sourceURL = sourceURL
        self.localURL = localURL
        self.sizeBytes = sizeBytes
        self.downloadSizeBytes = downloadSizeBytes
        self.checksum = checksum
        self.validationState = validationState
        self.sourceProof = sourceProof
        self.osmapaSourceProof = osmapaSourceProof
        self.luckyMapsSourceProof = luckyMapsSourceProof
        self.openFietsMapSourceProof = openFietsMapSourceProof
        self.tmzSourceProof = tmzSourceProof
        self.carriesSourceProof = carriesSourceProof
            ?? (sourceProof != nil || osmapaSourceProof != nil || luckyMapsSourceProof != nil
                || openFietsMapSourceProof != nil || tmzSourceProof != nil)
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case source
        case kind
        case required
        case providerId
        case providerRegionId
        case canonicalRegionId
        case version
        case releaseMetadata
        case sourceURL
        case localURL
        case sizeBytes
        case downloadSizeBytes
        case checksum
        case validationState
        case sourceProof
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.init(
            id: try container.decode(String.self, forKey: .id),
            source: try container.decodeIfPresent(MapSourceKind.self, forKey: .source) ?? .provider,
            kind: try container.decodeIfPresent(MapArtifactKind.self, forKey: .kind) ?? .main,
            required: try container.decodeIfPresent(Bool.self, forKey: .required) ?? true,
            providerId: try container.decodeIfPresent(String.self, forKey: .providerId),
            providerRegionId: try container.decodeIfPresent(String.self, forKey: .providerRegionId),
            canonicalRegionId: try container.decodeIfPresent(String.self, forKey: .canonicalRegionId),
            version: try container.decodeIfPresent(MapVersion.self, forKey: .version),
            releaseMetadata: try container.decodeIfPresent(MapReleaseMetadata.self, forKey: .releaseMetadata),
            sourceURL: try container.decodeIfPresent(URL.self, forKey: .sourceURL),
            localURL: try container.decodeIfPresent(URL.self, forKey: .localURL),
            sizeBytes: try container.decodeIfPresent(UInt64.self, forKey: .sizeBytes),
            downloadSizeBytes: try container.decodeIfPresent(UInt64.self, forKey: .downloadSizeBytes),
            checksum: try container.decodeIfPresent(String.self, forKey: .checksum),
            validationState: try container.decodeIfPresent(MapArtifactValidationState.self, forKey: .validationState) ?? .notValidated,
            sourceProof: try? container.decodeIfPresent(BBBikeSourceProof.self, forKey: .sourceProof),
            osmapaSourceProof: try? container.decodeIfPresent(OSMapaSourceProof.self, forKey: .sourceProof),
            luckyMapsSourceProof: try? container.decodeIfPresent(LuckyMapsSourceProof.self, forKey: .sourceProof),
            openFietsMapSourceProof: try? container.decodeIfPresent(OpenFietsMapSourceProof.self, forKey: .sourceProof),
            tmzSourceProof: try? container.decodeIfPresent(TMZSourceProof.self, forKey: .sourceProof),
            carriesSourceProof: container.contains(.sourceProof) && (try? container.decodeNil(forKey: .sourceProof)) == false
        )
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(source, forKey: .source)
        try container.encode(kind, forKey: .kind)
        try container.encode(required, forKey: .required)
        try container.encodeIfPresent(providerId, forKey: .providerId)
        try container.encodeIfPresent(providerRegionId, forKey: .providerRegionId)
        try container.encodeIfPresent(canonicalRegionId, forKey: .canonicalRegionId)
        try container.encodeIfPresent(version, forKey: .version)
        try container.encodeIfPresent(releaseMetadata, forKey: .releaseMetadata)
        try container.encodeIfPresent(sourceURL, forKey: .sourceURL)
        try container.encodeIfPresent(localURL, forKey: .localURL)
        try container.encodeIfPresent(sizeBytes, forKey: .sizeBytes)
        try container.encodeIfPresent(downloadSizeBytes, forKey: .downloadSizeBytes)
        try container.encodeIfPresent(checksum, forKey: .checksum)
        try container.encode(validationState, forKey: .validationState)
        if let sourceProof {
            try container.encode(sourceProof, forKey: .sourceProof)
        } else if let osmapaSourceProof {
            try container.encode(osmapaSourceProof, forKey: .sourceProof)
        } else if let luckyMapsSourceProof {
            try container.encode(luckyMapsSourceProof, forKey: .sourceProof)
        } else if let openFietsMapSourceProof {
            try container.encode(openFietsMapSourceProof, forKey: .sourceProof)
        } else if let tmzSourceProof {
            try container.encode(tmzSourceProof, forKey: .sourceProof)
        } else if carriesSourceProof {
            // Keep the marker: an undecodable proof re-decodes as carried.
            try container.encode([String: String](), forKey: .sourceProof)
        }
    }
}

enum MapProviderHealth: String, Codable, Equatable, Sendable {
    case healthy
    case degraded
    case down
    case unknown

    init(apiValue: String?) {
        switch apiValue?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "healthy": self = .healthy
        case "degraded": self = .degraded
        case "down": self = .down
        default: self = .unknown
        }
    }
}

enum MapProviderLifecycleStatus: String, Codable, Equatable, Sendable {
    case active
    case paused
    case retired

    init(apiValue: String?) {
        switch apiValue?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "paused": self = .paused
        case "retired": self = .retired
        default: self = .active
        }
    }
}

/// A deliberately narrow adapter seam. Provider-specific URL and identity
/// rules stay behind this interface; acquisition, inventory, and lifecycle
/// code consume the neutral package/artifact model.
protocol MapProviderAdapter: Sendable {
    var id: String { get }
    /// Original provider download format; final write validation must match
    /// the reviewed acquisition path, independently of its IMG payload.
    var usesRawIMGDownload: Bool { get }
    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity?
    /// The identity the current client parser is expected to recover from the
    /// provider's IMG header/managed filename. This lets the catalog loader
    /// reject metadata that a released client cannot validate safely.
    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity?
}

extension MapProviderAdapter {
    var usesRawIMGDownload: Bool { false }
}

struct FreizeitkarteProviderAdapter: MapProviderAdapter, Sendable {
    let id = "freizeitkarte"

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        FreizeitkarteMapRegionIdentityMapper().map(package: package)
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        MapIdentity(provider: id, region: package.providerRegionId)
    }
}

struct OpenTopoMapProviderAdapter: MapProviderAdapter, Sendable {
    let id = "opentopomap"

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        OpenTopoMapRegionIdentityMapper().map(package: package)
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        let providerRegion = MapIdentity.normalizeRegion(package.providerRegionId)
        let parsedRegion = providerRegion == "LITHUANIA" ? "LTU" : providerRegion
        return MapIdentity(provider: id, region: parsedRegion)
    }
}

/// The French provider package token remains the identity, including variants.
struct MapRandoProviderAdapter: MapProviderAdapter, Sendable {
    let id = "maprando"
    let usesRawIMGDownload = true

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        let tokens = [package.providerRegionId, package.canonicalRegionId, package.regionId]
            .compactMap { $0 }
            .compactMap { MapIdentity(provider: id, region: $0)?.region }
        if tokens.contains(where: { $0.contains("CRIMEE") || $0.contains("CRIMEA") }) {
            return CanonicalMapRegionIdentity(countryCode: "UA", locality: "CRIMEA")
        }
        if tokens.contains(where: { $0.contains("RUSSIE") || $0.contains("RUSSIA") })
            || package.countryCodes.contains(where: { $0.uppercased() == "RU" }) {
            return CanonicalMapRegionIdentity(countryCode: "RU")
        }
        return package.countryCodes.first.map { CanonicalMapRegionIdentity(countryCode: $0) }
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        MapIdentity(provider: id, region: package.providerRegionId)
    }
}

/// OpenTopoMap publishes country names in its Garmin page while the catalog
/// keeps a stable ISO country code for product policy. This mapper is the
/// only place where that provider-specific representation is interpreted.
struct OpenTopoMapRegionIdentityMapper: Sendable {
    func map(package: MapPackage) -> CanonicalMapRegionIdentity? {
        guard MapIdentity.normalizeProvider(package.providerId) == "opentopomap" else {
            return nil
        }

        let countryCode = package.countryCodes
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).uppercased() }
            .first { $0.count == 2 || $0.count == 3 }

        if let countryCode {
            return CanonicalMapRegionIdentity(countryCode: countryCode)
        }

        // Older and partially populated OTM catalogs omitted countryCodes.
        // Keep the current acquisition policy fail-closed for the provider's
        // explicit russia/Crimea identities instead of treating them as an
        // unknown, therefore available, non-russia region.
        let identityTokens = [
            package.providerRegionId,
            package.canonicalRegionId,
            package.regionId,
            package.identifier,
            package.id
        ]
        .compactMap { $0?.uppercased() }
        .map { $0.filter { $0.isLetter || $0.isNumber } }

        if identityTokens.contains(where: { $0.contains("CRIMEA") }) {
            return CanonicalMapRegionIdentity(countryCode: "UA", locality: "CRIMEA")
        }
        if identityTokens.contains(where: { $0.contains("RUSSIA") }) {
            return CanonicalMapRegionIdentity(countryCode: "RU")
        }
        return nil
    }
}

/// The registry has no implicit/default provider. Callers supply the
/// adapters they have intentionally enabled, and presentation order is
/// deterministic and alphabetical by display name.
struct MapProviderRegistry: Sendable {
    let adapters: [any MapProviderAdapter]

    static let bundled = MapProviderRegistry(adapters: [
        FreizeitkarteProviderAdapter(),
        OpenTopoMapProviderAdapter(),
        MapRandoProviderAdapter(),
        BBBikeProviderAdapter(),
        OSMapaProviderAdapter(),
        LuckyMapsProviderAdapter(),
        OpenFietsMapProviderAdapter(),
        TMZProviderAdapter()
    ])

    init(adapters: [any MapProviderAdapter]) {
        self.adapters = adapters
    }

    func adapter(for providerId: String) -> (any MapProviderAdapter)? {
        adapters.first {
            MapIdentity.normalizeProvider($0.id) == MapIdentity.normalizeProvider(providerId)
        }
    }

    func sortedProviders(from catalog: MapCatalog) -> [MapProvider] {
        catalog.providers.sorted {
            let nameOrder = $0.name.localizedCaseInsensitiveCompare($1.name)
            if nameOrder != .orderedSame {
                return nameOrder == .orderedAscending
            }
            return MapIdentity.normalizeProvider($0.id) < MapIdentity.normalizeProvider($1.id)
        }
    }
}

struct MapProvider: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let name: String
    let website: URL?
    let attribution: String?
    let licenseURL: URL?
    let licenseInformation: String?
    let lifecycleStatus: MapProviderLifecycleStatus
    let health: MapProviderHealth
    let lastCheckedAt: Date?
    let lastSuccessfulCatalogSync: Date?
    let downloadBlockReason: String?

    init(
        id: String,
        name: String,
        website: URL?,
        attribution: String?,
        licenseURL: URL?,
        licenseInformation: String? = nil,
        lifecycleStatus: MapProviderLifecycleStatus = .active,
        health: MapProviderHealth = .unknown,
        lastCheckedAt: Date? = nil,
        lastSuccessfulCatalogSync: Date? = nil,
        downloadBlockReason: String? = nil
    ) {
        self.id = id
        self.name = name
        self.website = website
        self.attribution = attribution
        self.licenseURL = licenseURL
        self.licenseInformation = licenseInformation
        self.lifecycleStatus = lifecycleStatus
        self.health = health
        self.lastCheckedAt = lastCheckedAt
        self.lastSuccessfulCatalogSync = lastSuccessfulCatalogSync
        self.downloadBlockReason = downloadBlockReason
    }

    var allowsNewInstallCatalog: Bool {
        lifecycleStatus == .active && downloadBlockReason == nil
    }

    /// Credit lines for About. The licence text stands alone when it opens
    /// with the attribution's credit and is at least as long, so the same
    /// credit is not shown twice; otherwise both lines stay.
    var creditLines: [String] {
        guard let attribution, let licenseInformation else {
            return [attribution, licenseInformation].compactMap { $0 }
        }
        let credit = attribution.prefix { $0 != ";" && $0 != "(" }.trimmingCharacters(in: .whitespaces)
        let repeated = !credit.isEmpty && licenseInformation.hasPrefix(credit)
            && licenseInformation.count >= attribution.count
        return repeated ? [licenseInformation] : [attribution, licenseInformation]
    }

    var temporaryUnavailableReason: String? {
        if let downloadBlockReason {
            return MapAcquisitionAvailability.blocked(provider: name, reason: downloadBlockReason).detailedExplanation
        }
        guard !allowsNewInstallCatalog else { return nil }
        switch lifecycleStatus {
        case .paused, .retired:
            return "Temporarily unavailable"
        case .active:
            return health == .down ? "Temporarily unavailable" : nil
        }
    }
}

struct MapRegion: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let name: String
    let country: String?
    /// Optional for legacy callers. Catalog regions are provider-scoped when
    /// more than one provider uses the same region token.
    let providerId: String?

    init(
        id: String,
        name: String,
        country: String?,
        providerId: String? = nil
    ) {
        self.id = id
        self.name = name
        self.country = country
        self.providerId = providerId
    }
}

/// Provider-independent geographic identity used only for product policy and
/// presentation. Provider catalog values remain unchanged and continue to be
/// the source of package provenance and map matching.
struct CanonicalMapRegionIdentity: Equatable, Sendable {
    let countryCode: String
    let locality: String?

    init(countryCode: String, locality: String? = nil) {
        self.countryCode = countryCode
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .uppercased()
        let normalizedLocality = locality?
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .uppercased()
        self.locality = normalizedLocality?.isEmpty == false ? normalizedLocality : nil
    }
}

enum MapAcquisitionAvailability: Equatable, Hashable, Sendable {
    case available
    case withheldRussia
    case withheldCrimea
    case blocked(provider: String, reason: String)

    /// Install maps rows: a blocked map shows only its short status; the
    /// policy explanation for withheld regions stays.
    var installRowNote: String? {
        if case .blocked = self { return nil }
        return detailedExplanation
    }

    static let availabilityCheckFailedNotice = "Couldn't check for updates."

    /// The server or app block code, for a blocked map only.
    var blockReason: String? {
        if case .blocked(_, let reason) = self { return reason }
        return nil
    }

    /// Manage maps: a reason that applies to the whole provider, said once
    /// under its group header. One sentence; Refresh is the retry.
    var manageGroupNotice: String? {
        guard case .blocked(let provider, let reason) = self else { return nil }
        switch reason {
        case "PROVIDER_DOWN": return "\(provider) servers are unreachable."
        case "PROVIDER_RATE_LIMITED": return "\(provider) is limiting downloads."
        case "PROVIDER_PAUSED": return "\(provider) downloads are paused."
        case "STATUS_UNVERIFIED", "STATUS_STALE": return Self.availabilityCheckFailedNotice
        default: return nil
        }
    }

    /// Manage maps: a reason that applies to this map only, on the row's line 3.
    var manageRowReason: String? {
        switch self {
        case .available:
            return nil
        case .withheldRussia, .withheldCrimea:
            return detailedExplanation
        case .blocked(_, let reason):
            guard manageGroupNotice == nil else { return nil }
            switch reason {
            case "ADMIN_DISABLED": return "Downloads for this map are turned off."
            case "APP_UPDATE_REQUIRED": return "Update Terento to download this map."
            default: return "This map is unavailable."
            }
        }
    }

    var shortStatus: String? {
        switch self {
        case .available:
            return nil
        case .blocked(_, let reason) where reason == "APP_UPDATE_REQUIRED":
            return "Update Terento to download this map."
        case .blocked:
            return "Downloads temporarily unavailable."
        case .withheldRussia, .withheldCrimea:
            return "Downloads are not offered for this region under Terento's current policy."
        }
    }

    var detailedExplanation: String? {
        switch self {
        case .available:
            return nil
        case .blocked(let provider, let reason):
            switch reason {
            case "PROVIDER_DOWN": return "\(provider) map servers are currently unreachable. Try again later."
            case "PROVIDER_RATE_LIMITED": return "\(provider) is limiting downloads. Try again later."
            case "PROVIDER_PAUSED": return "\(provider) downloads are temporarily paused. Try again later."
            case "STATUS_UNVERIFIED": return "Could not check current download availability for \(provider). Try again later."
            case "APP_UPDATE_REQUIRED": return "This Terento version can't download maps from the current catalog. Update Terento, then try again."
            case "STATUS_STALE": return "\(provider) server status needs to be checked. Try again later."
            case "ADMIN_DISABLED": return "Downloads for this \(provider) map are temporarily disabled. Try again later."
            default: return "This \(provider) map is currently unavailable. Try again later."
            }
        case .withheldRussia:
            return "Terento does not offer map downloads for russia while its war of aggression against Ukraine continues."
        case .withheldCrimea:
            return "Crimea is part of Ukraine and is temporarily occupied by russia."
        }
    }
}

enum MapAcquisitionPolicyError: Error, Equatable, Sendable {
    case withheldRussia
    case withheldCrimea

    var availability: MapAcquisitionAvailability {
        switch self {
        case .withheldRussia: return .withheldRussia
        case .withheldCrimea: return .withheldCrimea
        }
    }
}

/// This is the only layer that interprets Freizeitkarte-specific package
/// tokens. Explicit Crimea aliases are resolved before the generic RUS*
/// family so Crimea cannot fall through to the russia policy result.
struct FreizeitkarteMapRegionIdentityMapper: Sendable {
    func map(package: MapPackage) -> CanonicalMapRegionIdentity? {
        guard MapIdentity.normalizeProvider(package.providerId) == "freizeitkarte" else {
            return nil
        }

        let tokens = [package.identifier, package.regionId, package.id]
            .compactMap { value -> String? in
                guard let value else { return nil }
                let normalized = normalize(value)
                return normalized.isEmpty ? nil : normalized
            }

        if tokens.contains("RUS-CRIMEA") {
            return CanonicalMapRegionIdentity(countryCode: "UA", locality: "CRIMEA")
        }

        if let russiaToken = tokens.first(where: { $0.hasPrefix("RUS") }) {
            let locality = String(russiaToken.dropFirst(3))
                .trimmingCharacters(in: CharacterSet(charactersIn: "-"))
            return CanonicalMapRegionIdentity(
                countryCode: "RU",
                locality: locality.isEmpty ? nil : locality
            )
        }

        for token in tokens {
            let components = token.split(separator: "-", omittingEmptySubsequences: true)
            guard let country = components.first,
                  country.count == 3,
                  country.allSatisfy({ $0.isASCII && $0.isLetter }) else {
                continue
            }

            let locality = components.dropFirst().isEmpty
                ? nil
                : components.dropFirst().joined(separator: "-")
            return CanonicalMapRegionIdentity(
                countryCode: String(country),
                locality: locality
            )
        }

        return nil
    }

    private func normalize(_ value: String) -> String {
        var normalized = value
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .uppercased()
            .replacingOccurrences(of: "_", with: "-")
            .replacingOccurrences(of: "+", with: "-")

        if normalized.hasPrefix("FREIZEITKARTE-") {
            normalized.removeFirst("FREIZEITKARTE-".count)
        }

        while normalized.contains("--") {
            normalized = normalized.replacingOccurrences(of: "--", with: "-")
        }
        return normalized.trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    }
}

/// Product policy consumes only canonical identity and has no knowledge of
/// Freizeitkarte identifiers, catalog records, downloads, or device state.
struct MapAcquisitionPolicy: Sendable {
    func availability(
        for identity: CanonicalMapRegionIdentity?
    ) -> MapAcquisitionAvailability {
        guard let identity else { return .available }
        if identity.countryCode == "UA", identity.locality == "CRIMEA" {
            return .withheldCrimea
        }
        if identity.countryCode == "RU" {
            return .withheldRussia
        }
        return .available
    }

    func validate(_ identity: CanonicalMapRegionIdentity?) throws {
        switch availability(for: identity) {
        case .available, .blocked:
            return
        case .withheldRussia:
            throw MapAcquisitionPolicyError.withheldRussia
        case .withheldCrimea:
            throw MapAcquisitionPolicyError.withheldCrimea
        }
    }
}

/// Composes provider mapping with the provider-independent policy. Unknown
/// non-russia identities remain available rather than being guessed.
struct MapPackageAcquisitionPolicyResolver: Sendable {
    private let providerRegistry: MapProviderRegistry
    private let policy = MapAcquisitionPolicy()

    init(
        adapters: [any MapProviderAdapter] = MapProviderRegistry.bundled.adapters
    ) {
        self.providerRegistry = MapProviderRegistry(adapters: adapters)
    }

    func canonicalIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        providerRegistry
            .adapter(for: package.providerId)?
            .canonicalRegionIdentity(for: package)
    }

    func availability(for package: MapPackage) -> MapAcquisitionAvailability {
        let regional = policy.availability(for: canonicalIdentity(for: package))
        guard regional == .available else { return regional }
        guard let reason = package.downloadBlockReason else { return .available }
        return .blocked(provider: MapProviderDisplay.downloadName(package.providerId), reason: reason)
    }

    func validate(package: MapPackage) throws {
        try policy.validate(canonicalIdentity(for: package))
    }
}

struct MapPackage: Codable, Equatable, Identifiable, Sendable {
    private(set) var downloadBlockReason: String?
    let sourceKind: MapSourceKind
    let id: String
    let providerId: String
    let regionId: String
    /// The provider's own region/package token. It is kept separate from
    /// the catalog grouping field for providers that publish subregions or
    /// multiple packages under one broad region.
    let providerRegionId: String
    /// Stable Terento identity used for joins, filenames, and manifests.
    /// Providers may supply this explicitly; legacy catalogs derive it from
    /// `identifier` or `regionId`.
    let canonicalRegionId: String
    let name: String
    let version: MapVersion
    /// Backwards-compatible catalog size. Existing documents use this for the
    /// provider package (usually the download/archive) size.
    let sizeBytes: UInt64
    /// Explicit package size when the catalog contract provides it.
    let downloadSizeBytes: UInt64?
    /// Optional metadata-only hint. Acquisition always measures the IMG.
    let installSizeBytes: UInt64?
    let sourceURL: URL?
    let releaseDate: String?
    let identifier: String?
    let mapType: String?
    let geographicRegionId: String?
    let countryCodes: [String]
    let regionKind: MapRegionKind
    let tags: [String]
    let capabilities: [String]
    let releaseMetadata: MapReleaseMetadata?
    let artifacts: [MapArtifact]
    /// Distinguishes explicit artifact metadata from the compatibility main
    /// artifact synthesized for legacy package records.
    let hasExplicitArtifactCollection: Bool

    init(
        id: String,
        providerId: String,
        regionId: String,
        name: String,
        version: MapVersion,
        sizeBytes: UInt64,
        sourceURL: URL?,
        releaseDate: String?,
        identifier: String?,
        downloadSizeBytes: UInt64? = nil,
        installSizeBytes: UInt64? = nil,
        providerRegionId: String? = nil,
        canonicalRegionId: String? = nil,
        mapType: String? = nil,
        geographicRegionId: String? = nil,
        countryCodes: [String] = [],
        regionKind: MapRegionKind = .country,
        tags: [String] = [],
        capabilities: [String] = [],
        releaseMetadata: MapReleaseMetadata? = nil,
        artifacts: [MapArtifact]? = nil,
        sourceKind: MapSourceKind = .provider,
        downloadBlockReason: String? = nil
    ) {
        self.downloadBlockReason = downloadBlockReason
        self.sourceKind = sourceKind
        self.id = id
        self.providerId = providerId
        self.regionId = regionId
        let resolvedProviderRegionId = Self.nonEmpty(providerRegionId)
            ?? Self.nonEmpty(identifier)
            ?? regionId
        self.providerRegionId = resolvedProviderRegionId
        self.canonicalRegionId = Self.resolvedCanonicalRegionID(
            providerId: providerId,
            providerRegionId: resolvedProviderRegionId,
            explicitCanonicalRegionId: canonicalRegionId
        )
        self.name = name
        self.version = version
        self.sizeBytes = sizeBytes
        self.downloadSizeBytes = downloadSizeBytes ?? sizeBytes
        self.installSizeBytes = installSizeBytes
        self.sourceURL = sourceURL
        self.releaseDate = releaseDate
        self.identifier = identifier
        self.mapType = mapType
        self.geographicRegionId = geographicRegionId
        self.countryCodes = countryCodes
        self.regionKind = regionKind
        self.tags = tags
        self.capabilities = capabilities
        self.releaseMetadata = releaseMetadata
        self.hasExplicitArtifactCollection = artifacts != nil
        self.artifacts = artifacts ?? [
            MapArtifact(
                id: "\(id)-main",
                source: sourceKind,
                kind: .main,
                required: true,
                providerId: providerId,
                providerRegionId: resolvedProviderRegionId,
                canonicalRegionId: self.canonicalRegionId,
                version: version,
                releaseMetadata: releaseMetadata,
                sourceURL: sourceURL,
                sizeBytes: installSizeBytes ?? sizeBytes,
                downloadSizeBytes: downloadSizeBytes ?? sizeBytes
            )
        ]
    }

    var requiredMainArtifactUnavailable: Bool {
        mainArtifact == nil || mainArtifact?.validationState == .failed
            || mainArtifact?.validationState == .unavailable
    }

    func withUnverifiedDownloadAvailability() -> MapPackage {
        withLocalDownloadBlock("STATUS_UNVERIFIED")
    }

    /// The current remote catalog is incompatible with this app version.
    func withAppUpdateRequiredDownloadAvailability() -> MapPackage {
        withLocalDownloadBlock("APP_UPDATE_REQUIRED")
    }

    private func withLocalDownloadBlock(_ reason: String) -> MapPackage {
        var copy = self
        if copy.sourceKind == .provider && copy.downloadBlockReason == nil {
            copy.downloadBlockReason = reason
        }
        return copy
    }

    var downloadURL: URL? {
        sourceURL ?? mainArtifact?.sourceURL
    }

    var expectedDownloadSizeBytes: UInt64? {
        downloadSizeBytes ?? sizeBytes
    }

    var identity: MapIdentity? {
        MapIdentity(provider: providerId, region: canonicalRegionId)
    }

    var mainArtifact: MapArtifact? {
        artifacts.first(where: { $0.kind == .main })
    }

    /// Provider-native labels are intended for user-facing display. The
    /// normalized version remains available for comparisons and update logic.
    var displayVersionLabel: String? {
        if let label = releaseMetadata?.versionLabel?.trimmingCharacters(
            in: .whitespacesAndNewlines
        ), Self.isUserFacingReleaseLabel(label), !Self.isReleaseNumberOfYear(label) {
            return label
        }

        // 2000-01 was the historical API serializer fallback. It is not a
        // real map version and must never reach the user-facing UI.
        guard version.year != 2000 || version.month != 1 else {
            return nil
        }
        return version.description
    }

    /// Freizeitkarte names its releases "3/2026": the third release of 2026,
    /// not March. Its maps say "Release 26.09" (the OpenStreetMap data month),
    /// which is the normalized `version`, so the list shows that instead and
    /// Install maps, Manage maps and Remove name the same release.
    private static func isReleaseNumberOfYear(_ value: String) -> Bool {
        let parts = value.split(separator: "/", omittingEmptySubsequences: false)
        return parts.count == 2 && (1...2).contains(parts[0].count) && parts[1].count == 4
            && parts.allSatisfy { $0.allSatisfy(\.isASCII) && $0.allSatisfy(\.isNumber) }
    }

    private static func isUserFacingReleaseLabel(_ value: String) -> Bool {
        let normalized = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !normalized.isEmpty else { return false }

        let placeholderValues: Set<String> = [
            "unknown", "n/a", "na", "none", "null", "2000-01", "1970-01"
        ]
        guard !placeholderValues.contains(normalized.lowercased()) else {
            return false
        }

        let dateOrSemanticVersion = #"(?i)(?:^|\b)(?:20\d{2}[-/.](?:0?[1-9]|1[0-2])(?:[-/.](?:0?[1-9]|[12]\d|3[01]))?|(?:0?[1-9]|1[0-2])/20\d{2}|v?\d+\.\d+(?:\.\d+)?)(?:\b|$)"#
        let explicitBuildIdentifier = #"(?i)\b(?:build|release)[- _#]?[a-z0-9.-]*\d[a-z0-9.-]*\b"#
        return normalized.range(of: dateOrSemanticVersion, options: .regularExpression) != nil
            || normalized.range(of: explicitBuildIdentifier, options: .regularExpression) != nil
    }

    var optionalArtifacts: [MapArtifact] {
        artifacts.filter { !$0.required }
    }

    /// Returns a package projection for acquiring one exact artifact. Package
    /// identity and release remain unchanged; only the source and size
    /// contract are narrowed to the selected artifact.
    func acquisitionPackage(for artifact: MapArtifact) -> MapPackage {
        MapPackage(
            id: id,
            providerId: providerId,
            regionId: regionId,
            name: name,
            version: version,
            sizeBytes: artifact.downloadSizeBytes ?? artifact.sizeBytes ?? sizeBytes,
            sourceURL: artifact.sourceURL ?? sourceURL,
            releaseDate: releaseDate,
            identifier: identifier,
            downloadSizeBytes: artifact.downloadSizeBytes ?? downloadSizeBytes,
            installSizeBytes: artifact.sizeBytes,
            providerRegionId: providerRegionId,
            canonicalRegionId: canonicalRegionId,
            mapType: mapType,
            geographicRegionId: geographicRegionId,
            countryCodes: countryCodes,
            regionKind: regionKind,
            tags: tags,
            capabilities: capabilities,
            releaseMetadata: releaseMetadata,
            artifacts: [artifact],
            sourceKind: sourceKind,
            downloadBlockReason: downloadBlockReason
        )
    }

    func withArtifacts(_ artifacts: [MapArtifact]) -> MapPackage {
        MapPackage(
            id: id,
            providerId: providerId,
            regionId: regionId,
            name: name,
            version: version,
            sizeBytes: sizeBytes,
            sourceURL: sourceURL,
            releaseDate: releaseDate,
            identifier: identifier,
            downloadSizeBytes: downloadSizeBytes,
            installSizeBytes: installSizeBytes,
            providerRegionId: providerRegionId,
            canonicalRegionId: canonicalRegionId,
            mapType: mapType,
            geographicRegionId: geographicRegionId,
            countryCodes: countryCodes,
            regionKind: regionKind,
            tags: tags,
            capabilities: capabilities,
            releaseMetadata: releaseMetadata,
            artifacts: artifacts,
            sourceKind: sourceKind,
            downloadBlockReason: downloadBlockReason
        )
    }

    var defaultArtifactPlan: MapArtifactPlan {
        artifactPlan()
    }

    func artifactPlan(
        includingOptionalArtifactIDs optionalArtifactIDs: Set<String> = []
    ) -> MapArtifactPlan {
        let plannedArtifacts = hasExplicitArtifactCollection || installSizeBytes != nil
            ? artifacts
            : artifacts.map { artifact in
                // `sizeBytes` is historically the archive/download size. A
                // legacy record with no measured install size must remain
                // unresolved even though its synthesized main artifact carries
                // that value.
                artifact.kind == .main ? artifact.withSize(nil) : artifact
            }
        return MapArtifactPlan(
            packageID: id,
            artifacts: plannedArtifacts,
            includingOptionalArtifactIDs: optionalArtifactIDs
        )
    }

    var hasUsableMainArtifact: Bool {
        guard let mainArtifact else { return false }
        // Existing providers retain their reviewed catalog contract, including
        // source-unavailable MapRando rows. BBBike and OSMapaPL unavailable source
        // metadata is visible but never a usable install artifact.
        if ["bbbike", "osmapa", "luckymaps", "openfietsmap", "tmz"].contains(MapIdentity.normalizeProvider(providerId)),
           mainArtifact.validationState == .unavailable || mainArtifact.validationState == .failed { return false }
        return mainArtifact.sourceURL != nil || mainArtifact.localURL != nil
    }

    func withInstallSize(_ installSizeBytes: UInt64) -> MapPackage {
        MapPackage(
            id: id,
            providerId: providerId,
            regionId: regionId,
            name: name,
            version: version,
            sizeBytes: sizeBytes,
            sourceURL: sourceURL,
            releaseDate: releaseDate,
            identifier: identifier,
            downloadSizeBytes: downloadSizeBytes,
            installSizeBytes: installSizeBytes,
            providerRegionId: providerRegionId,
            canonicalRegionId: canonicalRegionId,
            mapType: mapType,
            geographicRegionId: geographicRegionId,
            countryCodes: countryCodes,
            regionKind: regionKind,
            tags: tags,
            capabilities: capabilities,
            releaseMetadata: releaseMetadata,
            artifacts: artifacts,
            sourceKind: sourceKind,
            downloadBlockReason: downloadBlockReason
        )
    }

    private enum CodingKeys: String, CodingKey {
        case id
        case providerId
        case regionId
        case name
        case version
        case sizeBytes
        case downloadSizeBytes
        case installSizeBytes
        case sourceURL
        case releaseDate
        case identifier
        case providerRegionId
        case canonicalRegionId
        case mapType, geographicRegionId
        case countryCodes
        case regionKind
        case tags
        case capabilities
        case releaseMetadata
        case artifacts
        case sourceKind
        case downloadBlockReason
        case hasExplicitArtifactCollection
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        downloadBlockReason = try container.decodeIfPresent(String.self, forKey: .downloadBlockReason)
        sourceKind = try container.decodeIfPresent(MapSourceKind.self, forKey: .sourceKind) ?? .provider
        id = try container.decode(String.self, forKey: .id)
        providerId = try container.decode(String.self, forKey: .providerId)
        regionId = try container.decode(String.self, forKey: .regionId)
        name = try container.decode(String.self, forKey: .name)
        version = try container.decode(MapVersion.self, forKey: .version)

        let legacySize = try container.decodeIfPresent(UInt64.self, forKey: .sizeBytes)
        let explicitDownloadSize = try container.decodeIfPresent(
            UInt64.self,
            forKey: .downloadSizeBytes
        )
        guard let resolvedSize = legacySize ?? explicitDownloadSize else {
            throw DecodingError.dataCorruptedError(
                forKey: .sizeBytes,
                in: container,
                debugDescription: "Map package must provide sizeBytes or downloadSizeBytes."
            )
        }

        sizeBytes = resolvedSize
        downloadSizeBytes = explicitDownloadSize ?? legacySize
        installSizeBytes = try container.decodeIfPresent(
            UInt64.self,
            forKey: .installSizeBytes
        )
        sourceURL = try container.decodeIfPresent(URL.self, forKey: .sourceURL)
        releaseDate = try container.decodeIfPresent(String.self, forKey: .releaseDate)
        identifier = try container.decodeIfPresent(String.self, forKey: .identifier)
        let decodedProviderRegionId = try container.decodeIfPresent(
            String.self,
            forKey: .providerRegionId
        )
        let decodedCanonicalRegionId = try container.decodeIfPresent(
            String.self,
            forKey: .canonicalRegionId
        )
        providerRegionId = Self.nonEmpty(decodedProviderRegionId)
            ?? Self.nonEmpty(identifier)
            ?? regionId
        canonicalRegionId = Self.resolvedCanonicalRegionID(
            providerId: providerId,
            providerRegionId: providerRegionId,
            explicitCanonicalRegionId: decodedCanonicalRegionId
        )
        mapType = try container.decodeIfPresent(String.self, forKey: .mapType)
        geographicRegionId = try container.decodeIfPresent(String.self, forKey: .geographicRegionId)
        countryCodes = try container.decodeIfPresent([String].self, forKey: .countryCodes) ?? []
        regionKind = try container.decodeIfPresent(MapRegionKind.self, forKey: .regionKind) ?? .country
        tags = try container.decodeIfPresent([String].self, forKey: .tags) ?? []
        capabilities = try container.decodeIfPresent([String].self, forKey: .capabilities) ?? []
        releaseMetadata = try container.decodeIfPresent(
            MapReleaseMetadata.self,
            forKey: .releaseMetadata
        )
        let decodedArtifacts = try container.decodeIfPresent([MapArtifact].self, forKey: .artifacts)
        hasExplicitArtifactCollection = try container.decodeIfPresent(
            Bool.self,
            forKey: .hasExplicitArtifactCollection
        ) ?? (decodedArtifacts != nil)
        artifacts = decodedArtifacts
            ?? [
                MapArtifact(
                    id: "\(id)-main",
                    source: sourceKind,
                    kind: .main,
                    required: true,
                    providerId: providerId,
                    providerRegionId: providerRegionId,
                    canonicalRegionId: canonicalRegionId,
                    version: version,
                    releaseMetadata: releaseMetadata,
                    sourceURL: sourceURL,
                    sizeBytes: installSizeBytes ?? sizeBytes,
                    downloadSizeBytes: downloadSizeBytes ?? sizeBytes
                )
            ]
    }

    private static func nonEmpty(_ value: String?) -> String? {
        guard let value else { return nil }
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    /// Freizeitkarte's legacy/API catalog may group several concrete
    /// packages under one broad region (AZORES also contains BALEARICS and
    /// MADEIRA). Its provider-region token is the identity embedded in the
    /// IMG and therefore the stable filename/manifest identity. Other
    /// providers retain their explicit canonical identity (for example OTM
    /// uses an ISO code while its provider-region value is a URL slug).
    private static func resolvedCanonicalRegionID(
        providerId: String,
        providerRegionId: String,
        explicitCanonicalRegionId: String?
    ) -> String {
        if MapIdentity.normalizeProvider(providerId) == "freizeitkarte" {
            return providerRegionId
        }
        return nonEmpty(explicitCanonicalRegionId) ?? providerRegionId
    }
}

struct MapCatalog: Equatable, Sendable {
    let catalogVersion: Int
    let updatedAt: Date
    let providers: [MapProvider]
    let regions: [MapRegion]
    let packages: [MapPackage]

    func withUnverifiedDownloadAvailability() -> MapCatalog {
        MapCatalog(catalogVersion: catalogVersion, updatedAt: updatedAt,
            providers: providers, regions: regions,
            packages: packages.map { $0.withUnverifiedDownloadAvailability() })
    }

    func withAppUpdateRequiredDownloadAvailability() -> MapCatalog {
        MapCatalog(catalogVersion: catalogVersion, updatedAt: updatedAt,
            providers: providers, regions: regions,
            packages: packages.map { $0.withAppUpdateRequiredDownloadAvailability() })
    }

    func provider(for id: String) -> MapProvider? {
        providers.first { $0.id == id }
    }

    func region(for id: String, providerId: String? = nil) -> MapRegion? {
        if let providerId {
            let normalizedProvider = MapIdentity.normalizeProvider(providerId)
            if let scoped = regions.first(where: {
                $0.id == id
                    && MapIdentity.normalizeProvider($0.providerId ?? "") == normalizedProvider
            }) {
                return scoped
            }
        }
        return regions.first { $0.id == id }
    }

    func packages(forProviderId providerId: String) -> [MapPackage] {
        packages.filter { $0.providerId == providerId }
    }

    var sortedProviders: [MapProvider] {
        providers.sorted {
            let nameOrder = $0.name.localizedCaseInsensitiveCompare($1.name)
            if nameOrder != .orderedSame {
                return nameOrder == .orderedAscending
            }
            return MapIdentity.normalizeProvider($0.id) < MapIdentity.normalizeProvider($1.id)
        }
    }

    func sortedPackages(forProviderId providerId: String? = nil) -> [MapPackage] {
        packages
            .filter { providerId == nil || $0.providerId == providerId }
            .sorted {
                let providerOrder = MapIdentity.normalizeProvider($0.providerId)
                    .compare(MapIdentity.normalizeProvider($1.providerId))
                if providerOrder != .orderedSame {
                    return providerOrder == .orderedAscending
                }

                let nameOrder = $0.name.localizedCaseInsensitiveCompare($1.name)
                if nameOrder != .orderedSame {
                    return nameOrder == .orderedAscending
                }
                return $0.id < $1.id
            }
    }
}

/// One provider, three independent complete maps. This is not an optional component.
/// All types of one source region share Garmin tile numbers, so at most one may be installed.
enum BBBikeMapType: String, Codable, CaseIterable, Sendable {
    case bbbike = "bbbike-latin1"
    case ontrail = "ontrail-latin1"
    case opentopo = "opentopo-latin1"
    var style: String { String(rawValue.dropLast("-latin1".count)) }
    var title: String {
        switch self {
        case .bbbike: return "BBBike"
        case .ontrail: return "BBBike (Ontrail)"
        case .opentopo: return "BBBike (OpenTopoMap)"
        }
    }
    var filterID: String { self == .bbbike ? "bbbike" : "bbbike" + style }
    /// The type named by a BBBike region token such as `EUROPE-ANDORRA-ONTRAIL-LATIN1`.
    init?(regionToken: String) {
        let region = MapIdentity.normalizeRegion(regionToken)
        guard let type = Self.allCases.first(where: { region.hasSuffix(MapIdentity.normalizeRegion($0.rawValue)) }) else { return nil }
        self = type
    }
}

struct BBBikeSourceProof: Codable, Equatable, Sendable {
    let sourceURL: URL
    let etag: String?
    let lastModified: String?
    let downloadSizeBytes: UInt64
    let installSizeBytes: UInt64
    let payloadPath: String
    let revision: String
    let sourceIdentity: String
    let mapType: String
    let sourceRegion: String
    let payloadMD5: String
    let generatedAt: String
}

/// Optional manifest context. Display names never grant ownership; source path and
/// type only corroborate the bounded IMG header after an exact ownership match.
struct BBBikeMapMetadata: Codable, Equatable, Sendable {
    let sourcePath: String
    let mapType: String
    let displayName: String
    let geographicRegionId: String?
    init?(package: MapPackage) {
        guard MapIdentity.normalizeProvider(package.providerId) == "bbbike",
              BBBikeProviderAdapter.validIdentity(package), let type = package.mapType else { return nil }
        sourcePath = package.providerRegionId
        mapType = type
        displayName = package.name
        geographicRegionId = package.geographicRegionId
    }
    var canonicalRegion: String { BBBikeProviderAdapter.regionToken(path: sourcePath, type: mapType) }
}

struct MapProviderFilterOption: Identifiable, Equatable, Sendable {
    let id: String
    let title: String
}

enum MapProviderDisplay {
    static func downloadName(_ providerID: String) -> String {
        switch MapIdentity.normalizeProvider(providerID) {
        case "freizeitkarte": return "Freizeitkarte"
        case "opentopomap": return "OpenTopoMap"
        case "maprando": return "MapRando"
        case "bbbike": return "BBBike"
        case "osmapa": return "OSMapaPL"
        case "luckymaps": return "Lucky Maps"
        case "openfietsmap": return "OpenFietsMap"
        case "tmz": return "T-MZ"
        default: return "The map provider"
        }
    }

    static func sourceProviderID(filterID: String) -> String {
        let id = MapIdentity.normalizeProvider(filterID)
        if OSMapaStyle.installable.contains(where: { $0.filterID == id }) { return "osmapa" }
        return BBBikeMapType.allCases.contains { $0.filterID == id } ? "bbbike" : id
    }
    static func filterOptions(providers: [MapProvider]) -> [MapProviderFilterOption] {
        providers.flatMap { provider in
            if MapIdentity.normalizeProvider(provider.id) == "bbbike" {
                return BBBikeMapType.allCases.map { MapProviderFilterOption(id: $0.filterID, title: $0.title) }
            }
            if MapIdentity.normalizeProvider(provider.id) == "osmapa" {
                return OSMapaStyle.installable.map { MapProviderFilterOption(id: $0.filterID, title: $0.title) }
            }
            return [MapProviderFilterOption(id: MapIdentity.normalizeProvider(provider.id), title: provider.name)]
        }
    }

    static func filterID(providerID: String, regionID: String?) -> String {
        let provider = MapIdentity.normalizeProvider(providerID)
        if provider == "osmapa" {
            return OSMapaProviderAdapter.region(regionID ?? "")?.style.filterID ?? provider
        }
        guard provider == "bbbike" else { return provider }
        return BBBikeMapType(regionToken: regionID ?? "")?.filterID ?? "bbbike"
    }
    static func title(providerID: String, regionID: String?, fallback: String) -> String {
        if MapIdentity.normalizeProvider(providerID) == "osmapa" {
            return OSMapaProviderAdapter.region(regionID ?? "")?.style.title ?? fallback
        }
        guard MapIdentity.normalizeProvider(providerID) == "bbbike" else { return fallback }
        return BBBikeMapType(regionToken: regionID ?? "")?.title ?? "BBBike"
    }
    /// Install maps, a region's variant rows: what this provider's map is
    /// for. A provider without a line shows only its name.
    static func purposeLine(providerID: String, regionID: String?) -> String? {
        let provider = MapIdentity.normalizeProvider(providerID)
        switch provider == "bbbike" ? filterID(providerID: providerID, regionID: regionID) : provider {
        case "freizeitkarte": return "For walks, bike rides, and days out."
        case "opentopomap": return "For hikes where terrain matters."
        case "maprando": return "For exploring smaller trails on foot."
        case "luckymaps": return "A clear, high-contrast map for walks, bike rides and driving."
        case "osmapa": return "For trips across Poland, on foot or by bike."
        case "openfietsmap": return "For cycling in the Netherlands, Belgium and across Europe."
        case "bbbike": return "Weekly-updated maps for cycling and walking."
        case "bbbikeontrail": return "Compact, with small roads and paths."
        case "bbbikeopentopo": return "With trails and land cover."
        case "tmz": return "For Japan, based on OpenStreetMap."
        default: return nil
        }
    }
}

struct BBBikeProviderAdapter: MapProviderAdapter, Sendable {
    let id = "bbbike"
    static func regionToken(path: String, type: String) -> String {
        (path + "-" + type).replacingOccurrences(of: "/", with: "-").uppercased()
    }
    static let exampleRegions: Set<String> = ["asia/cambodia", "asia/jordan", "europe/luxembourg"]
    static func isReviewedSourcePath(_ path: String, sourceRegion: String, type: String) -> Bool {
        guard let leaf = sourceRegion.split(separator: "/").last, BBBikeMapType(rawValue: type) != nil else { return false }
        let suffix = "\(sourceRegion)/\(leaf).osm.garmin-\(type).zip"
        return path == "/osm/garmin/region/" + suffix
            || (exampleRegions.contains(sourceRegion) && path == "/osm/garmin/example/" + suffix)
    }
    static let coexistenceReason = "Select only one BBBike map type for the same region. BBBike, BBBike (Ontrail) and BBBike (OpenTopoMap) cannot be installed together."
    /// Names the installed style the way Install and Manage maps name it.
    static func installedTypeConflictMessage(for package: MapPackage, installedType: BBBikeMapType) -> String {
        guard BBBikeMapType(rawValue: package.mapType ?? "") != nil else { return coexistenceReason }
        return "Remove \(installedType.title) in Manage maps first."
    }
    static func unverifiedTypeConflictMessage(for package: MapPackage, otherType: BBBikeMapType? = nil) -> String {
        guard BBBikeMapType(rawValue: package.mapType ?? "") != nil else { return coexistenceReason }
        // Manage offers Remove for such a file; ownership recovery has no button there.
        guard let otherType else { return "Remove the other BBBike map of this region in Manage maps first." }
        return "Remove \(otherType.title) in Manage maps first."
    }
    /// The other BBBike type of the same source region that `region` names, if any.
    static func conflictingType(_ package: MapPackage, provider: String?, region: String?) -> BBBikeMapType? {
        guard MapIdentity.normalizeProvider(package.providerId) == "bbbike",
              MapIdentity.normalizeProvider(provider ?? "") == "bbbike", let region else { return nil }
        return BBBikeMapType.allCases.filter { $0.rawValue != package.mapType }.first {
            MapIdentity.normalizeRegion(regionToken(path: package.providerRegionId, type: $0.rawValue)) == MapIdentity.normalizeRegion(region)
        }
    }
    static func conflictingType(_ package: MapPackage, filename: String) -> BBBikeMapType? {
        guard MapIdentity.normalizeProvider(package.providerId) == "bbbike",
              filename.hasPrefix("terento_bbbike_"), filename.hasSuffix(".img") else { return nil }
        var token = String(filename.dropFirst("terento_bbbike_".count).dropLast(4))
        if let date = token.range(of: #"_[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?$"#, options: .regularExpression) { token.removeSubrange(date) }
        return conflictingType(package, provider: "bbbike", region: token)
    }
    static func conflicts(_ package: MapPackage, provider: String?, region: String?) -> Bool {
        conflictingType(package, provider: provider, region: region) != nil
    }
    static func conflicts(_ package: MapPackage, filename: String) -> Bool {
        conflictingType(package, filename: filename) != nil
    }
    static func selectionConflicts(_ packages: [MapPackage]) -> Bool {
        packages.contains { package in packages.contains { other in
            package.id != other.id && conflicts(package, provider: other.providerId, region: other.canonicalRegionId)
        } }
    }
    static func validPath(_ path: String) -> Bool {
        path.range(of: #"^(?:africa|asia|australia-oceania|central-america|europe|north-america|south-america|antarctica)/[a-z0-9]+(?:[-/][a-z0-9]+)*$"#, options: .regularExpression) != nil
            && path.utf8.count <= 180
    }
    static func validIdentity(_ package: MapPackage) -> Bool {
        guard MapIdentity.normalizeProvider(package.providerId) == "bbbike",
              validPath(package.providerRegionId),
              let type = package.mapType, BBBikeMapType(rawValue: type) != nil,
              package.canonicalRegionId == regionToken(path: package.providerRegionId, type: type),
              package.regionId == package.canonicalRegionId,
              package.id == "bbbike-" + package.canonicalRegionId.lowercased(),
              package.version.day != nil else { return false }
        return true
    }
    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        let parts = package.providerRegionId.lowercased().split(separator: "/")
        if parts.contains("crimea") { return CanonicalMapRegionIdentity(countryCode: "UA", locality: "CRIMEA") }
        if parts.contains("russia") || package.countryCodes.contains("RU") { return CanonicalMapRegionIdentity(countryCode: "RU") }
        return package.countryCodes.first.map { CanonicalMapRegionIdentity(countryCode: $0) }
    }
    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        guard Self.validIdentity(package), let proof = package.mainArtifact?.sourceProof,
              proof.sourceURL == package.downloadURL,
              let etag = proof.etag, etag.hasPrefix("\""), etag.hasSuffix("\""), etag.count > 2,
              proof.lastModified?.isEmpty == false,
              ISO8601DateFormatter().date(from: proof.generatedAt) != nil,
              proof.sourceRegion == package.providerRegionId,
              proof.mapType == package.mapType,
              proof.sourceIdentity == "bbbike:\(proof.sourceRegion):\(proof.mapType)",
              proof.downloadSizeBytes == package.expectedDownloadSizeBytes,
              proof.installSizeBytes == package.installSizeBytes,
              proof.installSizeBytes > 0, proof.downloadSizeBytes > 0,
              proof.downloadSizeBytes <= UInt64(Int64.max), proof.installSizeBytes <= UInt64(Int64.max),
              proof.payloadMD5.range(of: #"^[a-f0-9]{32}$"#, options: .regularExpression) != nil,
              proof.revision.range(of: #"^[a-f0-9]{64}$"#, options: .regularExpression) != nil,
              let leaf = package.providerRegionId.split(separator: "/").last,
              proof.payloadPath == "\(leaf)-garmin-\(proof.mapType)/gmapsupp.img",
              Self.isReviewedSourcePath(proof.sourceURL.path, sourceRegion: proof.sourceRegion, type: proof.mapType),
              proof.generatedAt.hasPrefix(package.version.description + "T") else { return nil }
        return package.identity
    }
}

/// OSMapaPL publishes every style for Poland and for Poland with border areas.
enum OSMapaCoverage: String, CaseIterable, Sendable {
    case pl
    case plext
    var titlePrefix: String { self == .pl ? "OSMapaPL" : "OSMapaPLext" }
    var displayName: String { self == .pl ? "Poland" : "Poland with border areas" }
}

/// Both coverages of one style share its Garmin family ID and tiles, so they
/// can never be on one watch together. SZLAKI is recognized on a watch but
/// not offered by this version.
enum OSMapaStyle: String, CaseIterable, Sendable {
    case podstawowa
    case ogonki
    case light
    case warstwice
    case szlaki
    static let installable: [OSMapaStyle] = [.podstawowa, .ogonki, .light, .warstwice]
    var familyID: UInt16 {
        switch self {
        case .podstawowa: return 4
        case .ogonki: return 5
        case .light: return 6
        case .warstwice: return 12
        case .szlaki: return 11
        }
    }
    var headerToken: String { rawValue.uppercased() }
    var title: String { self == .light ? "OSMapaPL Light" : "OSMapaPL \(rawValue.capitalized)" }
    var filterID: String { "osmapa" + rawValue }
}

struct OSMapaSourceProof: Codable, Equatable, Sendable {
    let sourceURL: URL
    let etag: String
    let lastModified: String
    let downloadSizeBytes: UInt64
    let installSizeBytes: UInt64
    let payloadPath: String
    let crc32: String
    let sourceIdentity: String
    let coverage: String
    let mapType: String
    let familyId: UInt16
    let imgTitle: String
    let sourceVersion: String
    let generatedAt: String
    let headerIdentityValidated: Bool
    let revision: String
}

/// A recognized OSMapaPL header or managed filename on a watch. An
/// `OSMapaPL` title that is not exactly one known style with a valid date is
/// ambiguous and blocks every OSMapaPL install until it is reviewed.
enum OSMapaMapMarker: Equatable, Sendable {
    case map(coverage: OSMapaCoverage, style: OSMapaStyle)
    case ambiguous
}

struct OSMapaProviderAdapter: MapProviderAdapter, Sendable {
    let id = "osmapa"
    static let sourceHost = "osmapa-garmin.las.org.pl"
    static let sourcePathPattern = #"^/products/OSMapaPL(ext)?-(PODSTAWOWA|OGONKI|LIGHT|WARSTWICE)-(20[0-9]{6})V([0-9]+\.[0-9]+)_IMG\.zip$"#
    static let maximumIMGBytes: UInt64 = 4_294_967_295

    /// Coverage and style from a catalog region token such as `plext-ogonki`.
    static func region(_ value: String) -> (coverage: OSMapaCoverage, style: OSMapaStyle)? {
        let parts = value.lowercased().split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 2, let coverage = OSMapaCoverage(rawValue: String(parts[0])),
              let style = OSMapaStyle(rawValue: String(parts[1])) else { return nil }
        return (coverage, style)
    }

    static func regionToken(coverage: OSMapaCoverage, style: OSMapaStyle) -> String {
        "\(coverage.rawValue)-\(style.rawValue)"
    }

    static func displayName(coverage: OSMapaCoverage, style: OSMapaStyle) -> String {
        coverage.displayName + (style == .warstwice ? " contour lines" : "")
    }

    /// The reviewed source URL names exactly one coverage, style and release.
    static func reviewedSource(_ url: URL) -> (coverage: OSMapaCoverage, style: OSMapaStyle, date: String, version: String)? {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https", components.host?.lowercased() == sourceHost,
              components.user == nil, components.password == nil,
              components.port == nil || components.port == 443,
              components.query == nil, components.fragment == nil,
              !url.absoluteString.contains("%"),
              let regex = try? NSRegularExpression(pattern: sourcePathPattern) else { return nil }
        let path = components.path
        guard let match = regex.firstMatch(in: path, range: NSRange(path.startIndex..., in: path)),
              let styleRange = Range(match.range(at: 2), in: path),
              let dateRange = Range(match.range(at: 3), in: path),
              let versionRange = Range(match.range(at: 4), in: path),
              let style = OSMapaStyle(rawValue: path[styleRange].lowercased()) else { return nil }
        return (match.range(at: 1).location == NSNotFound ? .pl : .plext, style,
                String(path[dateRange]), String(path[versionRange]))
    }

    static func validIdentity(_ package: MapPackage) -> Bool {
        guard MapIdentity.normalizeProvider(package.providerId) == "osmapa",
              let (coverage, style) = region(package.providerRegionId),
              style != .szlaki,
              package.providerRegionId == regionToken(coverage: coverage, style: style),
              package.mapType == style.rawValue,
              package.canonicalRegionId == package.providerRegionId.uppercased(),
              package.regionId == package.canonicalRegionId,
              package.id == "osmapa-" + package.providerRegionId,
              package.countryCodes == ["PL"],
              package.version.day != nil else { return false }
        return true
    }

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        CanonicalMapRegionIdentity(countryCode: "PL")
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        guard Self.validIdentity(package), let (coverage, style) = Self.region(package.providerRegionId),
              let proof = package.mainArtifact?.osmapaSourceProof, package.mainArtifact?.sourceProof == nil,
              proof.sourceURL == package.downloadURL,
              let source = Self.reviewedSource(proof.sourceURL),
              source.coverage == coverage, source.style == style,
              source.date == package.version.description.replacingOccurrences(of: "-", with: ""),
              source.version == proof.sourceVersion,
              proof.etag.hasPrefix("\""), proof.etag.hasSuffix("\""), proof.etag.count > 2,
              !proof.lastModified.isEmpty,
              ISO8601DateFormatter().date(from: proof.generatedAt) != nil,
              proof.generatedAt.hasPrefix(package.version.description + "T"),
              proof.sourceIdentity == "osmapa:\(coverage.rawValue):\(style.rawValue)",
              proof.coverage == coverage.rawValue, proof.mapType == style.rawValue,
              proof.familyId == style.familyID,
              proof.imgTitle == "\(coverage.titlePrefix)-\(style.headerToken)",
              proof.headerIdentityValidated,
              proof.payloadPath == "gmapsupp.img",
              proof.downloadSizeBytes == package.expectedDownloadSizeBytes,
              proof.installSizeBytes == package.installSizeBytes,
              proof.downloadSizeBytes > 0, proof.installSizeBytes >= 0x1000,
              proof.installSizeBytes <= Self.maximumIMGBytes,
              proof.crc32.range(of: #"^[0-9a-f]{8}$"#, options: .regularExpression) != nil,
              proof.revision.range(of: #"^[a-f0-9]{64}$"#, options: .regularExpression) != nil else { return nil }
        return package.identity
    }

    /// Terento names its own files `terento_osmapa_<coverage>_<style>[_date].img`.
    /// Any other name in that namespace is ambiguous.
    static func managedFileMarker(_ filename: String) -> OSMapaMapMarker? {
        let prefix = "terento_osmapa_"
        guard filename.hasPrefix(prefix), filename.hasSuffix(".img") else { return nil }
        var token = String(filename.dropFirst(prefix.count).dropLast(4))
        if let date = token.range(of: #"_[0-9]{4}-[0-9]{2}-[0-9]{2}$"#, options: .regularExpression) {
            token.removeSubrange(date)
        }
        let parts = token.split(separator: "_", omittingEmptySubsequences: false)
        guard parts.count == 2, let coverage = OSMapaCoverage(rawValue: String(parts[0])),
              let style = OSMapaStyle(rawValue: String(parts[1])) else { return .ambiguous }
        return .map(coverage: coverage, style: style)
    }

    /// Final pre-write boundary: only filenames are known there. A managed
    /// file of the same style, or an unknown name in Terento's OSMapaPL
    /// namespace, blocks; the package's own managed file is its update path.
    static func conflicts(_ package: MapPackage, filename: String) -> Bool {
        guard MapIdentity.normalizeProvider(package.providerId) == "osmapa",
              let marker = managedFileMarker(filename) else { return false }
        guard let (coverage, style) = region(package.providerRegionId),
              case .map(let fileCoverage, let fileStyle) = marker else { return true }
        return fileStyle == style && fileCoverage != coverage
    }

    static func selectionConflictReason(_ packages: [MapPackage]) -> String? {
        let styles = packages.compactMap { package -> OSMapaStyle? in
            guard MapIdentity.normalizeProvider(package.providerId) == "osmapa" else { return nil }
            return region(package.providerRegionId)?.style
        }
        guard let style = styles.first(where: { style in styles.filter { $0 == style }.count > 1 }) else { return nil }
        return "Select either Poland or Poland with border areas for \(style.title). These maps cannot be installed together."
    }
}

/// Catalog proof for one Lucky Maps IMG (main map or contour add-on). The
/// server measured the fixed header and the MPS product file; the client
/// binds the whole downloaded file to it again before any watch write.
struct LuckyMapsSourceProof: Codable, Equatable, Sendable {
    let sourceURL: URL
    let etag: String
    let lastModified: String
    let downloadSizeBytes: UInt64
    let installSizeBytes: UInt64
    let sourceIdentity: String
    let familyId: UInt16
    let imgTitle: String
    let createdAt: String
    let publisher: String
    /// Present only once the provider publishes checksums.
    let sha256: String?
    let headerIdentityValidated: Bool
    let revision: String
}

/// Lucky Maps (luckymaps.ch) publishes raw mkgmap IMG files. The header
/// description is only the file stem, so provider identity comes from the
/// reviewed catalog proof during acquisition and from the exact manifest
/// record on rescan. Contours are an optional add-on artifact `<stem>-ct.img`.
struct LuckyMapsProviderAdapter: MapProviderAdapter, Sendable {
    let id = "luckymaps"
    let usesRawIMGDownload = true
    static let sourceHost = "luckymaps.ch"
    static let publisher = "luckymaps.ch"
    static let maximumIMGBytes: UInt64 = 4_294_967_295
    static let stemPattern = #"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$"#
    static let sourcePathPattern = #"^/assets/maps/(?:[A-Za-z0-9][A-Za-z0-9._-]{0,127}/){0,3}([A-Za-z0-9][A-Za-z0-9_-]{0,95})\.img$"#

    static func isStem(_ value: String) -> Bool {
        value.range(of: stemPattern, options: .regularExpression) != nil
    }

    static func packageID(stem: String) -> String {
        let token = stem.lowercased()
            .replacingOccurrences(of: "[^a-z0-9]+", with: "-", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet(charactersIn: "-"))
        return "luckymaps-" + token
    }

    /// `SouthDE_AT_FL` → `SOUTHDE-AT-FL`, as the API publishes it.
    static func canonicalRegion(stem: String) -> String {
        stem.uppercased()
            .replacingOccurrences(of: "[^A-Z0-9]+", with: "-", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet(charactersIn: "-"))
    }

    /// The file stem of a reviewed source URL: HTTPS on luckymaps.ch, below
    /// `/assets/maps/` in at most three folders, no query, port or escapes.
    static func reviewedSource(_ url: URL) -> String? {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme == "https", components.host == sourceHost,
              components.user == nil, components.password == nil, components.port == nil,
              components.query == nil, components.fragment == nil,
              !url.absoluteString.contains("%"),
              let regex = try? NSRegularExpression(pattern: sourcePathPattern) else { return nil }
        let path = components.path
        guard let match = regex.firstMatch(in: path, range: NSRange(path.startIndex..., in: path)),
              let stemRange = Range(match.range(at: 1), in: path) else { return nil }
        return String(path[stemRange])
    }

    /// The one redirect a Lucky Maps download may follow: the author answers a
    /// full GET of a file with a 302 to the same file name in another reviewed
    /// folder on luckymaps.ch (his download statistics, live 2026-12-05). The
    /// downloaded bytes are still bound to the catalog size and SHA-256.
    static func isSameFileRedirect(from source: URL, to target: URL) -> Bool {
        guard let stem = reviewedSource(source), let targetStem = reviewedSource(target) else { return false }
        return stem == targetStem && source != target
    }

    static func validIdentity(_ package: MapPackage) -> Bool {
        let stem = package.providerRegionId
        return MapIdentity.normalizeProvider(package.providerId) == "luckymaps"
            && isStem(stem)
            && package.id == packageID(stem: stem)
            && package.identifier == stem
            && package.canonicalRegionId == canonicalRegion(stem: stem)
            && package.version.day != nil
    }

    /// One artifact's proof: the exact reviewed file, its title and MPS
    /// identity, and sizes that match the catalog artifact.
    static func proofIsValid(_ artifact: MapArtifact, fileStem: String, kind: MapArtifactKind,
                             created: MapVersion?) -> Bool {
        guard artifact.kind == kind, artifact.sourceProof == nil, artifact.osmapaSourceProof == nil,
              artifact.validationState == .validated,
              let proof = artifact.luckyMapsSourceProof,
              let url = artifact.sourceURL, proof.sourceURL == url, reviewedSource(url) == fileStem,
              proof.sourceIdentity == "luckymaps:\(fileStem):\(kind.rawValue)",
              proof.imgTitle == fileStem, proof.publisher == publisher,
              proof.headerIdentityValidated, proof.familyId > 0,
              proof.downloadSizeBytes >= 0x1000, proof.downloadSizeBytes <= maximumIMGBytes,
              proof.installSizeBytes == proof.downloadSizeBytes,
              artifact.downloadSizeBytes == proof.downloadSizeBytes,
              artifact.sizeBytes == proof.installSizeBytes,
              proof.etag.hasPrefix("\""), proof.etag.hasSuffix("\""), proof.etag.count > 2,
              !proof.lastModified.isEmpty,
              let createdAt = MapRandoVersionParser().parseISO(proof.createdAt),
              created == nil || createdAt == created,
              proof.revision.range(of: #"^[a-f0-9]{64}$"#, options: .regularExpression) != nil else { return false }
        if let sha256 = proof.sha256 {
            return sha256.range(of: #"^[0-9a-f]{64}$"#, options: .regularExpression) != nil
                && artifact.checksum == sha256
        }
        return artifact.checksum == nil
    }

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        let token = MapIdentity.normalizeRegion(package.providerRegionId)
        if token.contains("CRIMEA") || token.contains("KRYM") {
            return CanonicalMapRegionIdentity(countryCode: "UA", locality: "CRIMEA")
        }
        if token.contains("RUSSIA") || package.countryCodes.contains(where: { $0.uppercased() == "RU" }) {
            return CanonicalMapRegionIdentity(countryCode: "RU")
        }
        return package.countryCodes.first.map { CanonicalMapRegionIdentity(countryCode: $0) }
    }

    /// Accepts a catalog package (main plus optional contours) and the
    /// single-artifact package acquisition derives for either file.
    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        guard Self.validIdentity(package) else { return nil }
        let stem = package.providerRegionId
        let mains = package.artifacts.filter { $0.kind == .main }
        let contours = package.artifacts.filter { $0.kind == .contours }
        guard !package.artifacts.isEmpty, mains.count <= 1, contours.count <= 1,
              mains.count + contours.count == package.artifacts.count,
              let primary = mains.first ?? contours.first,
              package.downloadURL == primary.sourceURL,
              package.expectedDownloadSizeBytes == primary.downloadSizeBytes else { return nil }
        if let main = mains.first {
            guard main.required,
                  Self.proofIsValid(main, fileStem: stem, kind: .main, created: package.version) else { return nil }
        }
        if let contour = contours.first {
            guard !contour.required,
                  Self.proofIsValid(contour, fileStem: stem + "-ct", kind: .contours, created: nil),
                  contour.luckyMapsSourceProof?.familyId != mains.first?.luckyMapsSourceProof?.familyId
            else { return nil }
        }
        return package.identity
    }

    /// Two packages naming one Garmin family ID would hide each other on a
    /// watch; neither is installable. The server already withholds them.
    static func duplicateFamilyPackageIDs(_ packages: [MapPackage]) -> Set<String> {
        var owners: [UInt16: [String]] = [:]
        for package in packages where MapIdentity.normalizeProvider(package.providerId) == "luckymaps" {
            let families = Set(package.artifacts.compactMap { $0.luckyMapsSourceProof?.familyId })
            for family in families { owners[family, default: []].append(package.id) }
        }
        return Set(owners.values.filter { $0.count > 1 }.flatMap { $0 })
    }
}

/// Catalog proof for one OpenFietsMap GPS archive. The server measured the
/// ZIP central directory and the first 4 KiB of the IMG; the client binds the
/// downloaded archive and the whole extracted IMG (size, CRC-32, header title,
/// creation date and MDR family ID) to it again before any watch write.
struct OpenFietsMapSourceProof: Codable, Equatable, Sendable {
    let sourceURL: URL
    let etag: String
    let lastModified: String
    let downloadSizeBytes: UInt64
    let installSizeBytes: UInt64
    let payloadPath: String
    let crc32: String
    let sourceIdentity: String
    let area: String
    let mapType: String
    let familyId: UInt16
    let imgTitle: String
    let generatedAt: String
    let headerIdentityValidated: Bool
    let revision: String
}

/// One reviewed OpenFietsMap GPS download: its package key, the payload path
/// inside the archive, the Garmin family ID and the IMG title rule.
struct OpenFietsMapSource: Equatable, Sendable {
    let key: String
    let payloadPath: String
    let familyID: UInt16
    /// Full-match pattern for the IMG title; group 1 is a `dd-mm-yyyy` date when present.
    let titlePattern: String
    /// The date in the file name, or the Europe release folder date.
    let publishedDate: MapVersion?
    /// Set for the yearly Europe areas.
    let europeYear: Int?
}

/// OpenFietsMap (openfietsmap.nl, author's written permission 2026-11-21)
/// publishes GPS ZIP archives with one `gmapsupp.img` and a few readme files.
/// Titles name the map (`OFM_BNL(21-11-2026)`, `OFM(EU2026_C)`), so a map on
/// a watch is recognized from its header and MDR family ID. Europe areas get
/// a new folder and family ID (year × 10 + area) every year; the package key
/// stays, so an update replaces the managed file of the same key.
struct OpenFietsMapProviderAdapter: MapProviderAdapter, Sendable {
    let id = "openfietsmap"
    static let sourceHost = "ligfietser.dev.openstreetmap.org"
    static let rootPath = "/openfietsmap/"
    static let maximumIMGBytes: UInt64 = 4_294_967_295
    static let datePattern = "([0-9]{2}-[0-9]{2}-20[0-9]{2})"
    static let europeAreas = ["gb", "n", "w", "c", "sw", "se", "e"]

    /// key, path below `/openfietsmap/`, payload, family ID, title pattern, map type.
    static let fixedAreas: [(key: String, path: String, payload: String, familyID: UInt16, title: String, mapType: String)] = [
        ("benelux", #"benelux/full/OpenFietsMap\.zip"#, "gmapsupp.img", 10010, #"OFM_BNL\("# + datePattern + #"\)"#, "ofm-full"),
        ("benelux-light", #"benelux/light/OpenFietsMap_light\.zip"#, "gmapsupp.img", 20010, #"OFM_light\("# + datePattern + #"\)"#, "ofm-light"),
        ("benelux-hiking", #"benelux/hike/gmapsupp\.zip"#, "gmapsupp.img", 50010, #"OFM_hike\("# + datePattern + #"\)"#, "ofm-hiking"),
        ("germany", #"germany/OFM_DE\("# + datePattern + #"_gps\)\.zip"#, "Garmin/gmapsupp.img", 4900, #"OFM_DE\("# + datePattern + #"\)"#, "ofm-full"),
        ("alps", #"Alps/OFM_Alps\("# + datePattern + #"_gps\)\.zip"#, "Garmin/gmapsupp.img", 4143, #"OFM_Alps\("# + datePattern + #"\)"#, "ofm-full"),
        ("atlantic", #"Atlantic/OFM_Atlantic\("# + datePattern + #"_gps\)\.zip"#, "garmin/gmapsupp.img", 34351, #"OFM_Atlantic"#, "ofm-full"),
        ("baleares", #"Baleares/OFM_Baleares\("# + datePattern + #"_gps\)\.zip"#, "garmin/gmapsupp.img", 34971, #"OFM_Baleares"#, "ofm-full"),
        ("iceland", #"Iceland/OFM_Iceland\("# + datePattern + #"_gps\)\.zip"#, "garmin/gmapsupp.img", 35400, #"OFM_Island"#, "ofm-full"),
    ]
    static let europePathPattern = #"EU_(20[0-9]{2})/([0-9]{4})/GPS/OFM\(EU(20[0-9]{2})_(GB|N|W|C|SW|SE|E)_GPS\)\.zip"#

    static var keys: Set<String> {
        Set(fixedAreas.map(\.key) + europeAreas.map { "europe-" + $0 })
    }

    static func mapType(forKey key: String) -> String? {
        if let area = fixedAreas.first(where: { $0.key == key }) { return area.mapType }
        return europeAreas.contains(where: { "europe-" + $0 == key }) ? "ofm-full" : nil
    }

    static func europeFamilyID(year: Int, area: String) -> UInt16? {
        guard let index = europeAreas.firstIndex(of: area.lowercased()), (2000...6000).contains(year) else { return nil }
        return UInt16(year * 10 + index + 1)
    }

    /// Full-string regular expression match; returns the capture groups.
    static func fullMatch(_ pattern: String, _ text: String) -> [String?]? {
        guard let regex = try? NSRegularExpression(pattern: "^(?:" + pattern + ")$"),
              let match = regex.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) else { return nil }
        return (1..<match.numberOfRanges).map { index in
            Range(match.range(at: index), in: text).map { String(text[$0]) }
        }
    }

    /// `21-11-2026` → 2026-11-21, rejecting impossible dates.
    static func day(_ text: String) -> MapVersion? {
        let parts = text.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        var components = DateComponents()
        components.calendar = Calendar(identifier: .gregorian)
        components.timeZone = TimeZone(identifier: "UTC")
        (components.year, components.month, components.day) = (parts[2], parts[1], parts[0])
        guard components.isValidDate else { return nil }
        return MapVersion(year: parts[2], month: parts[1], day: parts[0])
    }

    /// The reviewed source of a URL: HTTPS on the author's host, below
    /// `/openfietsmap/`, one of the reviewed GPS file names, no query, port or escapes.
    static func reviewedSource(_ url: URL) -> OpenFietsMapSource? {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme == "https", components.host == sourceHost,
              components.user == nil, components.password == nil, components.port == nil,
              components.query == nil, components.fragment == nil,
              !url.absoluteString.contains("%"), components.path.hasPrefix(rootPath) else { return nil }
        let path = String(components.path.dropFirst(rootPath.count))
        for area in fixedAreas {
            guard let groups = fullMatch(area.path, path) else { continue }
            var published: MapVersion?
            if let text = groups.first ?? nil {
                guard let value = day(text) else { return nil }
                published = value
            }
            return OpenFietsMapSource(key: area.key, payloadPath: area.payload, familyID: area.familyID,
                                      titlePattern: area.title, publishedDate: published, europeYear: nil)
        }
        guard let groups = fullMatch(europePathPattern, path), groups.count == 4,
              let yearText = groups[0], let folder = groups[1], groups[2] == yearText, let area = groups[3],
              let year = Int(yearText), let family = europeFamilyID(year: year, area: area),
              let month = Int(folder.prefix(2)), let dayOfMonth = Int(folder.suffix(2)),
              let published = day(String(format: "%02d-%02d-%04d", dayOfMonth, month, year)) else { return nil }
        return OpenFietsMapSource(key: "europe-" + area.lowercased(), payloadPath: "garmin/gmapsupp.img",
                                  familyID: family, titlePattern: NSRegularExpression.escapedPattern(for: "OFM(EU\(year)_\(area))"),
                                  publishedDate: published, europeYear: year)
    }

    static func validIdentity(_ package: MapPackage) -> Bool {
        let key = package.providerRegionId
        return MapIdentity.normalizeProvider(package.providerId) == "openfietsmap"
            && keys.contains(key)
            && package.id == "openfietsmap-" + key
            && package.canonicalRegionId == key.uppercased()
            && package.regionId == key.uppercased()
            && package.mapType == mapType(forKey: key)
            && !package.countryCodes.isEmpty
            && !package.countryCodes.contains(where: { $0.uppercased() == "RU" })
            && package.version.day != nil
    }

    /// The release date of a header title for this source, cross-checked as
    /// the server does: Europe areas are built up to three days after their
    /// folder date; other files carry one date in the title and/or file name.
    static func releaseDate(title: String, source: OpenFietsMapSource) -> MapVersion?? {
        guard let groups = fullMatch(source.titlePattern, title) else { return nil }
        if source.europeYear != nil { return .some(nil) }
        var published = source.publishedDate
        if let text = groups.first ?? nil {
            guard let titleDate = day(text), published == nil || published == titleDate else { return nil }
            published = titleDate
        }
        return .some(published)
    }

    static func dayDistance(from start: MapVersion, to end: MapVersion) -> Int? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        func date(_ version: MapVersion) -> Date? {
            guard let day = version.day else { return nil }
            return calendar.date(from: DateComponents(year: version.year, month: version.month, day: day))
        }
        guard let first = date(start), let second = date(end) else { return nil }
        return calendar.dateComponents([.day], from: first, to: second).day
    }

    /// The package release must match the published dates of its source.
    static func releaseMatches(_ version: MapVersion, title: String, source: OpenFietsMapSource) -> Bool {
        guard let published = releaseDate(title: title, source: source) else { return false }
        if source.europeYear != nil {
            guard let folder = source.publishedDate, let distance = dayDistance(from: folder, to: version) else { return false }
            return (0...3).contains(distance)
        }
        return published == version
    }

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        if package.countryCodes.contains(where: { $0.uppercased() == "RU" }) {
            return CanonicalMapRegionIdentity(countryCode: "RU")
        }
        return package.countryCodes.first.map { CanonicalMapRegionIdentity(countryCode: $0) }
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        guard Self.validIdentity(package), package.artifacts.count == 1,
              let artifact = package.mainArtifact, artifact.required,
              artifact.validationState == .validated,
              artifact.sourceProof == nil, artifact.osmapaSourceProof == nil, artifact.luckyMapsSourceProof == nil,
              let proof = artifact.openFietsMapSourceProof,
              proof.sourceURL == package.downloadURL, artifact.sourceURL == proof.sourceURL,
              let source = Self.reviewedSource(proof.sourceURL), source.key == package.providerRegionId,
              Self.releaseMatches(package.version, title: proof.imgTitle, source: source),
              proof.etag.hasPrefix("\""), proof.etag.hasSuffix("\""), proof.etag.count > 2,
              !proof.lastModified.isEmpty,
              ISO8601DateFormatter().date(from: proof.generatedAt) != nil,
              proof.generatedAt.hasPrefix(package.version.description + "T"),
              proof.sourceIdentity == "openfietsmap:\(source.key)",
              proof.area == source.key, proof.mapType == package.mapType,
              proof.familyId == source.familyID,
              proof.headerIdentityValidated,
              proof.payloadPath == source.payloadPath,
              proof.downloadSizeBytes == package.expectedDownloadSizeBytes,
              proof.installSizeBytes == package.installSizeBytes,
              proof.downloadSizeBytes > 0, proof.installSizeBytes >= 0x1000,
              proof.installSizeBytes <= Self.maximumIMGBytes,
              artifact.checksum == nil,
              proof.crc32.range(of: #"^[0-9a-f]{8}$"#, options: .regularExpression) != nil,
              proof.revision.range(of: #"^[a-f0-9]{64}$"#, options: .regularExpression) != nil else { return nil }
        return package.identity
    }
}

/// Catalog proof for one T-MZ archive. The server measured it from bounded
/// ranges of the original file; the client binds the downloaded archive and
/// the whole extracted `gmapsupp.img` (size, CRC-32, header title, creation
/// date and MDR family ID) to it again before any watch write.
struct TMZSourceProof: Codable, Equatable, Sendable {
    let sourceURL: URL
    let etag: String
    let lastModified: String
    let downloadSizeBytes: UInt64
    let installSizeBytes: UInt64
    let payloadPath: String
    let crc32: String
    let sourceIdentity: String
    let mapType: String
    let familyId: UInt16
    let imgTitle: String
    let imgCreatedAt: String
    let generatedAt: String
    let headerIdentityValidated: Bool
    let revision: String
}

/// T-MZ (tmz.skr.jp, author's written permission 2026-12-07) publishes two
/// full maps of Japan, without and with contour lines, as ZIP archives named
/// by their OSM data date. An archive holds `gmapsupp.img`, a search IMG and
/// the licence text; only `gmapsupp.img` is installed, under Terento's own
/// file name. Both maps share Garmin family ID 42, so a watch holds one of
/// them. The package version is the IMG creation date, at most 14 days after
/// the date in the file name.
struct TMZProviderAdapter: MapProviderAdapter, Sendable {
    struct Variant: Equatable, Sendable {
        /// The catalog `providerRegionId`.
        let key: String
        let packageID: String
        let region: String
        let mapType: String
        let title: String
        var name: String { key == "japan" ? "Japan" : "Japan with contours" }
    }

    let id = "tmz"
    static let sourceHost = "tmz.skr.jp"
    static let rootPath = "/data/gmap/"
    static let payloadPath = "gmapsupp.img"
    static let familyID: UInt16 = 42
    static let maximumIMGBytes: UInt64 = 4_294_967_295
    static let buildWindowDays = 14
    // The contours region avoids the word CONTOURS: a managed file name
    // containing `_contours` is a contour add-on of another map.
    static let variants = [
        Variant(key: "japan", packageID: "tmz-japan", region: "TMZ-JAPAN", mapType: "tmz", title: "OSM Japan"),
        Variant(key: "japan-contours", packageID: "tmz-japan-contours", region: "TMZ-JAPAN-CNTR",
                mapType: "tmz-contours", title: "\"Japan OSM\""),
    ]

    static func variant(_ package: MapPackage) -> Variant? {
        guard MapIdentity.normalizeProvider(package.providerId) == "tmz" else { return nil }
        return variants.first { $0.key == package.providerRegionId }
    }

    /// The reviewed source of a URL: HTTPS on the author's host, one
    /// `gmapsupp_YYMMDD[cntr].zip` below `/data/gmap/`, no query, port or escapes.
    static func reviewedSource(_ url: URL) -> (mapType: String, dataDate: MapVersion)? {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme == "https", components.host == sourceHost,
              components.user == nil, components.password == nil, components.port == nil,
              components.query == nil, components.fragment == nil,
              !url.absoluteString.contains("%"), components.path.hasPrefix(rootPath),
              let groups = OpenFietsMapProviderAdapter.fullMatch(
                  #"gmapsupp_([0-9]{2})([0-9]{2})([0-9]{2})(cntr)?\.zip"#,
                  String(components.path.dropFirst(rootPath.count))),
              groups.count == 4, let year = groups[0], let month = groups[1], let day = groups[2],
              let dataDate = OpenFietsMapProviderAdapter.day("\(day)-\(month)-20\(year)") else { return nil }
        return (groups[3] == nil ? "tmz" : "tmz-contours", dataDate)
    }

    static func validIdentity(_ package: MapPackage) -> Bool {
        guard let variant = variant(package) else { return false }
        return package.id == variant.packageID
            && package.canonicalRegionId == variant.region
            && package.regionId == variant.region
            && package.mapType == variant.mapType
            && package.countryCodes == ["JP"]
            && package.version.day != nil
    }

    func canonicalRegionIdentity(for package: MapPackage) -> CanonicalMapRegionIdentity? {
        CanonicalMapRegionIdentity(countryCode: "JP")
    }

    func expectedIMGIdentity(for package: MapPackage) -> MapIdentity? {
        guard Self.validIdentity(package), let variant = Self.variant(package),
              package.artifacts.count == 1,
              let artifact = package.mainArtifact, artifact.required,
              artifact.validationState == .validated,
              artifact.sourceProof == nil, artifact.osmapaSourceProof == nil,
              artifact.luckyMapsSourceProof == nil, artifact.openFietsMapSourceProof == nil,
              let proof = artifact.tmzSourceProof,
              proof.sourceURL == package.downloadURL, artifact.sourceURL == proof.sourceURL,
              let source = Self.reviewedSource(proof.sourceURL), source.mapType == variant.mapType,
              proof.imgCreatedAt == package.version.description,
              let buildDays = OpenFietsMapProviderAdapter.dayDistance(from: source.dataDate, to: package.version),
              (0...Self.buildWindowDays).contains(buildDays),
              proof.etag.hasPrefix("\""), proof.etag.hasSuffix("\""), proof.etag.count > 2,
              !proof.lastModified.isEmpty,
              ISO8601DateFormatter().date(from: proof.generatedAt) != nil,
              proof.sourceIdentity == "tmz:\(variant.mapType)",
              proof.mapType == variant.mapType, proof.imgTitle == variant.title,
              proof.familyId == Self.familyID,
              proof.headerIdentityValidated,
              proof.payloadPath == Self.payloadPath,
              proof.downloadSizeBytes == package.expectedDownloadSizeBytes,
              proof.installSizeBytes == package.installSizeBytes,
              proof.downloadSizeBytes > 0, proof.installSizeBytes >= 0x1000,
              proof.installSizeBytes <= Self.maximumIMGBytes,
              artifact.checksum == nil,
              proof.crc32.range(of: #"^[0-9a-f]{8}$"#, options: .regularExpression) != nil,
              proof.revision.range(of: #"^[a-f0-9]{64}$"#, options: .regularExpression) != nil else { return nil }
        return package.identity
    }
}

/// One T-MZ map per watch: the two maps share family ID 42 and their tiles.
/// The package's own managed file is its update path; the other managed
/// variant, any other map with family ID 42 or an unreadable IMG blocks.
/// Nothing is ever deleted, renamed or converted here.
extension TMZProviderAdapter {
    enum InstalledConflict: Equatable, Sendable {
        case otherVariantManaged(Variant)
        case sameMapID
        case unreadable

        var priority: Int {
            switch self {
            case .unreadable: return 0
            case .sameMapID: return 1
            case .otherVariantManaged: return 2
            }
        }
    }

    static let selectionConflictText = "Select either Japan or Japan with contours. These maps cannot be installed together."

    static func selectionConflictReason(_ packages: [MapPackage]) -> String? {
        packages.filter { MapIdentity.normalizeProvider($0.providerId) == "tmz" }.count > 1 ? selectionConflictText : nil
    }

    static func installedConflictMessage(for package: MapPackage, conflict: InstalledConflict) -> String {
        switch conflict {
        case .otherVariantManaged(let other):
            return "To install “\(package.name)”, first remove “\(other.name)” in Manage maps. These maps cannot be installed together."
        case .sameMapID:
            return "Another map on this device uses the same Garmin map ID as “\(package.name)”. Remove it before installing."
        case .unreadable:
            return "One map file could not be read. Disconnect and reconnect the device."
        }
    }
}
