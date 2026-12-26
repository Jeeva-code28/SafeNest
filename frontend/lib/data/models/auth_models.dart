class AuthUser {
  const AuthUser({
    required this.id,
    this.firebaseUid,
    required this.email,
    required this.fullName,
    required this.role,
    this.phoneE164,
    this.phoneVerified = false,
    this.onboardingCompleted = false,
    required this.childIds,
  });

  final String id;
  final String? firebaseUid;
  final String email;
  final String fullName;
  final String role; // "parent" | "admin"
  final String? phoneE164;
  final bool phoneVerified;
  final bool onboardingCompleted;
  final List<String> childIds;

  bool get isAdmin => role == 'admin';

  factory AuthUser.fromJson(Map<String, dynamic> json) => AuthUser(
        id: json['id'].toString(),
        firebaseUid: json['firebase_uid'] as String?,
        email: json['email'] as String? ?? '',
        fullName: json['full_name'] as String? ?? '',
        role: json['role'] as String? ?? 'parent',
        phoneE164: json['phone_e164'] as String?,
        phoneVerified: json['phone_verified'] as bool? ?? false,
        onboardingCompleted: json['onboarding_completed'] as bool? ?? false,
        childIds: (json['child_ids'] as List<dynamic>? ?? const [])
            .map((e) => e.toString())
            .toList(),
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'firebase_uid': firebaseUid,
        'email': email,
        'full_name': fullName,
        'role': role,
        'phone_e164': phoneE164,
        'phone_verified': phoneVerified,
        'onboarding_completed': onboardingCompleted,
        'child_ids': childIds,
      };
}

class AuthState {
  const AuthState({
    this.initialized = false,
    this.loading = false,
    this.token,
    this.user,
    this.errorMessage,
  });

  final bool initialized;
  final bool loading;
  final String? token;
  final AuthUser? user;
  final String? errorMessage;

  bool get isAuthenticated =>
      token != null && token!.isNotEmpty && user != null;

  AuthState copyWith({
    bool? initialized,
    bool? loading,
    String? token,
    AuthUser? user,
    String? errorMessage,
    bool clearSession = false,
    bool clearError = false,
  }) =>
      AuthState(
        initialized: initialized ?? this.initialized,
        loading: loading ?? this.loading,
        token: clearSession ? null : (token ?? this.token),
        user: clearSession ? null : (user ?? this.user),
        errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      );
}
