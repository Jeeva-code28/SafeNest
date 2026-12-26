import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/config/app_config.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/utils/call_launcher.dart';
import '../../../core/widgets/safety_disclaimer.dart';
import '../../../data/models/child_profile.dart';
import '../../../data/providers/app_providers.dart';
import '../../../data/providers/auth_providers.dart';

class ProfileScreen extends ConsumerStatefulWidget {
  const ProfileScreen({super.key});

  @override
  ConsumerState<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends ConsumerState<ProfileScreen> {
  bool _weekly = false;

  void _dialContact(String phone) {
    openPhoneDialer(context, phone);
  }

  Future<void> _openContactDialog({EmergencyContact? existing}) async {
    final nameCtrl = TextEditingController(text: existing?.name ?? '');
    final relCtrl = TextEditingController(text: existing?.relationship ?? '');
    final phoneCtrl = TextEditingController(text: existing?.phone ?? '');

    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(existing == null ? 'Add contact' : 'Edit contact'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: nameCtrl,
              decoration: const InputDecoration(
                labelText: 'Full name',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: relCtrl,
              decoration: const InputDecoration(
                labelText: 'Relationship',
                hintText: 'Mother, Father, Guardian',
                border: OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: phoneCtrl,
              keyboardType: TextInputType.phone,
              decoration: const InputDecoration(
                labelText: 'Phone number',
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
        actions: [
          if (existing != null)
            TextButton(
              style: TextButton.styleFrom(foregroundColor: AppColors.emergency),
              onPressed: () async {
                await ref.read(contactsProvider.notifier).remove(existing.id);
                if (ctx.mounted) Navigator.of(ctx).pop(false);
              },
              child: const Text('Delete'),
            ),
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Save'),
          ),
        ],
      ),
    );

    if (saved == true && nameCtrl.text.trim().isNotEmpty) {
      final childId = ref.read(activeChildIdProvider);
      if (existing == null) {
        await ref.read(contactsProvider.notifier).add(
              EmergencyContact(
                id: '',
                childId: childId,
                name: nameCtrl.text.trim(),
                relationship: relCtrl.text.trim().isEmpty
                    ? 'Guardian'
                    : relCtrl.text.trim(),
                phone: phoneCtrl.text.trim(),
              ),
            );
      } else {
        await ref.read(contactsProvider.notifier).update(
              existing.copyWith(
                name: nameCtrl.text.trim(),
                relationship: relCtrl.text.trim(),
                phone: phoneCtrl.text.trim(),
              ),
            );
      }
    }
    nameCtrl.dispose();
    relCtrl.dispose();
    phoneCtrl.dispose();
  }

  Future<void> _confirmDeleteData() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(Icons.delete_outline_rounded, color: AppColors.emergency),
        title: const Text('Delete monitoring data?'),
        content: const Text(
          'This removes recorded readings, alert history, and location trails for Aarav. Child profile, safe zones, and emergency contacts are kept.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppColors.emergency),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Delete data'),
          ),
        ],
      ),
    );

    if (ok == true) {
      final childId = ref.read(activeChildIdProvider);
      await ref.read(repositoryProvider).deleteChildData(childId);
      ref.read(liveTelemetryProvider.notifier).clearHistory();
      await ref.read(alertsProvider.notifier).load();
      ref.invalidate(locationHistoryProvider);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Monitoring data deleted. Profile, zones, and contacts kept.'),
          ),
        );
      }
    }
  }

  Future<void> _confirmDeleteAccount() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        icon: const Icon(
          Icons.person_remove_rounded,
          color: AppColors.emergency,
          size: 30,
        ),
        title: const Text('Delete account permanently?'),
        content: const Text(
          'This permanently deletes your SafeNest account, your Firebase sign-in record, all owned child profiles, sensor readings, alerts, and uploaded datasets. This action cannot be undone.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: AppColors.emergency),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: const Text('Delete account'),
          ),
        ],
      ),
    );

    if (ok == true && mounted) {
      final res = await ref.read(authProvider.notifier).deleteAccount();
      if (!mounted) return;
      if (res.ok) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Your account has been deleted.')),
        );
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(res.error ?? 'Could not delete account.'),
          ),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final profileAsync = ref.watch(childProfileProvider);
    final contactsAsync = ref.watch(contactsProvider);
    final privacy = ref.watch(privacySettingsProvider);
    final themeMode = ref.watch(themeModeProvider);
    final cs = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Profile & Settings')),
      body: profileAsync.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (err, _) => Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.error_outline_rounded, size: 36),
                const SizedBox(height: 10),
                Text(
                  'Could not load profile: $err',
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 12),
                FilledButton.icon(
                  onPressed: () => ref.invalidate(childProfileProvider),
                  icon: const Icon(Icons.refresh_rounded),
                  label: const Text('Retry'),
                ),
              ],
            ),
          ),
        ),
        data: (profile) {
          final trends = _weekly ? profile.weeklyTrends : profile.dailyTrends;
          return ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 96),
            children: [
              // Child details card
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Row(
                    children: [
                      CircleAvatar(
                        radius: 28,
                        backgroundColor: cs.primaryContainer,
                        child: Text(
                          profile.name.isNotEmpty ? profile.name[0] : 'A',
                          style: TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                            color: cs.primary,
                          ),
                        ),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              profile.name,
                              style: Theme.of(context).textTheme.titleLarge,
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Age ${profile.age} · ${profile.ageGroupLabel}',
                              style: Theme.of(context).textTheme.bodyMedium,
                            ),
                            const SizedBox(height: 2),
                            Text(
                              'Band ID: ${profile.bandId} · ID: ${profile.id}',
                              style: Theme.of(context)
                                  .textTheme
                                  .bodyMedium
                                  ?.copyWith(fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              // Baseline learning progress
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.auto_graph_rounded, color: cs.primary),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              'Baseline learning progress',
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                          ),
                          Text(
                            '${(profile.baselineProgress * 100).round()}%',
                            style: TextStyle(
                              fontWeight: FontWeight.w700,
                              color: cs.primary,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(8),
                        child: LinearProgressIndicator(
                          minHeight: 10,
                          value: profile.baselineProgress,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        '${profile.baselineSamples} of ${profile.baselineTarget} calm windows learned. Usual resting range so far: ${profile.hrUsualMin.round()}–${profile.hrUsualMax.round()} bpm.',
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              // Daily / Weekly trends chart
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              'Average heart rate trends',
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                          ),
                          SegmentedButton<bool>(
                            showSelectedIcon: false,
                            segments: const [
                              ButtonSegment(value: false, label: Text('Daily')),
                              ButtonSegment(value: true, label: Text('Weekly')),
                            ],
                            selected: {_weekly},
                            onSelectionChanged: (s) =>
                                setState(() => _weekly = s.first),
                          ),
                        ],
                      ),
                      const SizedBox(height: 16),
                      SizedBox(
                        height: 170,
                        child: trends.isEmpty
                            ? const Center(child: Text('No trend data yet.'))
                            : _TrendsBarChart(trends: trends, color: cs.primary),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),
              // Emergency contacts
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'Emergency contacts',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                  ),
                  TextButton.icon(
                    onPressed: () => _openContactDialog(),
                    icon: const Icon(Icons.person_add_alt_1_rounded, size: 18),
                    label: const Text('Add'),
                  ),
                ],
              ),
              const SizedBox(height: 6),
              for (final c in contactsAsync.valueOrNull ?? const <EmergencyContact>[]) ...[
                Card(
                  child: ListTile(
                    minVerticalPadding: 10,
                    leading: CircleAvatar(
                      backgroundColor: cs.primaryContainer,
                      child: Icon(Icons.person_rounded, color: cs.primary),
                    ),
                    title: Text(
                      c.name,
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                    subtitle: Row(
                      children: [
                        Flexible(
                          child: Text(
                            '${c.relationship} · ${c.phone}',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        if (c.phoneVerified) ...[
                          const SizedBox(width: 6),
                          const Icon(
                            Icons.verified_rounded,
                            size: 14,
                            color: AppColors.safe,
                          ),
                        ],
                      ],
                    ),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        IconButton(
                          tooltip: 'Call ${c.name}',
                          constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                          onPressed: () => _dialContact(c.phone),
                          icon: Icon(Icons.phone_outlined, color: cs.primary),
                        ),
                        IconButton(
                          tooltip: 'Edit contact',
                          constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                          onPressed: () => _openContactDialog(existing: c),
                          icon: const Icon(Icons.edit_outlined),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 8),
              ],
              const SizedBox(height: 12),
              Text(
                'Appearance & privacy',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 8),
              Card(
                child: Column(
                  children: [
                    SwitchListTile(
                      title: const Text('Dark mode'),
                      subtitle: const Text('Use calm dark colors at night'),
                      value: themeMode == ThemeMode.dark,
                      onChanged: (v) {
                        ref.read(themeModeProvider.notifier).state =
                            v ? ThemeMode.dark : ThemeMode.light;
                      },
                    ),
                    const Divider(),
                    SwitchListTile(
                      title: const Text('Include location in alerts'),
                      subtitle: const Text('Share map pin when alerting guardians'),
                      value: privacy.shareLocationInAlerts,
                      onChanged: (v) {
                        ref.read(privacySettingsProvider.notifier).state =
                            privacy.copyWith(shareLocationInAlerts: v);
                      },
                    ),
                    const Divider(),
                    SwitchListTile(
                      title: const Text('Anonymous model feedback'),
                      subtitle: const Text('Help reduce false alarms (opt-in)'),
                      value: privacy.anonymousModelImprovement,
                      onChanged: (v) {
                        ref.read(privacySettingsProvider.notifier).state =
                            privacy.copyWith(anonymousModelImprovement: v);
                      },
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 16),
              // Delete data button
              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  style: OutlinedButton.styleFrom(
                    foregroundColor: AppColors.emergency,
                    side: BorderSide(color: AppColors.emergency.withValues(alpha: 0.5)),
                    minimumSize: const Size.fromHeight(50),
                  ),
                  onPressed: _confirmDeleteData,
                  icon: const Icon(Icons.delete_outline_rounded),
                  label: const Text('Delete monitoring data'),
                ),
              ),
              if (!AppConfig.useMockData) ...[
                const SizedBox(height: 16),
                Builder(
                  builder: (context) {
                    final auth = ref.watch(authProvider);
                    final user = auth.user;
                    if (user == null) return const SizedBox.shrink();
                    return Card(
                      child: ListTile(
                        leading: Icon(
                          user.isAdmin
                              ? Icons.admin_panel_settings_rounded
                              : Icons.account_circle_rounded,
                          color: cs.primary,
                        ),
                        title: Text(
                          user.email,
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        subtitle: Text('Role: ${user.role}'),
                      ),
                    );
                  },
                ),
                const SizedBox(height: 10),
                SizedBox(
                  width: double.infinity,
                  child: TextButton.icon(
                    style: TextButton.styleFrom(
                      minimumSize: const Size.fromHeight(48),
                    ),
                    onPressed: () async {
                      await ref.read(authProvider.notifier).logout();
                    },
                    icon: const Icon(Icons.logout_rounded),
                    label: const Text('Sign out'),
                  ),
                ),
                const SizedBox(height: 4),
                SizedBox(
                  width: double.infinity,
                  child: TextButton.icon(
                    style: TextButton.styleFrom(
                      foregroundColor: AppColors.emergency,
                      minimumSize: const Size.fromHeight(48),
                    ),
                    onPressed: _confirmDeleteAccount,
                    icon: const Icon(Icons.person_remove_outlined),
                    label: const Text('Delete account'),
                  ),
                ),
              ],
              const SizedBox(height: 16),
              const SafetyDisclaimer(),
            ],
          );
        },
      ),
    );
  }
}

class _TrendsBarChart extends StatelessWidget {
  const _TrendsBarChart({required this.trends, required this.color});

  final List<TrendDay> trends;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    return BarChart(
      BarChartData(
        maxY: 120,
        minY: 60,
        borderData: FlBorderData(show: false),
        gridData: FlGridData(
          show: true,
          drawVerticalLine: false,
          horizontalInterval: 20,
          getDrawingHorizontalLine: (_) =>
              FlLine(color: cs.outline.withValues(alpha: 0.45), strokeWidth: 1),
        ),
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 34,
              interval: 20,
              getTitlesWidget: (v, _) => Text(
                v.toInt().toString(),
                style: TextStyle(fontSize: 11, color: cs.onSurfaceVariant),
              ),
            ),
          ),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 24,
              getTitlesWidget: (v, _) {
                final idx = v.toInt();
                if (idx < 0 || idx >= trends.length) return const SizedBox.shrink();
                return Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    trends[idx].label,
                    style: const TextStyle(fontSize: 11),
                  ),
                );
              },
            ),
          ),
        ),
        barGroups: [
          for (int i = 0; i < trends.length; i++)
            BarChartGroupData(
              x: i,
              barRods: [
                BarChartRodData(
                  toY: trends[i].avgHr,
                  width: 18,
                  color: color,
                  borderRadius: const BorderRadius.vertical(top: Radius.circular(6)),
                ),
              ],
            ),
        ],
      ),
    );
  }
}
