import SwiftUI

/// The one look and set of states for every Terento push button. The wrappers
/// (PrimaryButton, SecondaryButton, the About, Diagnostics and dialog buttons,
/// Eject device) choose the kind and the size; the colours at rest, on hover,
/// while pressed, with keyboard focus and disabled live only here.
struct TerentoButtonStyle: ButtonStyle {
    enum Kind { case primary, secondary, destructive }

    var kind: Kind = .secondary
    /// 44 on pages, 40 in dialogs.
    var height: CGFloat = 44
    var width: CGFloat? = nil
    var minWidth: CGFloat? = nil
    /// Non-nil makes a secondary button an on/off button (Import map file).
    /// Off, its border is Text Muted, 3.45:1 against the page (WCAG 1.4.11
    /// needs 3:1). On, it looks like the other selected controls: selected
    /// tint, Interactive border (4.07:1 on the tint) and Interactive Hover
    /// text (4.63:1).
    var isSelected: Bool? = nil

    func makeBody(configuration: Configuration) -> some View {
        TerentoButtonChrome(style: self, configuration: configuration)
    }
}

private struct TerentoButtonChrome: View {
    let style: TerentoButtonStyle
    let configuration: ButtonStyleConfiguration
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.isFocused) private var isFocused
    @State private var isHovered = false

    private var shape: RoundedRectangle {
        RoundedRectangle(cornerRadius: TerentoGeneratedTokens.Radius.control, style: .continuous)
    }

    private var selected: Bool { isEnabled && style.isSelected == true }

    private var textColor: Color {
        guard isEnabled else { return TerentoColors.secondaryText }
        switch style.kind {
        case .primary, .destructive: return .white
        case .secondary: return selected ? TerentoColors.interactiveHover : TerentoColors.graphite
        }
    }

    private var fillColor: Color {
        switch style.kind {
        case .primary:
            guard isEnabled else { return TerentoColors.border }
            // Interactive Hover is the guideline's hover and active colour
            // (white text 5.43:1); the button never gets lighter.
            return isHovered || configuration.isPressed ? TerentoColors.interactiveHover : TerentoColors.interactive
        case .destructive:
            return isEnabled ? TerentoColors.error : TerentoColors.border
        case .secondary:
            guard isEnabled else { return TerentoColors.border.opacity(0.55) }
            return selected ? TerentoColors.selectedBackground : TerentoColors.canvas
        }
    }

    /// Laid over the fill, so every state is darker than the one before it
    /// and the text contrast only grows. Filled buttons darken with Graphite
    /// (Error Rust has no hover colour of its own); outlined ones take an
    /// Interactive tint, like Remove takes an Error Rust one.
    private var stateOverlay: Color {
        guard isEnabled else { return .clear }
        let pressed = configuration.isPressed
        switch style.kind {
        case .primary:
            return pressed ? TerentoColors.graphite.opacity(0.12) : .clear
        case .destructive:
            return pressed ? TerentoColors.graphite.opacity(0.20) : isHovered ? TerentoColors.graphite.opacity(0.10) : .clear
        case .secondary:
            return pressed ? TerentoColors.interactive.opacity(0.14) : isHovered ? TerentoColors.interactive.opacity(0.08) : .clear
        }
    }

    private var borderColor: Color {
        guard style.kind == .secondary else { return .clear }
        guard isEnabled else { return TerentoColors.inactiveBorder }
        if selected { return TerentoColors.interactive }
        return style.isSelected == nil ? TerentoColors.border : TerentoGeneratedTokens.Light.textMuted
    }

    var body: some View {
        configuration.label
            .font(.terento(.meta, weight: .semibold))
            .foregroundStyle(textColor)
            .lineLimit(1)
            .padding(.horizontal, 16)
            .frame(minWidth: style.minWidth)
            .frame(width: style.width, height: style.height)
            .background(fillColor, in: shape)
            .overlay { shape.fill(stateOverlay) }
            .overlay { shape.strokeBorder(borderColor, lineWidth: 1) }
            .overlay {
                // Outside the button, so the ring also shows around a filled
                // button of the same colour.
                if isFocused && isEnabled {
                    RoundedRectangle(cornerRadius: TerentoGeneratedTokens.Radius.control + 3, style: .continuous)
                        .strokeBorder(TerentoGeneratedTokens.Light.focusRing, lineWidth: 2)
                        .padding(-3)
                }
            }
            .contentShape(shape)
            .opacity(isEnabled ? 1 : 0.78)
            .onHover { isHovered = $0 }
    }
}
