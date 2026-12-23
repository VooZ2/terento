import CryptoKit
import Darwin
import Foundation
import os

enum MapAcquisitionState: String, Codable, Equatable, Sendable {
    case idle = "IDLE"
    case resolvingPackage = "RESOLVING_PACKAGE"
    case downloading = "DOWNLOADING"
    case validatingDownload = "VALIDATING_DOWNLOAD"
    case extracting = "EXTRACTING"
    case inspectingIMG = "INSPECTING_IMG"
    case validatingIdentity = "VALIDATING_IDENTITY"
    case hashing = "HASHING"
    case validated = "VALIDATED"
    case failed = "FAILED"
}

enum CustomMapImportState: String, Equatable, Sendable {
    case idle
    case validating
    case ready
    case failed
}

struct MapDownloadProgress: Equatable, Sendable {
    let bytesDownloaded: UInt64
    let totalBytes: UInt64
    let bytesPerSecond: Double

    var fractionCompleted: Double {
        guard totalBytes > 0 else { return 0 }
        return min(1, Double(bytesDownloaded) / Double(totalBytes))
    }
}

enum MapPackageFormat: String, Codable, Equatable, Sendable {
    case rawIMG = "RAW_IMG"
    case zip = "ZIP"

    static func detect(fileURL: URL) throws -> MapPackageFormat {
        let prefix = try readPrefix(from: fileURL, maxLength: 4 * 1024)
        guard !prefix.isEmpty else {
            throw MapAcquisitionError.invalidPackage("The downloaded package is empty.")
        }

        if isZIP(prefix) {
            return .zip
        }

        if GarminIMGMetadataParser().parse(prefix) != nil {
            return .rawIMG
        }

        throw MapAcquisitionError.unsupportedPackageFormat
    }

    private static func isZIP(_ bytes: [UInt8]) -> Bool {
        guard bytes.count >= 4 else {
            return false
        }

        return bytes[0] == 0x50
            && bytes[1] == 0x4B
            && ((bytes[2] == 0x03 && bytes[3] == 0x04)
                || (bytes[2] == 0x05 && bytes[3] == 0x06)
                || (bytes[2] == 0x07 && bytes[3] == 0x08))
    }

    static func readPrefix(from fileURL: URL, maxLength: Int) throws -> [UInt8] {
        let handle: FileHandle
        do {
            handle = try FileHandle(forReadingFrom: fileURL)
        } catch {
            throw MapAcquisitionError.invalidPackage("The downloaded package could not be read.")
        }

        defer {
            try? handle.close()
        }

        do {
            return Array(try handle.read(upToCount: maxLength) ?? Data())
        } catch {
            throw MapAcquisitionError.invalidPackage("The downloaded package could not be read.")
        }
    }
}

enum MapAcquisitionError: LocalizedError, Equatable, Sendable {
    case acquisitionWithheld(MapAcquisitionAvailability)
    case downloadFailed(String)
    case providerUnavailable(providerId: String, statusCode: Int?)
    case providerConnectionFailed(providerId: String, code: URLError.Code)
    case downloadIncomplete(expected: UInt64?, actual: UInt64)
    case invalidPackage(String)
    /// The provider replaced the file after the catalog last checked it, so it
    /// no longer matches the catalog's source proof.
    case providerSourceUpdated(providerId: String)
    case extractionFailed(String)
    case unsupportedPackageFormat
    case unsafeArchivePath(String)
    case sourceIdentityMismatch(expected: MapIdentity, actual: MapIdentity?)
    case sourceVersionMismatch(expected: MapVersion, actual: MapVersion?)
    case noIMGFound
    case ambiguousIMG
    case workspaceFailed(String)
    case untrustedSourceURL(String)
    case customMapNotConfirmed(String)
    /// A local IMG larger than one file on the watch's FAT32 storage can hold.
    case customMapTooLarge(filename: String)
    /// The Mac's volume cannot hold the download and its extraction.
    case insufficientMacStorage(requiredBytes: UInt64?)

    var userMessage: String {
        switch self {
        case .acquisitionWithheld(let availability):
            return availability.detailedExplanation
                ?? "This map is not available for download in Terento."
        case .downloadFailed:
            return "The map could not be downloaded. Check your connection and try again."
        case .providerUnavailable(let providerID, let status):
            let name = MapProviderDisplay.downloadName(providerID)
            switch status {
            case 404, 410:
                return "The selected map is unavailable from \(name). Refresh the map list and try again."
            case 429:
                return "\(name) is limiting downloads right now. Try again later."
            case 401, 403:
                return "\(name) refused the map download. Try again later."
            case .some(500...599), .none:
                return "\(name)’s download server is temporarily unavailable. Try again later."
            default:
                return "\(name) could not provide the selected map. Refresh the map list and try again."
            }
        case .providerConnectionFailed(let providerID, let code):
            let name = MapProviderDisplay.downloadName(providerID)
            if code == .notConnectedToInternet {
                return "Your Mac is offline. Connect to the internet to download from \(name), then try again."
            }
            if code == .timedOut {
                return "\(name)’s download server did not respond in time. Check your connection or try again later."
            }
            return "Cannot connect to \(name)’s download server. Check your connection or try again later."
        case .downloadIncomplete:
            return "The map download did not complete. Try again."
        case .providerSourceUpdated(let providerID):
            let name = MapProviderDisplay.downloadName(providerID)
            return "\(name) has just updated this map. Terento usually lists the new version within a day. Try again later."
        case .invalidPackage, .extractionFailed, .unsupportedPackageFormat,
             .unsafeArchivePath, .noIMGFound, .ambiguousIMG:
            return "The downloaded map could not be verified and opened safely. Refresh the catalog and try again."
        case .sourceIdentityMismatch:
            return "The downloaded map does not match the selected provider and region. Refresh the catalog and try again."
        case .sourceVersionMismatch:
            return "The downloaded map release does not match the catalog. Refresh the catalog and try again."
        case .workspaceFailed:
            return "Terento could not prepare the map on this Mac. Check available storage and try again."
        case .untrustedSourceURL:
            return "The map provider address could not be verified. Refresh the catalog and try again."
        case .customMapNotConfirmed(let message):
            return message
        case .customMapTooLarge(let filename):
            return "\(filename) is larger than 4 GB, the largest map file a Garmin device can store. Choose a smaller map."
        case .insufficientMacStorage(let requiredBytes):
            return MacStorageCheck.userMessage(requiredBytes: requiredBytes)
        }
    }

    var errorDescription: String? {
        switch self {
        case .acquisitionWithheld(let availability):
            return availability.detailedExplanation
        case .downloadFailed(let message):
            return "The map package could not be downloaded: \(message)"
        case .providerUnavailable, .providerConnectionFailed:
            return userMessage
        case .downloadIncomplete(let expected, let actual):
            if let expected {
                return "The map package is incomplete: expected \(expected) bytes, received \(actual)."
            }
            return "The map package is incomplete: received \(actual) bytes."
        case .invalidPackage(let message):
            return "The downloaded map package is invalid: \(message)"
        case .providerSourceUpdated:
            return "The provider replaced the map after the catalog checked it."
        case .extractionFailed(let message):
            return "The map package could not be extracted: \(message)"
        case .unsupportedPackageFormat:
            return "The provider package format is not supported."
        case .unsafeArchivePath(let path):
            return "The archive contains an unsafe path: \(path)"
        case .sourceIdentityMismatch:
            return "The downloaded map does not match the selected provider and region."
        case .sourceVersionMismatch:
            return "The downloaded map release does not match the catalog release."
        case .noIMGFound:
            return "The package contains no readable Garmin map image."
        case .ambiguousIMG:
            return "The package contains more than one possible Garmin map image."
        case .workspaceFailed(let message):
            return "The temporary map workspace could not be prepared: \(message)"
        case .untrustedSourceURL:
            return "The map provider address is not in Terento's reviewed HTTPS source list. Refresh the catalog and try again."
        case .customMapNotConfirmed(let message):
            return message
        case .customMapTooLarge, .insufficientMacStorage:
            return userMessage
        }
    }
}

/// Why a map download failed, sent with DOWNLOAD_FAILED map events
/// (contracts/map-event.schema.json `failureReason`). Coarse by design: no
/// provider text, URL or local path.
enum MapDownloadFailureReason: String, Codable, Sendable, CaseIterable {
    case timedOut = "TIMED_OUT"
    case connectionLost = "CONNECTION_LOST"
    case offline = "OFFLINE"
    case cannotConnect = "CANNOT_CONNECT"
    case networkError = "NETWORK_ERROR"
    case providerRefused = "PROVIDER_REFUSED"
    case providerRateLimited = "PROVIDER_RATE_LIMITED"
    case providerNotFound = "PROVIDER_NOT_FOUND"
    case providerServerError = "PROVIDER_SERVER_ERROR"
    case incomplete = "INCOMPLETE"
    case sourceUpdated = "SOURCE_UPDATED"
    case sourceInvalid = "SOURCE_INVALID"
    case macStorage = "MAC_STORAGE"
    case other = "OTHER"

    init(_ error: Error) {
        if let error = error as? URLError {
            self.init(code: error.code)
            return
        }
        guard let error = error as? MapAcquisitionError else {
            self = MacStorageCheck.isOutOfSpace(error) ? .macStorage : .other
            return
        }
        switch error {
        case .providerConnectionFailed(_, let code):
            self.init(code: code)
        case .providerUnavailable(_, let status):
            switch status {
            case 401, 403: self = .providerRefused
            case 404, 410: self = .providerNotFound
            case 429: self = .providerRateLimited
            case .some(500...599), .none: self = .providerServerError
            default: self = .other
            }
        case .downloadIncomplete:
            self = .incomplete
        case .providerSourceUpdated:
            self = .sourceUpdated
        case .invalidPackage, .extractionFailed, .unsupportedPackageFormat, .unsafeArchivePath,
             .sourceIdentityMismatch, .sourceVersionMismatch, .noIMGFound, .ambiguousIMG:
            self = .sourceInvalid
        case .insufficientMacStorage, .workspaceFailed:
            self = .macStorage
        case .acquisitionWithheld, .downloadFailed, .untrustedSourceURL,
             .customMapNotConfirmed, .customMapTooLarge:
            self = .other
        }
    }

    private init(code: URLError.Code) {
        switch code {
        case .timedOut: self = .timedOut
        case .networkConnectionLost: self = .connectionLost
        case .notConnectedToInternet: self = .offline
        case .cannotConnectToHost, .cannotFindHost, .dnsLookupFailed: self = .cannotConnect
        default: self = .networkError
        }
    }
}

/// Mac-side storage for downloads. A download needs room for the package,
/// its extraction and the validated map, so about 2.5 times its size is
/// required before the download starts.
enum MacStorageCheck {
    static let downloadMultiplier = 2.5

    static func requiredBytes(forDownloadBytes bytes: UInt64) -> UInt64 {
        UInt64((Double(bytes) * downloadMultiplier).rounded(.up))
    }

    static func userMessage(requiredBytes: UInt64?) -> String {
        guard let requiredBytes, requiredBytes > 0 else {
            return "Your Mac doesn't have enough free space. Free up space and try again."
        }
        let formatted = ByteCountFormatter.string(fromByteCount: Int64(clamping: requiredBytes), countStyle: .file)
        return "Your Mac doesn't have enough free space (needs \(formatted)). Free up space and try again."
    }

    /// Space usable for important data on the volume holding `url`.
    static func availableBytes(at url: URL) -> UInt64? {
        let values = try? url.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey])
        return values?.volumeAvailableCapacityForImportantUsage.map { UInt64(max(0, $0)) }
    }

    /// Throws before any download when a known size cannot fit.
    static func preflight(downloadBytes: UInt64, locations: [URL],
                          available: (URL) -> UInt64? = availableBytes(at:)) throws {
        guard downloadBytes > 0 else { return }
        let required = requiredBytes(forDownloadBytes: downloadBytes)
        for location in locations {
            if let free = available(location), free < required {
                throw MapAcquisitionError.insufficientMacStorage(requiredBytes: required)
            }
        }
    }

    static func isOutOfSpace(_ error: Error) -> Bool {
        let nsError = error as NSError
        if nsError.domain == NSCocoaErrorDomain, nsError.code == NSFileWriteOutOfSpaceError { return true }
        if nsError.domain == NSPOSIXErrorDomain, nsError.code == Int(ENOSPC) { return true }
        if let underlying = nsError.userInfo[NSUnderlyingErrorKey] as? Error {
            return isOutOfSpace(underlying)
        }
        return false
    }
}

/// Every request to a map provider names Terento and its version, so a
/// provider can tell who is downloading (a condition of T-MZ's permission).
enum MapProviderUserAgent {
    static let value: String = {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        return "Terento/\(version ?? "0") (+https://terento.app)"
    }()
}

struct ReviewedProviderURLPolicy: Sendable {
    static let freizeitkarte = ReviewedProviderURLPolicy(
        allowedHosts: ["download.freizeitkarte-osm.de"]
    )

    static let openTopoMap = ReviewedProviderURLPolicy(
        allowedHosts: ["garmin.opentopomap.org"]
    )

    static let bbbike = ReviewedProviderURLPolicy(allowedHosts: ["data.bbbike.org"])

    static let mapRando = ReviewedProviderURLPolicy(allowedHosts: ["ravenfeld.fr"])

    static let osmapa = ReviewedProviderURLPolicy(allowedHosts: [OSMapaProviderAdapter.sourceHost])

    static let luckyMaps = ReviewedProviderURLPolicy(allowedHosts: [LuckyMapsProviderAdapter.sourceHost])

    static let openFietsMap = ReviewedProviderURLPolicy(allowedHosts: [OpenFietsMapProviderAdapter.sourceHost])

    static let tmz = ReviewedProviderURLPolicy(allowedHosts: [TMZProviderAdapter.sourceHost])

    let allowedHosts: Set<String>

    init(allowedHosts: Set<String>) {
        self.allowedHosts = Set(allowedHosts.map { $0.lowercased() })
    }

    func validate(_ url: URL) throws {
        guard let components = URLComponents(url: url, resolvingAgainstBaseURL: false),
              components.scheme?.lowercased() == "https",
              let host = components.host?.lowercased(),
              allowedHosts.contains(host),
              components.user == nil,
              components.password == nil,
              components.port == nil || components.port == 443 else {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
        if host == "data.bbbike.org" {
            let pathParts = url.path.lowercased().split(separator: "/")
            guard !pathParts.contains("russia"), !pathParts.contains("crimea") else {
                throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
            }
            let isExactExample = BBBikeProviderAdapter.exampleRegions.contains { region in
                BBBikeMapType.allCases.contains { type in
                    BBBikeProviderAdapter.isReviewedSourcePath(url.path, sourceRegion: region, type: type.rawValue)
                }
            }
            guard components.query == nil, components.fragment == nil,
                  (isExactExample || url.path.range(of: #"^/osm/garmin/region/[a-z0-9/-]+/[a-z0-9-]+\.osm\.garmin-(?:bbbike|ontrail|opentopo)-latin1\.zip$"#, options: .regularExpression) != nil),
                  !url.absoluteString.contains("%"), !url.path.contains("..") else {
                throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
            }
        }
        if host == OSMapaProviderAdapter.sourceHost, OSMapaProviderAdapter.reviewedSource(url) == nil {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
        if host == LuckyMapsProviderAdapter.sourceHost, LuckyMapsProviderAdapter.reviewedSource(url) == nil {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
        if host == OpenFietsMapProviderAdapter.sourceHost, OpenFietsMapProviderAdapter.reviewedSource(url) == nil {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
        if host == TMZProviderAdapter.sourceHost, TMZProviderAdapter.reviewedSource(url) == nil {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
    }
}

/// Source-host policy is selected from the package provider, never from a
/// global/default provider. A future provider adds its reviewed policy to
/// this registry without changing the acquisition pipeline.
struct ReviewedProviderURLPolicyRegistry: Sendable {
    static let bundled = ReviewedProviderURLPolicyRegistry(
        policies: [
            "freizeitkarte": .freizeitkarte,
            "opentopomap": .openTopoMap,
            "maprando": .mapRando,
            "bbbike": .bbbike,
            "osmapa": .osmapa,
            "luckymaps": .luckyMaps,
            "openfietsmap": .openFietsMap,
            "tmz": .tmz
        ]
    )

    private let policies: [String: ReviewedProviderURLPolicy]

    init(policies: [String: ReviewedProviderURLPolicy]) {
        self.policies = Dictionary(
            uniqueKeysWithValues: policies.map {
                (MapIdentity.normalizeProvider($0.key), $0.value)
            }
        )
    }

    func policy(for providerId: String) -> ReviewedProviderURLPolicy? {
        policies[MapIdentity.normalizeProvider(providerId)]
    }
}

struct MapProviderHealthProbeResult: Equatable, Sendable {
    let providerId: String
    let health: MapProviderHealth
    let statusCode: Int?
    let checkedAt: Date

    var isDown: Bool {
        health == .down
    }
}

protocol MapProviderHealthChecking: Sendable {
    func check(package: MapPackage) async -> MapProviderHealthProbeResult
}

struct NoopMapProviderHealthChecker: MapProviderHealthChecking, Sendable {
    func check(package: MapPackage) async -> MapProviderHealthProbeResult {
        MapProviderHealthProbeResult(
            providerId: package.providerId,
            health: .unknown,
            statusCode: nil,
            checkedAt: Date()
        )
    }
}

/// A bounded source check used only to improve an app download failure. It
/// does not download a map binary and does not persist provider health.
struct FoundationMapProviderHealthChecker: MapProviderHealthChecking, Sendable {
    private let sourcePolicyRegistry: ReviewedProviderURLPolicyRegistry
    private let timeout: TimeInterval

    init(
        sourcePolicyRegistry: ReviewedProviderURLPolicyRegistry = .bundled,
        timeout: TimeInterval = 10
    ) {
        self.sourcePolicyRegistry = sourcePolicyRegistry
        self.timeout = timeout
    }

    func check(package: MapPackage) async -> MapProviderHealthProbeResult {
        let unknown = MapProviderHealthProbeResult(
            providerId: package.providerId,
            health: .unknown,
            statusCode: nil,
            checkedAt: Date()
        )

        guard let sourceURL = package.downloadURL,
              let policy = sourcePolicyRegistry.policy(for: package.providerId) else {
            return unknown
        }

        do {
            try policy.validate(sourceURL)
            let response = try await request(
                sourceURL: sourceURL,
                policy: policy,
                method: "HEAD"
            )

            if response.statusCode == 405 || response.statusCode == 501 {
                let rangeResponse = try await request(
                    sourceURL: sourceURL,
                    policy: policy,
                    method: "GET",
                    range: "bytes=0-0"
                )
                return classify(response: rangeResponse, providerId: package.providerId)
            }
            return classify(response: response, providerId: package.providerId)
        } catch {
            return unknown
        }
    }

    private func classify(
        response: HealthHTTPResponse,
        providerId: String
    ) -> MapProviderHealthProbeResult {
        let health: MapProviderHealth
        switch response.statusCode {
        case 200...399:
            health = .healthy
        case 429, 404, 410:
            health = .degraded
        case 500...599:
            health = .down
        default:
            health = .unknown
        }

        return MapProviderHealthProbeResult(
            providerId: providerId,
            health: health,
            statusCode: response.statusCode,
            checkedAt: Date()
        )
    }

    private func request(
        sourceURL: URL,
        policy: ReviewedProviderURLPolicy,
        method: String,
        range: String? = nil
    ) async throws -> HealthHTTPResponse {
        var request = URLRequest(url: sourceURL)
        request.httpMethod = method
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.timeoutInterval = timeout
        request.setValue(MapProviderUserAgent.value, forHTTPHeaderField: "User-Agent")
        if let range {
            request.setValue(range, forHTTPHeaderField: "Range")
        }

        let redirectDelegate = ReviewedProviderRedirectDelegate(policy: policy)
        let session = URLSession(
            configuration: .ephemeral,
            delegate: redirectDelegate,
            delegateQueue: nil
        )
        defer { session.finishTasksAndInvalidate() }

        let (_, response) = try await session.data(for: request)
        guard redirectDelegate.takeRejectedURL() == nil,
              let httpResponse = response as? HTTPURLResponse else {
            throw MapAcquisitionError.downloadFailed("The provider health response was invalid.")
        }
        if let finalURL = httpResponse.url {
            try policy.validate(finalURL)
        }
        return HealthHTTPResponse(statusCode: httpResponse.statusCode)
    }

    private struct HealthHTTPResponse: Sendable {
        let statusCode: Int
    }
}

private final class ReviewedProviderRedirectDelegate: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    private let policy: ReviewedProviderURLPolicy
    private let lock = NSLock()
    private var rejectedURL: URL?
    private var followedLuckyMapsRedirect = false

    init(policy: ReviewedProviderURLPolicy) {
        self.policy = policy
    }

    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        guard let url = request.url else {
            completionHandler(nil)
            return
        }

        do {
            try policy.validate(url)
            if policy.allowedHosts.contains(LuckyMapsProviderAdapter.sourceHost) {
                // Exactly one redirect, to the same file name on luckymaps.ch.
                let first = lock.withLock { () -> Bool in
                    defer { followedLuckyMapsRedirect = true }
                    return !followedLuckyMapsRedirect
                }
                guard first, let source = response.url,
                      LuckyMapsProviderAdapter.isSameFileRedirect(from: source, to: url) else {
                    throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
                }
                completionHandler(request)
                return
            }
            // Other proof-bound providers are measured without redirects.
            guard !policy.allowedHosts.contains("data.bbbike.org"),
                  !policy.allowedHosts.contains(OSMapaProviderAdapter.sourceHost),
                  !policy.allowedHosts.contains(OpenFietsMapProviderAdapter.sourceHost),
                  !policy.allowedHosts.contains(TMZProviderAdapter.sourceHost) else {
                throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
            }
            completionHandler(request)
        } catch {
            lock.lock()
            rejectedURL = url
            lock.unlock()
            completionHandler(nil)
        }
    }

    func takeRejectedURL() -> URL? {
        lock.lock()
        defer { lock.unlock() }
        return rejectedURL
    }
}

/// Session delegate for one download: applies the reviewed redirect policy,
/// validates the response before the body is stored, writes body chunks to
/// the local file and reports progress. It never follows an unreviewed host.
private final class StreamingDownloadDelegate: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let redirectDelegate: ReviewedProviderRedirectDelegate
    private let fileHandle: FileHandle
    private let maximumBytes: UInt64?
    private let validateResponse: (HTTPURLResponse) throws -> Void
    private let onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    private let lock = NSLock()
    private var response: HTTPURLResponse?
    private var receivedBytes: UInt64 = 0
    private var reportedBytes: UInt64 = 0
    private var expectedBytes: UInt64 = 0
    private var failure: Error?
    private var speedEstimator = TransferSpeedEstimator()
    private var continuation: CheckedContinuation<HTTPURLResponse, Error>?
    /// The partial file this request resumes, if any. A 206 must continue
    /// exactly at its end with the same validator and total size; a 200 means
    /// the server sent the whole file again and the partial is replaced.
    private let resuming: MapPartialDownload?
    /// ADR 0035 rule 1: bytes are confirmed on disk every 64 MiB.
    static let checkpointInterval: UInt64 = 64 * 1024 * 1024
    private var checkpointedBytes: UInt64 = 0
    /// Called on the delegate queue when another interval was written. Set before the request starts.
    var onCheckpoint: (@Sendable () -> Void)?

    init(redirectDelegate: ReviewedProviderRedirectDelegate, fileHandle: FileHandle, maximumBytes: UInt64?,
         validateResponse: @escaping (HTTPURLResponse) throws -> Void,
         onProgress: (@Sendable (MapDownloadProgress) -> Void)?,
         resuming: MapPartialDownload? = nil) {
        self.redirectDelegate = redirectDelegate
        self.fileHandle = fileHandle
        self.maximumBytes = maximumBytes
        self.validateResponse = validateResponse
        self.onProgress = onProgress
        self.resuming = resuming
    }

    /// What the server promised about this download, for keeping a partial
    /// file after a failure, a cancellation, a checkpoint or a quit. The
    /// file is flushed first, so the reported bytes are on disk. A resume that
    /// got no usable response wrote nothing: its partial file is still whole.
    func resumablePartial(fileURL: URL, sourceURL: URL) -> MapPartialDownload? {
        lock.withLock {
            guard let response else { return resuming }
            guard receivedBytes >= MapDownloadResumeStore.minimumResumableBytes,
                  expectedBytes > receivedBytes,
                  (try? fileHandle.synchronize()) != nil else { return nil }
            return MapPartialDownload.eligible(response: response, sourceURL: sourceURL, fileURL: fileURL,
                                               bytes: receivedBytes, totalBytes: expectedBytes)
        }
    }

    func run(request: URLRequest, session: URLSession) async throws -> HTTPURLResponse {
        let task = session.dataTask(with: request)
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                lock.withLock { self.continuation = continuation }
                if Task.isCancelled { task.cancel() }
                task.resume()
            }
        } onCancel: {
            task.cancel()
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        redirectDelegate.urlSession(session, task: task, willPerformHTTPRedirection: response,
                                    newRequest: request, completionHandler: completionHandler)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        do {
            if let rejectedURL = redirectDelegate.takeRejectedURL() {
                throw MapAcquisitionError.untrustedSourceURL(rejectedURL.absoluteString)
            }
            guard let httpResponse = response as? HTTPURLResponse else {
                throw MapAcquisitionError.downloadFailed("The provider returned no HTTP response.")
            }
            try validateResponse(httpResponse)
            var resumedAt: UInt64?
            if let resuming {
                switch httpResponse.statusCode {
                case 206:
                    guard resuming.accepts(partialResponse: httpResponse) else {
                        throw MapDownloadResumeRejected()
                    }
                    resumedAt = resuming.bytes
                case 200:
                    // If-Range did not match: the full current file follows.
                    try fileHandle.truncate(atOffset: 0)
                default:
                    throw MapDownloadResumeRejected()
                }
            }
            lock.withLock {
                self.response = httpResponse
                if let resumedAt, let resuming {
                    receivedBytes = resumedAt
                    reportedBytes = resumedAt
                    checkpointedBytes = resumedAt
                    expectedBytes = resuming.totalBytes
                } else {
                    expectedBytes = httpResponse.expectedContentLength > 0 ? UInt64(httpResponse.expectedContentLength) : 0
                }
            }
            completionHandler(.allow)
        } catch {
            record(error)
            completionHandler(.cancel)
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        let progress: MapDownloadProgress? = lock.withLock {
            guard failure == nil else { return nil }
            if let maximumBytes, receivedBytes + UInt64(data.count) > maximumBytes {
                failure = MapAcquisitionError.invalidPackage("The BBBike source exceeded its reviewed size.")
                return nil
            }
            do {
                try fileHandle.write(contentsOf: data)
            } catch {
                failure = error
                return nil
            }
            receivedBytes += UInt64(data.count)
            // Keep the previous cadence: at most one update per 64 KiB.
            guard receivedBytes - reportedBytes >= 64 * 1024 else { return nil }
            reportedBytes = receivedBytes
            return MapDownloadProgress(bytesDownloaded: receivedBytes, totalBytes: expectedBytes,
                                       bytesPerSecond: speedEstimator.update(bytes: receivedBytes))
        }
        if lock.withLock({ failure != nil }) {
            dataTask.cancel()
            return
        }
        let checkpointDue: Bool = lock.withLock {
            guard receivedBytes - checkpointedBytes >= Self.checkpointInterval else { return false }
            checkpointedBytes = receivedBytes
            return true
        }
        if checkpointDue { onCheckpoint?() }
        if let progress { onProgress?(progress) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        let outcome: Result<HTTPURLResponse, Error> = lock.withLock {
            if let failure { return .failure(failure) }
            if let error { return .failure(error) }
            guard let response else {
                return .failure(MapAcquisitionError.downloadFailed("The provider returned no HTTP response."))
            }
            return .success(response)
        }
        if case .success = outcome {
            let final: MapDownloadProgress = lock.withLock {
                MapDownloadProgress(bytesDownloaded: receivedBytes, totalBytes: expectedBytes,
                                    bytesPerSecond: speedEstimator.update(bytes: receivedBytes))
            }
            onProgress?(final)
        }
        let continuation = lock.withLock { () -> CheckedContinuation<HTTPURLResponse, Error>? in
            defer { self.continuation = nil }
            return self.continuation
        }
        continuation?.resume(with: outcome)
    }

    private func record(_ error: Error) {
        lock.withLock { if failure == nil { failure = error } }
    }
}

/// Identifies a partial provider download: the catalog package, its
/// artifact and the exact reviewed source URL. The server validator is kept
/// with the partial file and must still match when the download resumes.
struct MapDownloadResumeKey: Hashable, Sendable {
    let packageID: String
    let artifactID: String
    let sourceURL: String
}

/// A strong validator from the provider: an ETag that is not weak, or a
/// Last-Modified date. It is sent as `If-Range`.
struct MapDownloadValidator: Equatable, Sendable {
    let etag: String?
    let lastModified: String?

    var ifRangeValue: String? { etag ?? lastModified }
}

/// Thrown when a resumed response cannot continue the partial file; the
/// partial file is discarded and the download restarts from zero.
struct MapDownloadResumeRejected: Error {}

/// Bytes already downloaded for one source, kept after a failure or
/// cancellation so Try again can continue with `Range` and `If-Range`.
/// Final source validation (size, identity, version, SHA-256, BBBike proof)
/// is unchanged and always runs on the completed file.
struct MapPartialDownload: Equatable, Sendable {
    let fileURL: URL
    let bytes: UInt64
    let totalBytes: UInt64
    let validator: MapDownloadValidator
    /// The host that served the bytes; a resume must come from it.
    let host: String
    var expiresAt: Date = .distantFuture

    /// A partial download is kept only when the server advertised byte ranges
    /// (or already answered one), sent a strong validator, served the file
    /// without content encoding and was not redirected to another host.
    static func eligible(response: HTTPURLResponse, sourceURL: URL, fileURL: URL,
                         bytes: UInt64, totalBytes: UInt64) -> MapPartialDownload? {
        guard let sourceHost = sourceURL.host?.lowercased(),
              response.url?.host?.lowercased() == sourceHost,
              hasIdentityEncoding(response),
              bytes > 0, totalBytes > bytes else { return nil }
        switch response.statusCode {
        case 200:
            let ranges = response.value(forHTTPHeaderField: "Accept-Ranges")?.lowercased()
                .split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) } ?? []
            guard ranges.contains("bytes") else { return nil }
        case 206:
            break
        default:
            return nil
        }
        guard let validator = strongValidator(response) else { return nil }
        return MapPartialDownload(fileURL: fileURL, bytes: bytes, totalBytes: totalBytes,
                                  validator: validator, host: sourceHost)
    }

    /// A 206 continues this file only from its exact end, with the same
    /// validator, total size and host.
    func accepts(partialResponse response: HTTPURLResponse) -> Bool {
        guard response.statusCode == 206,
              response.url?.host?.lowercased() == host,
              Self.hasIdentityEncoding(response),
              let range = Self.contentRange(response),
              range.start == bytes, range.total == totalBytes, range.end == totalBytes - 1 else { return false }
        if response.expectedContentLength >= 0,
           UInt64(response.expectedContentLength) != totalBytes - bytes { return false }
        if let etag = validator.etag {
            return response.value(forHTTPHeaderField: "ETag") == etag
        }
        return response.value(forHTTPHeaderField: "Last-Modified") == validator.lastModified
    }

    static func strongValidator(_ response: HTTPURLResponse) -> MapDownloadValidator? {
        let etag = response.value(forHTTPHeaderField: "ETag")?.trimmingCharacters(in: .whitespaces)
        let strongETag = etag.flatMap { $0.isEmpty || $0.hasPrefix("W/") ? nil : $0 }
        let lastModified = response.value(forHTTPHeaderField: "Last-Modified")?
            .trimmingCharacters(in: .whitespaces)
        let modified = lastModified.flatMap { $0.isEmpty ? nil : $0 }
        guard strongETag != nil || modified != nil else { return nil }
        return MapDownloadValidator(etag: strongETag, lastModified: strongETag == nil ? modified : nil)
    }

    private static func hasIdentityEncoding(_ response: HTTPURLResponse) -> Bool {
        let encoding = response.value(forHTTPHeaderField: "Content-Encoding")?
            .trimmingCharacters(in: .whitespaces).lowercased()
        return encoding == nil || encoding == "" || encoding == "identity"
    }

    /// Parses `bytes <start>-<end>/<total>`.
    static func contentRange(_ response: HTTPURLResponse) -> (start: UInt64, end: UInt64, total: UInt64)? {
        guard let value = response.value(forHTTPHeaderField: "Content-Range")?
                .trimmingCharacters(in: .whitespaces),
              value.lowercased().hasPrefix("bytes ") else { return nil }
        let spec = value.dropFirst("bytes ".count)
        let parts = spec.split(separator: "/", maxSplits: 1)
        guard parts.count == 2, let total = UInt64(parts[1]) else { return nil }
        let bounds = parts[0].split(separator: "-", maxSplits: 1)
        guard bounds.count == 2, let start = UInt64(bounds[0]), let end = UInt64(bounds[1]),
              start <= end, end < total else { return nil }
        return (start, end, total)
    }
}

/// One kept download on disk (ADR 0035): a partial provider download or a
/// validated artifact that survives quitting the app. A record never holds
/// an absolute path or anything about the watch, and it is never sent
/// anywhere.
struct KeptDownloadRecord: Codable, Equatable, Sendable {
    static let currentSchemaVersion = 1

    struct Partial: Codable, Equatable, Sendable {
        let totalBytes: UInt64
        /// Bytes known to be flushed to disk; a resume continues from here.
        let confirmedBytes: UInt64
        let etag: String?
        let lastModified: String?
        let host: String
    }

    struct Validated: Codable, Equatable, Sendable {
        /// Folder name of the acquisition workspace that holds the files.
        let workspace: String
        /// The IMG file, relative to the workspace.
        let imgPath: String
        let artifactKind: MapArtifactKind
        let provider: String
        let region: String
        let canonicalRegion: String
        let rawRelease: String
        let version: MapVersion
        let installSizeBytes: UInt64
        let sha256: String
        let targetFilename: String
        let downloadSizeBytes: UInt64
        let catalogDownloadSizeBytes: UInt64?
        let downloadSizeMatchesCatalog: Bool
        let packageFormat: MapPackageFormat
    }

    var schemaVersion = currentSchemaVersion
    let id: String
    let packageID: String
    let artifactID: String
    let sourceURL: String
    let keptAt: Date
    var partial: Partial?
    var validated: Validated?

    /// The record of a validated provider artifact, or nil when its file is
    /// not inside its own workspace.
    init?(artifact: ValidatedMapArtifact, keptAt: Date) {
        guard let root = artifact.workspaceRootURL?.standardizedFileURL,
              UUID(uuidString: root.lastPathComponent) != nil else { return nil }
        let prefix = root.path.hasSuffix("/") ? root.path : root.path + "/"
        let path = artifact.localIMGURL.standardizedFileURL.path
        guard path.hasPrefix(prefix) else { return nil }
        self.init(
            id: Self.validatedID(packageID: artifact.catalogPackageID, artifactID: artifact.artifactID),
            packageID: artifact.catalogPackageID, artifactID: artifact.artifactID,
            sourceURL: artifact.sourcePackageURL.absoluteString, keptAt: keptAt,
            validated: Validated(
                workspace: root.lastPathComponent, imgPath: String(path.dropFirst(prefix.count)),
                artifactKind: artifact.artifactKind, provider: artifact.provider, region: artifact.region,
                canonicalRegion: artifact.canonicalRegion, rawRelease: artifact.rawRelease,
                version: artifact.version, installSizeBytes: artifact.installSizeBytes, sha256: artifact.sha256,
                targetFilename: artifact.targetFilename, downloadSizeBytes: artifact.downloadSizeBytes,
                catalogDownloadSizeBytes: artifact.catalogDownloadSizeBytes,
                downloadSizeMatchesCatalog: artifact.downloadSizeMatchesCatalog,
                packageFormat: artifact.packageFormat))
    }

    init(id: String, packageID: String, artifactID: String, sourceURL: String, keptAt: Date,
         partial: Partial? = nil, validated: Validated? = nil) {
        self.id = id
        self.packageID = packageID
        self.artifactID = artifactID
        self.sourceURL = sourceURL
        self.keptAt = keptAt
        self.partial = partial
        self.validated = validated
    }

    /// One record per package artifact: keeping it again replaces the record.
    static func validatedID(packageID: String, artifactID: String) -> String {
        SHA256.hash(data: Data("\(packageID)\n\(artifactID)".utf8)).prefix(16)
            .map { String(format: "%02x", $0) }.joined()
    }
}

/// Kept downloads under Caches (ADR 0035). Every item has its own folder
/// with a `record.json`; there is no index file, so one damaged record costs
/// one item. A kept file is only input to the unchanged installation path:
/// availability, authorization and source validation run again on every
/// installation.
final class KeptDownloadStore: @unchecked Sendable {
    /// 7 days, or until the map is installed.
    static let lifetime: TimeInterval = 7 * 24 * 60 * 60
    /// Four maps of the 4 GiB FAT32 maximum.
    static let limitBytes: UInt64 = 16 * 1024 * 1024 * 1024
    static let recordFilename = "record.json"
    static let partialFilename = "download.part"

    let directory: URL
    let workspacesRoot: URL
    private let limitBytes: UInt64
    private let now: @Sendable () -> Date
    private let lock = NSLock()
    private var protectedPackageIDs: Set<String> = []

    init(directory: URL, workspacesRoot: URL, limitBytes: UInt64 = KeptDownloadStore.limitBytes,
         now: @escaping @Sendable () -> Date = { Date() }) {
        self.directory = directory
        self.workspacesRoot = workspacesRoot
        self.limitBytes = limitBytes
        self.now = now
    }

    static func live() -> KeptDownloadStore {
        let workspaces = MapAcquisitionWorkspace.defaultRootURL()
        return KeptDownloadStore(
            directory: workspaces.deletingLastPathComponent().appendingPathComponent("KeptDownloads", isDirectory: true),
            workspacesRoot: workspaces)
    }

    private static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.sortedKeys]
        return encoder
    }()
    private static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return decoder
    }()

    /// The limit never removes what the running operation uses.
    func protect(packageIDs: Set<String>) {
        lock.withLock { protectedPackageIDs = packageIDs }
    }

    func workspaceURL(_ name: String) -> URL {
        workspacesRoot.appendingPathComponent(name, isDirectory: true)
    }

    func imgURL(_ validated: KeptDownloadRecord.Validated) -> URL {
        workspaceURL(validated.workspace).appendingPathComponent(validated.imgPath)
    }

    func partialFileURL(id: String) -> URL {
        folder(id).appendingPathComponent(Self.partialFilename)
    }

    /// Creates the folder and the empty file of a new partial download.
    func makePartialFile() -> URL? {
        let url = partialFileURL(id: UUID().uuidString)
        guard (try? FileManager.default.createDirectory(
                at: url.deletingLastPathComponent(), withIntermediateDirectories: true)) != nil,
              FileManager.default.createFile(atPath: url.path, contents: nil) else { return nil }
        return url
    }

    /// The record id of a partial file inside this store; nil for any other file.
    func partialID(of fileURL: URL) -> String? {
        let folder = fileURL.deletingLastPathComponent()
        guard fileURL.lastPathComponent == Self.partialFilename,
              UUID(uuidString: folder.lastPathComponent) != nil,
              folder.deletingLastPathComponent().standardizedFileURL.path == directory.standardizedFileURL.path
        else { return nil }
        return folder.lastPathComponent
    }

    /// Removes a download file. A kept partial file goes with its folder and
    /// record; any other file (the temporary directory) is removed alone.
    static func removeDownloadFile(_ fileURL: URL) {
        let folder = fileURL.deletingLastPathComponent()
        let isKept = fileURL.lastPathComponent == partialFilename && UUID(uuidString: folder.lastPathComponent) != nil
        try? FileManager.default.removeItem(at: isKept ? folder : fileURL)
    }

    /// Writes to a temporary name and renames into place.
    func write(_ record: KeptDownloadRecord) {
        let folder = folder(record.id)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try? Self.encoder.encode(record).write(to: folder.appendingPathComponent(Self.recordFilename), options: .atomic)
    }

    /// Removes a record with its files. The workspace of a validated record
    /// stays while another record names it.
    func remove(_ record: KeptDownloadRecord) {
        try? FileManager.default.removeItem(at: folder(record.id))
        if let workspace = record.validated?.workspace, UUID(uuidString: workspace) != nil,
           !records().contains(where: { $0.validated?.workspace == workspace }) {
            try? FileManager.default.removeItem(at: workspaceURL(workspace))
        }
    }

    /// Keeps exactly `records` as the validated records. Workspaces are not
    /// touched: the engine that retains the artifacts owns them.
    func replaceValidated(with records: [KeptDownloadRecord]) {
        let ids = Set(records.map(\.id))
        for stale in self.records() where stale.validated != nil && !ids.contains(stale.id) {
            try? FileManager.default.removeItem(at: folder(stale.id))
        }
        let current = Dictionary(self.records().map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        for record in records where current[record.id] != record { write(record) }
    }

    /// Every readable record of the current schema. Removes nothing.
    func records() -> [KeptDownloadRecord] {
        folders().compactMap(readRecord)
    }

    /// The launch check (ADR 0035 rule 3). Local only; it reads no map
    /// content and contacts nobody. A record is dropped with its files when
    /// its schema is unknown, it cannot be parsed, it is expired, or its file
    /// is missing, not a regular file, outside its folder or of the wrong
    /// size. A folder without a record is removed once it is older than
    /// `orphanAge`, so a download that another running copy just started is
    /// left alone.
    func load(orphanAge: TimeInterval = 60 * 60) -> [KeptDownloadRecord] {
        var live: [KeptDownloadRecord] = []
        var droppedWorkspaces: Set<String> = []
        for folder in folders() {
            if let record = readRecord(folder), isUsable(record) {
                live.append(record)
                continue
            }
            let recordURL = folder.appendingPathComponent(Self.recordFilename)
            if !FileManager.default.fileExists(atPath: recordURL.path),
               let modified = Self.newestModification(in: folder),
               now().timeIntervalSince(modified) <= orphanAge {
                continue
            }
            if let data = try? Data(contentsOf: recordURL),
               let record = try? Self.decoder.decode(KeptDownloadRecord.self, from: data),
               let workspace = record.validated?.workspace, UUID(uuidString: workspace) != nil {
                droppedWorkspaces.insert(workspace)
            }
            try? FileManager.default.removeItem(at: folder)
        }
        for workspace in droppedWorkspaces.subtracting(live.compactMap(\.validated?.workspace)) {
            try? FileManager.default.removeItem(at: workspaceURL(workspace))
        }
        return live
    }

    /// Whether a record may still be used: not expired, and its file is a
    /// regular file of a plausible size inside its own folder. Checked at
    /// launch; the size is checked again when the item is taken.
    func isUsable(_ record: KeptDownloadRecord) -> Bool {
        let age = now().timeIntervalSince(record.keptAt)
        // A date more than a day in the future is a wrong clock, not a longer life.
        guard age < Self.lifetime, age > -24 * 60 * 60 else { return false }
        if let partial = record.partial {
            guard UUID(uuidString: record.id) != nil,
                  partial.confirmedBytes > 0, partial.confirmedBytes < partial.totalBytes,
                  let size = Self.regularFileSize(partialFileURL(id: record.id)) else { return false }
            return size >= partial.confirmedBytes
        }
        guard let validated = record.validated, UUID(uuidString: validated.workspace) != nil,
              !validated.imgPath.split(separator: "/").contains("..") else { return false }
        let root = workspaceURL(validated.workspace).resolvingSymlinksInPath().path
        let img = imgURL(validated)
        return img.resolvingSymlinksInPath().path.hasPrefix(root.hasSuffix("/") ? root : root + "/")
            && Self.regularFileSize(img) == validated.installSizeBytes
    }

    /// Disk space the kept items use: partial files and whole workspaces.
    func totalBytes() -> UInt64 {
        let records = records()
        let partials = records.filter { $0.partial != nil }
            .compactMap { Self.regularFileSize(partialFileURL(id: $0.id)) }.reduce(0, +)
        let workspaces = Set(records.compactMap(\.validated?.workspace))
            .map { Self.directorySize(workspaceURL($0)) }.reduce(0, +)
        return partials + workspaces
    }

    /// Over the limit the oldest items that the running operation does not
    /// use are removed first (ADR 0035 rule 5).
    func enforceLimit() {
        let protected = lock.withLock { protectedPackageIDs }
        for record in records().sorted(by: { $0.keptAt < $1.keptAt })
        where !protected.contains(record.packageID) {
            guard totalBytes() > limitBytes else { return }
            remove(record)
        }
    }

    /// Delete: every record and its files.
    func removeAll() {
        records().forEach(remove)
        try? FileManager.default.removeItem(at: directory)
    }

    /// The size of a regular file that is not a symbolic link, read fresh
    /// from disk (a URL caches resource values).
    static func regularFileSize(_ fileURL: URL) -> UInt64? {
        var fileURL = fileURL
        fileURL.removeAllCachedResourceValues()
        guard let values = try? fileURL.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]),
              values.isRegularFile == true, values.isSymbolicLink != true else { return nil }
        return values.fileSize.map(UInt64.init)
    }

    private static func directorySize(_ directory: URL) -> UInt64 {
        guard let files = FileManager.default.enumerator(at: directory, includingPropertiesForKeys: nil) else { return 0 }
        return files.compactMap { ($0 as? URL).flatMap(regularFileSize) }.reduce(0, +)
    }

    private static func newestModification(in folder: URL) -> Date? {
        let contents = (try? FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []
        return ([folder] + contents)
            .compactMap { try? $0.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate }
            .max()
    }

    private func folder(_ id: String) -> URL {
        directory.appendingPathComponent(id, isDirectory: true)
    }

    private func folders() -> [URL] {
        (try? FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)) ?? []
    }

    private func readRecord(_ folder: URL) -> KeptDownloadRecord? {
        guard let data = try? Data(contentsOf: folder.appendingPathComponent(Self.recordFilename)),
              let record = try? Self.decoder.decode(KeptDownloadRecord.self, from: data),
              record.schemaVersion == KeptDownloadRecord.currentSchemaVersion,
              record.id == folder.lastPathComponent,
              (record.partial == nil) != (record.validated == nil) else { return nil }
        return record
    }
}

/// Partial downloads that Try again can continue, with the same 7-day
/// lifetime as kept validated artifacts. In memory by default; once
/// `enableDisk` ran, new resumable downloads are written into the kept
/// folder with a record, so they survive quitting the app (ADR 0035).
final class MapDownloadResumeStore: @unchecked Sendable {
    static let shared = MapDownloadResumeStore()
    static let lifetime: TimeInterval = KeptDownloadStore.lifetime
    /// Shorter downloads are cheaper to restart than to resume.
    static let minimumResumableBytes: UInt64 = 1024 * 1024

    private let lock = NSLock()
    private var entries: [MapDownloadResumeKey: MapPartialDownload] = [:]
    private var disk: KeptDownloadStore?
    private let now: @Sendable () -> Date
    /// Running downloads, so a quit can confirm their bytes on disk.
    private let activeLock = NSLock()
    private var activeDownloads: [UUID: @Sendable () -> Void] = [:]

    init(now: @escaping @Sendable () -> Date = { Date() }) {
        self.now = now
    }

    var count: Int { lock.withLock { entries.count } }

    /// Turns on disk records and takes over the partial downloads that the
    /// launch check accepted.
    func enableDisk(_ store: KeptDownloadStore, restoring records: [KeptDownloadRecord] = []) {
        let replaced: [URL] = lock.withLock {
            disk = store
            var replaced: [URL] = []
            for record in records.sorted(by: { $0.keptAt < $1.keptAt }) {
                guard let partial = record.partial else { continue }
                let key = MapDownloadResumeKey(packageID: record.packageID, artifactID: record.artifactID,
                                               sourceURL: record.sourceURL)
                if let previous = entries[key] { replaced.append(previous.fileURL) }
                entries[key] = MapPartialDownload(
                    fileURL: store.partialFileURL(id: record.id), bytes: partial.confirmedBytes,
                    totalBytes: partial.totalBytes,
                    validator: MapDownloadValidator(etag: partial.etag, lastModified: partial.lastModified),
                    host: partial.host, expiresAt: record.keptAt.addingTimeInterval(Self.lifetime))
            }
            return replaced
        }
        replaced.forEach(KeptDownloadStore.removeDownloadFile)
    }

    /// The file of a new resumable download in the kept folder; nil while
    /// disk records are off (the caller then uses the temporary directory).
    func makeDownloadFile() -> URL? {
        lock.withLock { disk }?.makePartialFile()
    }

    func keep(_ partial: MapPartialDownload, for key: MapDownloadResumeKey) {
        var stored = partial
        stored.expiresAt = now().addingTimeInterval(Self.lifetime)
        let removed: [URL] = lock.withLock {
            var stale = expiredUnlocked()
            if let previous = entries[key], previous.fileURL != partial.fileURL { stale.append(previous.fileURL) }
            entries[key] = stored
            return stale
        }
        removed.forEach(KeptDownloadStore.removeDownloadFile)
        checkpoint(partial, for: key)
        lock.withLock { disk }?.enforceLimit()
    }

    /// Records bytes that are flushed to disk. The caller flushed the file.
    func checkpoint(_ partial: MapPartialDownload, for key: MapDownloadResumeKey) {
        guard let disk = lock.withLock({ disk }), let id = disk.partialID(of: partial.fileURL) else { return }
        disk.write(KeptDownloadRecord(
            id: id, packageID: key.packageID, artifactID: key.artifactID, sourceURL: key.sourceURL, keptAt: now(),
            partial: .init(totalBytes: partial.totalBytes, confirmedBytes: partial.bytes,
                           etag: partial.validator.etag, lastModified: partial.validator.lastModified,
                           host: partial.host)))
    }

    func addActiveDownload(_ checkpoint: @escaping @Sendable () -> Void) -> UUID {
        let id = UUID()
        activeLock.withLock { activeDownloads[id] = checkpoint }
        return id
    }

    func removeActiveDownload(_ id: UUID) {
        activeLock.withLock { activeDownloads[id] = nil }
    }

    /// Quitting: confirms the bytes of every running download on disk.
    func checkpointActiveDownloads() {
        activeLock.withLock { activeDownloads.values.forEach { $0() } }
    }

    /// Removes and returns the partial file for `key` when it is still fresh
    /// and holds at least the recorded bytes. Bytes after them may not have
    /// reached the disk before a crash, so a longer file is cut back.
    func take(_ key: MapDownloadResumeKey) -> MapPartialDownload? {
        let (entry, stale): (MapPartialDownload?, [URL]) = lock.withLock {
            let stale = expiredUnlocked()
            return (entries.removeValue(forKey: key), stale)
        }
        stale.forEach(KeptDownloadStore.removeDownloadFile)
        guard let entry else { return nil }
        guard let size = KeptDownloadStore.regularFileSize(entry.fileURL), size >= entry.bytes,
              size == entry.bytes || Self.truncate(entry.fileURL, to: entry.bytes) else {
            KeptDownloadStore.removeDownloadFile(entry.fileURL)
            return nil
        }
        return entry
    }

    /// Frees partial downloads of other maps when the Mac lacks space.
    /// Returns whether any were removed.
    func discardAll(notIn packageIDs: Set<String>) -> Bool {
        let files: [URL] = lock.withLock {
            let unused = entries.filter { !packageIDs.contains($0.key.packageID) }
            for key in unused.keys { entries[key] = nil }
            return unused.values.map(\.fileURL)
        }
        files.forEach(KeptDownloadStore.removeDownloadFile)
        return !files.isEmpty
    }

    /// Removes every partial download.
    func purgeAll() {
        let files: [URL] = lock.withLock {
            defer { entries.removeAll() }
            return entries.values.map(\.fileURL)
        }
        files.forEach(KeptDownloadStore.removeDownloadFile)
    }

    private static func truncate(_ fileURL: URL, to bytes: UInt64) -> Bool {
        guard let handle = try? FileHandle(forWritingTo: fileURL) else { return false }
        defer { try? handle.close() }
        return (try? handle.truncate(atOffset: bytes)) != nil
    }

    private func expiredUnlocked() -> [URL] {
        let current = now()
        let expired = entries.filter { $0.value.expiresAt <= current }
        for key in expired.keys { entries[key] = nil }
        return expired.values.map(\.fileURL)
    }
}

struct MapPackageDownloadResponse: Sendable, Equatable {
    let statusCode: Int
    let temporaryFileURL: URL
}

protocol MapPackageDownloadClient: Sendable {
    func download(from url: URL) async throws -> MapPackageDownloadResponse

    func download(
        package: MapPackage,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse

    func download(
        from url: URL,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse
}

extension MapPackageDownloadClient {
    func download(
        package: MapPackage,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse {
        guard let sourceURL = package.downloadURL else {
            throw MapAcquisitionError.downloadFailed("The catalog package has no source URL.")
        }
        return try await download(from: sourceURL, onProgress: onProgress)
    }

    func download(
        from url: URL,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse {
        try await download(from: url)
    }
}

struct FoundationMapPackageDownloadClient: MapPackageDownloadClient, Sendable {
    private let sourcePolicyRegistry: ReviewedProviderURLPolicyRegistry
    private let directSourcePolicy: ReviewedProviderURLPolicy?
    private let sessionConfiguration: @Sendable () -> URLSessionConfiguration
    private let resumeStore: MapDownloadResumeStore?
    private let automaticRetryDelays: [TimeInterval]
    private let sleep: @Sendable (TimeInterval) async throws -> Void

    /// A dropped or stalled connection is retried after each delay in
    /// `automaticRetryDelays`, continuing from the kept partial file when the
    /// provider allows it; the error is reported only after the last retry.
    static let defaultAutomaticRetryDelays: [TimeInterval] = [2, 5, 15]

    init(
        sourcePolicyRegistry: ReviewedProviderURLPolicyRegistry = .bundled,
        sourcePolicy: ReviewedProviderURLPolicy? = nil,
        sessionConfiguration: @escaping @Sendable () -> URLSessionConfiguration = { .ephemeral },
        resumeStore: MapDownloadResumeStore? = .shared,
        automaticRetryDelays: [TimeInterval] = FoundationMapPackageDownloadClient.defaultAutomaticRetryDelays,
        sleep: @escaping @Sendable (TimeInterval) async throws -> Void = { seconds in
            try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
        }
    ) {
        self.sourcePolicyRegistry = sourcePolicyRegistry
        self.directSourcePolicy = sourcePolicy
        self.sessionConfiguration = sessionConfiguration
        self.resumeStore = resumeStore
        self.automaticRetryDelays = automaticRetryDelays
        self.sleep = sleep
    }

    /// Connection failures worth retrying without the user; HTTP answers,
    /// validation failures and a full Mac are never retried automatically.
    static func isRetryableConnectionFailure(_ error: Error) -> Bool {
        guard let error = error as? URLError else { return false }
        return [.timedOut, .networkConnectionLost, .notConnectedToInternet, .cannotConnectToHost,
                .cannotFindHost, .dnsLookupFailed].contains(error.code)
    }

    func download(from url: URL) async throws -> MapPackageDownloadResponse {
        try await download(from: url, onProgress: nil)
    }

    func download(
        package: MapPackage,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse {
        guard let sourceURL = package.downloadURL else {
            throw MapAcquisitionError.downloadFailed("The catalog package has no source URL.")
        }
        guard let policy = sourcePolicyRegistry.policy(for: package.providerId) else {
            throw MapAcquisitionError.untrustedSourceURL(sourceURL.absoluteString)
        }
        return try await download(
            from: sourceURL,
            policy: policy,
            onProgress: onProgress,
            sourceProof: package.mainArtifact?.sourceProof,
            resumeKey: MapDownloadResumeKey(packageID: package.id,
                                            artifactID: package.mainArtifact?.id ?? package.id,
                                            sourceURL: sourceURL.absoluteString)
        )
    }

    func download(
        from url: URL,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?
    ) async throws -> MapPackageDownloadResponse {
        guard let directSourcePolicy else {
            throw MapAcquisitionError.untrustedSourceURL(url.absoluteString)
        }
        return try await download(
            from: url,
            policy: directSourcePolicy,
            onProgress: onProgress
        )
    }

    private func download(
        from url: URL,
        policy sourcePolicy: ReviewedProviderURLPolicy,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?,
        sourceProof: BBBikeSourceProof? = nil,
        resumeKey: MapDownloadResumeKey? = nil
    ) async throws -> MapPackageDownloadResponse {
        try sourcePolicy.validate(url)
        var remainingDelays = automaticRetryDelays[...]
        while true {
            do {
                return try await downloadOnce(from: url, policy: sourcePolicy, onProgress: onProgress,
                                              sourceProof: sourceProof, resumeKey: resumeKey)
            } catch {
                guard Self.isRetryableConnectionFailure(error), let delay = remainingDelays.popFirst() else {
                    throw error
                }
                try await sleep(delay)
            }
        }
    }

    private func downloadOnce(
        from url: URL,
        policy sourcePolicy: ReviewedProviderURLPolicy,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?,
        sourceProof: BBBikeSourceProof?,
        resumeKey: MapDownloadResumeKey?
    ) async throws -> MapPackageDownloadResponse {
        // BBBike downloads are bound to an exact source proof and are not resumed.
        let key = sourceProof == nil ? resumeKey : nil
        if let key, let store = resumeStore, let partial = store.take(key) {
            do {
                return try await transfer(from: url, policy: sourcePolicy, onProgress: onProgress,
                                          sourceProof: nil, resumeKey: key, resuming: partial)
            } catch is MapDownloadResumeRejected {
                // 416, a changed validator or size, another host or a
                // malformed range: restart from zero.
                KeptDownloadStore.removeDownloadFile(partial.fileURL)
            }
        }
        do {
            return try await transfer(from: url, policy: sourcePolicy, onProgress: onProgress,
                                      sourceProof: sourceProof, resumeKey: key, resuming: nil)
        } catch is MapDownloadResumeRejected {
            throw MapAcquisitionError.downloadFailed("The provider returned an unexpected partial response.")
        }
    }

    private func transfer(
        from url: URL,
        policy sourcePolicy: ReviewedProviderURLPolicy,
        onProgress: (@Sendable (MapDownloadProgress) -> Void)?,
        sourceProof: BBBikeSourceProof?,
        resumeKey: MapDownloadResumeKey?,
        resuming: MapPartialDownload?
    ) async throws -> MapPackageDownloadResponse {
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.cachePolicy = .reloadIgnoringLocalCacheData
        // Bound an unresponsive connection without imposing a total map-download limit.
        request.timeoutInterval = 30
        request.setValue(MapProviderUserAgent.value, forHTTPHeaderField: "User-Agent")
        if let sourceProof {
            request.setValue(sourceProof.etag, forHTTPHeaderField: "If-Match")
            request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        }
        if let resuming, let ifRange = resuming.validator.ifRangeValue {
            request.setValue("bytes=\(resuming.bytes)-", forHTTPHeaderField: "Range")
            request.setValue(ifRange, forHTTPHeaderField: "If-Range")
            request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        }
        let redirectDelegate = ReviewedProviderRedirectDelegate(policy: sourcePolicy)

        let temporaryURL: URL
        if let resuming {
            temporaryURL = resuming.fileURL
        } else if resumeKey != nil, let kept = resumeStore?.makeDownloadFile() {
            // A resumable download is written where it survives a quit (ADR 0035).
            temporaryURL = kept
        } else {
            temporaryURL = FileManager.default.temporaryDirectory
                .appendingPathComponent("\(MapAcquisitionWorkspace.temporaryDownloadPrefix)\(UUID().uuidString)")
            guard FileManager.default.createFile(atPath: temporaryURL.path, contents: nil) else {
                throw MapAcquisitionError.downloadFailed("A local download file could not be created.")
            }
        }
        var keepTemporaryFile = false
        defer {
            if !keepTemporaryFile {
                KeptDownloadStore.removeDownloadFile(temporaryURL)
            }
        }

        do {
            let handle = try FileHandle(forWritingTo: temporaryURL)
            defer { try? handle.close() }
            if let resuming {
                guard try handle.seekToEnd() == resuming.bytes else { throw MapDownloadResumeRejected() }
            }
            // URLSession delivers the body in chunks; each chunk is written as
            // it arrives instead of awaiting every byte.
            let streaming = StreamingDownloadDelegate(
                redirectDelegate: redirectDelegate,
                fileHandle: handle,
                maximumBytes: sourceProof?.downloadSizeBytes,
                validateResponse: { httpResponse in
                    if let finalURL = httpResponse.url {
                        try sourcePolicy.validate(finalURL)
                    }
                    if let sourceProof, let failure = sourceProof.responseFailure(
                        statusCode: httpResponse.statusCode,
                        url: httpResponse.url,
                        etag: httpResponse.value(forHTTPHeaderField: "ETag"),
                        lastModified: httpResponse.value(forHTTPHeaderField: "Last-Modified"),
                        contentLength: httpResponse.expectedContentLength
                    ) {
                        throw failure
                    }
                },
                onProgress: onProgress,
                resuming: resuming
            )
            var activeDownload: UUID?
            if let resumeKey, let resumeStore {
                let checkpoint: @Sendable () -> Void = { [weak streaming] in
                    guard let partial = streaming?.resumablePartial(fileURL: temporaryURL, sourceURL: url) else { return }
                    resumeStore.checkpoint(partial, for: resumeKey)
                }
                streaming.onCheckpoint = checkpoint
                activeDownload = resumeStore.addActiveDownload(checkpoint)
            }
            defer { if let activeDownload { resumeStore?.removeActiveDownload(activeDownload) } }
            let session = URLSession(
                configuration: sessionConfiguration(),
                delegate: streaming,
                delegateQueue: nil
            )
            defer { session.finishTasksAndInvalidate() }
            let httpResponse: HTTPURLResponse
            do {
                httpResponse = try await streaming.run(request: request, session: session)
            } catch {
                // Keep what arrived for a later Try again, unless the response
                // itself was unusable or the Mac ran out of space.
                if let resumeKey, let resumeStore, !(error is MapDownloadResumeRejected),
                   !MacStorageCheck.isOutOfSpace(error),
                   let partial = streaming.resumablePartial(fileURL: temporaryURL, sourceURL: url) {
                    resumeStore.keep(partial, for: resumeKey)
                    keepTemporaryFile = true
                }
                throw error
            }

            keepTemporaryFile = true
            return MapPackageDownloadResponse(
                statusCode: httpResponse.statusCode,
                temporaryFileURL: temporaryURL
            )
        } catch let error as MapAcquisitionError {
            throw error
        } catch let error as MapDownloadResumeRejected {
            throw error
        } catch let error as URLError {
            // Keep structured network failures for the provider-aware acquisition boundary.
            throw error
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            if MacStorageCheck.isOutOfSpace(error) {
                throw MapAcquisitionError.insufficientMacStorage(requiredBytes: nil)
            }
            throw MapAcquisitionError.downloadFailed(error.localizedDescription)
        }
    }

    private static func progress(
        bytesDownloaded: UInt64,
        totalBytes: UInt64,
        speedEstimator: inout TransferSpeedEstimator
    ) -> MapDownloadProgress {
        return MapDownloadProgress(
            bytesDownloaded: bytesDownloaded,
            totalBytes: totalBytes,
            bytesPerSecond: speedEstimator.update(bytes: bytesDownloaded)
        )
    }
}

protocol MapPackageArchiveExtractor: Sendable {
    func extract(archiveURL: URL, to extractionDirectory: URL) throws
}

struct SafeArchivePathValidator: Sendable {
    func validate(_ path: String) throws {
        guard !path.isEmpty,
              !path.hasPrefix("/"),
              !path.hasPrefix("\\") else {
            throw MapAcquisitionError.unsafeArchivePath(path)
        }

        let components = path.split(whereSeparator: { $0 == "/" || $0 == "\\" })
        guard !components.contains(where: { $0 == ".." }) else {
            throw MapAcquisitionError.unsafeArchivePath(path)
        }

        guard components.first?.contains(":") != true else {
            throw MapAcquisitionError.unsafeArchivePath(path)
        }
    }
}

/// Uses the macOS archive tools only after every archive entry has been
/// checked. Networking is still performed exclusively by Foundation.
struct SystemZIPArchiveExtractor: MapPackageArchiveExtractor, Sendable {
    private let pathValidator = SafeArchivePathValidator()

    func extract(archiveURL: URL, to extractionDirectory: URL) throws {
        let fileManager = FileManager.default
        try fileManager.createDirectory(
            at: extractionDirectory,
            withIntermediateDirectories: true
        )

        guard try fileManager.contentsOfDirectory(atPath: extractionDirectory.path).isEmpty else {
            throw MapAcquisitionError.workspaceFailed("The extraction directory is not empty.")
        }

        let entries = try archiveEntries(archiveURL: archiveURL)
        for entry in entries {
            try pathValidator.validate(entry)
        }
        // One long listing serves both checks made before anything is extracted.
        let listing = try zipInfo(["-Z", archiveURL.path])
        try Self.rejectSymbolicLinkEntries(listing: listing)
        try Self.rejectOversizedArchive(
            listing: listing,
            entryCount: entries.count,
            availableBytes: MacStorageCheck.availableBytes(at: extractionDirectory)
        )

        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
        process.arguments = ["-x", "-k", archiveURL.path, extractionDirectory.path]
        let errorPipe = Pipe()
        process.standardError = errorPipe

        do {
            try process.run()
        } catch {
            throw MapAcquisitionError.extractionFailed("The ZIP extractor could not be started.")
        }

        // Drain the pipe before waiting: a full pipe buffer would block the tool forever.
        let errorOutput = errorPipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            let message = String(
                data: errorOutput,
                encoding: .utf8
            )?.trimmingCharacters(in: .whitespacesAndNewlines)
            if message?.localizedCaseInsensitiveContains("No space left on device") == true {
                throw MapAcquisitionError.insufficientMacStorage(requiredBytes: nil)
            }
            throw MapAcquisitionError.extractionFailed(
                message.flatMap { $0.isEmpty ? nil : $0 }
                    ?? "The ZIP archive could not be extracted."
            )
        }
    }

    private func archiveEntries(archiveURL: URL) throws -> [String] {
        try zipInfo(["-Z1", archiveURL.path])
    }

    /// `unzip -Z` lists one `ls -l` style line per entry; a symbolic link's
    /// mode starts with `l`. Map packages never need links, so any is refused.
    static func rejectSymbolicLinkEntries(listing: [String]) throws {
        if let link = listing.first(where: { $0.hasPrefix("l") }) {
            throw MapAcquisitionError.unsafeArchivePath(link)
        }
    }

    /// The most a provider archive may expand to. A map image is at most
    /// 4 GiB - 1 byte (one FAT32 file); twice that leaves room for the map,
    /// a separate contour image and the small files providers add.
    static let maximumUncompressedBytes: UInt64 = 2 * CustomMapSourceAcquirer.maximumMapFileBytes

    /// The total uncompressed size the archive declares, from the `unzip -Z`
    /// listing: the sum of its entry lines, or the listing's own total line if
    /// that is larger. nil when neither an entry line nor the total line can
    /// be read.
    ///
    /// An entry line is `<mode> <version> <system> <uncompressed bytes> ...`,
    /// for example `-rw-r--r--  3.0 unx  271908864 bx defN 26-May-03 10:00
    /// gmapsupp.img`; the total line is `2 files, 271909000 bytes
    /// uncompressed, 245525701 bytes compressed:  9.7%`.
    static func declaredUncompressedBytes(listing: [String]) -> UInt64? {
        var total: UInt64 = 0
        var parsedEntries = 0
        var listedTotal: UInt64?
        for line in listing {
            let fields = line.split(whereSeparator: { $0 == " " || $0 == "\t" })
            if fields.count >= 5, (fields[1] == "file," || fields[1] == "files,"),
               fields[3] == "bytes", fields[4].hasPrefix("uncompressed"),
               let bytes = UInt64(fields[2]) {
                listedTotal = max(listedTotal ?? 0, bytes)
                continue
            }
            guard fields.count >= 5,
                  fields[1].contains("."),
                  fields[1].allSatisfy({ $0.isASCII && ($0.isNumber || $0 == ".") }),
                  fields[3].allSatisfy({ $0.isASCII && $0.isNumber }),
                  let bytes = UInt64(fields[3]) else {
                continue
            }
            parsedEntries += 1
            let sum = total.addingReportingOverflow(bytes)
            total = sum.overflow ? UInt64.max : sum.partialValue
        }
        guard parsedEntries > 0 else { return listedTotal }
        return max(total, listedTotal ?? 0)
    }

    /// Refuses, before extraction, an archive that declares more uncompressed
    /// data than a map package can hold or than the Mac's volume has free. An
    /// archive whose listing cannot be read is refused as well.
    static func rejectOversizedArchive(
        listing: [String],
        entryCount: Int,
        availableBytes: UInt64?
    ) throws {
        guard entryCount > 0 else { return }
        guard let declared = declaredUncompressedBytes(listing: listing) else {
            throw MapAcquisitionError.extractionFailed("The ZIP archive could not be inspected.")
        }
        guard declared <= maximumUncompressedBytes else {
            throw MapAcquisitionError.invalidPackage(
                "The archive expands to more data than a map package can hold."
            )
        }
        if let availableBytes, declared > availableBytes {
            throw MapAcquisitionError.insufficientMacStorage(requiredBytes: declared)
        }
    }

    private func zipInfo(_ arguments: [String]) throws -> [String] {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/unzip")
        process.arguments = arguments
        let outputPipe = Pipe()
        process.standardOutput = outputPipe
        // Unread stderr must not fill a pipe and block the inspector.
        process.standardError = FileHandle.nullDevice

        do {
            try process.run()
        } catch {
            throw MapAcquisitionError.extractionFailed("The ZIP inspector could not be started.")
        }

        // Drain the pipe before waiting: listings can exceed the pipe buffer.
        let output = outputPipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else {
            throw MapAcquisitionError.extractionFailed("The ZIP archive could not be inspected.")
        }

        return String(decoding: output, as: UTF8.self)
            .split(whereSeparator: \.isNewline)
            .map(String.init)
    }
}

struct MapAcquisitionWorkspace: Sendable {
    private static let ownerFilename = ".terento-owner"
    /// Prefix of in-flight download files in the temporary directory.
    static let temporaryDownloadPrefix = "terento-map-download-"

    /// Removes download files left in the temporary directory by a crash or
    /// forced quit. Only Terento's own prefix is considered, and files touched
    /// within the last hour are kept.
    @discardableResult
    static func scavengeStaleTemporaryDownloads(
        directory: URL = FileManager.default.temporaryDirectory,
        olderThan age: TimeInterval = 60 * 60,
        now: Date = Date()
    ) -> Int {
        let fileManager = FileManager.default
        guard let entries = try? fileManager.contentsOfDirectory(
            at: directory,
            includingPropertiesForKeys: [.isRegularFileKey, .isSymbolicLinkKey, .contentModificationDateKey],
            options: [.skipsHiddenFiles]
        ) else {
            return 0
        }
        var removed = 0
        for entry in entries where entry.lastPathComponent.hasPrefix(temporaryDownloadPrefix) {
            guard let values = try? entry.resourceValues(
                      forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .contentModificationDateKey]),
                  values.isRegularFile == true,
                  values.isSymbolicLink != true,
                  let modifiedAt = values.contentModificationDate,
                  now.timeIntervalSince(modifiedAt) > age else {
                continue
            }
            if (try? fileManager.removeItem(at: entry)) != nil {
                removed += 1
            }
        }
        return removed
    }
    private static let logger = Logger(
        subsystem: "app.terento.native-connectivity-poc",
        category: "MapAcquisition"
    )

    let rootURL: URL
    let downloadURL: URL
    let customIMGURL: URL
    let extractionURL: URL

    init(rootURL: URL) throws {
        self.rootURL = rootURL
        self.downloadURL = rootURL.appendingPathComponent("package.download")
        self.customIMGURL = rootURL.appendingPathComponent("custom-map.img")
        self.extractionURL = rootURL.appendingPathComponent("extracted", isDirectory: true)

        do {
            try FileManager.default.createDirectory(
                at: rootURL,
                withIntermediateDirectories: true
            )
            try Data(String(ProcessInfo.processInfo.processIdentifier).utf8)
                .write(to: rootURL.appendingPathComponent(Self.ownerFilename), options: .atomic)
        } catch {
            throw MapAcquisitionError.workspaceFailed(error.localizedDescription)
        }
    }

    static func make() throws -> MapAcquisitionWorkspace {
        guard let cachesURL = FileManager.default.urls(
            for: .cachesDirectory,
            in: .userDomainMask
        ).first else {
            throw MapAcquisitionError.workspaceFailed("The macOS cache directory is unavailable.")
        }

        let rootURL = cachesURL
            .appendingPathComponent("Terento", isDirectory: true)
            .appendingPathComponent("MapAcquisitions", isDirectory: true)
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        return try MapAcquisitionWorkspace(rootURL: rootURL)
    }

    @discardableResult
    static func scavengeStale(
        rootURL: URL? = nil,
        olderThan age: TimeInterval = 24 * 60 * 60,
        now: Date = Date(),
        keeping keptWorkspaces: Set<String> = []
    ) -> Int {
        let rootURL = rootURL ?? defaultRootURL()
        let fileManager = FileManager.default
        guard let entries = try? fileManager.contentsOfDirectory(
            at: rootURL,
            includingPropertiesForKeys: [.isDirectoryKey, .isSymbolicLinkKey, .contentModificationDateKey],
            options: [.skipsHiddenFiles]
        ) else {
            return 0
        }

        var removedCount = 0
        for entry in entries {
            guard UUID(uuidString: entry.lastPathComponent) != nil,
                  !keptWorkspaces.contains(entry.lastPathComponent),
                  let values = try? entry.resourceValues(
                      forKeys: [.isDirectoryKey, .isSymbolicLinkKey, .contentModificationDateKey]
                  ),
                  values.isDirectory == true,
                  values.isSymbolicLink != true,
                  let modifiedAt = values.contentModificationDate,
                  now.timeIntervalSince(modifiedAt) > age,
                  !isOwnedByLiveProcess(entry) else {
                continue
            }

            do {
                try remove(rootURL: entry)
                removedCount += 1
            } catch {
                // A scavenger failure must not affect startup or an active install.
            }
        }
        return removedCount
    }

    func cleanup() throws {
        try Self.remove(rootURL: rootURL)
    }

    static func cleanup(rootURL: URL) throws {
        try remove(rootURL: rootURL)
    }

    static func defaultRootURL() -> URL {
        let cachesURL = FileManager.default.urls(
            for: .cachesDirectory,
            in: .userDomainMask
        ).first ?? FileManager.default.temporaryDirectory

        return cachesURL
            .appendingPathComponent("Terento", isDirectory: true)
            .appendingPathComponent("MapAcquisitions", isDirectory: true)
    }

    private static func remove(rootURL: URL) throws {
        guard FileManager.default.fileExists(atPath: rootURL.path) else {
            return
        }

        do {
            try FileManager.default.removeItem(at: rootURL)
        } catch {
            logger.error("Could not remove acquisition workspace: \(error.localizedDescription, privacy: .private)")
            throw MapAcquisitionError.workspaceFailed(error.localizedDescription)
        }
    }

    private static func isOwnedByLiveProcess(_ rootURL: URL) -> Bool {
        let ownerURL = rootURL.appendingPathComponent(ownerFilename)
        guard FileManager.default.fileExists(atPath: ownerURL.path) else { return false }
        guard let data = try? Data(contentsOf: ownerURL),
              let pid = Int32(String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)),
              pid > 0 else { return true } // Ambiguous ownership is retained.
        return Darwin.kill(pid, 0) == 0 || errno != ESRCH
    }
}

struct ValidatedMapArtifact: Equatable, Sendable {
    let artifactID: String
    let artifactKind: MapArtifactKind
    let sourceKind: MapSourceKind
    let provider: String
    let region: String
    let canonicalRegion: String
    let rawRelease: String
    let version: MapVersion
    let localIMGURL: URL
    let workspaceRootURL: URL?
    let installSizeBytes: UInt64
    let sha256: String
    let sourcePackageURL: URL
    let catalogPackageID: String
    let targetFilename: String
    let downloadSizeBytes: UInt64
    let catalogDownloadSizeBytes: UInt64?
    let downloadSizeMatchesCatalog: Bool
    let packageFormat: MapPackageFormat

    init(
        artifactID: String? = nil,
        artifactKind: MapArtifactKind = .main,
        provider: String,
        region: String,
        canonicalRegion: String,
        rawRelease: String,
        version: MapVersion,
        localIMGURL: URL,
        workspaceRootURL: URL? = nil,
        installSizeBytes: UInt64,
        sha256: String,
        sourcePackageURL: URL,
        catalogPackageID: String,
        targetFilename: String,
        downloadSizeBytes: UInt64,
        catalogDownloadSizeBytes: UInt64?,
        downloadSizeMatchesCatalog: Bool,
        packageFormat: MapPackageFormat,
        sourceKind: MapSourceKind = .provider
    ) {
        self.artifactID = artifactID ?? catalogPackageID
        self.artifactKind = artifactKind
        self.sourceKind = sourceKind
        self.provider = provider
        self.region = region
        self.canonicalRegion = canonicalRegion
        self.rawRelease = rawRelease
        self.version = version
        self.localIMGURL = localIMGURL
        self.workspaceRootURL = workspaceRootURL
        self.installSizeBytes = installSizeBytes
        self.sha256 = sha256
        self.sourcePackageURL = sourcePackageURL
        self.catalogPackageID = catalogPackageID
        self.targetFilename = targetFilename
        self.downloadSizeBytes = downloadSizeBytes
        self.catalogDownloadSizeBytes = catalogDownloadSizeBytes
        self.downloadSizeMatchesCatalog = downloadSizeMatchesCatalog
        self.packageFormat = packageFormat
    }

    /// Bridge to the provider-neutral lifecycle seam. The legacy fields stay
    /// available for the current FZK write coordinator while later sources
    /// can hand the same neutral artifact shape to the shared pipeline.
    var mapArtifact: MapArtifact {
        MapArtifact(
            id: artifactID,
            source: sourceKind,
            kind: artifactKind,
            required: artifactKind == .main,
            providerId: provider,
            providerRegionId: region,
            canonicalRegionId: canonicalRegion,
            version: version,
            sourceURL: sourcePackageURL,
            localURL: localIMGURL,
            sizeBytes: installSizeBytes,
            downloadSizeBytes: downloadSizeBytes,
            checksum: sha256,
            validationState: .validated
        )
    }
}

struct CustomMapImportWarning: Identifiable, Equatable, Sendable {
    let filename: String
    let message: String

    var id: String { filename }
}

struct CustomMapImportRisk: Identifiable, Equatable, Sendable {
    let filename: String
    let message: String

    var id: String { filename }
}

struct CustomMapImportCandidate: Identifiable, Equatable, Sendable {
    let id: String
    let package: MapPackage
    let artifact: ValidatedMapArtifact
    let originalFilename: String
    let metadata: GarminIMGMetadata
    let workspaceRootURL: URL

    var sizeBytes: UInt64 { artifact.installSizeBytes }
}

/// Prepares a user-selected raw IMG in a private cache workspace. The file is
/// never executed, uploaded, or treated as an archive. Header parsing can
/// establish only that the file looks like a Garmin IMG; it cannot prove map
/// provenance, map quality, or that arbitrary embedded bytes are malware-free.
struct CustomMapSourceAcquirer: Sendable {
    private static let customProviderID = "custom"
    private static let fallbackVersion = MapVersion(year: 2000, month: 1)!
    /// FAT32, used by Garmin watch storage, holds files up to 4 GiB - 1 byte.
    static let maximumMapFileBytes: UInt64 = 4_294_967_295

    /// A file of exactly `maximumMapFileBytes` fits; one byte more does not.
    static func fitsOnWatch(fileBytes: UInt64) -> Bool { fileBytes <= maximumMapFileBytes }
    private let workspaceFactory: @Sendable () throws -> MapAcquisitionWorkspace

    init(
        workspaceFactory: @escaping @Sendable () throws -> MapAcquisitionWorkspace = {
            try MapAcquisitionWorkspace.make()
        }
    ) {
        self.workspaceFactory = workspaceFactory
    }

    func prepare(fileURL: URL) throws -> CustomMapImportCandidate {
        let didStartSecurityScopedAccess = fileURL.startAccessingSecurityScopedResource()
        defer {
            if didStartSecurityScopedAccess {
                fileURL.stopAccessingSecurityScopedResource()
            }
        }

        try validateInputFile(fileURL)
        let workspace = try workspaceFactory()
        var keepWorkspace = false
        defer {
            if !keepWorkspace {
                try? workspace.cleanup()
            }
        }

        do {
            try FileManager.default.copyItem(
                at: fileURL,
                to: workspace.customIMGURL
            )
            let validated = try MapSourceValidator().validateCustom(
                fileURL: workspace.customIMGURL
            )
            let package = try makePackage(
                validated: validated
            )
            let artifact = try makeArtifact(
                package: package,
                originalFileURL: fileURL,
                validated: validated,
                workspaceURL: workspace.customIMGURL
            )
            let candidate = CustomMapImportCandidate(
                id: package.id,
                package: package,
                artifact: artifact,
                originalFilename: fileURL.lastPathComponent,
                metadata: validated.metadata,
                workspaceRootURL: workspace.rootURL
            )
            keepWorkspace = true
            return candidate
        } catch let error as MapAcquisitionError {
            throw error
        } catch let error as MapSourceValidationError {
            if error == .invalidIMG {
                throw MapAcquisitionError.customMapNotConfirmed(
                    "Terento could not confirm that \(fileURL.lastPathComponent) is a Garmin map image. No file was prepared for installation."
                )
            }
            throw MapAcquisitionError.invalidPackage(
                "The selected IMG could not be safely checked."
            )
        } catch {
            throw MapAcquisitionError.invalidPackage(
                "The selected IMG could not be safely prepared."
            )
        }
    }

    /// Re-checks the cached copy immediately before preflight. This protects
    /// the install path from a time-of-check/time-of-use change in the local
    /// workspace and returns the already validated artifact only when its
    /// content is still identical.
    func revalidate(_ candidate: CustomMapImportCandidate) throws -> ValidatedMapArtifact {
        try validateInputFile(candidate.artifact.localIMGURL)
        do {
            let validated = try MapSourceValidator().validateCustom(
                fileURL: candidate.artifact.localIMGURL
            )
            guard validated.sizeBytes == candidate.artifact.installSizeBytes else {
                throw MapAcquisitionError.invalidPackage(
                    "The selected custom map changed after it was checked."
                )
            }
            guard validated.sha256.caseInsensitiveCompare(candidate.artifact.sha256) == .orderedSame else {
                throw MapAcquisitionError.invalidPackage(
                    "The selected custom map changed after it was checked."
                )
            }
            return candidate.artifact
        } catch is MapSourceValidationError {
            throw MapAcquisitionError.invalidPackage(
                "The selected custom map is no longer readable or valid."
            )
        }
    }

    private func validateInputFile(_ fileURL: URL) throws {
        guard fileURL.isFileURL,
              fileURL.pathExtension.caseInsensitiveCompare("img") == .orderedSame else {
            throw MapAcquisitionError.invalidPackage(
                "Choose a raw Garmin .img map file. Installer packages and archives are not accepted here."
            )
        }

        let values: URLResourceValues
        do {
            values = try fileURL.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey])
        } catch {
            throw MapAcquisitionError.invalidPackage(
                "The selected file could not be inspected safely."
            )
        }

        guard values.isRegularFile == true,
              values.isSymbolicLink != true,
              FileManager.default.isReadableFile(atPath: fileURL.path) else {
            throw MapAcquisitionError.invalidPackage(
                "The selected file is not a readable regular file."
            )
        }
        // Checked before copying: such a file can never be written to the watch.
        if let size = values.fileSize, !Self.fitsOnWatch(fileBytes: UInt64(size)) {
            throw MapAcquisitionError.customMapTooLarge(filename: fileURL.lastPathComponent)
        }
    }

    private func makePackage(
        validated: ValidatedMapSource
    ) throws -> MapPackage {
        let contentToken = String(validated.sha256.prefix(24))
        let regionToken = "img_\(contentToken)"
        let packageID = "custom-\(contentToken)"
        let version = validated.metadata.version ?? Self.fallbackVersion
        let artifactID = "\(packageID)-main"

        return MapPackage(
            id: packageID,
            providerId: Self.customProviderID,
            regionId: regionToken,
            name: "Custom map",
            version: version,
            sizeBytes: validated.sizeBytes,
            sourceURL: nil,
            releaseDate: validated.metadata.rawVersion,
            identifier: validated.sha256,
            downloadSizeBytes: validated.sizeBytes,
            installSizeBytes: validated.sizeBytes,
            providerRegionId: regionToken,
            canonicalRegionId: regionToken,
            regionKind: .custom,
            releaseMetadata: validated.metadata.rawVersion.map {
                MapReleaseMetadata(
                    releaseId: $0,
                    versionLabel: $0,
                    generatedAt: nil,
                    sourceUpdatedAt: nil
                )
            },
            artifacts: [
                MapArtifact(
                    id: artifactID,
                    source: .custom,
                    kind: .main,
                    required: true,
                    providerId: Self.customProviderID,
                    providerRegionId: regionToken,
                    canonicalRegionId: regionToken,
                    version: version,
                    sourceURL: nil,
                    localURL: nil,
                    sizeBytes: validated.sizeBytes,
                    checksum: validated.sha256,
                    validationState: .validated
                )
            ],
            sourceKind: .custom
        )
    }

    private func makeArtifact(
        package: MapPackage,
        originalFileURL: URL,
        validated: ValidatedMapSource,
        workspaceURL: URL
    ) throws -> ValidatedMapArtifact {
        let targetFilename = try TerentoManagedFilenameGenerator().filename(
            providerId: package.providerId,
            regionId: package.canonicalRegionId
        )
        return ValidatedMapArtifact(
            provider: Self.customProviderID,
            region: package.regionId,
            canonicalRegion: package.canonicalRegionId,
            rawRelease: validated.metadata.rawVersion ?? "",
            version: package.version,
            localIMGURL: workspaceURL,
            workspaceRootURL: workspaceURL.deletingLastPathComponent(),
            installSizeBytes: validated.sizeBytes,
            sha256: validated.sha256,
            sourcePackageURL: originalFileURL,
            catalogPackageID: package.id,
            targetFilename: targetFilename,
            downloadSizeBytes: validated.sizeBytes,
            catalogDownloadSizeBytes: nil,
            downloadSizeMatchesCatalog: true,
            packageFormat: .rawIMG,
            sourceKind: .custom
        )
    }
}

struct MapPackageAcquirer: Sendable {
    private let downloadClient: any MapPackageDownloadClient
    private let providerHealthChecker: any MapProviderHealthChecking
    private let archiveExtractor: any MapPackageArchiveExtractor
    private let workspaceFactory: @Sendable () throws -> MapAcquisitionWorkspace
    private let parser = GarminIMGMetadataParser()
    private let availabilityCheck: (@Sendable (MapPackage) async throws -> Void)?

    init(
        availabilityCheck: (@Sendable (MapPackage) async throws -> Void)? = nil,
        downloadClient: any MapPackageDownloadClient = FoundationMapPackageDownloadClient(),
        providerHealthChecker: any MapProviderHealthChecking = NoopMapProviderHealthChecker(),
        archiveExtractor: any MapPackageArchiveExtractor = SystemZIPArchiveExtractor(),
        workspaceFactory: @escaping @Sendable () throws -> MapAcquisitionWorkspace = {
            try MapAcquisitionWorkspace.make()
        }
    ) {
        self.availabilityCheck = availabilityCheck
        self.downloadClient = downloadClient
        self.providerHealthChecker = providerHealthChecker
        self.archiveExtractor = archiveExtractor
        self.workspaceFactory = workspaceFactory
    }

    func acquire(
        package: MapPackage,
        artifact selectedArtifact: MapArtifact? = nil,
        canonicalRegion: String? = nil,
        workspace requestedWorkspace: MapAcquisitionWorkspace? = nil,
        onDownloadStart: (@Sendable () async -> Void)? = nil,
        onStateChange: (@Sendable (MapAcquisitionState) -> Void)? = nil,
        onDownloadProgress: (@Sendable (MapDownloadProgress) -> Void)? = nil,
        onValidationProgress: (@Sendable (Double) -> Void)? = nil
    ) async throws -> ValidatedMapArtifact {
        state(.resolvingPackage, onStateChange)
        let acquisitionPackage = selectedArtifact.map {
            package.acquisitionPackage(for: $0)
        } ?? package
        do {
            try MapPackageAcquisitionPolicyResolver().validate(package: acquisitionPackage)
        } catch let error as MapAcquisitionPolicyError {
            onStateChange?(.failed)
            throw MapAcquisitionError.acquisitionWithheld(error.availability)
        }

        guard !package.requiredMainArtifactUnavailable else {
            throw MapAcquisitionError.acquisitionWithheld(.blocked(
                provider: MapProviderDisplay.downloadName(package.providerId), reason: "PACKAGE_UNAVAILABLE"))
        }
        let availability = MapPackageAcquisitionPolicyResolver().availability(for: package)
        guard availability == .available else {
            throw MapAcquisitionError.acquisitionWithheld(availability)
        }
        try await availabilityCheck?(package)

        if MapIdentity.normalizeProvider(acquisitionPackage.providerId) == "bbbike",
           BBBikeProviderAdapter().expectedIMGIdentity(for: acquisitionPackage) == nil {
            throw MapAcquisitionError.invalidPackage("The BBBike source proof is incomplete. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(acquisitionPackage.providerId) == "osmapa",
           OSMapaProviderAdapter().expectedIMGIdentity(for: acquisitionPackage) == nil {
            throw MapAcquisitionError.invalidPackage("The OSMapaPL source proof is incomplete. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(acquisitionPackage.providerId) == "luckymaps",
           LuckyMapsProviderAdapter().expectedIMGIdentity(for: acquisitionPackage) == nil {
            throw MapAcquisitionError.invalidPackage("The Lucky Maps source proof is incomplete. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(acquisitionPackage.providerId) == "openfietsmap",
           OpenFietsMapProviderAdapter().expectedIMGIdentity(for: acquisitionPackage) == nil {
            throw MapAcquisitionError.invalidPackage("The OpenFietsMap source proof is incomplete. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(acquisitionPackage.providerId) == "tmz",
           TMZProviderAdapter().expectedIMGIdentity(for: acquisitionPackage) == nil {
            throw MapAcquisitionError.invalidPackage("The T-MZ source proof is incomplete. Refresh the catalog.")
        }
        let acquisitionWorkspace: MapAcquisitionWorkspace
        do {
            if let suppliedWorkspace = requestedWorkspace {
                acquisitionWorkspace = suppliedWorkspace
            } else {
                acquisitionWorkspace = try workspaceFactory()
            }
        } catch let error as MapAcquisitionError {
            onStateChange?(.failed)
            throw error
        } catch {
            onStateChange?(.failed)
            throw MapAcquisitionError.workspaceFailed(error.localizedDescription)
        }

        var handedOff = false
        defer { if !handedOff { try? acquisitionWorkspace.cleanup() } }
        do {
            let artifact = try await acquireInWorkspace(
                package: acquisitionPackage,
                artifact: selectedArtifact,
                canonicalRegion: canonicalRegion,
                workspace: acquisitionWorkspace,
                onDownloadStart: onDownloadStart,
                onStateChange: onStateChange,
                onDownloadProgress: onDownloadProgress,
                onValidationProgress: onValidationProgress
            )
            handedOff = true
            return artifact
        } catch {
            onStateChange?(.failed)
            throw error
        }
    }

    private func acquireInWorkspace(
        package: MapPackage,
        artifact selectedArtifact: MapArtifact?,
        canonicalRegion: String?,
        workspace: MapAcquisitionWorkspace,
        onDownloadStart: (@Sendable () async -> Void)?,
        onStateChange: (@Sendable (MapAcquisitionState) -> Void)?,
        onDownloadProgress: (@Sendable (MapDownloadProgress) -> Void)?,
        onValidationProgress: (@Sendable (Double) -> Void)?
    ) async throws -> ValidatedMapArtifact {
        guard let sourceURL = selectedArtifact?.sourceURL ?? package.downloadURL else {
            throw MapAcquisitionError.downloadFailed("The catalog package has no source URL.")
        }

        try Task.checkCancellation()
        await onDownloadStart?()
        state(.downloading, onStateChange)
        let response: MapPackageDownloadResponse
        do {
            response = try await downloadClient.download(
                package: package,
                onProgress: { progress in
                    let totalBytes = progress.totalBytes > 0
                        ? progress.totalBytes
                        : selectedArtifact?.downloadSizeBytes
                            ?? package.expectedDownloadSizeBytes
                            ?? 0
                    onDownloadProgress?(MapDownloadProgress(
                        bytesDownloaded: progress.bytesDownloaded,
                        totalBytes: totalBytes,
                        bytesPerSecond: progress.bytesPerSecond
                    ))
                }
            )
        } catch let error as URLError {
            if error.code == .cancelled { throw CancellationError() }
            throw MapAcquisitionError.providerConnectionFailed(providerId: package.providerId, code: error.code)
        } catch is CancellationError {
            throw CancellationError()
        } catch let error as MapAcquisitionError {
            throw await providerAwareDownloadError(error, package: package)
        } catch {
            throw await providerAwareDownloadError(
                .downloadFailed(error.localizedDescription),
                package: package
            )
        }

        defer {
            if response.temporaryFileURL.standardizedFileURL
                != workspace.downloadURL.standardizedFileURL {
                KeptDownloadStore.removeDownloadFile(response.temporaryFileURL)
            }
        }

        guard (200...299).contains(response.statusCode) else {
            throw MapAcquisitionError.providerUnavailable(
                providerId: package.providerId, statusCode: response.statusCode
            )
        }

        state(.validatingDownload, onStateChange)
        let fileManager = FileManager.default
        guard fileManager.isReadableFile(atPath: response.temporaryFileURL.path) else {
            throw MapAcquisitionError.downloadIncomplete(
                expected: selectedArtifact?.downloadSizeBytes ?? package.expectedDownloadSizeBytes,
                actual: 0
            )
        }

        do {
            try fileManager.copyItem(at: response.temporaryFileURL, to: workspace.downloadURL)
        } catch {
            if MacStorageCheck.isOutOfSpace(error) {
                let size = (try? fileSize(of: response.temporaryFileURL)).map(MacStorageCheck.requiredBytes(forDownloadBytes:))
                throw MapAcquisitionError.insufficientMacStorage(requiredBytes: size)
            }
            throw MapAcquisitionError.downloadFailed("The downloaded file could not be stored safely.")
        }

        let downloadSize = try fileSize(of: workspace.downloadURL)
        guard downloadSize > 0 else {
            throw MapAcquisitionError.downloadIncomplete(
                expected: selectedArtifact?.downloadSizeBytes ?? package.expectedDownloadSizeBytes,
                actual: downloadSize
            )
        }

        let format = try MapPackageFormat.detect(fileURL: workspace.downloadURL)
        if MapIdentity.normalizeProvider(package.providerId) == "bbbike",
           (format != .zip || downloadSize != package.expectedDownloadSizeBytes) {
            throw MapAcquisitionError.invalidPackage("The BBBike package changed. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(package.providerId) == "osmapa",
           (format != .zip || downloadSize != package.expectedDownloadSizeBytes) {
            throw MapAcquisitionError.invalidPackage("The OSMapaPL package changed. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(package.providerId) == "luckymaps",
           (format != .rawIMG || downloadSize != package.expectedDownloadSizeBytes) {
            throw MapAcquisitionError.invalidPackage("The Lucky Maps file changed. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(package.providerId) == "openfietsmap",
           (format != .zip || downloadSize != package.expectedDownloadSizeBytes) {
            throw MapAcquisitionError.invalidPackage("The OpenFietsMap package changed. Refresh the catalog.")
        }
        if MapIdentity.normalizeProvider(package.providerId) == "tmz",
           (format != .zip || downloadSize != package.expectedDownloadSizeBytes) {
            throw MapAcquisitionError.invalidPackage("The T-MZ package changed. Refresh the catalog.")
        }
        let imgURL: URL
        switch format {
        case .rawIMG:
            imgURL = workspace.downloadURL
        case .zip:
            state(.extracting, onStateChange)
            if let proof = package.mainArtifact?.sourceProof, MapIdentity.normalizeProvider(package.providerId) == "bbbike" {
                try BBBikeArchiveSafety.validate(archiveURL: workspace.downloadURL,
                    expectedPayloadPath: proof.payloadPath, expectedIMGBytes: proof.installSizeBytes)
            }
            if MapIdentity.normalizeProvider(package.providerId) == "osmapa" {
                guard let proof = package.mainArtifact?.osmapaSourceProof else {
                    throw MapAcquisitionError.invalidPackage("The OSMapaPL source proof is incomplete. Refresh the catalog.")
                }
                do {
                    try OSMapaArchiveSafety.validate(archiveURL: workspace.downloadURL, proof: proof)
                } catch {
                    throw MapAcquisitionError.invalidPackage("The OSMapaPL package changed. Refresh the catalog.")
                }
            }
            if MapIdentity.normalizeProvider(package.providerId) == "openfietsmap" {
                guard let proof = package.mainArtifact?.openFietsMapSourceProof else {
                    throw MapAcquisitionError.invalidPackage("The OpenFietsMap source proof is incomplete. Refresh the catalog.")
                }
                do {
                    try OpenFietsMapArchiveSafety.validate(archiveURL: workspace.downloadURL, proof: proof)
                } catch {
                    throw MapAcquisitionError.invalidPackage("The OpenFietsMap package changed. Refresh the catalog.")
                }
            }
            if MapIdentity.normalizeProvider(package.providerId) == "tmz" {
                guard let proof = package.mainArtifact?.tmzSourceProof else {
                    throw MapAcquisitionError.invalidPackage("The T-MZ source proof is incomplete. Refresh the catalog.")
                }
                do {
                    try OpenFietsMapArchiveSafety.validate(archiveURL: workspace.downloadURL, proof: proof)
                } catch {
                    throw MapAcquisitionError.invalidPackage("The T-MZ package changed. Refresh the catalog.")
                }
            }
            try archiveExtractor.extract(
                archiveURL: workspace.downloadURL,
                to: workspace.extractionURL
            )
            try validateExtractedTree(at: workspace.extractionURL)
            state(.inspectingIMG, onStateChange)
            imgURL = try locateIMG(
                in: workspace.extractionURL,
                expectedPackage: package
            )
        }

        state(.validatingIdentity, onStateChange)
        let metadata: GarminIMGMetadata
        if MapIdentity.normalizeProvider(package.providerId) == "bbbike",
           let context = BBBikeMapMetadata(package: package),
           let value = BBBikeIMGMetadata.metadata(try MapPackageFormat.readPrefix(from: imgURL, maxLength: GarminIMGMetadataParser.prefixLength), context: context, version: package.version) {
            metadata = value
        } else if MapIdentity.normalizeProvider(package.providerId) == "luckymaps" {
            // The header names only the file stem; the reviewed proof supplies the provider.
            guard let artifact = selectedArtifact ?? package.mainArtifact,
                  let value = LuckyMapsIMGMetadata.metadata(
                    try MapPackageFormat.readPrefix(from: imgURL, maxLength: GarminIMGMetadataParser.prefixLength),
                    regionId: package.canonicalRegionId, kind: artifact.kind),
                  value.identifier == (artifact.kind == .main ? package.providerRegionId : package.providerRegionId + "-ct")
            else {
                throw MapAcquisitionError.invalidPackage("The Lucky Maps file changed. Refresh the catalog.")
            }
            metadata = value
        } else {
            metadata = try self.metadata(for: imgURL)
        }
        guard let expectedIdentity = package.identity else {
            throw MapAcquisitionError.invalidPackage(
                "The catalog package does not contain a valid provider and region identity."
            )
        }

        guard let actualIdentity = metadataIdentity(metadata),
              MapIdentityMatcher.matches(
                  actual: actualIdentity,
                  expected: expectedIdentity,
                  providerRegionId: package.providerRegionId,
                  identifier: package.identifier
              ) else {
            throw MapAcquisitionError.sourceIdentityMismatch(
                expected: expectedIdentity,
                actual: metadataIdentity(metadata)
            )
        }

        let isContourArtifact = package.artifacts.count == 1
            && package.artifacts.first?.kind == .contours
        guard metadata.version == package.version
            || (isContourArtifact && metadata.version == nil) else {
            throw MapAcquisitionError.sourceVersionMismatch(
                expected: package.version,
                actual: metadata.version
            )
        }

        state(.hashing, onStateChange)
        let validatedSource: ValidatedMapSource
        do {
            validatedSource = try MapSourceValidator().validate(
                fileURL: imgURL,
                expectedPackage: package,
                onProgress: onValidationProgress
            )
        } catch MapSourceValidationError.identityMismatch {
            throw MapAcquisitionError.sourceIdentityMismatch(
                expected: expectedIdentity,
                actual: metadataIdentity(metadata)
            )
        } catch MapSourceValidationError.versionMismatch {
            throw MapAcquisitionError.sourceVersionMismatch(
                expected: package.version,
                actual: metadata.version
            )
        } catch {
            throw MapAcquisitionError.invalidPackage("The Garmin IMG failed source validation.")
        }

        let targetFilename: String
        do {
            targetFilename = try TerentoManagedFilenameGenerator().filename(
                providerId: package.providerId,
                regionId: package.canonicalRegionId,
                artifactKind: selectedArtifact?.kind ?? .main
            )
        } catch {
            throw MapAcquisitionError.invalidPackage("The managed target filename could not be generated.")
        }

        let artifact = ValidatedMapArtifact(
            artifactID: selectedArtifact?.id ?? package.mainArtifact?.id,
            artifactKind: selectedArtifact?.kind ?? .main,
            provider: expectedIdentity.provider,
            region: expectedIdentity.region,
            canonicalRegion: canonicalRegion ?? canonicalRegionName(for: package),
            rawRelease: validatedSource.metadata.rawVersion ?? "",
            version: validatedSource.metadata.version ?? package.version,
            localIMGURL: imgURL,
            workspaceRootURL: workspace.rootURL,
            installSizeBytes: validatedSource.sizeBytes,
            sha256: validatedSource.sha256,
            sourcePackageURL: sourceURL,
            catalogPackageID: package.id,
            targetFilename: targetFilename,
            downloadSizeBytes: downloadSize,
            catalogDownloadSizeBytes: selectedArtifact?.downloadSizeBytes
                ?? package.expectedDownloadSizeBytes,
            downloadSizeMatchesCatalog: (selectedArtifact?.downloadSizeBytes
                ?? package.expectedDownloadSizeBytes).map { $0 == downloadSize } ?? true,
            packageFormat: format
        )
        state(.validated, onStateChange)
        return artifact
    }

    private func locateIMG(
        in extractionDirectory: URL,
        expectedPackage: MapPackage
    ) throws -> URL {
        let fileManager = FileManager.default
        guard let enumerator = fileManager.enumerator(
            at: extractionDirectory,
            includingPropertiesForKeys: [.isRegularFileKey],
            options: [.skipsHiddenFiles]
        ) else {
            throw MapAcquisitionError.noIMGFound
        }

        var candidates: [(url: URL, metadata: GarminIMGMetadata)] = []
        for case let url as URL in enumerator {
            let values = try? url.resourceValues(forKeys: [.isRegularFileKey])
            guard values?.isRegularFile == true,
                  url.pathExtension.lowercased() == "img",
                  let metadata = try? self.metadata(for: url) else {
                continue
            }
            candidates.append((url, metadata))
        }

        guard !candidates.isEmpty else {
            throw MapAcquisitionError.noIMGFound
        }

        if MapIdentity.normalizeProvider(expectedPackage.providerId) == "bbbike" {
            guard candidates.count == 1, let proof = expectedPackage.mainArtifact?.sourceProof,
                  candidates[0].url.standardizedFileURL == extractionDirectory.appendingPathComponent(proof.payloadPath).standardizedFileURL else {
                throw MapAcquisitionError.ambiguousIMG
            }
            return candidates[0].url
        }
        if MapIdentity.normalizeProvider(expectedPackage.providerId) == "osmapa" {
            guard candidates.count == 1,
                  candidates[0].url.standardizedFileURL == extractionDirectory.appendingPathComponent("gmapsupp.img").standardizedFileURL else {
                throw MapAcquisitionError.ambiguousIMG
            }
        }
        if MapIdentity.normalizeProvider(expectedPackage.providerId) == "tmz" {
            // The archive also holds the search IMG; only the reviewed payload is ever returned.
            let payload = extractionDirectory.appendingPathComponent(TMZProviderAdapter.payloadPath).standardizedFileURL.path
            guard let match = candidates.first(where: { $0.url.standardizedFileURL.path == payload }) else {
                throw MapAcquisitionError.ambiguousIMG
            }
            candidates = [match]
        }
        if MapIdentity.normalizeProvider(expectedPackage.providerId) == "openfietsmap" {
            guard candidates.count == 1, let proof = expectedPackage.mainArtifact?.openFietsMapSourceProof,
                  candidates[0].url.standardizedFileURL.path
                    == extractionDirectory.appendingPathComponent(proof.payloadPath).standardizedFileURL.path else {
                throw MapAcquisitionError.ambiguousIMG
            }
        }
        let matching = candidates.filter { metadata in
            guard let expectedIdentity = expectedPackage.identity,
                  let actualIdentity = metadataIdentity(metadata.metadata) else {
                return false
            }
            return MapIdentityMatcher.matches(
                actual: actualIdentity,
                expected: expectedIdentity,
                providerRegionId: expectedPackage.providerRegionId,
                identifier: expectedPackage.identifier
            )
        }

        if matching.count == 1 {
            return matching[0].url
        }
        if matching.count > 1 {
            throw MapAcquisitionError.ambiguousIMG
        }

        let actualIdentity = metadataIdentity(candidates[0].metadata)
        if let expectedIdentity = expectedPackage.identity {
            throw MapAcquisitionError.sourceIdentityMismatch(
                expected: expectedIdentity,
                actual: actualIdentity
            )
        }
        throw MapAcquisitionError.noIMGFound
    }

    private func validateExtractedTree(at extractionDirectory: URL) throws {
        let fileManager = FileManager.default
        guard let enumerator = fileManager.enumerator(
            at: extractionDirectory,
            includingPropertiesForKeys: [.isSymbolicLinkKey]
        ) else {
            throw MapAcquisitionError.noIMGFound
        }

        let rootPath = extractionDirectory.standardizedFileURL.path
        for case let url as URL in enumerator {
            let standardizedPath = url.standardizedFileURL.path
            guard standardizedPath == rootPath
                || standardizedPath.hasPrefix(rootPath + "/") else {
                throw MapAcquisitionError.unsafeArchivePath(url.path)
            }

            let values = try? url.resourceValues(forKeys: [.isSymbolicLinkKey])
            if values?.isSymbolicLink == true {
                throw MapAcquisitionError.unsafeArchivePath(url.path)
            }
        }
    }

    private func metadata(for fileURL: URL) throws -> GarminIMGMetadata {
        let prefix = try MapPackageFormat.readPrefix(
            from: fileURL,
            maxLength: GarminIMGMetadataParser.prefixLength
        )
        guard let metadata = parser.parse(
            prefix,
            filename: fileURL.lastPathComponent
        ) else {
            throw MapAcquisitionError.invalidPackage("The IMG header could not be parsed.")
        }
        return metadata
    }

    private func metadataIdentity(_ metadata: GarminIMGMetadata) -> MapIdentity? {
        MapIdentity(provider: metadata.provider, region: metadata.region)
    }

    private func fileSize(of url: URL) throws -> UInt64 {
        do {
            let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
            guard let number = attributes[.size] as? NSNumber else {
                throw MapAcquisitionError.invalidPackage("The package size is unavailable.")
            }
            return number.uint64Value
        } catch let error as MapAcquisitionError {
            throw error
        } catch {
            throw MapAcquisitionError.invalidPackage("The package size is unavailable.")
        }
    }

    private func canonicalRegionName(for package: MapPackage) -> String {
        package.name
    }

    private func state(
        _ state: MapAcquisitionState,
        _ onStateChange: (@Sendable (MapAcquisitionState) -> Void)?
    ) {
        onStateChange?(state)
    }

    private func providerAwareDownloadError(
        _ error: MapAcquisitionError,
        package: MapPackage
    ) async -> MapAcquisitionError {
        guard shouldProbeProvider(for: error) else {
            return error
        }

        let probe = await providerHealthChecker.check(package: package)
        guard probe.isDown else {
            return error
        }
        return .providerUnavailable(
            providerId: package.providerId,
            statusCode: probe.statusCode
        )
    }

    private func shouldProbeProvider(for error: MapAcquisitionError) -> Bool {
        switch error {
        case .downloadFailed, .downloadIncomplete:
            return true
        case .acquisitionWithheld, .providerUnavailable, .providerConnectionFailed, .invalidPackage,
             .providerSourceUpdated, .extractionFailed, .unsupportedPackageFormat, .unsafeArchivePath,
             .sourceIdentityMismatch, .sourceVersionMismatch, .noIMGFound,
             .ambiguousIMG, .workspaceFailed, .untrustedSourceURL,
             .customMapNotConfirmed, .customMapTooLarge, .insufficientMacStorage:
            return false
        }
    }
}

extension BBBikeSourceProof {
    /// nil only for the exact reviewed source. Only a response that proves the
    /// provider replaced the file (412, or 200 with new validators) says so;
    /// errors, redirects and incomplete headers stay a generic rejection.
    func responseFailure(
        statusCode: Int, url: URL?, etag: String?, lastModified: String?, contentLength: Int64
    ) -> MapAcquisitionError? {
        if statusCode == 412 { return .providerSourceUpdated(providerId: "bbbike") }
        guard statusCode == 200, url == sourceURL else {
            return .invalidPackage("The BBBike source did not return the reviewed file.")
        }
        if etag == self.etag, lastModified == self.lastModified, contentLength == Int64(downloadSizeBytes) {
            return nil
        }
        guard etag != nil, lastModified != nil, contentLength > 0,
              etag != self.etag || lastModified != self.lastModified else {
            return .invalidPackage("The BBBike source did not return the reviewed file.")
        }
        return .providerSourceUpdated(providerId: "bbbike")
    }
}

/// Inspects the downloaded OSMapaPL ZIP before extraction: exactly the
/// reviewed bytes, one deflated `gmapsupp.img` at offset 0 whose size and
/// CRC-32 equal the catalog proof. The extractor then verifies the data
/// against that CRC. Nothing in the archive is executed.
enum OSMapaArchiveSafety {
    enum Failure: Error { case invalidArchive }

    static func validate(archiveURL: URL, proof: OSMapaSourceProof) throws {
        let handle = try FileHandle(forReadingFrom: archiveURL)
        defer { try? handle.close() }
        let size = try handle.seekToEnd()
        func require(_ condition: Bool) throws {
            guard condition else { throw Failure.invalidArchive }
        }
        func read(_ offset: UInt64, _ count: UInt64) throws -> [UInt8] {
            try require(count <= 65_557 && offset <= size && count <= size - offset)
            try handle.seek(toOffset: offset)
            let bytes = [UInt8](try handle.read(upToCount: Int(count)) ?? Data())
            try require(UInt64(bytes.count) == count)
            return bytes
        }
        func number(_ bytes: [UInt8], _ offset: Int, _ count: Int) throws -> UInt64 {
            try require(offset >= 0 && count <= 8 && offset <= bytes.count && count <= bytes.count - offset)
            return (0..<count).reduce(UInt64(0)) { $0 | UInt64(bytes[offset + $1]) << ($1 * 8) }
        }
        func requireExtraFields(_ extra: [UInt8]) throws {
            var cursor = 0
            while cursor < extra.count {
                let tag = try number(extra, cursor, 2)
                let length = Int(try number(extra, cursor + 2, 2))
                // No ZIP64 sizes and no strong encryption header.
                try require(tag != 0x0001 && tag != 0x9901 && cursor + 4 + length <= extra.count)
                cursor += 4 + length
            }
        }
        let name = Array("gmapsupp.img".utf8)
        try require(size == proof.downloadSizeBytes && size >= 22 + 46 + 30 + 2 * UInt64(name.count))
        let crc = UInt64(proof.crc32, radix: 16)
        try require(proof.crc32.count == 8 && crc != nil)
        let tail = try read(size - 22, 22)
        // One entry and no archive comment, so the end record is the last 22 bytes.
        try require(try number(tail, 0, 4) == 0x06054b50 && number(tail, 4, 4) == 0
            && number(tail, 8, 2) == 1 && number(tail, 10, 2) == 1 && number(tail, 20, 2) == 0)
        let centralSize = try number(tail, 12, 4)
        let centralOffset = try number(tail, 16, 4)
        try require(centralSize >= 46 + UInt64(name.count) && centralSize <= 46 + UInt64(name.count) + 256
            && centralOffset + centralSize == size - 22)
        let central = try read(centralOffset, centralSize)
        let flags = try number(central, 8, 2)
        let centralExtra = Int(try number(central, 30, 2))
        try require(try number(central, 0, 4) == 0x02014b50 && flags & 0x0041 == 0
            && number(central, 10, 2) == 8 && number(central, 16, 4) == crc
            && number(central, 24, 4) == proof.installSizeBytes && number(central, 28, 2) == UInt64(name.count)
            && number(central, 32, 2) == 0 && number(central, 34, 2) == 0 && number(central, 42, 4) == 0
            && 46 + name.count + centralExtra == central.count
            && Array(central[46..<(46 + name.count)]) == name)
        try requireExtraFields(Array(central[(46 + name.count)...]))
        let mode = try number(central, 38, 4) >> 16
        try require(mode & 0xf000 == 0 || mode & 0xf000 == 0x8000)
        let packed = try number(central, 20, 4)
        let local = try read(0, 30 + UInt64(name.count))
        try require(try number(local, 0, 4) == 0x04034b50 && number(local, 6, 2) == flags
            && number(local, 8, 2) == 8 && number(local, 26, 2) == UInt64(name.count)
            && Array(local[30...]) == name)
        let localExtra = try number(local, 28, 2)
        try require(localExtra <= 256)
        try requireExtraFields(try read(30 + UInt64(name.count), localExtra))
        if flags & 8 == 0 {
            try require(try number(local, 14, 4) == crc && number(local, 18, 4) == packed
                && number(local, 22, 4) == proof.installSizeBytes)
        }
        // The entry fills the archive up to the central directory: no hidden
        // bytes beyond an optional data descriptor.
        let dataOffset = 30 + UInt64(name.count) + localExtra
        try require(dataOffset <= centralOffset && packed <= centralOffset - dataOffset)
        let gap = centralOffset - dataOffset - packed
        try require(flags & 8 == 0 ? gap == 0 : (gap == 12 || gap == 16))
    }
}

/// Inspects the downloaded OpenFietsMap ZIP before extraction, as the server
/// did: the reviewed size, a classic central directory of at most eight
/// entries, exactly one deflated IMG at the reviewed payload path whose size
/// and CRC-32 equal the catalog proof, its empty folder entry, and only the
/// author's readme files or Windows installer beside it. No other IMG, no
/// encryption, ZIP64, links or unsafe paths. Nothing in the archive is executed.
enum OpenFietsMapArchiveSafety {
    enum Failure: Error { case invalidArchive }

    static let maximumEntries = 8
    static let maximumSideFileBytes: UInt64 = 64 * 1024 * 1024
    static let sideFilePattern = #"^(?:(?:readme|leesmij|leesme)(?:\(gps_version\))?\.(?:html|txt)|setup\.exe)$"#

    static func validate(archiveURL: URL, proof: OpenFietsMapSourceProof) throws {
        try validate(archiveURL: archiveURL, payloadPath: proof.payloadPath, crc32: proof.crc32,
                     downloadSizeBytes: proof.downloadSizeBytes, installSizeBytes: proof.installSizeBytes,
                     maximumEntries: maximumEntries) { name in
            !name.lowercased().hasSuffix(".img")
                && name.range(of: sideFilePattern, options: [.regularExpression, .caseInsensitive]) != nil
        }
    }

    /// T-MZ archives hold `gmapsupp.img`, the search IMG and the licence
    /// text. The two side files are bounded here and never installed.
    static func validate(archiveURL: URL, proof: TMZSourceProof) throws {
        try validate(archiveURL: archiveURL, payloadPath: proof.payloadPath, crc32: proof.crc32,
                     downloadSizeBytes: proof.downloadSizeBytes, installSizeBytes: proof.installSizeBytes,
                     maximumEntries: 3) { name in
            name == "gmapsupp_search.img" || name == "osmmap_license.txt"
        }
    }

    private static func validate(archiveURL: URL, payloadPath: String, crc32: String,
                                 downloadSizeBytes: UInt64, installSizeBytes: UInt64,
                                 maximumEntries: Int, isReviewedSideFile: (String) -> Bool) throws {
        let handle = try FileHandle(forReadingFrom: archiveURL)
        defer { try? handle.close() }
        let size = try handle.seekToEnd()
        func require(_ condition: Bool) throws {
            guard condition else { throw Failure.invalidArchive }
        }
        func read(_ offset: UInt64, _ count: UInt64) throws -> [UInt8] {
            try require(count <= 65_557 && offset <= size && count <= size - offset)
            try handle.seek(toOffset: offset)
            let bytes = [UInt8](try handle.read(upToCount: Int(count)) ?? Data())
            try require(UInt64(bytes.count) == count)
            return bytes
        }
        func number(_ bytes: [UInt8], _ offset: Int, _ count: Int) throws -> UInt64 {
            try require(offset >= 0 && count <= 8 && offset <= bytes.count && count <= bytes.count - offset)
            return (0..<count).reduce(UInt64(0)) { $0 | UInt64(bytes[offset + $1]) << ($1 * 8) }
        }
        func requireExtraFields(_ extra: [UInt8]) throws {
            var cursor = 0
            while cursor < extra.count {
                let tag = try number(extra, cursor, 2)
                let length = Int(try number(extra, cursor + 2, 2))
                // No ZIP64 sizes and no strong encryption header.
                try require(tag != 0x0001 && tag != 0x9901 && cursor + 4 + length <= extra.count)
                cursor += 4 + length
            }
        }
        let payload = Array(payloadPath.utf8)
        let folder: [UInt8]? = payloadPath.contains("/")
            ? Array((payloadPath.split(separator: "/").dropLast().joined(separator: "/") + "/").utf8) : nil
        guard let crc = UInt64(crc32, radix: 16), crc32.count == 8 else { throw Failure.invalidArchive }
        try require(size == downloadSizeBytes && size >= 22)
        // No archive comment, so the end record is the last 22 bytes.
        let tail = try read(size - 22, 22)
        let entries = try number(tail, 10, 2)
        try require(try number(tail, 0, 4) == 0x06054b50 && number(tail, 4, 4) == 0
            && number(tail, 8, 2) == entries && entries >= 1 && entries <= UInt64(maximumEntries)
            && number(tail, 20, 2) == 0)
        let centralSize = try number(tail, 12, 4)
        let centralOffset = try number(tail, 16, 4)
        try require(centralSize <= 65_535 && centralOffset + centralSize == size - 22)
        let central = try read(centralOffset, centralSize)
        var cursor = 0
        var payloadEntry: (flags: UInt64, packed: UInt64, localOffset: UInt64)?
        var seenNames = Set<[UInt8]>()
        for _ in 0..<entries {
            try require(try number(central, cursor, 4) == 0x02014b50)
            let flags = try number(central, cursor + 8, 2)
            let method = try number(central, cursor + 10, 2)
            let entryCRC = try number(central, cursor + 16, 4)
            let packed = try number(central, cursor + 20, 4)
            let unpacked = try number(central, cursor + 24, 4)
            let nameLength = Int(try number(central, cursor + 28, 2))
            let extraLength = Int(try number(central, cursor + 30, 2))
            let commentLength = Int(try number(central, cursor + 32, 2))
            let mode = try number(central, cursor + 38, 4) >> 16
            let localOffset = try number(central, cursor + 42, 4)
            let end = cursor + 46 + nameLength + extraLength + commentLength
            try require(end <= central.count && nameLength > 0 && commentLength == 0
                && number(central, cursor + 34, 2) == 0)
            let name = Array(central[(cursor + 46)..<(cursor + 46 + nameLength)])
            try requireExtraFields(Array(central[(cursor + 46 + nameLength)..<(cursor + 46 + nameLength + extraLength)]))
            guard let text = String(bytes: name, encoding: .ascii) else { throw Failure.invalidArchive }
            try require(flags & 0x0041 == 0 && !text.hasPrefix("/") && !text.contains("\\")
                && !text.split(separator: "/", omittingEmptySubsequences: false).contains("..")
                && (mode & 0xf000 == 0 || mode & 0xf000 == 0x8000 || mode & 0xf000 == 0x4000)
                && seenNames.insert(Array(text.lowercased().utf8)).inserted
                && localOffset < centralOffset)
            if name == payload {
                try require(payloadEntry == nil && method == 8 && entryCRC == crc
                    && unpacked == installSizeBytes && mode & 0xf000 != 0x4000)
                payloadEntry = (flags, packed, localOffset)
            } else if let folder, name == folder {
                try require(packed == 0 && unpacked == 0)
            } else {
                try require(!text.contains("/") && isReviewedSideFile(text)
                    && unpacked <= maximumSideFileBytes && mode & 0xf000 != 0x4000)
            }
            cursor = end
        }
        try require(cursor == central.count)
        guard let entry = payloadEntry else { throw Failure.invalidArchive }
        let local = try read(entry.localOffset, 30 + UInt64(payload.count))
        try require(try number(local, 0, 4) == 0x04034b50 && number(local, 6, 2) == entry.flags
            && number(local, 8, 2) == 8 && number(local, 26, 2) == UInt64(payload.count)
            && Array(local[30...]) == payload)
        let localExtra = try number(local, 28, 2)
        try require(localExtra <= 256)
        try requireExtraFields(try read(entry.localOffset + 30 + UInt64(payload.count), localExtra))
        if entry.flags & 8 == 0 {
            try require(try number(local, 14, 4) == crc && number(local, 18, 4) == entry.packed
                && number(local, 22, 4) == installSizeBytes)
        }
        let dataOffset = entry.localOffset + 30 + UInt64(payload.count) + localExtra
        try require(dataOffset <= centralOffset && entry.packed <= centralOffset - dataOffset)
    }
}
