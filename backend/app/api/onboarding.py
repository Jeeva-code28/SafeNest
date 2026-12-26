from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.auth import _build_user_summary
from app.api.deps import check_child_access, get_current_user
from app.core.config import get_settings, resolve_age_group
from app.core.database import get_db
from app.models import Child, Contact, User
from app.schemas import (
    ChildResponse,
    ContactResponse,
    GuardianOtpSendRequest,
    GuardianVerifyAddRequest,
    OnboardingChildRequest,
    OnboardingStatusResponse,
    OtpSentResponse,
    PhoneOtpSendRequest,
    PhoneOtpVerifyRequest,
    UserSummary,
)
from app.services.otp_service import (
    OtpProvider,
    build_otp_provider,
    create_and_send_otp,
    validate_e164_phone,
    verify_otp_code,
)
from app.services.seed import ensure_default_baselines

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


def get_otp_provider() -> OtpProvider:
    """Dependency providing OTP adapter (overridable in tests)."""
    return build_otp_provider()


def _slug_child_id(name: str, explicit_id: str | None) -> str:
    if explicit_id and explicit_id.strip():
        cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", explicit_id.strip()).strip("_")
        if not cleaned:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Child ID must contain letters or digits.",
            )
        return cleaned[:64]
    base = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")[:24] or "child"
    return f"{base}_{uuid.uuid4().hex[:6]}"


@router.get("/status", response_model=OnboardingStatusResponse)
def get_onboarding_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> OnboardingStatusResponse:
    children = db.query(Child.id).filter(Child.owner_id == current_user.id).all()
    child_ids = [r[0] for r in children]
    verified_guardians = 0
    if child_ids:
        verified_guardians = (
            db.query(Contact)
            .filter(Contact.child_id.in_(child_ids), Contact.phone_verified == True)  # noqa: E712
            .count()
        )
    return OnboardingStatusResponse(
        phone_e164=current_user.phone_e164,
        phone_verified=bool(current_user.phone_verified),
        child_ids=child_ids,
        verified_guardian_count=int(verified_guardians),
        onboarding_completed=bool(current_user.onboarding_completed),
    )


@router.post("/phone/send-otp", response_model=OtpSentResponse)
def send_parent_phone_otp(
    payload: PhoneOtpSendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: OtpProvider = Depends(get_otp_provider),
) -> OtpSentResponse:
    phone_e164 = validate_e164_phone(payload.phone)
    record = create_and_send_otp(
        db=db,
        user_id=current_user.id,
        purpose="parent_phone",
        phone_e164=phone_e164,
        provider=provider,
    )
    return OtpSentResponse(
        sent=True,
        phone_e164=record.phone_e164,
        expires_in_minutes=get_settings().otp_expiry_minutes,
        provider=record.provider,
    )


@router.post("/phone/verify-otp", response_model=UserSummary)
def verify_parent_phone_otp(
    payload: PhoneOtpVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: OtpProvider = Depends(get_otp_provider),
) -> UserSummary:
    phone_e164 = validate_e164_phone(payload.phone)
    verify_otp_code(
        db=db,
        user_id=current_user.id,
        purpose="parent_phone",
        phone_e164=phone_e164,
        code=payload.code,
        provider=provider,
    )
    current_user.phone_e164 = phone_e164
    current_user.phone_verified = True
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return _build_user_summary(db, current_user)


@router.post("/child", response_model=ChildResponse, status_code=status.HTTP_201_CREATED)
def create_onboarding_child(
    payload: OnboardingChildRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChildResponse:
    if not current_user.phone_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verify your parent phone number before creating a child profile.",
        )

    child_id = _slug_child_id(payload.name, payload.child_id)
    existing = db.query(Child).filter(Child.id == child_id).first()
    if existing is not None:
        if existing.owner_id is not None and existing.owner_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Child ID '{child_id}' is already claimed by another account.",
            )
        existing.owner_id = current_user.id
        existing.name = payload.name.strip()
        existing.age = payload.age
        existing.age_group = resolve_age_group(payload.age)
        db.add(existing)
        db.commit()
        db.refresh(existing)
        ensure_default_baselines(db, existing)
        db.commit()
        child = existing
    else:
        child = Child(
            id=child_id,
            owner_id=current_user.id,
            name=payload.name.strip(),
            age=payload.age,
            age_group=resolve_age_group(payload.age),
        )
        db.add(child)
        db.flush()
        ensure_default_baselines(db, child)
        db.commit()
        db.refresh(child)

    return ChildResponse(
        id=child.id,
        owner_id=child.owner_id,
        name=child.name,
        age=child.age,
        age_group=child.age_group,
        created_at=child.created_at,
        updated_at=child.updated_at,
    )


@router.post("/guardians/send-otp", response_model=OtpSentResponse)
def send_guardian_otp(
    payload: GuardianOtpSendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: OtpProvider = Depends(get_otp_provider),
) -> OtpSentResponse:
    check_child_access(db, current_user, payload.child_id)
    phone_e164 = validate_e164_phone(payload.phone)
    record = create_and_send_otp(
        db=db,
        user_id=current_user.id,
        purpose="guardian_phone",
        phone_e164=phone_e164,
        provider=provider,
    )
    return OtpSentResponse(
        sent=True,
        phone_e164=record.phone_e164,
        expires_in_minutes=get_settings().otp_expiry_minutes,
        provider=record.provider,
    )


@router.post("/guardians/verify-and-add", response_model=ContactResponse, status_code=status.HTTP_201_CREATED)
def verify_and_add_guardian(
    payload: GuardianVerifyAddRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    provider: OtpProvider = Depends(get_otp_provider),
) -> ContactResponse:
    check_child_access(db, current_user, payload.child_id)
    phone_e164 = validate_e164_phone(payload.phone)
    verify_otp_code(
        db=db,
        user_id=current_user.id,
        purpose="guardian_phone",
        phone_e164=phone_e164,
        code=payload.code,
        provider=provider,
    )

    now = datetime.now(timezone.utc)
    contact = Contact(
        child_id=payload.child_id,
        name=payload.name.strip(),
        relationship_label=payload.relationship.strip(),
        phone=phone_e164,
        phone_verified=True,
        verified_at=now,
        email=payload.email.strip() if payload.email else None,
        priority=payload.priority,
        notify_on_warning=False,
        notify_on_emergency=True,
        created_by=current_user.id,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return ContactResponse(
        id=contact.id,
        child_id=contact.child_id,
        name=contact.name,
        relationship=contact.relationship_label,
        phone=contact.phone,
        phone_verified=bool(contact.phone_verified),
        verified_at=contact.verified_at,
        email=contact.email,
        priority=contact.priority,
        notify_on_warning=contact.notify_on_warning,
        notify_on_emergency=contact.notify_on_emergency,
        created_by=contact.created_by,
        created_at=contact.created_at,
        updated_at=contact.updated_at,
    )


@router.post("/complete", response_model=UserSummary)
def complete_onboarding(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserSummary:
    if not current_user.phone_verified or not current_user.phone_e164:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parent phone must be verified with OTP before completing onboarding.",
        )

    child_ids = [r[0] for r in db.query(Child.id).filter(Child.owner_id == current_user.id).all()]
    if not child_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Create at least one child profile before completing onboarding.",
        )

    verified_guardians = (
        db.query(Contact)
        .filter(Contact.child_id.in_(child_ids), Contact.phone_verified == True)  # noqa: E712
        .count()
    )
    if verified_guardians < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verify at least one guardian phone number with OTP before completing onboarding.",
        )

    current_user.onboarding_completed = True
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    return _build_user_summary(db, current_user)
