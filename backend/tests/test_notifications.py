from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import sessionmaker

from app.models import Alert, AlertDelivery, Child, Contact, User
from app.services.notification_service import (
    DeliveryResult,
    MockSmsProvider,
    TelegramNotifier,
    dispatch_emergency_alert_notifications,
    format_emergency_message,
)


class _FakeTelegram(TelegramNotifier):
    def __init__(self, should_succeed: bool = True) -> None:
        super().__init__(bot_token="fake_bot", chat_id="12345")
        self.sent: list[str] = []
        self.should_succeed = should_succeed

    def send_message(self, text: str) -> DeliveryResult:
        if not self.should_succeed:
            return DeliveryResult(ok=False, provider="telegram", error="Telegram down")
        self.sent.append(text)
        return DeliveryResult(ok=True, provider="telegram", message_id="tg_42")


def _seed_family(session_factory):
    db = session_factory()
    try:
        user = User(
            firebase_uid="uid_n1",
            email="n1@safenest.test",
            full_name="Parent N1",
            role="parent",
            phone_e164="+919876543210",
            phone_verified=True,
            onboarding_completed=True,
        )
        db.add(user)
        db.flush()
        child = Child(id="c_n1", owner_id=user.id, name="Aarav", age=7, age_group="school_age")
        db.add(child)
        db.flush()
        db.add(
            Contact(
                child_id=child.id,
                name="Grandma",
                relationship_label="Grandmother",
                phone="+919876543211",
                phone_verified=True,
                notify_on_emergency=True,
                priority=1,
            )
        )
        # Unverified contact must NOT receive SMS
        db.add(
            Contact(
                child_id=child.id,
                name="Unverified",
                relationship_label="Neighbor",
                phone="+919876543299",
                phone_verified=False,
                notify_on_emergency=True,
                priority=2,
            )
        )
        alert = Alert(
            child_id=child.id,
            timestamp=datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc),
            severity="Emergency",
            source="safety_rule",
            rule_name="geofence_breach",
            reason="Outside safe zone",
            status="open",
            latitude=12.9716,
            longitude=77.5946,
            is_test=False,
        )
        db.add(alert)
        db.commit()
        return alert.id
    finally:
        db.close()


def test_format_emergency_message_variants():
    ts = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    live = format_emergency_message(
        child_name="Aarav",
        reason="Fall detected",
        timestamp=ts,
        latitude=12.9716,
        longitude=77.5946,
        is_test=False,
    )
    assert not live.startswith("[TEST]")
    assert "Aarav" in live
    assert "Fall detected" in live
    assert "2026-12-26 12:00:00 UTC" in live
    assert "https://maps.google.com/?q=12.971600,77.594600" in live

    test_no_gps = format_emergency_message(
        child_name="Aarav",
        reason="High HR",
        timestamp=ts,
        is_test=True,
    )
    assert test_no_gps.startswith("[TEST] ")
    assert "Location unavailable" in test_no_gps


def test_single_sms_per_alert_idempotent_and_skips_unverified(db_engine):
    session_factory = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    alert_id = _seed_family(session_factory)
    sms = MockSmsProvider()
    tg = _FakeTelegram()

    db = session_factory()
    try:
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        res1 = dispatch_emergency_alert_notifications(
            db, alert, sms_provider=sms, telegram_notifier=tg, max_retries=3, retry_base_seconds=0.0
        )
        assert len(res1) == 2  # verified parent + verified guardian ONLY
        assert {d.recipient for d in res1} == {"+919876543210", "+919876543211"}
        assert all(d.status == "sent" for d in res1)
        assert len(sms.sent) == 2
        assert len(tg.sent) == 0

        # Re-running dispatch MUST be idempotent (zero duplicate SMS)
        res2 = dispatch_emergency_alert_notifications(
            db, alert, sms_provider=sms, telegram_notifier=tg, max_retries=3, retry_base_seconds=0.0
        )
        assert len(sms.sent) == 2
        assert all(d.status == "sent" for d in res2)
        assert db.query(AlertDelivery).filter(AlertDelivery.alert_id == alert_id, AlertDelivery.channel == "sms").count() == 2
    finally:
        db.close()


def test_sms_retry_then_succeed(db_engine):
    session_factory = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    alert_id = _seed_family(session_factory)
    # Fail first 2 attempts, succeed on 3rd
    sms = MockSmsProvider(fail_first_n=2)
    tg = _FakeTelegram()

    db = session_factory()
    try:
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        results = dispatch_emergency_alert_notifications(
            db, alert, sms_provider=sms, telegram_notifier=tg, max_retries=3, retry_base_seconds=0.0
        )
        first_recipient = next(r for r in results if r.recipient == "+919876543210")
        assert first_recipient.status == "sent"
        assert first_recipient.attempt_count == 3
        assert len(tg.sent) == 0
    finally:
        db.close()


def test_sms_failure_triggers_telegram_backup(db_engine):
    session_factory = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    alert_id = _seed_family(session_factory)
    sms = MockSmsProvider(always_fail=True)
    tg = _FakeTelegram()

    db = session_factory()
    try:
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        results = dispatch_emergency_alert_notifications(
            db, alert, sms_provider=sms, telegram_notifier=tg, max_retries=3, retry_base_seconds=0.0
        )
        sms_rows = [r for r in results if r.channel == "sms"]
        tg_rows = [r for r in results if r.channel == "telegram"]
        assert len(sms_rows) == 2
        assert all(r.status == "failed" and r.attempt_count == 3 for r in sms_rows)
        assert len(tg_rows) == 1
        assert tg_rows[0].status == "sent"
        assert len(tg.sent) == 1
        assert "maps.google.com" in tg.sent[0]
    finally:
        db.close()
