<div align="center">

# SafeNest

**Real-time child safety monitoring powered by Hybrid ML, deterministic safety rules, Firebase Auth, and a calm Flutter parent app.**

[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Flutter](https://img.shields.io/badge/Flutter-3.41-02569B?logo=flutter&logoColor=white)](https://flutter.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Firebase Auth](https://img.shields.io/badge/Firebase-Auth-FFCA28?logo=firebase&logoColor=black)](https://firebase.google.com/)
[![LightGBM](https://img.shields.io/badge/ML-LightGBM%20%2B%20SHAP-2E7D32)](https://lightgbm.readthedocs.io/)
[![Docker](https://img.shields.io/badge/Docker-Compose%20%2B%20Caddy%20HTTPS-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Tests](https://img.shields.io/badge/Tests-55%2F55%20Passing-brightgreen)](#testing--verification)

*Designed for **< 2 second** parent status comprehension — with safety-first fail-safes, verified contacts, and zero silent fallbacks.*

</div>

> **Medical & Safety Disclaimer**: SafeNest is a prototype designed to assist parents and **does not replace adult supervision**. All physiological thresholds in [`backend/config/safety_rules.yaml`](backend/config/safety_rules.yaml) and [`backend/config/age_defaults.yaml`](backend/config/age_defaults.yaml) are placeholders that must be reviewed by a qualified pediatric medical expert before any real-world deployment.

---

## Highlights

- **Fail-safe monitoring rules** — Never shows `"Safe"` when the band is removed (`sensor_contact: false` hides vitals while keeping geofence alerts active) or when telemetry stops (`>15s` automatically flips to **`Offline`** with last-known time).
- **Hybrid ML + deterministic rules** — Combines causal per-child median/MAD baselines, **IsolationForest**, **LightGBM**, **SHAP** plain-English explanations, and hard pediatric/geofence safety overrides.
- **Production-style Auth & RBAC** — Google Sign-In via **Firebase Authentication** (Android & Web) verified by **`firebase-admin`** (`check_revoked=True`) on **every** HTTP request and WebSocket connection. Roles are assigned **strictly server-side** (`ADMIN_EMAIL_ALLOWLIST` → `admin`, everyone else → `parent`), with full account deletion (`DELETE /auth/me`).
- **Server-enforced Onboarding (first login only)** — `Google Sign-In → Parent phone (E.164) → OTP → Child profile → Guardians (E.164 + OTP each) → Home`, validated with `phonenumbers`, expiry, attempt lockouts, and hourly send rate limits.
- **Idempotent Emergency Alerts & Backup** — Dispatches **at most one SMS per alert per verified recipient** (`UniqueConstraint`), includes child name, reason, UTC time, and clickable Google Maps link, retries with exponential backoff, logs delivery status in PostgreSQL, and **automatically falls back to Telegram** if SMS fails.
- **Safe Calling (`tel:` links only)** — Uses `url_launcher` to open the phone dialer (**never auto-dials**). Police (`112`) always requires an explicit confirmation dialog.
- **Immutable Server-Enforced Test Mode** — All CSV replay sessions unconditionally force `is_test = True` (clients cannot switch it off). Every SMS/Telegram starts with **`[TEST] `**, a persistent **`TEST MODE`** banner appears across Home, Map, Alerts, and Emergency, and the Police button dials `TEST_PHONE_NUMBER` (or blocks real `112` when unset).
- **Release-Ready Admin Tools** — Admin-only CSV upload (web-safe byte streaming with progress bar, validation summary, and Play/Pause/Stop/Speed replay controls) works in **both debug and release builds**, strictly protected by `require_admin`.

---

## System Architecture

```mermaid
flowchart LR
    CSV["Admin CSV Upload<br/>(1 Hz Wearable Data)"] --> API["FastAPI Backend<br/>+ Firebase Admin Auth"]
    API --> Replay["Replay Service<br/>(Forced TEST MODE)"]
    Replay --> ML["Hybrid Engine<br/>Causal Baseline · LightGBM<br/>IsolationForest · SHAP · Rules"]
    ML --> DB[("PostgreSQL 16<br/>+ Alembic Migrations")]
    ML --> WS["WebSocket Stream<br/>/ws/live/{child_id}"]
    ML --> Dispatch["Alert Dispatcher<br/>(Idempotent · Retries)"]
    Dispatch --> SMS["Twilio SMS<br/>(SmsProvider)"]
    Dispatch -. "On SMS failure" .-> TG["Telegram Bot Backup"]
    WS --> App["Flutter App<br/>(Android & Web)"]
    API <--> App
    Caddy["Caddy Reverse Proxy<br/>(Auto HTTPS / WSS)"] --> API
```

---

## Model Evaluation (Holdout Check)

Evaluated on a single-child synthetic holdout dataset (`120,960` raw 1 Hz rows → `24,187` labeled windows → `24,103` worn windows scored; see [`backend/artifacts/test_summary.md`](backend/artifacts/test_summary.md)):

| Metric / Class | Support | Precision | Recall | F1 Score |
| --- | ---: | ---: | ---: | ---: |
| **Safe** | 23,853 | 0.999 | 0.984 | 0.991 |
| **Warning** | 178 | 0.309 | 0.843 | 0.452 |
| **Emergency** | 72 | 0.612 | **0.986** | 0.755 |
| **Overall** | 24,103 | — | — | **Acc: 98.31% · Macro F1: 0.733** |

*Emergency recall caught **71 of 72** events (`1` missed). Note: this holdout covers a single strongly imbalanced synthetic child — it is a verification check, not proof of generalization to unseen real-world children.*

<p align="center">
  <img src="backend/artifacts/test_confusion_matrix.svg" alt="Test Confusion Matrix" width="46%" />
  <img src="backend/artifacts/test_class_metrics.svg" alt="Per-Class Metrics" width="46%" />
</p>

---

## Key Features

### Flutter Parent App (`frontend/`)
- **Home** — Hero status card (icon + color + plain-English reason), activity/battery/band strip, vitals vs. *"Usual for your child"*, 10-minute HR chart with shaded usual band, map preview, and persistent `TEST MODE` banner when replaying.
- **Map & Safe Zones** — Live location, path history polyline, OpenStreetMap tiles with attribution, tap-to-add/edit/delete circular safe zones.
- **Alerts** — Day-grouped alert feed with severity/state filters, `SMS sent` / `SMS failed · Telegram sent` delivery badges, `TEST` pills, `"I'm checking"`, `Resolved`, and `False alarm` feedback actions.
- **Emergency** — Full-screen urgent takeover with live/last-known map, `tel:` guardian dialer, Police `112` confirmation dialog (overridden by `TEST_PHONE_NUMBER` in Test Mode), and response controls.
- **Onboarding** — 3-step first-login wizard with E.164 phone validation and OTP verification for both parent and guardians.
- **Profile & Settings** — Baseline learning progress, daily/weekly HR trends, verified emergency contacts CRUD, dark mode, privacy toggles, delete monitoring data, sign out, and permanent account deletion.
- **Admin Upload Sheet** — Role-gated (`user.role == 'admin'`) in both debug and release builds; reads raw bytes via `file_picker` for full Flutter Web compatibility, shows upload progress and validation summary, and controls Play / Pause / Stop / Speed live.

### FastAPI Backend (`backend/`)
- SQLAlchemy 2.0 + PostgreSQL 16 + **Alembic migrations** (`0001`–`0004`)
- Firebase Admin JWT verification with revocation check on HTTP & WebSocket
- Pluggable `OtpProvider` (`TwilioVerifyOtpProvider` / `MockOtpProvider`) and `SmsProvider` (`TwilioSmsProvider` / `MockSmsProvider`) + `TelegramNotifier` backup
- Restricted CORS configured to explicit origin(s) via `CORS_ORIGINS`
- Caddy reverse proxy (`--profile https`) for automatic TLS/WSS termination

---

## API Overview

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Health check |
| `GET` | `/config/client` | User | Non-secret client config (`test_phone_number`) |
| `GET` | `/auth/me` | Firebase | Auto-provision user & return server-assigned role |
| `DELETE` | `/auth/me` | Firebase | Delete owned data, DB user & Firebase Auth user |
| `GET` | `/onboarding/status` | Firebase | Onboarding progress summary |
| `POST` | `/onboarding/phone/{send-otp,verify-otp}` | Firebase | Verify parent E.164 phone via OTP |
| `POST` | `/onboarding/child` | Firebase | Create child profile (seeds age baselines) |
| `POST` | `/onboarding/guardians/{send-otp,verify-and-add}` | Firebase | OTP-verify and save emergency guardian |
| `POST` | `/onboarding/complete` | Firebase | Complete onboarding (server-verified guards) |
| `POST` | `/datasets/upload` | **Admin** | Upload & validate 1 Hz CSV (`text/csv`) |
| `GET` / `POST` | `/replay/{status,start,pause,stop,speed}` | **Admin** | Control CSV replay (always forced `is_test=True`) |
| `WS` | `/ws/live/{child_id}?token=<ID_TOKEN>` | Owner / Admin | Live 1 Hz telemetry stream |
| `GET` / `DELETE` | `/children/{id}`, `/baseline`, `/trends`, `/locations`, `/data` | Owner / Admin | Child telemetry, baselines & data deletion |
| `CRUD` | `/zones`, `/contacts` | Owner / Admin | Geofence safe zones & emergency contacts |
| `GET` / `POST` | `/alerts`, `/{id}/acknowledge`, `/{id}/feedback` | Owner / Admin | Alert history, delivery statuses & feedback |

---

## Project Structure

```text
SAFENEST/
├── backend/
│   ├── alembic/              # Migrations 0001..0004 (Auth, Onboarding, Deliveries, Test Mode)
│   ├── app/
│   │   ├── api/              # FastAPI routers (auth, onboarding, datasets, replay, ws, ...)
│   │   ├── core/             # Config, DB engine, Firebase Admin verifier
│   │   ├── ml/               # Feature extraction, baseline tracker, LightGBM/IF, SHAP, validator
│   │   ├── models/           # SQLAlchemy 2.0 ORM entities
│   │   ├── schemas/          # Pydantic v2 request/response contracts
│   │   └── services/         # Replay engine, OTP, SMS/Telegram notifications, alerts, safety rules
│   ├── artifacts/            # Evaluation summaries & SVG charts (*.joblib gitignored)
│   ├── config/               # age_defaults.yaml & safety_rules.yaml
│   ├── scripts/              # send_test_sms.py & send_test_telegram.py smoke tests
│   ├── tests/                # 29 automated pytest tests (mocked Firebase/OTP/SMS/Telegram)
│   ├── Caddyfile             # HTTPS/WSS reverse proxy config
│   ├── Dockerfile
│   └── docker-compose.yml    # PostgreSQL 16 + FastAPI + optional Caddy (--profile https)
└── frontend/
    ├── android/              # Android config, tel: intent query & key.properties signing hook
    ├── lib/
    │   ├── core/             # AppConfig, theme, router, call launcher, TEST MODE banner
    │   ├── data/             # Models, Mock/Api repositories, Riverpod providers
    │   └── features/         # Auth, Onboarding, Home, Map, Alerts, Emergency, Profile
    ├── test/                 # 26 Flutter unit & widget tests
    └── web/
```

---

## Quick Start

### 1. Prerequisites
- **Firebase project** with **Google Sign-In** enabled:
  - Save Android config at `frontend/android/app/google-services.json` *(gitignored)*.
  - Copy `frontend/lib/firebase_options.example.dart` → `frontend/lib/firebase_options.dart` and fill in Web/Android identifiers *(gitignored; or run `flutterfire configure`)*.
  - Save the backend Admin private key JSON at `backend/secrets/firebase-service-account.json` *(gitignored and excluded from Docker builds)*.
- **Docker Desktop** (for PostgreSQL 16 + FastAPI + optional Caddy HTTPS) and **Flutter 3.41+**.

### 2. Configure `backend/.env`
```powershell
cd backend
copy .env.example .env
```

| Variable | Description |
| --- | --- |
| `DATABASE_URL` / `POSTGRES_*` | PostgreSQL connection & credentials |
| `FIREBASE_CREDENTIALS_PATH` | Path to service account JSON (`secrets/firebase-service-account.json`) |
| `ADMIN_EMAIL_ALLOWLIST` | Comma-separated emails granted server-side `"admin"` role |
| `CORS_ORIGINS` | Allowed web origin(s), e.g. `http://localhost:8080,http://127.0.0.1:8080` |
| `OTP_PROVIDER` | `mock` (dev/tests, code `123456`) or `twilio_verify` |
| `SMS_PROVIDER` | `mock` (dev/tests) or `twilio` |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` | Twilio Live credentials |
| `TWILIO_FROM_NUMBER` / `TWILIO_VERIFY_SERVICE_SID` | Twilio sender number & Verify Service SID (`VA...`) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Free backup alert channel when SMS fails |
| `TEST_PHONE_NUMBER` | Verified E.164 number dialed instead of real `112` during Test Mode |
| `API_DOMAIN` | Domain for Caddy HTTPS (`localhost` or `api.yourdomain.com`) |

### 3. Run the Backend
```powershell
# Local HTTP (http://localhost:8000) — runs Alembic migrations automatically
cd backend
docker compose up -d --build

# Production HTTPS/WSS (https://<API_DOMAIN>)
docker compose --profile https up -d --build
```

### 4. Run the Flutter App
```powershell
# Web (live mode)
cd frontend
flutter pub get
flutter run -d chrome --web-port=8080 --dart-define=USE_MOCK_DATA=false

# Release Android APK (uses gitignored android/key.properties if present)
flutter build apk --release --dart-define=USE_MOCK_DATA=false --dart-define=API_BASE_URL=https://<API_DOMAIN>
```

> **Android Google Sign-In**: Register your debug/release keystore **SHA-1 & SHA-256** fingerprints in Firebase Console → Project Settings → Android app.

---

## Testing & Verification

All automated tests mock Firebase Admin, OTP, SMS, and Telegram (zero real SMS sent):

```powershell
# Backend (29/29 passing)
cd backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend (analyzer clean, 26/26 passing)
cd frontend
flutter analyze
flutter test
```

### Manual One-Shot Alert Smoke Tests
```powershell
cd backend
# Real Telegram [TEST] alert with Google Maps link (free)
.\.venv\Scripts\python.exe scripts\send_test_telegram.py

# Real Twilio [TEST] SMS (requires upgraded Twilio account + verified TEST_PHONE_NUMBER)
.\.venv\Scripts\python.exe scripts\send_test_sms.py
```

---

## License

Prototype developed by [Jeeva-code28](https://github.com/Jeeva-code28). Add a `LICENSE` file if you plan to distribute publicly.
