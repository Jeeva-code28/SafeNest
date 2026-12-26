import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/network/api_exception.dart';
import '../models/auth_models.dart';
import '../models/dataset_replay_models.dart';
import '../repositories/api_repository.dart';
import 'auth_providers.dart';

/// In-memory state for the CSV upload & replay workflow.
///
/// Reuses the signed-in Firebase Auth session (Google Sign-In). No passwords
/// are ever stored or requested.
class DatasetReplayState {
  const DatasetReplayState({
    this.token,
    this.user,
    this.authLoading = false,
    this.pickedFilename,
    this.pickedBytes,
    this.uploading = false,
    this.uploadProgress = 0.0,
    this.uploadedDataset,
    this.selectedChildId,
    this.selectedSpeed = 1.0,
    this.replayStatus,
    this.replayBusy = false,
    this.activeStream,
    this.errorMessage,
    this.infoMessage,
  });

  final String? token;
  final AuthUser? user;
  final bool authLoading;

  final String? pickedFilename;
  final Uint8List? pickedBytes;

  final bool uploading;
  final double uploadProgress;
  final DatasetUploadResult? uploadedDataset;

  final String? selectedChildId;
  final double selectedSpeed;
  final ReplayStatus? replayStatus;
  final bool replayBusy;

  /// Non-null once the user starts a replay from the sheet. Kept non-null after
  /// Stop so Home remains on the stopped backend stream and transitions to
  /// "Offline" after 15 seconds rather than silently falling back to mock data.
  final ReplayStreamTarget? activeStream;

  final String? errorMessage;
  final String? infoMessage;

  bool get isSignedIn => token != null && token!.isNotEmpty && user != null;
  bool get isReplaying => replayStatus?.isRunning ?? false;
  bool get isPaused => replayStatus?.isPaused ?? false;
  bool get isReplayActive => replayStatus?.isActive ?? false;

  /// Filename displayed on Home as `"Test data: <file name>"`.
  String? get testDataBannerFilename =>
      activeStream != null &&
              (isReplaying || isPaused || (replayStatus?.isStopped ?? false))
          ? activeStream!.filename
          : null;

  DatasetReplayState copyWith({
    String? token,
    AuthUser? user,
    bool clearAuth = false,
    bool? authLoading,
    String? pickedFilename,
    Uint8List? pickedBytes,
    bool clearPickedFile = false,
    bool? uploading,
    double? uploadProgress,
    DatasetUploadResult? uploadedDataset,
    bool clearUploadedDataset = false,
    String? selectedChildId,
    double? selectedSpeed,
    ReplayStatus? replayStatus,
    bool? replayBusy,
    ReplayStreamTarget? activeStream,
    bool clearActiveStream = false,
    String? errorMessage,
    bool clearError = false,
    String? infoMessage,
    bool clearInfo = false,
  }) {
    return DatasetReplayState(
      token: clearAuth ? null : (token ?? this.token),
      user: clearAuth ? null : (user ?? this.user),
      authLoading: authLoading ?? this.authLoading,
      pickedFilename:
          clearPickedFile ? null : (pickedFilename ?? this.pickedFilename),
      pickedBytes: clearPickedFile ? null : (pickedBytes ?? this.pickedBytes),
      uploading: uploading ?? this.uploading,
      uploadProgress: uploadProgress ?? this.uploadProgress,
      uploadedDataset: clearUploadedDataset
          ? null
          : (uploadedDataset ?? this.uploadedDataset),
      selectedChildId: selectedChildId ?? this.selectedChildId,
      selectedSpeed: selectedSpeed ?? this.selectedSpeed,
      replayStatus: replayStatus ?? this.replayStatus,
      replayBusy: replayBusy ?? this.replayBusy,
      activeStream:
          clearActiveStream ? null : (activeStream ?? this.activeStream),
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      infoMessage: clearInfo ? null : (infoMessage ?? this.infoMessage),
    );
  }
}

class DatasetReplayController extends StateNotifier<DatasetReplayState> {
  DatasetReplayController({Ref? ref, ApiRepository? client})
      : _ref = ref,
        _client = client ?? ApiRepository(),
        super(const DatasetReplayState()) {
    if (_ref != null) {
      final auth = _ref.read(authProvider);
      if (auth.isAuthenticated) {
        state = state.copyWith(token: auth.token, user: auth.user);
      }
      _ref.listen<AuthState>(authProvider, (prev, next) {
        if (!mounted) return;
        if (next.isAuthenticated) {
          state = state.copyWith(token: next.token, user: next.user);
        } else if (prev?.isAuthenticated == true && !next.isAuthenticated) {
          _stopStatusPolling();
          state = state.copyWith(clearAuth: true);
        }
      });
    }
  }

  final Ref? _ref;
  final ApiRepository _client;
  Timer? _statusPollTimer;
  int _sessionCounter = 0;

  void clearMessages() {
    state = state.copyWith(clearError: true, clearInfo: true);
  }

  Future<String?> _resolveFreshToken() async {
    final ref = _ref;
    if (ref != null) {
      final fresh = await ref.read(authProvider.notifier).getFreshToken();
      if (fresh != null && fresh.isNotEmpty) {
        _client.setAuthToken(fresh);
        if (mounted && state.token != fresh) {
          state = state.copyWith(token: fresh);
        }
        return fresh;
      }
    }
    if (state.token != null && state.token!.isNotEmpty) {
      _client.setAuthToken(state.token);
      return state.token;
    }
    return null;
  }

  Future<bool> signInWithGoogle() async {
    final ref = _ref;
    if (ref == null) {
      state = state.copyWith(
        errorMessage: 'Authentication provider is unavailable.',
      );
      return false;
    }
    state = state.copyWith(
      authLoading: true,
      clearError: true,
      clearInfo: true,
    );
    final ok = await ref.read(authProvider.notifier).signInWithGoogle();
    final auth = ref.read(authProvider);
    if (ok && auth.isAuthenticated) {
      state = state.copyWith(
        token: auth.token,
        user: auth.user,
        authLoading: false,
        infoMessage: auth.user!.isAdmin
            ? 'Signed in as admin (${auth.user!.email}).'
            : 'Signed in as ${auth.user!.role} (${auth.user!.email}). Admin privileges are required to upload or replay.',
      );
      return true;
    }
    state = state.copyWith(
      authLoading: false,
      errorMessage: auth.errorMessage ?? 'Google sign-in cancelled or failed.',
    );
    return false;
  }

  Future<void> signOut() async {
    _stopStatusPolling();
    _client.setAuthToken(null);
    await _ref?.read(authProvider.notifier).logout();
    state = state.copyWith(
      clearAuth: true,
      clearError: true,
      clearInfo: true,
    );
  }

  void setPickedFile({required String filename, required Uint8List bytes}) {
    state = state.copyWith(
      pickedFilename: filename,
      pickedBytes: bytes,
      clearError: true,
      clearInfo: true,
    );
  }

  void setSelectedChild(String childId) {
    state = state.copyWith(selectedChildId: childId, clearError: true);
  }

  Future<void> uploadPickedFile() async {
    final bytes = state.pickedBytes;
    final filename = state.pickedFilename;
    if (bytes == null || filename == null) {
      state = state.copyWith(errorMessage: 'Please choose a CSV file first.');
      return;
    }
    final token = await _resolveFreshToken();
    if (token == null) {
      state = state.copyWith(
        errorMessage: 'Please sign in with Google first to upload a dataset.',
      );
      return;
    }

    state = state.copyWith(
      uploading: true,
      uploadProgress: 0.0,
      clearUploadedDataset: true,
      clearError: true,
      clearInfo: true,
    );

    try {
      final result = await _client.uploadDataset(
        bytes: bytes,
        filename: filename,
        onSendProgress: (sent, total) {
          if (!mounted || total <= 0) return;
          state = state.copyWith(uploadProgress: (sent / total).clamp(0.0, 1.0));
        },
      );
      final defaultChild = result.childIds.isNotEmpty
          ? result.childIds.first
          : state.selectedChildId;
      state = state.copyWith(
        uploading: false,
        uploadProgress: 1.0,
        uploadedDataset: result,
        selectedChildId: defaultChild,
        infoMessage: 'Uploaded ${result.filename} (${result.rowCount} rows).',
      );
    } on ApiException catch (e) {
      if (e.isUnauthorized) {
        state = state.copyWith(
          uploading: false,
          uploadProgress: 0.0,
          clearAuth: true,
          errorMessage: 'Session expired. Please sign in again.',
        );
        return;
      }
      state = state.copyWith(
        uploading: false,
        uploadProgress: 0.0,
        errorMessage: e.message,
      );
    } catch (_) {
      state = state.copyWith(
        uploading: false,
        uploadProgress: 0.0,
        errorMessage:
            'Upload failed. Check that the SafeNest backend is running.',
      );
    }
  }

  Future<void> startOrResumeReplay() async {
    final ds = state.uploadedDataset;
    final token = await _resolveFreshToken();
    if (token == null) {
      state = state.copyWith(errorMessage: 'Please sign in as admin first.');
      return;
    }
    if (ds == null) {
      state = state.copyWith(errorMessage: 'Upload a CSV dataset first.');
      return;
    }
    final childId = state.selectedChildId ??
        (ds.childIds.isNotEmpty ? ds.childIds.first : null);
    if (childId == null || childId.isEmpty) {
      state = state.copyWith(errorMessage: 'Select a child ID to replay.');
      return;
    }

    state = state.copyWith(replayBusy: true, clearError: true, clearInfo: true);

    try {
      final isResumingSame = state.isPaused &&
          state.replayStatus?.datasetId == ds.id &&
          state.replayStatus?.childId == childId;

      final status = await _client.startReplay(
        datasetId: isResumingSame ? null : ds.id,
        childId: isResumingSame ? null : childId,
        speed: state.selectedSpeed,
      );

      if (!isResumingSame) {
        _sessionCounter += 1;
      }

      final stream = isResumingSame && state.activeStream != null
          ? state.activeStream!
          : ReplayStreamTarget(
              childId: childId,
              filename: ds.filename,
              token: token,
              sessionKey: _sessionCounter,
            );

      state = state.copyWith(
        replayBusy: false,
        replayStatus: status,
        activeStream: stream,
        infoMessage: isResumingSame
            ? 'Replay resumed for $childId.'
            : 'Replaying ${ds.filename} for $childId at ${_formatSpeed(status.speed)}.',
      );
      _startStatusPolling();
    } on ApiException catch (e) {
      state = state.copyWith(replayBusy: false, errorMessage: e.message);
    } catch (_) {
      state = state.copyWith(
        replayBusy: false,
        errorMessage:
            'Unable to start replay. Check that the backend is reachable.',
      );
    }
  }

  Future<void> pauseReplay() async {
    final token = await _resolveFreshToken();
    if (token == null) return;
    state = state.copyWith(replayBusy: true, clearError: true, clearInfo: true);
    try {
      final status = await _client.pauseReplay();
      state = state.copyWith(
        replayBusy: false,
        replayStatus: status,
        infoMessage: 'Replay paused.',
      );
      _stopStatusPolling();
    } on ApiException catch (e) {
      state = state.copyWith(replayBusy: false, errorMessage: e.message);
    } catch (_) {
      state = state.copyWith(
        replayBusy: false,
        errorMessage: 'Unable to pause replay. Check backend connection.',
      );
    }
  }

  Future<void> stopReplay() async {
    final token = await _resolveFreshToken();
    if (token == null) return;
    state = state.copyWith(replayBusy: true, clearError: true, clearInfo: true);
    try {
      final status = await _client.stopReplay();
      _stopStatusPolling();
      state = state.copyWith(
        replayBusy: false,
        replayStatus: status,
        infoMessage:
            'Replay stopped. Home will show Offline after 15 seconds without updates.',
      );
    } on ApiException catch (e) {
      state = state.copyWith(replayBusy: false, errorMessage: e.message);
    } catch (_) {
      state = state.copyWith(
        replayBusy: false,
        errorMessage: 'Unable to stop replay. Check backend connection.',
      );
    }
  }

  Future<void> setSpeed(double speed) async {
    state = state.copyWith(selectedSpeed: speed, clearError: true);
    if (!(state.replayStatus?.isActive ?? false)) {
      return;
    }
    final token = await _resolveFreshToken();
    if (token == null) return;
    try {
      final status = await _client.setReplaySpeed(speed);
      state = state.copyWith(
        replayStatus: status,
        selectedSpeed: status.speed,
      );
    } on ApiException catch (e) {
      state = state.copyWith(errorMessage: e.message);
    } catch (_) {
      state = state.copyWith(
        errorMessage: 'Unable to update replay speed. Check backend connection.',
      );
    }
  }

  Future<void> refreshStatus() async {
    final token = await _resolveFreshToken();
    if (token == null) return;
    try {
      final status = await _client.getReplayStatus();
      if (!mounted) return;
      state = state.copyWith(replayStatus: status);
      if (!status.isRunning) {
        _stopStatusPolling();
      }
    } catch (_) {
      _stopStatusPolling();
    }
  }

  void _startStatusPolling() {
    _stopStatusPolling();
    _statusPollTimer = Timer.periodic(const Duration(seconds: 2), (_) {
      refreshStatus();
    });
  }

  void _stopStatusPolling() {
    _statusPollTimer?.cancel();
    _statusPollTimer = null;
  }

  String _formatSpeed(double speed) =>
      speed == speed.roundToDouble() ? '${speed.toInt()}x' : '${speed}x';

  @override
  void dispose() {
    _stopStatusPolling();
    _client.dispose();
    super.dispose();
  }
}

final datasetReplayProvider =
    StateNotifierProvider<DatasetReplayController, DatasetReplayState>((ref) {
  return DatasetReplayController(ref: ref);
});

/// Narrow selector used by `liveTelemetryProvider` so progress polling updates
/// never tear down or reconnect the live WebSocket stream.
final activeReplayStreamProvider = Provider<ReplayStreamTarget?>((ref) {
  return ref.watch(datasetReplayProvider.select((s) => s.activeStream));
});
