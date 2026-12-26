import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import '../../../../core/theme/app_colors.dart';
import '../../../../data/models/safe_zone.dart';

class MapPreviewCard extends StatelessWidget {
  const MapPreviewCard({
    super.key,
    required this.latitude,
    required this.longitude,
    required this.gpsValid,
    required this.zones,
    required this.onTap,
  });

  final double? latitude;
  final double? longitude;
  final bool gpsValid;
  final List<SafeZone> zones;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final center = (latitude != null && longitude != null)
        ? LatLng(latitude!, longitude!)
        : const LatLng(13.0001, 80.0001);
    final cs = Theme.of(context).colorScheme;

    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 14, 16, 10),
              child: Row(
                children: [
                  Expanded(
                    child: Text(
                      'Location preview',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                  ),
                  if (!gpsValid)
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                      decoration: BoxDecoration(
                        color: AppColors.warningBgLight,
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(
                          color: AppColors.warning.withValues(alpha: 0.4),
                        ),
                      ),
                      child: const Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(
                            Icons.gps_off_rounded,
                            size: 13,
                            color: AppColors.warning,
                          ),
                          SizedBox(width: 4),
                          Text(
                            'Last known',
                            style: TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w700,
                              color: AppColors.warning,
                            ),
                          ),
                        ],
                      ),
                    )
                  else
                    Row(
                      children: [
                        Text(
                          'Open map',
                          style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: cs.primary,
                          ),
                        ),
                        Icon(Icons.chevron_right_rounded, size: 18, color: cs.primary),
                      ],
                    ),
                ],
              ),
            ),
            SizedBox(
              height: 170,
              child: AbsorbPointer(
                child: FlutterMap(
                  key: ValueKey('${center.latitude.toStringAsFixed(4)}_${center.longitude.toStringAsFixed(4)}'),
                  options: MapOptions(
                    initialCenter: center,
                    initialZoom: 15.5,
                    interactionOptions:
                        const InteractionOptions(flags: InteractiveFlag.none),
                  ),
                  children: [
                    TileLayer(
                      urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                      userAgentPackageName: 'com.safenest.app',
                    ),
                    CircleLayer(
                      circles: [
                        for (final z in zones.where((z) => z.active))
                          CircleMarker(
                            point: LatLng(z.latitude, z.longitude),
                            radius: z.radiusMeters,
                            useRadiusInMeter: true,
                            color: AppColors.primary.withValues(alpha: 0.14),
                            borderColor: AppColors.primary,
                            borderStrokeWidth: 1.5,
                          ),
                      ],
                    ),
                    MarkerLayer(
                      markers: [
                        Marker(
                          point: center,
                          width: 36,
                          height: 36,
                          child: Container(
                            decoration: BoxDecoration(
                              color: gpsValid ? AppColors.primary : AppColors.warning,
                              shape: BoxShape.circle,
                              border: Border.all(color: Colors.white, width: 3),
                              boxShadow: [
                                BoxShadow(
                                  color: Colors.black.withValues(alpha: 0.2),
                                  blurRadius: 6,
                                ),
                              ],
                            ),
                            child: const Icon(
                              Icons.child_care_rounded,
                              color: Colors.white,
                              size: 18,
                            ),
                          ),
                        ),
                      ],
                    ),
                    Align(
                      alignment: Alignment.bottomRight,
                      child: Container(
                        margin: const EdgeInsets.all(6),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 6,
                          vertical: 2,
                        ),
                        decoration: BoxDecoration(
                          color: Colors.white.withValues(alpha: 0.88),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: const Text(
                          '© OpenStreetMap contributors',
                          style: TextStyle(fontSize: 10, color: Colors.black87),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
