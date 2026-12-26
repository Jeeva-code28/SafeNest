import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/config/app_config.dart';
import '../models/alert_item.dart';
import '../models/child_profile.dart';
import '../models/live_reading.dart';
import '../models/safe_zone.dart';
import '../repositories/api_repository.dart';
import '../repositories/mock_repository.dart';
import '../repositories/safenest_repository.dart';
import 'auth_providers.dart';
import 'dataset_replay_provider.dart';

/// Theme mode toggle (Light / Dark / System).
final themeModeProvider = StateProvider<ThemeMode>((ref) => ThemeMode.light);

/// Privacy preferences (demo prototype toggles).
class PrivacySettings {
  const PrivacySettings({
    this.shareLocationInAlerts = true,
    this.anonymousModelImprovement = false,
    this.retainHistoryDays = 7,
  });

  final bool shareLocationInAlerts;
  final bool anonymousModelImprovement;
  final int retainHistoryDays;

  PrivacySettings copyWith({
    bool? shareLocationInAlerts,
    bool? anonymousModelImprovement,
    int? retainHistoryDays,
  }) =>
      PrivacySettings(
        shareLocationInAlerts: shareLocationInAlerts ?? this.shareLocationInAlerts,
        anonymousModelImprovement:
            anonymousModelImprovement ?? this.anonymousModelImprovement,
        retainHistoryDays: retainHistoryDays ?? this.retainHistoryDays,
      );
}

final privacySettingsProvider =
    StateProvider<PrivacySettings>((ref) => const PrivacySettings());

/// Active child ID: mock default in mock mode, or parent's owned child from JWT login in live mode.
final activeChildIdProvider = Provider<String>((ref) {
  if (AppConfig.useMockData) {
    return AppConfig.defaultChildId;
  }
  final auth = ref.watch(authProvider);
  final childIds = auth.user?.childIds ?? const [];
  if (childIds.isNotEmpty) {
    return childIds.first;
  }
  return 'child_01';
});

/// Single switchable repository provider (controlled solely by `AppConfig.useMockData`).
final repositoryProvider = Provider<SafeNestRepository>((ref) {
  if (AppConfig.useMockData) {
    final repo = MockRepository();
    ref.onDispose(repo.dispose);
    return repo;
  }
  final token = ref.watch(authProvider.select((s) => s.token));
  final repo = ApiRepository(
    authToken: token,
    tokenProvider: () => ref.read(authProvider.notifier).getFreshToken(),
    onUnauthorized: () {
      ref.read(authProvider.notifier).handleUnauthorized();
    },
  );
  ref.onDispose(repo.dispose);
  return repo;
});

/// Currently selected debug scenario (only active in mock mode).
final mockScenarioProvider = StateProvider<MockScenario>(
  (ref) => MockScenario.safePlay,
);

/// Combined live telemetry state including the 15-second offline watchdog.
class LiveTelemetryState {
  const LiveTelemetryState({
    this.latest,
    this.lastReceivedAt,
    this.isOffline = false,
    this.lastValidLatitude,
    this.lastValidLongitude,
    this.lastValidLocationTime,
    this.hrSamples = const [],
  });

  final LiveReading? latest;
  final DateTime? lastReceivedAt;
  final bool isOffline;
  final double? lastValidLatitude;
  final double? lastValidLongitude;
  final DateTime? lastValidLocationTime;
  final List<HrSample> hrSamples;

  DisplayStatus get displayStatus {
    if (isOffline || latest == null) return DisplayStatus.offline;
    return latest!.resolveDisplayStatus(isOffline: isOffline);
  }

  LiveTelemetryState copyWith({
    LiveReading? latest,
    DateTime? lastReceivedAt,
    bool? isOffline,
    double? lastValidLatitude,
    double? lastValidLongitude,
    DateTime? lastValidLocationTime,
    List<HrSample>? hrSamples,
  }) =>
      LiveTelemetryState(
        latest: latest ?? this.latest,
        lastReceivedAt: lastReceivedAt ?? this.lastReceivedAt,
        isOffline: isOffline ?? this.isOffline,
        lastValidLatitude: lastValidLatitude ?? this.lastValidLatitude,
        lastValidLongitude: lastValidLongitude ?? this.lastValidLongitude,
        lastValidLocationTime:
            lastValidLocationTime ?? this.lastValidLocationTime,
        hrSamples: hrSamples ?? this.hrSamples,
      );
}

class LiveTelemetryNotifier extends StateNotifier<LiveTelemetryState> {
  LiveTelemetryNotifier(
    this._repo,
    this._childId, {
    bool seedRecentHr = true,
  }) : super(const LiveTelemetryState()) {
    _init(seedRecentHr: seedRecentHr);
  }

  final SafeNestRepository _repo;
  final String _childId;
  StreamSubscription<LiveReading>? _sub;
  Timer? _watchdog;
  DateTime? _lastPacketClock;

  Future<void> _init({required bool seedRecentHr}) async {
    if (seedRecentHr) {
      try {
        final seededHr = await _repo.fetchRecentHr(_childId);
        if (mounted && seededHr.isNotEmpty) {
          state = state.copyWith(hrSamples: seededHr);
        }
      } catch (_) {
        // Non-fatal during startup or offline mode.
      }
    }

    _sub = _repo.watchLive(_childId).listen(_onReading, onError: (_) {
      if (mounted) {
        state = state.copyWith(isOffline: true);
      }
    });

    // Check every second whether >15 s elapsed without a packet -> Offline
    _watchdog = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      final last = _lastPacketClock;
      if (last == null) return;
      final elapsed = DateTime.now().difference(last);
      if (elapsed >= AppConfig.offlineTimeout && !state.isOffline) {
        state = state.copyWith(isOffline: true);
      }
    });
  }

  void _onReading(LiveReading reading) {
    if (!mounted) return;
    _lastPacketClock = DateTime.now();

    final updatedHr = List<HrSample>.from(state.hrSamples);
    if (reading.sensorContact && reading.heartRate != null) {
      updatedHr.add(
        HrSample(
          timestamp: reading.timestamp,
          hr: reading.heartRate!,
          min: reading.hrUsualMin,
          max: reading.hrUsualMax,
        ),
      );
      if (updatedHr.length > 60) {
        updatedHr.removeAt(0);
      }
    }

    final hasValidGps =
        reading.gpsValid && reading.latitude != null && reading.longitude != null;

    state = state.copyWith(
      latest: reading,
      lastReceivedAt: _lastPacketClock,
      isOffline: false,
      lastValidLatitude: hasValidGps ? reading.latitude : state.lastValidLatitude,
      lastValidLongitude:
          hasValidGps ? reading.longitude : state.lastValidLongitude,
      lastValidLocationTime:
          hasValidGps ? reading.timestamp : state.lastValidLocationTime,
      hrSamples: updatedHr,
    );
  }

  void setScenario(MockScenario scenario) {
    _repo.setScenario(scenario);
    // Keep last packet clock intact for deviceOffline so parent sees 15s timeout
    // transition into Offline naturally (or force immediate offline preview via debug sheet).
    if (scenario != MockScenario.deviceOffline) {
      _lastPacketClock = DateTime.now();
      state = state.copyWith(isOffline: false);
    }
  }

  /// Fast-forwards the offline watchdog immediately when testing "Device offline" scenario.
  void forceOfflineNow() {
    _lastPacketClock =
        DateTime.now().subtract(AppConfig.offlineTimeout + const Duration(seconds: 2));
    state = state.copyWith(isOffline: true);
  }

  void clearHistory() {
    state = state.copyWith(hrSamples: const []);
  }

  @override
  void dispose() {
    _sub?.cancel();
    _watchdog?.cancel();
    super.dispose();
  }
}

final liveTelemetryProvider =
    StateNotifierProvider<LiveTelemetryNotifier, LiveTelemetryState>((ref) {
  final replayStream = ref.watch(activeReplayStreamProvider);
  if (replayStream != null) {
    final replayRepo = ApiRepository(authToken: replayStream.token);
    ref.onDispose(replayRepo.dispose);
    return LiveTelemetryNotifier(
      replayRepo,
      replayStream.childId,
      seedRecentHr: false,
    );
  }
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return LiveTelemetryNotifier(repo, childId);
});

/// Profile & trend data provider.
final childProfileProvider = FutureProvider<ChildProfile>((ref) async {
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return repo.fetchProfile(childId);
});

/// Safe zones CRUD notifier.
class ZonesNotifier extends StateNotifier<AsyncValue<List<SafeZone>>> {
  ZonesNotifier(this._repo, this._childId) : super(const AsyncValue.loading()) {
    load();
  }

  final SafeNestRepository _repo;
  final String _childId;

  Future<void> load() async {
    try {
      final zones = await _repo.fetchZones(_childId);
      if (mounted) state = AsyncValue.data(zones);
    } catch (e, st) {
      if (mounted) state = AsyncValue.error(e, st);
    }
  }

  Future<void> add(SafeZone zone) async {
    await _repo.addZone(zone);
    await load();
  }

  Future<void> update(SafeZone zone) async {
    await _repo.updateZone(zone);
    await load();
  }

  Future<void> remove(String zoneId) async {
    await _repo.deleteZone(zoneId);
    await load();
  }
}

final zonesProvider =
    StateNotifierProvider<ZonesNotifier, AsyncValue<List<SafeZone>>>((ref) {
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return ZonesNotifier(repo, childId);
});

/// Location history provider.
final locationHistoryProvider =
    FutureProvider<List<LocationSample>>((ref) async {
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return repo.fetchLocationHistory(childId);
});

/// Alerts CRUD & feedback notifier.
class AlertsNotifier extends StateNotifier<AsyncValue<List<AlertItem>>> {
  AlertsNotifier(this._repo, this._childId)
      : super(const AsyncValue.loading()) {
    load();
  }

  final SafeNestRepository _repo;
  final String _childId;

  Future<void> load() async {
    try {
      final items = await _repo.fetchAlerts(_childId);
      if (mounted) state = AsyncValue.data(items);
    } catch (e, st) {
      if (mounted) state = AsyncValue.error(e, st);
    }
  }

  Future<void> acknowledge(String alertId, {String note = "I'm checking"}) async {
    await _repo.acknowledgeAlert(alertId, note: note);
    await load();
  }

  Future<void> markFeedback(String alertId, {required bool isFalseAlarm}) async {
    await _repo.markAlertFeedback(
      alertId,
      isFalseAlarm: isFalseAlarm,
      childId: _childId,
    );
    await load();
  }
}

final alertsProvider =
    StateNotifierProvider<AlertsNotifier, AsyncValue<List<AlertItem>>>((ref) {
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return AlertsNotifier(repo, childId);
});

/// Emergency contacts CRUD notifier.
class ContactsNotifier
    extends StateNotifier<AsyncValue<List<EmergencyContact>>> {
  ContactsNotifier(this._repo, this._childId)
      : super(const AsyncValue.loading()) {
    load();
  }

  final SafeNestRepository _repo;
  final String _childId;

  Future<void> load() async {
    try {
      final items = await _repo.fetchContacts(_childId);
      if (mounted) state = AsyncValue.data(items);
    } catch (e, st) {
      if (mounted) state = AsyncValue.error(e, st);
    }
  }

  Future<void> add(EmergencyContact contact) async {
    await _repo.addContact(contact);
    await load();
  }

  Future<void> update(EmergencyContact contact) async {
    await _repo.updateContact(contact);
    await load();
  }

  Future<void> remove(String contactId) async {
    await _repo.deleteContact(contactId);
    await load();
  }
}

final contactsProvider = StateNotifierProvider<ContactsNotifier,
    AsyncValue<List<EmergencyContact>>>((ref) {
  final repo = ref.watch(repositoryProvider);
  final childId = ref.watch(activeChildIdProvider);
  return ContactsNotifier(repo, childId);
});

/// Tracks whether the user dismissed the full-screen Emergency overlay for the
/// currently active alert ID so they can continue browsing if already checking.
final dismissedEmergencyAlertIdProvider = StateProvider<String?>((ref) => null);
