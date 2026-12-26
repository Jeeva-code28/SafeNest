/// Display states computed purely from the latest live payload & connection age.
enum DisplayStatus {
  safe,
  warning,
  emergency,
  bandNotWorn,
  offline,
}

enum MockScenario {
  safePlay('Safe play', 'Normal vitals and play inside safe zone'),
  warningNearBoundary(
    'Warning near boundary',
    'Child approaching the edge of the safe zone',
  ),
  emergencyOutsideFast(
    'Emergency outside zone moving fast',
    'Left safe zone and moving quickly',
  ),
  fallNoMovement(
    'Fall with no movement',
    'Hard impact followed by stillness',
  ),
  bandRemoved('Band removed', 'Band not worn; vitals hidden'),
  deviceOffline('Device offline', 'Stops sending packets (>15s triggers Offline)');

  const MockScenario(this.title, this.subtitle);
  final String title;
  final String subtitle;
}

class LiveReading {
  const LiveReading({
    required this.childId,
    required this.timestamp,
    required this.status,
    required this.reason,
    this.alertId,
    required this.heartRate,
    required this.hrUsualMin,
    required this.hrUsualMax,
    required this.spo2,
    required this.skinTemp,
    required this.activity,
    required this.latitude,
    required this.longitude,
    required this.gpsValid,
    required this.sensorContact,
    required this.battery,
    this.isTest = false,
    this.testPhoneNumber,
  });

  final String childId;
  final DateTime timestamp;
  /// Backend-reported status: `"Safe"`, `"Warning"`, or `"Emergency"`.
  final String status;
  final String reason;
  final String? alertId;
  final double? heartRate;
  final double hrUsualMin;
  final double hrUsualMax;
  final double? spo2;
  final double? skinTemp;
  final String activity;
  final double? latitude;
  final double? longitude;
  final bool gpsValid;
  final bool sensorContact;
  final double battery;
  final bool isTest;
  final String? testPhoneNumber;

  /// Normalizes activity labels between mock (`sleep|rest|walk|play`) and backend.
  String get activityLabel {
    switch (activity.toLowerCase()) {
      case 'sleep':
      case 'sleeping':
        return 'Sleeping';
      case 'rest':
      case 'resting':
        return 'Resting';
      case 'walk':
      case 'walking':
        return 'Walking';
      case 'play':
      case 'playing':
        return 'Playing';
      case 'running':
        return 'Running';
      case 'studying':
        return 'Studying';
      default:
        return activity;
    }
  }

  /// Resolves the UI display status strictly obeying SafeNest safety rules:
  /// 1. Offline if no packet arrived within 15 seconds (never Safe)
  /// 2. If backend reports Emergency (including geofence during band-off), show Emergency
  /// 3. If sensor_contact is false, show Band not worn (never Safe)
  /// 4. Otherwise map Safe / Warning.
  DisplayStatus resolveDisplayStatus({required bool isOffline}) {
    if (isOffline) return DisplayStatus.offline;
    if (status == 'Emergency') return DisplayStatus.emergency;
    if (!sensorContact) return DisplayStatus.bandNotWorn;
    if (status == 'Warning') return DisplayStatus.warning;
    return DisplayStatus.safe;
  }

  factory LiveReading.fromJson(Map<String, dynamic> json) {
    return LiveReading(
      childId: json['child_id'] as String? ?? 'C01',
      timestamp: DateTime.tryParse(json['timestamp']?.toString() ?? '')?.toLocal() ??
          DateTime.now(),
      status: json['status'] as String? ?? 'Warning',
      reason: json['reason'] as String? ?? 'Checking readings.',
      alertId: json['alert_id'] as String?,
      heartRate: (json['heart_rate'] as num?)?.toDouble(),
      hrUsualMin: (json['hr_usual_min'] as num?)?.toDouble() ?? 80.0,
      hrUsualMax: (json['hr_usual_max'] as num?)?.toDouble() ?? 110.0,
      spo2: (json['spo2'] as num?)?.toDouble(),
      skinTemp: (json['skin_temp'] as num?)?.toDouble(),
      activity: json['activity'] as String? ?? 'rest',
      latitude: (json['latitude'] as num?)?.toDouble(),
      longitude: (json['longitude'] as num?)?.toDouble(),
      gpsValid: json['gps_valid'] as bool? ?? false,
      sensorContact: json['sensor_contact'] as bool? ?? false,
      battery: (json['battery'] as num?)?.toDouble() ?? 0.0,
      isTest: json['is_test'] as bool? ?? false,
      testPhoneNumber: json['test_phone_number'] as String?,
    );
  }

  Map<String, dynamic> toJson() => {
        'child_id': childId,
        'timestamp': timestamp.toUtc().toIso8601String(),
        'status': status,
        'reason': reason,
        'alert_id': alertId,
        'heart_rate': heartRate,
        'hr_usual_min': hrUsualMin,
        'hr_usual_max': hrUsualMax,
        'spo2': spo2,
        'skin_temp': skinTemp,
        'activity': activity,
        'latitude': latitude,
        'longitude': longitude,
        'gps_valid': gpsValid,
        'sensor_contact': sensorContact,
        'battery': battery,
        'is_test': isTest,
        'test_phone_number': testPhoneNumber,
      };
}

class HrSample {
  const HrSample({required this.timestamp, required this.hr, required this.min, required this.max});

  final DateTime timestamp;
  final double hr;
  final double min;
  final double max;
}
