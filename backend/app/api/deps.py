from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.firebase_auth import FirebaseAuthError, verify_firebase_id_token
from app.models import Child, User

bearer_scheme = HTTPBearer(auto_error=False)

TokenVerifier = Callable[[str], dict[str, Any]]


def get_token_verifier() -> TokenVerifier:
    """Dependency providing Firebase ID token verification (overridable in tests)."""
    return verify_firebase_id_token


def get_or_provision_firebase_user(db: Session, claims: dict[str, Any]) -> User:
    """Resolve or auto-provision a SafeNest user from verified Firebase claims.

    Roles are enforced strictly server-side:
      - emails in `ADMIN_EMAIL_ALLOWLIST` receive role `"admin"`
      - every other user receives role `"parent"`
    """
    uid = str(claims.get("uid") or "").strip()
    email = str(claims.get("email") or "").strip().lower()
    email_verified = bool(claims.get("email_verified", False))

    if not uid or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase token is missing required uid or email.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A verified Google email address is required.",
        )

    settings = get_settings()
    assigned_role = "admin" if settings.is_admin_email(email) else "parent"
    display_name = str(claims.get("name") or email.split("@")[0] or "Parent").strip()[:120]

    user = db.query(User).filter(User.firebase_uid == uid).first()
    if user is None:
        user = db.query(User).filter(User.email == email).first()
        if user is not None:
            # Link existing DB user matching the verified email on first Google sign-in
            user.firebase_uid = uid

    if user is None:
        user = User(
            firebase_uid=uid,
            email=email,
            password_hash=None,
            full_name=display_name,
            role=assigned_role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    changed = False
    if user.role != assigned_role:
        user.role = assigned_role
        changed = True
    if not user.full_name and display_name:
        user.full_name = display_name
        changed = True
    if user.email != email:
        user.email = email
        changed = True
    if changed:
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    verify_token: TokenVerifier = Depends(get_token_verifier),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = verify_token(credentials.credentials)
    except FirebaseAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=exc.message,
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return get_or_provision_firebase_user(db, claims)


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required.",
        )
    return current_user


def check_child_access(db: Session, user: User, child_id: str) -> Child:
    child = db.query(Child).filter(Child.id == child_id).first()
    if child is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Child '{child_id}' not found.",
        )
    if user.role == "admin":
        return child
    if child.owner_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this child's data.",
        )
    return child


def get_accessible_child_ids(db: Session, user: User) -> list[str] | None:
    """Return None for admin (all children) or list of owned child_ids for parent."""
    if user.role == "admin":
        return None
    rows = db.query(Child.id).filter(Child.owner_id == user.id).all()
    return [r[0] for r in rows]
