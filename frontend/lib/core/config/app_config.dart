import 'package:flutter/foundation.dart';

/// Central runtime configuration for SafeNest.
///
/// Switch between offline mock replay and the real FastAPI backend using
/// `--dart-define=USE_MOCK_DATA=false` (or change the default below).
///
/// Examples:
/// - Mock mode (default):
///   `flutter run`
/// - Live mode on Web / Windows Desktop:
///   `flutter run -d chrome --dart-define=USE_MOCK_DATA=false`
/// - Live mode on Android emulator:
///   `flutter run --dart-define=USE_MOCK_DATA=false --dart-define=API_BASE_URL=http://10.0.2.2:8000`
/// - Live mode on physical phone (same Wi-Fi):
///   `flutter run --dart-define=USE_MOCK_DATA=false --dart-define=API_BASE_URL=http://<LAN-IP>:8000`
class AppConfig {
  const AppConfig._();

  /// Single switch: `true` uses [MockRepository], `false` uses [ApiRepository].
  static const bool useMockData = bool.fromEnvironment(
    'USE_MOCK_DATA',
    defaultValue: true,
  );

  static const String _apiBaseUrlOverride = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: '',
  );

  static const String _wsBaseUrlOverride = String.fromEnvironment(
    'WS_BASE_URL',
    defaultValue: '',
  );

  /// Resolved REST base URL (platform-aware default for Android emulator vs web/desktop).
  static String get apiBaseUrl {
    if (_apiBaseUrlOverride.isNotEmpty) {
      return _stripTrailingSlash(_apiBaseUrlOverride);
    }
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://localhost:8000';
  }

  /// Resolved WebSocket base URL derived from [apiBaseUrl] unless overridden.
  static String get wsBaseUrl {
    if (_wsBaseUrlOverride.isNotEmpty) {
      return _stripTrailingSlash(_wsBaseUrlOverride);
    }
    final base = apiBaseUrl;
    if (base.startsWith('https://')) {
      return 'wss://${base.substring('https://'.length)}';
    }
    if (base.startsWith('http://')) {
      return 'ws://${base.substring('http://'.length)}';
    }
    return base;
  }

  /// Default child ID for mock mode only; live mode uses `user.child_ids.first`.
  static const String defaultChildId = 'C01';

  /// Duration without live packets before the app must display "Offline".
  static const Duration offlineTimeout = Duration(seconds: 15);

  static String _stripTrailingSlash(String url) =>
      url.endsWith('/') ? url.substring(0, url.length - 1) : url;
}
