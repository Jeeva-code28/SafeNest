import 'dart:math';

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';

import '../../../../data/models/live_reading.dart';

class HrChartCard extends StatelessWidget {
  const HrChartCard({
    super.key,
    required this.samples,
    required this.hideVitals,
    this.isOffline = false,
  });

  final List<HrSample> samples;
  final bool hideVitals;
  final bool isOffline;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    'Heart rate (last 10 min)',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                ),
                if (samples.isNotEmpty && !hideVitals)
                  Text(
                    'Shaded = usual',
                    style: Theme.of(context)
                        .textTheme
                        .bodyMedium
                        ?.copyWith(fontSize: 12),
                  ),
              ],
            ),
            const SizedBox(height: 16),
            SizedBox(
              height: 170,
              child: hideVitals || samples.isEmpty
                  ? Center(
                      child: Text(
                        hideVitals
                            ? (isOffline
                                ? 'Chart paused while offline.'
                                : 'Chart hidden while band is not worn.')
                            : 'Collecting heart rate samples...',
                        style: Theme.of(context).textTheme.bodyMedium,
                      ),
                    )
                  : _buildChart(cs),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildChart(ColorScheme cs) {
    final usualMin = samples.last.min;
    final usualMax = samples.last.max;
    final hrValues = samples.map((e) => e.hr).toList();
    final minY = max(40.0, min(hrValues.reduce(min), usualMin) - 8);
    final maxY = min(200.0, max(hrValues.reduce(max), usualMax) + 8);

    final spots = [
      for (int i = 0; i < samples.length; i++) FlSpot(i.toDouble(), samples[i].hr),
    ];

    return LineChart(
      LineChartData(
        minX: 0,
        maxX: max(1.0, (samples.length - 1).toDouble()),
        minY: minY,
        maxY: maxY,
        gridData: FlGridData(
          show: true,
          drawVerticalLine: false,
          horizontalInterval: 15,
          getDrawingHorizontalLine: (_) => FlLine(
            color: cs.outline.withValues(alpha: 0.45),
            strokeWidth: 1,
          ),
        ),
        borderData: FlBorderData(show: false),
        titlesData: FlTitlesData(
          topTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          rightTitles: const AxisTitles(sideTitles: SideTitles(showTitles: false)),
          bottomTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 22,
              interval: max(1.0, (samples.length / 3).floorToDouble()),
              getTitlesWidget: (val, _) {
                if (val == 0) return const Text('10m', style: TextStyle(fontSize: 11));
                if (val >= samples.length - 2) {
                  return const Text('Now', style: TextStyle(fontSize: 11));
                }
                return const SizedBox.shrink();
              },
            ),
          ),
          leftTitles: AxisTitles(
            sideTitles: SideTitles(
              showTitles: true,
              reservedSize: 34,
              interval: 20,
              getTitlesWidget: (val, meta) {
                if ((val - meta.max).abs() < 2 || (val - meta.min).abs() < 2) {
                  return const SizedBox.shrink();
                }
                return Text(
                  val.toInt().toString(),
                  style: TextStyle(fontSize: 11, color: cs.onSurfaceVariant),
                );
              },
            ),
          ),
        ),
        rangeAnnotations: RangeAnnotations(
          horizontalRangeAnnotations: [
            HorizontalRangeAnnotation(
              y1: usualMin,
              y2: usualMax,
              color: const Color(0xFF2E7D32).withValues(alpha: 0.12),
            ),
          ],
        ),
        lineBarsData: [
          LineChartBarData(
            spots: spots,
            isCurved: true,
            curveSmoothness: 0.25,
            barWidth: 2.8,
            color: cs.primary,
            dotData: const FlDotData(show: false),
            belowBarData: BarAreaData(
              show: true,
              color: cs.primary.withValues(alpha: 0.08),
            ),
          ),
        ],
        lineTouchData: LineTouchData(
          touchTooltipData: LineTouchTooltipData(
            getTooltipItems: (touchedSpots) => touchedSpots
                .map(
                  (s) => LineTooltipItem(
                    '${s.y.toStringAsFixed(0)} bpm',
                    const TextStyle(
                      color: Colors.white,
                      fontWeight: FontWeight.w700,
                      fontSize: 12,
                    ),
                  ),
                )
                .toList(),
          ),
        ),
      ),
    );
  }
}
