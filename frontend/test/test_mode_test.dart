import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safenest/core/theme/app_theme.dart';
import 'package:safenest/core/widgets/test_mode_banner.dart';
import 'package:safenest/data/models/auth_models.dart';
import 'package:safenest/data/models/child_profile.dart';
import 'package:safenest/data/models/dataset_replay_models.dart';
import 'package:safenest/data/models/live_reading.dart';
import 'package:safenest/data/providers/app_providers.dart';
import 'package:safenest/data/providers/auth_providers.dart';
import 'package:safenest/data/providers/dataset_replay_provider.dart';
import 'package:safenest/features/emergency/presentation/emergency_screen.dart';
import 'package:safenest/features/home/presentation/home_screen.dart';

class _StubAuthController extends AuthController {
  _StubAuthController(AuthState initial) : super(null) {
    state = initial;
  }
}

class _StubReplayController extends DatasetReplayController {
  _StubReplayController(DatasetReplayState initial) {
    state = initial;
  }
}

class _StubLiveNotifier extends LiveTelemetryNotifier {
  _StubLiveNotifier(super.repo, super.childId, this._initial)
      : super(seedRecentHr: false) {
    if (_initial != null) {
      state = state.copyWith(latest: _initial, lastReceivedAt: DateTime.now());
    }
  }

  final LiveReading? _initial;

  @override
  set state(LiveTelemetryState value) {
    // Keep stubbed reading pinned during test even if underlying mock ticks.
    if (_initial != null) {
      super.state = value.copyWith(latest: _initial, lastReceivedAt: DateTime.now());
    } else {
      super.state = value;
    }
  }
}

void main() {
  testWidgets('TestModeBanner displays persistent TEST MODE indicator',
      (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light(),
        home: const Scaffold(body: TestModeBanner(filename: 'demo.csv')),
      ),
    );
    expect(find.text('TEST MODE · demo.csv'), findsOneWidget);
    expect(find.text('TEST'), findsOneWidget);
  });

  testWidgets('HomeScreen hides Upload dataset button for parents and shows for admins',
      (tester) async {
    Widget buildForRole(String role) => ProviderScope(
          key: ValueKey(role),
          overrides: [
            authProvider.overrideWith(
              (ref) => _StubAuthController(
                AuthState(
                  initialized: true,
                  token: 'tok',
                  user: AuthUser(
                    id: 'u1',
                    email: '$role@test.local',
                    fullName: role,
                    role: role,
                    onboardingCompleted: true,
                    childIds: const ['child_01'],
                  ),
                ),
              ),
            ),
            childProfileProvider.overrideWith(
              (ref) async => const ChildProfile(
                id: 'child_01',
                name: 'Aarav',
                age: 7,
                ageGroupLabel: 'school-age',
                bandId: 'band',
                baselineProgress: 0.5,
                baselineSamples: 100,
                baselineTarget: 200,
                hrUsualMin: 80,
                hrUsualMax: 110,
                dailyTrends: [],
                weeklyTrends: [],
              ),
            ),
            zonesProvider.overrideWith(
              (ref) => ZonesNotifier(ref.read(repositoryProvider), 'child_01'),
            ),
            liveTelemetryProvider.overrideWith(
              (ref) => _StubLiveNotifier(ref.read(repositoryProvider), 'child_01', null),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const HomeScreen(),
          ),
        );

    await tester.pumpWidget(buildForRole('parent'));
    await tester.pump();
    expect(find.byTooltip('Upload dataset'), findsNothing);

    await tester.pumpWidget(buildForRole('admin'));
    await tester.pump();
    expect(find.byTooltip('Upload dataset'), findsOneWidget);
  });

  testWidgets('EmergencyScreen dials TEST_PHONE_NUMBER instead of 112 in Test Mode',
      (tester) async {
    final dialed = <Uri>[];
    final testReading = LiveReading(
      childId: 'child_01',
      timestamp: DateTime(2026, 12, 26, 12, 0),
      status: 'Emergency',
      reason: 'Outside safe zone',
      heartRate: 110,
      hrUsualMin: 80,
      hrUsualMax: 105,
      spo2: 98,
      skinTemp: 36.4,
      activity: 'running',
      latitude: 12.98,
      longitude: 77.60,
      gpsValid: true,
      sensorContact: true,
      battery: 90,
      isTest: true,
      testPhoneNumber: '+919000011111',
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          datasetReplayProvider.overrideWith(
            (ref) => _StubReplayController(
              const DatasetReplayState(
                replayStatus: ReplayStatus(
                  state: 'running',
                  isTest: true,
                  testPhoneNumber: '+919000011111',
                  speed: 5,
                  currentIndex: 1,
                  totalRows: 10,
                  batteryLevel: 90,
                ),
              ),
            ),
          ),
          liveTelemetryProvider.overrideWith(
            (ref) => _StubLiveNotifier(
              ref.read(repositoryProvider),
              'child_01',
              testReading,
            ),
          ),
        ],
        child: MaterialApp(
          theme: AppTheme.light(),
          home: EmergencyScreen(
            telLauncherOverride: (uri) async {
              dialed.add(uri);
              return true;
            },
          ),
        ),
      ),
    );
    await tester.pump();

    expect(find.text('TEST'), findsOneWidget);
    expect(find.text('Call TEST'), findsOneWidget);
    expect(find.text('Call 112'), findsNothing);

    await tester.tap(find.text('Call TEST'));
    await tester.pumpAndSettle();
    expect(find.text('Call TEST number (+919000011111)?'), findsOneWidget);
    await tester.tap(find.text('Open dialer (+919000011111)'));
    await tester.pumpAndSettle();

    expect(dialed.length, 1);
    expect(dialed.first.toString(), 'tel:+919000011111');
  });
}
