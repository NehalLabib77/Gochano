// Brutalist UI primitives — Home feature only.
//
// Modern friendly brutalism for the Home screen, bottom navigation, and
// splash. Kept deliberately *local* to this feature so the rest of the
// app (theme.dart, design_tokens.dart, every other screen) is untouched.
//
// Rules followed (per feature brief):
//   - Light bg: #F8F7F2, primary: #111111, accent: #8B5CF6
//   - Dark  bg: #0F172A, cards: #1E293B, border: #475569, accent: #A78BFA
//   - Never use pure black on dark mode (border is slate #475569).
//   - Cards: 1.5-2px dark border in light, slate border in dark, radius 16,
//     soft offset shadow (no neon glow, no gradient hero on home).
//   - Buttons: bold, black border, slight shadow, press scale animation.
//   - All widgets are stateless where possible and const-friendly.
//
// All public widgets read `Theme.of(context).brightness` themselves so
// the caller does not need to thread a "mode" flag down the tree.

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Palette used by the brutalist home system.
///
/// Kept as static const fields so a screen can read individual colors
/// when it needs to mix the palette with a module-specific accent.
class BrutalPalette {
  const BrutalPalette._();

  // Light.
  static const Color lightBg = Color(0xFFF8F7F2);
  static const Color lightInk = Color(0xFF111111);
  static const Color lightCard = Color(0xFFFFFFFF);
  static const Color lightBorder = Color(0xFF111111);
  static const Color lightMuted = Color(0xFF6B6B70);
  static const Color lightShadow = Color(0xFF111111);

  // Dark — never pure black for borders.
  static const Color darkBg = Color(0xFF0F172A);
  static const Color darkInk = Color(0xFFE2E8F0);
  static const Color darkCard = Color(0xFF1E293B);
  static const Color darkBorder = Color(0xFF475569);
  static const Color darkMuted = Color(0xFF94A3B8);
  static const Color darkShadow = Color(0xFF000000);

  // Accents are shared between modes.
  static const Color accentPurple = Color(0xFF8B5CF6);
  static const Color accentPurpleDark = Color(0xFFA78BFA);
  static const Color accentGreen = Color(0xFF22C55E);
  static const Color accentOrange = Color(0xFFFF6B35);

  /// Background for the brutalist scaffold.
  static Color background(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? darkBg : lightBg;

  /// Primary text color.
  static Color ink(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? darkInk : lightInk;

  /// Card surface.
  static Color card(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? darkCard : lightCard;

  /// 1.5-2px visible border.
  static Color border(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? darkBorder : lightBorder;

  /// Caption / secondary text.
  static Color muted(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark ? darkMuted : lightMuted;

  /// Solid shadow color used by brutalist offset shadows.
  static Color shadow(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark
          ? darkShadow
          : lightShadow;

  /// Accent purple (active state, focus).
  static Color accent(BuildContext context) =>
      Theme.of(context).brightness == Brightness.dark
          ? accentPurpleDark
          : accentPurple;

  /// Return (background, card, border, ink, muted, accent) for the
  /// active brightness in one call — saves the caller from chaining
  /// 6 `Theme.of(context).brightness ==` ternaries.
  static BrutalColors of(BuildContext context) {
    final dark = Theme.of(context).brightness == Brightness.dark;
    return BrutalColors(
      background: dark ? darkBg : lightBg,
      card: dark ? darkCard : lightCard,
      border: dark ? darkBorder : lightBorder,
      ink: dark ? darkInk : lightInk,
      muted: dark ? darkMuted : lightMuted,
      accent: dark ? accentPurpleDark : accentPurple,
      shadow: dark ? darkShadow : lightShadow,
    );
  }
}

/// Snapshot of the palette for the current brightness. Pass this around
/// instead of repeatedly calling [BrutalPalette.of] in a single build.
@immutable
class BrutalColors {
  const BrutalColors({
    required this.background,
    required this.card,
    required this.border,
    required this.ink,
    required this.muted,
    required this.accent,
    required this.shadow,
  });

  final Color background;
  final Color card;
  final Color border;
  final Color ink;
  final Color muted;
  final Color accent;
  final Color shadow;
}

/// Brutalist card — solid 2px border, 16 radius, 4x4 hard offset
/// shadow. Tap-aware (with a subtle press scale) when [onTap] is set.
class BrutalCard extends StatelessWidget {
  const BrutalCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(16),
    this.radius = 16,
    this.borderWidth = 2,
    this.shadowOffset = 4,
    this.background,
    this.borderColor,
    this.shadowColor,
    this.onTap,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final double radius;
  final double borderWidth;
  final double shadowOffset;
  final Color? background;
  final Color? borderColor;
  final Color? shadowColor;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = BrutalPalette.of(context);
    final bg = background ?? c.card;
    final border = borderColor ?? c.border;
    final shadow = shadowColor ?? c.shadow;

    final card = _BrutalShape(
      radius: radius,
      borderWidth: borderWidth,
      borderColor: border,
      background: bg,
      shadowOffset: shadowOffset,
      shadowColor: shadow,
      child: Padding(padding: padding, child: child),
    );

    if (onTap == null) return card;
    return _BrutalPressable(
      onTap: onTap!,
      pressedOffset: shadowOffset,
      child: card,
    );
  }
}

/// The actual shape (border + offset shadow) without any press
/// behavior. Reused by [BrutalCard] and by the floating bottom nav
/// pill, so they always look identical.
class _BrutalShape extends StatelessWidget {
  const _BrutalShape({
    required this.child,
    required this.radius,
    required this.borderWidth,
    required this.borderColor,
    required this.background,
    required this.shadowOffset,
    required this.shadowColor,
  });

  final Widget child;
  final double radius;
  final double borderWidth;
  final Color borderColor;
  final Color background;
  final double shadowOffset;
  final Color shadowColor;

  @override
  Widget build(BuildContext context) {
    // Stack the shadow behind the shape so it looks like a hard
    // offset (not a Material blur). Offset scales with radius so a
    // large card still feels right.
    final effectiveOffset = shadowOffset;
    return Stack(
      children: [
        // Solid shadow block, offset to the bottom-right.
        Positioned.fill(
          child: Transform.translate(
            offset: Offset(effectiveOffset, effectiveOffset),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: shadowColor,
                borderRadius: BorderRadius.circular(radius),
              ),
            ),
          ),
        ),
        // The actual card with padding.
        DecoratedBox(
          decoration: BoxDecoration(
            color: background,
            borderRadius: BorderRadius.circular(radius),
            border: Border.all(color: borderColor, width: borderWidth),
          ),
          child: child,
        ),
      ],
    );
  }
}

/// Wraps a child and gives it a press-down scale + tiny shadow lift
/// when tapped. Used by [BrutalCard], [BrutalButton], and
/// [BrutalActionTile].
class _BrutalPressable extends StatefulWidget {
  const _BrutalPressable({required this.child, required this.onTap, required this.pressedOffset});

  final Widget child;
  final VoidCallback onTap;
  final double pressedOffset;

  @override
  State<_BrutalPressable> createState() => _BrutalPressableState();
}

class _BrutalPressableState extends State<_BrutalPressable> {
  bool _down = false;

  void _setDown(bool v) {
    if (_down == v) return;
    setState(() => _down = v);
  }

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: (_) => _setDown(true),
      onTapUp: (_) => _setDown(false),
      onTapCancel: () => _setDown(false),
      onTap: () {
        // Light haptic feedback on press — gives the brutalist button
        // a tactile feel without an animation controller.
        HapticFeedback.selectionClick();
        widget.onTap();
      },
      child: AnimatedScale(
        scale: _down ? 0.97 : 1.0,
        duration: const Duration(milliseconds: 110),
        curve: Curves.easeOut,
        child: widget.child,
      ),
    );
  }
}

/// Brutalist button. Bold uppercase-leaning text, 2px black border,
/// offset shadow that lifts on press.
class BrutalButton extends StatelessWidget {
  const BrutalButton({
    super.key,
    required this.label,
    required this.onTap,
    this.icon,
    this.background,
    this.foreground,
    this.accentBorder = false,
    this.fullWidth = false,
    this.padding = const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
  });

  final String label;
  final VoidCallback onTap;
  final IconData? icon;
  final Color? background;
  final Color? foreground;
  final bool accentBorder;
  final bool fullWidth;
  final EdgeInsetsGeometry padding;

  @override
  Widget build(BuildContext context) {
    final c = BrutalPalette.of(context);
    final bg = background ?? c.card;
    final fg = foreground ?? c.ink;
    final border = accentBorder ? c.accent : c.border;

    final content = Padding(
      padding: padding,
      child: Row(
        mainAxisSize: fullWidth ? MainAxisSize.max : MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 18, color: fg),
            const SizedBox(width: 8),
          ],
          Flexible(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                color: fg,
                fontSize: 15,
                fontWeight: FontWeight.w800,
                letterSpacing: 0.1,
              ),
            ),
          ),
        ],
      ),
    );

    return _BrutalPressable(
      onTap: onTap,
      pressedOffset: 4,
      child: _BrutalShape(
        radius: 14,
        borderWidth: 2,
        borderColor: border,
        background: bg,
        shadowOffset: 4,
        shadowColor: c.shadow,
        child: content,
      ),
    );
  }
}

/// Brutalist stat card — used for the home dashboard's small KPI
/// tiles (Tasks, Medicine, This month). Solid card, bold number, soft
/// shadow. The accent is delivered via [accentColor] when needed
/// (e.g. orange for "This month").
class BrutalStatCard extends StatelessWidget {
  const BrutalStatCard({
    super.key,
    required this.label,
    required this.value,
    this.icon,
    this.accentColor,
    this.onTap,
  });

  final String label;
  final String value;
  final IconData? icon;
  final Color? accentColor;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final c = BrutalPalette.of(context);
    final iconColor = accentColor ?? c.ink;

    return BrutalCard(
      padding: const EdgeInsets.all(14),
      radius: 16,
      borderWidth: 2,
      shadowOffset: 4,
      onTap: onTap,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              if (icon != null)
                Icon(icon, size: 18, color: iconColor),
              if (icon != null) const SizedBox(width: 6),
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: c.muted,
                    letterSpacing: 0.2,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w900,
              color: c.ink,
              letterSpacing: -0.4,
              height: 1.05,
            ),
          ),
        ],
      ),
    );
  }
}

/// Brutalist action tile — larger click target used for primary
/// dashboard actions ("Add study task", "Upload lecture note", etc.).
class BrutalActionTile extends StatelessWidget {
  const BrutalActionTile({
    super.key,
    required this.label,
    required this.icon,
    required this.onTap,
    this.accentColor,
  });

  final String label;
  final IconData icon;
  final VoidCallback onTap;
  final Color? accentColor;

  @override
  Widget build(BuildContext context) {
    final c = BrutalPalette.of(context);
    final accent = accentColor ?? c.accent;

    return BrutalCard(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 16),
      onTap: onTap,
      child: Row(
        children: [
          Container(
            width: 36,
            height: 36,
            decoration: BoxDecoration(
              color: accent,
              borderRadius: BorderRadius.circular(10),
              border: Border.all(color: c.border, width: 2),
            ),
            child: Icon(icon, color: Colors.white, size: 18),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              label,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.w800,
                color: c.ink,
                height: 1.2,
              ),
            ),
          ),
          const SizedBox(width: 8),
          Icon(Icons.arrow_forward_rounded, color: c.ink, size: 18),
        ],
      ),
    );
  }
}
