import '../models/alert_item.dart';
import '../models/child_profile.dart';
import '../models/live_reading.dart';
import '../models/safe_zone.dart';

/// Single repository interface switchable via `AppConfig.useMockData`.
abstract class SafeNestRepository {
  /// Stream of 1 Hz live wearable messages for [childId].
  Stream<LiveReading> watchLive(String childId);

  /// Updates the active mock scenario (no-op for [ApiRepository]).
  void setScenario(MockScenario scenario);

  MockScenario get currentScenario;

  Future<ChildProfile> fetchProfile(String childId);

  Future<List<HrSample>> fetchRecentHr(String childId);

  Future<List<SafeZone>> fetchZones(String childId);
  Future<SafeZone> addZone(SafeZone zone);
  Future<SafeZone> updateZone(SafeZone zone);
  Future<void> deleteZone(String zoneId);

  Future<List<LocationSample>> fetchLocationHistory(String childId);

  Future<List<AlertItem>> fetchAlerts(String childId);
  Future<AlertItem> acknowledgeAlert(String alertId, {String note = "I'm checking"});
  Future<AlertItem> markAlertFeedback(
    String alertId, {
    required bool isFalseAlarm,
    String? childId,
  });

  Future<List<EmergencyContact>> fetchContacts(String childId);
  Future<EmergencyContact> addContact(EmergencyContact contact);
  Future<EmergencyContact> updateContact(EmergencyContact contact);
  Future<void> deleteContact(String contactId);

  Future<void> deleteChildData(String childId);

  void dispose();
}
