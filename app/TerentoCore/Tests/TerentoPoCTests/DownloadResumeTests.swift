import Foundation

// Minimal stand-ins for types outside the acquisition sources compiled here.
enum EvidenceResult {
    case pass
    case fail
}

protocol DeviceFileReader: Sendable {
    func readFileInventory() throws -> [DeviceFile]
    func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8]
    func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]]
}

/// A provider stub that honours `Range`/`If-Range` like a real HTTP server
/// and can drop the connection after a number of body bytes.
final class ResumableServerProtocol: URLProtocol {
    struct Scenario {
        var body: Data
        var etag: String? = "\"v1\""
        var lastModified: String? = nil
        var acceptRanges = true
        var contentEncoding: String? = nil
        /// Drop the connection after this many body bytes of the next response.
        var failAfter: [Int] = []
        /// How a range request is answered.
        var rangeBehaviour: RangeBehaviour = .honour
        /// Redirect every range request to this host.
        var redirectRangeRequestsTo: String? = nil
        /// Answer a request without Range for this URL with a 302 to the mapped URL.
        var redirects: [String: String] = [:]
        /// Range requests get no response: the connection fails, or nothing comes.
        var unansweredRanges: Unanswered? = nil
    }

    enum Unanswered { case offline, silent }

    enum RangeBehaviour { case honour, ignore, wrongStart, notSatisfiable }

    struct Seen { let url: URL; let range: String?; let ifRange: String? }

    private static let lock = NSLock()
    nonisolated(unsafe) private static var scenario = Scenario(body: Data())
    nonisolated(unsafe) private static var seen: [Seen] = []
    nonisolated(unsafe) private static var delivered: UInt64 = 0

    static func configure(_ value: Scenario) { lock.withLock { scenario = value; seen = [] } }
    /// Body bytes the download delegate has written, from its progress reports.
    static func noteDelivered(_ bytes: UInt64) { lock.withLock { delivered = max(delivered, bytes) } }
    static func update(_ change: (inout Scenario) -> Void) { lock.withLock { change(&scenario) } }
    static var requests: [Seen] { lock.withLock { seen } }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        let range = request.value(forHTTPHeaderField: "Range")
        let ifRange = request.value(forHTTPHeaderField: "If-Range")
        let (scenario, failAfter): (Scenario, Int?) = Self.lock.withLock {
            Self.seen.append(Seen(url: request.url!, range: range, ifRange: ifRange))
            Self.delivered = 0
            let next = Self.scenario.failAfter.first
            if !Self.scenario.failAfter.isEmpty { Self.scenario.failAfter.removeFirst() }
            return (Self.scenario, next)
        }
        let url = request.url!
        if range != nil, let unanswered = scenario.unansweredRanges {
            if unanswered == .offline { client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet)) }
            return
        }
        if range == nil, let location = scenario.redirects[url.absoluteString], let next = URL(string: location) {
            let redirect = HTTPURLResponse(url: url, statusCode: 302, httpVersion: "HTTP/1.1",
                                           headerFields: ["Location": location, "Content-Length": "0"])!
            var nextRequest = request
            nextRequest.url = next
            client?.urlProtocol(self, wasRedirectedTo: nextRequest, redirectResponse: redirect)
            return
        }
        if range != nil, let host = scenario.redirectRangeRequestsTo, url.host != host {
            var components = URLComponents(url: url, resolvingAgainstBaseURL: false)!
            components.host = host
            let redirect = HTTPURLResponse(url: url, statusCode: 302, httpVersion: "HTTP/1.1",
                                           headerFields: ["Location": components.url!.absoluteString])!
            var next = request
            next.url = components.url
            client?.urlProtocol(self, wasRedirectedTo: next, redirectResponse: redirect)
            return
        }
        var headers: [String: String] = [:]
        if let etag = scenario.etag { headers["ETag"] = etag }
        if let lastModified = scenario.lastModified { headers["Last-Modified"] = lastModified }
        if scenario.acceptRanges { headers["Accept-Ranges"] = "bytes" }
        if let encoding = scenario.contentEncoding { headers["Content-Encoding"] = encoding }
        var status = 200
        var payload = scenario.body
        // Where the payload starts in the file; progress reports file bytes.
        var payloadStart = 0
        let validatorMatches = ifRange == nil || ifRange == scenario.etag || ifRange == scenario.lastModified
        if let range, range.hasPrefix("bytes="), range.hasSuffix("-"),
           let start = Int(range.dropFirst(6).dropLast()), validatorMatches, scenario.rangeBehaviour != .ignore {
            switch scenario.rangeBehaviour {
            case .notSatisfiable:
                status = 416
                payload = Data()
                headers["Content-Range"] = "bytes */\(scenario.body.count)"
            case .wrongStart:
                status = 206
                payload = scenario.body.subdata(in: 0..<scenario.body.count)
                headers["Content-Range"] = "bytes 0-\(scenario.body.count - 1)/\(scenario.body.count)"
            case .honour, .ignore:
                status = 206
                payload = scenario.body.subdata(in: start..<scenario.body.count)
                payloadStart = start
                headers["Content-Range"] = "bytes \(start)-\(scenario.body.count - 1)/\(scenario.body.count)"
            }
        }
        headers["Content-Length"] = "\(payload.count)"
        let response = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        let chunk = 64 * 1024
        var offset = 0
        while offset < payload.count {
            let end = min(payload.count, offset + chunk)
            if let failAfter, end > failAfter {
                if failAfter > offset { client?.urlProtocol(self, didLoad: payload.subdata(in: offset..<failAfter)) }
                // A dropped connection fails after the received bytes reached
                // the app. Failing at once lets URLSession complete the task
                // before it hands the queued body to the delegate, so wait
                // until the delegate has written them (bounded).
                let client = self.client
                let reached = UInt64(payloadStart + failAfter)
                DispatchQueue.global().async {
                    let deadline = Date().addingTimeInterval(10)
                    while Self.lock.withLock({ Self.delivered }) < reached, Date() < deadline {
                        usleep(1_000)
                    }
                    client?.urlProtocol(self, didFailWithError: URLError(.networkConnectionLost))
                }
                return
            }
            client?.urlProtocol(self, didLoad: payload.subdata(in: offset..<end))
            offset = end
        }
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

@main
struct DownloadResumeTests {
    static let body: Data = {
        var data = Data(count: 8 * 1024 * 1024)
        for index in data.indices { data[index] = UInt8(truncatingIfNeeded: index &* 31 &+ 7) }
        return data
    }()
    static let sourceURL = URL(string: "https://resume.example/maps/fra.zip")!

    static func main() async {
        await testFailedDownloadResumesWithRangeAndIfRange()
        await testCancelledDownloadResumes()
        await testChangedValidatorRestartsFromZero()
        await testIgnoredRangeRestartsFromZero()
        await testRejectedPartialResponseRestartsCleanly()
        await testRedirectToAnotherHostNeverResumes()
        await testLuckyMapsFollowsOneRedirectToTheSameFile()
        await testIneligibleResponsesKeepNothing()
        await testWeakETagAndLastModified()
        await testDroppedConnectionResumesAutomatically()
        await testAutomaticRetriesStopAfterTheLastDelay()
        await testResumeWithoutResponseKeepsThePartial()
        await testResumeCancelledBeforeResponseKeepsThePartial()
        await testOfflineResumeAfterRelaunchKeepsThePartial()
        testOnlyConnectionFailuresRetryAutomatically()
        testStoreLifetimeAndPurge()
        testContentRangeParsing()
        testKeptDownloadLaunchCheck()
        testKeptDownloadLimitAndDelete()
        await testDownloadContinuesAfterRelaunch()
        print("PASS: resumable provider downloads (Range/If-Range, validators, restart and host rules)")
    }

    /// Manual Try again scenarios run without automatic retries.
    static func client(_ store: MapDownloadResumeStore, retryDelays: [TimeInterval] = [],
                       sleeps: SleepLog? = nil) -> FoundationMapPackageDownloadClient {
        FoundationMapPackageDownloadClient(
            sourcePolicyRegistry: ReviewedProviderURLPolicyRegistry(policies: [
                "freizeitkarte": ReviewedProviderURLPolicy(allowedHosts: ["resume.example", "mirror.example"])
            ]),
            sessionConfiguration: {
                let configuration = URLSessionConfiguration.ephemeral
                configuration.protocolClasses = [ResumableServerProtocol.self]
                return configuration
            },
            resumeStore: store,
            automaticRetryDelays: retryDelays,
            sleep: { sleeps?.append($0) })
    }

    static func package(url: URL = sourceURL) -> MapPackage {
        MapPackage(id: "freizeitkarte-fra", providerId: "freizeitkarte", regionId: "FRA",
                   name: "Republic of France", version: MapVersion(year: 2026, month: 5)!,
                   sizeBytes: UInt64(body.count), sourceURL: url, releaseDate: "2026-05-03", identifier: "FRA+")
    }

    @discardableResult
    static func attempt(_ store: MapDownloadResumeStore, progress: ProgressLog? = nil,
                        retryDelays: [TimeInterval] = [], sleeps: SleepLog? = nil) async -> Result<Data, Error> {
        do {
            let response = try await client(store, retryDelays: retryDelays, sleeps: sleeps)
                .download(package: package(), onProgress: {
                ResumableServerProtocol.noteDelivered($0.bytesDownloaded)
                progress?.append($0)
            })
            defer { KeptDownloadStore.removeDownloadFile(response.temporaryFileURL) }
            return .success(try Data(contentsOf: response.temporaryFileURL))
        } catch {
            return .failure(error)
        }
    }

    static func testFailedDownloadResumesWithRangeAndIfRange() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        guard case .failure(let error) = await attempt(store) else { return fail("the first download fails mid-way") }
        expect(error is URLError, "the network failure stays a structured URLError for the acquisition boundary")
        expect(store.count == 1, "a partial download is kept after the failure")
        let progress = ProgressLog()
        guard case .success(let data) = await attempt(store, progress: progress) else { return fail("Try again resumes") }
        let requests = ResumableServerProtocol.requests
        let kept = requests.count == 2 ? requests[1].range.flatMap { UInt64($0.dropFirst(6).dropLast()) } : nil
        expect(requests.count == 2 && requests[1].range?.hasPrefix("bytes=") == true && requests[1].range?.hasSuffix("-") == true
            && kept.map { $0 >= MapDownloadResumeStore.minimumResumableBytes && $0 <= 6 * 1024 * 1024 } == true
            && requests[1].ifRange == "\"v1\"",
            "Try again sends Range from the bytes kept on disk and If-Range with the strong ETag")
        expect(data == body, "the resumed file is byte-identical to the provider file")
        expect(!progress.values.isEmpty && progress.values.allSatisfy {
                $0.bytesDownloaded >= (kept ?? 0) && $0.totalBytes == UInt64(body.count) },
            "resumed progress continues from the kept bytes against the full size")
        expect(store.count == 0, "a completed download leaves no partial entry")
    }

    static func testCancelledDownloadResumes() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [5 * 1024 * 1024]))
        _ = await attempt(store)
        expect(store.count == 1, "a dropped download keeps its partial file")
        guard case .success(let data) = await attempt(store) else { return fail("resume after a drop") }
        expect(data == body, "resume after a dropped connection completes the exact file")
    }

    static func testChangedValidatorRestartsFromZero() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        _ = await attempt(store)
        var changed = body
        changed[0] ^= 0xFF
        let newBody = changed
        ResumableServerProtocol.update { $0.body = newBody; $0.etag = "\"v2\"" }
        guard case .success(let data) = await attempt(store) else { return fail("a changed file downloads") }
        expect(data == newBody, "If-Range with an old ETag yields the full new file, never a spliced one")
    }

    static func testIgnoredRangeRestartsFromZero() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        _ = await attempt(store)
        ResumableServerProtocol.update { $0.rangeBehaviour = .ignore }
        guard case .success(let data) = await attempt(store) else { return fail("a 200 response downloads") }
        expect(data == body, "a 200 answer to a range request replaces the partial file from zero")
    }

    static func testRejectedPartialResponseRestartsCleanly() async {
        for behaviour in [ResumableServerProtocol.RangeBehaviour.wrongStart, .notSatisfiable] {
            let store = MapDownloadResumeStore()
            ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
            _ = await attempt(store)
            ResumableServerProtocol.update { $0.rangeBehaviour = behaviour }
            guard case .success(let data) = await attempt(store) else { return fail("restart after \(behaviour)") }
            let requests = ResumableServerProtocol.requests
            expect(data == body && requests.count == 3 && requests[2].range == nil,
                "a \(behaviour) partial response is discarded and the download restarts without Range")
        }
    }

    static func testRedirectToAnotherHostNeverResumes() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        _ = await attempt(store)
        ResumableServerProtocol.update { $0.redirectRangeRequestsTo = "mirror.example" }
        guard case .success(let data) = await attempt(store) else { return fail("download after a redirect") }
        let requests = ResumableServerProtocol.requests
        expect(data == body && requests.last?.range == nil && requests.last?.url.host == "resume.example",
            "a range request redirected to another host is not resumed; the download restarts at the source")
    }

    /// Lucky Maps answers a full GET with one 302 to the same file in another
    /// folder (live since 2026-12-05). Only that redirect is followed.
    static func testLuckyMapsFollowsOneRedirectToTheSameFile() async {
        let root = "https://luckymaps.ch/assets/maps/"
        let versioned = root + "terento/v1/2026-11/andorra.img"
        func luckyAttempt(_ redirects: [String: String]) async -> (Result<Data, Error>, [URL]) {
            ResumableServerProtocol.configure(.init(body: body, redirects: redirects))
            let client = FoundationMapPackageDownloadClient(
                sourcePolicyRegistry: .bundled,
                sessionConfiguration: {
                    let configuration = URLSessionConfiguration.ephemeral
                    configuration.protocolClasses = [ResumableServerProtocol.self]
                    return configuration
                },
                resumeStore: MapDownloadResumeStore(),
                automaticRetryDelays: [])
            let lucky = MapPackage(id: "luckymaps-andorra", providerId: "luckymaps", regionId: "ANDORRA",
                                   name: "Andorra", version: MapVersion(year: 2026, month: 10, day: 3)!,
                                   sizeBytes: UInt64(body.count), sourceURL: URL(string: versioned)!,
                                   releaseDate: "2026-10-03", identifier: "andorra")
            do {
                let response = try await client.download(package: lucky, onProgress: nil)
                defer { try? FileManager.default.removeItem(at: response.temporaryFileURL) }
                return (.success(try Data(contentsOf: response.temporaryFileURL)), ResumableServerProtocol.requests.map(\.url))
            } catch {
                return (.failure(error), ResumableServerProtocol.requests.map(\.url))
            }
        }
        let (same, urls) = await luckyAttempt([versioned: root + "2026-11/andorra.img"])
        if case .success(let data) = same {
            expect(data == body && urls.map(\.absoluteString) == [versioned, root + "2026-11/andorra.img"],
                "Lucky Maps follows one redirect to the same file name on luckymaps.ch")
        } else {
            fail("Lucky Maps same-file redirect")
        }
        let rejected: [(String, [String: String])] = [
            ("another file", [versioned: root + "2026-11/lithuania.img"]),
            ("a second redirect", [versioned: root + "2026-11/andorra.img",
                                   root + "2026-11/andorra.img": root + "2026-10/andorra.img"]),
            ("another host", [versioned: "https://mirror.example/assets/maps/2026-11/andorra.img"]),
            ("an unreviewed path", [versioned: "https://luckymaps.ch/files/andorra.img"]),
            ("plain HTTP", [versioned: "http://luckymaps.ch/assets/maps/2026-11/andorra.img"])
        ]
        for (name, redirects) in rejected {
            let (result, _) = await luckyAttempt(redirects)
            if case .success = result { fail("Lucky Maps redirect to \(name) is refused") }
        }
    }

    static func testIneligibleResponsesKeepNothing() async {
        let cases: [(String, ResumableServerProtocol.Scenario)] = [
            ("no Accept-Ranges", .init(body: body, acceptRanges: false, failAfter: [6 * 1024 * 1024])),
            ("no validator", .init(body: body, etag: nil, failAfter: [6 * 1024 * 1024])),
            ("compressed body", .init(body: body, contentEncoding: "gzip", failAfter: [6 * 1024 * 1024])),
            ("under 1 MiB received", .init(body: body, failAfter: [512 * 1024]))
        ]
        for (name, scenario) in cases {
            let store = MapDownloadResumeStore()
            ResumableServerProtocol.configure(scenario)
            _ = await attempt(store)
            expect(store.count == 0, "\(name): no partial file is kept")
        }
    }

    static func testWeakETagAndLastModified() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, etag: "W/\"weak\"", failAfter: [6 * 1024 * 1024]))
        _ = await attempt(store)
        expect(store.count == 0, "a weak ETag alone is not a strong validator")

        let dated = MapDownloadResumeStore()
        let modified = "Tue, 05 May 2026 10:00:00 GMT"
        ResumableServerProtocol.configure(.init(body: body, etag: nil, lastModified: modified,
                                                failAfter: [6 * 1024 * 1024]))
        _ = await attempt(dated)
        guard case .success(let data) = await attempt(dated) else { return fail("Last-Modified resume") }
        expect(data == body && ResumableServerProtocol.requests.last?.ifRange == modified,
            "Last-Modified is used as If-Range when there is no strong ETag")
    }

    static func testDroppedConnectionResumesAutomatically() async {
        let store = MapDownloadResumeStore()
        let sleeps = SleepLog()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        guard case .success(let data) = await attempt(store, retryDelays: [7, 11], sleeps: sleeps) else {
            return fail("a dropped connection is resumed without Try again")
        }
        let requests = ResumableServerProtocol.requests
        expect(data == body && requests.count == 2 && requests[1].range?.hasPrefix("bytes=") == true
            && requests[1].ifRange == "\"v1\"" && sleeps.values == [7],
            "a dropped connection waits the first delay and resumes from the kept bytes automatically")
        expect(store.count == 0, "an automatically resumed download leaves no partial entry")
    }

    static func testAutomaticRetriesStopAfterTheLastDelay() async {
        let store = MapDownloadResumeStore()
        let sleeps = SleepLog()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [3 * 1024 * 1024, 1024 * 1024, 1024 * 1024]))
        guard case .failure(let error) = await attempt(store, retryDelays: [1, 2], sleeps: sleeps) else {
            return fail("retries are bounded")
        }
        let requests = ResumableServerProtocol.requests
        expect((error as? URLError)?.code == .networkConnectionLost && requests.count == 3 && sleeps.values == [1, 2],
            "after the last automatic retry the connection error is reported unchanged")
        expect(requests.dropFirst().allSatisfy { $0.range != nil } && store.count == 1,
            "every automatic retry resumes, and the partial file stays for a manual Try again")
        guard case .success(let data) = await attempt(store) else { return fail("Try again after retries") }
        expect(data == body, "Try again after exhausted retries completes the exact file")
    }

    static func testResumeWithoutResponseKeepsThePartial() async {
        let store = MapDownloadResumeStore()
        let sleeps = SleepLog()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024], unansweredRanges: .offline))
        guard case .failure(let error) = await attempt(store, retryDelays: [1, 2], sleeps: sleeps) else {
            return fail("a download without a connection fails")
        }
        let offline = ResumableServerProtocol.requests
        expect((error as? URLError)?.code == .notConnectedToInternet && store.count == 1
            && offline.count == 3 && offline[1].range != nil && offline[1].range == offline[2].range,
            "a resume that gets no response keeps the partial file for every retry and for Try again")
        ResumableServerProtocol.update { $0.unansweredRanges = nil }
        guard case .success(let data) = await attempt(store) else { return fail("Try again once online") }
        expect(data == body && ResumableServerProtocol.requests.last?.range == offline[1].range && store.count == 0,
            "Try again continues from the same byte and completes the exact file")
    }

    static func testResumeCancelledBeforeResponseKeepsThePartial() async {
        let store = MapDownloadResumeStore()
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024], unansweredRanges: .silent))
        _ = await attempt(store)
        let resuming = Task { await attempt(store) }
        let deadline = Date().addingTimeInterval(10)
        while ResumableServerProtocol.requests.count < 2, Date() < deadline {
            try? await Task.sleep(nanoseconds: 5_000_000)
        }
        resuming.cancel()
        guard case .failure = await resuming.value else { return fail("a cancelled resume fails") }
        expect(store.count == 1, "Cancel before the server answers keeps the partial file")
        ResumableServerProtocol.update { $0.unansweredRanges = nil }
        guard case .success(let data) = await attempt(store) else { return fail("resume after Cancel") }
        expect(data == body && ResumableServerProtocol.requests.last?.range != nil,
            "the next attempt after that Cancel sends Range and completes the exact file")
    }

    static func testOfflineResumeAfterRelaunchKeepsThePartial() async {
        let clock = Clock()
        let disk = keptStore(clock)
        defer { try? FileManager.default.removeItem(at: disk.directory.deletingLastPathComponent()) }
        let first = MapDownloadResumeStore(now: { clock.now })
        first.enableDisk(disk)
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024], unansweredRanges: .offline))
        _ = await attempt(first)
        let kept = disk.load().first?.partial?.confirmedBytes
        let second = MapDownloadResumeStore(now: { clock.now })
        second.enableDisk(disk, restoring: disk.load())
        _ = await attempt(second)
        let records = disk.load()
        expect(kept != nil && second.count == 1 && records.count == 1 && records[0].partial?.confirmedBytes == kept,
            "an offline attempt after a relaunch keeps the file and its record")
        ResumableServerProtocol.update { $0.unansweredRanges = nil }
        let third = MapDownloadResumeStore(now: { clock.now })
        third.enableDisk(disk, restoring: records)
        guard case .success(let data) = await attempt(third) else { return fail("the download continues once online") }
        expect(data == body && ResumableServerProtocol.requests.last?.range == kept.map { "bytes=\($0)-" },
            "the next launch continues from the kept bytes")
    }

    static func testOnlyConnectionFailuresRetryAutomatically() {
        for code in [URLError.Code.timedOut, .networkConnectionLost, .notConnectedToInternet,
                     .cannotConnectToHost, .cannotFindHost, .dnsLookupFailed] {
            expect(FoundationMapPackageDownloadClient.isRetryableConnectionFailure(URLError(code)),
                "\(code.rawValue) is retried automatically")
        }
        let final: [Error] = [URLError(.cancelled), URLError(.secureConnectionFailed), CancellationError(),
                              MapAcquisitionError.providerUnavailable(providerId: "freizeitkarte", statusCode: 503),
                              MapAcquisitionError.insufficientMacStorage(requiredBytes: nil),
                              MapAcquisitionError.invalidPackage("bad")]
        expect(!final.contains(where: FoundationMapPackageDownloadClient.isRetryableConnectionFailure),
            "cancellation, TLS, HTTP, storage and validation failures are never retried automatically")
        expect(FoundationMapPackageDownloadClient.defaultAutomaticRetryDelays == [2, 5, 15],
            "the app retries a dropped download three times before reporting it")
    }

    static func testStoreLifetimeAndPurge() {
        let clock = Clock()
        let store = MapDownloadResumeStore(now: { clock.now })
        func makePartial() -> MapPartialDownload {
            let url = FileManager.default.temporaryDirectory
                .appendingPathComponent("\(MapAcquisitionWorkspace.temporaryDownloadPrefix)\(UUID().uuidString)")
            FileManager.default.createFile(atPath: url.path, contents: Data(count: 10))
            return MapPartialDownload(fileURL: url, bytes: 10, totalBytes: 20,
                validator: MapDownloadValidator(etag: "\"a\"", lastModified: nil), host: "resume.example")
        }
        let key = MapDownloadResumeKey(packageID: "p", artifactID: "a", sourceURL: "https://resume.example/a")
        let expired = makePartial()
        store.keep(expired, for: key)
        clock.now = clock.now.addingTimeInterval(MapDownloadResumeStore.lifetime + 1)
        expect(store.take(key) == nil && !FileManager.default.fileExists(atPath: expired.fileURL.path),
            "a partial file older than its 7-day lifetime is removed, not resumed")
        let truncated = makePartial()
        store.keep(truncated, for: key)
        try? Data(count: 4).write(to: truncated.fileURL)
        expect(store.take(key) == nil && !FileManager.default.fileExists(atPath: truncated.fileURL.path),
            "a partial file whose size changed on disk is discarded")
        let kept = makePartial()
        store.keep(kept, for: key)
        store.purgeAll()
        expect(store.count == 0 && !FileManager.default.fileExists(atPath: kept.fileURL.path),
            "Delete removes every partial file")
        expect(MapDownloadResumeStore.lifetime == 7 * 24 * 60 * 60,
            "partial downloads share the 7-day kept-download lifetime")
    }

    // MARK: Kept downloads on disk (ADR 0035)

    static func keptStore(_ clock: Clock, limit: UInt64 = KeptDownloadStore.limitBytes) -> KeptDownloadStore {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("terento-kept-\(UUID().uuidString)")
        return KeptDownloadStore(directory: root.appendingPathComponent("KeptDownloads", isDirectory: true),
                                 workspacesRoot: root.appendingPathComponent("MapAcquisitions", isDirectory: true),
                                 limitBytes: limit, now: { clock.now })
    }

    /// A partial record with its file of `fileBytes` bytes.
    @discardableResult
    static func keepPartial(_ store: KeptDownloadStore, packageID: String = "p", keptAt: Date,
                            confirmed: UInt64 = 10, fileBytes: Int? = 10) -> KeptDownloadRecord {
        let id = UUID().uuidString
        let record = KeptDownloadRecord(id: id, packageID: packageID, artifactID: "a",
            sourceURL: "https://resume.example/\(packageID)", keptAt: keptAt,
            partial: .init(totalBytes: 20, confirmedBytes: confirmed, etag: "\"v1\"", lastModified: nil,
                           host: "resume.example"))
        store.write(record)
        if let fileBytes { try? Data(count: fileBytes).write(to: store.partialFileURL(id: id)) }
        return record
    }

    /// A validated record with its workspace; the IMG has `fileBytes` bytes.
    @discardableResult
    static func keepValidated(_ store: KeptDownloadStore, packageID: String, keptAt: Date,
                              imgPath: String = "extracted/map.img", fileBytes: Int = 10) -> KeptDownloadRecord {
        let workspace = UUID().uuidString
        let record = KeptDownloadRecord(
            id: KeptDownloadRecord.validatedID(packageID: packageID, artifactID: packageID),
            packageID: packageID, artifactID: packageID, sourceURL: "https://resume.example/\(packageID)",
            keptAt: keptAt,
            validated: .init(workspace: workspace, imgPath: imgPath, artifactKind: .main, provider: "freizeitkarte",
                region: "FRA", canonicalRegion: "France", rawRelease: "Release 26.05",
                version: MapVersion(year: 2026, month: 5)!, installSizeBytes: 10,
                sha256: String(repeating: "a", count: 64), targetFilename: "terento_freizeitkarte_fra.img",
                downloadSizeBytes: 10, catalogDownloadSizeBytes: 10, downloadSizeMatchesCatalog: true,
                packageFormat: .zip))
        store.write(record)
        let img = store.workspaceURL(workspace).appendingPathComponent("extracted/map.img")
        try? FileManager.default.createDirectory(at: img.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? Data(count: fileBytes).write(to: img)
        return record
    }

    static func testKeptDownloadLaunchCheck() {
        let clock = Clock()
        let store = keptStore(clock)
        defer { try? FileManager.default.removeItem(at: store.directory.deletingLastPathComponent()) }
        let files = FileManager.default
        func exists(_ record: KeptDownloadRecord) -> Bool {
            files.fileExists(atPath: store.directory.appendingPathComponent(record.id).path)
        }

        let partial = keepPartial(store, keptAt: clock.now)
        let json = (try? String(contentsOf: store.directory.appendingPathComponent(partial.id)
            .appendingPathComponent(KeptDownloadStore.recordFilename), encoding: .utf8)) ?? ""
        expect(store.records() == [partial] && json.contains("\"schemaVersion\":1"),
            "a kept download record reads back as it was written, with its schema version")
        expect(!json.contains(store.directory.path) && !json.contains(NSHomeDirectory()),
            "a record holds no absolute path")

        let longer = keepPartial(store, packageID: "longer", keptAt: clock.now, fileBytes: 15)
        let validated = keepValidated(store, packageID: "valid", keptAt: clock.now)
        let expired = keepPartial(store, packageID: "expired",
                                  keptAt: clock.now.addingTimeInterval(-KeptDownloadStore.lifetime - 1))
        let future = keepPartial(store, packageID: "future", keptAt: clock.now.addingTimeInterval(2 * 24 * 60 * 60))
        let missing = keepPartial(store, packageID: "missing", keptAt: clock.now, fileBytes: nil)
        let shorter = keepPartial(store, packageID: "shorter", keptAt: clock.now, fileBytes: 4)
        let link = keepPartial(store, packageID: "link", keptAt: clock.now, fileBytes: nil)
        let outside = files.temporaryDirectory.appendingPathComponent("terento-kept-outside-\(UUID().uuidString)")
        try? Data(count: 10).write(to: outside)
        defer { try? files.removeItem(at: outside) }
        try? files.createSymbolicLink(at: store.partialFileURL(id: link.id), withDestinationURL: outside)
        let wrongSize = keepValidated(store, packageID: "wrong-size", keptAt: clock.now, fileBytes: 9)
        let escaping = keepValidated(store, packageID: "escaping", keptAt: clock.now, imgPath: "../map.img")
        var unknownSchema = keepPartial(store, packageID: "schema", keptAt: clock.now)
        unknownSchema.schemaVersion = 2
        store.write(unknownSchema)
        let damaged = keepPartial(store, packageID: "damaged", keptAt: clock.now)
        try? Data("{".utf8).write(to: store.directory.appendingPathComponent(damaged.id)
            .appendingPathComponent(KeptDownloadStore.recordFilename))
        let renamed = keepPartial(store, packageID: "renamed", keptAt: clock.now)
        let renamedFolder = store.directory.appendingPathComponent(UUID().uuidString)
        try? files.moveItem(at: store.directory.appendingPathComponent(renamed.id), to: renamedFolder)
        let fresh = store.makePartialFile()!
        let orphan = store.makePartialFile()!
        let orphanFolder = orphan.deletingLastPathComponent()
        let old = clock.now.addingTimeInterval(-2 * 60 * 60)
        try? files.setAttributes([.modificationDate: old], ofItemAtPath: orphan.path)
        try? files.setAttributes([.modificationDate: old], ofItemAtPath: orphanFolder.path)
        // File dates come from the real clock; the test clock is ahead of it.
        try? files.setAttributes([.modificationDate: clock.now], ofItemAtPath: fresh.path)
        try? files.setAttributes([.modificationDate: clock.now], ofItemAtPath: fresh.deletingLastPathComponent().path)

        let live = store.load()
        expect(Set(live.map(\.id)) == [partial.id, longer.id, validated.id],
            "the launch check keeps a partial file that holds its confirmed bytes and a validated file of the exact size")
        expect(!exists(expired) && !exists(future),
            "a kept download older than 7 days, or dated more than a day ahead, is removed at launch")
        expect(!exists(missing) && !exists(shorter) && !exists(link),
            "a record whose file is missing, shorter than its confirmed bytes or not a regular file is removed")
        expect(files.fileExists(atPath: outside.path), "removing a record never follows a link out of the kept folder")
        expect(!exists(wrongSize) && !files.fileExists(atPath: store.workspaceURL(wrongSize.validated!.workspace).path),
            "a validated download of the wrong size is removed with its workspace")
        expect(!exists(escaping), "a record that points outside its workspace is removed")
        expect(!exists(unknownSchema) && !exists(damaged) && !files.fileExists(atPath: renamedFolder.path),
            "a record of an unknown schema, a damaged record and a record in the wrong folder are removed")
        expect(!files.fileExists(atPath: orphanFolder.path) && files.fileExists(atPath: fresh.path),
            "files without a record are removed once they are old; a download that just started is left alone")
        expect(files.fileExists(atPath: store.imgURL(validated.validated!).path),
            "the workspace of a usable validated download stays")

        // Renewal: keeping again restarts the 7 days.
        let resume = MapDownloadResumeStore(now: { clock.now })
        resume.enableDisk(store, restoring: live)
        let key = MapDownloadResumeKey(packageID: longer.packageID, artifactID: longer.artifactID,
                                       sourceURL: longer.sourceURL)
        guard let taken = resume.take(key) else { return fail("a kept partial download is restored after launch") }
        expect(taken.bytes == 10 && KeptDownloadStore.regularFileSize(taken.fileURL) == 10
            && taken.validator.etag == "\"v1\"" && taken.host == "resume.example",
            "a restored partial file is cut back to its confirmed bytes and keeps its validator and host")
        clock.now = clock.now.addingTimeInterval(6 * 24 * 60 * 60)
        resume.keep(taken, for: key)
        clock.now = clock.now.addingTimeInterval(2 * 24 * 60 * 60)
        expect(Set(store.load().map(\.id)) == [longer.id],
            "bytes added on day 6 renew the 7 days; downloads that were not touched expire")
        clock.now = clock.now.addingTimeInterval(KeptDownloadStore.lifetime)
        expect(store.load().isEmpty && resume.take(key) == nil, "the renewed download expires 7 days later")
    }

    static func testKeptDownloadLimitAndDelete() {
        let clock = Clock()
        let store = keptStore(clock, limit: 25)
        defer { try? FileManager.default.removeItem(at: store.directory.deletingLastPathComponent()) }
        let oldest = keepPartial(store, packageID: "oldest", keptAt: clock.now.addingTimeInterval(-300))
        let older = keepPartial(store, packageID: "older", keptAt: clock.now.addingTimeInterval(-200))
        let newer = keepPartial(store, packageID: "newer", keptAt: clock.now.addingTimeInterval(-100))
        expect(store.totalBytes() == 30, "the size of kept downloads is their size on disk")
        store.protect(packageIDs: ["oldest"])
        store.enforceLimit()
        expect(Set(store.records().map(\.id)) == [oldest.id, newer.id],
            "over the limit the oldest download goes first, never one the running operation uses")
        store.protect(packageIDs: [])
        _ = older
        let validated = keepValidated(store, packageID: "valid", keptAt: clock.now)
        let workspace = store.workspaceURL(validated.validated!.workspace)
        store.enforceLimit()
        expect(Set(store.records().map(\.id)) == [newer.id, validated.id], "the limit counts validated downloads too")

        let resume = MapDownloadResumeStore(now: { clock.now })
        resume.enableDisk(store, restoring: store.load())
        resume.purgeAll()
        store.removeAll()
        expect(store.records().isEmpty && !FileManager.default.fileExists(atPath: workspace.path)
            && !FileManager.default.fileExists(atPath: store.directory.path) && resume.count == 0,
            "Delete removes every kept download with its files")
    }

    /// Quit and launch: the second "launch" has new stores and only the files.
    static func testDownloadContinuesAfterRelaunch() async {
        let clock = Clock()
        let disk = keptStore(clock)
        defer { try? FileManager.default.removeItem(at: disk.directory.deletingLastPathComponent()) }
        let first = MapDownloadResumeStore(now: { clock.now })
        first.enableDisk(disk)
        ResumableServerProtocol.configure(.init(body: body, failAfter: [6 * 1024 * 1024]))
        guard case .failure = await attempt(first) else { return fail("the first download fails mid-way") }
        let records = disk.load()
        guard records.count == 1, let confirmed = records[0].partial?.confirmedBytes else {
            return fail("a stopped download leaves one record on disk")
        }
        expect(confirmed >= MapDownloadResumeStore.minimumResumableBytes && confirmed <= 6 * 1024 * 1024
            && KeptDownloadStore.regularFileSize(disk.partialFileURL(id: records[0].id)) == confirmed,
            "the record holds the bytes that are on disk")

        let second = MapDownloadResumeStore(now: { clock.now })
        second.enableDisk(disk, restoring: records)
        guard case .success(let data) = await attempt(second) else { return fail("the download continues after a relaunch") }
        let requests = ResumableServerProtocol.requests
        expect(requests.count == 2 && requests[1].range == "bytes=\(confirmed)-" && requests[1].ifRange == "\"v1\"",
            "after a relaunch the download continues from the confirmed bytes with If-Range")
        expect(data == body, "the file completed after a relaunch is byte-identical to the provider file")
        expect(disk.records().isEmpty, "a completed download leaves no record")
    }

    static func testContentRangeParsing() {
        func response(_ range: String) -> HTTPURLResponse {
            HTTPURLResponse(url: sourceURL, statusCode: 206, httpVersion: "HTTP/1.1",
                            headerFields: ["Content-Range": range])!
        }
        expect(MapPartialDownload.contentRange(response("bytes 10-19/20"))! == (10, 19, 20), "a valid range parses")
        expect(MapPartialDownload.contentRange(response("bytes 10-25/20")) == nil, "an end beyond the size is rejected")
        expect(MapPartialDownload.contentRange(response("bytes */20")) == nil, "an unsatisfied range is rejected")
        expect(MapPartialDownload.contentRange(response("items 1-2/3")) == nil, "a non-byte unit is rejected")
    }

    static func fail(_ message: String) {
        fputs("FAIL: \(message)\n", stderr)
        exit(1)
    }

    static func expect(_ condition: @autoclosure () -> Bool, _ message: String) {
        guard condition() else { fail(message); return }
        print("PASS: \(message)")
    }
}

final class ProgressLog: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: [MapDownloadProgress] = []
    func append(_ value: MapDownloadProgress) { lock.withLock { stored.append(value) } }
    var values: [MapDownloadProgress] { lock.withLock { stored } }
}

final class SleepLog: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: [TimeInterval] = []
    func append(_ value: TimeInterval) { lock.withLock { stored.append(value) } }
    var values: [TimeInterval] { lock.withLock { stored } }
}

final class Clock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = Date(timeIntervalSince1970: 1_800_000_000)
    var now: Date {
        get { lock.withLock { value } }
        set { lock.withLock { value = newValue } }
    }
}
