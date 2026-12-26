"""Manual one-shot real SMS smoke test (Phase 5).

Reads TWILIO_* and TEST_PHONE_NUMBER from backend/.env and sends ONE [TEST] SMS.
Never prints TWILIO_AUTH_TOKEN.

Usage:
    cd d:\\SAFENEST\\backend
    .\\.venv\\Scripts\\python.exe scripts\\send_test_sms.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

# Ensure backend root is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services.notification_service import TwilioSmsProvider, format_emergency_message


def main() -> int:
    settings = get_settings()
    to_number = settings.test_phone_number.strip()
    if not to_number:
        print("ERROR: TEST_PHONE_NUMBER is empty in backend/.env.")
        return 1
    if not (settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number):
        print("ERROR: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER must be set in backend/.env.")
        return 1

    provider = TwilioSmsProvider(
        account_sid=settings.twilio_account_sid,
        auth_token=settings.twilio_auth_token,
        from_number=settings.twilio_from_number,
    )
    body = format_emergency_message(
        child_name="Test Child",
        reason="Manual Phase 5 SMS connectivity check",
        timestamp=datetime.now(timezone.utc),
        latitude=12.971600,
        longitude=77.594600,
        is_test=True,
    )
    result = provider.send_sms(to_number, body)
    if result.ok:
        print(f"OK: [TEST] SMS sent to {to_number} (sid={result.message_id})")
        return 0
    print(f"FAILED: {result.error}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
