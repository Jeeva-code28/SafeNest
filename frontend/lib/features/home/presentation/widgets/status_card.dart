import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../../../core/widgets/status_badge.dart';
import '../../../../data/models/live_reading.dart';

/// Hero status card designed for < 2 second parent comprehension.
/// Always pairs icon + text (never color alone) and enforces Offline and
/// Band-not-worn safety rules.
class StatusCard extends StatelessWidget {
  const StatusCard({
    super.key,
    required this.displayStatus,
    required this.reading,
    required this.lastReceivedAt,
    this.onOpenEmergency,
  });

  final DisplayStatus displayStatus;
  final LiveReading? reading;
  final DateTime? lastReceivedAt;
  final VoidCallback? onOpenEmergency;

  @override
  Widget build(BuildContext context) {
    final visual =
        StatusVisual.forState(displayStatus, Theme.of(context).brightness);
    final timeFormat = DateFormat('h:mm:ss a');
    final lastTimeText = lastReceivedAt != null
        ? timeFormat.format(lastReceivedAt!)
        : 'Waiting for band...';

    final String reasonText;
    switch (displayStatus) {
      case DisplayStatus.offline:
        reasonText = lastReceivedAt != null
            ? 'No updates received for 15 seconds. Showing last known time: $lastTimeText.'
            : 'Waiting for the first update from the band.';
      case DisplayStatus.bandNotWorn:
        reasonText = 'Band not worn. Vital readings are hidden until it is back on.';
      case DisplayStatus.safe:
      case DisplayStatus.warning:
      case DisplayStatus.emergency:
        reasonText = reading?.reason ?? 'Checking latest readings.';
    }

    final String timeLabel = displayStatus == DisplayStatus.offline
        ? 'Last known: $lastTimeText'
        : 'Updated: $lastTimeText';

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: visual.background,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: visual.color.withValues(alpha: 0.45), width: 1.5),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 48,
                height: 48,
                decoration: BoxDecoration(
                  color: visual.color.withValues(alpha: 0.14),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: Icon(visual.icon, color: visual.color, size: 28),
              ),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      visual.label,
                      style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                            color: visual.color,
                            fontWeight: FontWeight.w800,
                          ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      timeLabel,
                      style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                            color: Theme.of(context).colorScheme.onSurfaceVariant,
                            fontSize: 13,
                          ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Text(
            reasonText,
            style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                  fontWeight: FontWeight.w500,
                  height: 1.45,
                ),
          ),
          if (displayStatus == DisplayStatus.emergency && onOpenEmergency != null) ...[
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                style: FilledButton.styleFrom(
                  backgroundColor: visual.color,
                  foregroundColor: Colors.white,
                  minimumSize: const Size.fromHeight(50),
                ),
                onPressed: onOpenEmergency,
                icon: const Icon(Icons.open_in_full_rounded),
                label: const Text('Open Emergency View'),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
