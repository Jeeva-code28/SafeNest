class EmergencyContact {
  const EmergencyContact({
    required this.id,
    required this.childId,
    required this.name,
    required this.relationship,
    required this.phone,
    this.phoneVerified = false,
    this.priority = 1,
  });

  final String id;
  final String childId;
  final String name;
  final String relationship;
  final String phone;
  final bool phoneVerified;
  final int priority;

  EmergencyContact copyWith({
    String? name,
    String? relationship,
    String? phone,
    bool? phoneVerified,
    int? priority,
  }) =>
      EmergencyContact(
        id: id,
        childId: childId,
        name: name ?? this.name,
        relationship: relationship ?? this.relationship,
        phone: phone ?? this.phone,
        phoneVerified: phoneVerified ?? this.phoneVerified,
        priority: priority ?? this.priority,
      );

  factory EmergencyContact.fromJson(Map<String, dynamic> json) =>
      EmergencyContact(
        id: json['id'].toString(),
        childId: json['child_id'] as String? ?? 'C01',
        name: json['name'] as String? ?? '',
        relationship: json['relationship'] as String? ?? 'Guardian',
        phone: json['phone'] as String? ?? '',
        phoneVerified: json['phone_verified'] as bool? ?? false,
        priority: (json['priority'] as num?)?.toInt() ?? 1,
      );

  Map<String, dynamic> toJson() => {
        'child_id': childId,
        'name': name,
        'relationship': relationship,
        'phone': phone,
        'priority': priority,
      };
}

class TrendDay {
  const TrendDay({
    required this.label,
    required this.avgHr,
    required this.alertsCount,
    required this.activeMinutes,
  });

  final String label;
  final double avgHr;
  final int alertsCount;
  final int activeMinutes;
}

class ChildProfile {
  const ChildProfile({
    required this.id,
    required this.name,
    required this.age,
    required this.ageGroupLabel,
    required this.bandId,
    required this.baselineProgress,
    required this.baselineSamples,
    required this.baselineTarget,
    required this.hrUsualMin,
    required this.hrUsualMax,
    required this.dailyTrends,
    required this.weeklyTrends,
  });

  final String id;
  final String name;
  final int age;
  final String ageGroupLabel;
  final String bandId;
  final double baselineProgress; // 0.0 - 1.0
  final int baselineSamples;
  final int baselineTarget;
  final double hrUsualMin;
  final double hrUsualMax;
  final List<TrendDay> dailyTrends;
  final List<TrendDay> weeklyTrends;
}
