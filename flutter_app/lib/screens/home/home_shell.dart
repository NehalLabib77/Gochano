// HomeShell — role-aware tab host with the new bento floating glass
// bottom navigation.
//
// Behavior unchanged:
//   * IndexedStack + setState for tab switching.
//   * Student sees 5 tabs (Home, Study, Life, Community, Profile).
//   * General sees 4 tabs (Home, Life, Tasks, Profile).
//
// Visual change (this file):
//   * Brutalist pill replaced with a frosted glass pill — BackdropFilter
//     blur, 30px radius, soft shadow, active slot becomes a colored
//     pill tinted with BentoColors.module(...).

import 'dart:ui';

import 'package:flutter/material.dart';

import '../../widgets/bento/bento_bar.dart';
import '../community/community_screen.dart';
import '../life/life_screen.dart';
import '../profile/profile_screen.dart';
import '../study/study_screen.dart';
import '../tasks/tasks_screen.dart';
import 'dashboard_screen.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.role, required this.displayName});
  final String role;
  final String displayName;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int index = 0;

  late final List<Widget> _pages;
  late final List<_NavSpec> _nav;

  @override
  void initState() {
    super.initState();
    _rebuildTabs();
  }

  @override
  void didUpdateWidget(covariant HomeShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.role != widget.role ||
        oldWidget.displayName != widget.displayName) {
      _rebuildTabs();
    }
  }

  void _rebuildTabs() {
    final student = widget.role == 'student';
    _pages = student
        ? <Widget>[
            DashboardScreen(role: widget.role, displayName: widget.displayName),
            const StudyScreen(),
            const LifeScreen(),
            const CommunityScreen(),
            const ProfileScreen(),
          ]
        : <Widget>[
            DashboardScreen(role: widget.role, displayName: widget.displayName),
            const LifeScreen(),
            const TasksScreen(),
            const ProfileScreen(),
          ];

    _nav = student
        ? const <_NavSpec>[
            _NavSpec(icon: Icons.home_rounded, label: 'Home', module: 'study'),
            _NavSpec(icon: Icons.menu_book_rounded, label: 'Study', module: 'study'),
            _NavSpec(icon: Icons.event_available_rounded, label: 'Life', module: 'tasks'),
            _NavSpec(icon: Icons.groups_rounded, label: 'Community', module: 'ai'),
            _NavSpec(icon: Icons.person_rounded, label: 'Profile', module: 'study'),
          ]
        : const <_NavSpec>[
            _NavSpec(icon: Icons.home_rounded, label: 'Home', module: 'tasks'),
            _NavSpec(icon: Icons.event_available_rounded, label: 'Life', module: 'tasks'),
            _NavSpec(icon: Icons.task_alt_rounded, label: 'Tasks', module: 'tasks'),
            _NavSpec(icon: Icons.person_rounded, label: 'Profile', module: 'tasks'),
          ];

    if (index >= _pages.length) {
      index = _pages.isEmpty ? 0 : _pages.length - 1;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: BentoColors.scaffold(context),
      body: Stack(
        children: [
          Positioned.fill(
            child: IndexedStack(index: index, children: _pages),
          ),
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: SafeArea(
              top: false,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                child: _BentoFloatingNav(
                  items: _nav,
                  activeIndex: index,
                  onSelect: (i) => setState(() => index = i),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _NavSpec {
  const _NavSpec({
    required this.icon,
    required this.label,
    required this.module,
  });
  final IconData icon;
  final String label;
  final String module;
}

/// Floating glass pill — frosted blur over a translucent fill,
/// 30px radius, soft shadow, active slot becomes a colored Bento pill.
class _BentoFloatingNav extends StatelessWidget {
  const _BentoFloatingNav({
    required this.items,
    required this.activeIndex,
    required this.onSelect,
  });

  final List<_NavSpec> items;
  final int activeIndex;
  final ValueChanged<int> onSelect;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final fill = isDark
        ? Colors.white.withValues(alpha: 0.08)
        : Colors.white.withValues(alpha: 0.55);
    final border = isDark
        ? Colors.white.withValues(alpha: 0.18)
        : Colors.black.withValues(alpha: 0.06);

    return ClipRRect(
      borderRadius: BorderRadius.circular(30),
      child: BackdropFilter(
        filter: ImageFilter.blur(sigmaX: 18, sigmaY: 18),
        child: Container(
          decoration: BoxDecoration(
            color: fill,
            borderRadius: BorderRadius.circular(30),
            border: Border.all(color: border, width: 1),
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: isDark ? 0.35 : 0.10),
                blurRadius: 28,
                offset: const Offset(0, 10),
              ),
            ],
          ),
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              for (var i = 0; i < items.length; i++)
                _NavSlot(
                  spec: items[i],
                  active: i == activeIndex,
                  onTap: () => onSelect(i),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _NavSlot extends StatefulWidget {
  const _NavSlot({required this.spec, required this.active, required this.onTap});

  final _NavSpec spec;
  final bool active;
  final VoidCallback onTap;

  @override
  State<_NavSlot> createState() => _NavSlotState();
}

class _NavSlotState extends State<_NavSlot> {
  bool _down = false;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final mod = BentoColors.module(context, widget.spec.module);
    final tint = isDark
        ? mod.accent.withValues(alpha: 0.22)
        : mod.tint;
    final inkActive = isDark ? Colors.white : mod.accent;
    final inkIdle = isDark
        ? Colors.white.withValues(alpha: 0.65)
        : Colors.black.withValues(alpha: 0.55);

    final fg = widget.active ? inkActive : inkIdle;

    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTapDown: (_) => setState(() => _down = true),
      onTapUp: (_) => setState(() => _down = false),
      onTapCancel: () => setState(() => _down = false),
      onTap: widget.onTap,
      child: AnimatedScale(
        scale: _down ? 0.96 : 1.0,
        duration: const Duration(milliseconds: 110),
        curve: Curves.easeOut,
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
          padding: EdgeInsets.symmetric(
            horizontal: widget.active ? 14 : 12,
            vertical: 10,
          ),
          decoration: BoxDecoration(
            color: widget.active ? tint : Colors.transparent,
            borderRadius: BorderRadius.circular(22),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(widget.spec.icon, size: 22, color: fg),
              AnimatedSize(
                duration: const Duration(milliseconds: 220),
                curve: Curves.easeOut,
                child: widget.active
                    ? Padding(
                        padding: const EdgeInsets.only(left: 6),
                        child: Text(
                          widget.spec.label,
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w700,
                            color: fg,
                            letterSpacing: 0.1,
                          ),
                        ),
                      )
                    : const SizedBox.shrink(),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
