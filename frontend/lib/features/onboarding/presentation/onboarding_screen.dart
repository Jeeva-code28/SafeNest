import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../core/network/api_exception.dart';
import '../../../core/theme/app_colors.dart';
import '../../../data/models/child_profile.dart';
import '../../../data/providers/app_providers.dart';
import '../../../data/providers/auth_providers.dart';
import '../../../data/repositories/api_repository.dart';

final _e164Regex = RegExp(r'^\+[1-9]\d{6,14}$');

String? validateE164Input(String? raw) {
  final value = (raw ?? '').trim();
  if (value.isEmpty) {
    return 'Enter phone number in E.164 format (e.g. +919876543210).';
  }
  if (!_e164Regex.hasMatch(value)) {
    return 'Use E.164 format starting with + and country code (e.g. +919876543210).';
  }
  return null;
}

class OnboardingScreen extends ConsumerStatefulWidget {
  const OnboardingScreen({super.key, this.apiClientOverride});

  final ApiRepository? apiClientOverride;

  @override
  ConsumerState<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends ConsumerState<OnboardingScreen> {
  int _step = 0; // 0 = parent phone, 1 = child profile, 2 = guardians
  bool _busy = false;
  String? _error;
  String? _info;

  // Step 1: Parent phone + OTP
  final _parentPhoneCtrl = TextEditingController();
  final _parentOtpCtrl = TextEditingController();
  bool _parentOtpSent = false;
  bool _parentVerified = false;

  // Step 2: Child profile
  final _childNameCtrl = TextEditingController();
  final _childAgeCtrl = TextEditingController(text: '7');
  final _childIdCtrl = TextEditingController();
  String? _createdChildId;

  // Step 3: Guardians + OTP
  final _guardianNameCtrl = TextEditingController();
  final _guardianRelCtrl = TextEditingController(text: 'Guardian');
  final _guardianPhoneCtrl = TextEditingController();
  final _guardianOtpCtrl = TextEditingController();
  bool _guardianOtpSent = false;
  final List<EmergencyContact> _verifiedGuardians = [];

  @override
  void initState() {
    super.initState();
    final user = ref.read(authProvider).user;
    if (user != null) {
      if (user.phoneE164 != null) _parentPhoneCtrl.text = user.phoneE164!;
      if (user.phoneVerified) {
        _parentVerified = true;
        _step = user.childIds.isNotEmpty ? 2 : 1;
      }
      if (user.childIds.isNotEmpty) {
        _createdChildId = user.childIds.first;
      }
    }
  }

  @override
  void dispose() {
    _parentPhoneCtrl.dispose();
    _parentOtpCtrl.dispose();
    _childNameCtrl.dispose();
    _childAgeCtrl.dispose();
    _childIdCtrl.dispose();
    _guardianNameCtrl.dispose();
    _guardianRelCtrl.dispose();
    _guardianPhoneCtrl.dispose();
    _guardianOtpCtrl.dispose();
    super.dispose();
  }

  ApiRepository _client() {
    if (widget.apiClientOverride != null) return widget.apiClientOverride!;
    final repo = ref.read(repositoryProvider);
    if (repo is ApiRepository) return repo;
    final token = ref.read(authProvider).token;
    return ApiRepository(
      authToken: token,
      tokenProvider: () => ref.read(authProvider.notifier).getFreshToken(),
    );
  }

  Future<void> _sendParentOtp() async {
    final phoneErr = validateE164Input(_parentPhoneCtrl.text);
    if (phoneErr != null) {
      setState(() => _error = phoneErr);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      await _client().sendParentPhoneOtp(_parentPhoneCtrl.text.trim());
      setState(() {
        _busy = false;
        _parentOtpSent = true;
        _info = 'OTP sent to ${_parentPhoneCtrl.text.trim()}.';
      });
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Could not send OTP. Check backend connection.';
      });
    }
  }

  Future<void> _verifyParentOtp() async {
    if (_parentOtpCtrl.text.trim().length < 4) {
      setState(() => _error = 'Enter the verification code sent to your phone.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      await _client().verifyParentPhoneOtp(
        phoneE164: _parentPhoneCtrl.text.trim(),
        code: _parentOtpCtrl.text.trim(),
      );
      await ref.read(authProvider.notifier).refreshProfile();
      setState(() {
        _busy = false;
        _parentVerified = true;
        _step = 1;
        _info = 'Phone number verified.';
      });
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Verification failed. Please try again.';
      });
    }
  }

  Future<void> _saveChild() async {
    final name = _childNameCtrl.text.trim();
    final age = int.tryParse(_childAgeCtrl.text.trim());
    if (name.isEmpty) {
      setState(() => _error = "Enter your child's name.");
      return;
    }
    if (age == null || age < 1 || age > 17) {
      setState(() => _error = 'Age must be between 1 and 17.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      final res = await _client().createOnboardingChild(
        name: name,
        age: age,
        childId: _childIdCtrl.text.trim().isEmpty
            ? null
            : _childIdCtrl.text.trim(),
      );
      final cid = res['id']?.toString();
      await ref.read(authProvider.notifier).refreshProfile();
      setState(() {
        _busy = false;
        _createdChildId = cid;
        _step = 2;
        _info = 'Child profile saved ($name). Now verify at least one guardian.';
      });
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Could not save child profile.';
      });
    }
  }

  Future<void> _sendGuardianOtp() async {
    final cid = _createdChildId;
    if (cid == null || cid.isEmpty) {
      setState(() => _error = 'Save the child profile first.');
      return;
    }
    final phoneErr = validateE164Input(_guardianPhoneCtrl.text);
    if (phoneErr != null) {
      setState(() => _error = phoneErr);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      await _client().sendGuardianOtp(
        childId: cid,
        phoneE164: _guardianPhoneCtrl.text.trim(),
      );
      setState(() {
        _busy = false;
        _guardianOtpSent = true;
        _info = 'OTP sent to guardian ${_guardianPhoneCtrl.text.trim()}.';
      });
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Could not send guardian OTP.';
      });
    }
  }

  Future<void> _verifyAndAddGuardian() async {
    final cid = _createdChildId;
    if (cid == null || cid.isEmpty) return;
    if (_guardianNameCtrl.text.trim().isEmpty) {
      setState(() => _error = 'Enter the guardian name.');
      return;
    }
    if (_guardianOtpCtrl.text.trim().length < 4) {
      setState(() => _error = 'Enter the OTP sent to the guardian.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      final contact = await _client().verifyAndAddGuardian(
        childId: cid,
        name: _guardianNameCtrl.text.trim(),
        relationship: _guardianRelCtrl.text.trim().isEmpty
            ? 'Guardian'
            : _guardianRelCtrl.text.trim(),
        phoneE164: _guardianPhoneCtrl.text.trim(),
        code: _guardianOtpCtrl.text.trim(),
        priority: _verifiedGuardians.length + 1,
      );
      setState(() {
        _busy = false;
        _verifiedGuardians.add(contact);
        _guardianOtpSent = false;
        _guardianNameCtrl.clear();
        _guardianPhoneCtrl.clear();
        _guardianOtpCtrl.clear();
        _info = 'Verified guardian ${contact.name} added.';
      });
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Could not verify guardian OTP.';
      });
    }
  }

  Future<void> _complete() async {
    setState(() {
      _busy = true;
      _error = null;
      _info = null;
    });
    try {
      await _client().completeOnboarding();
      await ref.read(authProvider.notifier).refreshProfile();
      if (mounted) {
        context.go('/home');
      }
    } on ApiException catch (e) {
      setState(() {
        _busy = false;
        _error = e.message;
      });
    } catch (_) {
      setState(() {
        _busy = false;
        _error = 'Could not finish setup. Please try again.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Setup SafeNest'),
        actions: [
          TextButton.icon(
            onPressed: _busy ? null : () => ref.read(authProvider.notifier).logout(),
            icon: const Icon(Icons.logout_rounded, size: 18),
            label: const Text('Sign out'),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(20),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 480),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  _StepProgressBar(currentStep: _step),
                  const SizedBox(height: 18),
                  if (_error != null) ...[
                    Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: cs.errorContainer,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Row(
                        children: [
                          Icon(Icons.error_outline_rounded, color: cs.error, size: 20),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              _error!,
                              style: TextStyle(color: cs.onErrorContainer, fontSize: 13),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],
                  if (_info != null) ...[
                    Container(
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: cs.primaryContainer.withValues(alpha: 0.65),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Row(
                        children: [
                          Icon(Icons.check_circle_outline_rounded, color: cs.primary, size: 20),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              _info!,
                              style: TextStyle(color: cs.onPrimaryContainer, fontSize: 13),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),
                  ],
                  if (_step == 0) _buildParentPhoneStep(theme, cs),
                  if (_step == 1) _buildChildProfileStep(theme),
                  if (_step == 2) _buildGuardiansStep(theme, cs),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildParentPhoneStep(ThemeData theme, ColorScheme cs) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Verify your phone number', style: theme.textTheme.titleLarge),
            const SizedBox(height: 6),
            Text(
              'Enter your mobile number in E.164 format so emergency alerts can reach you.',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _parentPhoneCtrl,
              keyboardType: TextInputType.phone,
              enabled: !_busy && !_parentVerified,
              decoration: const InputDecoration(
                labelText: 'Parent phone (E.164)',
                hintText: '+919876543210',
                prefixIcon: Icon(Icons.phone_rounded),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            if (!_parentVerified)
              FilledButton.icon(
                onPressed: _busy ? null : _sendParentOtp,
                icon: const Icon(Icons.sms_outlined),
                label: Text(_parentOtpSent ? 'Resend OTP' : 'Send OTP'),
              ),
            if (_parentOtpSent && !_parentVerified) ...[
              const SizedBox(height: 16),
              TextField(
                controller: _parentOtpCtrl,
                keyboardType: TextInputType.number,
                enabled: !_busy,
                decoration: const InputDecoration(
                  labelText: 'Verification code',
                  hintText: '123456',
                  prefixIcon: Icon(Icons.pin_outlined),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              FilledButton(
                onPressed: _busy ? null : _verifyParentOtp,
                child: const Text('Verify & Continue'),
              ),
            ],
            if (_parentVerified) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  const Icon(Icons.verified_rounded, color: AppColors.safe),
                  const SizedBox(width: 8),
                  const Text('Verified'),
                  const Spacer(),
                  FilledButton(
                    onPressed: () => setState(() => _step = 1),
                    child: const Text('Next'),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildChildProfileStep(ThemeData theme) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Add child profile', style: theme.textTheme.titleLarge),
            const SizedBox(height: 6),
            Text(
              'SafeNest uses age-group defaults until personal baselines are learned.',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _childNameCtrl,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'Child name',
                hintText: 'Aarav',
                prefixIcon: Icon(Icons.child_care_rounded),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _childAgeCtrl,
              keyboardType: TextInputType.number,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'Age (1–17)',
                prefixIcon: Icon(Icons.cake_outlined),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _childIdCtrl,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'CSV Child ID (optional)',
                hintText: 'child_01',
                prefixIcon: Icon(Icons.badge_outlined),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : _saveChild,
              child: const Text('Save & Continue'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildGuardiansStep(ThemeData theme, ColorScheme cs) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text('Verify guardians', style: theme.textTheme.titleLarge),
            const SizedBox(height: 6),
            Text(
              'Each guardian must verify their E.164 phone number by OTP before receiving Emergency SMS alerts.',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 12),
            for (final g in _verifiedGuardians)
              Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: cs.primaryContainer.withValues(alpha: 0.45),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.verified_rounded, color: AppColors.safe, size: 18),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '${g.name} (${g.relationship}) · ${g.phone}',
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                    ),
                  ],
                ),
              ),
            const SizedBox(height: 8),
            TextField(
              controller: _guardianNameCtrl,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'Guardian name',
                prefixIcon: Icon(Icons.person_outline_rounded),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _guardianRelCtrl,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'Relationship',
                hintText: 'Mother, Father, Grandmother',
                prefixIcon: Icon(Icons.family_restroom_rounded),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _guardianPhoneCtrl,
              keyboardType: TextInputType.phone,
              enabled: !_busy,
              decoration: const InputDecoration(
                labelText: 'Guardian phone (E.164)',
                hintText: '+919876543211',
                prefixIcon: Icon(Icons.phone_outlined),
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 10),
            OutlinedButton.icon(
              onPressed: _busy ? null : _sendGuardianOtp,
              icon: const Icon(Icons.sms_outlined),
              label: Text(_guardianOtpSent ? 'Resend Guardian OTP' : 'Send Guardian OTP'),
            ),
            if (_guardianOtpSent) ...[
              const SizedBox(height: 12),
              TextField(
                controller: _guardianOtpCtrl,
                keyboardType: TextInputType.number,
                enabled: !_busy,
                decoration: const InputDecoration(
                  labelText: 'Guardian OTP code',
                  hintText: '123456',
                  prefixIcon: Icon(Icons.pin_outlined),
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 10),
              FilledButton.tonalIcon(
                onPressed: _busy ? null : _verifyAndAddGuardian,
                icon: const Icon(Icons.verified_user_outlined),
                label: const Text('Verify & Add Guardian'),
              ),
            ],
            const SizedBox(height: 18),
            FilledButton.icon(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(50)),
              onPressed: (_busy || _verifiedGuardians.isEmpty) ? null : _complete,
              icon: const Icon(Icons.check_rounded),
              label: const Text('Finish & Go to Home'),
            ),
          ],
        ),
      ),
    );
  }
}

class _StepProgressBar extends StatelessWidget {
  const _StepProgressBar({required this.currentStep});

  final int currentStep;

  @override
  Widget build(BuildContext context) {
    final labels = const ['Phone', 'Child', 'Guardians'];
    final cs = Theme.of(context).colorScheme;
    return Row(
      children: [
        for (int i = 0; i < labels.length; i++) ...[
          Expanded(
            child: Column(
              children: [
                CircleAvatar(
                  radius: 16,
                  backgroundColor:
                      i <= currentStep ? cs.primary : cs.surfaceContainerHighest,
                  child: i < currentStep
                      ? const Icon(Icons.check_rounded, size: 16, color: Colors.white)
                      : Text(
                          '${i + 1}',
                          style: TextStyle(
                            fontWeight: FontWeight.w700,
                            color: i == currentStep
                                ? Colors.white
                                : cs.onSurfaceVariant,
                          ),
                        ),
                ),
                const SizedBox(height: 4),
                Text(
                  labels[i],
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight:
                        i == currentStep ? FontWeight.w700 : FontWeight.w500,
                  ),
                ),
              ],
            ),
          ),
          if (i < labels.length - 1)
            Expanded(
              child: Divider(
                thickness: 2,
                color: i < currentStep ? cs.primary : cs.outlineVariant,
              ),
            ),
        ],
      ],
    );
  }
}
