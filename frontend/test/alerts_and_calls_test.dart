import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safenest/core/theme/app_theme.dart';
import 'package:safenest/core/utils/call_launcher.dart';
import 'package:safenest/data/models/alert_item.dart';

void main() {
  group('AlertItem delivery status parsing', () {
    test('summarizes SMS sent and Telegram backup fallback', () {
      final smsSent = AlertItem.fromJson({
        'id': 'a1',
        'child_id': 'c1',
        'timestamp': '2026-12-26T12:00:00Z',
        'severity': 'Emergency',
        'reason': 'Outside safe zone',
        'status': 'open',
        'deliveries': [
          {
            'id': 'd1',
            'channel': 'sms',
            'recipient': '+919876543210',
            'provider': 'mock',
            'status': 'sent',
            'attempt_count': 1,
          },
        ],
      });
      expect(smsSent.deliverySummaryLabel, 'SMS sent');

      final fallback = AlertItem.fromJson({
        'id': 'a2',
        'child_id': 'c1',
        'timestamp': '2026-12-26T12:05:00Z',
        'severity': 'Emergency',
        'reason': 'Fall detected',
        'status': 'open',
        'deliveries': [
          {
            'id': 'd2',
            'channel': 'sms',
            'recipient': '+919876543210',
            'provider': 'twilio',
            'status': 'failed',
            'attempt_count': 3,
          },
          {
            'id': 'd3',
            'channel': 'telegram',
            'recipient': '12345',
            'provider': 'telegram',
            'status': 'sent',
            'attempt_count': 1,
          },
        ],
      });
      expect(fallback.deliverySummaryLabel, 'SMS failed · Telegram sent');
    });
  });

  group('Call launcher safety checks', () {
    testWidgets('openPhoneDialer launches sanitized tel: URI without auto call',
        (tester) async {
      Uri? launched;
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(),
          home: Scaffold(
            body: Builder(
              builder: (ctx) => ElevatedButton(
                onPressed: () => openPhoneDialer(
                  ctx,
                  '+91 98765-43210',
                  launcher: (uri) async {
                    launched = uri;
                    return true;
                  },
                ),
                child: const Text('Dial'),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Dial'));
      await tester.pump();
      expect(launched.toString(), 'tel:+919876543210');
    });

    testWidgets('Police 112 requires confirmation dialog before launching dialer',
        (tester) async {
      final calls = <Uri>[];
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(),
          home: Scaffold(
            body: Builder(
              builder: (ctx) => ElevatedButton(
                onPressed: () => confirmAndDialEmergency(
                  ctx,
                  number: '112',
                  title: 'Call Police (112)?',
                  body: 'Opens phone dialer with 112.',
                  launcher: (uri) async {
                    calls.add(uri);
                    return true;
                  },
                ),
                child: const Text('Call 112'),
              ),
            ),
          ),
        ),
      );

      // Tap button -> dialog appears, NO call launched yet
      await tester.tap(find.text('Call 112'));
      await tester.pumpAndSettle();
      expect(find.text('Call Police (112)?'), findsOneWidget);
      expect(calls, isEmpty);

      // Cancel -> NO call launched
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(calls, isEmpty);

      // Tap again and confirm -> launches tel:112
      await tester.tap(find.text('Call 112'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Open dialer (112)'));
      await tester.pumpAndSettle();
      expect(calls.length, 1);
      expect(calls.first.toString(), 'tel:112');
    });
  });
}
