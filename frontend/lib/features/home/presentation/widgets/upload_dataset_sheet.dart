import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/config/app_config.dart';
import '../../../../data/models/dataset_replay_models.dart';
import '../../../../data/providers/dataset_replay_provider.dart';

const List<double> _speedPresets = [1, 2, 5, 10, 30, 60];

/// Opens the CSV dataset upload & replay bottom sheet.
Future<void> showUploadDatasetSheet(BuildContext context) {
  return showModalBottomSheet<void>(
    context: context,
    useRootNavigator: true,
    showDragHandle: true,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (ctx) => const _UploadDatasetSheet(),
  );
}

class _UploadDatasetSheet extends ConsumerStatefulWidget {
  const _UploadDatasetSheet();

  @override
  ConsumerState<_UploadDatasetSheet> createState() =>
      _UploadDatasetSheetState();
}

class _UploadDatasetSheetState extends ConsumerState<_UploadDatasetSheet> {
  bool _picking = false;

  Future<void> _handlePickCsv() async {
    setState(() => _picking = true);
    try {
      final picked = await FilePicker.pickFile(
        type: FileType.custom,
        allowedExtensions: const ['csv'],
      );
      if (picked == null) return;
      final bytes = await picked.readAsBytes();
      ref.read(datasetReplayProvider.notifier).setPickedFile(
            filename: picked.name,
            bytes: bytes,
          );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not read file: $e')),
      );
    } finally {
      if (mounted) {
        setState(() => _picking = false);
      }
    }
  }

  String _formatBytes(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(datasetReplayProvider);
    final notifier = ref.read(datasetReplayProvider.notifier);
    final theme = Theme.of(context);
    final cs = theme.colorScheme;
    final viewInsets = MediaQuery.of(context).viewInsets.bottom;

    final dataset = state.uploadedDataset;
    final replay = state.replayStatus;

    return Padding(
      padding: EdgeInsets.fromLTRB(20, 4, 20, 20 + viewInsets),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(Icons.upload_file_rounded, color: cs.primary),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Upload dataset (Admin)',
                    style: theme.textTheme.titleLarge,
                  ),
                ),
                IconButton(
                  tooltip: 'Close',
                  onPressed: () => Navigator.of(context).pop(),
                  icon: const Icon(Icons.close_rounded),
                ),
              ],
            ),
            Text(
              'Uploads to ${AppConfig.apiBaseUrl} (server-verified admin role required).',
              style: theme.textTheme.bodyMedium?.copyWith(fontSize: 12),
            ),
            const SizedBox(height: 12),

            if (state.errorMessage != null) ...[
              _StatusBanner(
                icon: Icons.error_outline_rounded,
                message: state.errorMessage!,
                color: cs.error,
                background: cs.errorContainer,
                textColor: cs.onErrorContainer,
              ),
              const SizedBox(height: 12),
            ],
            if (state.infoMessage != null) ...[
              _StatusBanner(
                icon: Icons.info_outline_rounded,
                message: state.infoMessage!,
                color: cs.primary,
                background: cs.primaryContainer.withValues(alpha: 0.6),
                textColor: cs.onPrimaryContainer,
              ),
              const SizedBox(height: 12),
            ],

            // 1. Google Sign-In section (uses Firebase Auth; server assigns role)
            Text('1. Account', style: theme.textTheme.titleSmall),
            const SizedBox(height: 8),
            if (!state.isSignedIn) ...[
              FilledButton.icon(
                style: FilledButton.styleFrom(
                  minimumSize: const Size.fromHeight(48),
                ),
                onPressed: state.authLoading ? null : notifier.signInWithGoogle,
                icon: state.authLoading
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.login_rounded),
                label: Text(
                  state.authLoading ? 'Signing in...' : 'Continue with Google',
                ),
              ),
            ] else ...[
              Card(
                margin: EdgeInsets.zero,
                child: ListTile(
                  leading: Icon(
                    state.user!.isAdmin
                        ? Icons.admin_panel_settings_rounded
                        : Icons.account_circle_outlined,
                    color: state.user!.isAdmin ? cs.primary : cs.error,
                  ),
                  title: Text(
                    state.user!.email,
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                  subtitle: Text('Role: ${state.user!.role}'),
                  trailing: TextButton(
                    onPressed: notifier.signOut,
                    child: const Text('Sign out'),
                  ),
                ),
              ),
            ],

            const SizedBox(height: 16),

            // 2. Pick & Upload CSV
            Text('2. Pick & upload CSV', style: theme.textTheme.titleSmall),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed:
                        (_picking || state.uploading) ? null : _handlePickCsv,
                    icon: const Icon(Icons.attach_file_rounded),
                    label: const Text('Pick CSV'),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: FilledButton.icon(
                    onPressed: (state.pickedBytes == null ||
                            state.uploading ||
                            !state.isSignedIn)
                        ? null
                        : notifier.uploadPickedFile,
                    icon: const Icon(Icons.cloud_upload_rounded),
                    label: Text(state.uploading ? 'Uploading...' : 'Upload'),
                  ),
                ),
              ],
            ),
            if (state.pickedFilename != null) ...[
              const SizedBox(height: 8),
              Text(
                'Selected: ${state.pickedFilename} (${_formatBytes(state.pickedBytes?.length ?? 0)})',
                style: theme.textTheme.bodyMedium?.copyWith(fontSize: 13),
              ),
            ],
            if (state.uploading) ...[
              const SizedBox(height: 10),
              LinearProgressIndicator(
                value: state.uploadProgress > 0 ? state.uploadProgress : null,
              ),
              const SizedBox(height: 4),
              Text(
                'Uploading ${(state.uploadProgress * 100).toStringAsFixed(0)}%',
                style: theme.textTheme.bodySmall,
              ),
            ],

            // 3. Upload Result
            if (dataset != null) ...[
              const SizedBox(height: 16),
              Text('3. Validation result', style: theme.textTheme.titleSmall),
              const SizedBox(height: 8),
              _UploadResultCard(result: dataset),
              const SizedBox(height: 16),

              // 4. Child selection & Replay controls
              Text('4. Replay controls', style: theme.textTheme.titleSmall),
              const SizedBox(height: 8),
              if (dataset.childIds.isNotEmpty)
                DropdownButtonFormField<String>(
                  initialValue: dataset.childIds.contains(state.selectedChildId)
                      ? state.selectedChildId
                      : dataset.childIds.first,
                  decoration: const InputDecoration(
                    labelText: 'Child ID',
                    border: OutlineInputBorder(),
                    prefixIcon: Icon(Icons.child_care_rounded),
                  ),
                  items: [
                    for (final cid in dataset.childIds)
                      DropdownMenuItem(value: cid, child: Text(cid)),
                  ],
                  onChanged: state.replayBusy
                      ? null
                      : (value) {
                          if (value != null) {
                            notifier.setSelectedChild(value);
                          }
                        },
                ),
              const SizedBox(height: 12),
              Text(
                'Speed: ${state.selectedSpeed == state.selectedSpeed.roundToDouble() ? state.selectedSpeed.toInt() : state.selectedSpeed}x',
                style: theme.textTheme.bodyMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final preset in _speedPresets)
                    ChoiceChip(
                      label: Text('${preset.toInt()}x'),
                      selected: (state.selectedSpeed - preset).abs() < 0.01,
                      onSelected: (_) => notifier.setSpeed(preset),
                    ),
                ],
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: (state.replayBusy || state.isReplaying)
                          ? null
                          : notifier.startOrResumeReplay,
                      icon: const Icon(Icons.play_arrow_rounded),
                      label: Text(state.isPaused ? 'Resume' : 'Play'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: (state.replayBusy || !state.isReplaying)
                          ? null
                          : notifier.pauseReplay,
                      icon: const Icon(Icons.pause_rounded),
                      label: const Text('Pause'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton.icon(
                      style: OutlinedButton.styleFrom(
                        foregroundColor: cs.error,
                      ),
                      onPressed: (state.replayBusy || !state.isReplayActive)
                          ? null
                          : notifier.stopReplay,
                      icon: const Icon(Icons.stop_rounded),
                      label: const Text('Stop'),
                    ),
                  ),
                ],
              ),
              if (replay != null) ...[
                const SizedBox(height: 12),
                LinearProgressIndicator(value: replay.progress),
                const SizedBox(height: 6),
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      'State: ${replay.state}',
                      style: theme.textTheme.bodySmall?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    Text(
                      'Row ${replay.currentIndex} / ${replay.totalRows} · ${replay.batteryLevel.toStringAsFixed(0)}% bat',
                      style: theme.textTheme.bodySmall,
                    ),
                  ],
                ),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

class _StatusBanner extends StatelessWidget {
  const _StatusBanner({
    required this.icon,
    required this.message,
    required this.color,
    required this.background,
    required this.textColor,
  });

  final IconData icon;
  final String message;
  final Color color;
  final Color background;
  final Color textColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: color.withValues(alpha: 0.4)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: color, size: 20),
          const SizedBox(width: 8),
          Expanded(
            child: SelectableText(
              message,
              style: TextStyle(color: textColor, fontSize: 13),
            ),
          ),
        ],
      ),
    );
  }
}

class _UploadResultCard extends StatelessWidget {
  const _UploadResultCard({required this.result});

  final DatasetUploadResult result;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final cs = theme.colorScheme;
    final issues = <String>[
      if (result.missingTimestampRows > 0)
        'Missing timestamps: ${result.missingTimestampRows}',
      if (result.missingVitalRows > 0)
        'Missing vitals: ${result.missingVitalRows}',
      if (result.missingMotionRows > 0)
        'Missing motion: ${result.missingMotionRows}',
      if (result.impossibleValueRows > 0)
        'Impossible values: ${result.impossibleValueRows}',
      if (result.gpsInvalidRows > 0) 'GPS invalid: ${result.gpsInvalidRows}',
      if (result.bandNotWornRows > 0)
        'Band not worn: ${result.bandNotWornRows}',
    ];

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.check_circle_rounded, color: cs.primary, size: 18),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    result.filename,
                    style: const TextStyle(fontWeight: FontWeight.w700),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text('Rows: ${result.rowCount} (Valid: ${result.validRows})'),
            Text(
              'Child IDs: ${result.childIds.isEmpty ? 'None' : result.childIds.join(', ')}',
            ),
            const SizedBox(height: 6),
            if (issues.isEmpty)
              Text(
                'Validation errors/warnings: None',
                style: TextStyle(color: cs.primary, fontSize: 12.5),
              )
            else ...[
              Text(
                'Validation notes:',
                style: TextStyle(
                  color: cs.onSurfaceVariant,
                  fontWeight: FontWeight.w600,
                  fontSize: 12.5,
                ),
              ),
              const SizedBox(height: 2),
              for (final line in issues)
                Text(
                  '• $line',
                  style: const TextStyle(fontSize: 12.5),
                ),
              if (result.impossibleCountsByColumn.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(
                    'Out-of-range columns: ${result.impossibleCountsByColumn.entries.map((e) => '${e.key} (${e.value})').join(', ')}',
                    style: const TextStyle(fontSize: 12),
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }
}
