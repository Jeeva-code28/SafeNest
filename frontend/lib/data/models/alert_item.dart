enum AlertState { open, acknowledged, resolved, falseAlarm }

class AlertDeliveryItem {
  const AlertDeliveryItem({
    required this.id,
    required this.channel,
    required this.recipient,
    required this.provider,
    required this.status,
    required this.attemptCount,
    this.lastError,
    this.isTest = false,
    this.sentAt,
  });

  final String id;
  final String channel; // "sms" | "telegram"
  final String recipient;
  final String provider;
  final String status; // pending | sent | failed | skipped
  final int attemptCount;
  final String? lastError;
  final bool isTest;
  final DateTime? sentAt;

  bool get isSent => status == 'sent';
  bool get isFailed => status == 'failed';

  factory AlertDeliveryItem.fromJson(Map<String, dynamic> json) =>
      AlertDeliveryItem(
        id: json['id']?.toString() ?? '',
        channel: json['channel']?.toString() ?? 'sms',
        recipient: json['recipient']?.toString() ?? '',
        provider: json['provider']?.toString() ?? 'mock',
        status: json['status']?.toString() ?? 'pending',
        attemptCount: (json['attempt_count'] as num?)?.toInt() ?? 0,
        lastError: json['last_error'] as String?,
        isTest: json['is_test'] as bool? ?? false,
        sentAt: DateTime.tryParse(json['sent_at']?.toString() ?? '')?.toLocal(),
      );
}

class AlertItem {
  const AlertItem({
    required this.id,
    required this.childId,
    required this.timestamp,
    required this.severity,
    required this.reason,
    required this.state,
    this.isTest = false,
    this.ackNote,
    this.deliveries = const [],
  });

  final String id;
  final String childId;
  final DateTime timestamp;
  final String severity; // Warning | Emergency
  final String reason;
  final AlertState state;
  final bool isTest;
  final String? ackNote;
  final List<AlertDeliveryItem> deliveries;

  /// Human-friendly delivery status summary for Emergency alerts.
  String? get deliverySummaryLabel {
    if (deliveries.isEmpty) return null;
    final sms = deliveries.where((d) => d.channel == 'sms').toList();
    final tg = deliveries.where((d) => d.channel == 'telegram').toList();
    final smsSent = sms.any((d) => d.isSent);
    final smsFailed = sms.isNotEmpty && sms.every((d) => d.isFailed);
    final smsPending = sms.any((d) => d.status == 'pending');
    final tgSent = tg.any((d) => d.isSent);

    if (smsSent) {
      final count = sms.where((d) => d.isSent).length;
      return count > 1 ? 'SMS sent ($count)' : 'SMS sent';
    }
    if (smsFailed && tgSent) return 'SMS failed · Telegram sent';
    if (smsFailed) return 'SMS failed';
    if (tgSent) return 'Telegram backup sent';
    if (smsPending) return 'SMS sending...';
    return null;
  }

  AlertItem copyWith({
    AlertState? state,
    String? ackNote,
    List<AlertDeliveryItem>? deliveries,
  }) =>
      AlertItem(
        id: id,
        childId: childId,
        timestamp: timestamp,
        severity: severity,
        reason: reason,
        state: state ?? this.state,
        isTest: isTest,
        ackNote: ackNote ?? this.ackNote,
        deliveries: deliveries ?? this.deliveries,
      );

  factory AlertItem.fromJson(Map<String, dynamic> json) {
    final status = (json['status'] as String? ?? 'open').toLowerCase();
    final feedback = json['feedback'] as List<dynamic>? ?? const [];
    AlertState state = AlertState.open;
    if (feedback.isNotEmpty) {
      final last = feedback.last as Map<String, dynamic>;
      if (last['label'] == 'false_alarm') {
        state = AlertState.falseAlarm;
      } else {
        state = AlertState.resolved;
      }
    } else if (status == 'acknowledged') {
      state = AlertState.acknowledged;
    } else if (status == 'resolved') {
      state = AlertState.resolved;
    }
    final rawDeliveries = json['deliveries'] as List<dynamic>? ?? const [];
    return AlertItem(
      id: json['id'].toString(),
      childId: json['child_id'] as String? ?? 'C01',
      timestamp:
          DateTime.tryParse(json['timestamp']?.toString() ?? '')?.toLocal() ??
              DateTime.now(),
      severity: json['severity'] as String? ?? 'Warning',
      reason: json['reason'] as String? ?? 'Safety check requested.',
      state: state,
      isTest: json['is_test'] as bool? ?? false,
      ackNote: json['acknowledge_note'] as String?,
      deliveries: rawDeliveries
          .map((e) => AlertDeliveryItem.fromJson(e as Map<String, dynamic>))
          .toList(),
    );
  }
}
