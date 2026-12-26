import 'package:flutter/material.dart';

import '../../data/models/live_reading.dart';
import '../theme/app_colors.dart';

class StatusVisual {
  const StatusVisual({
    required this.label,
    required this.icon,
    required this.color,
    required this.background,
  });

  final String label;
  final IconData icon;
  final Color color;
  final Color background;

  static StatusVisual forState(DisplayStatus status, Brightness brightness) {
    final isDark = brightness == Brightness.dark;
    switch (status) {
      case DisplayStatus.safe:
        return StatusVisual(
          label: 'Safe',
          icon: Icons.verified_user_rounded,
          color: isDark ? const Color(0xFF81C784) : AppColors.safe,
          background: isDark ? AppColors.safeBgDark : AppColors.safeBgLight,
        );
      case DisplayStatus.warning:
        return StatusVisual(
          label: 'Warning',
          icon: Icons.warning_amber_rounded,
          color: isDark ? const Color(0xFFFFB74D) : AppColors.warning,
          background:
              isDark ? AppColors.warningBgDark : AppColors.warningBgLight,
        );
      case DisplayStatus.emergency:
        return StatusVisual(
          label: 'Emergency',
          icon: Icons.emergency_rounded,
          color: isDark ? const Color(0xFFEF9A9A) : AppColors.emergency,
          background:
              isDark ? AppColors.emergencyBgDark : AppColors.emergencyBgLight,
        );
      case DisplayStatus.bandNotWorn:
        return StatusVisual(
          label: 'Band not worn',
          icon: Icons.watch_off_rounded,
          color: isDark ? const Color(0xFFCE93D8) : AppColors.bandOff,
          background:
              isDark ? AppColors.bandOffBgDark : AppColors.bandOffBgLight,
        );
      case DisplayStatus.offline:
        return StatusVisual(
          label: 'Offline',
          icon: Icons.wifi_off_rounded,
          color: isDark ? const Color(0xFFB0BEC5) : AppColors.offline,
          background:
              isDark ? AppColors.offlineBgDark : AppColors.offlineBgLight,
        );
    }
  }
}

/// Pill displaying status using BOTH icon and text (never color alone).
class StatusBadge extends StatelessWidget {
  const StatusBadge({super.key, required this.status, this.compact = false});

  final DisplayStatus status;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final visual = StatusVisual.forState(status, Theme.of(context).brightness);
    return Semantics(
      label: 'Status: ${visual.label}',
      child: Container(
        padding: EdgeInsets.symmetric(
          horizontal: compact ? 10 : 12,
          vertical: compact ? 6 : 8,
        ),
        decoration: BoxDecoration(
          color: visual.background,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: visual.color.withValues(alpha: 0.45)),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(visual.icon, size: compact ? 16 : 18, color: visual.color),
            const SizedBox(width: 6),
            Text(
              visual.label,
              style: TextStyle(
                color: visual.color,
                fontWeight: FontWeight.w700,
                fontSize: compact ? 12 : 13,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
