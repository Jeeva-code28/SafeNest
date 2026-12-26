from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.api.auth import get_firebase_user_deleter
from app.api.deps import get_token_verifier
from app.core.config import get_settings
from app.core.database import get_db
from app.core.firebase_auth import FirebaseAuthError
from app.main import app
from app.models import Child, User


@pytest.fixture()
def fb_env(db_engine, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL_ALLOWLIST", "boss@safenest.test")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SYNTHETIC_DATA_DIR", str(tmp_path / "synthetic"))
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    get_settings.cache_clear()

    tokens = {
        "tok_new_parent": {
            "uid": "fb_parent_1",
            "email": "mom@safenest.test",
            "email_verified": True,
            "name": "Priya",
        },
        "tok_other_parent": {
            "uid": "fb_parent_2",
            "email": "dad@safenest.test",
            "email_verified": True,
            "name": "Rahul",
        },
        "tok_admin": {
            "uid": "fb_admin_1",
            "email": "boss@safenest.test",
            "email_verified": True,
            "name": "Admin User",
        },
        "tok_unverified": {
            "uid": "fb_unv_1",
            "email": "boss@safenest.test",
            "email_verified": False,
            "name": "Spoofer",
        },
    }
    deleted_uids: list[str] = []

    def _verify(token: str) -> dict:
        if token == "tok_revoked":
            raise FirebaseAuthError("Session has been revoked. Please sign in again.")
        if token not in tokens:
            raise FirebaseAuthError("Invalid authentication token.")
        return dict(tokens[token])

    def _delete_fb(uid: str) -> None:
        deleted_uids.append(uid)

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
    app.dependency_overrides[get_firebase_user_deleter] = lambda: _delete_fb
    monkeypatch.setattr("app.api.ws.verify_firebase_id_token", _verify)
    monkeypatch.setattr("app.api.ws.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.get_session_factory", lambda: testing_session)
    monkeypatch.setattr("app.main.init_db", lambda: None)

    with TestClient(app) as client:
        yield client, testing_session, deleted_uids

    app.dependency_overrides.clear()


def test_firebase_roles_allowlist_and_provisioning(fb_env):
    client, _session, _deleted = fb_env

    # Missing, invalid, and revoked tokens rejected
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer wrong"}).status_code == 401
    revoked = client.get("/auth/me", headers={"Authorization": "Bearer tok_revoked"})
    assert revoked.status_code == 401
    assert "revoked" in revoked.json()["detail"].lower()

    # Unverified email cannot claim admin allowlist email
    unv = client.get("/auth/me", headers={"Authorization": "Bearer tok_unverified"})
    assert unv.status_code == 403

    # New user defaults strictly to "parent" (even if client sends spoofed header/query)
    p = client.get(
        "/auth/me?role=admin",
        headers={"Authorization": "Bearer tok_new_parent", "X-Role": "admin"},
    )
    assert p.status_code == 200
    assert p.json()["role"] == "parent"
    assert p.json()["firebase_uid"] == "fb_parent_1"

    # Allow-listed email gets "admin"
    a = client.get("/auth/me", headers={"Authorization": "Bearer tok_admin"})
    assert a.status_code == 200
    assert a.json()["role"] == "admin"


def test_parent_isolation_and_websocket_firebase_auth(fb_env):
    client, session_factory, _deleted = fb_env
    me_p1 = client.get("/auth/me", headers={"Authorization": "Bearer tok_new_parent"}).json()
    client.get("/auth/me", headers={"Authorization": "Bearer tok_other_parent"})

    db = session_factory()
    try:
        db.add(Child(id="c_p1", owner_id=me_p1["id"], name="Ananya", age=6, age_group="school_age"))
        db.commit()
    finally:
        db.close()

    # Parent 1 accesses own child; Parent 2 blocked with 403
    assert client.get("/children/c_p1", headers={"Authorization": "Bearer tok_new_parent"}).status_code == 200
    assert client.get("/children/c_p1", headers={"Authorization": "Bearer tok_other_parent"}).status_code == 403
    # Admin can access any child
    assert client.get("/children/c_p1", headers={"Authorization": "Bearer tok_admin"}).status_code == 200

    # WS rejects missing, invalid, and wrong parent
    with pytest.raises(WebSocketDisconnect) as exc1:
        with client.websocket_connect("/ws/live/c_p1"):
            pass
    assert exc1.value.code == 4401

    with pytest.raises(WebSocketDisconnect) as exc2:
        with client.websocket_connect("/ws/live/c_p1?token=bad"):
            pass
    assert exc2.value.code == 4401

    with pytest.raises(WebSocketDisconnect) as exc3:
        with client.websocket_connect("/ws/live/c_p1?token=tok_other_parent"):
            pass
    assert exc3.value.code == 4403

    # Owner connects cleanly
    with client.websocket_connect("/ws/live/c_p1?token=tok_new_parent"):
        pass


def test_delete_account_removes_db_data_and_firebase_user(fb_env):
    client, session_factory, deleted_uids = fb_env
    me = client.get("/auth/me", headers={"Authorization": "Bearer tok_new_parent"}).json()

    db = session_factory()
    try:
        db.add(Child(id="c_del", owner_id=me["id"], name="Rohan", age=5, age_group="preschool"))
        db.commit()
    finally:
        db.close()

    res = client.delete("/auth/me", headers={"Authorization": "Bearer tok_new_parent"})
    assert res.status_code == 200
    body = res.json()
    assert body["deleted"] is True
    assert body["deleted_children"] == 1
    assert body["firebase_user_deleted"] is True
    assert deleted_uids == ["fb_parent_1"]

    db = session_factory()
    try:
        assert db.query(User).filter(User.id == me["id"]).count() == 0
        assert db.query(Child).filter(Child.id == "c_del").count() == 0
    finally:
        db.close()
