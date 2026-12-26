import 'dart:async';

import 'package:firebase_auth/firebase_auth.dart' as fb;
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:google_sign_in/google_sign_in.dart';

import '../../core/config/app_config.dart';
import '../../core/network/api_exception.dart';
import '../models/auth_models.dart';
import '../repositories/api_repository.dart';

/// Abstraction over Firebase Auth + Google Sign-In so widget/unit tests can
/// substitute a fake gateway cleanly.
abstract class FirebaseAuthGateway {
  fb.User? get currentUser;
  Stream<String?> get idTokenChanges;
  Future<String?> getIdToken({bool forceRefresh = false});
  Future<String> signInWithGoogle();
  Future<void> signOut();
}

class RealFirebaseAuthGateway implements FirebaseAuthGateway {
  RealFirebaseAuthGateway({fb.FirebaseAuth? auth})
      : _auth = auth ?? fb.FirebaseAuth.instance;

  final fb.FirebaseAuth _auth;
  bool _googleInitialized = false;

  @override
  fb.User? get currentUser => _auth.currentUser;

  @override
  Stream<String?> get idTokenChanges =>
      _auth.idTokenChanges().asyncMap((user) => user?.getIdToken());

  @override
  Future<String?> getIdToken({bool forceRefresh = false}) async {
    final user = _auth.currentUser;
    if (user == null) return null;
    return user.getIdToken(forceRefresh);
  }

  @override
  Future<String> signInWithGoogle() async {
    fb.UserCredential credential;
    if (kIsWeb) {
      final provider = fb.GoogleAuthProvider()
        ..setCustomParameters({'prompt': 'select_account'});
      credential = await _auth.signInWithPopup(provider);
    } else {
      final google = GoogleSignIn.instance;
      if (!_googleInitialized) {
        await google.initialize();
        _googleInitialized = true;
      }
      final account = await google.authenticate();
      final idToken = account.authentication.idToken;
      if (idToken == null || idToken.isEmpty) {
        throw const ApiException('Google did not return an ID token.');
      }
      final fbCred = fb.GoogleAuthProvider.credential(idToken: idToken);
      credential = await _auth.signInWithCredential(fbCred);
    }

    final token = await credential.user?.getIdToken(true);
    if (token == null || token.isEmpty) {
      throw const ApiException('Could not obtain a Firebase ID token.');
    }
    return token;
  }

  @override
  Future<void> signOut() async {
    if (!kIsWeb) {
      try {
        await GoogleSignIn.instance.signOut();
      } catch (_) {
        // Ignore if Google session was not initialized.
      }
    }
    await _auth.signOut();
  }
}

final firebaseAuthGatewayProvider = Provider<FirebaseAuthGateway?>((ref) {
  try {
    return RealFirebaseAuthGateway();
  } catch (_) {
    // Firebase may not be initialized in unit tests or unsupported desktop mock runs.
    return null;
  }
});

class AuthController extends StateNotifier<AuthState> {
  AuthController(this._gateway, {ApiRepository? authClient})
      : _authClient = authClient ?? ApiRepository(),
        super(
          AppConfig.useMockData
              ? const AuthState(initialized: true)
              : const AuthState(initialized: false),
        ) {
    if (_gateway != null) {
      _tokenSub = _gateway.idTokenChanges.listen((token) {
        if (!mounted) return;
        if (token != null && token.isNotEmpty) {
          _authClient.setAuthToken(token);
          if (state.user != null) {
            state = state.copyWith(token: token);
          }
        }
      });
    }
    if (!AppConfig.useMockData) {
      _restoreSession();
    }
  }

  final FirebaseAuthGateway? _gateway;
  final ApiRepository _authClient;
  StreamSubscription<String?>? _tokenSub;

  Future<String?> getFreshToken({bool forceRefresh = false}) async {
    final gw = _gateway;
    if (gw == null) return state.token;
    final token = await gw.getIdToken(forceRefresh: forceRefresh);
    if (token != null && token.isNotEmpty) {
      _authClient.setAuthToken(token);
      if (mounted && state.user != null && state.token != token) {
        state = state.copyWith(token: token);
      }
    }
    return token;
  }

  Future<void> _restoreSession() async {
    final gw = _gateway;
    if (gw == null) {
      state = const AuthState(
        initialized: true,
        errorMessage: 'Firebase is not configured on this platform.',
      );
      return;
    }
    try {
      final token = await gw.getIdToken();
      if (token == null || token.isEmpty) {
        state = const AuthState(initialized: true);
        return;
      }
      _authClient.setAuthToken(token);
      final user = await _authClient.fetchMe();
      state = AuthState(
        initialized: true,
        token: token,
        user: user,
      );
    } on ApiException catch (e) {
      if (e.isUnauthorized) {
        await gw.signOut();
      }
      state = AuthState(
        initialized: true,
        errorMessage: e.message,
      );
    } catch (_) {
      state = const AuthState(
        initialized: true,
        errorMessage:
            'Could not verify session with SafeNest server. Check that the backend is running.',
      );
    }
  }

  Future<bool> signInWithGoogle() async {
    final gw = _gateway;
    if (gw == null) {
      state = state.copyWith(
        initialized: true,
        loading: false,
        errorMessage: 'Firebase Google Sign-In is not initialized on this platform.',
      );
      return false;
    }
    state = state.copyWith(loading: true, clearError: true);
    try {
      final token = await gw.signInWithGoogle();
      _authClient.setAuthToken(token);
      final user = await _authClient.fetchMe();
      state = AuthState(
        initialized: true,
        loading: false,
        token: token,
        user: user,
      );
      return true;
    } on ApiException catch (e) {
      // Keep error visible and do not silently keep a half-authenticated session.
      await gw.signOut();
      state = state.copyWith(
        initialized: true,
        loading: false,
        clearSession: true,
        errorMessage: e.message,
      );
      return false;
    } on fb.FirebaseAuthException catch (e) {
      state = state.copyWith(
        initialized: true,
        loading: false,
        errorMessage: e.message ?? 'Google sign-in failed (${e.code}).',
      );
      return false;
    } on GoogleSignInException catch (e) {
      final cancelled = e.code == GoogleSignInExceptionCode.canceled;
      state = state.copyWith(
        initialized: true,
        loading: false,
        errorMessage: cancelled
            ? null
            : (e.description ?? 'Google sign-in failed (${e.code.name}).'),
        clearError: cancelled,
      );
      return false;
    } catch (e) {
      state = state.copyWith(
        initialized: true,
        loading: false,
        errorMessage: 'Unable to sign in with Google right now. ($e)',
      );
      return false;
    }
  }

  Future<void> refreshProfile() async {
    final token = await getFreshToken();
    if (token == null || token.isEmpty) return;
    _authClient.setAuthToken(token);
    final user = await _authClient.fetchMe();
    if (mounted) {
      state = state.copyWith(token: token, user: user);
    }
  }

  Future<void> handleUnauthorized() async {
    if (!state.isAuthenticated) return;
    await _gateway?.signOut();
    state = const AuthState(
      initialized: true,
      errorMessage: 'Your session expired. Please sign in again.',
    );
  }

  Future<void> logout() async {
    await _gateway?.signOut();
    _authClient.setAuthToken(null);
    state = const AuthState(initialized: true);
  }

  Future<({bool ok, String? error})> deleteAccount() async {
    state = state.copyWith(loading: true, clearError: true);
    try {
      final token = await getFreshToken(forceRefresh: true);
      if (token == null || token.isEmpty) {
        state = state.copyWith(
          loading: false,
          errorMessage: 'Please sign in again before deleting your account.',
        );
        return (ok: false, error: 'Please sign in again first.');
      }
      _authClient.setAuthToken(token);
      await _authClient.deleteAccount();
      await _gateway?.signOut();
      _authClient.setAuthToken(null);
      state = const AuthState(initialized: true);
      return (ok: true, error: null);
    } on ApiException catch (e) {
      state = state.copyWith(loading: false, errorMessage: e.message);
      return (ok: false, error: e.message);
    } catch (_) {
      const msg = 'Could not delete account right now. Please try again.';
      state = state.copyWith(loading: false, errorMessage: msg);
      return (ok: false, error: msg);
    }
  }

  @override
  void dispose() {
    _tokenSub?.cancel();
    _authClient.dispose();
    super.dispose();
  }
}

final authProvider = StateNotifierProvider<AuthController, AuthState>((ref) {
  return AuthController(ref.watch(firebaseAuthGatewayProvider));
});
