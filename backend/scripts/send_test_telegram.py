"""Manual one-shot Telegram backup alert smoke test.

Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from backend/.env and sends ONE
[TEST] Emergency alert message with a Google Maps link.
Never prints TELEGRAM_BOT_TOKEN.

Usage:
    cd d:\\SAFENEST\\backend
    .\\.venv\\Scripts\\python.exe scripts\\send_test_telegram.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.services.notification_service import TelegramNotifier, format_emergency_message


def main() -> int:
    settings = get_settings()
    notifier = TelegramNotifier(
        bot_token=settings.telegram_bot_token,
        chat_id=settings.telegram_chat_id,
    )
    if not notifier.configured:
        print("ERROR: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set in backend/.env.")
        return 1

    body = format_emergency_message(
        child_name="Test Child",
        reason="Manual Telegram backup alert check",
        timestamp=datetime.now(timezone.utc),
        latitude=12.971600,
        longitude=77.594600,
        is_test=True,
    )
    result = notifier.send_message(body)
    if result.ok:
        print(f"OK: [TEST] Telegram alert sent (message_id={result.message_id})")
        return 0
    print(f"FAILED: {result.error}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
