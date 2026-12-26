import 'package:flutter/material.dart';

import '../../../../data/models/live_reading.dart';

/// Displays vital readings compared with "Usual for your child".
/// Strictly hides vitals when `sensor_contact` is false or device is Offline.
class VitalsGrid extends StatelessWidget {
  const VitalsGrid({
    super.key,
    required this.displayStatus,
    required this.reading,
  });

  final DisplayStatus displayStatus;
  final LiveReading? reading;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final bandOff =
        reading != null && !reading!.sensorContact;
    final offline = displayStatus == DisplayStatus.offline || reading == null;

    if (bandOff) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Row(
            children: [
              Icon(Icons.watch_off_rounded, color: cs.primary, size: 28),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Band not worn',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Heart rate, oxygen, and skin temperature are hidden until the band is placed back on the wrist. Location safety checks remain active.',
                      style: Theme.of(context).textTheme.bodyMedium,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      );
    }

    if (offline) {
      return Card(
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Row(
            children: [
              Icon(Icons.wifi_off_rounded, color: cs.onSurfaceVariant, size: 28),
              const SizedBox(width: 14),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Vitals paused while offline',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 4),
                    Text(
                      'Waiting for the wearable band to reconnect before showing live readings.',
                      style: Theme.of(context).textTheme.bodyMedium,
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      );
    }

    final r = reading!;
    final hr = r.heartRate;
    final hrInRange = hr != null && hr >= r.hrUsualMin && hr <= r.hrUsualMax;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: _VitalTile(
                icon: Icons.favorite_rounded,
                label: 'Heart rate',
                value: hr != null ? hr.toStringAsFixed(0) : '--',
                unit: 'bpm',
                usualText:
                    'Usual: ${r.hrUsualMin.toStringAsFixed(0)}–${r.hrUsualMax.toStringAsFixed(0)} bpm',
                note: hr == null
                    ? 'Unavailable'
                    : (hrInRange ? 'Within usual' : 'Outside usual'),
                highlightWarning: hr != null && !hrInRange,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: _VitalTile(
                icon: Icons.air_rounded,
                label: 'Oxygen (SpO₂)',
                value: r.spo2 != null ? r.spo2!.toStringAsFixed(0) : '--',
                unit: '%',
                usualText: 'Usual: 96–100%',
                note: r.spo2 == null
                    ? 'Unavailable'
                    : (r.spo2! >= 95 ? 'Within usual' : 'Lower than usual'),
                highlightWarning: r.spo2 != null && r.spo2! < 95,
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        _VitalTile(
          icon: Icons.thermostat_rounded,
          label: 'Skin temperature',
          value: r.skinTemp != null ? r.skinTemp!.toStringAsFixed(1) : '--',
          unit: '°C',
          usualText: 'Usual for your child: 32.8–34.2 °C',
          note: r.skinTemp == null
              ? 'Unavailable'
              : ((r.skinTemp! >= 32.5 && r.skinTemp! <= 34.5)
                  ? 'Within usual'
                  : 'Outside usual'),
          highlightWarning:
              r.skinTemp != null && (r.skinTemp! < 32.5 || r.skinTemp! > 34.5),
        ),
      ],
    );
  }
}

class _VitalTile extends StatelessWidget {
  const _VitalTile({
    required this.icon,
    required this.label,
    required this.value,
    required this.unit,
    required this.usualText,
    required this.note,
    required this.highlightWarning,
  });

  final IconData icon;
  final String label;
  final String value;
  final String unit;
  final String usualText;
  final String note;
  final bool highlightWarning;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final accent = highlightWarning ? const Color(0xFFB26A00) : cs.primary;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, size: 18, color: accent),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    label,
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Row(
              crossAxisAlignment: CrossAxisAlignment.baseline,
              textBaseline: TextBaseline.alphabetic,
              children: [
                Text(
                  value,
                  style: Theme.of(context).textTheme.headlineLarge?.copyWith(
                        fontWeight: FontWeight.w800,
                      ),
                ),
                const SizedBox(width: 4),
                Text(
                  unit,
                  style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              usualText,
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontSize: 12),
            ),
            const SizedBox(height: 6),
            Row(
              children: [
                Icon(
                  highlightWarning
                      ? Icons.info_rounded
                      : Icons.check_circle_outline_rounded,
                  size: 14,
                  color: highlightWarning
                      ? const Color(0xFFB26A00)
                      : const Color(0xFF2E7D32),
                ),
                const SizedBox(width: 4),
                Expanded(
                  child: Text(
                    note,
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: highlightWarning
                          ? const Color(0xFFB26A00)
                          : const Color(0xFF2E7D32),
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
