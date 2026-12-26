import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safenest/core/theme/app_theme.dart';
import 'package:safenest/data/models/auth_models.dart';
import 'package:safenest/data/providers/auth_providers.dart';
import 'package:safenest/features/onboarding/presentation/onboarding_screen.dart';

class _StubAuthController extends AuthController {
  _StubAuthController(AuthState initial) : super(null) {
    state = initial;
  }
}

void main() {
  group('E.164 phone validator', () {
    test('accepts valid E.164 numbers and rejects invalid ones', () {
      expect(validateE164Input('+919876543210'), isNull);
      expect(validateE164Input('+14155552671'), isNull);
      expect(validateE164Input('9876543210'), isNotNull);
      expect(validateE164Input('+0123456'), isNotNull);
      expect(validateE164Input(''), isNotNull);
    });
  });

  group('OnboardingScreen widget tests', () {
    testWidgets('shows parent phone step and rejects non-E.164 phone', (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authProvider.overrideWith(
              (ref) => _StubAuthController(
                const AuthState(
                  initialized: true,
                  token: 'tok',
                  user: AuthUser(
                    id: 'u1',
                    email: 'mom@test.local',
                    fullName: 'Mom',
                    role: 'parent',
                    phoneVerified: false,
                    onboardingCompleted: false,
                    childIds: [],
                  ),
                ),
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const OnboardingScreen(),
          ),
        ),
      );

      expect(find.text('Verify your phone number'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '9876543210');
      await tester.tap(find.text('Send OTP'));
      await tester.pump();
      expect(find.textContaining('E.164'), findsWidgets);
    });

    testWidgets('advances to guardians step and disables Finish until verified',
        (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authProvider.overrideWith(
              (ref) => _StubAuthController(
                const AuthState(
                  initialized: true,
                  token: 'tok',
                  user: AuthUser(
                    id: 'u1',
                    email: 'mom@test.local',
                    fullName: 'Mom',
                    role: 'parent',
                    phoneE164: '+919876543210',
                    phoneVerified: true,
                    onboardingCompleted: false,
                    childIds: ['child_01'],
                  ),
                ),
              ),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const OnboardingScreen(),
          ),
        ),
      );

      expect(find.text('Verify guardians'), findsOneWidget);
      final finishBtn = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, 'Finish & Go to Home'),
      );
      expect(finishBtn.onPressed, isNull);
    });
  });
}
