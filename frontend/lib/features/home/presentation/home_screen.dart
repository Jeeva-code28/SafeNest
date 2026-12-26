import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../../core/config/app_config.dart';
import '../../../../core/widgets/app_shell.dart';
import '../../../../core/widgets/safety_disclaimer.dart';
import '../../../../core/widgets/test_mode_banner.dart';
import '../../../../data/models/live_reading.dart';
import '../../../../data/providers/app_providers.dart';
import '../../../../data/providers/auth_providers.dart';
import '../../../../data/providers/dataset_replay_provider.dart';
import 'widgets/hr_chart_card.dart';
import 'widgets/map_preview_card.dart';
import 'widgets/status_card.dart';
import 'widgets/upload_dataset_sheet.dart';
import 'widgets/vitals_grid.dart';

class HomeScreen extends ConsumerWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final live = ref.watch(liveTelemetryProvider);
    final profile = ref.watch(childProfileProvider).valueOrNull;
    final zonesAsync = ref.watch(zonesProvider);
    final themeMode = ref.watch(themeModeProvider);
    final auth = ref.watch(authProvider);
    final isAdmin = auth.user?.isAdmin ?? false;
    final replay = ref.watch(datasetReplayProvider);
    final testDataFilename = replay.testDataBannerFilename;
    final isTestMode =
        (live.latest?.isTest ?? false) || replay.activeStream != null;
    final displayStatus = live.displayStatus;
    final reading = live.latest;
    final cs = Theme.of(context).colorScheme;
    final childName = replay.activeStream != null
        ? replay.activeStream!.childId
        : (profile?.name ?? (AppConfig.useMockData ? 'Aarav' : 'Child'));

    // Auto-open full-screen Emergency screen once per active alert ID
    ref.listen<LiveTelemetryState>(liveTelemetryProvider, (prev, next) {
      if (next.displayStatus == DisplayStatus.emergency) {
        final aid = next.latest?.alertId ?? 'active_emergency';
        final dismissed = ref.read(dismissedEmergencyAlertIdProvider);
        if (dismissed != aid &&
            (prev?.displayStatus != DisplayStatus.emergency ||
                prev?.latest?.alertId != next.latest?.alertId)) {
          context.push('/emergency');
        }
      }
    });

    final gpsValid = (reading?.gpsValid ?? false) && !live.isOffline;
    final lat = reading?.gpsValid == true
        ? reading?.latitude
        : live.lastValidLatitude;
    final lon = reading?.gpsValid == true
        ? reading?.longitude
        : live.lastValidLongitude;

    final battery = reading?.battery;
    final connected = !live.isOffline && reading != null;
    final bandOff = reading != null && !reading.sensorContact;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(childName),
            Text(
              testDataFilename != null
                  ? 'SafeNest · Test data'
                  : (AppConfig.useMockData
                      ? 'SafeNest · Demo stream'
                      : 'SafeNest · Live'),
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontSize: 12),
            ),
          ],
        ),
        actions: [
          if (isAdmin)
            IconButton(
              tooltip: 'Upload dataset',
              constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
              onPressed: () => showUploadDatasetSheet(context),
              icon: const Icon(Icons.upload_file_rounded),
            ),
          IconButton(
            tooltip: 'Switch light/dark theme',
            constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
            onPressed: () {
              ref.read(themeModeProvider.notifier).state =
                  themeMode == ThemeMode.dark ? ThemeMode.light : ThemeMode.dark;
            },
            icon: Icon(
              themeMode == ThemeMode.dark
                  ? Icons.light_mode_rounded
                  : Icons.dark_mode_rounded,
            ),
          ),
          if (AppConfig.useMockData)
            IconButton(
              tooltip: 'Debug scenarios',
              constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
              onPressed: () => showDebugScenarioSheet(context, ref),
              icon: const Icon(Icons.bug_report_outlined),
            ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          ref.invalidate(zonesProvider);
          ref.invalidate(childProfileProvider);
        },
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
          children: [
            if (isTestMode) ...[
              TestModeBanner(filename: testDataFilename),
              const SizedBox(height: 10),
            ],
            if (testDataFilename != null) ...[
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                decoration: BoxDecoration(
                  color: cs.secondaryContainer,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(
                    color: cs.secondary.withValues(alpha: 0.35),
                  ),
                ),
                child: Row(
                  children: [
                    Icon(
                      replay.isReplaying
                          ? Icons.science_rounded
                          : Icons.pause_circle_outline_rounded,
                      size: 18,
                      color: cs.onSecondaryContainer,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Test data: $testDataFilename',
                        style: Theme.of(context).textTheme.labelLarge?.copyWith(
                              color: cs.onSecondaryContainer,
                              fontWeight: FontWeight.w700,
                            ),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    if (isAdmin)
                      TextButton(
                        onPressed: () => showUploadDatasetSheet(context),
                        child: const Text('Controls'),
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 12),
            ],
            StatusCard(
              displayStatus: displayStatus,
              reading: reading,
              lastReceivedAt: live.lastReceivedAt,
              onOpenEmergency: () => context.push('/emergency'),
            ),
            const SizedBox(height: 14),
            // Activity, battery & connection quick strip
            Row(
              children: [
                Expanded(
                  child: _InfoPill(
                    icon: Icons.directions_walk_rounded,
                    label: 'Activity',
                    value: live.isOffline
                        ? 'Offline'
                        : (reading?.activityLabel ?? 'Waiting'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _InfoPill(
                    icon: battery != null && battery <= 20
                        ? Icons.battery_alert_rounded
                        : Icons.battery_5_bar_rounded,
                    label: 'Battery',
                    value: battery != null ? '${battery.toStringAsFixed(0)}%' : '--',
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: _InfoPill(
                    icon: connected ? Icons.wifi_rounded : Icons.wifi_off_rounded,
                    label: 'Band',
                    value: connected ? 'Connected' : 'Offline',
                    accentColor: connected ? cs.primary : const Color(0xFF526071),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Text(
              'Vitals vs. usual for your child',
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 10),
            VitalsGrid(displayStatus: displayStatus, reading: reading),
            const SizedBox(height: 16),
            HrChartCard(
              samples: live.hrSamples,
              hideVitals: bandOff || live.isOffline,
              isOffline: live.isOffline,
            ),
            const SizedBox(height: 16),
            MapPreviewCard(
              latitude: lat,
              longitude: lon,
              gpsValid: gpsValid,
              zones: zonesAsync.valueOrNull ?? const [],
              onTap: () => context.go('/map'),
            ),
            const SizedBox(height: 16),
            const SafetyDisclaimer(),
          ],
        ),
      ),
    );
  }
}

class _InfoPill extends StatelessWidget {
  const _InfoPill({
    required this.icon,
    required this.label,
    required this.value,
    this.accentColor,
  });

  final IconData icon;
  final String label;
  final String value;
  final Color? accentColor;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final color = accentColor ?? cs.primary;
    return Card(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 15, color: color),
                const SizedBox(width: 4),
                Flexible(
                  child: Text(
                    label,
                    style: Theme.of(context)
                        .textTheme
                        .bodyMedium
                        ?.copyWith(fontSize: 12),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              value,
              style: Theme.of(context).textTheme.labelLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
              overflow: TextOverflow.ellipsis,
            ),
          ],
        ),
      ),
    );
  }
}
