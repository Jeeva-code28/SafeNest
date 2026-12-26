from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.api.auth import get_firebase_user_deleter
from app.api.deps import get_token_verifier
from app.core.config import get_settings
from app.core.database import get_db, get_session_factory
from app.core.firebase_auth import FirebaseAuthError
from app.main import app
from app.models import Alert, AlertFeedback, Baseline, Child, Contact, Dataset, SensorReading, User, WindowPrediction, Zone
from app.services.replay_service import ReplayService, ws_manager
from app.services.seed import seed_demo_accounts


EXPECTED_LIVE_FIELDS = {
    "child_id",
    "timestamp",
    "status",
    "reason",
    "alert_id",
    "heart_rate",
    "hr_usual_min",
    "hr_usual_max",
    "spo2",
    "skin_temp",
    "activity",
    "latitude",
    "longitude",
    "gps_valid",
    "sensor_contact",
    "battery",
    "is_test",
    "test_phone_number",
}


def _make_sample_csv(child_id: str = "child_01", rows: int = 40) -> bytes:
    header = (
        "child_id,timestamp,age,heart_rate,spo2,skin_temp,acc_mean,acc_std,"
        "acc_max,jerk_max,gyro_mean,latitude,longitude,gps_valid,activity,"
        "sensor_contact,label,label_source\n"
    )
    t0 = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
    lines = [header]
    for i in range(rows):
        ts = (t0 + timedelta(seconds=i)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(
            f"{child_id},{ts},7,86.0,98.4,36.35,0.20,0.08,0.65,0.50,0.15,"
            f"12.971600,77.594600,1,resting,1,Safe,simulated\n"
        )
    return "".join(lines).encode("utf-8")


@pytest.fixture()
def api_env(db_engine, tmp_path: Path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    syn_dir = tmp_path / "synthetic"
    art_dir = tmp_path / "artifacts"
    upload_dir.mkdir(parents=True, exist_ok=True)
    syn_dir.mkdir(parents=True, exist_ok=True)
    art_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("JWT_SECRET_KEY", "api-test-secret-key-at-least-32-chars")
    monkeypatch.setenv("ADMIN_EMAIL_ALLOWLIST", "admin@test.local")
    monkeypatch.setenv("DEMO_ADMIN_EMAIL", "admin@test.local")
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "AdminPass!123")
    monkeypatch.setenv("DEMO_PARENT_EMAIL", "parent@test.local")
    monkeypatch.setenv("DEMO_PARENT_PASSWORD", "ParentPass!123")
    monkeypatch.setenv("DEMO_CHILD_ID", "child_01")
    monkeypatch.setenv("DEMO_CHILD_NAME", "Aarav")
    monkeypatch.setenv("DEMO_CHILD_AGE", "7")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("SYNTHETIC_DATA_DIR", str(syn_dir))
    monkeypatch.setenv("ARTIFACTS_DIR", str(art_dir))
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    get_settings.cache_clear()

    fake_tokens = {
        "tok_admin": {"uid": "uid_admin", "email": "admin@test.local", "email_verified": True, "name": "Test Admin"},
        "tok_parent": {"uid": "uid_parent", "email": "parent@test.local", "email_verified": True, "name": "Test Parent"},
        "tok_other": {"uid": "uid_other", "email": "other@test.local", "email_verified": True, "name": "Other Parent"},
    }

    def _fake_verify(token: str) -> dict:
        if token in fake_tokens:
            return dict(fake_tokens[token])
        raise FirebaseAuthError("Invalid or expired Firebase ID token.")

    testing_session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    # Override DB dependency, Firebase verifier, and ws session factory
    def _override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_token_verifier] = lambda: _fake_verify
    app.dependency_overrides[get_firebase_user_deleter] = lambda: (lambda _uid: None)
    monkeypatch.setattr("app.api.ws.verify_firebase_id_token", _fake_verify)
    monkeypatch.setattr("app.api.ws.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.services.replay_service.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.init_db", lambda: None)

    # Reset singleton replay service dirs/settings
    from app.services import replay_service as rs_mod
    rs_mod.replay_service.settings = get_settings()

    # Seed demo accounts + a second parent/child for ownership tests
    db = testing_session()
    try:
        seed_demo_accounts(db)
        other_parent = User(
            firebase_uid="uid_other",
            email="other@test.local",
            password_hash=None,
            full_name="Other Parent",
            role="parent",
        )
        db.add(other_parent)
        db.flush()
        other_child = Child(
            id="child_02",
            owner_id=other_parent.id,
            name="Maya",
            age=3,
            age_group="toddler",
        )
        db.add(other_child)
        db.commit()
    finally:
        db.close()

    with TestClient(app) as client:
        yield client, testing_session, upload_dir

    app.dependency_overrides.clear()


def _login(_client: TestClient, email: str, _password: str) -> str:
    return {
        "admin@test.local": "tok_admin",
        "parent@test.local": "tok_parent",
        "other@test.local": "tok_other",
    }[email]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_health_and_auth_login(api_env):
    client, _, _ = api_env
    assert client.get("/health").status_code == 200

    # Password login removed; unauthenticated / invalid token returns 401
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers=_auth("bad_tok")).status_code == 401

    res = client.get("/auth/me", headers=_auth("tok_parent"))
    assert res.status_code == 200
    body = res.json()
    assert body["role"] == "parent"
    assert body["firebase_uid"] == "uid_parent"
    assert "child_01" in body["child_ids"]

    admin_res = client.get("/auth/me", headers=_auth("tok_admin"))
    assert admin_res.status_code == 200
    assert admin_res.json()["role"] == "admin"


def test_rbac_and_ownership_checks(api_env):
    client, _, _ = api_env
    parent_tok = _login(client, "parent@test.local", "ParentPass!123")
    other_tok = _login(client, "other@test.local", "OtherPass!123")

    # Unauthenticated blocked
    assert client.get("/children/child_01").status_code == 401

    # Parent cannot upload or control replay
    csv_bytes = _make_sample_csv()
    up = client.post(
        "/datasets/upload",
        headers=_auth(parent_tok),
        files={"file": ("demo.csv", io.BytesIO(csv_bytes), "text/csv")},
    )
    assert up.status_code == 403
    assert client.post("/replay/start", headers=_auth(parent_tok)).status_code == 403
    assert client.post("/replay/pause", headers=_auth(parent_tok)).status_code == 403
    assert client.post("/replay/stop", headers=_auth(parent_tok)).status_code == 403
    assert client.post("/replay/speed", headers=_auth(parent_tok), json={"speed": 5}).status_code == 403

    # Parent cannot read/delete another child
    assert client.get("/children/child_02", headers=_auth(parent_tok)).status_code == 403
    assert client.get("/children/child_02/baseline", headers=_auth(parent_tok)).status_code == 403
    assert client.get("/children/child_02/trends", headers=_auth(parent_tok)).status_code == 403
    assert client.get("/children/child_02/locations", headers=_auth(parent_tok)).status_code == 403
    assert client.delete("/children/child_02/data", headers=_auth(parent_tok)).status_code == 403

    # Other parent cannot access child_01
    assert client.get("/children/child_01", headers=_auth(other_tok)).status_code == 403


def test_upload_validation_and_zones_contacts_crud(api_env):
    client, _, _ = api_env
    admin_tok = _login(client, "admin@test.local", "AdminPass!123")
    parent_tok = _login(client, "parent@test.local", "ParentPass!123")

    # Wrong extension rejected
    r_bad_ext = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("bad.txt", io.BytesIO(b"a,b,c\n1,2,3\n"), "text/plain")},
    )
    assert r_bad_ext.status_code == 400

    # Missing required columns rejected
    r_bad_cols = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("bad.csv", io.BytesIO(b"child_id,timestamp\nc1,2026-12-20T00:00:00Z\n"), "text/csv")},
    )
    assert r_bad_cols.status_code == 400

    # Oversized upload rejected (> 1 MB in test config)
    big_payload = b"x" * (1024 * 1024 + 1024)
    r_big = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("big.csv", io.BytesIO(big_payload), "text/csv")},
    )
    assert r_big.status_code == 413

    # Valid CSV accepted
    r_ok = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("child_01_demo.csv", io.BytesIO(_make_sample_csv()), "text/csv")},
    )
    assert r_ok.status_code == 201, r_ok.text
    assert r_ok.json()["row_count"] == 40
    assert r_ok.json()["validation_summary"]["valid_rows"] == 40

    # Zones CRUD (parent owns child_01)
    z_create = client.post(
        "/zones",
        headers=_auth(parent_tok),
        json={
            "child_id": "child_01",
            "name": "Grandma House",
            "zone_type": "safe",
            "latitude": 12.972,
            "longitude": 77.595,
            "radius_meters": 100.0,
        },
    )
    assert z_create.status_code == 201
    zid = z_create.json()["id"]
    assert len(client.get("/zones", headers=_auth(parent_tok)).json()) >= 1
    assert client.patch(f"/zones/{zid}", headers=_auth(parent_tok), json={"radius_meters": 140.0}).json()["radius_meters"] == 140.0
    assert client.delete(f"/zones/{zid}", headers=_auth(parent_tok)).status_code == 204

    # Contacts CRUD
    c_create = client.post(
        "/contacts",
        headers=_auth(parent_tok),
        json={
            "child_id": "child_01",
            "name": "Dad",
            "relationship": "Father",
            "phone": "+919999988888",
            "priority": 2,
        },
    )
    assert c_create.status_code == 201
    cid = c_create.json()["id"]
    assert client.patch(f"/contacts/{cid}", headers=_auth(parent_tok), json={"priority": 1}).json()["priority"] == 1
    assert client.delete(f"/contacts/{cid}", headers=_auth(parent_tok)).status_code == 204


def test_band_not_worn_geofence_battery_alerts_and_delete_data(api_env):
    client, testing_session, upload_dir = api_env
    admin_tok = _login(client, "admin@test.local", "AdminPass!123")
    parent_tok = _login(client, "parent@test.local", "ParentPass!123")

    # Upload a dataset for child_01 (we will test deletion of this stored file too)
    up = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("child_01_only.csv", io.BytesIO(_make_sample_csv("child_01", 35)), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    db = testing_session()
    try:
        ds = db.query(Dataset).filter(Dataset.id == ds_id).first()
        assert ds is not None and Path(ds.storage_path).exists()
        stored_file_path = Path(ds.storage_path)

        svc = ReplayService(ws_manager)
        t0 = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
        start_battery = svc.battery_level

        # 1) Feed 5 Safe rows
        for i in range(5):
            msg = svc.process_single_row(
                db,
                {
                    "child_id": "child_01",
                    "timestamp": t0 + timedelta(seconds=i),
                    "age": 7,
                    "heart_rate": 85.0,
                    "spo2": 98.5,
                    "skin_temp": 36.3,
                    "acc_mean": 0.2,
                    "acc_std": 0.08,
                    "acc_max": 0.6,
                    "jerk_max": 0.5,
                    "gyro_mean": 0.15,
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "gps_valid": True,
                    "activity": "resting",
                    "sensor_contact": True,
                    "is_valid": True,
                    "quality_flags": [],
                    "label": "Safe",
                    "label_source": "simulated",
                },
                dataset_id=ds_id,
            )
            svc.current_index += 1
        assert set(msg.keys()) == EXPECTED_LIVE_FIELDS
        assert msg["status"] == "Safe"
        assert svc.battery_level < start_battery

        # 2) Band NOT worn inside safe zone -> Warning, vitals null, alert_id null (never Safe!)
        for i in range(5, 36):
            msg_bnw = svc.process_single_row(
                db,
                {
                    "child_id": "child_01",
                    "timestamp": t0 + timedelta(seconds=i),
                    "age": 7,
                    "heart_rate": 190.0,  # must be suppressed!
                    "spo2": 80.0,         # must be suppressed!
                    "skin_temp": 40.0,    # must be suppressed!
                    "acc_mean": 0.05,
                    "acc_std": 0.01,
                    "acc_max": 0.15,
                    "jerk_max": 0.1,
                    "gyro_mean": 0.02,
                    "latitude": 12.9716,
                    "longitude": 77.5946,
                    "gps_valid": True,
                    "activity": "resting",
                    "sensor_contact": False,
                    "is_valid": False,
                    "quality_flags": ["band_not_worn"],
                    "label": "Warning",
                    "label_source": "simulated",
                },
                dataset_id=ds_id,
            )
            svc.current_index += 1
        assert msg_bnw["status"] == "Warning"
        assert msg_bnw["reason"] == "Band not worn"
        assert msg_bnw["alert_id"] is None
        assert msg_bnw["heart_rate"] is None
        assert msg_bnw["spo2"] is None
        assert msg_bnw["skin_temp"] is None

        # 3) Band NOT worn + far geofence breach -> Emergency + immediate alert!
        for i in range(36, 42):
            msg_em = svc.process_single_row(
                db,
                {
                    "child_id": "child_01",
                    "timestamp": t0 + timedelta(seconds=i),
                    "age": 7,
                    "heart_rate": None,
                    "spo2": None,
                    "skin_temp": None,
                    "acc_mean": 0.05,
                    "acc_std": 0.01,
                    "acc_max": 0.15,
                    "jerk_max": 0.1,
                    "gyro_mean": 0.02,
                    "latitude": 12.9810,  # > 1 km outside Home
                    "longitude": 77.6040,
                    "gps_valid": True,
                    "activity": "resting",
                    "sensor_contact": False,
                    "is_valid": False,
                    "quality_flags": ["band_not_worn"],
                    "label": "Emergency",
                    "label_source": "simulated",
                },
                dataset_id=ds_id,
            )
            svc.current_index += 1
        assert msg_em["status"] == "Emergency"
        assert msg_em["alert_id"] is not None
        assert msg_em["battery"] < start_battery
        assert msg_em["heart_rate"] is None
        assert msg_em["spo2"] is None
        assert msg_em["skin_temp"] is None
        em_alert_id = msg_em["alert_id"]
    finally:
        db.close()

    # Check child, baseline, trends, locations
    assert client.get("/children/child_01", headers=_auth(parent_tok)).status_code == 200
    assert len(client.get("/children/child_01/baseline", headers=_auth(parent_tok)).json()) > 0
    assert len(client.get("/children/child_01/trends", headers=_auth(parent_tok)).json()) > 0
    assert len(client.get("/children/child_01/locations", headers=_auth(parent_tok)).json()) > 0

    # Check alerts, acknowledge, feedback
    alerts = client.get("/alerts", headers=_auth(parent_tok)).json()
    assert len(alerts) >= 1
    ack = client.post(f"/alerts/{em_alert_id}/acknowledge", headers=_auth(parent_tok), json={"note": "I'm checking"})
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
    assert ack.json()["acknowledge_note"] == "I'm checking"

    fb = client.post(
        f"/alerts/{em_alert_id}/feedback",
        headers=_auth(parent_tok),
        json={"label": "real", "comment": "Confirmed child wandered"},
    )
    assert fb.status_code == 200
    assert fb.json()["label"] == "real"

    # DELETE /children/child_01/data wipes monitoring + uploaded files, keeps profile/zones/contacts
    del_res = client.delete("/children/child_01/data", headers=_auth(parent_tok))
    assert del_res.status_code == 200
    summary = del_res.json()
    assert summary["deleted_sensor_readings"] > 0
    assert summary["deleted_window_predictions"] > 0
    assert summary["deleted_baselines"] > 0
    assert summary["deleted_alerts"] >= 1
    assert summary["deleted_alert_feedback"] == 1
    assert summary["deleted_dataset_files"] == 1
    assert not stored_file_path.exists()

    # Verify profile, zones, contacts are preserved
    db = testing_session()
    try:
        assert db.query(Child).filter(Child.id == "child_01").count() == 1
        assert db.query(Zone).filter(Zone.child_id == "child_01").count() >= 1
        assert db.query(Contact).filter(Contact.child_id == "child_01").count() >= 1
        assert db.query(SensorReading).filter(SensorReading.child_id == "child_01").count() == 0
        assert db.query(WindowPrediction).filter(WindowPrediction.child_id == "child_01").count() == 0
        assert db.query(Baseline).filter(Baseline.child_id == "child_01").count() == 0
        assert db.query(Alert).filter(Alert.child_id == "child_01").count() == 0
        assert db.query(AlertFeedback).count() == 0
    finally:
        db.close()


def test_websocket_auth_and_replay_controls(api_env):
    client, _, _ = api_env
    admin_tok = _login(client, "admin@test.local", "AdminPass!123")
    parent_tok = _login(client, "parent@test.local", "ParentPass!123")
    other_tok = _login(client, "other@test.local", "OtherPass!123")

    # Missing token rejected
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/live/child_01"):
            pass
    assert exc_info.value.code == 4401

    # Wrong parent rejected (ownership check)
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/ws/live/child_01?token={other_tok}"):
            pass
    assert exc_info.value.code == 4403

    # Upload fast replay CSV and stream over WS
    up = client.post(
        "/datasets/upload",
        headers=_auth(admin_tok),
        files={"file": ("ws_demo.csv", io.BytesIO(_make_sample_csv("child_01", 10)), "text/csv")},
    )
    ds_id = up.json()["id"]

    with client.websocket_connect(f"/ws/live/child_01?token={parent_tok}") as ws:
        start_res = client.post(
            "/replay/start",
            headers=_auth(admin_tok),
            json={"dataset_id": ds_id, "child_id": "child_01", "speed": 100.0},
        )
        assert start_res.status_code == 200
        assert start_res.json()["state"] == "running"

        msg = ws.receive_json()
        assert set(msg.keys()) == EXPECTED_LIVE_FIELDS
        assert msg["child_id"] == "child_01"
        assert msg["status"] in {"Safe", "Warning", "Emergency"}

        assert client.post("/replay/speed", headers=_auth(admin_tok), json={"speed": 60.0}).json()["speed"] == 60.0
        assert client.post("/replay/pause", headers=_auth(admin_tok)).json()["state"] == "paused"
        assert client.post("/replay/stop", headers=_auth(admin_tok)).json()["state"] == "stopped"
