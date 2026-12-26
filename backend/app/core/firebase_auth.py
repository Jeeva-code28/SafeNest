from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_init_lock = threading.Lock()
_initialized = False


class FirebaseAuthError(Exception):
    """Raised when a Firebase ID token cannot be verified."""

    def __init__(self, message: str = "Invalid or expired Firebase ID token.") -> None:
        super().__init__(message)
        self.message = message


def _ensure_firebase_app():
    """Lazily initialize the default firebase-admin app once per process."""
    global _initialized
    import firebase_admin
    from firebase_admin import credentials

    if _initialized and firebase_admin._apps:
        return firebase_admin.get_app()

    with _init_lock:
        if firebase_admin._apps:
            _initialized = True
            return firebase_admin.get_app()

        settings = get_settings()
        raw_json = (settings.firebase_credentials_json or "").strip()
        cred_path = settings.resolve_path(settings.firebase_credentials_path)
        env_cred = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()

        if raw_json:
            try:
                cred_dict = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                raise FirebaseAuthError(
                    "FIREBASE_CREDENTIALS_JSON is not valid JSON."
                ) from exc
            cred = credentials.Certificate(cred_dict)
            app = firebase_admin.initialize_app(cred)
            logger.info("Initialized Firebase Admin using FIREBASE_CREDENTIALS_JSON env var.")
        elif cred_path.exists():
            cred = credentials.Certificate(str(cred_path))
            app = firebase_admin.initialize_app(cred)
            logger.info("Initialized Firebase Admin using service account file: %s", cred_path.name)
        elif env_cred:
            cred = credentials.Certificate(env_cred)
            app = firebase_admin.initialize_app(cred)
            logger.info("Initialized Firebase Admin using GOOGLE_APPLICATION_CREDENTIALS.")
        else:
            raise FirebaseAuthError(
                "Firebase Admin credentials are not configured on the server. "
                "Set FIREBASE_CREDENTIALS_JSON, place the JSON at "
                "backend/secrets/firebase-service-account.json, or set FIREBASE_CREDENTIALS_PATH."
            )

        _initialized = True
        return app


def verify_firebase_id_token(token: str) -> dict[str, Any]:
    """Verify a Firebase ID token (including revocation check) via firebase-admin.

    Returns decoded claims dict containing at least `uid` and `email`.
    Raises `FirebaseAuthError` for any missing/invalid/expired/revoked token.
    """
    if not token or not token.strip():
        raise FirebaseAuthError("Authentication token required.")

    _ensure_firebase_app()
    from firebase_admin import auth as fb_auth

    try:
        claims = fb_auth.verify_id_token(token.strip(), check_revoked=True)
    except fb_auth.RevokedIdTokenError as exc:
        raise FirebaseAuthError("Session has been revoked. Please sign in again.") from exc
    except fb_auth.ExpiredIdTokenError as exc:
        raise FirebaseAuthError("Session expired. Please sign in again.") from exc
    except fb_auth.UserDisabledError as exc:
        raise FirebaseAuthError("This user account has been disabled.") from exc
    except fb_auth.InvalidIdTokenError as exc:
        raise FirebaseAuthError("Invalid authentication token.") from exc
    except Exception as exc:
        logger.warning("Firebase token verification failed: %s", exc)
        raise FirebaseAuthError("Invalid or expired authentication token.") from exc

    uid = claims.get("uid") or claims.get("sub")
    if not uid:
        raise FirebaseAuthError("Token missing user identifier.")
    claims["uid"] = str(uid)
    return claims


def delete_firebase_user(firebase_uid: str) -> None:
    """Delete a user from Firebase Auth (idempotent if already removed)."""
    if not firebase_uid:
        return
    _ensure_firebase_app()
    from firebase_admin import auth as fb_auth

    try:
        fb_auth.delete_user(firebase_uid)
    except fb_auth.UserNotFoundError:
        logger.info("Firebase user %s already deleted.", firebase_uid)
