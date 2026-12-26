import 'dart:async';
import 'dart:math';

import '../models/alert_item.dart';
import '../models/child_profile.dart';
import '../models/live_reading.dart';
import '../models/safe_zone.dart';
import 'safenest_repository.dart';

/// Local mock implementation that replays realistic 1 Hz sensor data across
/// all six SafeNest debug scenarios for a fictional child ("Aarav", C01).
class MockRepository implements SafeNestRepository {
  MockRepository() {
    _seed();
  }

  final _rng = Random(42);
  final _controller = StreamController<LiveReading>.broadcast();
  Timer? _timer;
  int _tick = 0;
  double _battery = 76.0;
  MockScenario _scenario = MockScenario.safePlay;

  late List<SafeZone> _zones;
  late List<AlertItem> _alerts;
  late List<EmergencyContact> _contacts;
  late List<LocationSample> _history;
  late List<HrSample> _hrHistory;

  void _seed() {
    final now = DateTime.now();
    _zones = [
      const SafeZone(
        id: 'zone_home',
        childId: 'C01',
        name: 'Home',
        zoneType: 'home',
        latitude: 13.0001,
        longitude: 80.0001,
        radiusMeters: 120,
      ),
      const SafeZone(
        id: 'zone_school',
        childId: 'C01',
        name: 'Greenwood Primary',
        zoneType: 'school',
        latitude: 13.0038,
        longitude: 80.0031,
        radiusMeters: 150,
      ),
      const SafeZone(
        id: 'zone_park',
        childId: 'C01',
        name: 'Neighborhood Park',
        zoneType: 'park',
        latitude: 12.9978,
        longitude: 80.0024,
        radiusMeters: 110,
      ),
    ];

    _contacts = [
      const EmergencyContact(
        id: 'ct_1',
        childId: 'C01',
        name: 'Priya Nair',
        relationship: 'Mother',
        phone: '+91 98400 11223',
        priority: 1,
      ),
      const EmergencyContact(
        id: 'ct_2',
        childId: 'C01',
        name: 'Karthik Nair',
        relationship: 'Father',
        phone: '+91 98400 44556',
        priority: 2,
      ),
      const EmergencyContact(
        id: 'ct_3',
        childId: 'C01',
        name: 'Meera Iyer',
        relationship: 'Grandmother',
        phone: '+91 98400 77889',
        priority: 3,
      ),
    ];

    _alerts = [
      AlertItem(
        id: 'al_1',
        childId: 'C01',
        timestamp: now.subtract(const Duration(hours: 2, minutes: 14)),
        severity: 'Warning',
        reason: 'Child moved close to the boundary of Neighborhood Park.',
        state: AlertState.acknowledged,
        ackNote: "I'm checking",
      ),
      AlertItem(
        id: 'al_2',
        childId: 'C01',
        timestamp: now.subtract(const Duration(days: 1, hours: 3)),
        severity: 'Warning',
        reason: 'Heart rate stayed slightly higher than usual during rest.',
        state: AlertState.falseAlarm,
      ),
      AlertItem(
        id: 'al_3',
        childId: 'C01',
        timestamp: now.subtract(const Duration(days: 1, hours: 6)),
        severity: 'Emergency',
        reason: 'Left Home safe zone moving faster than walking pace.',
        state: AlertState.resolved,
        ackNote: 'Confirmed riding with father.',
      ),
      AlertItem(
        id: 'al_4',
        childId: 'C01',
        timestamp: now.subtract(const Duration(days: 3, hours: 1)),
        severity: 'Warning',
        reason: 'Band was not worn for 6 minutes while indoors.',
        state: AlertState.resolved,
      ),
    ];

    // Seed 10 minutes of 10-second HR samples for chart preview
    _hrHistory = List.generate(60, (i) {
      final t = now.subtract(Duration(seconds: (60 - i) * 10));
      final wave = sin(i / 6.0) * 5.0;
      return HrSample(
        timestamp: t,
        hr: double.parse((95.0 + wave + (_rng.nextDouble() - 0.5) * 3.0).toStringAsFixed(1)),
        min: 85.0,
        max: 105.0,
      );
    });

    // Seed recent location breadcrumbs near Home
    _history = List.generate(24, (i) {
      final t = now.subtract(Duration(seconds: (24 - i) * 20));
      return LocationSample(
        timestamp: t,
        latitude: 13.0001 + sin(i / 4.0) * 0.00035,
        longitude: 80.0001 + cos(i / 5.0) * 0.00030,
        gpsValid: true,
      );
    });
  }

  @override
  MockScenario get currentScenario => _scenario;

  @override
  void setScenario(MockScenario scenario) {
    _scenario = scenario;
    _tick = 0;
    if (scenario != MockScenario.deviceOffline) {
      _emitNow('C01');
    }
  }

  @override
  Stream<LiveReading> watchLive(String childId) {
    _startTimer(childId);
    // Emit an immediate packet so UI renders within milliseconds
    scheduleMicrotask(() {
      if (_scenario != MockScenario.deviceOffline && !_controller.isClosed) {
        _emitNow(childId);
      }
    });
    return _controller.stream;
  }

  void _startTimer(String childId) {
    _timer?.cancel();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (_scenario == MockScenario.deviceOffline) {
        // Intentionally stop emitting packets so the 15s Offline watchdog fires!
        return;
      }
      _emitNow(childId);
    });
  }

  void _emitNow(String childId) {
    _tick += 1;
    _battery = max(12.0, _battery - 0.02);
    final now = DateTime.now();

    final jitter = (_rng.nextDouble() - 0.5) * 2.4;
    late LiveReading reading;

    switch (_scenario) {
      case MockScenario.safePlay:
        final lat = 13.0001 + sin(_tick / 10.0) * 0.00028;
        final lon = 80.0001 + cos(_tick / 12.0) * 0.00025;
        reading = LiveReading(
          childId: childId,
          timestamp: now,
          status: 'Safe',
          reason: 'All readings and location are normal while playing inside Home zone.',
          heartRate: double.parse((96.0 + sin(_tick / 5.0) * 3.5 + jitter).toStringAsFixed(0)),
          hrUsualMin: 85,
          hrUsualMax: 105,
          spo2: 98,
          skinTemp: double.parse((33.4 + sin(_tick / 15.0) * 0.1).toStringAsFixed(1)),
          activity: 'play',
          latitude: lat,
          longitude: lon,
          gpsValid: true,
          sensorContact: true,
          battery: double.parse(_battery.toStringAsFixed(0)),
        );
      case MockScenario.warningNearBoundary:
        final lat = 13.00105 + sin(_tick / 8.0) * 0.00008;
        final lon = 80.00085 + cos(_tick / 9.0) * 0.00008;
        reading = LiveReading(
          childId: childId,
          timestamp: now,
          status: 'Warning',
          reason: 'Aarav is close to the edge of the Home safe zone. Please keep an eye out.',
          heartRate: double.parse((108.0 + jitter).toStringAsFixed(0)),
          hrUsualMin: 85,
          hrUsualMax: 105,
          spo2: 97,
          skinTemp: 33.7,
          activity: 'walk',
          latitude: lat,
          longitude: lon,
          gpsValid: true,
          sensorContact: true,
          battery: double.parse(_battery.toStringAsFixed(0)),
        );
      case MockScenario.emergencyOutsideFast:
        final drift = min(0.0085, 0.0052 + _tick * 0.00018);
        reading = LiveReading(
          childId: childId,
          timestamp: now,
          status: 'Emergency',
          reason: 'Outside the safe zone and moving faster than walking pace.',
          alertId: 'em_geo_live',
          heartRate: double.parse((126.0 + jitter * 1.5).toStringAsFixed(0)),
          hrUsualMin: 85,
          hrUsualMax: 105,
          spo2: 96,
          skinTemp: 34.0,
          activity: 'walk',
          latitude: 13.0001 + drift,
          longitude: 80.0001 + drift * 0.85,
          gpsValid: true,
          sensorContact: true,
          battery: double.parse(_battery.toStringAsFixed(0)),
        );
      case MockScenario.fallNoMovement:
        reading = LiveReading(
          childId: childId,
          timestamp: now,
          status: 'Emergency',
          reason: 'Strong impact detected followed by little movement; check right away.',
          alertId: 'em_fall_live',
          heartRate: double.parse((119.0 + jitter).toStringAsFixed(0)),
          hrUsualMin: 85,
          hrUsualMax: 105,
          spo2: 95,
          skinTemp: 33.8,
          activity: 'rest',
          latitude: 12.9979,
          longitude: 80.0023,
          gpsValid: false, // demonstrates "Last known location" badge too
          sensorContact: true,
          battery: double.parse(_battery.toStringAsFixed(0)),
        );
      case MockScenario.bandRemoved:
        reading = LiveReading(
          childId: childId,
          timestamp: now,
          status: 'Warning',
          reason: 'Band not worn',
          heartRate: null,
          hrUsualMin: 85,
          hrUsualMax: 105,
          spo2: null,
          skinTemp: null,
          activity: 'rest',
          latitude: 13.0001,
          longitude: 80.0001,
          gpsValid: true,
          sensorContact: false,
          battery: double.parse(_battery.toStringAsFixed(0)),
        );
      case MockScenario.deviceOffline:
        return;
    }

    if (reading.sensorContact && reading.heartRate != null) {
      _hrHistory.add(
        HrSample(
          timestamp: now,
          hr: reading.heartRate!,
          min: reading.hrUsualMin,
          max: reading.hrUsualMax,
        ),
      );
      if (_hrHistory.length > 60) {
        _hrHistory.removeAt(0);
      }
    }

    if (reading.gpsValid && reading.latitude != null && reading.longitude != null) {
      _history.add(
        LocationSample(
          timestamp: now,
          latitude: reading.latitude!,
          longitude: reading.longitude!,
          gpsValid: true,
        ),
      );
      if (_history.length > 80) {
        _history.removeAt(0);
      }
    }

    if (!_controller.isClosed) {
      _controller.add(reading);
    }
  }

  @override
  Future<ChildProfile> fetchProfile(String childId) async {
    return ChildProfile(
      id: childId,
      name: 'Aarav Nair',
      age: 7,
      ageGroupLabel: 'School-age (6–9 yrs)',
      bandId: 'SN-BAND-0412',
      baselineProgress: 0.72,
      baselineSamples: 144,
      baselineTarget: 200,
      hrUsualMin: 85,
      hrUsualMax: 105,
      dailyTrends: const [
        TrendDay(label: 'Mon', avgHr: 92, alertsCount: 0, activeMinutes: 68),
        TrendDay(label: 'Tue', avgHr: 95, alertsCount: 1, activeMinutes: 74),
        TrendDay(label: 'Wed', avgHr: 90, alertsCount: 0, activeMinutes: 61),
        TrendDay(label: 'Thu', avgHr: 94, alertsCount: 0, activeMinutes: 82),
        TrendDay(label: 'Fri', avgHr: 97, alertsCount: 1, activeMinutes: 90),
        TrendDay(label: 'Sat', avgHr: 99, alertsCount: 0, activeMinutes: 104),
        TrendDay(label: 'Sun', avgHr: 93, alertsCount: 0, activeMinutes: 79),
      ],
      weeklyTrends: const [
        TrendDay(label: 'Wk 1', avgHr: 94, alertsCount: 3, activeMinutes: 510),
        TrendDay(label: 'Wk 2', avgHr: 93, alertsCount: 2, activeMinutes: 545),
        TrendDay(label: 'Wk 3', avgHr: 95, alertsCount: 1, activeMinutes: 560),
        TrendDay(label: 'Wk 4', avgHr: 94, alertsCount: 2, activeMinutes: 558),
      ],
    );
  }

  @override
  Future<List<HrSample>> fetchRecentHr(String childId) async =>
      List.unmodifiable(_hrHistory);

  @override
  Future<List<SafeZone>> fetchZones(String childId) async =>
      List.unmodifiable(_zones);

  @override
  Future<SafeZone> addZone(SafeZone zone) async {
    final created = SafeZone(
      id: 'zone_${DateTime.now().millisecondsSinceEpoch}',
      childId: zone.childId,
      name: zone.name,
      zoneType: zone.zoneType,
      latitude: zone.latitude,
      longitude: zone.longitude,
      radiusMeters: zone.radiusMeters,
      active: zone.active,
    );
    _zones = [..._zones, created];
    return created;
  }

  @override
  Future<SafeZone> updateZone(SafeZone zone) async {
    _zones = _zones.map((z) => z.id == zone.id ? zone : z).toList();
    return zone;
  }

  @override
  Future<void> deleteZone(String zoneId) async {
    _zones = _zones.where((z) => z.id != zoneId).toList();
  }

  @override
  Future<List<LocationSample>> fetchLocationHistory(String childId) async =>
      List.unmodifiable(_history);

  @override
  Future<List<AlertItem>> fetchAlerts(String childId) async {
    final list = List<AlertItem>.from(_alerts);
    list.sort((a, b) => b.timestamp.compareTo(a.timestamp));
    return list;
  }

  @override
  Future<AlertItem> acknowledgeAlert(String alertId, {String note = "I'm checking"}) async {
    final idx = _alerts.indexWhere((a) => a.id == alertId);
    if (idx != -1) {
      final updated = _alerts[idx].copyWith(state: AlertState.acknowledged, ackNote: note);
      _alerts[idx] = updated;
      return updated;
    }
    final created = AlertItem(
      id: alertId,
      childId: 'C01',
      timestamp: DateTime.now(),
      severity: 'Emergency',
      reason: 'Parent acknowledged active alert.',
      state: AlertState.acknowledged,
      ackNote: note,
    );
    _alerts = [created, ..._alerts];
    return created;
  }

  @override
  Future<AlertItem> markAlertFeedback(
    String alertId, {
    required bool isFalseAlarm,
    String? childId,
  }) async {
    final state = isFalseAlarm ? AlertState.falseAlarm : AlertState.resolved;
    final idx = _alerts.indexWhere((a) => a.id == alertId);
    if (idx != -1) {
      final updated = _alerts[idx].copyWith(state: state);
      _alerts[idx] = updated;
      return updated;
    }
    final created = AlertItem(
      id: alertId,
      childId: 'C01',
      timestamp: DateTime.now(),
      severity: 'Emergency',
      reason: isFalseAlarm ? 'Marked as false alarm.' : 'Confirmed and resolved.',
      state: state,
    );
    _alerts = [created, ..._alerts];
    return created;
  }

  @override
  Future<List<EmergencyContact>> fetchContacts(String childId) async =>
      List.unmodifiable(_contacts);

  @override
  Future<EmergencyContact> addContact(EmergencyContact contact) async {
    final created = EmergencyContact(
      id: 'ct_${DateTime.now().millisecondsSinceEpoch}',
      childId: contact.childId,
      name: contact.name,
      relationship: contact.relationship,
      phone: contact.phone,
      priority: contact.priority,
    );
    _contacts = [..._contacts, created];
    return created;
  }

  @override
  Future<EmergencyContact> updateContact(EmergencyContact contact) async {
    _contacts = _contacts.map((c) => c.id == contact.id ? contact : c).toList();
    return contact;
  }

  @override
  Future<void> deleteContact(String contactId) async {
    _contacts = _contacts.where((c) => c.id != contactId).toList();
  }

  @override
  Future<void> deleteChildData(String childId) async {
    _alerts = [];
    _history = [];
    _hrHistory = [];
  }

  @override
  void dispose() {
    _timer?.cancel();
    _controller.close();
  }
}
