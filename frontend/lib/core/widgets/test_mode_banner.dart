import 'package:flutter/material.dart';

/// Persistent, non-dismissible banner displayed whenever Test Mode (CSV replay)
/// is active. Cannot be toggled off by the client.
class TestModeBanner extends StatelessWidget {
  const TestModeBanner({super.key, this.filename});

  final String? filename;

  @override
  Widget build(BuildContext context) {
    final label = filename != null && filename!.isNotEmpty
        ? 'TEST MODE · $filename'
        : 'TEST MODE · Simulated CSV data';

    return Semantics(
      label: 'Test mode active. Alerts are tagged with TEST.',
      child: Container(
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        decoration: BoxDecoration(
          color: const Color(0xFFFFF3CD),
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: const Color(0xFFB26A00), width: 1.2),
        ),
        child: Row(
          children: [
            const Icon(
              Icons.science_rounded,
              color: Color(0xFF7A4800),
              size: 18,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                label,
                style: const TextStyle(
                  color: Color(0xFF5C3600),
                  fontWeight: FontWeight.w800,
                  fontSize: 12.5,
                ),
                overflow: TextOverflow.ellipsis,
              ),
            ),
            const SizedBox(width: 6),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: const Color(0xFFB26A00),
                borderRadius: BorderRadius.circular(6),
              ),
              child: const Text(
                'TEST',
                style: TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.w800,
                  fontSize: 10.5,
                  letterSpacing: 0.6,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
