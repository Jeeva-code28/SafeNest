import 'package:flutter/material.dart';

/// Persistent assistive disclaimer required on safety-facing screens.
class SafetyDisclaimer extends StatelessWidget {
  const SafetyDisclaimer({super.key, this.dense = false});

  final bool dense;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      padding: EdgeInsets.symmetric(
        horizontal: dense ? 12 : 14,
        vertical: dense ? 8 : 12,
      ),
      decoration: BoxDecoration(
        color: cs.primaryContainer.withValues(alpha: 0.45),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: cs.outline.withValues(alpha: 0.6)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline_rounded, size: 18, color: cs.primary),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              'SafeNest assists parents and does not replace adult supervision.',
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                    fontSize: dense ? 12 : 13,
                    color: cs.onSurface,
                  ),
            ),
          ),
        ],
      ),
    );
  }
}
