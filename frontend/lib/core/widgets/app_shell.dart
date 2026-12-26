import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../data/models/live_reading.dart';
import '../../data/providers/app_providers.dart';
import '../config/app_config.dart';

class AppShell extends ConsumerWidget {
  const AppShell({super.key, required this.navigationShell});

  final StatefulNavigationShell navigationShell;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final live = ref.watch(liveTelemetryProvider);
    final openEmergency = live.displayStatus == DisplayStatus.emergency;

    return Scaffold(
      body: navigationShell,
      floatingActionButton: AppConfig.useMockData
          ? FloatingActionButton.small(
              tooltip: 'Debug scenarios',
              onPressed: () => showDebugScenarioSheet(context, ref),
              child: const Icon(Icons.tune_rounded),
            )
          : null,
      bottomNavigationBar: NavigationBar(
        selectedIndex: navigationShell.currentIndex,
        onDestinationSelected: (index) {
          navigationShell.goBranch(
            index,
            initialLocation: index == navigationShell.currentIndex,
          );
        },
        destinations: [
          const NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home_rounded),
            label: 'Home',
          ),
          const NavigationDestination(
            icon: Icon(Icons.map_outlined),
            selectedIcon: Icon(Icons.map_rounded),
            label: 'Map',
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: openEmergency,
              child: const Icon(Icons.notifications_outlined),
            ),
            selectedIcon: Badge(
              isLabelVisible: openEmergency,
              child: const Icon(Icons.notifications_rounded),
            ),
            label: 'Alerts',
          ),
          const NavigationDestination(
            icon: Icon(Icons.person_outline_rounded),
            selectedIcon: Icon(Icons.person_rounded),
            label: 'Profile',
          ),
        ],
      ),
    );
  }
}

/// Debug menu bottom sheet exposing all 6 mock scenarios required by the brief.
Future<void> showDebugScenarioSheet(BuildContext context, WidgetRef ref) async {
  final current = ref.read(mockScenarioProvider);
  await showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    builder: (sheetCtx) {
      return SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 4, 20, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Mock Scenarios (Debug)',
                style: Theme.of(sheetCtx).textTheme.titleLarge,
              ),
              const SizedBox(height: 4),
              Text(
                'Replays simulated sensor packets every second for Aarav (C01).',
                style: Theme.of(sheetCtx).textTheme.bodyMedium,
              ),
              const SizedBox(height: 12),
              for (final scenario in MockScenario.values)
                ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 8),
                  minVerticalPadding: 10,
                  leading: Icon(
                    _scenarioIcon(scenario),
                    color: _scenarioColor(scenario),
                  ),
                  title: Text(
                    scenario.title,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  subtitle: Text(scenario.subtitle),
                  trailing: current == scenario
                      ? Icon(
                          Icons.check_circle_rounded,
                          color: Theme.of(sheetCtx).colorScheme.primary,
                        )
                      : null,
                  onTap: () {
                    ref.read(mockScenarioProvider.notifier).state = scenario;
                    ref.read(dismissedEmergencyAlertIdProvider.notifier).state =
                        null;
                    ref.read(liveTelemetryProvider.notifier).setScenario(scenario);
                    if (scenario == MockScenario.deviceOffline) {
                      ref
                          .read(liveTelemetryProvider.notifier)
                          .forceOfflineNow();
                    }
                    Navigator.of(sheetCtx).pop();
                    if (scenario == MockScenario.emergencyOutsideFast ||
                        scenario == MockScenario.fallNoMovement) {
                      context.push('/emergency');
                    }
                  },
                ),
            ],
          ),
        ),
      );
    },
  );
}

IconData _scenarioIcon(MockScenario s) => switch (s) {
      MockScenario.safePlay => Icons.verified_user_rounded,
      MockScenario.warningNearBoundary => Icons.warning_amber_rounded,
      MockScenario.emergencyOutsideFast => Icons.directions_run_rounded,
      MockScenario.fallNoMovement => Icons.personal_injury_rounded,
      MockScenario.bandRemoved => Icons.watch_off_rounded,
      MockScenario.deviceOffline => Icons.wifi_off_rounded,
    };

Color _scenarioColor(MockScenario s) => switch (s) {
      MockScenario.safePlay => const Color(0xFF2E7D32),
      MockScenario.warningNearBoundary => const Color(0xFFB26A00),
      MockScenario.emergencyOutsideFast => const Color(0xFFC62828),
      MockScenario.fallNoMovement => const Color(0xFFC62828),
      MockScenario.bandRemoved => const Color(0xFF6A4C93),
      MockScenario.deviceOffline => const Color(0xFF526071),
    };
