from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import inspect

from app.core.config import load_age_defaults, load_safety_rules, resolve_age_group, resolve_time_bucket
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.models import Alert, AlertFeedback, Baseline, Child, Contact, SensorReading, User, Zone
from app.schemas import LiveMessage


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


def test_schema_tables_created(db_engine):
    inspector = inspect(db_engine)
    tables = set(inspector.get_table_names())
    expected = {
        "users",
        "children",
        "datasets",
        "sensor_readings",
        "baselines",
        "window_predictions",
        "zones",
        "contacts",
        "alerts",
        "alert_feedback",
        "replay_sessions",
    }
    assert expected.issubset(tables)


def test_configs_loaded():
    rules = load_safety_rules()
    assert rules["alert_policy"]["consecutive_risky_windows_for_alert"] == 3
    assert rules["alert_policy"]["window_seconds"] == 30
    assert rules["alert_policy"]["step_seconds"] == 5
    assert rules["band_not_worn"]["reason"] == "Band not worn"
    assert rules["band_not_worn"]["default_status"] == "Warning"

    age_cfg = load_age_defaults()
    assert "toddler" in age_cfg["age_groups"]
    assert resolve_age_group(2) == "toddler"
    assert resolve_age_group(5) == "preschool"
    assert resolve_age_group(7) == "school_age"
    assert resolve_age_group(11) == "preteen"
    assert resolve_time_bucket(2) == "night"
    assert resolve_time_bucket(9) == "morning"
    assert resolve_time_bucket(15) == "afternoon"
    assert resolve_time_bucket(20) == "evening"


def test_password_hashing_and_jwt(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "unit-test-secret-key-at-least-32-chars")
    hashed = hash_password("MyStrongPass!1")
    assert hashed != "MyStrongPass!1"
    assert verify_password("MyStrongPass!1", hashed)
    assert not verify_password("wrong", hashed)

    token = create_access_token(subject="user-1", role="parent", extra_claims={"email": "p@test.local"})
    payload = decode_access_token(token)
    assert payload["sub"] == "user-1"
    assert payload["role"] == "parent"


def test_live_message_exact_fields():
    assert set(LiveMessage.model_fields.keys()) == EXPECTED_LIVE_FIELDS


def test_orm_crud_and_cascade(db_session):
    parent = User(email="parent@test.local", password_hash=hash_password("pw"), full_name="Parent", role="parent")
    db_session.add(parent)
    db_session.flush()

    child = Child(id="child_01", owner_id=parent.id, name="Test Kid", age=7, age_group="school_age")
    db_session.add(child)
    db_session.flush()

    zone = Zone(
        child_id=child.id,
        name="Home",
        zone_type="home",
        latitude=12.9716,
        longitude=77.5946,
        radius_meters=120.0,
        created_by=parent.id,
    )
    contact = Contact(
        child_id=child.id,
        name="Mom",
        relationship_label="Mother",
        phone="+911234567890",
        priority=1,
        created_by=parent.id,
    )
    reading = SensorReading(
        child_id=child.id,
        timestamp=datetime.now(timezone.utc),
        age=7,
        heart_rate=90,
        spo2=98,
        skin_temp=36.4,
        activity="resting",
        gps_valid=True,
        sensor_contact=True,
        is_valid=True,
        quality_flags=[],
    )
    baseline = Baseline(
        child_id=child.id,
        activity="resting",
        time_bucket="afternoon",
        hr_median=84.0,
        hr_mad=6.0,
        spo2_median=98.4,
        spo2_mad=0.5,
        temp_median=36.3,
        temp_mad=0.2,
        sample_count=10,
        is_default=False,
    )
    alert = Alert(
        child_id=child.id,
        timestamp=datetime.now(timezone.utc),
        severity="Warning",
        source="model",
        reason="Heart rate stayed higher than usual.",
    )
    db_session.add_all([zone, contact, reading, baseline, alert])
    db_session.flush()

    fb = AlertFeedback(alert_id=alert.id, user_id=parent.id, label="real", comment="Confirmed")
    db_session.add(fb)
    db_session.commit()

    assert db_session.query(Zone).count() == 1
    assert db_session.query(Contact).count() == 1
    assert db_session.query(AlertFeedback).count() == 1
