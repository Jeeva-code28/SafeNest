import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import 'package:latlong2/latlong.dart';

import '../../../core/config/app_config.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/call_launcher.dart';
import '../../../core/widgets/safety_disclaimer.dart';
import '../../../core/widgets/test_mode_banner.dart';
import '../../../data/models/live_reading.dart';
import '../../../data/providers/app_providers.dart';
import '../../../data/providers/dataset_replay_provider.dart';

/// Full-screen Emergency alert experience with real `tel:` dialer links
/// (never auto-dials) and explicit confirmation before dialing Police (112).
class EmergencyScreen extends ConsumerWidget {
  const EmergencyScreen({super.key, this.telLauncherOverride});

  final TelLauncher? telLauncherOverride;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final live = ref.watch(liveTelemetryProvider);
    final reading = live.latest;
    final childName = ref.watch(childProfileProvider).valueOrNull?.name ??
        (AppConfig.useMockData ? 'Aarav' : 'your child');
    final zones = ref.watch(zonesProvider).valueOrNull ?? const [];
    final contacts = ref.watch(contactsProvider).valueOrNull ?? const [];
    final primaryContact = contacts.isNotEmpty ? contacts.first : null;
    final replay = ref.watch(datasetReplayProvider);
    final isTestMode =
        (reading?.isTest ?? false) || replay.activeStream != null;
    final testPhone = (reading?.testPhoneNumber?.trim().isNotEmpty ?? false)
        ? reading!.testPhoneNumber!.trim()
        : (replay.replayStatus?.testPhoneNumber?.trim().isNotEmpty ?? false)
            ? replay.replayStatus!.testPhoneNumber!.trim()
            : null;

    final rawAlertId = reading?.alertId;
    final alertId = rawAlertId ?? 'active_emergency';
    final gpsValid = reading?.gpsValid ?? false;
    final fallbackZone = zones.where((z) => z.active).isNotEmpty
        ? zones.firstWhere((z) => z.active)
        : null;
    final lat = (gpsValid ? reading?.latitude : live.lastValidLatitude) ??
        fallbackZone?.latitude ??
        13.0001;
    final lon = (gpsValid ? reading?.longitude : live.lastValidLongitude) ??
        fallbackZone?.longitude ??
        80.0001;
    final point = LatLng(lat, lon);
    final timeText = DateFormat('EEE, h:mm:ss a')
        .format(reading?.timestamp ?? DateTime.now());

    return Scaffold(
      backgroundColor: AppColors.emergency,
      body: SafeArea(
        child: Column(
          children: [
            // Urgent header
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 14, 12, 16),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Container(
                    width: 52,
                    height: 52,
                    decoration: BoxDecoration(
                      color: Colors.white.withValues(alpha: 0.2),
                      borderRadius: BorderRadius.circular(16),
                    ),
                    child: const Icon(
                      Icons.emergency_rounded,
                      color: Colors.white,
                      size: 32,
                    ),
                  ),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Emergency Alert',
                          style: TextStyle(
                            color: Colors.white,
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          timeText,
                          style: TextStyle(
                            color: Colors.white.withValues(alpha: 0.9),
                            fontSize: 13,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    tooltip: 'Minimize',
                    constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                    color: Colors.white,
                    onPressed: () {
                      ref.read(dismissedEmergencyAlertIdProvider.notifier).state =
                          alertId;
                      if (context.canPop()) {
                        context.pop();
                      } else {
                        context.go('/home');
                      }
                    },
                    icon: const Icon(Icons.close_rounded),
                  ),
                ],
              ),
            ),
            // Body sheet
            Expanded(
              child: Container(
                width: double.infinity,
                decoration: BoxDecoration(
                  color: Theme.of(context).scaffoldBackgroundColor,
                  borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
                ),
                child: ListView(
                  padding: const EdgeInsets.all(20),
                  children: [
                    if (isTestMode) ...[
                      TestModeBanner(filename: replay.testDataBannerFilename),
                      const SizedBox(height: 14),
                    ],
                    Text(
                      'What happened',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 6),
                    Text(
                      reading?.reason ??
                          'Urgent safety change detected. Please check on $childName immediately.',
                      style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                            fontSize: 17,
                            fontWeight: FontWeight.w600,
                          ),
                    ),
                    const SizedBox(height: 16),
                    // Live location map
                    ClipRRect(
                      borderRadius: BorderRadius.circular(16),
                      child: Stack(
                        children: [
                          SizedBox(
                            height: 220,
                            child: FlutterMap(
                              key: ValueKey('${lat.toStringAsFixed(4)}_${lon.toStringAsFixed(4)}'),
                              options: MapOptions(
                                initialCenter: point,
                                initialZoom: 15.5,
                              ),
                              children: [
                                TileLayer(
                                  urlTemplate:
                                      'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                                  userAgentPackageName: 'com.safenest.app',
                                ),
                                CircleLayer(
                                  circles: [
                                    for (final z in zones.where((z) => z.active))
                                      CircleMarker(
                                        point: LatLng(z.latitude, z.longitude),
                                        radius: z.radiusMeters,
                                        useRadiusInMeter: true,
                                        color: AppColors.primary.withValues(alpha: 0.14),
                                        borderColor: AppColors.primary,
                                        borderStrokeWidth: 1.5,
                                      ),
                                  ],
                                ),
                                MarkerLayer(
                                  markers: [
                                    Marker(
                                      point: point,
                                      width: 44,
                                      height: 44,
                                      child: Container(
                                        decoration: BoxDecoration(
                                          color: AppColors.emergency,
                                          shape: BoxShape.circle,
                                          border: Border.all(
                                            color: Colors.white,
                                            width: 3,
                                          ),
                                        ),
                                        child: const Icon(
                                          Icons.person_pin_circle_rounded,
                                          color: Colors.white,
                                          size: 24,
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                                Align(
                                  alignment: Alignment.bottomRight,
                                  child: Container(
                                    margin: const EdgeInsets.all(6),
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 6,
                                      vertical: 2,
                                    ),
                                    decoration: BoxDecoration(
                                      color: Colors.white.withValues(alpha: 0.88),
                                      borderRadius: BorderRadius.circular(4),
                                    ),
                                    child: const Text(
                                      '© OpenStreetMap contributors',
                                      style: TextStyle(
                                        fontSize: 10,
                                        color: Colors.black87,
                                      ),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                          Positioned(
                            top: 10,
                            left: 10,
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 10,
                                vertical: 6,
                              ),
                              decoration: BoxDecoration(
                                color: gpsValid
                                    ? AppColors.emergency
                                    : AppColors.warning,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(
                                    gpsValid
                                        ? Icons.my_location_rounded
                                        : Icons.gps_off_rounded,
                                    color: Colors.white,
                                    size: 14,
                                  ),
                                  const SizedBox(width: 6),
                                  Text(
                                    gpsValid
                                        ? 'Live location'
                                        : 'Last known location',
                                    style: const TextStyle(
                                      color: Colors.white,
                                      fontSize: 12,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 18),
                    // Action buttons (real tel: dialer links, never automatic calls)
                    Row(
                      children: [
                        Expanded(
                          child: FilledButton.icon(
                            style: FilledButton.styleFrom(
                              backgroundColor: AppColors.primary,
                              foregroundColor: Colors.white,
                              minimumSize: const Size.fromHeight(54),
                            ),
                            onPressed: () => openPhoneDialer(
                              context,
                              primaryContact?.phone ?? '',
                              launcher: telLauncherOverride,
                            ),
                            icon: const Icon(Icons.phone_rounded),
                            label: const Text('Call guardian'),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: FilledButton.icon(
                            style: FilledButton.styleFrom(
                              backgroundColor: AppColors.emergency,
                              foregroundColor: Colors.white,
                              minimumSize: const Size.fromHeight(54),
                            ),
                            onPressed: () {
                              if (isTestMode) {
                                if (testPhone == null) {
                                  showDialog<void>(
                                    context: context,
                                    builder: (ctx) => AlertDialog(
                                      icon: const Icon(
                                        Icons.science_rounded,
                                        color: AppColors.warning,
                                      ),
                                      title: const Text('Test Mode: 112 blocked'),
                                      content: const Text(
                                        'Real Police (112) cannot be dialed in Test Mode. '
                                        'Set TEST_PHONE_NUMBER in backend/.env to test dialing safely.',
                                      ),
                                      actions: [
                                        FilledButton(
                                          onPressed: () =>
                                              Navigator.of(ctx).pop(),
                                          child: const Text('Close'),
                                        ),
                                      ],
                                    ),
                                  );
                                  return;
                                }
                                confirmAndDialEmergency(
                                  context,
                                  number: testPhone,
                                  title: 'Call TEST number ($testPhone)?',
                                  body:
                                      'Test Mode is active. This opens the dialer with your configured TEST_PHONE_NUMBER instead of real Police (112).',
                                  launcher: telLauncherOverride,
                                );
                                return;
                              }
                              confirmAndDialEmergency(
                                context,
                                number: '112',
                                title: 'Call Police (112)?',
                                body:
                                    'This will open your phone dialer with 112. No call is placed automatically.',
                                launcher: telLauncherOverride,
                              );
                            },
                            icon: const Icon(Icons.local_hospital_rounded),
                            label: Text(isTestMode ? 'Call TEST' : 'Call 112'),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    SizedBox(
                      width: double.infinity,
                      child: OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size.fromHeight(52),
                        ),
                        onPressed: () async {
                          try {
                            if (AppConfig.useMockData || rawAlertId != null) {
                              await ref
                                  .read(alertsProvider.notifier)
                                  .acknowledge(alertId, note: "I'm checking");
                            }
                            ref
                                .read(dismissedEmergencyAlertIdProvider.notifier)
                                .state = alertId;
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(
                                  content: Text(
                                    (AppConfig.useMockData || rawAlertId != null)
                                        ? "Marked as \"I'm checking\"."
                                        : 'Alert minimized. No alert ID attached to this packet yet.',
                                  ),
                                ),
                              );
                              context.go('/home');
                            }
                          } catch (e) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text('Could not acknowledge: $e')),
                              );
                            }
                          }
                        },
                        icon: const Icon(Icons.visibility_rounded),
                        label: const Text("I'm checking"),
                      ),
                    ),
                    const SizedBox(height: 10),
                    SizedBox(
                      width: double.infinity,
                      child: TextButton.icon(
                        style: TextButton.styleFrom(
                          minimumSize: const Size.fromHeight(48),
                        ),
                        onPressed: () async {
                          try {
                            if (AppConfig.useMockData || rawAlertId != null) {
                              await ref
                                  .read(alertsProvider.notifier)
                                  .markFeedback(alertId, isFalseAlarm: true);
                            }
                            ref
                                .read(dismissedEmergencyAlertIdProvider.notifier)
                                .state = alertId;
                            if (AppConfig.useMockData) {
                              ref.read(mockScenarioProvider.notifier).state =
                                  MockScenario.safePlay;
                              ref
                                  .read(liveTelemetryProvider.notifier)
                                  .setScenario(MockScenario.safePlay);
                            }
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(
                                  content: Text(
                                    (AppConfig.useMockData || rawAlertId != null)
                                        ? 'Alert marked as false alarm.'
                                        : 'No alert ID attached yet. Check Alerts tab.',
                                  ),
                                ),
                              );
                              context.go('/home');
                            }
                          } catch (e) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text('Could not submit feedback: $e')),
                              );
                            }
                          }
                        },
                        icon: const Icon(Icons.check_circle_outline_rounded),
                        label: const Text('False alarm'),
                      ),
                    ),
                    const SizedBox(height: 14),
                    const SafetyDisclaimer(dense: true),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
