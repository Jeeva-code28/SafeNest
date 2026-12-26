from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_token_verifier
from app.core.config import get_settings
from app.core.database import get_db
from app.core.firebase_auth import FirebaseAuthError
from app.main import app
from app.models import Alert, Child, ReplaySession
from app.services.notification_service import format_emergency_message
from app.services.replay_service import ReplayService, ws_manager


def _sample_csv(rows: int = 10) -> bytes:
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
            f"child_tm,{ts},7,86.0,98.4,36.35,0.20,0.08,0.65,0.50,0.15,"
            f"12.971600,77.594600,1,resting,1,Safe,simulated\n"
        )
    return "".join(lines).encode("utf-8")


@pytest.fixture()
def test_mode_env(db_engine, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL_ALLOWLIST", "admin@tm.test")
    monkeypatch.setenv("TEST_PHONE_NUMBER", "+919000011111")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SYNTHETIC_DATA_DIR", str(tmp_path / "synthetic"))
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    get_settings.cache_clear()

    tokens = {
        "tok_admin": {"uid": "uid_tm_admin", "email": "admin@tm.test", "email_verified": True, "name": "Admin"},
        "tok_parent": {"uid": "uid_tm_parent", "email": "parent@tm.test", "email_verified": True, "name": "Parent"},
    }

    def _verify(token: str) -> dict:
        if token in tokens:
            return dict(tokens[token])
        raise FirebaseAuthError("Invalid")

    testing_session = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_token_verifier] = lambda: _verify
    monkeypatch.setattr("app.api.ws.verify_firebase_id_token", _verify)
    monkeypatch.setattr("app.api.ws.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.services.replay_service.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.init_db", lambda: None)

    from app.services import replay_service as rs_mod
    rs_mod.replay_service.settings = get_settings()

    with TestClient(app) as client:
        yield client, testing_session

    rs_mod.replay_service.session_id = None
    rs_mod.replay_service.state = "idle"
    app.dependency_overrides.clear()


def test_csv_replay_forces_test_mode_and_ignores_client_override(test_mode_env):
    client, testing_session = test_mode_env
    admin_hdr = {"Authorization": "Bearer tok_admin"}
    parent_hdr = {"Authorization": "Bearer tok_parent"}

    # Client config returns configured TEST_PHONE_NUMBER
    cfg = client.get("/config/client", headers=parent_hdr)
    assert cfg.status_code == 200
    assert cfg.json()["test_phone_number"] == "+919000011111"

    # Parent cannot upload even when admin endpoints exist
    r_parent = client.post(
        "/datasets/upload",
        headers=parent_hdr,
        files={"file": ("tm.csv", io.BytesIO(_sample_csv()), "text/csv")},
    )
    assert r_parent.status_code == 403

    # Admin uploads CSV
    up = client.post(
        "/datasets/upload",
        headers=admin_hdr,
        files={"file": ("tm.csv", io.BytesIO(_sample_csv()), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Client attempts to pass is_test=False -> backend MUST keep is_test=True
    start = client.post(
        "/replay/start",
        headers=admin_hdr,
        json={"dataset_id": ds_id, "child_id": "child_tm", "speed": 60.0, "is_test": False},
    )
    assert start.status_code == 200
    assert start.json()["is_test"] is True
    assert start.json()["test_phone_number"] == "+919000011111"
    client.post("/replay/stop", headers=admin_hdr)

    db = testing_session()
    try:
        sess = db.query(ReplaySession).order_by(ReplaySession.started_at.desc()).first()
        assert sess is not None and sess.is_test is True

        # Process a row directly -> LiveMessage and Alert both carry is_test=True
        svc = ReplayService(ws_manager)
        svc.settings = get_settings()
        if db.query(Child).filter(Child.id == "child_tm").count() == 0:
            db.add(Child(id="child_tm", name="Test Kid", age=7, age_group="school_age"))
            db.commit()
        msg = svc.process_single_row(
            db,
            {
                "child_id": "child_tm",
                "timestamp": datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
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
            },
            dataset_id=ds_id,
        )
        assert msg["is_test"] is True
        assert msg["test_phone_number"] == "+919000011111"

        # Any alert created from test mode gets "[TEST] " SMS prefix
        sms_text = format_emergency_message(
            child_name="Test Kid",
            reason="Outside zone",
            timestamp=datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc),
            latitude=12.9716,
            longitude=77.5946,
            is_test=True,
        )
        assert sms_text.startswith("[TEST] ")
        alerts = db.query(Alert).all()
        assert all(a.is_test is True for a in alerts)
    finally:
        db.close()
