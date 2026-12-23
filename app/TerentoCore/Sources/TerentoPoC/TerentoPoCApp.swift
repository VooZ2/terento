import AppKit
import Combine
import SwiftUI

@main
struct TerentoEntryPoint {
    static func main() {
        if MTPFinishingWorker.runIfRequested() { return }
        // Inter and Instrument Sans ship in the app; register them before any view.
        TerentoBundledFonts.register()
        LocalTerentoFailedInstallRecoveryStore.onSetAside = { url in
            Task { @MainActor in TerentoDiagnosticLog.recordRecoveryQuarantine(url) }
        }
        TerentoPoCApp.main()
    }
}

struct TerentoPoCApp: App {
    @NSApplicationDelegateAdaptor(TerentoAppDelegate.self) private var appDelegate
    @StateObject private var deviceEngine: DeviceEngine
    @StateObject private var mapEngine: MapEngine
    @StateObject private var lifecycleViewModel: MapLifecycleViewModel
    @StateObject private var appUpdateController = AppUpdateController()
    @StateObject private var evidenceController: InstallationEvidenceController
    @StateObject private var mapStatisticsController: MapStatisticsEventController
    @Environment(\.openWindow) private var openWindow

    @State private var funnelObserver: AppFunnelStateObserver?
    private let funnel: AppFunnelTelemetryController

    init() {
        let statistics = MapStatisticsEventController()
        let evidence = InstallationEvidenceController()
        // The funnel shares the device-compatibility reporting preference.
        let evidenceStore = evidence.store
        let funnel = AppFunnelTelemetryController(sharingEnabled: {
            VersionedEvidenceConsent.permitsSharing(evidenceStore.consent())
        })
        evidence.onSharingDeclined = { [weak funnel] in funnel?.sharingDeclined() }
        self.funnel = funnel
        let device = DeviceEngine()
        let maps = MapEngine(statisticsController: statistics, evidenceController: evidence, funnel: funnel)
        // One lifecycle model for the app: reopening the main window must not
        // create a second model while an operation is running.
        let lifecycle = MapLifecycleViewModel(deviceEngine: device, mapEngine: maps)
        _evidenceController = StateObject(wrappedValue: evidence)
        _mapStatisticsController = StateObject(wrappedValue: statistics)
        _deviceEngine = StateObject(wrappedValue: device)
        _mapEngine = StateObject(wrappedValue: maps)
        _lifecycleViewModel = StateObject(wrappedValue: lifecycle)
        DeviceOperationActivityMonitor.shared.observe(mapEngine: maps, lifecycle: lifecycle)
        // Launch check of kept downloads (ADR 0035): local files only, no
        // provider contact. The workspace cleanup runs after it so a kept
        // download's workspace is not removed as stale.
        Task.detached(priority: .utility) {
            let kept = KeptDownloadStore.live()
            let records = kept.load()
            MapAcquisitionWorkspace.scavengeStale(keeping: Set(records.compactMap(\.validated?.workspace)))
            MapAcquisitionWorkspace.scavengeStaleTemporaryDownloads()
            MapDownloadResumeStore.shared.enableDisk(kept, restoring: records)
            await maps.restoreKeptDownloads(from: kept, records: records)
        }
    }

    var body: some Scene {
        // A single main window: File > New Window would otherwise create a
        // second view hierarchy with its own selection and plan state.
        Window("Terento", id: "main") {
            ContentView(
                deviceEngine: deviceEngine,
                mapEngine: mapEngine,
                lifecycleViewModel: lifecycleViewModel,
                appUpdateController: appUpdateController,
                evidenceController: evidenceController,
                mapStatisticsController: mapStatisticsController
            )
            .background(TerentoWindowConfigurator())
            .modifier(TerentoPlainTitleBar())
            .task {
                #if !TERENTO_APP_STORE
                appUpdateController.startAutomaticCheck()
                #endif
                if funnelObserver == nil {
                    funnelObserver = AppFunnelStateObserver(funnel: funnel,
                        deviceEngine: deviceEngine, mapEngine: mapEngine)
                }
            }
        }
        .defaultSize(
            width: TerentoWindowPresentation.defaultWidth,
            height: TerentoWindowPresentation.defaultHeight
        )
        .windowResizability(.automatic)
        .windowStyle(.titleBar)
        .commands {
            CommandGroup(replacing: .appInfo) {
                Button("About Terento") {
                    openWindow(id: "about")
                }
                Button("Diagnostics…") {
                    openWindow(id: "diagnostics")
                }
                #if !TERENTO_APP_STORE
                Button("Check for Updates…") {
                    appUpdateController.checkForUpdates()
                }
                #endif
            }
            CommandGroup(replacing: .help) {
                Button("Terento Website") {
                    openExternalURL(TerentoAppLinks.website)
                }
                Button("Troubleshooting") {
                    openExternalURL(TroubleshootingGuide.helpMenuURL)
                }
                Button("Documentation") {
                    openExternalURL(TerentoAppLinks.documentation)
                }
                Divider()
                Button("Send Feedback…") {
                    openExternalURL(TerentoAppLinks.feedbackMail(
                        version: TerentoTelemetryMetadata.version,
                        build: TerentoTelemetryMetadata.build))
                }
                #if TERENTO_APP_STORE
                Button("Rate on App Store") {
                    openExternalURL(TerentoAppLinks.appStoreReview)
                }
                #endif
                Divider()
                Button("Report an Issue") {
                    openExternalURL(TerentoAppLinks.issues)
                }
                #if !TERENTO_APP_STORE
                Button("Send Report…") {
                    openWindow(id: "support-report")
                }
                #endif
                Button("Star on GitHub") {
                    openExternalURL(TerentoAppLinks.repository)
                }
            }
        }
        Window("About Terento", id: "about") {
            AboutTerentoView(appUpdateController: appUpdateController, mapEngine: mapEngine)
                .background(TerentoSecondaryWindowPlacement())
        }
        .defaultSize(width: 560, height: 580)
        .windowResizability(.contentSize)
        .windowStyle(.titleBar)
        Window("Diagnostics", id: "diagnostics") {
            DiagnosticsView(
                deviceEngine: deviceEngine,
                evidenceController: evidenceController,
                mapStatisticsController: mapStatisticsController
            )
            .background(TerentoSecondaryWindowPlacement())
        }
        .defaultSize(width: 560, height: 600)
        .windowResizability(.contentSize)
        .windowStyle(.titleBar)
        #if !TERENTO_APP_STORE
        Window("Send Report", id: "support-report") {
            SupportReportWindow()
                .background(TerentoSecondaryWindowPlacement())
        }
        .windowResizability(.contentSize)
        .windowStyle(.titleBar)
        #endif
    }

    private func openExternalURL(_ url: URL) {
        NSWorkspace.shared.open(url)
    }
}

/// Keeps the Mac awake while maps are downloaded, prepared, written, verified,
/// updated or removed, and tells the app delegate when a device write is
/// active. It observes the engines; it never starts or stops device work.
@MainActor
final class DeviceOperationActivityMonitor {
    static let shared = DeviceOperationActivityMonitor()

    private var cancellables: Set<AnyCancellable> = []
    private var activity: NSObjectProtocol?
    private weak var mapEngine: MapEngine?
    private weak var lifecycle: MapLifecycleViewModel?
    private(set) var isDeviceWriteActive = false

    func observe(mapEngine: MapEngine, lifecycle: MapLifecycleViewModel) {
        self.mapEngine = mapEngine
        self.lifecycle = lifecycle
        cancellables.removeAll()
        // objectWillChange fires before the new value is stored; evaluate on
        // the next main-loop turn.
        mapEngine.objectWillChange
            .merge(with: lifecycle.objectWillChange)
            .receive(on: RunLoop.main)
            .sink { [weak self] _ in self?.refresh() }
            .store(in: &cancellables)
        refresh()
    }

    func applicationWillTerminate() {
        mapEngine?.keepDownloadsForNextLaunch()
        if let activity {
            ProcessInfo.processInfo.endActivity(activity)
            self.activity = nil
        }
    }

    private func refresh() {
        guard let mapEngine, let lifecycle else { return }
        let lifecyclePhases = lifecycle.operations.values.map(\.phase)
        isDeviceWriteActive = DeviceOperationActivityPolicy.writesToDevice(
            mapInstallActive: mapEngine.state == .installing,
            lifecycleOperations: lifecycle.operations.values.map { (action: $0.action, phase: $0.phase) }
        )
        let keepAwake = DeviceOperationActivityPolicy.keepsMacAwake(
            installationPhase: mapEngine.installationPhase,
            mapPreparationActive: mapEngine.state == .acquiringArtifact
                || mapEngine.state == .preparingInstallation
                || mapEngine.state == .installing,
            lifecyclePhases: lifecyclePhases
        )
        if keepAwake, activity == nil {
            activity = ProcessInfo.processInfo.beginActivity(
                options: [.userInitiated, .idleSystemSleepDisabled],
                reason: "Terento is transferring maps with a connected Garmin device."
            )
        } else if !keepAwake, let activity {
            ProcessInfo.processInfo.endActivity(activity)
            self.activity = nil
        }
    }
}

final class TerentoAppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let writeActive = MainActor.assumeIsolated { DeviceOperationActivityMonitor.shared.isDeviceWriteActive }
        guard writeActive else { return .terminateNow }
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Terento is still writing to your device"
        alert.informativeText = "Quitting now can leave an incomplete map."
        alert.addButton(withTitle: "Keep open")
        alert.addButton(withTitle: "Quit anyway")
        return alert.runModal() == .alertFirstButtonReturn ? .terminateCancel : .terminateNow
    }

    func applicationWillTerminate(_ notification: Notification) {
        MainActor.assumeIsolated { DeviceOperationActivityMonitor.shared.applicationWillTerminate() }
    }
}

/// Recent macOS draws a lighter strip across the top of the window. Hiding it
/// makes SwiftUI show the title again, so the title is removed here as well.
private struct TerentoPlainTitleBar: ViewModifier {
    func body(content: Content) -> some View {
        if #available(macOS 15.0, *) {
            content
                .toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
                .toolbar(removing: .title)
        } else {
            content
        }
    }
}

/// SwiftUI's defaultSize is only consulted when macOS has no restored frame.
/// A one-time migration grows the catalog workspace within its screen,
/// while preserving larger restored frames and later user resizing.
private struct TerentoWindowConfigurator: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async {
            guard let window = view.window else { return }

            // The sidebar already shows the name; the Window menu and
            // VoiceOver still read the title.
            window.titleVisibility = .hidden

            let visibleFrame = window.screen?.visibleFrame ?? NSScreen.main?.visibleFrame ?? window.frame
            let minimumFrame = window.frameRect(forContentRect: NSRect(
                origin: .zero,
                size: NSSize(
                    width: TerentoWindowPresentation.minimumWidth,
                    height: TerentoWindowPresentation.minimumHeight
                )
            ))
            window.minSize = NSSize(
                width: min(minimumFrame.width, visibleFrame.width),
                height: min(minimumFrame.height, visibleFrame.height)
            )

            // Supersedes v2's reset and v3's height-only migration. Grow both
            // dimensions once, retaining larger restored frames and later
            // manual resizing. Reopening or changing pages never resizes.
            let migrationKey = "Terento.windowGeometry.catalog.v4"
            guard !UserDefaults.standard.bool(forKey: migrationKey) else { return }
            let currentContent = window.contentRect(forFrameRect: window.frame)
            let desiredContent = NSRect(origin: .zero, size: NSSize(
                width: max(currentContent.width, TerentoWindowPresentation.defaultWidth),
                height: max(currentContent.height, TerentoWindowPresentation.defaultHeight)
            ))
            let desiredFrame = window.frameRect(forContentRect: desiredContent)
            window.setFrame(TerentoWindowFrameLayout.fittedFrame(
                current: window.frame,
                desiredSize: desiredFrame.size,
                visibleFrame: visibleFrame
            ), display: true)
            UserDefaults.standard.set(true, forKey: migrationKey)
            UserDefaults.standard.set(true, forKey: "Terento.windowGeometry.v2")
            UserDefaults.standard.set(true, forKey: "Terento.windowGeometry.catalogHeight.v3")
        }
        return view
    }

    func updateNSView(_ nsView: NSView, context: Context) {}
}

/// Both utility windows open on the active display. Only a new opening is
/// centered: bringing an already visible window forward respects its position.
private struct TerentoSecondaryWindowPlacement: NSViewRepresentable {
    func makeNSView(context: Context) -> PlacementView { PlacementView() }
    func updateNSView(_ nsView: PlacementView, context: Context) {}

    final class PlacementView: NSView {
        private weak var observedWindow: NSWindow?
        private var needsPlacement = true

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            guard observedWindow !== window else { return }
            NotificationCenter.default.removeObserver(self)
            observedWindow = window
            needsPlacement = true
            guard let window else { return }
            NotificationCenter.default.addObserver(
                self, selector: #selector(windowBecameKey(_:)),
                name: NSWindow.didBecomeKeyNotification, object: window
            )
            NotificationCenter.default.addObserver(
                self, selector: #selector(windowWillClose(_:)),
                name: NSWindow.willCloseNotification, object: window
            )
            // Attachment can happen after SwiftUI has already made it key.
            if window.isKeyWindow { placeIfNeeded() }
        }

        @objc private func windowBecameKey(_ notification: Notification) {
            placeIfNeeded()
        }

        @objc private func windowWillClose(_ notification: Notification) {
            needsPlacement = true
        }

        private func placeIfNeeded() {
            guard needsPlacement, let window = observedWindow else { return }
            needsPlacement = false
            let sourceWindow = NSApp.orderedWindows.first {
                $0 !== window && $0.isVisible && $0.screen != nil
            }
            guard let screen = sourceWindow?.screen ?? window.screen ?? NSScreen.main else { return }
            window.setFrameOrigin(TerentoWindowFrameLayout.centeredOrigin(
                windowSize: window.frame.size,
                visibleFrame: screen.visibleFrame
            ))
        }

        deinit { NotificationCenter.default.removeObserver(self) }
    }
}
