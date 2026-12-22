import AppKit
import SwiftUI

enum TerentoAppMetadata {
    static let version = TerentoTelemetryMetadata.version
    static let build = TerentoTelemetryMetadata.build
    static let releaseLabel: String? = TerentoTelemetryMetadata.releaseLabel.isEmpty
        ? nil
        : TerentoTelemetryMetadata.releaseLabel
    static let displayVersion: String = {
        let label = releaseLabel?.isEmpty == false ? releaseLabel! : version
        return "Version \(label) (\(build))"
    }()
    static let description = "Open-source macOS app for installing and managing third-party maps on compatible Garmin devices."
}

struct AboutTerentoView: View {
    @ObservedObject var appUpdateController: AppUpdateController
    @Environment(\.openWindow) private var openWindow
    let mapEngine: MapEngine
    // The bundled, reviewed catalog stands in until the app has loaded the
    // current one, which names every provider it offers (credit and link).
    @State private var mapSources = (try? MapCatalogLoader().loadBundled().sortedProviders) ?? []

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                HStack(spacing: 16) {
                    Image(nsImage: NSApplication.shared.applicationIconImage)
                        .resizable()
                        .interpolation(.high)
                        .aspectRatio(contentMode: .fit)
                        .frame(width: 64, height: 64)
                        // The macOS icon image has a transparent margin; this puts
                        // the visible edge on the text's left edge.
                        .padding(.leading, -6)
                        .accessibilityHidden(true)

                    VStack(alignment: .leading, spacing: 5) {
                        Text("Terento")
                            .font(.terento(.deviceName))
                            .foregroundStyle(TerentoColors.graphite)
                        Text("Install maps on Garmin devices, simply.")
                            .font(.terento(.meta))
                            .foregroundStyle(TerentoColors.secondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(TerentoAppMetadata.displayVersion)
                            .font(.terento(.meta, weight: .regular))
                            .foregroundStyle(TerentoColors.secondaryText)
                    }
                }

                VStack(alignment: .leading, spacing: 10) {
                    HStack(spacing: 12) {
                        #if !TERENTO_APP_STORE
                        // Primary only when there is an update to get.
                        if case .available = appUpdateController.state {
                            AboutPrimaryButton(title: "Update", action: updateAction)
                        } else {
                            AboutSecondaryButton(title: "Check for updates", action: updateAction)
                                .disabled(appUpdateController.isChecking)
                        }
                        #endif
                        AboutSecondaryButton(title: "Diagnostics") {
                            openWindow(id: "diagnostics")
                        }
                    }
                    #if !TERENTO_APP_STORE
                    updateStatus
                    #endif
                }

                section(title: "Support") {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 16) { supportLinks }
                        VStack(alignment: .leading, spacing: 10) { supportLinks }
                    }
                }

                DisclosureGroup("Map sources and licenses") {
                    VStack(alignment: .leading, spacing: 12) {
                        ForEach(mapSources) { provider in
                            let website = Self.webLink(provider.website)
                            let license = Self.webLink(provider.licenseURL)
                            VStack(alignment: .leading, spacing: 4) {
                                if let url = website ?? license {
                                    supportLink(provider.name + " ↗", destination: url)
                                } else {
                                    Text(provider.name)
                                }
                                ForEach(provider.creditLines, id: \.self) { line in
                                    Text(line).font(.terento(.caption, weight: .regular))
                                }
                                if let license, website != nil, license != website {
                                    supportLink("License ↗", destination: license)
                                }
                            }
                        }
                    }
                    .padding(.top, 8)
                }
                .font(.terento(.meta))
                .foregroundStyle(TerentoColors.secondaryText)

                section(title: "Privacy") {
                    #if TERENTO_APP_STORE
                    // App Store builds share diagnostics only after an opt-in and
                    // compile out the update check.
                    Text("Terento sends privacy-minimized diagnostics only if you choose to share them, to help improve the app and its services. Device state, maps, manifests, Unit IDs, serial numbers, and local paths stay on this Mac.")
                        .font(.terento(.meta, weight: .regular))
                    #else
                    Text("Terento sends privacy-minimized diagnostics by default to help improve the app and its services. Device state, maps, manifests, Unit IDs, serial numbers, and local paths stay on this Mac.")
                        .font(.terento(.meta, weight: .regular))
                    Text("Terento may contact terento.app when the app starts to check whether a newer version is available. This request is not used for analytics or user tracking.")
                        .font(.terento(.meta, weight: .regular))
                    #endif
                    HStack(spacing: 18) {
                        supportLink("Privacy ↗", destination: TerentoAppLinks.privacyFromApp)
                        supportLink("Legal ↗", destination: TerentoAppLinks.legalFromApp)
                    }
                    .padding(.top, 5)
                }
                .foregroundStyle(TerentoColors.secondaryText)
            }
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: 680, alignment: .leading)
            .padding(TerentoDialogMetrics.padding)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        // One point off the title bar: the text is cut there, not shown through it.
        .padding(.top, 1)
        .frame(minWidth: 520, idealWidth: 560, minHeight: 440, idealHeight: 580)
        .background(TerentoColors.canvas)
        .preferredColorScheme(.light)
        // The catalog is stored before its source is published.
        .onReceive(mapEngine.$catalogSource) { _ in
            let loaded = mapEngine.availableMapProviders
            if !loaded.isEmpty { mapSources = loaded }
        }
    }

    /// Catalog links come from the server; only web pages are opened.
    private static func webLink(_ url: URL?) -> URL? {
        url?.scheme?.lowercased() == "https" ? url : nil
    }

    @ViewBuilder
    private var supportLinks: some View {
        supportLink("Star on GitHub ↗", destination: TerentoAppLinks.repository)
        supportLink("Report an Issue ↗", destination: TerentoAppLinks.issues)
        supportLink("Terento Website ↗", destination: TerentoAppLinks.websiteFromApp)
        #if TERENTO_APP_STORE
        supportLink("Rate on App Store ↗", destination: TerentoAppLinks.appStoreReview)
        #else
        supportLink("Donate ↗", destination: TerentoAppLinks.donate)
        #endif
    }

    private func section<Content: View>(
        title: String,
        @ViewBuilder content: () -> Content
    ) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title)
                .font(.terento(.rowTitle))
                .foregroundStyle(TerentoColors.graphite)
            content()
        }
    }

    @ViewBuilder
    private var updateStatus: some View {
        switch appUpdateController.state {
        case .idle:
            EmptyView()
        case .checking:
            status("Checking for updates…", icon: "arrow.triangle.2.circlepath")
        case .upToDate:
            status("You're using the latest version.", icon: "checkmark.circle")
        case let .available(update):
            status("Terento \(update.displayVersion) is available. Press Update to download it.", icon: "arrow.down.circle")
        case let .incompatible(update):
            status(
                "Terento \(update.displayVersion) requires macOS "
                    + "\(update.minimumMacOS ?? "a newer version") or later.",
                icon: "info.circle"
            )
        case let .failed(message):
            status(message, icon: "exclamationmark.circle")
        }
    }

    private func status(_ message: String, icon: String) -> some View {
        Label(message, systemImage: icon)
            .font(.terento(.meta, weight: .regular))
            .foregroundStyle(TerentoColors.secondaryText)
            .fixedSize(horizontal: false, vertical: true)
    }

    private func updateAction() {
        if case let .available(update) = appUpdateController.state {
            _ = appUpdateController.openDownload(for: update)
        } else {
            appUpdateController.checkForUpdates()
        }
    }

    private func supportLink(_ title: String, destination: URL) -> some View {
        Link(title, destination: destination)
            .font(.terento(.meta))
            .foregroundStyle(TerentoColors.interactive)
    }
}

private struct AboutSecondaryButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(title, action: action).buttonStyle(TerentoButtonStyle(height: TerentoDialogMetrics.buttonHeight))
    }
}

private struct AboutPrimaryButton: View {
    let title: String
    let action: () -> Void

    var body: some View {
        Button(title, action: action)
            .buttonStyle(TerentoButtonStyle(kind: .primary, height: TerentoDialogMetrics.buttonHeight))
    }
}
