from __future__ import annotations

import hashlib
import hmac
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
import phonenumbers
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import OtpVerification

logger = logging.getLogger(__name__)


def validate_e164_phone(raw_phone: str) -> str:
    """Validate and normalize a phone number strictly in E.164 format."""
    cleaned = (raw_phone or "").strip()
    if not cleaned.startswith("+"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phone number must be in E.164 format (e.g. +919876543210).",
        )
    try:
        parsed = phonenumbers.parse(cleaned, None)
    except phonenumbers.NumberParseException:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid phone number. Use E.164 format (e.g. +919876543210).",
        ) from None
    if not phonenumbers.is_valid_number(parsed):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phone number is not valid for its country code.",
        )
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def _hash_code(code: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class OtpSendResult:
    provider: str
    provider_sid: str | None = None
    code_hash: str | None = None


class OtpProvider(ABC):
    """Single interface for OTP send/verify (Twilio Verify in prod, Mock in dev/tests)."""

    name: str

    @abstractmethod
    def send_otp(self, phone_e164: str, verification_id: str) -> OtpSendResult:
        raise NotImplementedError

    @abstractmethod
    def check_otp(self, record: OtpVerification, code: str) -> bool:
        raise NotImplementedError


class MockOtpProvider(OtpProvider):
    """Deterministic mock OTP provider for automated tests and local dev."""

    name = "mock"
    DEFAULT_CODE = "123456"

    def __init__(self, code: str = DEFAULT_CODE) -> None:
        self.code = code
        self.sent_phones: list[str] = []

    def send_otp(self, phone_e164: str, verification_id: str) -> OtpSendResult:
        self.sent_phones.append(phone_e164)
        logger.info("[MOCK OTP] Sent OTP for %s (id=%s)", phone_e164, verification_id)
        return OtpSendResult(
            provider=self.name,
            provider_sid=f"mock_{verification_id}",
            code_hash=_hash_code(self.code, verification_id),
        )

    def check_otp(self, record: OtpVerification, code: str) -> bool:
        if not record.code_hash:
            return False
        candidate = _hash_code(code.strip(), record.id)
        return hmac.compare_digest(candidate, record.code_hash)


class TwilioVerifyOtpProvider(OtpProvider):
    """Twilio Verify API adapter using REST via httpx."""

    name = "twilio_verify"

    def __init__(self, account_sid: str, auth_token: str, verify_service_sid: str) -> None:
        if not (account_sid and auth_token and verify_service_sid):
            raise RuntimeError(
                "TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_VERIFY_SERVICE_SID "
                "must be set when OTP_PROVIDER=twilio_verify."
            )
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.service_sid = verify_service_sid

    @property
    def _base(self) -> str:
        return f"https://verify.twilio.com/v2/Services/{self.service_sid}"

    def send_otp(self, phone_e164: str, verification_id: str) -> OtpSendResult:
        try:
            with httpx.Client(timeout=15.0, auth=(self.account_sid, self.auth_token)) as client:
                resp = client.post(
                    f"{self._base}/Verifications",
                    data={"To": phone_e164, "Channel": "sms"},
                )
        except httpx.HTTPError as exc:
            logger.error("Twilio Verify send error: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to reach OTP provider. Please try again.",
            ) from None

        if resp.status_code >= 400:
            logger.error("Twilio Verify send rejected (%s): %s", resp.status_code, resp.text)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OTP provider could not send verification code.",
            )
        data = resp.json()
        return OtpSendResult(provider=self.name, provider_sid=data.get("sid"))

    def check_otp(self, record: OtpVerification, code: str) -> bool:
        try:
            with httpx.Client(timeout=15.0, auth=(self.account_sid, self.auth_token)) as client:
                resp = client.post(
                    f"{self._base}/VerificationCheck",
                    data={"To": record.phone_e164, "Code": code.strip()},
                )
        except httpx.HTTPError as exc:
            logger.error("Twilio Verify check error: %s", exc)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to reach OTP provider. Please try again.",
            ) from None
        if resp.status_code == 404:
            return False
        if resp.status_code >= 400:
            logger.warning("Twilio Verify check returned %s: %s", resp.status_code, resp.text)
            return False
        data = resp.json()
        return data.get("status") == "approved"


def build_otp_provider() -> OtpProvider:
    settings = get_settings()
    mode = (settings.otp_provider or "mock").strip().lower()
    if mode == "twilio_verify":
        return TwilioVerifyOtpProvider(
            account_sid=settings.twilio_account_sid,
            auth_token=settings.twilio_auth_token,
            verify_service_sid=settings.twilio_verify_service_sid,
        )
    if mode == "mock":
        return MockOtpProvider()
    raise RuntimeError(f"Unsupported OTP_PROVIDER: {settings.otp_provider}")


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def create_and_send_otp(
    db: Session,
    user_id: str,
    purpose: str,
    phone_e164: str,
    provider: OtpProvider,
) -> OtpVerification:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    one_hour_ago = now - timedelta(hours=1)

    recent_count = (
        db.query(OtpVerification)
        .filter(
            OtpVerification.user_id == user_id,
            OtpVerification.phone_e164 == phone_e164,
            OtpVerification.created_at >= one_hour_ago,
        )
        .count()
    )
    if recent_count >= settings.otp_max_sends_per_hour:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many OTP requests for this phone number. Try again in an hour.",
        )

    # Expire prior pending OTPs for the same (user, purpose, phone)
    db.query(OtpVerification).filter(
        OtpVerification.user_id == user_id,
        OtpVerification.purpose == purpose,
        OtpVerification.phone_e164 == phone_e164,
        OtpVerification.status == "pending",
    ).update({"status": "expired"}, synchronize_session=False)

    record = OtpVerification(
        user_id=user_id,
        purpose=purpose,
        phone_e164=phone_e164,
        provider=provider.name,
        status="pending",
        attempts=0,
        max_attempts=settings.otp_max_attempts,
        expires_at=now + timedelta(minutes=settings.otp_expiry_minutes),
        created_at=now,
    )
    db.add(record)
    db.flush()

    send_res = provider.send_otp(phone_e164, record.id)
    record.provider = send_res.provider
    record.provider_sid = send_res.provider_sid
    record.code_hash = send_res.code_hash
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def verify_otp_code(
    db: Session,
    user_id: str,
    purpose: str,
    phone_e164: str,
    code: str,
    provider: OtpProvider,
) -> OtpVerification:
    now = datetime.now(timezone.utc)
    record = (
        db.query(OtpVerification)
        .filter(
            OtpVerification.user_id == user_id,
            OtpVerification.purpose == purpose,
            OtpVerification.phone_e164 == phone_e164,
            OtpVerification.status == "pending",
        )
        .order_by(OtpVerification.created_at.desc())
        .first()
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP found for this phone number. Please request a new code.",
        )

    if now > _ensure_utc(record.expires_at):
        record.status = "expired"
        db.add(record)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP has expired. Please request a new code.",
        )

    if record.attempts >= record.max_attempts:
        record.status = "locked"
        db.add(record)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many incorrect attempts. Please request a new OTP.",
        )

    record.attempts += 1
    ok = provider.check_otp(record, code)
    if not ok:
        if record.attempts >= record.max_attempts:
            record.status = "locked"
            db.add(record)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many incorrect attempts. Please request a new OTP.",
            )
        db.add(record)
        db.commit()
        remaining = record.max_attempts - record.attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Incorrect verification code. {remaining} attempt(s) remaining.",
        )

    record.status = "verified"
    record.verified_at = now
    db.add(record)
    db.commit()
    db.refresh(record)
    return record
