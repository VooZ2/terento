import Foundation

enum EvidenceResult {
    case pass
    case fail
}

protocol DeviceFileReader: Sendable {
    func readFileInventory() throws -> [DeviceFile]
    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8]
    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]]
}

@main
struct Stage1ProviderNeutralTests {
    private static let packageRoot = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()
        .deletingLastPathComponent()
        .deletingLastPathComponent()

    private static var identityContractCatalogURL: URL {
        if let path = ProcessInfo.processInfo.environment["TERENTO_CATALOG_CONTRACT_PATH"],
           !path.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return URL(fileURLWithPath: path)
        }
        return packageRoot.appendingPathComponent(
            "Sources/TerentoPoC/Resources/Maps/catalog.json"
        )
    }

    private static func testBlockedCatalogStaysVisible() {
        do {
            let url = packageRoot.appendingPathComponent("Sources/TerentoPoC/Resources/Maps/catalog.json")
            var document = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
            var providers = document["providers"] as! [[String: Any]]
            for index in providers.indices {
                providers[index]["downloadBlockReason"] = "PROVIDER_DOWN"
                providers[index]["health"] = "DOWN"
            }
            document["providers"] = providers
            let catalog = try MapCatalogDocumentDecoder().decode(JSONSerialization.data(withJSONObject: document))
            expect(catalog.packages.count == 1149 && MapCatalogClientCompatibilityValidator().isCompatible(catalog),
                "all blocked providers retain complete compatible catalog")
            for lifecycle in [MapProviderLifecycleStatus.paused, .retired] {
                let emptyProvider = MapProvider(id: "empty-provider", name: "Empty provider", website: nil,
                    attribution: nil, licenseURL: nil, lifecycleStatus: lifecycle)
                let withEmptyProvider = MapCatalog(catalogVersion: catalog.catalogVersion,
                    updatedAt: catalog.updatedAt, providers: catalog.providers + [emptyProvider],
                    regions: catalog.regions, packages: catalog.packages)
                expect(MapCatalogClientCompatibilityValidator().isCompatible(withEmptyProvider),
                    "empty \(lifecycle) provider does not invalidate other providers")
            }
            let package = catalog.packages[0]
            expect(package.withArtifacts(package.artifacts).downloadBlockReason == "PROVIDER_DOWN"
                && package.acquisitionPackage(for: package.mainArtifact!).downloadBlockReason == "PROVIDER_DOWN",
                "artifact projections preserve download block")
            expect(MapPackageAcquisitionPolicyResolver().availability(for: package) != .available,
                "provider download block disables package acquisition")
            expect(package.withUnverifiedDownloadAvailability().downloadBlockReason == "PROVIDER_DOWN",
                "failed refresh preserves a known provider outage")
            for index in providers.indices { providers[index].removeValue(forKey: "downloadBlockReason") }
            document["providers"] = providers
            let websiteDown = try MapCatalogDocumentDecoder().decode(JSONSerialization.data(withJSONObject: document))
            let lithuania = websiteDown.packages.first { $0.providerId == "freizeitkarte" && MapPackageAcquisitionPolicyResolver().availability(for: $0) == .available }!
            expect(MapPackageAcquisitionPolicyResolver().availability(for: lithuania) == .available,
                "website-only aggregate DOWN cannot override explicit download availability")
            expect(lithuania.withUnverifiedDownloadAvailability().downloadBlockReason == "STATUS_UNVERIFIED",
                "failed refresh disables previously available downloads")
            let invalidMain = lithuania.withArtifacts(lithuania.artifacts.map { $0.withValidationState(.failed) })
            expect(invalidMain.requiredMainArtifactUnavailable,
                "failed required artifact blocks acquisition without a server block code")
        } catch { expect(false, "blocked catalog regression: \(error)") }
    }

    static func main() async {
        testBlockedCatalogStaysVisible()
        testCatalogLevelNoticeAndTestSwitch()
        testLegacyPackageGetsRequiredMainArtifact()
        testOptionalContoursDoesNotHideMainArtifact()
        testProviderNativeMetadataDecodesWithoutFZKSemantics()
        testCatalogAcceptsFractionalProviderTimestamps()
        testProviderRegistryHasNoImplicitDefaultAndSortsAlphabetically()
        testCatalogRegionsAreProviderScoped()
        testSourceKindsKeepProviderAndCustomInputsExplicit()
        testSourcePolicyRegistryResolvesByProviderID()
        testContourRolloutPolicyIsOffByDefault()
        testContourRolloutAllowlistMarksOnlyReviewedPackages()
        testBundledOpenTopoMapProviderPolicy()
        testMapRandoFixedHeaderAndIdentity()
        testOpenTopoMapIMGMetadataIsIdentified()
        testUnrecognizedProviderIMGKeepsWholeDescription()
        testOpenTopoMapContourIMGMetadataIsIdentified()
        testOpenTopoMapLegacyIdentityAliasIsScoped()
        testOpenTopoMapCompactDateHeaderIsIdentified()
        testOpenTopoMapSplitDateHeadersAreIdentified()
        testEveryBundledOpenTopoMapRowAcceptsBothDateHeaderForms()
        testEveryBundledFreizeitkarteRowMatchesProviderIdentity()
        testFreizeitkarteVersionMismatchRemainsRejected()
        testConfiguredCatalogContractIsCompatibleWithClient()
        testIncompatibleRemoteIdentityIsRejected()
        testBundledCatalogIncludesOpenTopoMap()
        testBundledProvidersHaveReviewedInstallPaths()
        testRemoteCatalogReceivesBundledProviderSupplement()
        testRemoteRenamedOpenTopoMapPackageReceivesBundledContours()
        testRemotePausedProviderDoesNotReceiveBundledPackages()
        testProviderLifecycleMetadataDecodesFailClosed()
        await testDownloadFailureUsesConfirmedProviderDownState()
        await testNetworkFailuresNameProvider()
        testProviderFailureMessages()
        await testFoundationDownloadTimeout()
        testPerPackageCatalogAcceptance()
        testTolerantDecodingOfUnknownArtifactKinds()
        await testRemoteAcceptanceAndAcquisitionValidation()

        print("PASS: 36 Stage 1 provider-neutral core tests")
    }

    /// Owner 2026-11-22: a reason the whole catalog shares is said once per
    /// page; the bundled-catalog switch works only in Debug and -local builds.
    private static func testCatalogLevelNoticeAndTestSwitch() {
        expect(MapCatalogSource.bundledFallback.installNotice
                == "Couldn't load the map list. Maps can't be installed right now."
                && MapCatalogSource.remote.installNotice == nil
                && MapCatalogSource.cachedRemote.installNotice == MapCatalogSource.cachedRemote.userLabel
                && MapCatalogSource.appUpdateRequired.installNotice == MapCatalogSource.appUpdateRequired.userLabel,
            "Install maps has one catalog notice, keeping the cached and update wording")
        expect(MapCatalogSource.bundledFallback.manageNotice == "Couldn't check for updates."
                && MapCatalogSource.cachedRemote.manageNotice == "Couldn't check for updates."
                && MapCatalogSource.remote.manageNotice == nil,
            "Manage maps says the failed check once for the page")
        let fallbackBlocked = MapAcquisitionAvailability.blocked(provider: "Freizeitkarte", reason: "STATUS_UNVERIFIED")
        let ownOutage = MapAcquisitionAvailability.blocked(provider: "BBBike", reason: "PROVIDER_DOWN")
        expect(MapCatalogSource.bundledFallback.sharedBlockReason == "STATUS_UNVERIFIED"
                && MapCatalogSource.bundledFallback.isShared(fallbackBlocked)
                && !MapCatalogSource.bundledFallback.isShared(ownOutage)
                && !MapCatalogSource.remote.isShared(fallbackBlocked)
                && !MapCatalogSource.bundledFallback.isShared(.withheldRussia)
                && MapCatalogSource.appUpdateRequired.isShared(.blocked(provider: "X", reason: "APP_UPDATE_REQUIRED")),
            "only the reason the whole catalog shares is hidden from rows")

        expect(!MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: true, releaseLabel: "1.3.0")
                && !MapCatalogTestSwitch.isAllowed(isDebug: true, isAppStore: true, releaseLabel: "1.3.0")
                && !MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: true, releaseLabel: nil),
            "a stable App Store or TestFlight build ignores the bundled-catalog switch")
        expect(MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: true, releaseLabel: "1.3.0-local")
                && MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: true, releaseLabel: " 1.3.0-local\n"),
            "an App Store configuration -local build honours the switch")
        expect(!MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: false, releaseLabel: "1.3.0")
                && !MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: false, releaseLabel: nil),
            "a stable DMG build ignores the switch")
        expect(MapCatalogTestSwitch.isAllowed(isDebug: false, isAppStore: false, releaseLabel: "1.3.0-local")
                && MapCatalogTestSwitch.isAllowed(isDebug: true, isAppStore: false, releaseLabel: "1.3.0"),
            "a -local Release build and a Debug build honour the switch")
        expect(MapCatalogTestSwitch.isRequested(environment: ["TERENTO_USE_BUNDLED_MAP_CATALOG": "1"], infoValue: nil)
                && MapCatalogTestSwitch.isRequested(environment: [:], infoValue: true)
                && !MapCatalogTestSwitch.isRequested(environment: ["TERENTO_USE_BUNDLED_MAP_CATALOG": "0"], infoValue: nil),
            "the switch is on only when asked for")
    }

    private static func bundledDocument() throws -> [String: Any] {
        let url = packageRoot.appendingPathComponent("Sources/TerentoPoC/Resources/Maps/catalog.json")
        return try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [String: Any]
    }

    private static func mutatedDocument(_ change: (inout [[String: Any]]) -> Void) throws -> Data {
        var document = try bundledDocument()
        var providers = document["providers"] as! [[String: Any]]
        change(&providers)
        document["providers"] = providers
        return try JSONSerialization.data(withJSONObject: document)
    }

    private static func testPerPackageCatalogAcceptance() {
        do {
            let validator = MapCatalogClientCompatibilityValidator()
            let catalog = try MapCatalogDocumentDecoder().decode(mutatedDocument { providers in
                var maps = providers[0]["maps"] as! [[String: Any]]
                maps[0]["sourceURL"] = "https://unreviewed.example/map.zip"
                providers[0]["maps"] = maps
                providers.append(["id": "future-provider", "name": "Future provider",
                    "maps": [["id": "future-provider-alb", "region": "ALB", "name": "Albania",
                              "version": ["year": 2026, "month": 5], "sizeBytes": 1,
                              "sourceURL": "https://future.example/alb.img", "identifier": "ALB"]]])
            })
            let badID = "freizeitkarte-alb"
            expect(!validator.isCompatible(catalog),
                "the strict release gate still rejects any incompatible package")
            guard let accepted = validator.acceptCompatiblePackages(catalog) else {
                return expect(false, "one bad package must not reject the whole catalog")
            }
            expect(accepted.droppedPackageIDs == [badID, "future-provider-alb"]
                && accepted.catalog.packages.count == 1149 - 1
                && !accepted.catalog.packages.contains { $0.id == badID },
                "only the incompatible package and the unknown provider's package are dropped")
            expect(!accepted.catalog.providers.contains { $0.id == "future-provider" }
                && accepted.catalog.providers.count == 4,
                "a provider without an adapter in this app version is omitted with its packages")
            expect(accepted.catalog.packages.allSatisfy(validator.isPackageCompatible),
                "every kept package passed adapter, reviewed host and IMG identity checks")
            expect(validator.isCompatible(accepted.catalog), "the accepted subset satisfies the strict gate")

            let duplicateIDs = MapCatalog(catalogVersion: catalog.catalogVersion, updatedAt: catalog.updatedAt,
                providers: catalog.providers, regions: catalog.regions,
                packages: catalog.packages + [catalog.packages[1]])
            expect(validator.acceptCompatiblePackages(duplicateIDs) == nil,
                "duplicate package IDs remain a whole-catalog invariant failure")
            let duplicateProviders = MapCatalog(catalogVersion: catalog.catalogVersion, updatedAt: catalog.updatedAt,
                providers: catalog.providers + [catalog.providers[0]], regions: catalog.regions,
                packages: catalog.packages)
            expect(validator.acceptCompatiblePackages(duplicateProviders) == nil,
                "duplicate providers remain a whole-catalog invariant failure")
            let onlyBad = MapCatalog(catalogVersion: catalog.catalogVersion, updatedAt: catalog.updatedAt,
                providers: catalog.providers, regions: catalog.regions,
                packages: catalog.packages.filter { $0.id == badID })
            expect(validator.acceptCompatiblePackages(onlyBad) == nil,
                "a catalog with no compatible package is incompatible with this app version")
            let bbbike = catalog.packages.filter { MapIdentity.normalizeProvider($0.providerId) == "bbbike" }
            let twin = bbbike[0].withArtifacts(bbbike[0].artifacts)
            let renamedTwin = MapPackage(id: "bbbike-duplicate-identity", providerId: twin.providerId,
                regionId: twin.regionId, name: twin.name, version: twin.version, sizeBytes: twin.sizeBytes,
                sourceURL: twin.sourceURL, releaseDate: twin.releaseDate, identifier: twin.identifier,
                downloadSizeBytes: twin.downloadSizeBytes, installSizeBytes: twin.installSizeBytes,
                providerRegionId: twin.providerRegionId, canonicalRegionId: twin.canonicalRegionId,
                mapType: twin.mapType, artifacts: twin.artifacts)
            let withTwin = MapCatalog(catalogVersion: catalog.catalogVersion, updatedAt: catalog.updatedAt,
                providers: catalog.providers, regions: catalog.regions, packages: catalog.packages + [renamedTwin])
            if let twinAccepted = validator.acceptCompatiblePackages(withTwin), renamedTwin.identity == bbbike[0].identity {
                expect(!twinAccepted.catalog.packages.contains { $0.id == bbbike[0].id || $0.id == renamedTwin.id },
                    "packages that share one BBBike IMG identity are both dropped")
            }
        } catch {
            expect(false, "per-package acceptance fixture: \(error)")
        }
    }

    private static func testTolerantDecodingOfUnknownArtifactKinds() {
        do {
            let data = try mutatedDocument { providers in
                var maps = providers[0]["maps"] as! [[String: Any]]
                let main: [String: Any] = ["id": "\(maps[0]["id"]!)-main", "kind": "main", "required": true,
                    "sourceURL": maps[0]["sourceURL"]!, "validationState": "validated"]
                maps[0]["artifacts"] = [main, ["id": "future-hillshade", "kind": "hillshade", "required": false]]
                maps[1]["artifacts"] = [["id": "future-required", "kind": "vector-tiles", "required": true]]
                providers[0]["maps"] = maps
            }
            do {
                _ = try MapCatalogDocumentDecoder().decode(data)
                expect(false, "strict decoding keeps rejecting unknown artifact kinds")
            } catch {
                expect(true, "strict decoding keeps rejecting unknown artifact kinds")
            }
            let report = try MapCatalogDocumentDecoder().decodeTolerant(data)
            let first = report.catalog.packages.first { $0.id == "freizeitkarte-alb" }
            expect(first != nil && first?.artifacts.count == 1 && first?.mainArtifact != nil,
                "an optional artifact of an unknown kind is ignored without dropping its package")
            expect(report.droppedPackageCount == 1 && report.droppedPackageIDs.count == 1
                && report.catalog.packages.count == 1148,
                "a required artifact of an unknown kind drops only its own package")
        } catch {
            expect(false, "tolerant decoding fixture: \(error)")
        }
    }

    private static func testRemoteAcceptanceAndAcquisitionValidation() async {
        func loader(_ body: Data, status: Int = 200) -> MapCatalogLoader {
            MapCatalogLoader(endpoint: URL(string: "https://catalog.example/catalog-v4.json")!,
                contourRolloutPolicy: MapContourRolloutPolicy(mode: .publicValidated),
                dataLoader: { request in
                    (body, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil,
                        headerFields: ["Content-Type": "application/json"])!)
                })
        }
        func reason(_ error: Error) -> String? {
            if case let MapAcquisitionError.acquisitionWithheld(.blocked(_, reason)) = error { return reason }
            return nil
        }
        do {
            let partial = try mutatedDocument { providers in
                var maps = providers[0]["maps"] as! [[String: Any]]
                maps[0]["sourceURL"] = "https://unreviewed.example/map.zip"
                providers[0]["maps"] = maps
            }
            let catalog = try MapCatalogDocumentDecoder().decode(partial)
            let bad = catalog.packages.first { $0.id == "freizeitkarte-alb" }!
            let good = catalog.packages.first { $0.id == "freizeitkarte-and" }
                ?? catalog.packages.first { $0.providerId == "freizeitkarte" && $0.id != bad.id }!
            let remote = try await loader(partial).loadAcceptedRemote()
            expect(remote.droppedPackageCount == 1 && remote.droppedPackageIDs == [bad.id],
                "the runtime remote load keeps every compatible package and counts the dropped one")
            try await loader(partial).validateCurrentAvailability(package: good)
            expect(true, "acquiring a compatible package is not blocked by an unrelated incompatible package")
            do {
                try await loader(partial).validateCurrentAvailability(package: bad)
                expect(false, "an incompatible package itself cannot be acquired")
            } catch {
                expect(reason(error) == "APP_UPDATE_REQUIRED",
                    "an incompatible package asks for a Terento update instead of a connection check")
            }

            let broken = try JSONSerialization.data(withJSONObject: ["catalogVersion": 9, "providers": "future"])
            do {
                try await loader(broken).validateCurrentAvailability(package: good)
                expect(false, "an incompatible document blocks acquisition")
            } catch {
                expect(reason(error) == "APP_UPDATE_REQUIRED",
                    "an incompatible catalog document is reported as update required, not as offline")
            }
            for (body, status) in [(Data("<html>portal</html>".utf8), 200), (partial, 503)] {
                do {
                    try await loader(body, status: status).validateCurrentAvailability(package: good)
                    expect(false, "an unusable response blocks acquisition")
                } catch {
                    expect(reason(error) == "STATUS_UNVERIFIED",
                        "a portal page or HTTP error stays a connection problem, not an update request")
                }
            }
            let message = MapAcquisitionAvailability.blocked(provider: "Freizeitkarte", reason: "APP_UPDATE_REQUIRED")
                .detailedExplanation ?? ""
            expect(message.contains("Update Terento") && !message.contains("connection"),
                "the update-required message never tells the user to check the connection")
            expect(MapCatalogSource.appUpdateRequired.userLabel.contains("Update Terento"),
                "the catalog status label names the Terento update")
            let remoteOnlyFZK = try mutatedDocument { providers in
                providers = providers.filter { ($0["id"] as? String) == "freizeitkarte" }
            }
            let merged = try await loader(remoteOnlyFZK).loadCurrentMerged()
            let mergedProviders = Set(merged.catalog.providers.map { MapIdentity.normalizeProvider($0.id) })
            expect(merged.source == .remote && mergedProviders == ["freizeitkarte", "opentopomap", "bbbike", "maprando"]
                && merged.catalog.packages.count == 1149,
                "the shared connect/refresh load merges bundled-only providers instead of dropping them")
            let bundledContours = try MapCatalogDocumentDecoder().decode(JSONSerialization.data(withJSONObject: bundledDocument()))
                .packages.filter { $0.artifacts.contains { $0.kind == .contours } }.count
            expect(merged.catalog.packages.filter { $0.artifacts.contains { $0.kind == .contours } }.count == bundledContours,
                "the shared load keeps bundled optional contour artifacts, so refresh cannot prune them")
            let fallback = try await MapCatalogLoader(endpoint: URL(string: "https://catalog.example/incompatible.json")!,
                dataLoader: { request in
                    (broken, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!)
                }).loadRemoteThenFallback()
            expect(fallback.source == .appUpdateRequired
                && fallback.catalog.packages.allSatisfy { $0.downloadBlockReason != nil }
                && fallback.catalog.packages.contains { $0.downloadBlockReason == "APP_UPDATE_REQUIRED" },
                "an incompatible catalog keeps maps browsable and marks installs as needing a Terento update")
            let offline = try await MapCatalogLoader(endpoint: URL(string: "https://catalog.example/offline.json")!,
                dataLoader: { _ in throw URLError(.notConnectedToInternet) }).loadRemoteThenFallback()
            expect(offline.source == .bundledFallback
                && offline.catalog.packages.contains { $0.downloadBlockReason == "STATUS_UNVERIFIED" },
                "a real network failure keeps the bundled fallback and its connection guidance")
            func fallbackReason(_ name: String,
                                _ load: @escaping @Sendable (URLRequest) async throws -> (Data, URLResponse)) async throws
                -> MapCatalogFallbackReason? {
                let result = try await MapCatalogLoader(endpoint: URL(string: "https://catalog.example/\(name).json")!,
                    dataLoader: load).loadRemoteThenFallback()
                expect(result.source == .bundledFallback, "\(name) uses the bundled fallback")
                return result.fallbackReason
            }
            func answer(_ status: Int, _ body: Data) -> @Sendable (URLRequest) async throws -> (Data, URLResponse) {
                { request in (body, HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!) }
            }
            let timedOut = try await fallbackReason("reason-timeout") { _ in throw URLError(.timedOut) }
            let serverError = try await fallbackReason("reason-http", answer(503, Data("{}".utf8)))
            let portal = try await fallbackReason("reason-portal", answer(200, Data("<html>Sign in</html>".utf8)))
            let noHost = try await fallbackReason("reason-host") { _ in throw URLError(.cannotFindHost) }
            let noEndpoint = try await MapCatalogLoader(endpoint: nil).loadRemoteThenFallback().fallbackReason
            expect(offline.fallbackReason == .offline && timedOut == .timeout && serverError == .httpError
                && portal == .invalidResponse && noHost == .unavailable && noEndpoint == .unavailable
                && fallback.fallbackReason == nil,
                "the bundled fallback carries one closed reason; an incompatible catalog is an update notice instead")
            expect(good.withAppUpdateRequiredDownloadAvailability().downloadBlockReason == "APP_UPDATE_REQUIRED"
                && MapPackageAcquisitionPolicyResolver().availability(for: good.withAppUpdateRequiredDownloadAvailability()) != .available,
                "update-required fallback catalogs keep browsing but disable downloads")
        } catch {
            expect(false, "remote acceptance fixture: \(error)")
        }
    }

    private static func testLegacyPackageGetsRequiredMainArtifact() {
        let package = makePackage()
        expect(
            package.artifacts.count == 1
                && package.mainArtifact?.kind == .main
                && package.mainArtifact?.required == true
                && package.mainArtifact?.sizeBytes == 300
                && package.hasUsableMainArtifact,
            "legacy catalog packages gain one required usable main artifact"
        )
    }

    private static func testOptionalContoursDoesNotHideMainArtifact() {
        let package = MapPackage(
            id: "opentopomap-ltu",
            providerId: "opentopomap",
            regionId: "LTU",
            name: "Lithuania",
            version: version(2026, 8),
            sizeBytes: 500,
            sourceURL: URL(string: "https://maps.example/ltu.zip"),
            releaseDate: nil,
            identifier: "LTU",
            artifacts: [
                MapArtifact(
                    id: "opentopomap-ltu-main",
                    kind: .main,
                    required: true,
                    providerId: "opentopomap",
                    providerRegionId: "LTU",
                    canonicalRegionId: "LTU",
                    version: version(2026, 8),
                    sourceURL: URL(string: "https://maps.example/ltu.zip"),
                    sizeBytes: 450
                ),
                MapArtifact(
                    id: "opentopomap-ltu-contours",
                    kind: .contours,
                    required: false,
                    providerId: "opentopomap",
                    providerRegionId: "LTU",
                    canonicalRegionId: "LTU",
                    version: version(2026, 8),
                    sourceURL: nil,
                    sizeBytes: nil,
                    validationState: .unavailable
                )
            ]
        )

        expect(
            package.mainArtifact?.required == true
                && package.optionalArtifacts.count == 1
                && package.optionalArtifacts.first?.kind == .contours
                && package.hasUsableMainArtifact,
            "an unavailable optional contours artifact does not block the main map"
        )
    }

    private static func testContourRolloutPolicyIsOffByDefault() {
        let package = makePackageWithContour(id: "opentopomap-andorra")
        let remotelyValidated = package.withArtifacts(
            package.artifacts.map { artifact in
                artifact.kind == .contours
                    ? artifact.withValidationState(.validated)
                    : artifact
            }
        )
        let catalog = makeContractCatalog(package: remotelyValidated)
        let publicCatalog = MapContourRolloutPolicy(mode: .publicValidated).applying(to: catalog)
        expect(publicCatalog.packages.first?.optionalArtifacts.first?.validationState == .validated,
               "public rollout retains independently validated contours")
        let unreviewed = MapContourRolloutPolicy(mode: .publicValidated)
            .applying(to: makeContractCatalog(package: package))
        expect(unreviewed.packages.first?.optionalArtifacts.first?.validationState != .validated,
               "public rollout never promotes unreviewed contours")
        let applied = MapContourRolloutPolicy().applying(to: catalog)
        expect(
            applied.packages.first?.optionalArtifacts.first?.validationState == .notValidated,
            "contour rollout stays off by default"
        )
    }

    private static func testContourRolloutAllowlistMarksOnlyReviewedPackages() {
        let reviewed = makePackageWithContour(id: "opentopomap-andorra")
        let unreviewed = makePackageWithContour(id: "opentopomap-lithuania")
        let catalog = MapCatalog(
            catalogVersion: 1,
            updatedAt: Date(timeIntervalSince1970: 0),
            providers: [
                MapProvider(
                    id: "opentopomap",
                    name: "OpenTopoMap",
                    website: URL(string: "https://opentopomap.org/"),
                    attribution: "OpenTopoMap",
                    licenseURL: URL(string: "https://opentopomap.org/about"),
                    health: .healthy
                )
            ],
            regions: [],
            packages: [reviewed, unreviewed]
        )
        let applied = MapContourRolloutPolicy(
            mode: .allowlist,
            allowlist: [reviewed.id]
        ).applying(to: catalog)
        expect(
            applied.packages.first(where: { $0.id == reviewed.id })?.optionalArtifacts.first?.validationState == .validated
                && applied.packages.first(where: { $0.id == unreviewed.id })?.optionalArtifacts.first?.validationState == .notValidated,
            "contour allowlist activates only reviewed packages"
        )
    }

    private static func testProviderNativeMetadataDecodesWithoutFZKSemantics() {
        let json = """
        {
          "catalogVersion": 2,
          "updatedAt": "2026-08-31T08:00:00Z",
          "providers": [
            {
              "id": "opentopomap",
              "name": "OpenTopoMap",
              "website": "https://garmin.opentopomap.org/",
              "attribution": "OpenTopoMap",
              "licenseURL": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
              "licenseInformation": "CC BY-NC-SA 4.0",
              "maps": [
                {
                  "id": "opentopomap-ltu",
                  "region": "LTU",
                  "providerRegionId": "lithuania",
                  "canonicalRegionId": "LTU",
                  "name": "Lithuania",
                  "countryCodes": ["LT"],
                  "regionKind": "country",
                  "tags": ["topo", "outdoor"],
                  "capabilities": ["routing", "contours-optional"],
                  "version": { "year": 2026, "month": 8 },
                  "releaseMetadata": {
                    "releaseId": "otm-2026-08-31",
                    "versionLabel": "2026-08-31 generated",
                    "generatedAt": "2026-08-31",
                    "sourceUpdatedAt": "2026-08-30"
                  },
                  "sizeBytes": 500,
                  "artifacts": [
                    {
                      "id": "opentopomap-ltu-main",
                      "kind": "main",
                      "required": true,
                      "sourceURL": "https://garmin.opentopomap.org/europe/lithuania/otm-lithuania.zip",
                      "sizeBytes": 450
                    },
                    {
                      "id": "opentopomap-ltu-contours",
                      "kind": "contours",
                      "required": false,
                      "sourceURL": "https://garmin.opentopomap.org/europe/lithuania/otm-lithuania-contours.zip",
                      "sizeBytes": 50
                    }
                  ]
                }
              ]
            }
          ]
        }
        """

        do {
            let catalog = try MapCatalogDocumentDecoder().decode(Data(json.utf8))
            let package = catalog.packages.first
            expect(
                catalog.providers.first?.licenseInformation == "CC BY-NC-SA 4.0"
                    && package?.providerRegionId == "lithuania"
                    && package?.canonicalRegionId == "LTU"
                    && package?.countryCodes == ["LT"]
                    && package?.tags == ["topo", "outdoor"]
                    && package?.releaseMetadata?.releaseId == "otm-2026-08-31"
                    && package?.artifacts.map(\.kind) == [.main, .contours],
                "provider-native release, region, tags, and artifact metadata decode neutrally"
            )
        } catch {
            expect(false, "provider-native release, region, tags, and artifact metadata decode neutrally")
        }

        func credits(_ attribution: String?, _ license: String?) -> [String] {
            MapProvider(id: "p", name: "P", website: nil, attribution: attribution, licenseURL: nil, licenseInformation: license).creditLines
        }
        let osm = "Map data © OpenStreetMap contributors"
        expect(
            credits("\(osm); produced map © FZK project", "\(osm) (ODbL); produced map © FZK project. Contours vary.")
                == ["\(osm) (ODbL); produced map © FZK project. Contours vary."]
                && credits("\(osm); produced map © OpenTopoMap", "CC BY-NC-SA 4.0; not for resale.")
                == ["\(osm); produced map © OpenTopoMap", "CC BY-NC-SA 4.0; not for resale."]
                && credits("\(osm); a long credit that the licence text does not repeat", "\(osm) (ODbL)").count == 2
                && credits("T-MZ", nil) == ["T-MZ"]
                && credits(nil, nil).isEmpty,
            "About shows one credit line when the licence text repeats the attribution, and both otherwise"
        )
    }

    private static func testCatalogAcceptsFractionalProviderTimestamps() {
        let json = """
        {
          "catalogVersion": 2,
          "updatedAt": "2026-08-31T17:53:40Z",
          "providers": [
            {
              "id": "opentopomap",
              "name": "OpenTopoMap",
              "status": "ACTIVE",
              "health": "HEALTHY",
              "lastCheckedAt": "2026-08-31T17:53:03.865470+00:00",
              "lastSuccessfulCatalogSync": "2026-08-31T17:53:29.293507+00:00",
              "maps": []
            }
          ]
        }
        """

        do {
            let catalog = try MapCatalogDocumentDecoder().decode(Data(json.utf8))
            let provider = catalog.providers.first
            expect(
                provider?.lastCheckedAt != nil
                    && provider?.lastSuccessfulCatalogSync != nil,
                "catalog timestamps accept RFC 3339 fractional seconds on every supported macOS"
            )
        } catch {
            expect(
                false,
                "catalog timestamps accept RFC 3339 fractional seconds on every supported macOS"
            )
        }
    }

    private static func testProviderRegistryHasNoImplicitDefaultAndSortsAlphabetically() {
        let registry = MapProviderRegistry(adapters: [])
        let catalog = MapCatalog(
            catalogVersion: 1,
            updatedAt: Date(timeIntervalSince1970: 0),
            providers: [
                MapProvider(id: "z-provider", name: "Zulu", website: nil, attribution: nil, licenseURL: nil),
                MapProvider(id: "a-provider", name: "Alpha", website: nil, attribution: nil, licenseURL: nil)
            ],
            regions: [],
            packages: []
        )

        expect(
            registry.adapter(for: "freizeitkarte") == nil
                && catalog.sortedProviders.map(\.name) == ["Alpha", "Zulu"],
            "provider registry has no implicit provider and catalog presentation is alphabetical"
        )
    }

    private static func testCatalogRegionsAreProviderScoped() {
        let catalog = MapCatalog(
            catalogVersion: 1,
            updatedAt: Date(timeIntervalSince1970: 0),
            providers: [],
            regions: [
                MapRegion(id: "LTU", name: "Alpha Lithuania", country: "LT", providerId: "a-provider"),
                MapRegion(id: "LTU", name: "Zulu Lithuania", country: "LT", providerId: "z-provider")
            ],
            packages: []
        )

        expect(
            catalog.region(for: "LTU", providerId: "a-provider")?.name == "Alpha Lithuania"
                && catalog.region(for: "LTU", providerId: "z-provider")?.name == "Zulu Lithuania",
            "the same region token resolves to the correct provider-scoped region"
        )
    }

    private static func testSourceKindsKeepProviderAndCustomInputsExplicit() {
        let providerPackage = makePackage()
        let customPackage = MapPackage(
            id: "custom-import", providerId: "custom", regionId: "custom-import",
            name: "Imported map", version: version(2026, 8), sizeBytes: 300,
            sourceURL: nil, releaseDate: nil, identifier: nil, sourceKind: .custom
        )

        expect(
            providerPackage.sourceKind == .provider && customPackage.sourceKind == .custom,
            "provider downloads and local custom files have explicit source kinds"
        )
    }

    private static func testSourcePolicyRegistryResolvesByProviderID() {
        let registry = ReviewedProviderURLPolicyRegistry(policies: [
            "Example Provider": ReviewedProviderURLPolicy(allowedHosts: ["maps.example"])
        ])
        let accepted = URL(string: "https://maps.example/map.zip")!
        let rejected = URL(string: "https://other.example/map.zip")!

        do {
            guard let policy = registry.policy(for: "example-provider") else {
                expect(false, "source host policy resolves by normalized provider ID")
                return
            }
            try policy.validate(accepted)
            do {
                try policy.validate(rejected)
                expect(false, "source host policy resolves by normalized provider ID")
            } catch MapAcquisitionError.untrustedSourceURL {
                expect(true, "source host policy resolves by normalized provider ID")
            } catch {
                expect(false, "source host policy resolves by normalized provider ID")
            }
        } catch {
            expect(false, "source host policy resolves by normalized provider ID")
        }
    }

    private static func testBundledOpenTopoMapProviderPolicy() {
        let package = MapPackage(
            id: "opentopomap-ltu",
            providerId: "opentopomap",
            regionId: "LTU",
            name: "Lithuania",
            version: version(2026, 5),
            sizeBytes: 219_494_190,
            sourceURL: URL(string: "https://garmin.opentopomap.org/europe/lithuania/otm-lithuania.zip"),
            releaseDate: "2026-05-25",
            identifier: "otm-lithuania",
            countryCodes: ["LT"]
        )
        let resolver = MapPackageAcquisitionPolicyResolver()
        let officialURL = package.sourceURL!

        do {
            try ReviewedProviderURLPolicyRegistry.bundled
                .policy(for: package.providerId)!
                .validate(officialURL)
            expect(
                resolver.canonicalIdentity(for: package)?.countryCode == "LT"
                    && resolver.availability(for: package) == .available,
                "bundled OpenTopoMap adapter resolves an official Lithuania package"
            )
        } catch {
            expect(false, "bundled OpenTopoMap adapter resolves an official Lithuania package")
        }
    }

    private static func testMapRandoFixedHeaderAndIdentity() {
        // Observed official Lithuania and Algeria descriptions, fetched as
        // bounded 4 KiB HTTP ranges. Binary gaps must never enter the title.
        for (title, token, day) in [("Lituanie", "lituanie", 2), ("Algerie", "Algérie", 1), ("France Courbes IGN", "France_Courbes_IGN", 1)] {
            var bytes = Array(repeating: UInt8(0), count: 4096)
            write("DSKIMG", at: 0x10, to: &bytes)
            write("GARMIN", at: 0x41, to: &bytes)
            let header = Array(String(format: "MapRando %@ %02d.09.2026", title, day).utf8)
            for index in 0..<50 { bytes[index < 20 ? 0x49 + index : 0x65 + index - 20] = index < header.count ? header[index] : 32 }
            let metadata = GarminIMGMetadataParser().parse(bytes, filename: "misleading-other-map.img")
            expect(metadata?.version == MapVersion(year: 2026, month: 9, day: day)
                && MapIdentity(provider: metadata?.provider, region: metadata?.region) == MapIdentity(provider: "maprando", region: token),
                "MapRando \(token) fixed header preserves exact variant and daily release independently of filename")
            bytes[0x49] = 0
            expect(GarminIMGMetadataParser().parse(bytes, filename: "MapRando_Lituanie_2026_09_02.img")?.provider == nil,
                "filename alone cannot identify MapRando")
        }
        let policy = ReviewedProviderURLPolicyRegistry.bundled.policy(for: "maprando")
        expect(policy != nil && (try? policy?.validate(URL(string: "https://ravenfeld.fr/MapRando/Lituanie/MapRando_Lituanie_2026_09_02.img")!)) != nil,
            "MapRando uses reviewed direct source policy")
    }

    private static func testOpenTopoMapIMGMetadataIsIdentified() {
        var bytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &bytes)
        write("GARMIN", at: 0x41, to: &bytes)
        write("OpenTopoMap Lithuani", at: 0x49, to: &bytes)
        write("a 2026-05-24", at: 0x65, to: &bytes)

        let metadata = GarminIMGMetadataParser().parse(bytes)
        expect(
            metadata?.provider == "OpenTopoMap"
                && metadata?.region == "LTU"
                && metadata?.name == "OpenTopoMap Lithuania"
                && metadata?.version == version(2026, 5),
            "OpenTopoMap Garmin IMG headers resolve provider, Lithuania, name, and release"
        )

        var longNameBytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &longNameBytes)
        write("GARMIN", at: 0x41, to: &longNameBytes)
        write("OpenTopoMap Saint-he", at: 0x49, to: &longNameBytes)
        write("lena-ascension-an 2026-05-10", at: 0x65, to: &longNameBytes)
        let longNameMetadata = GarminIMGMetadataParser().parse(
            longNameBytes,
            filename: "otm-saint-helena-ascension-and-tristan-da-cunha.img"
        )
        expect(
            longNameMetadata?.region == "SAINTHELENAASCENSIONANDTRISTANDACUNHA",
            "long OpenTopoMap IMG names use the exact provider filename when the fixed header is truncated"
        )
    }

    private static func testUnrecognizedProviderIMGKeepsWholeDescription() {
        // A map from another source (MapForge style, built with mkgmap): the
        // 50-byte description is split at byte 20 across the binary gap.
        func image(_ title: String, padding: UInt8) -> [UInt8] {
            var bytes = Array(repeating: UInt8(0), count: 4096)
            write("DSKIMG", at: 0x10, to: &bytes)
            write("GARMIN", at: 0x41, to: &bytes)
            let header = Array(title.utf8)
            for index in 0..<50 {
                bytes[index < 20 ? 0x49 + index : 0x65 + index - 20] = index < header.count ? header[index] : padding
            }
            bytes[0x5D] = 0x01 // binary gap byte must never enter the name
            return bytes
        }

        let long = GarminIMGMetadataParser().parse(image("MF Leisure with Contours", padding: 32), filename: "mf.img")
        expect(long?.provider == nil && long?.name == "MF Leisure with Contours",
            "an unrecognized map keeps its whole header description, not the first 20 bytes")

        let accented = GarminIMGMetadataParser().parse(image("MF Hiking Kranjska Šmarna gora", padding: 0), filename: "pk.img")
        expect(accented?.name == "MF Hiking Kranjska Šmarna gora",
            "a UTF-8 character across the 20-byte split survives in the name")

        let short = GarminIMGMetadataParser().parse(image("MF Winter", padding: 0), filename: "w.img")
        expect(short?.name == "MF Winter", "a short NUL-padded description stays unchanged")

        var otm = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &otm)
        write("GARMIN", at: 0x41, to: &otm)
        write("OpenTopoMap Lithuani", at: 0x49, to: &otm)
        write("a 2026-05-24", at: 0x65, to: &otm)
        expect(GarminIMGMetadataParser().parse(otm)?.name == "OpenTopoMap Lithuania",
            "recognized provider names keep their provider-specific parsing")
    }

    private static func testOpenTopoMapContourIMGMetadataIsIdentified() {
        var bytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &bytes)
        write("GARMIN", at: 0x41, to: &bytes)
        write("OpenTopoMap Lithuani", at: 0x49, to: &bytes)
        // The official contours image has no generated release in this fixed
        // header; `&a` is the provider's continuation of "Lithuani".
        write("&a contours", at: 0x65, to: &bytes)

        let metadata = GarminIMGMetadataParser().parse(
            bytes,
            filename: "terento_opentopomap_ltu_contours.img"
        )
        expect(
            metadata?.provider == "OpenTopoMap"
                && metadata?.region == "LTU"
                && metadata?.version == nil
                && metadata?.name == "OpenTopoMap Lithuania contours",
            "OpenTopoMap contour IMG headers keep the main region and allow a catalog release fallback"
        )
    }

    private static func testOpenTopoMapLegacyIdentityAliasIsScoped() {
        let legacyOpenTopoMap = MapIdentity(provider: "OpenTopoMap", region: "LTU")
        let currentOpenTopoMap = MapIdentity(provider: "opentopomap", region: "LITHUANIA")
        let unrelatedFreizeitkarte = MapIdentity(provider: "freizeitkarte", region: "LTU")
        let unrelatedTarget = MapIdentity(provider: "freizeitkarte", region: "LVA")

        expect(
            MapIdentityMatcher.matches(
                actual: legacyOpenTopoMap,
                expected: currentOpenTopoMap
            )
                && !MapIdentityMatcher.matches(
                    actual: unrelatedFreizeitkarte,
                    expected: unrelatedTarget
                ),
            "the OTM Lithuania legacy alias is accepted without weakening other provider identity checks"
        )
    }

    private static func testOpenTopoMapCompactDateHeaderIsIdentified() {
        var bytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &bytes)
        write("GARMIN", at: 0x41, to: &bytes)
        write("OpenTopoMap Azores 2", at: 0x49, to: &bytes)
        write("026-05-24", at: 0x65, to: &bytes)

        let metadata = GarminIMGMetadataParser().parse(
            bytes,
            filename: "otm-azores.img"
        )
        expect(
            metadata?.provider == "OpenTopoMap"
                && metadata?.region == "AZORES"
                && metadata?.version == version(2026, 5)
                && metadata?.rawVersion == "Generated 2026-05-24",
            "OpenTopoMap compact Garmin date headers normalize to their 20YY release"
        )
    }

    private static func testOpenTopoMapSplitDateHeadersAreIdentified() {
        let parser = GarminIMGMetadataParser()
        let cases: [(filename: String, description: String, detail: String, version: MapVersion)] = [
            ("otm-alps.img", "OpenTopoMap Alps 202", "6-05-24", version(2026, 5)),
            ("otm-benin.img", "OpenTopoMap Benin 20", "26-08-26", version(2026, 8))
        ]

        let allCasesPass = cases.allSatisfy { item in
            var bytes = Array(repeating: UInt8(0), count: 8192)
            write("DSKIMG", at: 0x10, to: &bytes)
            write("GARMIN", at: 0x41, to: &bytes)
            write(item.description, at: 0x49, to: &bytes)
            write(item.detail, at: 0x65, to: &bytes)

            let metadata = parser.parse(bytes, filename: item.filename)
            return metadata?.provider == "OpenTopoMap"
                && metadata?.version == item.version
        }

        expect(
            allCasesPass,
            "OpenTopoMap dates split across fixed IMG header fields normalize before version validation"
        )
    }

    private static func testEveryBundledOpenTopoMapRowAcceptsBothDateHeaderForms() {
        do {
            let data = try Data(contentsOf: identityContractCatalogURL)
            let catalog = try MapCatalogDocumentDecoder().decode(data)
            let packages = catalog.packages.filter { $0.providerId == "opentopomap" }
            let parser = GarminIMGMetadataParser()
            let versionParser = OpenTopoMapVersionParser()

            // The bundled catalog is exact; a live catalog lists only installable maps.
            let usesBundledCatalog = identityContractCatalogURL == packageRoot.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            )
            let allRowsPass = (usesBundledCatalog ? packages.count == 173 : !packages.isEmpty)
                && packages.allSatisfy { package in
                let providerRegion = package.providerRegionId
                let version = package.version
                let day = 24
                let fullDate = String(format: "%04d-%02d-%02d", version.year, version.month, day)
                let compactDate = String(format: "0%02d-%02d-%02d", version.year % 100, version.month, day)
                let filename = "otm-\(providerRegion).img"

                let fullVersion = versionParser.parse("Generated \(fullDate)")
                let compactVersion = versionParser.parse("Generated \(compactDate)")
                let fullMetadata = parser.parse(
                    makeOpenTopoMapIMG(date: fullDate),
                    filename: filename
                )
                let compactMetadata = parser.parse(
                    makeOpenTopoMapIMG(date: compactDate),
                    filename: filename
                )
                let splitMetadata = [
                    makeOpenTopoMapIMG(
                        description: "OpenTopoMap test 202",
                        detail: "6-\(String(format: "%02d", version.month))-24"
                    ),
                    makeOpenTopoMapIMG(
                        description: "OpenTopoMap test-#20",
                        detail: "26-\(String(format: "%02d", version.month))-26"
                    )
                ].compactMap {
                    parser.parse($0, filename: filename)
                }

                let metadataMatches = [fullMetadata, compactMetadata]
                    .compactMap { $0 }
                    .allSatisfy { metadata in
                        MapIdentityMatcher.matches(
                            actual: MapIdentity(
                                provider: metadata.provider,
                                region: metadata.region
                            ),
                            expected: package.identity,
                            providerRegionId: package.providerRegionId,
                            identifier: package.identifier
                        )
                    }
                let splitMetadataMatches = splitMetadata.allSatisfy { metadata in
                    MapIdentityMatcher.matches(
                        actual: MapIdentity(
                            provider: metadata.provider,
                            region: metadata.region
                        ),
                        expected: package.identity,
                        providerRegionId: package.providerRegionId,
                        identifier: package.identifier
                    )
                }
                let rowPasses = fullVersion == version
                    && compactVersion == version
                    && fullMetadata?.provider == "OpenTopoMap"
                    && compactMetadata?.provider == "OpenTopoMap"
                    && metadataMatches
                    && fullMetadata?.version == version
                    && compactMetadata?.version == version
                    && splitMetadata.count == 2
                    && splitMetadata.allSatisfy { $0.provider == "OpenTopoMap" }
                    && splitMetadataMatches
                    && (package.mainArtifact?.version ?? package.version) == version
                    && package.optionalArtifacts.allSatisfy {
                        $0.kind == .contours && $0.required == false && $0.version != nil
                    }
                if !rowPasses {
                    print("OpenTopoMap catalog validation failed for \(package.id) [\(providerRegion)] release \(version)")
                }
                return rowPasses
            }

            // 170: the shared Canada contours add-on (otm-canada-contours.zip) is not
            // offered for Canada East or West, the same as the live collector (#650).
            let contourRows = packages.flatMap(\.optionalArtifacts).filter { $0.kind == .contours }
            let requiresBundledContourFixture = ProcessInfo.processInfo.environment[
                "TERENTO_CATALOG_CONTRACT_PATH"
            ] == nil
            expect(
                allRowsPass
                    && (!requiresBundledContourFixture || contourRows.count == 170),
                "all 173 OpenTopoMap rows accept full, compact, and split generated dates with strict identity/version checks "
                    + "[rows=\(packages.count), rowChecks=\(allRowsPass), "
                    + "contours=\(contourRows.count), externalCatalog=\(!requiresBundledContourFixture)]"
            )
        } catch {
            expect(
                false,
                "all 173 OpenTopoMap rows accept full, compact, and split generated dates with strict identity/version checks "
                    + "[error=\(error)]"
            )
        }
    }

    private static func testEveryBundledFreizeitkarteRowMatchesProviderIdentity() {
        do {
            let data = try Data(contentsOf: identityContractCatalogURL)
            let catalog = try MapCatalogDocumentDecoder().decode(data)
            let packages = catalog.packages.filter { $0.providerId == "freizeitkarte" }
            let parser = GarminIMGMetadataParser()

            // The bundled catalog is exact; a live catalog lists only installable maps.
            let usesBundledCatalog = identityContractCatalogURL == packageRoot.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            )
            let allRowsPass = (usesBundledCatalog ? packages.count == 56 : !packages.isEmpty)
                && packages.allSatisfy { package in
                let metadata = parser.parse(
                    Array(
                        makeFreizeitkarteIMG(token: package.providerRegionId, version: package.version)
                            .prefix(GarminIMGMetadataParser.prefixLength)
                    ),
                    filename: "\(package.providerRegionId)_en_gmapsupp.img"
                )
                guard let metadata else { return false }
                let rowPasses = metadata.provider == "Freizeitkarte"
                    && metadata.version == package.version
                    && MapIdentityMatcher.matches(
                        actual: MapIdentity(
                            provider: metadata.provider,
                            region: metadata.region
                        ),
                        expected: package.identity,
                        providerRegionId: package.providerRegionId,
                        identifier: package.identifier
                    )
                if !rowPasses {
                    print(
                        "Freizeitkarte catalog validation failed for \(package.id) "
                            + "[\(package.providerRegionId)] actual="
                            + "\(metadata.provider ?? "nil")/\(metadata.region ?? "nil") "
                            + "version=\(String(describing: metadata.version))"
                    )
                }
                return rowPasses
            }

            expect(
                allRowsPass,
                "all 56 Freizeitkarte rows match their provider-region IMG identity"
            )
        } catch {
            expect(
                false,
                "all 56 Freizeitkarte rows match their provider-region IMG identity"
            )
        }
    }

    private static func testFreizeitkarteVersionMismatchRemainsRejected() {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        do {
            let catalog = try MapCatalogDocumentDecoder().decode(Data(contentsOf: identityContractCatalogURL))
            guard let package = catalog.packages.first(where: { $0.providerId == "freizeitkarte" }) else {
                expect(false, "Freizeitkarte validation fixture exists")
                return
            }
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let file = directory.appendingPathComponent("fixture.img")
            try Data(makeFreizeitkarteIMG(token: package.providerRegionId, version: package.version)).write(to: file)
            let validator = MapSourceValidator()
            _ = try validator.validate(fileURL: file, expectedPackage: package)
            let wrongVersion = MapVersion(year: package.version.year + 1, month: package.version.month)!
            try Data(makeFreizeitkarteIMG(token: package.providerRegionId, version: wrongVersion)).write(to: file)
            do {
                _ = try validator.validate(fileURL: file, expectedPackage: package)
                expect(false, "Freizeitkarte source with mismatched release must be rejected")
            } catch MapSourceValidationError.versionMismatch {
                expect(true, "Freizeitkarte matching release passes and a different release remains rejected")
            }
        } catch {
            expect(false, "Freizeitkarte source version validation: \(error)")
        }
    }

    private static func testConfiguredCatalogContractIsCompatibleWithClient() {
        do {
            let data = try Data(contentsOf: identityContractCatalogURL)
            let catalog = try MapCatalogDocumentDecoder().decode(data)
            expect(
                MapCatalogClientCompatibilityValidator().isCompatible(catalog),
                "the configured catalog is compatible with this client build"
            )
        } catch {
            expect(false, "the configured catalog is compatible with this client build")
        }
    }

    private static func testIncompatibleRemoteIdentityIsRejected() {
        let validator = MapCatalogClientCompatibilityValidator()
        let valid = makeContractCatalog(
            package: makeOpenTopoMapContractPackage(canonicalRegion: "LITHUANIA")
        )
        let incompatible = makeContractCatalog(
            package: makeOpenTopoMapContractPackage(canonicalRegion: "LIETUVA")
        )
        let empty = MapCatalog(
            catalogVersion: 1,
            updatedAt: Date(timeIntervalSince1970: 0),
            providers: valid.providers,
            regions: [],
            packages: []
        )

        expect(
            validator.isCompatible(valid)
                && !validator.isCompatible(incompatible)
                && !validator.isCompatible(empty),
            "catalog identity drift is rejected before remote metadata becomes active"
        )
    }

    private static func testBundledCatalogIncludesOpenTopoMap() {
        do {
            let root = packageRoot
            let data = try Data(contentsOf: root.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            ))
            let catalog = try MapCatalogDocumentDecoder().decode(data)
            let package = catalog.packages.first { $0.id == "opentopomap-ltu" }
            let openTopoMapPackages = catalog.packages.filter {
                $0.providerId == "opentopomap"
            }
            expect(catalog.providers.contains { $0.id == "opentopomap" }, "the bundled catalog exposes OpenTopoMap")
            expect(openTopoMapPackages.count == 173, "the bundled catalog exposes all 173 OpenTopoMap Garmin rows")
            expect(
                package?.sourceURL?.host == "garmin.opentopomap.org"
                    && package?.optionalArtifacts.contains {
                        $0.kind == .contours
                            && $0.sizeBytes == 20_283_392
                            && $0.downloadSizeBytes == 17_605_776
                    } == true,
                "the OpenTopoMap Lithuania entry keeps its official source and optional contours"
            )
        } catch {
            print("Catalog decode error: \(error)")
            expect(false, "the bundled OpenTopoMap catalogue decodes")
        }
    }

    private static func testBundledProvidersHaveReviewedInstallPaths() {
        do {
            let root = packageRoot
            let data = try Data(contentsOf: root.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            ))
            let catalog = try MapCatalogDocumentDecoder().decode(data)
            let providerIDs = Set(catalog.providers.map { MapIdentity.normalizeProvider($0.id) })
            let registry = MapProviderRegistry.bundled
            let sourcePolicies = ReviewedProviderURLPolicyRegistry.bundled
            let allProvidersRegistered = providerIDs.allSatisfy {
                registry.adapter(for: $0) != nil && sourcePolicies.policy(for: $0) != nil
            }
            let allPackageSourcesReviewed = catalog.packages.allSatisfy { package in
                guard let sourceURL = package.downloadURL,
                      let policy = sourcePolicies.policy(for: package.providerId) else {
                    return false
                }
                do {
                    try policy.validate(sourceURL)
                    return true
                } catch {
                    return false
                }
            }
            expect(
                allProvidersRegistered && allPackageSourcesReviewed,
                "every bundled provider and package uses a reviewed common install path"
            )
        } catch {
            expect(false, "every bundled provider and package uses a reviewed common install path")
        }
    }

    private static func testRemoteCatalogReceivesBundledProviderSupplement() {
        do {
            let root = packageRoot
            let data = try Data(contentsOf: root.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            ))
            let bundled = try MapCatalogDocumentDecoder().decode(data)
            let remote = MapCatalog(
                catalogVersion: bundled.catalogVersion,
                updatedAt: bundled.updatedAt,
                providers: bundled.providers.filter { $0.id == "freizeitkarte" },
                regions: bundled.regions.filter { $0.providerId == "freizeitkarte" },
                packages: bundled.packages.filter { $0.providerId == "freizeitkarte" }
            )
            let merged = remote.mergingSupplemental(bundled)
            expect(
                merged.providers.map(\.id).contains("opentopomap")
                    && merged.packages.contains { $0.id == "opentopomap-ltu" },
                "a live catalog without OTM keeps the bundled OTM provider visible"
            )
        } catch {
            expect(false, "a live catalog without OTM keeps the bundled OTM provider visible")
        }
    }

    private static func testRemoteRenamedOpenTopoMapPackageReceivesBundledContours() {
        do {
            let root = packageRoot
            let data = try Data(contentsOf: root.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            ))
            let bundled = try MapCatalogDocumentDecoder().decode(data)
            guard let bundledPackage = bundled.packages.first(where: {
                $0.id == "opentopomap-ltu"
            }), let bundledMain = bundledPackage.mainArtifact else {
                expect(false, "a renamed remote OTM package receives its bundled contours")
                return
            }

            let remoteMain = MapArtifact(
                id: "opentopomap-lithuania-main",
                kind: .main,
                required: true,
                providerId: "opentopomap",
                providerRegionId: "lithuania",
                canonicalRegionId: "LITHUANIA",
                version: bundledPackage.version,
                releaseMetadata: bundledPackage.releaseMetadata,
                sourceURL: bundledMain.sourceURL,
                sizeBytes: bundledMain.sizeBytes,
                downloadSizeBytes: bundledMain.downloadSizeBytes,
                validationState: .validated
            )
            let remotePackage = MapPackage(
                id: "opentopomap-lithuania",
                providerId: "opentopomap",
                regionId: "LITHUANIA",
                name: "OpenTopoMap Lithuania",
                version: bundledPackage.version,
                sizeBytes: bundledPackage.sizeBytes,
                sourceURL: bundledPackage.sourceURL,
                releaseDate: bundledPackage.releaseDate,
                identifier: "lithuania",
                downloadSizeBytes: bundledPackage.downloadSizeBytes,
                installSizeBytes: bundledPackage.installSizeBytes,
                providerRegionId: "lithuania",
                canonicalRegionId: "LITHUANIA",
                regionKind: .country,
                releaseMetadata: bundledPackage.releaseMetadata,
                artifacts: [remoteMain]
            )
            let remote = MapCatalog(
                catalogVersion: bundled.catalogVersion,
                updatedAt: bundled.updatedAt,
                providers: bundled.providers,
                regions: bundled.regions,
                packages: [remotePackage]
            )

            let merged = remote.mergingSupplemental(bundled)
            let allowlisted = MapContourRolloutPolicy(
                mode: .allowlist,
                allowlist: ["opentopomap-ltu"]
            ).applying(to: merged)
            let package = allowlisted.packages.first
            expect(
                package?.id == "opentopomap-lithuania"
                    && package?.optionalArtifacts.count == 1
                    && package?.optionalArtifacts.first?.id == "opentopomap-ltu-contours"
                    && package?.optionalArtifacts.first?.validationState == .validated,
                "a renamed remote OTM package receives its bundled contours"
            )
        } catch {
            expect(false, "a renamed remote OTM package receives its bundled contours")
        }
    }

    private static func testRemotePausedProviderDoesNotReceiveBundledPackages() {
        do {
            let root = packageRoot
            let data = try Data(contentsOf: root.appendingPathComponent(
                "Sources/TerentoPoC/Resources/Maps/catalog.json"
            ))
            let bundled = try MapCatalogDocumentDecoder().decode(data)
            let pausedOTM = MapProvider(
                id: "opentopomap",
                name: "OpenTopoMap",
                website: nil,
                attribution: nil,
                licenseURL: nil,
                lifecycleStatus: .paused,
                health: .healthy
            )
            let remote = MapCatalog(
                catalogVersion: bundled.catalogVersion,
                updatedAt: bundled.updatedAt,
                providers: bundled.providers.filter { $0.id == "freizeitkarte" } + [pausedOTM],
                regions: bundled.regions.filter { $0.providerId == "freizeitkarte" },
                packages: bundled.packages.filter { $0.providerId == "freizeitkarte" }
            )
            let merged = remote.mergingSupplemental(bundled)
            expect(
                merged.provider(for: "opentopomap")?.lifecycleStatus == .paused
                    && !merged.packages.contains { $0.providerId == "opentopomap" },
                "a remote paused provider cannot be re-enabled by bundled packages"
            )
        } catch {
            expect(false, "a remote paused provider cannot be re-enabled by bundled packages")
        }
    }

    private static func testProviderLifecycleMetadataDecodesFailClosed() {
        let json = """
        {
          "catalogVersion": 1,
          "updatedAt": "2026-08-31T12:00:00Z",
          "providers": [
            {
              "id": "opentopomap",
              "name": "OpenTopoMap",
              "status": "PAUSED",
              "health": "DOWN",
              "lastCheckedAt": "2026-08-31T11:55:00Z",
              "lastSuccessfulCatalogSync": "2026-08-31T11:50:00Z",
              "maps": []
            }
          ]
        }
        """
        do {
            let catalog = try MapCatalogDocumentDecoder().decode(Data(json.utf8))
            let provider = catalog.providers.first
            expect(
                provider?.lifecycleStatus == .paused
                    && provider?.health == .down
                    && provider?.lastCheckedAt != nil
                    && provider?.lastSuccessfulCatalogSync != nil
                    && provider?.allowsNewInstallCatalog == false,
                "provider lifecycle and health metadata decode into a fail-closed install state"
            )
        } catch {
            expect(false, "provider lifecycle and health metadata decode into a fail-closed install state")
        }
    }

    private static func write(_ value: String, at offset: Int, to bytes: inout [UInt8]) {
        for (index, byte) in value.utf8.enumerated() {
            bytes[offset + index] = byte
        }
    }

    private static func makeOpenTopoMapIMG(date: String) -> [UInt8] {
        makeOpenTopoMapIMG(
            description: "OpenTopoMap test",
            detail: date
        )
    }

    private static func makeOpenTopoMapIMG(
        description: String,
        detail: String
    ) -> [UInt8] {
        var bytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &bytes)
        write("GARMIN", at: 0x41, to: &bytes)
        write(description, at: 0x49, to: &bytes)
        write(detail, at: 0x65, to: &bytes)
        return bytes
    }

    private static func makeFreizeitkarteIMG(token: String, version: MapVersion) -> [UInt8] {
        var bytes = Array(repeating: UInt8(0), count: 8192)
        write("DSKIMG", at: 0x10, to: &bytes)
        write("GARMIN", at: 0x41, to: &bytes)
        let header = Array("Freizeitkarte_\(token)".utf8)
        let description = Array(header.prefix(20))
        bytes.replaceSubrange(
            0x49..<(0x49 + 20),
            with: description + Array(repeating: 0, count: 20 - description.count)
        )

        let continuation = Array(header.dropFirst(20))
        let detail = continuation.isEmpty
            ? Array("Release \(String(format: "%02d.%02d", version.year % 100, version.month))".utf8)
            : continuation + Array(" (Release \(String(format: "%02d.%02d", version.year % 100, version.month)))".utf8)
        bytes.replaceSubrange(
            0x65..<(0x65 + 31),
            with: Array(detail.prefix(31))
                + Array(repeating: 0, count: max(0, 31 - detail.count))
        )
        return bytes
    }

    private static func testDownloadFailureUsesConfirmedProviderDownState() async {
        do {
            let workspace = try MapAcquisitionWorkspace(
                rootURL: FileManager.default.temporaryDirectory
                    .appendingPathComponent("terento-stage1-health-\(UUID().uuidString)", isDirectory: true)
            )
            let acquirer = MapPackageAcquirer(
                downloadClient: FailingDownloadClient(),
                providerHealthChecker: FixedProviderHealthChecker(
                    result: MapProviderHealthProbeResult(
                        providerId: "freizeitkarte",
                        health: .down,
                        statusCode: 503,
                        checkedAt: Date(timeIntervalSince1970: 0)
                    )
                )
            )
            _ = try await acquirer.acquire(
                package: makePackage(),
                workspace: workspace
            )
            expect(false, "confirmed provider outage becomes a provider-down error")
        } catch let error as MapAcquisitionError {
            expect(
                error == .providerUnavailable(providerId: "freizeitkarte", statusCode: 503)
                    && error.localizedDescription == "Freizeitkarte’s download server is temporarily unavailable. Try again later.",
                "confirmed provider outage becomes a provider-down error"
            )
        } catch {
            expect(false, "confirmed provider outage becomes a provider-down error")
        }
    }

    private static func testFoundationDownloadTimeout() async {
        let downloader = FoundationMapPackageDownloadClient(sessionConfiguration: {
            let configuration = URLSessionConfiguration.ephemeral
            configuration.protocolClasses = [TimeoutDownloadProtocol.self]
            return configuration
        }, automaticRetryDelays: [])
        do {
            _ = try await MapPackageAcquirer(downloadClient: downloader).acquire(package: makePackage(),
                workspace: MapAcquisitionWorkspace(rootURL: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)))
            expect(false, "Foundation timeout must fail acquisition")
        } catch let error as MapAcquisitionError {
            expect(error == .providerConnectionFailed(providerId: "freizeitkarte", code: .timedOut),
                "real Foundation downloader preserves timeout through provider-aware acquisition: \(error)")
        } catch {
            expect(false, "unexpected Foundation error: \(error)")
        }
    }

    private static func testNetworkFailuresNameProvider() async {
        for code in [URLError.timedOut, .cannotConnectToHost, .cannotFindHost,
                     .networkConnectionLost, .notConnectedToInternet, .cancelled] {
            let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            do {
                let acquirer = MapPackageAcquirer(downloadClient: NetworkFailureDownloadClient(code: code))
                _ = try await acquirer.acquire(package: makePackage(),
                    workspace: MapAcquisitionWorkspace(rootURL: root))
                expect(false, "network failure must stop acquisition")
            } catch is CancellationError {
                expect(code == .cancelled, "cancellation remains cancellation, not a provider outage")
            } catch let error as MapAcquisitionError {
                expect(error == .providerConnectionFailed(providerId: "freizeitkarte", code: code),
                    "network error retains provider and structured cause")
                expect(error.userMessage.contains("Freizeitkarte") && error.localizedDescription == error.userMessage,
                    "Install and Update surface the same named-provider message")
                expect(!error.userMessage.contains("temporarily unavailable"),
                    "a connection failure does not claim a confirmed provider outage")
            } catch {
                expect(false, "unexpected network failure: \(error)")
            }
            expect(!FileManager.default.fileExists(atPath: root.path), "failed download workspace is removed")
        }
    }

    private static func testProviderFailureMessages() {
        for (id, name) in [("freizeitkarte", "Freizeitkarte"), ("opentopomap", "OpenTopoMap"),
                           ("maprando", "MapRando"), ("bbbike", "BBBike")] {
            let timeout = MapAcquisitionError.providerConnectionFailed(providerId: id, code: .timedOut)
            expect(timeout.userMessage.contains(name) && timeout.userMessage.contains("did not respond in time"),
                "timeout names \(name) and explains the wait")
            let offline = MapAcquisitionError.providerConnectionFailed(providerId: id, code: .notConnectedToInternet)
            expect(offline.userMessage.contains("Your Mac is offline") && offline.userMessage.contains(name),
                "offline failure explains the local connection for \(name)")
            for (status, detail) in [(503, "temporarily unavailable"), (404, "map is unavailable"),
                                     (410, "map is unavailable"), (429, "limiting downloads"),
                                     (403, "refused"), (401, "refused"), (400, "could not provide")] {
                let error = MapAcquisitionError.providerUnavailable(providerId: id, statusCode: status)
                expect(error.userMessage.contains(name) && error.userMessage.contains(detail),
                    "HTTP \(status) explains the provider response for \(name)")
            }
        }
        let unknown = MapAcquisitionError.providerUnavailable(providerId: "/private/unknown", statusCode: 503)
        expect(!unknown.userMessage.contains("/private/"), "unknown provider IDs are not exposed as UI labels")
    }

    private static func makeOpenTopoMapContractPackage(
        canonicalRegion: String
    ) -> MapPackage {
        MapPackage(
            id: "opentopomap-lithuania",
            providerId: "opentopomap",
            regionId: canonicalRegion,
            name: "OpenTopoMap Lithuania",
            version: version(2026, 8),
            sizeBytes: 123_456,
            sourceURL: URL(
                string: "https://garmin.opentopomap.org/europe/lithuania/otm-lithuania.zip"
            ),
            releaseDate: "2026-08-31",
            identifier: "lithuania",
            downloadSizeBytes: 123_456,
            installSizeBytes: 234_567,
            providerRegionId: "lithuania",
            canonicalRegionId: canonicalRegion
        )
    }

    private static func makePackageWithContour(id: String) -> MapPackage {
        let region = id.replacingOccurrences(of: "opentopomap-", with: "").uppercased()
        let main = MapArtifact(
            id: "\(id)-main",
            kind: .main,
            required: true,
            providerId: "opentopomap",
            providerRegionId: region,
            canonicalRegionId: region,
            version: version(2026, 8),
            sourceURL: URL(string: "https://garmin.opentopomap.org/\(region).zip"),
            sizeBytes: 100,
            downloadSizeBytes: 50,
            validationState: .validated
        )
        let contours = MapArtifact(
            id: "\(id)-contours",
            kind: .contours,
            required: false,
            providerId: "opentopomap",
            providerRegionId: region,
            canonicalRegionId: region,
            version: version(2026, 8),
            sourceURL: URL(string: "https://garmin.opentopomap.org/\(region)-contours.zip"),
            sizeBytes: 80,
            downloadSizeBytes: 40,
            validationState: .notValidated
        )
        return MapPackage(
            id: id,
            providerId: "opentopomap",
            regionId: region,
            name: "OpenTopoMap \(region)",
            version: version(2026, 8),
            sizeBytes: 50,
            sourceURL: main.sourceURL,
            releaseDate: "2026-08-31",
            identifier: region,
            downloadSizeBytes: 50,
            installSizeBytes: 100,
            providerRegionId: region,
            canonicalRegionId: region,
            artifacts: [main, contours]
        )
    }

    private static func makeContractCatalog(package: MapPackage) -> MapCatalog {
        MapCatalog(
            catalogVersion: 1,
            updatedAt: Date(timeIntervalSince1970: 0),
            providers: [
                MapProvider(
                    id: package.providerId,
                    name: "OpenTopoMap",
                    website: URL(string: "https://opentopomap.org/"),
                    attribution: "OpenTopoMap",
                    licenseURL: URL(string: "https://opentopomap.org/about"),
                    health: .healthy
                )
            ],
            regions: [],
            packages: [package]
        )
    }

    private static func makePackage() -> MapPackage {
        MapPackage(
            id: "freizeitkarte-ltu",
            providerId: "freizeitkarte",
            regionId: "LTU",
            name: "Lithuania",
            version: version(2026, 8),
            sizeBytes: 300,
            sourceURL: URL(string: "https://download.freizeitkarte-osm.de/map.zip"),
            releaseDate: nil,
            identifier: "LTU"
        )
    }

    private static func version(_ year: Int, _ month: Int) -> MapVersion {
        MapVersion(year: year, month: month)!
    }

    private static func expect(_ condition: Bool, _ message: String) {
        if condition {
            print("PASS: \(message)")
        } else {
            print("FAIL: \(message)")
            exit(1)
        }
    }
}

private struct FailingDownloadClient: MapPackageDownloadClient, Sendable {
    func download(from url: URL) async throws -> MapPackageDownloadResponse {
        throw MapAcquisitionError.downloadFailed("simulated unavailable source")
    }
}

private struct FixedProviderHealthChecker: MapProviderHealthChecking, Sendable {
    let result: MapProviderHealthProbeResult

    func check(package: MapPackage) async -> MapProviderHealthProbeResult {
        result
    }
}

private struct NetworkFailureDownloadClient: MapPackageDownloadClient, Sendable {
    let code: URLError.Code
    func download(from url: URL) async throws -> MapPackageDownloadResponse {
        throw URLError(code)
    }
}

private final class TimeoutDownloadProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        precondition(request.timeoutInterval == 30, "unresponsive downloads must have a 30-second inactivity bound")
        client?.urlProtocol(self, didFailWithError: URLError(.timedOut))
    }
    override func stopLoading() {}
}
