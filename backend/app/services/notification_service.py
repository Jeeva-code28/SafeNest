from __future__ import annotations

import logging
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Alert, AlertDelivery, Child, Contact, User

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeliveryResult:
    ok: bool
    provider: str
    message_id: str | None = None
    error: str | None = None


class SmsProvider(ABC):
    """Single interface for Emergency SMS providers."""

    name: str

    @abstractmethod
    def send_sms(self, to_e164: str, body: str) -> DeliveryResult:
        raise NotImplementedError


class MockSmsProvider(SmsProvider):
    """In-memory mock SMS provider for automated tests and local dev."""

    name = "mock"

    def __init__(self, fail_first_n: int = 0, always_fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.attempts = 0
        self.fail_first_n = fail_first_n
        self.always_fail = always_fail

    def send_sms(self, to_e164: str, body: str) -> DeliveryResult:
        self.attempts += 1
        if self.always_fail or self.attempts <= self.fail_first_n:
            return DeliveryResult(
                ok=False,
                provider=self.name,
                error=f"Simulated SMS failure on attempt {self.attempts}.",
            )
        msg_id = f"mock_sms_{uuid.uuid4().hex[:10]}"
        self.sent.append((to_e164, body))
        logger.info("[MOCK SMS] to=%s id=%s body=%s", to_e164, msg_id, body)
        return DeliveryResult(ok=True, provider=self.name, message_id=msg_id)


class TwilioSmsProvider(SmsProvider):
    """Twilio Programmable Messaging REST adapter via httpx."""

    name = "twilio"

    def __init__(self, account_sid: str, auth_token: str, from_number: str) -> None:
        if not (account_sid and auth_token and from_number):
            raise RuntimeError(
                "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER "
                "must be set when SMS_PROVIDER=twilio."
            )
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.from_number = from_number

    def send_sms(self, to_e164: str, body: str) -> DeliveryResult:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.account_sid}/Messages.json"
        try:
            with httpx.Client(timeout=15.0, auth=(self.account_sid, self.auth_token)) as client:
                resp = client.post(
                    url,
                    data={"From": self.from_number, "To": to_e164, "Body": body},
                )
        except httpx.HTTPError as exc:
            return DeliveryResult(ok=False, provider=self.name, error=str(exc))

        if resp.status_code >= 400:
            return DeliveryResult(
                ok=False,
                provider=self.name,
                error=f"Twilio HTTP {resp.status_code}: {resp.text[:240]}",
            )
        data = resp.json()
        return DeliveryResult(ok=True, provider=self.name, message_id=data.get("sid"))


class TelegramNotifier:
    """Backup Telegram alert sender using Bot API."""

    name = "telegram"

    def __init__(self, bot_token: str, chat_id: str) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()

    @property
    def configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send_message(self, text: str) -> DeliveryResult:
        if not self.configured:
            return DeliveryResult(
                ok=False,
                provider=self.name,
                error="Telegram backup is not configured.",
            )
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(url, json={"chat_id": self.chat_id, "text": text})
        except httpx.HTTPError as exc:
            return DeliveryResult(ok=False, provider=self.name, error=str(exc))
        if resp.status_code >= 400:
            return DeliveryResult(
                ok=False,
                provider=self.name,
                error=f"Telegram HTTP {resp.status_code}: {resp.text[:240]}",
            )
        data = resp.json()
        msg_id = str((data.get("result") or {}).get("message_id") or "")
        return DeliveryResult(ok=True, provider=self.name, message_id=msg_id or None)


def build_sms_provider() -> SmsProvider:
    settings = get_settings()
    mode = (settings.sms_provider or "mock").strip().lower()
    if mode == "twilio":
        return TwilioSmsProvider(
            account_sid=settings.twilio_account_sid,
            auth_token=settings.twilio_auth_token,
            from_number=settings.twilio_from_number,
        )
    if mode == "mock":
        return MockSmsProvider()
    raise RuntimeError(f"Unsupported SMS_PROVIDER: {settings.sms_provider}")


def build_telegram_notifier() -> TelegramNotifier:
    settings = get_settings()
    return TelegramNotifier(
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )


def format_emergency_message(
    *,
    child_name: str,
    reason: str,
    timestamp: datetime,
    latitude: float | None = None,
    longitude: float | None = None,
    is_test: bool = False,
) -> str:
    ts_utc = timestamp if timestamp.tzinfo is not None else timestamp.replace(tzinfo=timezone.utc)
    ts_text = ts_utc.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if latitude is not None and longitude is not None:
        loc_text = f"https://maps.google.com/?q={latitude:.6f},{longitude:.6f}"
    else:
        loc_text = "Location unavailable"
    prefix = "[TEST] " if is_test else ""
    return (
        f"{prefix}SafeNest EMERGENCY: {child_name}\n"
        f"Reason: {reason}\n"
        f"Time: {ts_text}\n"
        f"Map: {loc_text}"
    )


def _get_or_create_delivery(
    db: Session,
    alert_id: str,
    channel: str,
    recipient: str,
    provider_name: str,
    is_test: bool,
) -> tuple[AlertDelivery, bool]:
    existing = (
        db.query(AlertDelivery)
        .filter(
            AlertDelivery.alert_id == alert_id,
            AlertDelivery.channel == channel,
            AlertDelivery.recipient == recipient,
        )
        .first()
    )
    if existing is not None:
        return existing, False
    row = AlertDelivery(
        alert_id=alert_id,
        channel=channel,
        recipient=recipient,
        provider=provider_name,
        status="pending",
        attempt_count=0,
        is_test=is_test,
    )
    db.add(row)
    db.flush()
    return row, True


def _resolve_sms_recipients(db: Session, child: Child) -> list[str]:
    """Return unique verified E.164 phones for parent owner + emergency guardians."""
    recipients: list[str] = []
    seen: set[str] = set()

    def _add(phone: str | None) -> None:
        if not phone:
            return
        cleaned = phone.strip()
        if cleaned.startswith("+") and cleaned not in seen:
            seen.add(cleaned)
            recipients.append(cleaned)

    if child.owner_id:
        owner = db.query(User).filter(User.id == child.owner_id).first()
        if owner and owner.phone_verified:
            _add(owner.phone_e164)

    contacts = (
        db.query(Contact)
        .filter(
            Contact.child_id == child.id,
            Contact.notify_on_emergency == True,  # noqa: E712
            Contact.phone_verified == True,  # noqa: E712
        )
        .order_by(Contact.priority.asc())
        .all()
    )
    for c in contacts:
        _add(c.phone)
    return recipients


def dispatch_emergency_alert_notifications(
    db: Session,
    alert: Alert,
    *,
    sms_provider: SmsProvider | None = None,
    telegram_notifier: TelegramNotifier | None = None,
    max_retries: int | None = None,
    retry_base_seconds: float | None = None,
) -> list[AlertDelivery]:
    """Send at most one SMS per recipient for an Emergency alert, with retry and
    automatic Telegram backup if SMS delivery fails.
    """
    if alert.severity != "Emergency":
        return []

    settings = get_settings()
    sms = sms_provider or build_sms_provider()
    telegram = telegram_notifier or build_telegram_notifier()
    retries = settings.sms_max_retries if max_retries is None else max(1, max_retries)
    base_delay = settings.sms_retry_base_seconds if retry_base_seconds is None else max(0.0, retry_base_seconds)

    child = db.query(Child).filter(Child.id == alert.child_id).first()
    child_name = child.name if child else alert.child_id
    body = format_emergency_message(
        child_name=child_name,
        reason=alert.reason,
        timestamp=alert.timestamp,
        latitude=alert.latitude,
        longitude=alert.longitude,
        is_test=bool(alert.is_test),
    )

    recipients = _resolve_sms_recipients(db, child) if child else []
    results: list[AlertDelivery] = []
    any_sms_failed = False

    for phone in recipients:
        delivery, _created = _get_or_create_delivery(
            db, alert.id, "sms", phone, sms.name, bool(alert.is_test)
        )
        # Strict idempotency: never send a second SMS for an already-sent alert/recipient
        if delivery.status == "sent":
            results.append(delivery)
            continue

        last_err: str | None = None
        sent_ok = False
        for attempt in range(1, retries + 1):
            delivery.attempt_count += 1
            res = sms.send_sms(phone, body)
            delivery.provider = res.provider
            if res.ok:
                delivery.status = "sent"
                delivery.provider_message_id = res.message_id
                delivery.last_error = None
                delivery.sent_at = datetime.now(timezone.utc)
                sent_ok = True
                break
            last_err = res.error
            delivery.last_error = last_err
            if attempt < retries and base_delay > 0:
                time.sleep(base_delay * (2 ** (attempt - 1)))

        if not sent_ok:
            delivery.status = "failed"
            delivery.last_error = last_err or "SMS delivery failed."
            any_sms_failed = True

        db.add(delivery)
        results.append(delivery)

    # Trigger Telegram backup if SMS failed OR no verified SMS recipient exists
    if (any_sms_failed or not recipients) and telegram.configured:
        tg_delivery, _created = _get_or_create_delivery(
            db, alert.id, "telegram", telegram.chat_id, telegram.name, bool(alert.is_test)
        )
        if tg_delivery.status != "sent":
            tg_delivery.attempt_count += 1
            tg_res = telegram.send_message(body)
            if tg_res.ok:
                tg_delivery.status = "sent"
                tg_delivery.provider_message_id = tg_res.message_id
                tg_delivery.last_error = None
                tg_delivery.sent_at = datetime.now(timezone.utc)
            else:
                tg_delivery.status = "failed"
                tg_delivery.last_error = tg_res.error
            db.add(tg_delivery)
        results.append(tg_delivery)

    db.commit()
    for row in results:
        db.refresh(row)
    return results
