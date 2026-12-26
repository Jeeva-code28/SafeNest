import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:intl/intl.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../../core/config/app_config.dart';
import '../../core/network/api_exception.dart';
import '../models/alert_item.dart';
import '../models/auth_models.dart';
import '../models/child_profile.dart';
import '../models/dataset_replay_models.dart';
import '../models/live_reading.dart';
import '../models/safe_zone.dart';
import 'safenest_repository.dart';

/// Production repository wired directly to the SafeNest FastAPI backend
/// (REST via Dio + auto-reconnecting WebSocket via web_socket_channel).
class ApiRepository implements SafeNestRepository {
  ApiRepository({
    String? baseUrl,
    String? wsBaseUrl,
    String? authToken,
    this.tokenProvider,
    this.onUnauthorized,
  })  : _wsBaseUrl = wsBaseUrl ?? AppConfig.wsBaseUrl,
        _authToken = authToken,
        _dio = Dio(
          BaseOptions(
            baseUrl: baseUrl ?? AppConfig.apiBaseUrl,
            connectTimeout: const Duration(seconds: 10),
            receiveTimeout: const Duration(seconds: 15),
            headers: authToken != null
                ? {'Authorization': 'Bearer $authToken'}
                : null,
          ),
        ) {
    _dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) async {
          if (tokenProvider != null) {
            try {
              final fresh = await tokenProvider!();
              if (fresh != null && fresh.isNotEmpty) {
                _authToken = fresh;
                options.headers['Authorization'] = 'Bearer $fresh';
              }
            } catch (_) {
              // Proceed with existing header if token refresh throws transiently.
            }
          }
          handler.next(options);
        },
        onError: (err, handler) {
          final status = err.response?.statusCode;
          if (status == 401) {
            onUnauthorized?.call();
          }
          handler.next(err);
        },
      ),
    );
  }

  final Dio _dio;
  final String _wsBaseUrl;
  final Future<String?> Function()? tokenProvider;
  final void Function()? onUnauthorized;

  String? _authToken;
  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _wsSub;
  StreamController<LiveReading>? _liveController;
  Timer? _reconnectTimer;
  bool _disposed = false;
  bool _intentionalClose = false;
  int _reconnectAttempt = 0;

  void setAuthToken(String? token) {
    _authToken = token;
    if (token != null && token.isNotEmpty) {
      _dio.options.headers['Authorization'] = 'Bearer $token';
    } else {
      _dio.options.headers.remove('Authorization');
    }
  }

  /// Fetches the authenticated user's server-verified profile (`GET /auth/me`).
  ///
  /// Auto-provisions the user on first valid Firebase ID token and assigns the
  /// role strictly on the server (`admin` from allow-list, else `parent`).
  Future<AuthUser> fetchMe() async {
    try {
      final res = await _dio.get<Map<String, dynamic>>('/auth/me');
      return AuthUser.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Permanently deletes the signed-in user's account, owned child data, and
  /// Firebase Auth record via `DELETE /auth/me`.
  Future<void> deleteAccount() async {
    try {
      await _dio.delete<Map<String, dynamic>>('/auth/me');
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Fetches onboarding completion status (`GET /onboarding/status`).
  Future<Map<String, dynamic>> getOnboardingStatus() async {
    try {
      final res = await _dio.get<Map<String, dynamic>>('/onboarding/status');
      return res.data ?? const {};
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Sends OTP to the parent's E.164 phone number.
  Future<void> sendParentPhoneOtp(String phoneE164) async {
    try {
      await _dio.post<Map<String, dynamic>>(
        '/onboarding/phone/send-otp',
        data: {'phone': phoneE164.trim()},
      );
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Verifies the parent's OTP and returns the updated [AuthUser].
  Future<AuthUser> verifyParentPhoneOtp({
    required String phoneE164,
    required String code,
  }) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/onboarding/phone/verify-otp',
        data: {'phone': phoneE164.trim(), 'code': code.trim()},
      );
      return AuthUser.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Creates the child profile during onboarding (`POST /onboarding/child`).
  Future<Map<String, dynamic>> createOnboardingChild({
    required String name,
    required int age,
    String? childId,
  }) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/onboarding/child',
        data: {
          'name': name.trim(),
          'age': age,
          if (childId != null && childId.trim().isNotEmpty)
            'child_id': childId.trim(),
        },
      );
      return res.data ?? const {};
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Sends OTP to a guardian's E.164 phone number.
  Future<void> sendGuardianOtp({
    required String childId,
    required String phoneE164,
  }) async {
    try {
      await _dio.post<Map<String, dynamic>>(
        '/onboarding/guardians/send-otp',
        data: {'child_id': childId, 'phone': phoneE164.trim()},
      );
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Verifies a guardian's OTP and saves them as a verified emergency contact.
  Future<EmergencyContact> verifyAndAddGuardian({
    required String childId,
    required String name,
    required String relationship,
    required String phoneE164,
    required String code,
    int priority = 1,
  }) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/onboarding/guardians/verify-and-add',
        data: {
          'child_id': childId,
          'name': name.trim(),
          'relationship': relationship.trim(),
          'phone': phoneE164.trim(),
          'code': code.trim(),
          'priority': priority,
        },
      );
      return EmergencyContact.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Completes onboarding after server checks parent phone, child, and guardian.
  Future<AuthUser> completeOnboarding() async {
    try {
      final res = await _dio.post<Map<String, dynamic>>('/onboarding/complete');
      return AuthUser.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  ApiException _mapDioError(DioException e, {bool isLogin = false}) {
    final code = e.response?.statusCode;
    final data = e.response?.data;
    String? detail;
    if (data is Map<String, dynamic>) {
      final rawDetail = data['detail'];
      if (rawDetail is String) {
        detail = rawDetail;
      } else if (rawDetail is List && rawDetail.isNotEmpty) {
        detail = rawDetail.first is Map
            ? (rawDetail.first['msg']?.toString() ?? 'Invalid input.')
            : rawDetail.first.toString();
      }
    }

    if (code == 400) {
      return ApiException(
        detail ?? 'The request could not be processed. Please check the file.',
        statusCode: 400,
      );
    }
    if (code == 401) {
      return ApiException(
        isLogin
            ? (detail ?? 'Invalid email or password.')
            : 'Your session has expired. Please sign in again.',
        statusCode: 401,
        isUnauthorized: true,
      );
    }
    if (code == 403) {
      return ApiException(
        detail ?? 'You do not have permission to access this data.',
        statusCode: 403,
      );
    }
    if (code == 404) {
      return ApiException(
        detail ?? 'Requested record was not found.',
        statusCode: 404,
      );
    }
    if (code == 413) {
      return ApiException(
        detail ?? 'The uploaded file is too large.',
        statusCode: 413,
      );
    }
    if (code == 422) {
      return ApiException(
        detail ?? 'Please check the entered values and try again.',
        statusCode: 422,
      );
    }
    if (code != null && code >= 500) {
      return ApiException(
        'Server error ($code). Please try again shortly.',
        statusCode: code,
      );
    }
    if (e.type == DioExceptionType.connectionTimeout ||
        e.type == DioExceptionType.receiveTimeout ||
        e.type == DioExceptionType.sendTimeout) {
      return const ApiException(
        'Connection timed out. Check that the SafeNest server is running.',
      );
    }
    if (e.type == DioExceptionType.connectionError) {
      return ApiException(
        'Cannot reach SafeNest server at ${_dio.options.baseUrl}.',
      );
    }
    return ApiException(detail ?? 'Unexpected network error. Please try again.');
  }

  @override
  MockScenario get currentScenario => MockScenario.safePlay;

  @override
  void setScenario(MockScenario scenario) {
    // Scenarios are driven by the backend CSV replay service in API mode.
  }

  /// Opens an authenticated WebSocket stream with automatic exponential backoff
  /// reconnection (`1s -> 2s -> 4s -> 8s -> 15s` cap). Stops immediately on
  /// auth errors (`4401` / `4403`) or dispose.
  @override
  Stream<LiveReading> watchLive(String childId) {
    _closeWebSocket();
    _disposed = false;
    _intentionalClose = false;
    _reconnectAttempt = 0;

    final controller = StreamController<LiveReading>.broadcast(
      onCancel: () {
        if (!_disposed) {
          _intentionalClose = true;
          _closeWebSocket(keepController: true);
        }
      },
    );
    _liveController = controller;

    _connectWebSocket(childId);
    return controller.stream;
  }

  void _connectWebSocket(String childId) {
    if (_disposed || _intentionalClose) return;
    final token = _authToken;
    if (token == null || token.isEmpty) {
      _liveController?.addError(
        const ApiException(
          'Authentication required for live stream.',
          statusCode: 401,
          isUnauthorized: true,
        ),
      );
      onUnauthorized?.call();
      return;
    }

    final encodedToken = Uri.encodeQueryComponent(token);
    final uri = Uri.parse('$_wsBaseUrl/ws/live/$childId?token=$encodedToken');

    try {
      final channel = WebSocketChannel.connect(uri);
      _channel = channel;
      _wsSub = channel.stream.listen(
        (event) {
          _reconnectAttempt = 0;
          try {
            final decoded = jsonDecode(event.toString()) as Map<String, dynamic>;
            final reading = LiveReading.fromJson(decoded);
            if (!(_liveController?.isClosed ?? true)) {
              _liveController!.add(reading);
            }
          } catch (_) {
            // Skip malformed frame without killing the live stream.
          }
        },
        onError: (Object err) {
          _handleWsDisconnect(childId, closeCode: channel.closeCode);
        },
        onDone: () {
          _handleWsDisconnect(childId, closeCode: channel.closeCode);
        },
        cancelOnError: true,
      );
    } catch (_) {
      _handleWsDisconnect(childId, closeCode: null);
    }
  }

  void _handleWsDisconnect(String childId, {int? closeCode}) {
    _wsSub?.cancel();
    _wsSub = null;
    _channel = null;

    if (_disposed || _intentionalClose) return;

    // Backend close codes: 4401 = invalid/expired JWT, 4403 = forbidden child
    if (closeCode == 4401) {
      if (!(_liveController?.isClosed ?? true)) {
        _liveController!.addError(
          const ApiException(
            'Your session expired. Please sign in again.',
            statusCode: 401,
            isUnauthorized: true,
          ),
        );
      }
      onUnauthorized?.call();
      return;
    }
    if (closeCode == 4403) {
      if (!(_liveController?.isClosed ?? true)) {
        _liveController!.addError(
          const ApiException(
            'You do not have permission to view this child.',
            statusCode: 403,
          ),
        );
      }
      return;
    }
    if (closeCode == 4404) {
      if (!(_liveController?.isClosed ?? true)) {
        _liveController!.addError(
          const ApiException('Child profile not found.', statusCode: 404),
        );
      }
      return;
    }

    // Exponential backoff capped at 15 seconds (1, 2, 4, 8, 15, 15...)
    final delaySec = min(15, pow(2, _reconnectAttempt).toInt());
    _reconnectAttempt = min(_reconnectAttempt + 1, 4);
    _reconnectTimer?.cancel();
    _reconnectTimer = Timer(Duration(seconds: delaySec), () {
      _connectWebSocket(childId);
    });
  }

  void _closeWebSocket({bool keepController = false}) {
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    _wsSub?.cancel();
    _wsSub = null;
    _channel?.sink.close();
    _channel = null;
    if (!keepController) {
      _liveController?.close();
      _liveController = null;
    }
  }

  @override
  Future<ChildProfile> fetchProfile(String childId) async {
    try {
      final childRes = await _dio.get<Map<String, dynamic>>('/children/$childId');
      final baseRes =
          await _dio.get<List<dynamic>>('/children/$childId/baseline');
      final trendsRes = await _dio.get<List<dynamic>>(
        '/children/$childId/trends',
        queryParameters: {'limit': 500},
      );

      final data = childRes.data ?? const {};
      final baselines = baseRes.data ?? const [];
      final trendRows = trendsRes.data ?? const [];

      int totalSamples = 0;
      double uMin = 85;
      double uMax = 105;
      if (baselines.isNotEmpty) {
        // Prefer a personalized resting entry if present
        Map<String, dynamic> chosen = baselines.first as Map<String, dynamic>;
        for (final raw in baselines) {
          final b = raw as Map<String, dynamic>;
          totalSamples += (b['sample_count'] as num?)?.toInt() ?? 0;
          if (b['activity'] == 'resting' && b['is_default'] == false) {
            chosen = b;
          }
        }
        uMin = (chosen['hr_usual_min'] as num?)?.toDouble() ?? 85;
        uMax = (chosen['hr_usual_max'] as num?)?.toDouble() ?? 105;
      }

      final daily = _aggregateDailyTrends(trendRows);
      final weekly = _aggregateWeeklyTrends(trendRows);

      const target = 200;
      final ageGroup = (data['age_group']?.toString() ?? 'school_age')
          .replaceAll('_', '-');

      return ChildProfile(
        id: data['id']?.toString() ?? childId,
        name: data['name']?.toString() ?? childId,
        age: (data['age'] as num?)?.toInt() ?? 7,
        ageGroupLabel: ageGroup,
        bandId: 'SafeNest Band',
        baselineProgress: (totalSamples / target).clamp(0.0, 1.0),
        baselineSamples: totalSamples,
        baselineTarget: target,
        hrUsualMin: uMin,
        hrUsualMax: uMax,
        dailyTrends: daily,
        weeklyTrends: weekly,
      );
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  List<TrendDay> _aggregateDailyTrends(List<dynamic> rawRows) {
    final buckets = <String, List<double>>{};
    final alertsByKey = <String, Set<String>>{};
    final fmt = DateFormat('ha');

    for (final raw in rawRows) {
      final m = raw as Map<String, dynamic>;
      final hr = (m['hr_mean'] as num?)?.toDouble();
      final ts = DateTime.tryParse(m['timestamp']?.toString() ?? '')?.toLocal();
      if (ts == null) continue;
      final key = fmt.format(ts);
      if (hr != null && (m['sensor_contact'] as bool? ?? true)) {
        buckets.putIfAbsent(key, () => []).add(hr);
      }
      final aid = m['alert_id']?.toString();
      if (aid != null && aid.isNotEmpty) {
        alertsByKey.putIfAbsent(key, () => {}).add(aid);
      }
    }

    final keys = buckets.keys.toList();
    final recent = keys.length > 7 ? keys.sublist(keys.length - 7) : keys;
    return [
      for (final k in recent)
        TrendDay(
          label: k,
          avgHr: buckets[k]!.reduce((a, b) => a + b) / buckets[k]!.length,
          alertsCount: alertsByKey[k]?.length ?? 0,
          activeMinutes: 0,
        ),
    ];
  }

  List<TrendDay> _aggregateWeeklyTrends(List<dynamic> rawRows) {
    final buckets = <String, List<double>>{};
    final alertsByKey = <String, Set<String>>{};
    final fmt = DateFormat('EEE');

    for (final raw in rawRows) {
      final m = raw as Map<String, dynamic>;
      final hr = (m['hr_mean'] as num?)?.toDouble();
      final ts = DateTime.tryParse(m['timestamp']?.toString() ?? '')?.toLocal();
      if (ts == null) continue;
      final key = fmt.format(ts);
      if (hr != null && (m['sensor_contact'] as bool? ?? true)) {
        buckets.putIfAbsent(key, () => []).add(hr);
      }
      final aid = m['alert_id']?.toString();
      if (aid != null && aid.isNotEmpty) {
        alertsByKey.putIfAbsent(key, () => {}).add(aid);
      }
    }

    return [
      for (final e in buckets.entries)
        TrendDay(
          label: e.key,
          avgHr: e.value.reduce((a, b) => a + b) / e.value.length,
          alertsCount: alertsByKey[e.key]?.length ?? 0,
          activeMinutes: 0,
        ),
    ];
  }

  @override
  Future<List<HrSample>> fetchRecentHr(String childId) async {
    try {
      final res = await _dio.get<List<dynamic>>(
        '/children/$childId/trends',
        queryParameters: {'limit': 60},
      );
      final out = <HrSample>[];
      for (final raw in res.data ?? const []) {
        final m = raw as Map<String, dynamic>;
        final hr = (m['hr_mean'] as num?)?.toDouble();
        if (hr == null || !(m['sensor_contact'] as bool? ?? true)) continue;
        out.add(
          HrSample(
            timestamp:
                DateTime.tryParse(m['timestamp']?.toString() ?? '')?.toLocal() ??
                    DateTime.now(),
            hr: hr,
            min: (m['hr_usual_min'] as num?)?.toDouble() ?? 85,
            max: (m['hr_usual_max'] as num?)?.toDouble() ?? 105,
          ),
        );
      }
      return out;
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<List<SafeZone>> fetchZones(String childId) async {
    try {
      final res = await _dio.get<List<dynamic>>(
        '/zones',
        queryParameters: {'child_id': childId},
      );
      return (res.data ?? const [])
          .map((e) => SafeZone.fromJson(e as Map<String, dynamic>))
          .toList();
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<SafeZone> addZone(SafeZone zone) async {
    try {
      final res =
          await _dio.post<Map<String, dynamic>>('/zones', data: zone.toJson());
      return SafeZone.fromJson(res.data!);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<SafeZone> updateZone(SafeZone zone) async {
    try {
      // Exact ZoneUpdate payload (omits child_id)
      final payload = {
        'name': zone.name,
        'zone_type': zone.zoneType,
        'latitude': zone.latitude,
        'longitude': zone.longitude,
        'radius_meters': zone.radiusMeters,
        'active': zone.active,
      };
      final res = await _dio.patch<Map<String, dynamic>>(
        '/zones/${zone.id}',
        data: payload,
      );
      return SafeZone.fromJson(res.data!);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<void> deleteZone(String zoneId) async {
    try {
      await _dio.delete<void>('/zones/$zoneId');
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<List<LocationSample>> fetchLocationHistory(String childId) async {
    try {
      final res = await _dio.get<List<dynamic>>(
        '/children/$childId/locations',
        queryParameters: {'limit': 150},
      );
      final out = <LocationSample>[];
      for (final raw in res.data ?? const []) {
        final m = raw as Map<String, dynamic>;
        final lat = (m['latitude'] as num?)?.toDouble();
        final lon = (m['longitude'] as num?)?.toDouble();
        if (lat == null || lon == null) continue;
        out.add(
          LocationSample(
            timestamp:
                DateTime.tryParse(m['timestamp']?.toString() ?? '')?.toLocal() ??
                    DateTime.now(),
            latitude: lat,
            longitude: lon,
            gpsValid: m['gps_valid'] as bool? ?? false,
          ),
        );
      }
      return out;
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<List<AlertItem>> fetchAlerts(String childId) async {
    try {
      final res = await _dio.get<List<dynamic>>(
        '/alerts',
        queryParameters: {'child_id': childId},
      );
      return (res.data ?? const [])
          .map((e) => AlertItem.fromJson(e as Map<String, dynamic>))
          .toList();
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<AlertItem> acknowledgeAlert(
    String alertId, {
    String note = "I'm checking",
  }) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/alerts/$alertId/acknowledge',
        data: {'note': note},
      );
      return AlertItem.fromJson(res.data!);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<AlertItem> markAlertFeedback(
    String alertId, {
    required bool isFalseAlarm,
    String? childId,
  }) async {
    try {
      await _dio.post<Map<String, dynamic>>(
        '/alerts/$alertId/feedback',
        data: {'label': isFalseAlarm ? 'false_alarm' : 'real'},
      );
      final query = childId != null ? {'child_id': childId} : null;
      final res = await _dio.get<List<dynamic>>('/alerts', queryParameters: query);
      final found = (res.data ?? const [])
          .map((e) => AlertItem.fromJson(e as Map<String, dynamic>))
          .where((a) => a.id == alertId);
      if (found.isNotEmpty) return found.first;
      return AlertItem(
        id: alertId,
        childId: childId ?? '',
        timestamp: DateTime.now(),
        severity: 'Warning',
        reason: 'Feedback submitted.',
        state: isFalseAlarm ? AlertState.falseAlarm : AlertState.resolved,
      );
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<List<EmergencyContact>> fetchContacts(String childId) async {
    try {
      final res = await _dio.get<List<dynamic>>(
        '/contacts',
        queryParameters: {'child_id': childId},
      );
      return (res.data ?? const [])
          .map((e) => EmergencyContact.fromJson(e as Map<String, dynamic>))
          .toList();
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<EmergencyContact> addContact(EmergencyContact contact) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/contacts',
        data: contact.toJson(),
      );
      return EmergencyContact.fromJson(res.data!);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<EmergencyContact> updateContact(EmergencyContact contact) async {
    try {
      // Exact ContactUpdate payload (omits child_id)
      final payload = {
        'name': contact.name,
        'relationship': contact.relationship,
        'phone': contact.phone,
        'priority': contact.priority,
      };
      final res = await _dio.patch<Map<String, dynamic>>(
        '/contacts/${contact.id}',
        data: payload,
      );
      return EmergencyContact.fromJson(res.data!);
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<void> deleteContact(String contactId) async {
    try {
      await _dio.delete<void>('/contacts/$contactId');
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  Future<void> deleteChildData(String childId) async {
    try {
      await _dio.delete<void>('/children/$childId/data');
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Uploads a CSV dataset from raw bytes (web-safe) to `POST /datasets/upload`
  /// (admin-only).
  Future<DatasetUploadResult> uploadDataset({
    required Uint8List bytes,
    required String filename,
    void Function(int sent, int total)? onSendProgress,
  }) async {
    try {
      final formData = FormData.fromMap({
        'file': MultipartFile.fromBytes(
          bytes,
          filename: filename,
          contentType: DioMediaType('text', 'csv'),
        ),
      });
      final res = await _dio.post<Map<String, dynamic>>(
        '/datasets/upload',
        data: formData,
        onSendProgress: onSendProgress,
        options: Options(
          sendTimeout: const Duration(seconds: 60),
          receiveTimeout: const Duration(seconds: 60),
        ),
      );
      return DatasetUploadResult.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Fetches current replay status from `GET /replay/status` (admin-only).
  Future<ReplayStatus> getReplayStatus() async {
    try {
      final res = await _dio.get<Map<String, dynamic>>('/replay/status');
      return ReplayStatus.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Starts or resumes replay via `POST /replay/start` (admin-only).
  Future<ReplayStatus> startReplay({
    String? datasetId,
    String? childId,
    double? speed,
  }) async {
    try {
      final body = <String, dynamic>{
        'dataset_id': ?datasetId,
        'child_id': ?childId,
        'speed': ?speed,
      };
      final res = await _dio.post<Map<String, dynamic>>(
        '/replay/start',
        data: body,
      );
      return ReplayStatus.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Pauses active replay via `POST /replay/pause` (admin-only).
  Future<ReplayStatus> pauseReplay() async {
    try {
      final res = await _dio.post<Map<String, dynamic>>('/replay/pause');
      return ReplayStatus.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Stops active replay via `POST /replay/stop` (admin-only).
  Future<ReplayStatus> stopReplay() async {
    try {
      final res = await _dio.post<Map<String, dynamic>>('/replay/stop');
      return ReplayStatus.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  /// Updates replay speed via `POST /replay/speed` (admin-only).
  Future<ReplayStatus> setReplaySpeed(double speed) async {
    try {
      final res = await _dio.post<Map<String, dynamic>>(
        '/replay/speed',
        data: {'speed': speed},
      );
      return ReplayStatus.fromJson(res.data ?? const {});
    } on DioException catch (e) {
      throw _mapDioError(e);
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _intentionalClose = true;
    _closeWebSocket();
  }
}
