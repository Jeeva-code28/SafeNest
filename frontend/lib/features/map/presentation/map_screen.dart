import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:latlong2/latlong.dart';

import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/status_badge.dart';
import '../../../core/widgets/test_mode_banner.dart';
import '../../../data/models/live_reading.dart';
import '../../../data/models/safe_zone.dart';
import '../../../data/providers/app_providers.dart';
import '../../../data/providers/dataset_replay_provider.dart';

class MapScreen extends ConsumerStatefulWidget {
  const MapScreen({super.key});

  @override
  ConsumerState<MapScreen> createState() => _MapScreenState();
}

class _MapScreenState extends ConsumerState<MapScreen> {
  final _mapController = MapController();
  bool _showHistory = true;

  Future<void> _openZoneDialog({SafeZone? existing, LatLng? initialCenter}) async {
    final nameCtrl = TextEditingController(text: existing?.name ?? '');
    String zoneType = existing?.zoneType ?? 'safe';
    double radius = existing?.radiusMeters ?? 120.0;
    final center = existing != null
        ? LatLng(existing.latitude, existing.longitude)
        : (initialCenter ?? const LatLng(13.0001, 80.0001));

    final saved = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setLocal) => AlertDialog(
          title: Text(existing == null ? 'Add safe zone' : 'Edit safe zone'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  controller: nameCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Zone name',
                    hintText: 'e.g. Home, School, Tuition',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 14),
                DropdownButtonFormField<String>(
                  initialValue: zoneType,
                  decoration: const InputDecoration(
                    labelText: 'Zone type',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(value: 'home', child: Text('Home')),
                    DropdownMenuItem(value: 'school', child: Text('School')),
                    DropdownMenuItem(value: 'park', child: Text('Park')),
                    DropdownMenuItem(value: 'safe', child: Text('Other safe place')),
                    DropdownMenuItem(value: 'restricted', child: Text('Restricted area')),
                  ],
                  onChanged: (val) => setLocal(() => zoneType = val ?? 'safe'),
                ),
                const SizedBox(height: 16),
                Text(
                  'Radius: ${radius.round()} m',
                  style: Theme.of(ctx).textTheme.labelLarge,
                ),
                Slider(
                  min: 50,
                  max: 500,
                  divisions: 45,
                  value: radius.clamp(50, 500),
                  label: '${radius.round()} m',
                  onChanged: (v) => setLocal(() => radius = v),
                ),
                Text(
                  'Center: ${center.latitude.toStringAsFixed(4)}, ${center.longitude.toStringAsFixed(4)}',
                  style: Theme.of(ctx).textTheme.bodyMedium?.copyWith(fontSize: 12),
                ),
              ],
            ),
          ),
          actions: [
            if (existing != null)
              TextButton(
                onPressed: () async {
                  await ref.read(zonesProvider.notifier).remove(existing.id);
                  if (ctx.mounted) Navigator.of(ctx).pop(false);
                },
                style: TextButton.styleFrom(foregroundColor: AppColors.emergency),
                child: const Text('Delete'),
              ),
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(true),
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );

    if (saved == true && nameCtrl.text.trim().isNotEmpty) {
      final childId = ref.read(activeChildIdProvider);
      if (existing == null) {
        await ref.read(zonesProvider.notifier).add(
              SafeZone(
                id: '',
                childId: childId,
                name: nameCtrl.text.trim(),
                zoneType: zoneType,
                latitude: center.latitude,
                longitude: center.longitude,
                radiusMeters: radius,
              ),
            );
      } else {
        await ref.read(zonesProvider.notifier).update(
              existing.copyWith(
                name: nameCtrl.text.trim(),
                zoneType: zoneType,
                radiusMeters: radius,
              ),
            );
      }
    }
    nameCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final live = ref.watch(liveTelemetryProvider);
    final replay = ref.watch(datasetReplayProvider);
    final isTestMode =
        (live.latest?.isTest ?? false) || replay.activeStream != null;
    final zonesAsync = ref.watch(zonesProvider);
    final historyAsync = ref.watch(locationHistoryProvider);
    final zones = zonesAsync.valueOrNull ?? const <SafeZone>[];
    final history = historyAsync.valueOrNull ?? const [];

    final reading = live.latest;
    final gpsValid = (reading?.gpsValid ?? false) && !live.isOffline;
    final fallbackZone = zones.where((z) => z.active).isNotEmpty
        ? zones.firstWhere((z) => z.active)
        : null;
    final lat = (reading?.gpsValid == true
            ? reading?.latitude
            : live.lastValidLatitude) ??
        fallbackZone?.latitude ??
        13.0001;
    final lon = (reading?.gpsValid == true
            ? reading?.longitude
            : live.lastValidLongitude) ??
        fallbackZone?.longitude ??
        80.0001;
    final currentPoint = LatLng(lat, lon);

    final statusVisual =
        StatusVisual.forState(live.displayStatus, Theme.of(context).brightness);
    final historyPoints =
        history.map((p) => LatLng(p.latitude, p.longitude)).toList();

    return Scaffold(
      appBar: AppBar(
        title: const Text('Map & Safe Zones'),
        actions: [
          IconButton(
            tooltip: _showHistory ? 'Hide path history' : 'Show path history',
            constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
            onPressed: () => setState(() => _showHistory = !_showHistory),
            icon: Icon(
              _showHistory ? Icons.timeline_rounded : Icons.timeline_outlined,
            ),
          ),
          IconButton(
            tooltip: 'Center on child',
            constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
            onPressed: () => _mapController.move(currentPoint, 15.5),
            icon: const Icon(Icons.my_location_rounded),
          ),
        ],
      ),
      body: Column(
        children: [
          if (isTestMode)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 6),
              child: TestModeBanner(filename: replay.testDataBannerFilename),
            ),
          // Top status & GPS validity banner
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
            child: Row(
              children: [
                StatusBadge(status: live.displayStatus, compact: true),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    gpsValid
                        ? 'Live GPS · Tap map to add a safe zone'
                        : 'Last known location (GPS signal unavailable)',
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          fontSize: 12,
                          color: gpsValid
                              ? Theme.of(context).colorScheme.onSurfaceVariant
                              : AppColors.warning,
                          fontWeight: gpsValid ? FontWeight.w400 : FontWeight.w600,
                        ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
          ),
          // Map viewport
          Expanded(
            flex: 3,
            child: Stack(
              children: [
                FlutterMap(
                  mapController: _mapController,
                  options: MapOptions(
                    initialCenter: currentPoint,
                    initialZoom: 15.2,
                    onTap: (_, tappedPoint) =>
                        _openZoneDialog(initialCenter: tappedPoint),
                  ),
                  children: [
                    TileLayer(
                      urlTemplate:
                          'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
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
                            borderStrokeWidth: 2,
                          ),
                      ],
                    ),
                    if (_showHistory && historyPoints.length >= 2)
                      PolylineLayer(
                        polylines: [
                          Polyline(
                            points: [...historyPoints, currentPoint],
                            strokeWidth: 3.5,
                            color: AppColors.primary.withValues(alpha: 0.7),
                          ),
                        ],
                      ),
                    MarkerLayer(
                      markers: [
                        for (final z in zones)
                          Marker(
                            point: LatLng(z.latitude, z.longitude),
                            width: 110,
                            height: 36,
                            child: IgnorePointer(
                              child: Center(
                                child: Container(
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 8,
                                    vertical: 4,
                                  ),
                                  decoration: BoxDecoration(
                                    color: Colors.white.withValues(alpha: 0.92),
                                    borderRadius: BorderRadius.circular(8),
                                    border: Border.all(
                                      color: AppColors.primary.withValues(alpha: 0.4),
                                    ),
                                  ),
                                  child: Text(
                                    z.name,
                                    style: const TextStyle(
                                      fontSize: 11,
                                      fontWeight: FontWeight.w700,
                                      color: AppColors.primary,
                                    ),
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                              ),
                            ),
                          ),
                        Marker(
                          point: currentPoint,
                          width: 44,
                          height: 44,
                          child: Container(
                            decoration: BoxDecoration(
                              color: live.displayStatus == DisplayStatus.safe
                                  ? (gpsValid ? AppColors.primary : AppColors.warning)
                                  : statusVisual.color,
                              shape: BoxShape.circle,
                              border: Border.all(color: Colors.white, width: 3.5),
                              boxShadow: [
                                BoxShadow(
                                  color: Colors.black.withValues(alpha: 0.25),
                                  blurRadius: 8,
                                ),
                              ],
                            ),
                            child: const Icon(
                              Icons.child_care_rounded,
                              color: Colors.white,
                              size: 22,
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
                if (!gpsValid)
                  Positioned(
                    top: 12,
                    left: 12,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 6,
                      ),
                      decoration: BoxDecoration(
                        color: AppColors.warning,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.gps_off_rounded, color: Colors.white, size: 15),
                          SizedBox(width: 6),
                          Text(
                            'Last known location',
                            style: TextStyle(
                              color: Colors.white,
                              fontWeight: FontWeight.w700,
                              fontSize: 12,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
          // Safe zones list
          Expanded(
            flex: 2,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 90),
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Safe zones (${zones.length})',
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                    ),
                    FilledButton.tonalIcon(
                      onPressed: () => _openZoneDialog(initialCenter: currentPoint),
                      icon: const Icon(Icons.add_location_alt_rounded, size: 18),
                      label: const Text('Add zone'),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                if (zones.isEmpty)
                  const Card(
                    child: Padding(
                      padding: EdgeInsets.all(16),
                      child: Text(
                        'No safe zones yet. Tap on the map or use "Add zone" to create one.',
                      ),
                    ),
                  ),
                for (final z in zones) ...[
                  Card(
                    child: ListTile(
                      minVerticalPadding: 10,
                      leading: CircleAvatar(
                        backgroundColor: Theme.of(context).colorScheme.primaryContainer,
                        child: Icon(
                          _zoneIcon(z.zoneType),
                          color: Theme.of(context).colorScheme.primary,
                        ),
                      ),
                      title: Text(
                        z.name,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                      subtitle: Text(
                        '${z.radiusMeters.round()} m radius · ${z.zoneType.toUpperCase()}',
                      ),
                      trailing: IconButton(
                        tooltip: 'Edit zone',
                        constraints: const BoxConstraints(minWidth: 48, minHeight: 48),
                        onPressed: () => _openZoneDialog(existing: z),
                        icon: const Icon(Icons.edit_outlined),
                      ),
                      onTap: () =>
                          _mapController.move(LatLng(z.latitude, z.longitude), 16.0),
                    ),
                  ),
                  const SizedBox(height: 8),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  IconData _zoneIcon(String type) => switch (type) {
        'home' => Icons.home_rounded,
        'school' => Icons.school_rounded,
        'park' => Icons.park_rounded,
        'restricted' => Icons.block_rounded,
        _ => Icons.shield_rounded,
      };
}
