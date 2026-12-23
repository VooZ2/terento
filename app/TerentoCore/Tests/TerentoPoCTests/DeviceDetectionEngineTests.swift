import Foundation

extension Bundle { static var module: Bundle { .main } }

/// Scripted USB/MTP boundary. No device, network or file system is touched.
private final class ScriptedDetectionTransport: DeviceSnapshotReader, GarminUSBDeviceCounter,
    DevicePresenceReader, @unchecked Sendable {
    private let lock = NSLock()
    private var usbCount: Int
    private var snapshotResults: [Result<DeviceSnapshot, Error>]
    private var presenceError: Error?
    private(set) var snapshotCalls = 0
    private var readDelays: [TimeInterval] = []

    init(usbCount: Int, snapshots: [Result<DeviceSnapshot, Error>] = []) {
        self.usbCount = usbCount
        self.snapshotResults = snapshots
    }

    func setUSBCount(_ count: Int) { lock.withLock { usbCount = count } }
    func setPresenceError(_ error: Error?) { lock.withLock { presenceError = error } }
    func enqueue(_ result: Result<DeviceSnapshot, Error>) { lock.withLock { snapshotResults.append(result) } }
    /// The next read takes this long unless it is cancelled, like a killed helper.
    func delayNextRead(_ seconds: TimeInterval) { lock.withLock { readDelays.append(seconds) } }
    var calls: Int { lock.withLock { snapshotCalls } }

    func countGarminUSBDevices() throws -> Int { lock.withLock { usbCount } }

    func readSnapshot() throws -> DeviceSnapshot {
        let delay = lock.withLock { readDelays.isEmpty ? 0 : readDelays.removeFirst() }
        let end = Date().addingTimeInterval(delay)
        while Date() < end {
            if Task<Never, Never>.isCancelled {
                lock.withLock { snapshotCalls += 1 }
                throw nativeSnapshotError(0, kind: .cancelled)
            }
            Thread.sleep(forTimeInterval: 0.02)
        }
        let next: Result<DeviceSnapshot, Error> = lock.withLock {
            snapshotCalls += 1
            return snapshotResults.isEmpty ? .failure(MTPTransportError.readFailed("No MTP device connected"))
                : snapshotResults.removeFirst()
        }
        return try next.get()
    }

    func readPresence() throws -> DevicePresence {
        try lock.withLock {
            if let presenceError { throw presenceError }
            guard usbCount == 1 else {
                if usbCount == 0 { throw MTPTransportError.deviceAbsent }
                throw MTPTransportError.multipleGarminDevices
            }
            return DevicePresence(vendorID: 0x091e, productID: 0)
        }
    }
}

private func nativeSnapshotError(_ code: Int32, kind: InstallationFailureContext.ResultKind = .nativeError) -> Error {
    InstallationTransportError.contextual(failure: .operationFailed,
        message: "The device operation could not be completed.", createdItemID: nil,
        context: InstallationFailureContext(boundary: .initialSnapshot, classificationSource: .native,
            devicePresence: .unknown, operation: .snapshot, executionMode: .worker, resultKind: kind,
            nativeCodeNamespace: kind == .nativeError ? .terentoSnapshot : nil,
            nativeResultCode: kind == .nativeError ? code : nil))
}

private let watch = DeviceSnapshot(manufacturer: "Garmin", model: "fenix 8 - 47mm", deviceVersion: "fixture",
    vendorID: 0x091e, productID: 0x51b8,
    storages: [StorageInfo(id: 1, description: "Internal", volumeIdentifier: "", maximumCapacity: 32_000, freeSpace: 20_000)],
    serialNumber: "1234567890")

@MainActor
private func makeEngine(_ transport: ScriptedDetectionTransport, outcomes: OutcomeRecorder,
                        usbChanges: USBChangeSignal? = nil) -> DeviceEngine {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let engine = DeviceEngine(transport: transport, operationGate: MTPOperationGate(),
        compatibilityStatusClient: CompatibilityStatusClient(
            cache: CompatibilityStatusCache(fileURL: root.appendingPathComponent("compatibility.json")),
            dataLoader: { _ in throw URLError(.notConnectedToInternet) }),
        installationAuthorizationClient: InstallationAuthorizationClient(dataLoader: { _ in
            throw URLError(.notConnectedToInternet)
        }), usbChangeSignal: usbChanges)
    engine.connectOutcomeHandler = { outcomes.values.append($0) }
    return engine
}

private let fixtureWatch = DeviceSnapshot(manufacturer: "Garmin", model: "fenix 8 - 47mm", deviceVersion: "fixture",
    vendorID: 0x091e, productID: 0x51b8, storages: [], serialNumber: "1234567890")

/// First policy request waits and then fails offline; later requests succeed.
private actor PolicyResponses {
    private var released = false
    private var calls = 0
    func release() { released = true }
    func next(request: URLRequest, policy: Data) async throws -> (Data, URLResponse) {
        calls += 1
        if calls == 1 {
            while !released { try await Task.sleep(for: .milliseconds(10)) }
            throw URLError(.notConnectedToInternet)
        }
        return (policy, HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil,
            headerFields: ["Content-Type": "application/json"])!)
    }
}

@MainActor
private final class OutcomeRecorder {
    var values: [DeviceConnectOutcome] = []
}

@MainActor
private func waitUntil(_ seconds: Double, _ condition: () -> Bool) async -> Bool {
    let deadline = Date().addingTimeInterval(seconds)
    while Date() < deadline {
        if condition() { return true }
        try? await Task.sleep(for: .milliseconds(20))
    }
    return condition()
}

private final class CallCounter: @unchecked Sendable {
    private let lock = NSLock()
    private var count = 0
    func increment() { lock.withLock { count += 1 } }
    var value: Int { lock.withLock { count } }
}

private final class RequestRecorder: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: [MTPFinishingWorker.Request] = []
    func record(_ request: MTPFinishingWorker.Request) { lock.withLock { stored.append(request) } }
    var requests: [MTPFinishingWorker.Request] { lock.withLock { stored } }
}

@main
struct DeviceDetectionEngineTests {
    static func check(_ condition: Bool, _ message: String) {
        guard condition else {
            print("FAIL: \(message)")
            exit(1)
        }
        print("PASS: \(message)")
    }

    @MainActor static func main() async {
        await testNoWatchStaysCalm()
        await testWatchAppearsLater()
        await testMultipleDevicesThenRecovery()
        await testNativeMultipleAndBusyClassification()
        await testBusyEventStartsOneNewCheck()
        await testReconnectDuringReadStartsNewRead()
        await testReadThatOutlivesUSBChangeBrieflyIsKept()
        await testStoppedRespondingThenReplug()
        await testUnexpectedDisconnectRestartsDiscovery()
        await testAuthorizationResolvesAndRetries()
        testClassifier()
        testBoundedReadDeadlines()
        testBoundedScanReaderStopsAfterDeadline()
        testBoundedScanReaderPrefixes()
        testBoundedDetectionSnapshotKeepsIdentity()
        testUnresponsiveWatchReadGuard()
        testStalledReadClassification()
        testStalledScanReadRepeatsOnce()
        testStalledReadRepeatReportsTheStall()
        testStalledConnectReadRepeatsOnce()
        testMapReadStepTraceLines()
        print("PASS: device detection engine")
    }

    @MainActor static func testNoWatchStaysCalm() async {
        let transport = ScriptedDetectionTransport(usbCount: 0)
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.readDevice()
        try? await Task.sleep(for: .milliseconds(1_600))
        check(engine.state == .detecting && engine.detectionPhase == .waitingForWatch,
              "without a Garmin the engine stays in the calm waiting state")
        check(transport.calls == 0, "no libmtp snapshot is attempted without a Garmin on USB")
        check(engine.userErrorMessage == nil && outcomes.values.isEmpty && !engine.hasWaitedWithoutUSB,
              "waiting shows no error and reports nothing")
        engine.cancelReadDevice()
    }

    @MainActor static func testWatchAppearsLater() async {
        let transport = ScriptedDetectionTransport(usbCount: 0, snapshots: [.success(watch)])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        try? await Task.sleep(for: .milliseconds(700))
        transport.setUSBCount(1)
        check(await waitUntil(4) { engine.hasConnectedDevice }, "plugging the device in later connects without a click")
        check(outcomes.values == [.connected] && engine.lastConnectOutcome == .connected, "connected outcome is exposed once")
    }

    @MainActor static func testMultipleDevicesThenRecovery() async {
        let transport = ScriptedDetectionTransport(usbCount: 2, snapshots: [.success(watch)])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        check(await waitUntil(2) { engine.detectionPhase == .needsAttention(.multipleDevices) },
              "two Garmins are shown immediately")
        check(transport.calls == 0 && engine.state == .detecting, "two Garmins do not open a native session")
        transport.setUSBCount(1)
        check(await waitUntil(5) { engine.hasConnectedDevice }, "unplugging the second Garmin continues automatically")
        check(outcomes.values == [.multipleDevices, .connected], "multiple devices then connected are reported")
    }

    @MainActor static func testNativeMultipleAndBusyClassification() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [
            .failure(nativeSnapshotError(-5)), .failure(nativeSnapshotError(-5))
        ])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        check(await waitUntil(6) { engine.detectionPhase == .needsAttention(.busy) },
              "repeated session-open failures are shown as busy while polling continues")
        check(engine.state == .detecting, "busy keeps detecting so quitting the other app reconnects")
        transport.enqueue(.success(watch))
        check(await waitUntil(6) { engine.hasConnectedDevice }, "a freed device connects automatically")
        check(outcomes.values == [.busy, .connected], "busy then connected are reported")
    }

    /// After a final BUSY an event starts one new check; nothing does after
    /// another failure, and nothing does without an event.
    @MainActor static func testBusyEventStartsOneNewCheck() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [
            .failure(nativeSnapshotError(-5)), .failure(nativeSnapshotError(-5))
        ])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.setPresenceMonitoringEnabled(false)
        engine.retryAfterBusyEvent("An app quit")
        check(engine.state != .detecting && transport.calls == 0, "an event starts no check before a failure")
        engine.readDevice()
        check(await waitUntil(6) { engine.detectionPhase == .needsAttention(.busy) }, "the device reads as busy")
        engine.finishDetectionFailureForTesting(.busy)
        check(engine.state == .failed && engine.connectFailure?.outcome == .busy, "the connection window ends as busy")
        let callsAtFailure = transport.calls
        try? await Task.sleep(for: .milliseconds(2_500))
        check(transport.calls == callsAtFailure && engine.state == .failed, "a final busy failure starts no check by itself")
        transport.enqueue(.success(watch))
        engine.retryAfterBusyEvent("An app quit")
        check(await waitUntil(6) { engine.hasConnectedDevice } && engine.connectFailure == nil,
              "one event after a final busy failure reconnects without Try again")

        let stalled = ScriptedDetectionTransport(usbCount: 1, snapshots: [.failure(nativeSnapshotError(0, kind: .timeout))])
        let other = makeEngine(stalled, outcomes: OutcomeRecorder())
        other.setPresenceMonitoringEnabled(false)
        other.readDevice()
        check(await waitUntil(3) { other.state == .failed }, "a stalled read ends detection")
        let stalledCalls = stalled.calls
        other.retryAfterBusyEvent("An app quit")
        check(other.state == .failed && stalled.calls == stalledCalls, "an event starts no check after another failure")
    }

    @MainActor static func testReconnectDuringReadStartsNewRead() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [.success(watch)])
        transport.delayNextRead(60)
        let outcomes = OutcomeRecorder()
        let usbChanges = USBChangeSignal()
        let engine = makeEngine(transport, outcomes: outcomes, usbChanges: usbChanges)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        try? await Task.sleep(for: .milliseconds(1_200))
        usbChanges.notify()
        usbChanges.notify()
        check(await waitUntil(9) { engine.hasConnectedDevice },
              "a watch that reconnects during a hung read is read again without a click")
        check(transport.calls == 2 && outcomes.values == [.connected] && engine.connectFailure == nil,
              "the stopped read is not reported as a failure")
    }

    @MainActor static func testReadThatOutlivesUSBChangeBrieflyIsKept() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [.success(watch)])
        transport.delayNextRead(3)
        let outcomes = OutcomeRecorder()
        let usbChanges = USBChangeSignal()
        let engine = makeEngine(transport, outcomes: outcomes, usbChanges: usbChanges)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        try? await Task.sleep(for: .milliseconds(1_200))
        usbChanges.notify()
        check(await waitUntil(6) { engine.hasConnectedDevice }, "a read that ends soon after a USB change connects")
        check(transport.calls == 1, "a USB change alone does not stop a working read")
    }

    @MainActor static func testStoppedRespondingThenReplug() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [
            .failure(nativeSnapshotError(0, kind: .timeout))
        ])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        check(await waitUntil(3) { engine.state == .failed }, "a bounded read deadline ends detection")
        check(engine.connectFailure?.title == "Your device isn't responding"
                && engine.connectFailure?.steps.first?.text == "Unplug the device and wait 5 seconds"
                && engine.userErrorMessage == engine.connectFailure?.text,
              "a stalled device shows the unplug-and-replug recovery message")
        check(outcomes.values == [.failed], "a stalled read reports failed")
        transport.enqueue(.success(watch))
        transport.setUSBCount(0)
        try? await Task.sleep(for: .milliseconds(1_300))
        transport.setUSBCount(1)
        check(await waitUntil(6) { engine.hasConnectedDevice }, "replugging after a failure restarts discovery automatically")
        check(engine.connectFailure == nil && engine.userErrorMessage == nil, "a new episode clears the failure message")
    }

    @MainActor static func testUnexpectedDisconnectRestartsDiscovery() async {
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [.success(watch)])
        let outcomes = OutcomeRecorder()
        let engine = makeEngine(transport, outcomes: outcomes)
        engine.readDevice()
        check(await waitUntil(3) { engine.hasConnectedDevice }, "fixture device connects")
        transport.setUSBCount(0)
        check(await waitUntil(4) { engine.state == .detecting && engine.detectionPhase == .waitingForWatch },
              "an unexpected disconnect returns to calm discovery")
        check(engine.disconnectNotice != nil && outcomes.values == [.connected, .disconnected],
              "the waiting screen explains the disconnect and the outcome is reported")
        transport.enqueue(.success(watch))
        transport.setUSBCount(2)
        check(await waitUntil(4) { engine.detectionPhase == .needsAttention(.multipleDevices) },
              "a second Garmin is shown as its own issue, not a disconnect")
        transport.setUSBCount(1)
        check(await waitUntil(5) { engine.hasConnectedDevice }, "the remaining device reconnects automatically")
        engine.setPresenceMonitoringEnabled(false)
    }

    static func testBoundedReadDeadlines() {
        check(MTPFinishingWorker.inventoryTimeout(expectedObjectCount: 0) == 60, "an empty device keeps the 60 s inventory floor")
        check(MTPFinishingWorker.inventoryTimeout(expectedObjectCount: 1_000) == 90, "inventory bound adds 30 ms per observed object")
        check(MTPFinishingWorker.inventoryTimeout(expectedObjectCount: 12_000) == 420, "a heavy 12k-object device gets 7 minutes")
        check(MTPFinishingWorker.inventoryTimeout(expectedObjectCount: 100_000) == 600, "inventory bound is capped at 10 minutes")
        check(MTPFinishingWorker.inventoryTimeout(expectedObjectCount: nil) == 600, "an unobserved device assumes the native maximum")
        check(MTPFinishingWorker.prefixTimeout(expectedObjectCount: 1_000, fileCount: 4) == 110, "prefix bound covers the walk plus each header")
        check(MTPFinishingWorker.timeout(for: .init(operation: .deviceSnapshot), sampleTimeout: 600) == 90, "detection snapshot has a finite bound")
        check(MTPFinishingWorker.timeout(for: .init(operation: .scanInventory, expectedObjectCount: 2_000), sampleTimeout: 600) == 120, "scan inventory uses the scaled bound")
        check(MTPFinishingWorker.timeout(for: .init(operation: .snapshot), sampleTimeout: 600) == 45, "post-write snapshot bound is unchanged")
        check(MTPFinishingWorker.timeout(for: .init(operation: .inventory), sampleTimeout: 600) == 60, "pre-write inventory without a baseline keeps 60 s")
        check(MTPFinishingWorker.timeout(for: .init(operation: .samples), sampleTimeout: 900) == 600, "existing sample bound is unchanged")
        check(MTPFinishingWorker.removalConfirmTimeLimit(expectedObjectCount: nil) == 60, "Remove's confirm limit without a baseline is 60 s")
        check(MTPFinishingWorker.removalConfirmTimeLimit(expectedObjectCount: 2_000) == 120, "Remove's confirm limit scales like the read before the delete")
        check(MTPFinishingWorker.timeout(for: .init(operation: .inventory, timeLimit: 5), sampleTimeout: 600) == 5, "a caller's time limit shortens the bound")
        check(MTPFinishingWorker.timeout(for: .init(operation: .inventory, timeLimit: 900), sampleTimeout: 600) == 60, "a caller's time limit never extends the bound")
        check(FinishingTrace.safeLine("FINISH_TRACE swift t=1 event=removal_step step=confirm_end outcome=timed_out elapsed=60.0 wall=1763786048.123") != nil,
              "Remove steps reach finishing.log with their time")
        check(FinishingTrace.safeLine("FINISH_TRACE swift event=removal_step step=remove_result result=DELETE_FAILED_POST_VERIFY outcome=failed") != nil,
              "the Remove result is logged")
        check(FinishingTrace.safeLine("FINISH_TRACE swift event=removal_step step=/GARMIN/x.img") == nil,
              "a Remove step never carries a path")
        for operation in ["deviceSnapshot", "scanInventory", "prefixes"] {
            check(FinishingTrace.safeLine("FINISH_TRACE swift event=operation_begin operation=\(operation)") != nil,
                  "trace accepts the \(operation) worker operation")
        }
        let empty = try? JSONEncoder().encode(MTPFinishingWorker.Response())
        for operation in [MTPFinishingWorker.Operation.deviceSnapshot, .scanInventory, .prefixes] {
            check((try? MTPFinishingWorker.decodeResponse(empty!, operation: operation)) == nil,
                  "\(operation) rejects a response without its payload")
        }
    }

    static func timeoutError(_ operation: MTPFinishingWorker.Operation) -> Error {
        MTPFinishingWorker.failure(for: operation, kind: .timeout)
    }

    static func testBoundedScanReaderStopsAfterDeadline() {
        let calls = CallCounter()
        let reader = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: nil,
            worker: { request in
                calls.increment()
                if request.operation == .scanInventory { throw timeoutError(.scanInventory) }
                return MTPFinishingWorker.Response(files: [])
            }, sleep: { _ in })
        check((try? reader.readFileInventory()) == nil, "a stalled inventory read fails")
        check(reader.stoppedRespondingError != nil, "the scan remembers that the device stopped responding")
        check(calls.value == 1, "a read ended by the helper's bound is not repeated in a second helper")
        let file = DeviceFile(itemID: 2, parentID: 1, storageID: 1, path: "/GARMIN/a.img", filename: "a.img", sizeBytes: 9, isFolder: false)
        check((try? reader.readFilePrefix(for: file, maxLength: 4096)) == nil && calls.value == 1,
              "later reads fail immediately instead of starting another bounded worker")
        check(!StalledReadRepeat.isStall(timeoutError(.deviceSnapshot)) && StalledReadRepeat.isStall(stalledError(.scanInventory))
              && !StalledReadRepeat.isStall(sessionBusyError()),
              "only a USB transfer that timed out inside a session is repeated")
    }

    static func testBoundedScanReaderPrefixes() {
        let files = (0..<3).map { DeviceFile(itemID: UInt32($0 + 2), parentID: 1, storageID: 1,
            path: "/GARMIN/m\($0).img", filename: "m\($0).img", sizeBytes: 9_000, isFolder: false) }
        let observed = RequestRecorder()
        let reader = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: nil,
            worker: { request in
                observed.record(request)
                if request.operation == .scanInventory {
                    return MTPFinishingWorker.Response(files: Array(repeating: files[0], count: 2_000))
                }
                return MTPFinishingWorker.Response(prefixes: [.init(index: 0, bytes: Data([1, 2])), .init(index: 2, bytes: Data([3]))])
            })
        _ = try? reader.readFileInventory()
        let prefixes = try? reader.readFilePrefixes(for: files, maxLength: 4096)
        check(prefixes?[files[0].stableIdentity] == [1, 2] && prefixes?[files[2].stableIdentity] == [3]
              && prefixes?[files[1].stableIdentity] == nil, "prefix results map back by stable identity")
        let prefixRequest = observed.requests.last
        check(prefixRequest?.operation == .prefixes && prefixRequest?.files == files && prefixRequest?.length == 4096,
              "prefix requests carry the same stable descriptors and header length")
        check(prefixRequest?.expectedObjectCount == 2_000, "the observed object count scales the prefix bound")
        let oversized = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: 10,
            worker: { _ in MTPFinishingWorker.Response(prefixes: [.init(index: 0, bytes: Data(count: 5_000))]) })
        check((try? oversized.readFilePrefixes(for: [files[0]], maxLength: 4096)) == nil, "an oversized header is rejected")
    }

    static func testBoundedDetectionSnapshotKeepsIdentity() {
        let transport = BoundedDeviceTransport(operationGate: MTPOperationGate(), worker: { request in
            precondition(request.operation == .deviceSnapshot)
            return MTPFinishingWorker.Response(snapshot: DeviceSnapshot(manufacturer: "Garmin", model: "fenix 8 - 47mm",
                deviceVersion: "1", vendorID: 0x091e, productID: 0x51b8, storages: [], serialNumber: "1234567890",
                garminDeviceXMLStatus: .available, garminDeviceXML: Data("<Device/>".utf8)))
        })
        let snapshot = try? transport.readSnapshot()
        check(snapshot?.serialNumber == "1234567890" && snapshot?.garminDeviceXMLStatus == .available
              && snapshot?.garminDeviceXML == Data("<Device/>".utf8), "the bounded detection snapshot keeps every identity field")
        let deadlineReads = CallCounter()
        let stalled = BoundedDeviceTransport(operationGate: MTPOperationGate(),
                                             worker: { _ in deadlineReads.increment(); throw timeoutError(.deviceSnapshot) },
                                             sleep: { _ in })
        do {
            _ = try stalled.readSnapshot()
            check(false, "a stalled detection snapshot must fail")
        } catch {
            check(DeviceDetectionErrorClassifier.classify(error) == .stoppedResponding, "a detection deadline is classified as stopped responding")
        }
        check(deadlineReads.value == 1, "a connect read ended by the helper's bound is not repeated")
    }

    /// Install-path reads: after the watch stopped answering, the file-by-file
    /// header repeat opens no further sessions.
    static func testUnresponsiveWatchReadGuard() {
        final class ScriptedReader: DeviceFileReader, @unchecked Sendable {
            let calls = CallCounter()
            let batchError: Error
            let singleError: Error?
            init(batchError: Error, singleError: Error? = nil) {
                self.batchError = batchError
                self.singleError = singleError
            }
            func readFileInventory() throws -> [DeviceFile] { calls.increment(); return [] }
            func readFilePrefix(for file: DeviceFile, maxLength: Int) throws -> [UInt8] {
                calls.increment()
                if let singleError { throw singleError }
                return [1]
            }
            func readFilePrefixes(for files: [DeviceFile], maxLength: Int) throws -> [DeviceFileIdentity: [UInt8]] {
                calls.increment()
                throw batchError
            }
        }
        let files = (0..<3).map { DeviceFile(itemID: UInt32($0 + 2), parentID: 1, storageID: 1,
            path: "/GARMIN/m\($0).img", filename: "m\($0).img", sizeBytes: 9_000, isFolder: false) }
        func nativeError(_ code: Int32, category: Int32) -> Error {
            MTPTransport.nativeReadError(message: "read failed", result: code, operation: .filePrefix,
                namespace: .terentoFilePrefix, boundary: .initialInventory, category: category)
        }
        // What `GarminMapScanner` does after a failed batch.
        func headers(_ reader: UnresponsiveWatchReadGuard) -> Int {
            if (try? reader.readFilePrefixes(for: files, maxLength: 4096)) != nil { return files.count }
            return files.filter { (try? reader.readFilePrefix(for: $0, maxLength: 4096)) != nil }.count
        }

        let stalled = ScriptedReader(batchError: nativeError(-27, category: 0))
        let stalledGuard = UnresponsiveWatchReadGuard(reader: stalled)
        check(headers(stalledGuard) == 0 && stalled.calls.value == 1 && stalledGuard.unresponsiveError != nil,
              "after a stalled header read no file is read in a new session")
        check((try? stalledGuard.readFileInventory()) == nil && stalled.calls.value == 1,
              "every later read of that reader fails at once")

        let unreadable = ScriptedReader(batchError: nativeError(-3, category: 5))
        let unreadableGuard = UnresponsiveWatchReadGuard(reader: unreadable)
        check(headers(unreadableGuard) == 3 && unreadable.calls.value == 4 && unreadableGuard.unresponsiveError == nil,
              "one unreadable header still gets the file-by-file read")

        // Session open failures: refused at once (busy) keeps the repeats; an
        // open that failed only after the limit ends them.
        let origin = ContinuousClock.now
        for (seconds, expectedCalls) in [(1, 4), (10, 2)] {
            let ticks = CallCounter()
            let closed = ScriptedReader(batchError: nativeError(-3, category: 0), singleError: nativeError(-2, category: 2))
            let closedGuard = UnresponsiveWatchReadGuard(reader: closed, now: {
                ticks.increment()
                // Each read asks twice: start, then end `seconds` later.
                return origin.advanced(by: .seconds(ticks.value % 2 == 0 ? seconds : 0))
            })
            check(headers(closedGuard) == 0 && closed.calls.value == expectedCalls
                  && (closedGuard.unresponsiveError != nil) == (seconds >= 10),
                  "a session that could not be opened after \(seconds) s leads to \(expectedCalls) reads")
        }
    }

    /// `TERENTO_MTP_READ_STALLED` from the helper: a USB transfer timed out.
    static func stalledError(_ operation: MTPFinishingWorker.Operation,
                             namespace: InstallationFailureContext.NativeCodeNamespace = .terentoInventory,
                             code: Int32 = -27) -> Error {
        let native = MTPTransport.nativeReadError(message: "The device stopped responding", result: code,
            operation: .inventory, namespace: namespace, boundary: .initialInventory, category: 4)
        return MTPFinishingWorker.failure(for: operation, kind: .nativeError, native: native.failureContext)
    }

    static func sessionBusyError() -> Error {
        let native = MTPTransport.nativeReadError(message: "Garmin MTP device could not be opened", result: -5,
            operation: .snapshot, namespace: .terentoSnapshot, boundary: .initialSnapshot, category: 2)
        return MTPFinishingWorker.failure(for: .deviceSnapshot, kind: .nativeError, native: native.failureContext)
    }

    static func testStalledReadClassification() {
        for namespace in [InstallationFailureContext.NativeCodeNamespace.terentoSnapshot, .terentoInventory, .terentoFilePrefix] {
            check(DeviceDetectionErrorClassifier.classify(stalledError(.scanInventory, namespace: namespace)) == .stoppedResponding,
                  "a stalled \(namespace.rawValue) read means the device stopped responding")
        }
        check(DeviceDetectionErrorClassifier.classify(stalledError(.samples, namespace: .terentoMapVerify)) != .stoppedResponding,
              "-27 is a read stall only in the read-only namespaces")
        check(DeviceDetectionErrorClassifier.classify(stalledError(.scanInventory, code: -3)) != .stoppedResponding,
              "an ordinary inventory failure is not a stall")
        check(MapReadLog.outcome(stalledError(.scanInventory)) == "stalled"
              && MapReadLog.outcome(timeoutError(.scanInventory)) == "timed_out"
              && MapReadLog.outcome(sessionBusyError()) == "failed", "read steps name how a read ended")
    }

    static func testStalledScanReadRepeatsOnce() {
        let calls = CallCounter()
        let repeats = CallCounter()
        let waits = RequestRecorder()
        let reader = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: nil,
            worker: { request in
                calls.increment()
                if request.operation == .scanInventory, calls.value == 1 { throw stalledError(.scanInventory) }
                if request.operation == .prefixes { throw stalledError(.prefixes, namespace: .terentoFilePrefix) }
                return MTPFinishingWorker.Response(files: [])
            }, onRepeat: { repeats.increment() },
            sleep: { delay in waits.record(.init(operation: .inventory, timeLimit: delay)) })
        check((try? reader.readFileInventory()) != nil, "the repeat in a new session can still read the watch")
        check(calls.value == 2 && repeats.value == 1, "a stalled read is repeated exactly once")
        check(waits.requests.map(\.timeLimit) == [StalledReadRepeat.delay], "the repeat waits once before the new session")
        check(reader.stoppedRespondingError == nil, "a successful repeat does not mark the scan as stopped")
        let file = DeviceFile(itemID: 2, parentID: 1, storageID: 1, path: "/GARMIN/a.img", filename: "a.img", sizeBytes: 9, isFolder: false)
        check((try? reader.readFilePrefix(for: file, maxLength: 4096)) == nil, "a second stall fails the read")
        check(calls.value == 3 && repeats.value == 1, "one scan uses at most one repeat")
        check(reader.stoppedRespondingError != nil, "the second stall ends the scan as stopped responding")

        let plain = CallCounter()
        let failing = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: nil,
            worker: { _ in plain.increment(); throw MTPFinishingWorker.failure(for: .scanInventory, kind: .processExit) },
            sleep: { _ in })
        check((try? failing.readFileInventory()) == nil && plain.value == 1, "an ordinary failure is never repeated")
    }

    static func testStalledReadRepeatReportsTheStall() {
        let calls = CallCounter()
        let reader = BoundedMapScanReader(operationGate: MTPOperationGate(), lifecycleLease: nil, expectedObjectCount: nil,
            worker: { _ in
                calls.increment()
                if calls.value == 1 { throw stalledError(.scanInventory) }
                throw sessionBusyError()
            }, sleep: { _ in })
        do {
            _ = try reader.readFileInventory()
            check(false, "a repeat that cannot open the watch fails")
        } catch {
            check(DeviceDetectionErrorClassifier.classify(error) == .stoppedResponding,
                  "the user sees that the watch stopped answering, not that it is busy")
        }
        var cancelledCalls = 0
        do {
            _ = try StalledReadRepeat.run(sleep: { _ in }, cancelled: { true }) { () throws -> Int in
                cancelledCalls += 1
                throw stalledError(.scanInventory)
            }
        } catch {}
        check(cancelledCalls == 1, "a cancelled read is never repeated")
    }

    static func testStalledConnectReadRepeatsOnce() {
        let calls = CallCounter()
        let repeats = CallCounter()
        let transport = BoundedDeviceTransport(operationGate: MTPOperationGate(), worker: { request in
            precondition(request.operation == .deviceSnapshot)
            calls.increment()
            if calls.value == 1 { throw stalledError(.deviceSnapshot, namespace: .terentoSnapshot) }
            return MTPFinishingWorker.Response(snapshot: DeviceSnapshot(manufacturer: "Garmin", model: "fenix 8 - 47mm",
                deviceVersion: "1", vendorID: 0x091e, productID: 0x51b8, storages: []))
        }, onRepeat: { repeats.increment() }, sleep: { _ in })
        check((try? transport.readSnapshot())?.model == "fenix 8 - 47mm" && calls.value == 2 && repeats.value == 1,
              "a stalled connect read is repeated once in a new session")
        let dead = CallCounter()
        let stalled = BoundedDeviceTransport(operationGate: MTPOperationGate(),
            worker: { _ in dead.increment(); throw stalledError(.deviceSnapshot, namespace: .terentoSnapshot) },
            sleep: { _ in })
        check((try? stalled.readSnapshot()) == nil && dead.value == 2, "a connect read is repeated at most once")
    }

    static func testMapReadStepTraceLines() {
        for step in ["scan_begin", "scan_end", "scan_repeat", "connect_repeat", "connect_snapshot_begin",
                     "connect_snapshot_end", "scan_inventory_end", "scan_headers_begin"] {
            check(FinishingTrace.safeLine("FINISH_TRACE swift t=1 pid=2 event=map_read_step step=\(step) outcome=stalled elapsed=20.1 objects=3 files=2 baseline=4 timeout=90 wall=1795313931.251") != nil,
                  "the \(step) read step is kept in the local log")
        }
        check(FinishingTrace.safeLine("FINISH_TRACE swift event=map_read_step step=scan_mapname_end") == nil,
              "an unknown read step is dropped")
        check(FinishingTrace.safeLine("FINISH_TRACE swift event=map_read_step step=scan_end outcome=Andorra") == nil,
              "a read step never carries free text")
        for event in ["device_xml_begin", "device_xml_end", "read_stalled"] {
            check(FinishingTrace.safeLine("FINISH_TRACE native t=1.5 pid=2 event=\(event) offset=0 rc=-27 detail=0 last_verified_end=0 verified_bytes=0") != nil,
                  "the native \(event) step is kept")
        }
        let part = { (operation: MTPFinishingWorker.Operation) in MapReadLog.part(operation) }
        check(part(.deviceSnapshot) == "snapshot" && part(.scanInventory) == "inventory" && part(.prefixes) == "headers",
              "each helper read has a fixed step label")
    }

    @MainActor static func testAuthorizationResolvesAndRetries() async {
        let policyURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../contracts/fixtures/installation-policy.valid.json")
        guard let policyData = try? Data(contentsOf: policyURL) else {
            check(false, "policy fixture is readable")
            return
        }
        let responses = PolicyResponses()
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let transport = ScriptedDetectionTransport(usbCount: 1, snapshots: [.success(fixtureWatch)])
        let engine = DeviceEngine(transport: transport, operationGate: MTPOperationGate(),
            compatibilityStatusClient: CompatibilityStatusClient(
                cache: CompatibilityStatusCache(fileURL: root.appendingPathComponent("compatibility.json")),
                dataLoader: { _ in throw URLError(.notConnectedToInternet) }),
            installationAuthorizationClient: InstallationAuthorizationClient(dataLoader: { request in
                try await responses.next(request: request, policy: policyData)
            }))
        engine.setPresenceMonitoringEnabled(false)
        engine.readDevice()
        check(await waitUntil(3) { engine.hasConnectedDevice }, "policy fixture device connects")
        check(engine.installationAuthorization == .resolving, "a fresh connection starts in Checking…, not a connection error")
        await responses.release()
        check(await waitUntil(3) { engine.installationAuthorization == .blocked(.catalogUnavailable) },
              "an offline policy fetch becomes a retryable Couldn't check")
        engine.retryInstallationAuthorizationIfUnavailable()
        check(engine.installationAuthorization == .resolving, "the catalog timer re-resolves an unavailable policy")
        check(await waitUntil(3) { engine.installationAuthorization.canInstall }, "a successful retry approves the device")
        engine.retryInstallationAuthorizationIfUnavailable()
        check(engine.installationAuthorization.canInstall, "the catalog timer leaves a made decision alone")
        guard let identity = engine.currentInstallationIdentity else {
            check(false, "connected identity is available")
            return
        }
        engine.applyFreshInstallationAuthorization(.blocked(.pending), for: identity)
        check(engine.installationAuthorization == .blocked(.pending), "a download-time rejection becomes the single verdict")
        let other = DeviceIdentity(manufacturer: "Garmin", model: "Other", family: nil, variant: nil,
            usbVendorId: 0x091e, usbProductId: 0x1, firmware: nil, storageCapacity: 0, freeSpace: 0)
        engine.applyFreshInstallationAuthorization(.blocked(.outOfScope), for: other)
        check(engine.installationAuthorization == .blocked(.pending), "a decision for another device is ignored")

        let fresh = [StorageInfo(id: 1, description: "Internal", volumeIdentifier: "", maximumCapacity: 32_000, freeSpace: 7_000)]
        engine.refreshStorage(DeviceStorageObservation(vendorID: 0x091e, productID: 0x51b8,
            serialNumber: "1234567890", storages: fresh))
        check(engine.snapshot?.freeSpace == 7_000 && engine.snapshot?.serialNumber == "1234567890",
              "free space read after an operation replaces the value captured at connect")
        engine.refreshStorage(DeviceStorageObservation(vendorID: 0x091e, productID: 0x51b8,
            serialNumber: "OTHER", storages: [StorageInfo(id: 1, description: "", volumeIdentifier: "",
                maximumCapacity: 1, freeSpace: 1)]))
        check(engine.snapshot?.freeSpace == 7_000, "storage read from another device is ignored")
    }

    static func testClassifier() {
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(-2)) == .notYetEnumerated, "native -2 is not yet enumerated")
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(-3)) == .notYetEnumerated, "native -3 is not yet enumerated")
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(-4)) == .multipleDevices, "native -4 is multiple devices")
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(-5)) == .busy, "native -5 is busy")
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(-10)) == .transient, "storage read failure is transient")
        check(DeviceDetectionErrorClassifier.classify(nativeSnapshotError(0, kind: .timeout)) == .stoppedResponding, "worker deadline is stopped responding")
        check(DeviceDetectionErrorClassifier.classify(MTPTransportError.multipleGarminDevices) == .multipleDevices, "presence multiple-device error")
        check(DeviceDetectionErrorClassifier.classify(MTPTransportError.readFailed("More than one Garmin MTP device detected")) == .multipleDevices, "in-process multiple-device text")
        check(DeviceDetectionErrorClassifier.classify(MTPTransportError.readFailed("No Garmin MTP device detected")) == .notYetEnumerated, "in-process absent text")
    }
}
