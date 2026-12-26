from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_token_verifier
from app.api.onboarding import get_otp_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.core.firebase_auth import FirebaseAuthError
from app.main import app
from app.models import OtpVerification
from app.services.otp_service import MockOtpProvider


@pytest.fixture()
def onboarding_env(db_engine, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL_ALLOWLIST", "")
    monkeypatch.setenv("OTP_PROVIDER", "mock")
    monkeypatch.setenv("OTP_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("OTP_MAX_SENDS_PER_HOUR", "5")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SYNTHETIC_DATA_DIR", str(tmp_path / "synthetic"))
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    get_settings.cache_clear()

    mock_otp = MockOtpProvider(code="654321")

    def _verify(token: str) -> dict:
        if token == "tok_parent":
            return {
                "uid": "fb_onb_1",
                "email": "parent@onboard.test",
                "email_verified": True,
                "name": "Meera",
            }
        raise FirebaseAuthError("Invalid token")

    testing_session = sessionmaker(
        bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    def _override_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_token_verifier] = lambda: _verify
    app.dependency_overrides[get_otp_provider] = lambda: mock_otp
    monkeypatch.setattr("app.main.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.init_db", lambda: None)

    with TestClient(app) as client:
        yield client, testing_session, mock_otp

    app.dependency_overrides.clear()


def test_full_onboarding_flow_and_server_guards(onboarding_env):
    client, _session, mock_otp = onboarding_env
    hdr = {"Authorization": "Bearer tok_parent"}

    # First login -> onboarding not complete
    me = client.get("/auth/me", headers=hdr).json()
    assert me["onboarding_completed"] is False
    assert me["phone_verified"] is False

    # Cannot complete onboarding or create child before parent phone verification
    assert client.post("/onboarding/complete", headers=hdr).status_code == 400
    assert (
        client.post("/onboarding/child", headers=hdr, json={"name": "Aarav", "age": 7}).status_code
        == 400
    )

    # Reject non-E.164 phone number
    assert (
        client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": "9876543210"}).status_code
        == 400
    )
    assert (
        client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": "+123"}).status_code
        == 400
    )

    # Send OTP to valid E.164 parent phone
    r_send = client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": "+919876543210"})
    assert r_send.status_code == 200
    assert r_send.json()["phone_e164"] == "+919876543210"
    assert "+919876543210" in mock_otp.sent_phones

    # Wrong OTP fails
    r_bad = client.post(
        "/onboarding/phone/verify-otp",
        headers=hdr,
        json={"phone": "+919876543210", "code": "000000"},
    )
    assert r_bad.status_code == 400

    # Correct OTP succeeds
    r_ok = client.post(
        "/onboarding/phone/verify-otp",
        headers=hdr,
        json={"phone": "+919876543210", "code": "654321"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["phone_verified"] is True
    assert r_ok.json()["phone_e164"] == "+919876543210"

    # Still cannot complete without child and verified guardian
    assert client.post("/onboarding/complete", headers=hdr).status_code == 400

    # Create child
    r_child = client.post(
        "/onboarding/child",
        headers=hdr,
        json={"name": "Aarav", "age": 7, "child_id": "child_onb"},
    )
    assert r_child.status_code == 201
    cid = r_child.json()["id"]
    assert cid == "child_onb"

    # Still cannot complete without verified guardian
    assert client.post("/onboarding/complete", headers=hdr).status_code == 400

    # Send & verify guardian OTP
    assert (
        client.post(
            "/onboarding/guardians/send-otp",
            headers=hdr,
            json={"child_id": cid, "phone": "+919876543211"},
        ).status_code
        == 200
    )
    r_g = client.post(
        "/onboarding/guardians/verify-and-add",
        headers=hdr,
        json={
            "child_id": cid,
            "name": "Grandma",
            "relationship": "Grandmother",
            "phone": "+919876543211",
            "code": "654321",
        },
    )
    assert r_g.status_code == 201
    assert r_g.json()["phone_verified"] is True
    assert r_g.json()["phone"] == "+919876543211"

    # Complete onboarding now succeeds
    r_done = client.post("/onboarding/complete", headers=hdr)
    assert r_done.status_code == 200
    assert r_done.json()["onboarding_completed"] is True

    # Subsequent login sees onboarding_completed=True (skips onboarding)
    assert client.get("/auth/me", headers=hdr).json()["onboarding_completed"] is True


def test_otp_rate_limit_expiry_and_attempt_lock(onboarding_env):
    client, session_factory, _mock_otp = onboarding_env
    hdr = {"Authorization": "Bearer tok_parent"}
    phone = "+919876543299"

    # Max 3 wrong attempts locks OTP (429 on 3rd failure)
    assert client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": phone}).status_code == 200
    assert client.post("/onboarding/phone/verify-otp", headers=hdr, json={"phone": phone, "code": "111111"}).status_code == 400
    assert client.post("/onboarding/phone/verify-otp", headers=hdr, json={"phone": phone, "code": "111111"}).status_code == 400
    assert client.post("/onboarding/phone/verify-otp", headers=hdr, json={"phone": phone, "code": "111111"}).status_code == 429

    # Expiry check
    assert client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": phone}).status_code == 200
    db = session_factory()
    try:
        rec = (
            db.query(OtpVerification)
            .filter(OtpVerification.phone_e164 == phone, OtpVerification.status == "pending")
            .first()
        )
        rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.add(rec)
        db.commit()
    finally:
        db.close()
    r_exp = client.post("/onboarding/phone/verify-otp", headers=hdr, json={"phone": phone, "code": "654321"})
    assert r_exp.status_code == 400
    assert "expired" in r_exp.json()["detail"].lower()

    # Rate limit: 5 sends/hour already at 2 -> 3 more OK, 6th blocked with 429
    for _ in range(3):
        assert client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": phone}).status_code == 200
    assert client.post("/onboarding/phone/send-otp", headers=hdr, json={"phone": phone}).status_code == 429
