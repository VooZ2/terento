import SwiftUI

/// A "Help" text link to the matching troubleshooting guide section. It is a
/// plain Interactive Primary text link, never a second primary button. It
/// appears inside error dialogs, in the Diagnostics send-report help and in
/// the Connect page's help box about a problem, never in normal or
/// in-progress states.
struct TerentoHelpLink: View {
    let topic: TroubleshootingTopic
    var title = "Help"
    var role: TerentoTypography.Role = .meta
    /// Aligns the icon to a list's icon column (fixed width, 10 pt spacing),
    /// as in the Connect help box; `nil` keeps the compact label.
    var iconColumnWidth: CGFloat? = nil
    /// Dialog link rows: the icon is drawn at this size with the same gap as
    /// the row's other links (`TerentoInlineLinkLabel`).
    var inlineIconSize: CGFloat? = nil
    var showsIcon = true

    var body: some View {
        Link(destination: topic.url) {
            if !showsIcon {
                Text(title)
            } else if let inlineIconSize {
                TerentoInlineLinkLabel(icon: Image(systemName: "questionmark.circle"), title: title,
                                       iconSize: inlineIconSize)
            } else {
                Label(title, systemImage: "questionmark.circle")
                    .labelStyle(HelpLinkLabelStyle(iconColumnWidth: iconColumnWidth))
            }
        }
        .buttonStyle(.plain)
        .font(.terento(role, weight: .semibold))
        .foregroundStyle(TerentoColors.interactive)
        .help("Open the Terento troubleshooting guide")
        .accessibilityLabel(title)
        .accessibilityHint("Opens the Terento troubleshooting guide in your browser.")
    }
}

/// One text link of a dialog's link row: every icon the same size, the same
/// 6 pt gap to its text, icon centred on the text line.
struct TerentoInlineLinkLabel: View {
    let icon: Image
    let title: String
    let iconSize: CGFloat

    var body: some View {
        HStack(alignment: .center, spacing: 6) {
            icon
                .renderingMode(.template)
                .resizable()
                .scaledToFit()
                .frame(width: iconSize, height: iconSize)
                .accessibilityHidden(true)
            Text(title)
        }
    }
}

private struct HelpLinkLabelStyle: LabelStyle {
    let iconColumnWidth: CGFloat?

    @ViewBuilder
    func makeBody(configuration: Configuration) -> some View {
        if let iconColumnWidth {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                configuration.icon
                    .font(.system(size: 14, weight: .regular))
                    .frame(width: iconColumnWidth)
                configuration.title
            }
        } else {
            TitleAndIconLabelStyle().makeBody(configuration: configuration)
        }
    }
}
