/// Result returned by `POST /datasets/upload`.
class DatasetUploadResult {
  const DatasetUploadResult({
    required this.id,
    required this.filename,
    required this.sizeBytes,
    required this.rowCount,
    required this.childIds,
    required this.status,
    required this.validationSummary,
    required this.createdAt,
  });

  final String id;
  final String filename;
  final int sizeBytes;
  final int rowCount;
  final List<String> childIds;
  final String status;
  final Map<String, dynamic> validationSummary;
  final DateTime createdAt;

  int _summaryInt(String key) => (validationSummary[key] as num?)?.toInt() ?? 0;

  int get validRows => _summaryInt('valid_rows');
  int get bandNotWornRows => _summaryInt('band_not_worn_rows');
  int get missingTimestampRows => _summaryInt('missing_timestamp_rows');
  int get missingVitalRows => _summaryInt('missing_vital_rows');
  int get missingMotionRows => _summaryInt('missing_motion_rows');
  int get impossibleValueRows => _summaryInt('impossible_value_rows');
  int get gpsInvalidRows => _summaryInt('gps_invalid_rows');

  Map<String, int> get impossibleCountsByColumn {
    final raw = validationSummary['impossible_counts_by_column'];
    if (raw is! Map) return const {};
    return {
      for (final entry in raw.entries)
        entry.key.toString(): (entry.value as num?)?.toInt() ?? 0,
    };
  }

  bool get hasQualityWarnings =>
      bandNotWornRows > 0 ||
      missingTimestampRows > 0 ||
      missingVitalRows > 0 ||
      missingMotionRows > 0 ||
      impossibleValueRows > 0 ||
      gpsInvalidRows > 0;

  factory DatasetUploadResult.fromJson(Map<String, dynamic> json) {
    final summary = json['validation_summary'] is Map<String, dynamic>
        ? Map<String, dynamic>.from(
            json['validation_summary'] as Map<String, dynamic>,
          )
        : <String, dynamic>{};
    return DatasetUploadResult(
      id: json['id']?.toString() ?? '',
      filename: json['filename']?.toString() ?? 'upload.csv',
      sizeBytes: (json['size_bytes'] as num?)?.toInt() ?? 0,
      rowCount: (json['row_count'] as num?)?.toInt() ?? 0,
      childIds: (json['child_ids'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(),
      status: json['status']?.toString() ?? 'validated',
      validationSummary: summary,
      createdAt:
          DateTime.tryParse(json['created_at']?.toString() ?? '')?.toLocal() ??
              DateTime.now(),
    );
  }
}

/// Replay state returned by `GET /replay/status` and `POST /replay/*`.
class ReplayStatus {
  const ReplayStatus({
    this.sessionId,
    this.datasetId,
    this.childId,
    required this.state,
    this.isTest = true,
    this.testPhoneNumber,
    required this.speed,
    required this.currentIndex,
    required this.totalRows,
    this.currentTimestamp,
    required this.batteryLevel,
  });

  final String? sessionId;
  final String? datasetId;
  final String? childId;
  final String state; // idle | running | paused | stopped | completed
  final bool isTest;
  final String? testPhoneNumber;
  final double speed;
  final int currentIndex;
  final int totalRows;
  final DateTime? currentTimestamp;
  final double batteryLevel;

  bool get isRunning => state == 'running';
  bool get isPaused => state == 'paused';
  bool get isStopped => state == 'stopped';
  bool get isCompleted => state == 'completed';
  bool get isActive => isRunning || isPaused;

  double get progress =>
      totalRows > 0 ? (currentIndex / totalRows).clamp(0.0, 1.0) : 0.0;

  factory ReplayStatus.fromJson(Map<String, dynamic> json) {
    return ReplayStatus(
      sessionId: json['session_id']?.toString(),
      datasetId: json['dataset_id']?.toString(),
      childId: json['child_id']?.toString(),
      state: json['state']?.toString() ?? 'idle',
      isTest: json['is_test'] as bool? ?? true,
      testPhoneNumber: json['test_phone_number'] as String?,
      speed: (json['speed'] as num?)?.toDouble() ?? 1.0,
      currentIndex: (json['current_index'] as num?)?.toInt() ?? 0,
      totalRows: (json['total_rows'] as num?)?.toInt() ?? 0,
      currentTimestamp:
          DateTime.tryParse(json['current_timestamp']?.toString() ?? '')
              ?.toLocal(),
      batteryLevel: (json['battery_level'] as num?)?.toDouble() ?? 100.0,
    );
  }
}

/// Active live WebSocket override when replaying an uploaded CSV dataset.
class ReplayStreamTarget {
  const ReplayStreamTarget({
    required this.childId,
    required this.filename,
    required this.token,
    required this.sessionKey,
  });

  final String childId;
  final String filename;
  final String token;
  final int sessionKey;

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is ReplayStreamTarget &&
          other.childId == childId &&
          other.filename == filename &&
          other.token == token &&
          other.sessionKey == sessionKey;

  @override
  int get hashCode => Object.hash(childId, filename, token, sessionKey);
}
