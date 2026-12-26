# SafeNest Backend

Child safety monitoring prototype backend (FastAPI + PostgreSQL + WebSocket + LightGBM/SHAP). Replays an uploaded 1 Hz wearable CSV like a live device for the Flutter parent app.

> **Medical Disclaimer**: Thresholds in [`config/safety_rules.yaml`](config/safety_rules.yaml) and [`config/age_defaults.yaml`](config/age_defaults.yaml) are **placeholder prototype values only** and must be reviewed and set by a qualified pediatric medical expert before any real-world use.

---

## 1. Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows (use cp on Linux/macOS)
```

Edit `.env` to set strong values for `JWT_SECRET_KEY`, `DEMO_ADMIN_PASSWORD`, and `DEMO_PARENT_PASSWORD`.

---

## 2. Generate Synthetic Data (12 children × 7 days @ 1 Hz)

```bash
python -m app.ml.generate_data --children 12 --days 7 --seed 42
```

Outputs (gitignored under `data/synthetic/`):
- `child_01.csv` … `child_12.csv` (1 row/sec, `label_source = "simulated"`)
- `demo_upload.csv` (1-hour demo slice covering Safe, Warning, band-not-worn, band-not-worn + geofence Emergency, fall Emergency, recovery)
- `metadata.json` (child profiles and safe zones)

---

## 3. Train & Evaluate ML Pipeline (Leave-One-Child-Out)

```bash
python -m app.ml.train_evaluate --data-dir data/synthetic --artifacts-dir artifacts
```

Outputs:
- `artifacts/safenest_bundle.joblib` (imputer, scaler, IsolationForest, LightGBM, RandomForest)
- `artifacts/evaluation_report.json` (per-class precision/recall, confusion matrix, false alarms/hour, detection delay)
- `artifacts/evaluation_summary.md`

---

## 4. Run the Server

### Local (bound to `0.0.0.0` so Flutter devices/emulators can connect)

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Docker Compose (PostgreSQL + FastAPI)

```bash
docker compose up --build
```

- API base URL: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/health`

---

## 5. Run Tests

Default (isolated temporary SQLite DB):

```bash
pytest -v
```

Against PostgreSQL:

```bash
# PowerShell
$env:TEST_DATABASE_URL="postgresql+psycopg://safenest:safenest_dev_password@localhost:5432/safenest_test"
pytest -v
```

---

## 6. API Overview

| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `POST` | `/auth/login` | public | Exchange email/password for HS256 JWT |
| `POST` | `/datasets/upload` | admin | Upload & validate 1 Hz CSV (type/size/schema checks) |
| `POST` | `/replay/start` | admin | Start or resume CSV replay |
| `POST` | `/replay/pause` | admin | Pause live replay |
| `POST` | `/replay/stop` | admin | Stop live replay |
| `POST` | `/replay/speed` | admin | Adjust playback speed multiplier |
| `GET` | `/replay/status` | admin | Current replay state & battery |
| `WS` | `/ws/live/{child_id}?token=<JWT>` | parent (owner) / admin | Live 1 Hz telemetry stream |
| `GET` | `/children/{id}` | owner / admin | Child profile + latest status |
| `GET` | `/children/{id}/baseline` | owner / admin | Personal median/MAD baselines |
| `GET` | `/children/{id}/trends` | owner / admin | Windowed vitals & risk history |
| `GET` | `/children/{id}/locations` | owner / admin | Location & geofence history |
| `DELETE` | `/children/{id}/data` | owner / admin | Delete readings, predictions, baselines, alerts, feedback, and child's uploaded CSVs (keeps profile, zones, contacts) |
| `CRUD` | `/zones` | owner / admin | Manage geofence safe zones |
| `CRUD` | `/contacts` | owner / admin | Manage emergency contacts |
| `GET` | `/alerts` | owner / admin | List alerts |
| `POST` | `/alerts/{id}/acknowledge` | owner / admin | Acknowledge alert (default note: `"I'm checking"`) |
| `POST` | `/alerts/{id}/feedback` | owner / admin | Submit `false_alarm` or `real` feedback |

### WebSocket Live Message Schema

```json
{
  "child_id": "child_01",
  "timestamp": "2026-12-20T15:00:05Z",
  "status": "Safe",
  "reason": "All vitals and location look normal for this activity.",
  "alert_id": null,
  "heart_rate": 85.4,
  "hr_usual_min": 64.0,
  "hr_usual_max": 108.0,
  "spo2": 98.4,
  "skin_temp": 36.32,
  "activity": "resting",
  "latitude": 12.9716,
  "longitude": 77.5946,
  "gps_valid": true,
  "sensor_contact": true,
  "battery": 99.8
}
```

When `sensor_contact` is `false`:
- `heart_rate`, `spo2`, `skin_temp` are `null`.
- Location and geofence rules stay active: an Emergency geofence event emits `"Emergency"` with an `alert_id`.
- Otherwise `status` is `"Warning"`, `reason` is `"Band not worn"`, and `alert_id` is `null` (never `"Safe"`).
