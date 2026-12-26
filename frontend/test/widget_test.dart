import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safenest/core/theme/app_theme.dart';
import 'package:safenest/data/models/auth_models.dart';
import 'package:safenest/data/models/live_reading.dart';
import 'package:safenest/data/providers/auth_providers.dart';
import 'package:safenest/features/auth/presentation/login_screen.dart';
import 'package:safenest/features/home/presentation/widgets/status_card.dart';
import 'package:safenest/features/home/presentation/widgets/vitals_grid.dart';

LiveReading _sampleReading({
  String status = 'Safe',
  String reason = 'All readings normal.',
  bool sensorContact = true,
  bool gpsValid = true,
  double? heartRate = 96,
  double? spo2 = 98,
  double? skinTemp = 33.4,
}) {
  return LiveReading(
    childId: 'C01',
    timestamp: DateTime(2026, 12, 25, 16, 30, 0),
    status: status,
    reason: reason,
    heartRate: heartRate,
    hrUsualMin: 85,
    hrUsualMax: 105,
    spo2: spo2,
    skinTemp: skinTemp,
    activity: 'play',
    latitude: 13.0001,
    longitude: 80.0001,
    gpsValid: gpsValid,
    sensorContact: sensorContact,
    battery: 76,
  );
}

Widget _wrap(Widget child) {
  return MaterialApp(
    theme: AppTheme.light(),
    home: Scaffold(body: Padding(padding: const EdgeInsets.all(16), child: child)),
  );
}

void main() {
  group('LiveReading safety rules', () {
    test('all six mock scenarios are defined', () {
      expect(MockScenario.values.length, 6);
    });

    test('offline always overrides status and never returns Safe', () {
      final reading = _sampleReading(status: 'Safe');
      expect(reading.resolveDisplayStatus(isOffline: true), DisplayStatus.offline);
    });

    test('band not worn never returns Safe', () {
      final reading = _sampleReading(status: 'Safe', sensorContact: false);
      expect(
        reading.resolveDisplayStatus(isOffline: false),
        DisplayStatus.bandNotWorn,
      );
    });

    test('emergency overrides band not worn when geofence triggers', () {
      final reading = _sampleReading(
        status: 'Emergency',
        sensorContact: false,
        reason: 'Outside the safe zone.',
      );
      expect(
        reading.resolveDisplayStatus(isOffline: false),
        DisplayStatus.emergency,
      );
    });
  });

  group('StatusCard widget states', () {
    testWidgets('shows Safe with icon, text, and reason', (tester) async {
      await tester.pumpWidget(
        _wrap(
          StatusCard(
            displayStatus: DisplayStatus.safe,
            reading: _sampleReading(
              status: 'Safe',
              reason: 'Playing safely inside Home zone.',
            ),
            lastReceivedAt: DateTime(2026, 12, 25, 16, 30, 0),
          ),
        ),
      );

      expect(find.text('Safe'), findsOneWidget);
      expect(find.text('Playing safely inside Home zone.'), findsOneWidget);
      expect(find.byIcon(Icons.verified_user_rounded), findsOneWidget);
    });

    testWidgets('shows Warning with icon and text', (tester) async {
      await tester.pumpWidget(
        _wrap(
          StatusCard(
            displayStatus: DisplayStatus.warning,
            reading: _sampleReading(
              status: 'Warning',
              reason: 'Close to boundary.',
            ),
            lastReceivedAt: DateTime(2026, 12, 25, 16, 31, 0),
          ),
        ),
      );

      expect(find.text('Warning'), findsOneWidget);
      expect(find.text('Close to boundary.'), findsOneWidget);
      expect(find.byIcon(Icons.warning_amber_rounded), findsOneWidget);
    });

    testWidgets('shows Emergency with icon, text, and Open Emergency View button', (tester) async {
      var opened = false;
      await tester.pumpWidget(
        _wrap(
          StatusCard(
            displayStatus: DisplayStatus.emergency,
            reading: _sampleReading(
              status: 'Emergency',
              reason: 'Fall detected with little movement.',
            ),
            lastReceivedAt: DateTime(2026, 12, 25, 16, 32, 0),
            onOpenEmergency: () => opened = true,
          ),
        ),
      );

      expect(find.text('Emergency'), findsOneWidget);
      expect(find.text('Fall detected with little movement.'), findsOneWidget);
      expect(find.byIcon(Icons.emergency_rounded), findsOneWidget);
      await tester.tap(find.text('Open Emergency View'));
      expect(opened, isTrue);
    });

    testWidgets('shows Band not worn and hides Safe wording', (tester) async {
      await tester.pumpWidget(
        _wrap(
          StatusCard(
            displayStatus: DisplayStatus.bandNotWorn,
            reading: _sampleReading(sensorContact: false, heartRate: null),
            lastReceivedAt: DateTime(2026, 12, 25, 16, 33, 0),
          ),
        ),
      );

      expect(find.text('Band not worn'), findsOneWidget);
      expect(find.byIcon(Icons.watch_off_rounded), findsOneWidget);
      expect(find.text('Safe'), findsNothing);
    });

    testWidgets('shows Offline with last known time and never Safe', (tester) async {
      await tester.pumpWidget(
        _wrap(
          StatusCard(
            displayStatus: DisplayStatus.offline,
            reading: _sampleReading(status: 'Safe'),
            lastReceivedAt: DateTime(2026, 12, 25, 16, 34, 0),
          ),
        ),
      );

      expect(find.text('Offline'), findsOneWidget);
      expect(find.byIcon(Icons.wifi_off_rounded), findsOneWidget);
      expect(find.textContaining('Last known:'), findsOneWidget);
      expect(find.text('Safe'), findsNothing);
    });
  });

  group('VitalsGrid safety rules', () {
    testWidgets('shows vitals vs usual when band is worn and online', (tester) async {
      await tester.pumpWidget(
        _wrap(
          VitalsGrid(
            displayStatus: DisplayStatus.safe,
            reading: _sampleReading(),
          ),
        ),
      );

      expect(find.text('Heart rate'), findsOneWidget);
      expect(find.text('96'), findsOneWidget);
      expect(find.text('Oxygen (SpO₂)'), findsOneWidget);
      expect(find.text('Skin temperature'), findsOneWidget);
      expect(find.textContaining('Usual: 85–105 bpm'), findsOneWidget);
    });

    testWidgets('hides vitals when sensor_contact is false', (tester) async {
      await tester.pumpWidget(
        _wrap(
          VitalsGrid(
            displayStatus: DisplayStatus.bandNotWorn,
            reading: _sampleReading(sensorContact: false, heartRate: 120, spo2: 98, skinTemp: 34.0),
          ),
        ),
      );

      expect(find.text('Band not worn'), findsOneWidget);
      expect(find.text('Heart rate'), findsNothing);
      expect(find.text('120'), findsNothing);
    });

    testWidgets('hides vitals when Offline', (tester) async {
      await tester.pumpWidget(
        _wrap(
          VitalsGrid(
            displayStatus: DisplayStatus.offline,
            reading: _sampleReading(status: 'Safe'),
          ),
        ),
      );

      expect(find.text('Vitals paused while offline'), findsOneWidget);
      expect(find.text('Heart rate'), findsNothing);
    });
  });

  group('LoginScreen error display', () {
    testWidgets('renders login form and shows auth error message', (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authProvider.overrideWith(
              (ref) => _FakeAuthController(
                const AuthState(
                  initialized: true,
                  errorMessage: 'Invalid email or password.',
                ),
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const LoginScreen(),
          ),
        ),
      );

      expect(find.text('Welcome to SafeNest'), findsOneWidget);
      expect(find.text('Invalid email or password.'), findsOneWidget);
      expect(find.text('Continue with Google'), findsOneWidget);
    });
  });
}

class _FakeAuthController extends AuthController {
  _FakeAuthController(AuthState initial) : super(null) {
    state = initial;
  }
}
