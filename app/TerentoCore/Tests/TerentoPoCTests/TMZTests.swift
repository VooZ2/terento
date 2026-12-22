import Foundation

protocol DeviceFileReader: Sendable {
    func readFileInventory() throws -> [DeviceFile]
    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8]
    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]]
}

/// Serves `<url file name>` from the fixture directory, or the named override.
private struct FixtureDownload: MapPackageDownloadClient {
    let directory: URL
    var override: String?
    func download(from url: URL) async throws -> MapPackageDownloadResponse {
        let copy = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.copyItem(at: directory.appendingPathComponent(override ?? url.lastPathComponent), to: copy)
        return MapPackageDownloadResponse(statusCode: 200, temporaryFileURL: copy)
    }
}

private struct PathPrefixReader: DeviceFileReader {
    let prefixes: [String: [UInt8]]
    func readFileInventory() throws -> [DeviceFile] { [] }
    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8] {
        guard let prefix = prefixes[file.path] else { throw CocoaError(.fileReadUnknown) }
        return Array(prefix.prefix(maxLength))
    }
    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]] {
        Dictionary(uniqueKeysWithValues: files.compactMap { file in
            prefixes[file.path].map { (file.stableIdentity, Array($0.prefix(maxLength))) }
        })
    }
}

typealias Edit = (inout [String: Any], inout [String: Any]) -> Void

/// T-MZ client rules. The IMG and ZIP fixtures are synthetic copies of the
/// measured layouts of the author's files; they are not hardware evidence.
@main struct TMZTests {
    static let root = "https://tmz.skr.jp/data/gmap/"
    static let fixtures = URL(fileURLWithPath: ProcessInfo.processInfo.environment["TERENTO_TMZ_FIXTURES"]!)
    static let identity = DeviceIdentity(manufacturer: "Garmin", model: "fenix 8 - 51mm", family: "fēnix", variant: "51mm",
        usbVendorId: 0x091e, usbProductId: 0x7777, firmware: "2244", storageCapacity: 32 << 30, freeSpace: 16 << 30,
        localHardwareIdentifier: "TMZ-LOCAL-FIXTURE", localIdentityResolution: .garminUnitID)
    static let folder = DeviceFile(itemID: 9, parentID: 0, storageID: 1, path: "/GARMIN", filename: "GARMIN", sizeBytes: 0, isFolder: true)
    static let version = MapVersion(year: 2026, month: 12, day: 20)!

    static func check(_ condition: Bool, _ label: String) {
        guard condition else { fatalError("FAIL: \(label)") }
        print("PASS: \(label)")
    }

    static func prefix(_ image: String) throws -> [UInt8] {
        Array(try Data(contentsOf: fixtures.appendingPathComponent(image)).prefix(4096))
    }

    /// One catalog-v8 package as the API publishes it, its proof bound to a fixture archive.
    static func document(contours: Bool = false, archive: String? = nil, edit: Edit = { _, _ in }) throws -> [String: Any] {
        let file = contours ? "gmapsupp_261218cntr.zip" : "gmapsupp_261218.zip"
        let all = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtures.appendingPathComponent("meta.json")))
        let sizes = (all as! [String: Any])[archive ?? file] as! [String: Any]
        let key = contours ? "japan-contours" : "japan", region = contours ? "TMZ-JAPAN-CNTR" : "TMZ-JAPAN"
        let mapType = contours ? "tmz-contours" : "tmz"
        var proof: [String: Any] = [
            "sourceURL": root + file, "etag": "\"2f615800-646a1b2c3d4e5\"", "lastModified": "Sun, 20 Dec 2026 03:10:00 GMT",
            "downloadSizeBytes": sizes["downloadSizeBytes"]!, "installSizeBytes": sizes["installSizeBytes"]!,
            "payloadPath": "gmapsupp.img", "crc32": sizes["crc32"]!, "sourceIdentity": "tmz:" + mapType, "mapType": mapType,
            "familyId": 42, "imgTitle": contours ? "\"Japan OSM\"" : "OSM Japan", "imgCreatedAt": "2026-12-20",
            "generatedAt": "2026-12-20T00:00:00+00:00", "headerIdentityValidated": true,
            "revision": String(repeating: "ab", count: 32)
        ]
        var map: [String: Any] = [
            "id": "tmz-" + key, "region": region, "name": contours ? "Japan with contours" : "Japan", "country": "JP",
            "version": ["year": 2026, "month": 12, "day": 20],
            "sizeBytes": sizes["downloadSizeBytes"]!, "downloadSizeBytes": sizes["downloadSizeBytes"]!,
            "installSizeBytes": sizes["installSizeBytes"]!, "sourceURL": root + file, "identifier": key, "providerRegionId": key,
            "canonicalRegionId": region, "countryCodes": ["JP"], "regionKind": "country", "tags": [mapType],
            "capabilities": ["main"], "release": "2026-12-20", "mapType": mapType, "geographicRegionId": "JP",
            "conflictGroup": "tmz-japan"
        ]
        edit(&map, &proof)
        map["artifacts"] = [[
            "id": "tmz-\(key)-main", "kind": "main", "required": true, "sourceURL": proof["sourceURL"] ?? root + file,
            "sizeBytes": proof["installSizeBytes"] ?? 0, "downloadSizeBytes": proof["downloadSizeBytes"] ?? 0,
            "checksum": NSNull(), "contentType": "application/zip", "validationState": "validated",
            "installPayloadPath": proof["payloadPath"] ?? "gmapsupp.img", "sourceProof": proof
        ] as [String: Any]]
        return map
    }

    static func catalog(_ maps: [[String: Any]], status: String = "ACTIVE", unpaused: Set<String> = []) throws -> MapCatalog {
        let json: [String: Any] = ["catalogVersion": 1, "updatedAt": "2026-12-21T00:00:00Z", "providers": [[
            "id": "tmz", "name": "T-MZ", "status": status, "website": "https://tmz.skr.jp/data/gmap.html", "maps": maps
        ]]]
        return try MapCatalogDocumentDecoder(unpausedProviderIDs: unpaused).decode(JSONSerialization.data(withJSONObject: json))
    }

    static func package(contours: Bool = false, archive: String? = nil, edit: Edit = { _, _ in }) throws -> MapPackage {
        try catalog([document(contours: contours, archive: archive, edit: edit)]).packages[0]
    }

    static func compatible(_ package: MapPackage) -> Bool {
        MapCatalogClientCompatibilityValidator().isPackageCompatible(package)
    }

    static func acquire(_ package: MapPackage, serving archive: String? = nil) async throws -> ValidatedMapArtifact {
        let acquisition = MapPackageAcquirer(downloadClient: FixtureDownload(directory: fixtures, override: archive),
            workspaceFactory: {
                try MapAcquisitionWorkspace(rootURL: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString))
            })
        return try await acquisition.acquire(package: package)
    }

    static func main() async throws {
        try headers()
        try catalogContract()
        try archiveSafety()
        try await acquisition()
        try await conflicts()
    }

    static func headers() throws {
        let main = GarminIMGMetadataParser().parse(try prefix("main.img"))
        check(main?.provider == "T-MZ" && main?.region == "TMZ-JAPAN" && main?.name == "Japan" && main?.version == version
            && main?.familyId == 42, "a Japan header names provider, package, build day and family ID")
        let contours = GarminIMGMetadataParser().parse(try prefix("contours.img"))
        check(contours?.region == "TMZ-JAPAN-CNTR" && contours?.name == "Japan with contours",
              "a contours header names the contours package")
        func fixture(_ archive: String) throws -> [UInt8] {
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            defer { try? FileManager.default.removeItem(at: directory) }
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let unzip = Process()
            unzip.executableURL = URL(fileURLWithPath: "/usr/bin/unzip")
            unzip.arguments = ["-qq", "-j", fixtures.appendingPathComponent(archive).path, "gmapsupp.img", "-d", directory.path]
            try unzip.run(); unzip.waitUntilExit()
            return Array(try Data(contentsOf: directory.appendingPathComponent("gmapsupp.img")).prefix(4096))
        }
        for (archive, label) in [("bad-family.zip", "another family ID"), ("bad-title.zip", "another title"),
                                 ("bad-continuation.zip", "text after the title field")] {
            check(TMZIMGMetadata.metadata(try fixture(archive)) == nil, "a header with \(label) is not a T-MZ map")
        }
    }

    static func catalogContract() throws {
        let japan = try package(), contours = try package(contours: true)
        check(japan.mainArtifact?.tmzSourceProof?.familyId == 42 && japan.mainArtifact?.openFietsMapSourceProof == nil
            && japan.mainArtifact?.sourceProof == nil && japan.mainArtifact?.osmapaSourceProof == nil
            && japan.mainArtifact?.luckyMapsSourceProof == nil, "catalog-v8 proofs decode only as T-MZ proofs")
        check(compatible(japan) && TMZProviderAdapter().expectedIMGIdentity(for: japan) == japan.identity,
              "the Japan package is compatible")
        check(compatible(contours), "the Japan with contours package is compatible")
        check(MapProviderDisplay.downloadName("tmz") == "T-MZ", "the provider is named T-MZ")
        check(MapDisplayNameNormalizer.displayNames(for: [japan, contours]) == [japan.id: "Japan", contours.id: "Japan with contours"],
              "the two styles are listed as Japan and Japan with contours")
        let generator = TerentoManagedFilenameGenerator()
        let names = try [japan, contours].map { try generator.filename(providerId: $0.providerId, regionId: $0.regionId, artifactKind: .main) }
        check(names == ["terento_tmz_tmz_japan.img", "terento_tmz_tmz_japan_cntr.img"]
            && generator.artifactKind(for: names[1]) == .main, "both styles are written under Terento names as main maps")
        let paused = try catalog([try document()], status: "PAUSED")
        check(paused.packages.allSatisfy { MapPackageAcquisitionPolicyResolver().availability(for: $0) != .available },
              "a paused provider cannot be acquired")
        let serverPaused = try catalog([try document().merging(["downloadBlockReason": "PROVIDER_PAUSED"]) { $1 }],
                                       status: "PAUSED", unpaused: MapCatalogDebugUnpause.parse("tmz"))
        check(serverPaused.packages.allSatisfy { MapPackageAcquisitionPolicyResolver().availability(for: $0) == .available },
              "the Debug unpause option lifts PROVIDER_PAUSED for T-MZ")

        func url(_ value: String) -> Edit { { map, proof in map["sourceURL"] = value; proof["sourceURL"] = value } }
        func day(_ value: Int) -> Edit { { map, proof in
            map["version"] = ["year": 2026, "month": value > 31 ? 1 : 12, "day": value > 31 ? value - 31 : value]
            if value > 31 { map["version"] = ["year": 2027, "month": 1, "day": value - 31] }
            proof["imgCreatedAt"] = value > 31 ? String(format: "2027-01-%02d", value - 31) : String(format: "2026-12-%02d", value)
        } }
        let tampering: [(String, Edit)] = [
            ("another host", url("https://tmz.skr.jp.evil.test/data/gmap/gmapsupp_261218.zip")),
            ("a query string", url(root + "gmapsupp_261218.zip?x=1")),
            ("another folder", url("https://tmz.skr.jp/data/gmapsupp_261218.zip")),
            ("a file name outside the pattern", url(root + "gmapsupp_261218b.zip")),
            ("a file date that is not a day", url(root + "gmapsupp_261340.zip")),
            ("the contours file for the Japan package", url(root + "gmapsupp_261218cntr.zip")),
            ("the earlier contours region name", { map, _ in map["region"] = "TMZ-JAPAN-CONTOURS"; map["canonicalRegionId"] = "TMZ-JAPAN-CONTOURS" }),
            ("a release that is not the IMG creation day", { _, proof in proof["imgCreatedAt"] = "2026-12-19" }),
            ("a build day before the file date", day(17)),
            ("a build day more than 14 days after the file date", day(33)),
            ("the contours title", { _, proof in proof["imgTitle"] = "\"Japan OSM\"" }),
            ("another family ID", { _, proof in proof["familyId"] = 43 }),
            ("another payload path", { _, proof in proof["payloadPath"] = "gmapsupp_search.img" }),
            ("another map type", { map, _ in map["mapType"] = "tmz-contours" }),
            ("a weak ETag", { _, proof in proof["etag"] = "W/\"x\"" }),
            ("a size that differs from the catalog", { _, proof in proof["installSizeBytes"] = 1 }),
            ("an IMG over 4 GiB", { map, proof in map["installSizeBytes"] = 4_294_967_296; proof["installSizeBytes"] = 4_294_967_296 }),
            ("a non-hex CRC-32", { _, proof in proof["crc32"] = "zzzzzzzz" }),
            ("an id that is not the style", { map, _ in map["id"] = "tmz-japan-2" }),
            ("another country", { map, _ in map["countryCodes"] = ["JP", "RU"] }),
            ("an unknown style", { map, _ in map["providerRegionId"] = "japan-topo"; map["identifier"] = "japan-topo" }),
            ("an OSMapaPL-shaped proof", { _, proof in proof = ["payloadPath": "gmapsupp.img", "crc32": "00000000"] })
        ]
        for (label, edit) in tampering {
            check(!compatible(try package(edit: edit)), "catalog rejects \(label)")
        }
        check(try compatible(package(edit: day(18))) && compatible(package(edit: day(32))),
              "a build day from the file date to 14 days after it is compatible")

        var unavailableMap = try document()
        var artifact = (unavailableMap["artifacts"] as! [[String: Any]])[0]
        artifact["validationState"] = "unavailable"
        artifact.removeValue(forKey: "sourceProof")
        unavailableMap["artifacts"] = [artifact]
        let unavailable = try catalog([unavailableMap]).packages[0]
        check(compatible(unavailable) && !unavailable.hasUsableMainArtifact,
              "an unavailable package without proof stays visible and is never installable")
        // The server lists a file that failed its check with the previous
        // download size (or 0) and no install size.
        unavailableMap["installSizeBytes"] = NSNull()
        unavailableMap["downloadSizeBytes"] = 0
        unavailableMap["sizeBytes"] = 0
        artifact["installSizeBytes"] = NSNull()
        artifact["downloadSizeBytes"] = 0
        artifact["sizeBytes"] = 0
        unavailableMap["artifacts"] = [artifact]
        let unmeasured = try catalog([unavailableMap]).packages[0]
        check(compatible(unmeasured) && !unmeasured.hasUsableMainArtifact,
              "an unavailable package without sizes stays visible and is never installable")

        let policy = ReviewedProviderURLPolicyRegistry.bundled.policy(for: "tmz")!
        for file in ["gmapsupp_261218.zip", "gmapsupp_261218cntr.zip"] {
            check((try? policy.validate(URL(string: root + file)!)) != nil, "the published file \(file) is a reviewed source")
        }
        for value in ["http://tmz.skr.jp/data/gmap/gmapsupp_261218.zip", "https://tmz.skr.jp:8443/data/gmap/gmapsupp_261218.zip",
                      root + "gmapsupp_261218.exe", root + "gmapsupp%5F261218.zip", root + "../gmap/gmapsupp_261218.zip",
                      root + "gmapsupp_search.img", "https://tmz.skr.jp/data/gmap.html"] {
            check((try? policy.validate(URL(string: value)!)) == nil, "unreviewed URL \(value) is refused")
        }
    }

    static func archiveSafety() throws {
        func safe(_ archive: String, proofFrom: String? = nil) throws -> Bool {
            let proof = try package(archive: proofFrom ?? archive).mainArtifact!.tmzSourceProof!
            return (try? OpenFietsMapArchiveSafety.validate(archiveURL: fixtures.appendingPathComponent(archive), proof: proof)) != nil
        }
        check(try safe("gmapsupp_261218.zip"), "the archive with the search index and licence text is accepted")
        for (archive, label) in [("bad-fourth-entry.zip", "a fourth entry"), ("bad-side-file.zip", "an unreviewed second IMG"),
                                 ("bad-stored.zip", "a stored payload"), ("bad-path.zip", "the map in a folder")] {
            check(!(try safe(archive)), "an archive with \(label) is refused before extraction")
        }
        check(!(try safe("gmapsupp_261218.zip", proofFrom: "bad-family.zip")), "an archive whose CRC-32 is not the proof is refused")
    }

    static func acquisition() async throws {
        let japan = try package()
        let main = try await acquire(japan)
        defer { try? FileManager.default.removeItem(at: main.workspaceRootURL!) }
        try Stage42ArtifactValidator().validate(artifact: main, package: japan)
        let written = try Data(contentsOf: main.localIMGURL)
        check(try main.packageFormat == .zip && main.targetFilename == "terento_tmz_tmz_japan.img" && main.version == version
            && main.localIMGURL.lastPathComponent == "gmapsupp.img"
            && written == Data(contentsOf: fixtures.appendingPathComponent("main.img")),
              "ZIP → archive check → gmapsupp.img only → final write validator, under a Terento name")
        let contours = try package(contours: true)
        let second = try await acquire(contours)
        defer { try? FileManager.default.removeItem(at: second.workspaceRootURL!) }
        try Stage42ArtifactValidator().validate(artifact: second, package: contours)
        check(second.targetFilename == "terento_tmz_tmz_japan_cntr.img", "the contours style has its own Terento file name")
        for archive in ["bad-fourth-entry.zip", "bad-side-file.zip", "bad-path.zip", "bad-family.zip", "bad-title.zip",
                        "bad-continuation.zip", "bad-date.zip"] {
            do {
                let wrong = try await acquire(try package(archive: archive), serving: archive)
                try? FileManager.default.removeItem(at: wrong.workspaceRootURL!)
                fatalError("FAIL: \(archive) was acquired")
            } catch { print("PASS: \(archive) is not acquired") }
        }
        do {
            let wrong = try await acquire(japan, serving: "gmapsupp_261218cntr.zip")
            try? FileManager.default.removeItem(at: wrong.workspaceRootURL!)
            fatalError("FAIL: the contours file was acquired as Japan")
        } catch { print("PASS: a served file that differs from the proof is not acquired") }
        var changed = written
        changed[changed.count - 1] ^= 1
        try changed.write(to: main.localIMGURL)
        do { try Stage42ArtifactValidator().validate(artifact: main, package: japan); fatalError("FAIL: tampered map accepted") }
        catch { print("PASS: a changed map is rejected at the final boundary") }
    }

    static func authorization() -> InstallationAuthorizationState {
        let record = InstallationAuthorizationRecord(
            id: identity.catalogDeviceID ?? "test-device", manufacturer: identity.manufacturer, model: identity.model,
            baseModel: identity.canonicalModel ?? identity.model, canonicalModel: identity.canonicalModel ?? identity.model,
            variant: identity.variant ?? "", caseSizeMm: identity.caseSizeMm, displayType: identity.displayType,
            screenTechnology: identity.screenTechnology, solar: identity.solar, inReach: identity.inReach,
            active: true, scope: "IN_SCOPE", installationAuthorization: "APPROVED")
        return .approved(record: record, policyVersion: 1)
    }

    /// The two styles share Garmin map ID 42, so only one may be on a device.
    static func conflicts() async throws {
        let profile = DeviceInstallProfileRegistry.local.profile(for: identity, deviceFiles: [folder])!
        let japan = try package(), contours = try package(contours: true)
        let mainPrefix = try prefix("main.img"), contoursPrefix = try prefix("contours.img")
        let prefixes: [String: [UInt8]] = [
            "/GARMIN/terento_tmz_tmz_japan.img": mainPrefix, "/GARMIN/terento_tmz_tmz_japan_cntr.img": contoursPrefix,
            "/GARMIN/gmapsupp.img": contoursPrefix, "/GARMIN/broken.img": Array(repeating: 0xFF, count: 4096),
            "/GARMIN/D1234567A.img": Array(repeating: 0xFF, count: 4096)
        ]
        func files(_ paths: [String]) -> [DeviceFile] {
            paths.enumerated().map { index, path in
                DeviceFile(itemID: UInt32(100 + index), parentID: 9, storageID: 1, path: path,
                    filename: String(path.split(separator: "/").last!), sizeBytes: 65536, isFolder: false)
            }
        }
        func scan(_ paths: [String], managed: [String] = []) -> MapScanResult {
            let records = files(paths).filter { managed.contains($0.path) }.map { file in
                MapOwnershipRecord(devicePath: file.path, filename: file.filename, providerId: "tmz",
                    regionId: GarminIMGMetadataParser().parse(prefixes[file.path]!)!.region!, version: version, sizeBytes: file.sizeBytes)
            }
            return GarminMapScanner().scan(files: files(paths), reader: PathPrefixReader(prefixes: prefixes),
                ownershipRecords: records, recognizedProviderIDs: ["tmz"])
        }
        func found(_ package: MapPackage, _ result: MapScanResult) -> TMZProviderAdapter.InstalledConflict? {
            TMZProviderAdapter.installedConflict(for: package, installedMaps: result.installedMaps + result.otherMaps,
                                                 inspectedFiles: result.files)
        }
        func preflight(_ package: MapPackage, _ result: MapScanResult) -> InstallationPreflightResult {
            let comparison = MapComparison(providerName: "T-MZ", regionName: package.name, catalogMap: package,
                installedMap: nil, status: .notInstalled)
            return InstallationPreflightEngine().evaluate(identity: identity, selectedMap: package, comparison: comparison,
                installedMaps: result.installedMaps, inspectedFiles: result.files, availableStorage: 16 << 30, profile: profile)
        }
        func blocked(_ package: MapPackage, _ result: MapScanResult, _ expected: TMZProviderAdapter.InstalledConflict, _ label: String) {
            let checked = preflight(package, result)
            check(found(package, result) == expected && checked.status == .blockedMapTypeConflict
                && checked.reason == TMZProviderAdapter.installedConflictMessage(for: package, conflict: expected),
                  "\(label): blocked before any transfer")
        }
        func allowed(_ package: MapPackage, _ result: MapScanResult, _ label: String) {
            check(found(package, result) == nil && preflight(package, result).status != .blockedMapTypeConflict, label)
        }

        allowed(japan, scan([]), "an empty device allows the install")
        let ownJapan = scan(["/GARMIN/terento_tmz_tmz_japan.img"], managed: ["/GARMIN/terento_tmz_tmz_japan.img"])
        check(ownJapan.installedMaps.first?.managementState == .managedByTerento && ownJapan.installedMaps.first?.provider == "T-MZ"
            && ownJapan.installedMaps.first?.region == "TMZ-JAPAN", "Terento's own Japan file is recognized from its header and record")
        allowed(japan, ownJapan, "the same managed style is the update path, not a conflict")
        func comparison(_ package: MapPackage, _ result: MapScanResult) throws -> MapComparison {
            let all = try catalog([document(), document(contours: true)])
            return MapComparisonEngine().compare(installedMaps: result.installedMaps, provider: all.provider(for: package.providerId)!,
                region: all.region(for: package.regionId, providerId: package.providerId)!, catalogMap: package)
        }
        func compared(_ package: MapPackage, _ result: MapScanResult) throws -> MapStatus { try comparison(package, result).status }
        let newerJapan = try package(edit: { map, proof in
            map["version"] = ["year": 2026, "month": 12, "day": 27]
            proof["imgCreatedAt"] = "2026-12-27"
            proof["generatedAt"] = "2026-12-27T00:00:00+00:00"
        })
        check(try compared(japan, ownJapan) == .upToDate, "installed Japan is matched to its catalog package")
        check(try compared(newerJapan, ownJapan) == .updateAvailable, "a newer catalog Japan is an update for installed Japan")
        check(try compared(contours, ownJapan) == .notInstalled, "installed Japan is not matched to the other style")
        let update = InstallationPreflightEngine().evaluate(identity: identity, selectedMap: newerJapan,
            comparison: try comparison(newerJapan, ownJapan), installedMaps: ownJapan.installedMaps, inspectedFiles: ownJapan.files,
            availableStorage: 16 << 30, profile: profile)
        check(update.status == .readyWithExistingMapConflict, "a Japan update passes the pre-install checks as a replacement")
        blocked(contours, ownJapan, .otherVariantManaged(TMZProviderAdapter.variants[0]), "Japan installed, contours selected")
        check(TMZProviderAdapter.installedConflictMessage(for: contours, conflict: .otherVariantManaged(TMZProviderAdapter.variants[0]))
            == "To install “Japan with contours”, first remove “Japan” in Manage maps. These maps cannot be installed together.",
              "the conflict names both maps and the Manage maps step")
        let ownContours = scan(["/GARMIN/terento_tmz_tmz_japan_cntr.img"], managed: ["/GARMIN/terento_tmz_tmz_japan_cntr.img"])
        check(ownContours.installedMaps.first?.managementState == .managedByTerento
            && ownContours.installedMaps.first?.region == "TMZ-JAPAN-CNTR", "Terento's own contours file is recognized as managed")
        blocked(japan, ownContours, .otherVariantManaged(TMZProviderAdapter.variants[1]), "contours installed, Japan selected")
        allowed(contours, ownContours, "the managed contours style can be updated")
        let manual = scan(["/GARMIN/gmapsupp.img"])
        check(manual.installedMaps.allSatisfy { $0.managementState != .managedByTerento }
            && (manual.installedMaps + manual.otherMaps).contains { $0.provider == "T-MZ" },
              "a hand-copied T-MZ gmapsupp.img is recognized but not claimed")
        blocked(japan, manual, .sameMapID, "a hand-copied T-MZ map blocks Japan")
        blocked(contours, manual, .sameMapID, "a hand-copied T-MZ map blocks its own style too")
        blocked(japan, scan(["/GARMIN/terento_tmz_tmz_japan.img"]), .sameMapID, "a Terento-looking name without a record")
        blocked(japan, scan(["/GARMIN/broken.img"]), .unreadable, "a map file that cannot be read")
        let other = try JSONDecoder().decode(MapPackage.self, from: Data(String(decoding: JSONEncoder().encode(japan), as: UTF8.self)
            .replacingOccurrences(of: "\"tmz\"", with: "\"bbbike\"").utf8))
        check(TMZProviderAdapter.installedConflict(for: other, installedMaps: [],
                                                   inspectedFiles: scan(["/GARMIN/broken.img"]).files) == nil,
              "other providers keep their existing conflict rules")

        check(TMZProviderAdapter.selectionConflictReason([japan, contours]) == TMZProviderAdapter.selectionConflictText
            && TMZProviderAdapter.selectionConflictReason([japan]) == nil, "one batch holds only one T-MZ style")
        let items = [japan, contours].map { package in
            MapSelectionItem(id: package.id, package: package,
                comparison: MapComparison(providerName: "T-MZ", regionName: package.name, catalogMap: package, installedMap: nil, status: .notInstalled),
                displayName: package.name, installSizeBytes: package.installSizeBytes, lifecycleAction: .install,
                canonicalRegionIdentity: CanonicalMapRegionIdentity(countryCode: "JP"), acquisitionAvailability: .available,
                preflightStatus: .readyNewInstall, isRecommended: false)
        }
        let plan = MapSelectionPlanner().plan(items: items, selectedIDs: Set(items.map(\.id)), currentFreeSpace: 16 << 30)
        check(!plan.canContinue && plan.status == .blocked && plan.reason == TMZProviderAdapter.selectionConflictText,
              "the selection planner blocks both styles before download")
        check(!MapSelectionPresentationModel.isSelectionEnabled(items[1], selectedIDs: [items[0].id], items: items)
            && MapSelectionPresentationModel.isSelectionEnabled(items[0], selectedIDs: [items[0].id], items: items)
            && MapSelectionPresentationModel.isSelectionEnabled(items[1], selectedIDs: [], items: items),
              "the other style of a selected T-MZ map cannot be selected")
        check(MapSelectionPresentationModel.selectionConflictReason(items[1], selectedIDs: [items[0].id], items: items) == TMZProviderAdapter.selectionConflictText
            && MapSelectionPresentationModel.selectionConflictReason(items[0], selectedIDs: [items[0].id], items: items) == nil
            && MapSelectionPresentationModel.selectionConflictReason(items[1], selectedIDs: [], items: items) == nil,
              "the blocked style's row says why, with the planner's text")

        check(TMZProviderAdapter.conflicts(japan, filename: "terento_tmz_tmz_japan_cntr.img")
            && TMZProviderAdapter.conflicts(contours, filename: "terento_tmz_tmz_japan.img")
            && !TMZProviderAdapter.conflicts(japan, filename: "terento_tmz_tmz_japan.img")
            && !TMZProviderAdapter.conflicts(japan, filename: "terento_tmz_tmz_japan_2026-12-20.img")
            && TMZProviderAdapter.conflicts(japan, filename: "terento_tmz_tmz_japan_cntr_2026-12-20.img")
            && TMZProviderAdapter.conflicts(japan, filename: "terento_tmz_unknown.img")
            && !TMZProviderAdapter.conflicts(japan, filename: "gmapsupp.img"),
              "the final target policy blocks the other style and unknown names in Terento's T-MZ namespace")

        // Final write boundary: content evidence from the same inventory.
        let artifact = try await acquire(japan)
        defer { try? FileManager.default.removeItem(at: artifact.workspaceRootURL!) }
        func passes(_ paths: [String], evidence: Bool = true, managed: [String] = []) -> Bool {
            let result = scan(paths, managed: managed)
            return (try? Stage42TargetPolicy().validate(package: japan, artifact: artifact, profile: profile, identity: identity,
                deviceFiles: [folder] + files(paths), installedMaps: result.installedMaps, inspectedFiles: evidence ? result.files : [],
                installationAuthorization: authorization())) != nil
        }
        check(passes([]), "an empty device passes the final boundary")
        check(passes(["/GARMIN/D1234567A.img"]), "Garmin-owned images are outside the T-MZ content check")
        check(passes(["/GARMIN/terento_tmz_tmz_japan.img"], managed: ["/GARMIN/terento_tmz_tmz_japan.img"]),
              "the managed Japan file passes as the update path")
        check(!passes(["/GARMIN/gmapsupp.img"]), "a hand-copied T-MZ gmapsupp.img blocks the write")
        check(!passes(["/GARMIN/gmapsupp.img"], evidence: false), "a map image without scan evidence blocks the write")
        check(!passes(["/GARMIN/terento_tmz_tmz_japan_cntr.img"], managed: ["/GARMIN/terento_tmz_tmz_japan_cntr.img"]),
              "the managed contours file blocks writing Japan")
    }
}
