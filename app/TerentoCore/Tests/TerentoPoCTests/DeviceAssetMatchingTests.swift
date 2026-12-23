import Foundation

@main
struct DeviceAssetMatchingTests {
    static func main() async {
        testCompatibilityIsIndependent()
        testControlledURLsResolveRelativeAPIPaths()
        testCatalogJSONDecoding()
        await testMissingAssetUsesFallback()
        await testUnknownDeviceUsesFallback()
        await testCacheAndVersionRefresh()
        await testRealMTPIdentityResolvesModelSizeAsset()
        testExactCompatibilityIdentityKeepsSizeAndDisplay()
        testSameScopePictureFollowsTheConnectedVariant()
        await testOfficialGarminSourceImageFallback()
        await testOfficialGarminProductPageImageFallback()

        let exactURL = URL(string: "https://api.terento.app/assets/devices/garmin/fenix8-exact.webp")!
        let modelSizeURL = URL(string: "https://api.terento.app/assets/devices/garmin/fenix8-size.webp")!
        let modelURL = URL(string: "https://api.terento.app/assets/devices/garmin/fenix8-model.webp")!
        let familyURL = URL(string: "https://api.terento.app/assets/devices/garmin/fenix-family.webp")!
        let genericURL = URL(string: "https://api.terento.app/assets/devices/garmin/generic.webp")!
        let officialSource = DeviceAssetSource(
            type: "OFFICIAL_PRODUCT_MEDIA",
            brand: "Garmin",
            attributionRequired: true
        )

        let complete = identity(variant: "AMOLED 47mm")
        let partial = identity(variant: "47mm")

        let exactRecord = record(
            id: "garmin-fenix-8-47-amoled",
            canonicalModel: "fenix 8",
            caseSizeMm: 47,
            displayType: "AMOLED",
            asset: DeviceCatalogAsset(url: exactURL, scope: "EXACT_VARIANT", source: officialSource)
        )
        let sizeRecord = record(
            id: "garmin-fenix-8-47",
            canonicalModel: "fenix 8",
            caseSizeMm: 47,
            displayType: "AMOLED",
            asset: DeviceCatalogAsset(url: modelSizeURL, scope: "MODEL_SIZE", source: officialSource)
        )
        let modelRecord = record(
            id: "garmin-fenix-8",
            canonicalModel: "fenix 8",
            caseSizeMm: nil,
            displayType: nil,
            asset: DeviceCatalogAsset(url: modelURL, scope: "MODEL", source: officialSource)
        )
        let familyRecord = record(
            id: "garmin-fenix-9",
            canonicalModel: "fenix 9",
            caseSizeMm: 51,
            displayType: "AMOLED",
            asset: DeviceCatalogAsset(url: familyURL, scope: "FAMILY", source: officialSource)
        )
        let genericRecord = record(
            id: "garmin-forerunner-1",
            family: "Forerunner",
            canonicalModel: "forerunner 1",
            caseSizeMm: nil,
            displayType: nil,
            asset: DeviceCatalogAsset(url: genericURL, scope: "GENERIC", source: officialSource)
        )

        expect(
            DeviceCatalogAssetResolver.matchingAsset(
                identity: complete,
                canonicalModel: "fēnix 8",
                records: [sizeRecord, exactRecord]
            )?.scope == "EXACT_VARIANT",
            "exact variant wins when all identity evidence is known"
        )
        expect(
            DeviceCatalogAssetResolver.matchingAsset(
                identity: partial,
                canonicalModel: "fēnix 8",
                records: [exactRecord, sizeRecord]
            )?.scope == "MODEL_SIZE",
            "model-size fallback is used when display type is unknown"
        )
        expect(
            DeviceCatalogAssetResolver.matchingAsset(
                identity: partial,
                canonicalModel: "fēnix 8",
                records: [familyRecord, modelRecord]
            )?.scope == "MODEL",
            "model fallback is used when no size-specific asset exists"
        )
        expect(
            DeviceCatalogAssetResolver.matchingAsset(
                identity: partial,
                canonicalModel: "fēnix 8",
                records: [familyRecord]
            )?.scope == "FAMILY",
            "family fallback does not claim another model"
        )
        expect(
            DeviceCatalogAssetResolver.matchingAsset(
                identity: partial,
                canonicalModel: "fēnix 8",
                records: [genericRecord]
            )?.scope == "GENERIC",
            "generic fallback is deterministic for an unrelated device"
        )
        expect(officialSource.isValid, "official product media source requires Garmin attribution")
        expect(
            !DeviceAssetSource(
                type: "OFFICIAL_PRODUCT_MEDIA",
                brand: "Garmin",
                attributionRequired: false
            ).isValid,
            "official product media without attribution is rejected"
        )
        print("PASS: 26 device asset matching, cache, and compatibility tests")
    }

    private static func testCompatibilityIsIndependent() {
        let snapshot = DeviceSnapshot(
            manufacturer: "Garmin",
            model: "fenix 8 - 47mm",
            deviceVersion: "20.00",
            vendorID: 0x091e,
            productID: 0x51b8,
            storages: [
                StorageInfo(
                    id: 1,
                    description: "Garmin",
                    volumeIdentifier: "test",
                    maximumCapacity: 1_000,
                    freeSpace: 500
                )
            ]
        )
        let engine = CompatibilityEngine()
        let before = engine.evaluate(snapshot: snapshot)
        _ = DeviceAssetResolver.matchingAsset(
            identity: identity(variant: "AMOLED 47mm"),
            canonicalModel: "fēnix 8",
            records: []
        )
        let after = engine.evaluate(snapshot: snapshot)

        expect(
            before.status == nil
                && after.status == before.status
                && before.statusSource == .unavailable
                && after.statusSource == before.statusSource,
            "asset resolution cannot invent or change canonical compatibility status"
        )
    }

    private static func testControlledURLsResolveRelativeAPIPaths() {
        let relative = URL(string: "/assets/devices/garmin/fenix-8.webp")!
        let external = URL(string: "https://www.garmin.com/assets/devices/fenix-8.webp")!

        expect(
            DeviceAssetResolver.controlledURL(for: relative)?.absoluteString
                == "https://api.terento.app/assets/devices/garmin/fenix-8.webp",
            "relative API asset URL resolves against the API origin"
        )
        expect(
            DeviceAssetResolver.controlledURL(for: external) == nil,
            "asset URL from an uncontrolled origin is rejected"
        )
    }

    private static func testCatalogJSONDecoding() {
        let payload = Data(
            "{\"catalogVersion\":2,\"legal\":{\"manufacturerNotice\":true,\"text\":\"Terento notice\"},\"devices\":[{\"id\":\"garmin-fenix-8-47-amoled\",\"manufacturer\":\"Garmin\",\"family\":\"fenix\",\"model\":\"fēnix 8\",\"canonicalModel\":\"fenix 8\",\"variant\":\"47 mm, AMOLED\",\"caseSizeMm\":47,\"displayType\":\"AMOLED\",\"productURL\":\"https://www.garmin.com/en-US/p/1228171/\",\"asset\":{\"status\":\"AVAILABLE\",\"url\":\"/assets/devices/garmin/fenix-8-47-amoled.webp\",\"version\":1,\"scope\":\"EXACT_VARIANT\",\"attribution\":\"Garmin media\",\"source\":{\"type\":\"OFFICIAL_PRODUCT_MEDIA\",\"brand\":\"Garmin\",\"attributionRequired\":true}}}]}".utf8
        )
        let decoded = try? JSONDecoder().decode(DeviceCatalogResponse.self, from: payload)

        expect(
            decoded?.catalogVersion == 2
                && decoded?.devices.first?.asset?.url?.absoluteString == "/assets/devices/garmin/fenix-8-47-amoled.webp"
                && decoded?.devices.first?.asset?.source?.type == "OFFICIAL_PRODUCT_MEDIA"
                && decoded?.devices.first?.asset?.attribution == "Garmin media"
                && decoded?.devices.first?.productURL?.host == "www.garmin.com",
            "version-2 catalog JSON preserves asset and attribution metadata"
        )
    }

    private static func testMissingAssetUsesFallback() async {
        let client = MockDeviceCatalogClient(
            catalog: catalog(
                asset: DeviceCatalogAsset(status: "MISSING", url: nil, scope: nil)
            ),
            assetData: Data("unused".utf8)
        )
        let result = await DeviceAssetResolver(client: client).resolve(identity: identity(variant: "AMOLED 47mm"))

        expect(result.isFallback && client.assetDownloadCount == 0, "MISSING asset uses the Terento fallback")
    }

    private static func testUnknownDeviceUsesFallback() async {
        let client = MockDeviceCatalogClient(
            catalog: catalog(
                asset: DeviceCatalogAsset(
                    url: URL(string: "/assets/devices/garmin/generic.webp"),
                    scope: "GENERIC",
                    source: officialSource
                )
            ),
            assetData: Data("unused".utf8)
        )
        let unknown = DeviceIdentity(
            manufacturer: "Garmin",
            model: "unknown smartwatch",
            family: nil,
            variant: nil,
            usbVendorId: 0x091e,
            usbProductId: 0xffff,
            firmware: nil,
            storageCapacity: 0,
            freeSpace: 0
        )
        let result = await DeviceAssetResolver(client: client).resolve(identity: unknown)

        expect(result.isFallback && client.assetDownloadCount == 0, "unknown identity uses the generic Terento fallback")
    }

    private static func testCacheAndVersionRefresh() async {
        let cacheDirectory = FileManager.default.temporaryDirectory
            .appendingPathComponent("terento-device-assets-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: cacheDirectory) }

        let firstAsset = DeviceCatalogAsset(
            url: URL(string: "/assets/devices/garmin/fenix-8.webp"),
            scope: "MODEL",
            version: 1,
            attribution: "Garmin approved product media",
            source: officialSource
        )
        let client = MockDeviceCatalogClient(
            catalog: catalog(asset: firstAsset),
            assetData: Data("asset-v1".utf8)
        )
        let resolver = DeviceAssetResolver(
            client: client,
            cache: DeviceAssetCache(directory: cacheDirectory)
        )

        let first = await resolver.resolve(identity: identity(variant: "AMOLED 47mm"))
        let second = await resolver.resolve(identity: identity(variant: "AMOLED 47mm"))

        expect(!first.isFallback, "first asset load downloads and resolves the asset")
        expect(client.assetDownloadCount == 1 && second.cachedFileURL == first.cachedFileURL, "second asset load uses the local cache")
        expect(
            first.assetSource?.type == "OFFICIAL_PRODUCT_MEDIA"
                && first.attributionRequired
                && first.assetAttribution == "Garmin approved product media"
                && first.legalManufacturerNotice == true
                && first.legalNotice?.contains("not affiliated with Garmin") == true,
            "asset source and legal metadata are preserved in the resolved model"
        )

        client.catalog = catalog(
            asset: DeviceCatalogAsset(
                url: firstAsset.url,
                scope: "MODEL",
                version: 2,
                attribution: "Garmin approved product media",
                source: officialSource
            )
        )
        client.assetData = Data("asset-v2".utf8)
        let refreshed = await resolver.resolve(identity: identity(variant: "AMOLED 47mm"))

        expect(
            client.assetDownloadCount == 2
                && refreshed.cachedFileURL != first.cachedFileURL
                && (try? Data(contentsOf: refreshed.cachedFileURL!)) == Data("asset-v2".utf8),
            "asset version changes refresh the local cache"
        )
    }

    private static func testRealMTPIdentityResolvesModelSizeAsset() async {
        let snapshot = DeviceSnapshot(
            manufacturer: "Garmin",
            model: "fenix 8 - 47mm",
            deviceVersion: "2243",
            vendorID: 0x091e,
            productID: 0x51b8,
            storages: []
        )
        let identity = GarminDeviceIdentityAdapter().makeIdentity(from: snapshot)
        expect(identity.variant == "47 mm", "MTP identity keeps its reported size without inferring a screen")
        expect(identity.canonicalModel == "fenix 8", "MTP model supplies its model name without a hardcoded replacement")
        let asset = DeviceCatalogAsset(
            url: URL(string: "/assets/devices/garmin/fenix-8-47.webp"),
            scope: "MODEL_SIZE",
            version: 1,
            source: officialSource
        )
        let client = MockDeviceCatalogClient(
            catalog: DeviceCatalogResponse(
                catalogVersion: 2,
                legal: nil,
                devices: [
                    record(
                        id: "garmin-fenix-8-47",
                        canonicalModel: "fenix 8",
                        caseSizeMm: 47,
                        displayType: "AMOLED",
                        asset: asset
                    )
                ]
            ),
            assetData: Data("real-mtp-identity-asset".utf8)
        )
        let cacheDirectory = FileManager.default.temporaryDirectory
            .appendingPathComponent("terento-real-mtp-asset-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: cacheDirectory) }

        let result = await DeviceAssetResolver(
            client: client,
            cache: DeviceAssetCache(directory: cacheDirectory)
        ).resolve(identity: identity)
        let directMatch = DeviceAssetResolver.matchingAsset(
            identity: identity,
            canonicalModel: identity.canonicalModel ?? "",
            records: client.catalog.devices
        )
        expect(directMatch?.scope == "MODEL_SIZE", "real MTP identity matches the model-size catalog record")

        expect(
            identity.variant == "47 mm"
                && result.scope == .modelSize
                && !result.isFallback
                && client.assetDownloadCount == 1,
            "real MTP model fenix 8 - 47mm resolves the model-size asset"
        )
    }

    private static func testExactCompatibilityIdentityKeepsSizeAndDisplay() {
        let snapshot = DeviceSnapshot(
            manufacturer: "Garmin",
            model: "fenix 8 - 51mm AMOLED",
            deviceVersion: "2244",
            vendorID: 0x091e,
            productID: 0x51b8,
            storages: []
        )
        let identity = GarminDeviceIdentityAdapter().makeIdentity(from: snapshot)
        expect(
            identity.compatibilityIdentity == "fenix 8 · 51 mm, AMOLED"
                && identity.caseSizeMm == 51
                && identity.displayType == "AMOLED",
            "exact compatibility identity keeps 51mm and AMOLED evidence together"
        )
    }

    /// Every fēnix 9 Pro entry has a MODEL picture. The picture must come from
    /// the entry with the connected size, solar and inReach, not the first id.
    private static func testSameScopePictureFollowsTheConnectedVariant() {
        let entries: [(String, Int, String, Bool, Bool)] = [
            ("43", 43, "null", false, false), ("43-inreach", 43, "null", false, true),
            ("47", 47, "null", false, false), ("47-inreach", 47, "null", false, true),
            ("47-solar", 47, "\"Solar\"", true, false), ("47-solar-inreach", 47, "\"Solar\"", true, true)
        ]
        let devices = entries.map { id, size, display, solar, inReach in
            """
            {"id":"garmin-fenix-9-pro-\(id)","manufacturer":"Garmin","family":"fenix","model":"fēnix 9 Pro",
             "canonicalModel":"fenix 9 pro","variant":"","caseSizeMm":\(size),"displayType":\(display),
             "solar":\(solar ? "true" : "null"),"inReach":\(inReach ? "true" : "null"),
             "sourceAsset":{"url":"https://res.garmin.com/\(id).jpg","scope":"MODEL",
              "source":{"type":"OFFICIAL_PRODUCT_MEDIA","brand":"Garmin","attributionRequired":true}}}
            """
        }.joined(separator: ",")
        let catalog = try! JSONDecoder().decode(DeviceCatalogResponse.self,
            from: Data("{\"catalogVersion\":2,\"devices\":[\(devices)]}".utf8))
        for (reported, expected) in [
            ("47 mm, inReach", "47-inreach"), ("47 mm", "47"), ("47 mm, Solar", "47-solar"),
            ("47 mm, Solar, inReach", "47-solar-inreach"), ("43 mm, inReach", "43-inreach")
        ] {
            let identity = DeviceIdentity(manufacturer: "Garmin", model: "fenix 9 Pro - \(reported)",
                family: "fēnix", variant: reported, usbVendorId: 0x091e, usbProductId: 0x5359,
                firmware: nil, storageCapacity: 0, freeSpace: 0)
            let url = DeviceCatalogAssetResolver.matchingAsset(identity: identity,
                canonicalModel: "fenix 9 pro", records: catalog.devices)?.url
            expect(url?.lastPathComponent == "\(expected).jpg",
                "fēnix 9 Pro \(reported) shows the picture of its own catalog entry")
        }
    }

    private static func testOfficialGarminSourceImageFallback() async {
        let sourceURL = URL(string: "https://res.garmin.com/en/products/010-02891-00/g/cf-lg.jpg")!
        let sourceAsset = DeviceCatalogSourceAsset(
            url: sourceURL,
            scope: "MODEL",
            version: 1,
            attribution: "Garmin official product media",
            source: officialSource
        )
        let client = MockDeviceCatalogClient(
            catalog: DeviceCatalogResponse(
                catalogVersion: 2,
                legal: nil,
                devices: [
                    record(
                        id: "garmin-lily-2-active",
                        family: "Lily",
                        canonicalModel: "lily 2 active",
                        caseSizeMm: nil,
                        displayType: nil,
                        asset: DeviceCatalogAsset(status: "MISSING", url: nil, scope: nil),
                        sourceAsset: sourceAsset
                    )
                ]
            ),
            assetData: Data("garmin-source-image".utf8)
        )
        let cacheDirectory = FileManager.default.temporaryDirectory
            .appendingPathComponent("terento-garmin-source-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: cacheDirectory) }

        let lily = DeviceIdentity(
            manufacturer: "Garmin",
            model: "Lily 2 Active",
            family: "Lily",
            variant: nil,
            usbVendorId: 0x091e,
            usbProductId: 0x0001,
            firmware: nil,
            storageCapacity: 0,
            freeSpace: 0
        )
        let result = await DeviceAssetResolver(
            client: client,
            cache: DeviceAssetCache(directory: cacheDirectory)
        ).resolve(identity: lily)

        expect(
            !result.isFallback
                && result.assetURL == sourceURL
                && result.assetSource?.type == "OFFICIAL_PRODUCT_MEDIA"
                && client.assetDownloadCount == 1,
            "approved catalog absence falls back to the official Garmin source image"
        )
        expect(
            DeviceAssetResolver.officialSourceURL(for: sourceURL) == sourceURL
                && DeviceAssetResolver.officialSourceURL(
                    for: URL(string: "https://example.com/watch.jpg")
                ) == nil,
            "official source image URLs are restricted to Garmin media hosting"
        )
    }

    private static func testOfficialGarminProductPageImageFallback() async {
        let productURL = URL(string: "https://www.garmin.com/en-US/p/1228171/")!
        let expectedURL = URL(string: "https://res.garmin.com/en/products/010-02905-10/v/cf-lg.jpg")!
        let client = MockDeviceCatalogClient(
            catalog: DeviceCatalogResponse(
                catalogVersion: 2,
                legal: nil,
                devices: [
                    record(
                        id: "garmin-lily-2-active",
                        family: "Lily",
                        canonicalModel: "lily 2 active",
                        caseSizeMm: nil,
                        displayType: nil,
                        productURL: productURL,
                        asset: DeviceCatalogAsset(status: "MISSING", url: nil, scope: nil)
                    )
                ]
            ),
            assetData: Data("garmin-product-page-image".utf8),
            productImageURL: expectedURL
        )
        let cacheDirectory = FileManager.default.temporaryDirectory
            .appendingPathComponent("terento-garmin-part-number-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: cacheDirectory) }
        let result = await DeviceAssetResolver(
            client: client,
            cache: DeviceAssetCache(directory: cacheDirectory)
        ).resolve(
            identity: DeviceIdentity(
                manufacturer: "Garmin",
                model: "Lily 2 Active",
                family: "Lily",
                variant: nil,
                usbVendorId: 0x091e,
                usbProductId: 0x0001,
                firmware: nil,
                storageCapacity: 0,
                freeSpace: 0
            )
        )
        let lily = DeviceIdentity(
            manufacturer: "Garmin",
            model: "Lily 2 Active",
            family: "Lily",
            variant: nil,
            usbVendorId: 0x091e,
            usbProductId: 0x0001,
            firmware: nil,
            storageCapacity: 0,
            freeSpace: 0
        )

        expect(
            lily.catalogCanonicalModel == "lily 2 active",
            "Lily 2 Active derives the catalog canonical model"
        )
        expect(
            DeviceAssetResolver.officialProductURL(for: productURL) == productURL,
            "official product page URL is restricted to Garmin hosting"
        )
        expect(
            !result.isFallback
                && result.assetURL == expectedURL
                && result.assetSource?.type == "OFFICIAL_PRODUCT_MEDIA"
                && client.productPageFetchCount == 1,
            "catalog product page resolves its current official Garmin image"
        )
    }

    private static func identity(variant: String?) -> DeviceIdentity {
        DeviceIdentity(
            manufacturer: "Garmin",
            model: "fenix 8 - 47mm",
            family: "fēnix",
            variant: variant,
            usbVendorId: 0x091e,
            usbProductId: 0x51b8,
            firmware: nil,
            storageCapacity: 0,
            freeSpace: 0
        )
    }

    private static func record(
        id: String,
        family: String = "fēnix",
        canonicalModel: String,
        caseSizeMm: Int?,
        displayType: String?,
        partNumber: String? = nil,
        productURL: URL? = nil,
        asset: DeviceCatalogAsset,
        sourceAsset: DeviceCatalogSourceAsset? = nil
    ) -> DeviceCatalogRecord {
        DeviceCatalogRecord(
            id: id,
            manufacturer: "Garmin",
            family: family,
            model: canonicalModel,
            canonicalModel: canonicalModel,
            variant: "",
            caseSizeMm: caseSizeMm,
            displayType: displayType,
            partNumber: partNumber,
            productURL: productURL,
            asset: asset,
            sourceAsset: sourceAsset
        )
    }

    private static let officialSource = DeviceAssetSource(
        type: "OFFICIAL_PRODUCT_MEDIA",
        brand: "Garmin",
        attributionRequired: true
    )

    private static func catalog(asset: DeviceCatalogAsset) -> DeviceCatalogResponse {
        DeviceCatalogResponse(
            catalogVersion: 2,
            legal: DeviceCatalogLegalMetadata(
                manufacturerNotice: true,
                text: "Garmin and fēnix are trademarks of Garmin Ltd. Terento is an independent open-source project and is not affiliated with Garmin."
            ),
            devices: [
                record(
                    id: "garmin-fenix-8-47-amoled",
                    canonicalModel: "fenix 8",
                    caseSizeMm: 47,
                    displayType: "AMOLED",
                    asset: asset
                )
            ]
        )
    }

    private static func expect(_ condition: Bool, _ message: String) {
        guard condition else { fatalError("FAIL: \(message)") }
        print("PASS: \(message)")
    }
}

private final class MockDeviceCatalogClient: DeviceCatalogAPIClient {
    var catalog: DeviceCatalogResponse
    var assetData: Data
    var productImageURL: URL?
    private(set) var assetDownloadCount = 0
    private(set) var productPageFetchCount = 0

    init(catalog: DeviceCatalogResponse, assetData: Data, productImageURL: URL? = nil) {
        self.catalog = catalog
        self.assetData = assetData
        self.productImageURL = productImageURL
    }

    func fetchCatalog() async throws -> DeviceCatalogResponse {
        catalog
    }

    func fetchAsset(from url: URL) async throws -> Data {
        assetDownloadCount += 1
        return assetData
    }

    func fetchProductImageURL(from productURL: URL) async throws -> URL? {
        productPageFetchCount += 1
        return productImageURL
    }
}
