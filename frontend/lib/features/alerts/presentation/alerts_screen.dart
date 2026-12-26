import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/safety_disclaimer.dart';
import '../../../core/widgets/test_mode_banner.dart';
import '../../../data/models/alert_item.dart';
import '../../../data/providers/app_providers.dart';
import '../../../data/providers/dataset_replay_provider.dart';

enum _AlertFilter { all, emergency, warning, resolved, falseAlarm }

class AlertsScreen extends ConsumerStatefulWidget {
  const AlertsScreen({super.key});

  @override
  ConsumerState<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends ConsumerState<AlertsScreen> {
  _AlertFilter _filter = _AlertFilter.all;

  @override
  Widget build(BuildContext context) {
    final alertsAsync = ref.watch(alertsProvider);
    final live = ref.watch(liveTelemetryProvider);
    final replay = ref.watch(datasetReplayProvider);
    final isTestMode =
        (live.latest?.isTest ?? false) || replay.activeStream != null;

    return Scaffold(
      appBar: AppBar(title: const Text('Alerts')),
      body: alertsAsync.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (err, _) => Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.error_outline_rounded, size: 36),
                const SizedBox(height: 10),
                Text(
                  'Could not load alerts: $err',
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: () => ref.read(alertsProvider.notifier).load(),
                  icon: const Icon(Icons.refresh_rounded),
                  label: const Text('Retry'),
                ),
              ],
            ),
          ),
        ),
        data: (items) {
          final filtered = items.where((a) {
            return switch (_filter) {
              _AlertFilter.all => true,
              _AlertFilter.emergency => a.severity == 'Emergency',
              _AlertFilter.warning => a.severity == 'Warning',
              _AlertFilter.resolved =>
                a.state == AlertState.resolved ||
                    a.state == AlertState.acknowledged,
              _AlertFilter.falseAlarm => a.state == AlertState.falseAlarm,
            };
          }).toList();

          final grouped = _groupByDay(filtered);

          return ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 96),
            children: [
              if (isTestMode) ...[
                TestModeBanner(filename: replay.testDataBannerFilename),
                const SizedBox(height: 12),
              ],
              // Filter chips
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: Row(
                  children: [
                    _chip('All', _AlertFilter.all),
                    const SizedBox(width: 8),
                    _chip('Emergency', _AlertFilter.emergency),
                    const SizedBox(width: 8),
                    _chip('Warning', _AlertFilter.warning),
                    const SizedBox(width: 8),
                    _chip('Resolved', _AlertFilter.resolved),
                    const SizedBox(width: 8),
                    _chip('False alarm', _AlertFilter.falseAlarm),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              if (grouped.isEmpty)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      children: [
                        Icon(
                          Icons.check_circle_outline_rounded,
                          size: 36,
                          color: Theme.of(context).colorScheme.primary,
                        ),
                        const SizedBox(height: 10),
                        Text(
                          'No matching alerts',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Try choosing another filter above.',
                          style: Theme.of(context).textTheme.bodyMedium,
                        ),
                      ],
                    ),
                  ),
                ),
              for (final entry in grouped.entries) ...[
                Padding(
                  padding: const EdgeInsets.only(top: 4, bottom: 8),
                  child: Text(
                    entry.key,
                    style: Theme.of(context).textTheme.titleMedium?.copyWith(
                          color: Theme.of(context).colorScheme.onSurfaceVariant,
                        ),
                  ),
                ),
                for (final alert in entry.value) ...[
                  _AlertCard(alert: alert),
                  const SizedBox(height: 10),
                ],
                const SizedBox(height: 6),
              ],
              const SizedBox(height: 8),
              const SafetyDisclaimer(dense: true),
            ],
          );
        },
      ),
    );
  }

  Widget _chip(String label, _AlertFilter value) {
    final selected = _filter == value;
    return FilterChip(
      label: Text(label),
      selected: selected,
      onSelected: (_) => setState(() => _filter = value),
    );
  }

  Map<String, List<AlertItem>> _groupByDay(List<AlertItem> items) {
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final yesterday = today.subtract(const Duration(days: 1));
    final fmt = DateFormat('EEE, MMM d');

    final map = <String, List<AlertItem>>{};
    for (final a in items) {
      final d = DateTime(a.timestamp.year, a.timestamp.month, a.timestamp.day);
      final String key;
      if (d == today) {
        key = 'Today';
      } else if (d == yesterday) {
        key = 'Yesterday';
      } else {
        key = fmt.format(a.timestamp);
      }
      map.putIfAbsent(key, () => []).add(a);
    }
    return map;
  }
}

class _AlertCard extends ConsumerWidget {
  const _AlertCard({required this.alert});

  final AlertItem alert;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final isEmergency = alert.severity == 'Emergency';
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final sevColor = isEmergency
        ? (isDark ? const Color(0xFFEF9A9A) : AppColors.emergency)
        : (isDark ? const Color(0xFFFFB74D) : AppColors.warning);
    final sevBg = isEmergency
        ? (isDark ? AppColors.emergencyBgDark : AppColors.emergencyBgLight)
        : (isDark ? AppColors.warningBgDark : AppColors.warningBgLight);

    final timeStr = DateFormat('h:mm a').format(alert.timestamp);

    final (stateLabel, stateIcon) = switch (alert.state) {
      AlertState.open => ('Open', Icons.error_outline_rounded),
      AlertState.acknowledged => ("I'm checking", Icons.visibility_rounded),
      AlertState.resolved => ('Resolved', Icons.check_circle_outline_rounded),
      AlertState.falseAlarm => ('False alarm', Icons.flag_outlined),
    };

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: sevBg,
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(
                        isEmergency
                            ? Icons.emergency_rounded
                            : Icons.warning_amber_rounded,
                        size: 15,
                        color: sevColor,
                      ),
                      const SizedBox(width: 5),
                      Text(
                        alert.severity,
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: sevColor,
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                if (alert.isTest) ...[
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                    decoration: BoxDecoration(
                      color: const Color(0xFFB26A00),
                      borderRadius: BorderRadius.circular(5),
                    ),
                    child: const Text(
                      'TEST',
                      style: TextStyle(
                        color: Colors.white,
                        fontSize: 10,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                ],
                Icon(stateIcon, size: 15, color: Theme.of(context).colorScheme.onSurfaceVariant),
                const SizedBox(width: 4),
                Text(
                  stateLabel,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                ),
                const Spacer(),
                Text(
                  timeStr,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontSize: 12),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              alert.reason,
              style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                    fontWeight: FontWeight.w500,
                  ),
            ),
            if (alert.deliverySummaryLabel != null) ...[
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      alert.deliverySummaryLabel!.contains('failed')
                          ? Icons.sms_failed_outlined
                          : Icons.sms_outlined,
                      size: 14,
                      color: alert.deliverySummaryLabel!.contains('failed') &&
                              !alert.deliverySummaryLabel!.contains('Telegram sent')
                          ? AppColors.emergency
                          : Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                    const SizedBox(width: 5),
                    Text(
                      alert.deliverySummaryLabel!,
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                          ),
                    ),
                  ],
                ),
              ),
            ],
            if (alert.ackNote != null && alert.ackNote!.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                'Note: ${alert.ackNote}',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontSize: 12),
              ),
            ],
            if (alert.state == AlertState.open ||
                alert.state == AlertState.acknowledged) ...[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  if (alert.state == AlertState.open)
                    OutlinedButton.icon(
                      onPressed: () => ref
                          .read(alertsProvider.notifier)
                          .acknowledge(alert.id, note: "I'm checking"),
                      icon: const Icon(Icons.visibility_rounded, size: 16),
                      label: const Text("I'm checking"),
                    ),
                  OutlinedButton.icon(
                    onPressed: () => ref
                        .read(alertsProvider.notifier)
                        .markFeedback(alert.id, isFalseAlarm: false),
                    icon: const Icon(Icons.check_rounded, size: 16),
                    label: const Text('Resolved'),
                  ),
                  TextButton.icon(
                    onPressed: () => ref
                        .read(alertsProvider.notifier)
                        .markFeedback(alert.id, isFalseAlarm: true),
                    icon: const Icon(Icons.flag_outlined, size: 16),
                    label: const Text('False alarm'),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
