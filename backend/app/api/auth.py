from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.firebase_auth import FirebaseAuthError, delete_firebase_user
from app.models import Alert, AlertFeedback, Baseline, Child, SensorReading, User, WindowPrediction
from app.schemas import DeleteAccountResponse, UserSummary
from app.services.dataset_service import delete_uploaded_files_for_child

router = APIRouter(prefix="/auth", tags=["auth"])


def get_firebase_user_deleter() -> Callable[[str], None]:
    """Dependency providing Firebase Auth user deletion (overridable in tests)."""
    return delete_firebase_user


def _build_user_summary(db: Session, user: User) -> UserSummary:
    child_ids = [r[0] for r in db.query(Child.id).filter(Child.owner_id == user.id).all()]
    return UserSummary(
        id=user.id,
        firebase_uid=user.firebase_uid,
        email=user.email,
        full_name=user.full_name,
        role=user.role,  # type: ignore[arg-type]
        phone_e164=user.phone_e164,
        phone_verified=bool(user.phone_verified),
        onboarding_completed=bool(user.onboarding_completed),
        child_ids=child_ids,
    )


@router.get("/me", response_model=UserSummary)
def get_me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserSummary:
    """Return the signed-in user's server-verified profile and role."""
    return _build_user_summary(db, current_user)


@router.delete("/me", response_model=DeleteAccountResponse)
def delete_me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    delete_fb_user: Callable[[str], None] = Depends(get_firebase_user_deleter),
) -> DeleteAccountResponse:
    """Delete the current user's account, owned children's data, and Firebase user."""
    firebase_uid = current_user.firebase_uid
    owned_children = db.query(Child).filter(Child.owner_id == current_user.id).all()
    deleted_files = 0
    deleted_children = len(owned_children)

    for child in owned_children:
        alert_ids = [r[0] for r in db.query(Alert.id).filter(Alert.child_id == child.id).all()]
        if alert_ids:
            db.query(AlertFeedback).filter(AlertFeedback.alert_id.in_(alert_ids)).delete(
                synchronize_session=False
            )
        db.query(WindowPrediction).filter(WindowPrediction.child_id == child.id).delete(
            synchronize_session=False
        )
        db.query(SensorReading).filter(SensorReading.child_id == child.id).delete(
            synchronize_session=False
        )
        db.query(Baseline).filter(Baseline.child_id == child.id).delete(
            synchronize_session=False
        )
        db.query(Alert).filter(Alert.child_id == child.id).delete(
            synchronize_session=False
        )
        deleted_files += delete_uploaded_files_for_child(db, child.id)
        db.delete(child)

    # Also remove any feedback authored by this user on other records (cascade handles rest)
    db.query(AlertFeedback).filter(AlertFeedback.user_id == current_user.id).delete(
        synchronize_session=False
    )
    db.delete(current_user)
    db.commit()

    fb_deleted = False
    if firebase_uid:
        try:
            delete_fb_user(firebase_uid)
            fb_deleted = True
        except FirebaseAuthError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Local data deleted, but Firebase account deletion failed: {exc.message}",
            ) from None

    return DeleteAccountResponse(
        deleted=True,
        deleted_children=deleted_children,
        deleted_dataset_files=deleted_files,
        firebase_user_deleted=fb_deleted,
    )
