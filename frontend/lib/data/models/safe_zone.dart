class SafeZone {
  const SafeZone({
    required this.id,
    required this.childId,
    required this.name,
    required this.zoneType,
    required this.latitude,
    required this.longitude,
    required this.radiusMeters,
    this.active = true,
  });

  final String id;
  final String childId;
  final String name;
  final String zoneType; // home | school | park | safe
  final double latitude;
  final double longitude;
  final double radiusMeters;
  final bool active;

  SafeZone copyWith({
    String? name,
    String? zoneType,
    double? latitude,
    double? longitude,
    double? radiusMeters,
    bool? active,
  }) {
    return SafeZone(
      id: id,
      childId: childId,
      name: name ?? this.name,
      zoneType: zoneType ?? this.zoneType,
      latitude: latitude ?? this.latitude,
      longitude: longitude ?? this.longitude,
      radiusMeters: radiusMeters ?? this.radiusMeters,
      active: active ?? this.active,
    );
  }

  factory SafeZone.fromJson(Map<String, dynamic> json) => SafeZone(
        id: json['id'].toString(),
        childId: json['child_id'] as String? ?? 'C01',
        name: json['name'] as String? ?? 'Safe Zone',
        zoneType: json['zone_type'] as String? ?? 'safe',
        latitude: (json['latitude'] as num).toDouble(),
        longitude: (json['longitude'] as num).toDouble(),
        radiusMeters: (json['radius_meters'] as num).toDouble(),
        active: json['active'] as bool? ?? true,
      );

  Map<String, dynamic> toJson() => {
        'child_id': childId,
        'name': name,
        'zone_type': zoneType,
        'latitude': latitude,
        'longitude': longitude,
        'radius_meters': radiusMeters,
        'active': active,
      };
}

class LocationSample {
  const LocationSample({
    required this.timestamp,
    required this.latitude,
    required this.longitude,
    required this.gpsValid,
  });

  final DateTime timestamp;
  final double latitude;
  final double longitude;
  final bool gpsValid;
}
