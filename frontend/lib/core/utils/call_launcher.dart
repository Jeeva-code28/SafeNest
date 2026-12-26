import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

/// Signature allowing widget tests to intercept `tel:` dialer launches.
typedef TelLauncher = Future<bool> Function(Uri telUri);

Future<bool> defaultTelLauncher(Uri telUri) async {
  if (!await canLaunchUrl(telUri)) {
    return false;
  }
  return launchUrl(telUri, mode: LaunchMode.externalApplication);
}

/// Opens the system phone dialer with a `tel:` link. Never places an automatic call.
Future<bool> openPhoneDialer(
  BuildContext context,
  String rawPhone, {
  TelLauncher? launcher,
}) async {
  final sanitized = rawPhone.replaceAll(RegExp(r'[^\d+]'), '');
  if (sanitized.isEmpty) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No valid phone number available.')),
      );
    }
    return false;
  }

  final uri = Uri(scheme: 'tel', path: sanitized);
  final fn = launcher ?? defaultTelLauncher;
  final launched = await fn(uri);
  if (!launched && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text('No phone dialer available to dial $sanitized.')),
    );
  }
  return launched;
}

/// Shows an explicit confirmation dialog before opening the dialer for Police (112)
/// or the configured Test Mode phone number.
Future<bool> confirmAndDialEmergency(
  BuildContext context, {
  required String number,
  required String title,
  required String body,
  TelLauncher? launcher,
}) async {
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (ctx) => AlertDialog(
      icon: const Icon(Icons.phone_in_talk_rounded, size: 30, color: Colors.red),
      title: Text(title),
      content: Text(body),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(false),
          child: const Text('Cancel'),
        ),
        FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: Colors.red),
          onPressed: () => Navigator.of(ctx).pop(true),
          icon: const Icon(Icons.phone_rounded),
          label: Text('Open dialer ($number)'),
        ),
      ],
    ),
  );
  if (confirmed == true && context.mounted) {
    return openPhoneDialer(context, number, launcher: launcher);
  }
  return false;
}
