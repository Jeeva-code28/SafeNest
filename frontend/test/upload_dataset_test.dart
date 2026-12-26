import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:safenest/core/theme/app_theme.dart';
import 'package:safenest/data/models/auth_models.dart';
import 'package:safenest/data/models/child_profile.dart';
import 'package:safenest/data/models/dataset_replay_models.dart';
import 'package:safenest/data/providers/app_providers.dart';
import 'package:safenest/data/providers/auth_providers.dart';
import 'package:safenest/data/providers/dataset_replay_provider.dart';
import 'package:safenest/features/home/presentation/home_screen.dart';
import 'package:safenest/features/home/presentation/widgets/upload_dataset_sheet.dart';

class _StubReplayController extends DatasetReplayController {
  _StubReplayController(DatasetReplayState initial) {
    state = initial;
  }
}

class _StubAuthController extends AuthController {
  _StubAuthController(AuthState initial) : super(null) {
    state = initial;
  }
}

class _StubLiveNotifier extends LiveTelemetryNotifier {
  _StubLiveNotifier(super.repo, super.childId) : super(seedRecentHr: false);
}

void main() {
  group('Dataset & Replay models', () {
    test('DatasetUploadResult parses counts and child IDs', () {
      final result = DatasetUploadResult.fromJson({
        'id': 'ds_1',
        'filename': 'demo_upload.csv',
        'size_bytes': 1234,
        'row_count': 60,
        'child_ids': ['child_01', 'child_02'],
        'status': 'validated',
        'validation_summary': {
          'valid_rows': 55,
          'band_not_worn_rows': 3,
          'missing_timestamp_rows': 0,
          'missing_vital_rows': 2,
          'missing_motion_rows': 0,
          'impossible_value_rows': 1,
          'gps_invalid_rows': 0,
          'impossible_counts_by_column': {'heart_rate': 1},
        },
        'created_at': '2026-12-26T04:00:00Z',
      });

      expect(result.filename, 'demo_upload.csv');
      expect(result.rowCount, 60);
      expect(result.validRows, 55);
      expect(result.childIds, ['child_01', 'child_02']);
      expect(result.bandNotWornRows, 3);
      expect(result.impossibleCountsByColumn, {'heart_rate': 1});
      expect(result.hasQualityWarnings, isTrue);
    });

    test('ReplayStatus computes progress and active flags', () {
      final status = ReplayStatus.fromJson({
        'session_id': 'rs_1',
        'dataset_id': 'ds_1',
        'child_id': 'child_01',
        'state': 'running',
        'speed': 5.0,
        'current_index': 25,
        'total_rows': 100,
        'battery_level': 98.5,
      });

      expect(status.isRunning, isTrue);
      expect(status.isActive, isTrue);
      expect(status.progress, 0.25);
      expect(status.batteryLevel, 98.5);
    });
  });

  group('HomeScreen upload button and test data banner', () {
    testWidgets('places Upload dataset button left of theme toggle and shows banner',
        (tester) async {
      final replayState = DatasetReplayState(
        token: 'tok',
        user: const AuthUser(
          id: 'u1',
          email: 'admin@test.local',
          fullName: 'Admin',
          role: 'admin',
          childIds: [],
        ),
        activeStream: const ReplayStreamTarget(
          childId: 'child_01',
          filename: 'demo_upload.csv',
          token: 'tok',
          sessionKey: 1,
        ),
        replayStatus: const ReplayStatus(
          state: 'running',
          speed: 5,
          currentIndex: 10,
          totalRows: 100,
          batteryLevel: 99,
        ),
      );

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
                    email: 'admin@test.local',
                    fullName: 'Admin',
                    role: 'admin',
                    childIds: [],
                  ),
                ),
              ),
            ),
            datasetReplayProvider
                .overrideWith((ref) => _StubReplayController(replayState)),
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
              (ref) => _StubLiveNotifier(ref.read(repositoryProvider), 'child_01'),
            ),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: const HomeScreen(),
          ),
        ),
      );
      await tester.pump();

      final uploadFinder = find.byTooltip('Upload dataset');
      final themeFinder = find.byTooltip('Switch light/dark theme');
      expect(uploadFinder, findsOneWidget);
      expect(themeFinder, findsOneWidget);
      expect(
        tester.getTopLeft(uploadFinder).dx,
        lessThan(tester.getTopLeft(themeFinder).dx),
      );
      expect(find.text('Test data: demo_upload.csv'), findsOneWidget);
    });
  });

  group('UploadDatasetSheet states', () {
    testWidgets('shows missing column error and validation result', (tester) async {
      final state = DatasetReplayState(
        token: 'tok',
        user: const AuthUser(
          id: 'u1',
          email: 'parent@test.local',
          fullName: 'Parent',
          role: 'parent',
          childIds: ['child_01'],
        ),
        errorMessage: 'CSV is missing required columns: spo2',
      );

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            datasetReplayProvider
                .overrideWith((ref) => _StubReplayController(state)),
          ],
          child: MaterialApp(
            theme: AppTheme.light(),
            home: Scaffold(
              body: Builder(
                builder: (ctx) => ElevatedButton(
                  onPressed: () => showUploadDatasetSheet(ctx),
                  child: const Text('Open'),
                ),
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Open'));
      await tester.pumpAndSettle();

      expect(find.text('Upload dataset (Admin)'), findsOneWidget);
      expect(find.text('CSV is missing required columns: spo2'), findsOneWidget);
      expect(find.text('Role: parent'), findsOneWidget);
    });
  });
}
