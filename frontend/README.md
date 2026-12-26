# SafeNest Frontend (Flutter Parent App)

Calm, accessible Flutter prototype for monitoring a child's safety from wearable sensor data. Designed for < 2 second status comprehension with Material 3 light & dark themes.

> **Safety Notice**: SafeNest assists parents and does not replace adult supervision. All call buttons (`Call guardian`, `Call 112`) are **mocked** and never place a real call.

## Architecture

Feature-first layout inside `lib/`:

- `core/` — `AppConfig` (single mock/API toggle), Material 3 light/dark `AppTheme` (Inter font), `go_router` routes, `StatusBadge`, `SafetyDisclaimer`, and bottom-nav `AppShell` with debug scenario selector
- `data/` — models (`LiveReading`, `SafeZone`, `AlertItem`, `ChildProfile`, `EmergencyContact`), single `SafeNestRepository` interface with `MockRepository` and `ApiRepository`, and Riverpod providers (including the 15 s Offline watchdog)
- `features/home/` — hero `StatusCard`, `VitalsGrid` (vs. "Usual for your child"), 10-min `fl_chart` HR chart with shaded usual range, activity/battery/connection strip, and `flutter_map` preview
- `features/emergency/` — full-screen urgent alert view with live/last-known map, mocked `Call guardian` & `Call 112`, `I'm checking`, and `False alarm`
- `features/map/` — live location, path history polyline, tap-to-add/edit/delete circular safe zones (OpenStreetMap with attribution)
- `features/alerts/` — day-grouped alerts, filter chips (`All`, `Emergency`, `Warning`, `Resolved`, `False alarm`), reason, acknowledge/resolved/false-alarm actions
- `features/profile/` — child profile, baseline learning progress bar, daily/weekly `fl_chart` trend charts, emergency contacts CRUD, dark mode & privacy toggles, delete monitoring data

## Switching Between Mock & FastAPI Backend

Edit a single line in [`lib/core/config/app_config.dart`](lib/core/config/app_config.dart):

```dart
static const bool useMockData = true; // false -> uses ApiRepository (FastAPI)
```

For Android emulator pointing at the local Docker Compose backend, set `apiBaseUrl = 'http://10.0.2.2:8000'` and `wsBaseUrl = 'ws://10.0.2.2:8000'`.

## Debug Mock Scenarios

Tap the tune/bug button on Home (mock mode only) to switch between all 6 scenarios:
1. Safe play
2. Warning near boundary
3. Emergency outside zone moving fast
4. Fall with no movement
5. Band removed (`sensor_contact: false` — vitals hidden)
6. Device offline (stops packets; triggers `Offline` state with last known time)

## Run & Test

```powershell
cd d:\SAFENEST\frontend
flutter pub get
flutter analyze
flutter test
flutter run -d chrome      # or -d windows / -d android
```
