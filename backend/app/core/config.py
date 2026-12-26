from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "SafeNest Backend"
    environment: str = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://safenest:safenest_dev_password@localhost:5432/safenest"

    # Firebase Authentication (server-side verification via firebase-admin)
    firebase_credentials_path: str = "secrets/firebase-service-account.json"
    # Optional raw JSON string for PaaS hosts (Render/Railway/Koyeb) without mounted files
    firebase_credentials_json: str = ""
    admin_email_allowlist: str = ""

    # OTP verification provider (Phase 2): "mock" (dev/tests) or "twilio_verify"
    otp_provider: str = "mock"
    otp_expiry_minutes: int = 10
    otp_max_attempts: int = 5
    otp_max_sends_per_hour: int = 5
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_verify_service_sid: str = ""

    # Emergency SMS & Telegram Backup (Phase 3)
    sms_provider: str = "mock"  # "mock" | "twilio"
    twilio_from_number: str = ""
    sms_max_retries: int = 3
    sms_retry_base_seconds: float = 2.0
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Test Mode (Phase 4): always forced on for CSV replay data
    test_phone_number: str = ""

    # Legacy JWT / demo settings kept optional for backward-compatible tests/tools
    jwt_secret_key: str = "change-me-to-a-long-random-secret-key-at-least-32-chars"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    demo_admin_email: str = "admin@safenest.local"
    demo_admin_password: str = ""
    demo_admin_name: str = "SafeNest Admin"

    demo_parent_email: str = "parent@safenest.local"
    demo_parent_password: str = ""
    demo_parent_name: str = "Demo Parent"
    demo_child_id: str = "child_01"
    demo_child_name: str = "Aarav"
    demo_child_age: int = 7

    max_upload_size_mb: int = 50
    upload_dir: str = "data/uploads"
    synthetic_data_dir: str = "data/synthetic"
    artifacts_dir: str = "artifacts"

    safety_rules_path: str = "config/safety_rules.yaml"
    age_defaults_path: str = "config/age_defaults.yaml"

    cors_origins: str = "http://localhost:8080,http://127.0.0.1:8080"

    replay_default_speed: float = 1.0
    replay_max_speed: float = 120.0
    replay_initial_battery: float = 100.0
    replay_battery_drain_per_hour: float = 2.2

    def resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        return p if p.is_absolute() else (BACKEND_ROOT / p)

    @property
    def admin_email_set(self) -> set[str]:
        return {
            item.strip().lower()
            for item in self.admin_email_allowlist.split(",")
            if item.strip()
        }

    def is_admin_email(self, email: str | None) -> bool:
        if not email:
            return False
        return email.strip().lower() in self.admin_email_set

    @property
    def upload_path(self) -> Path:
        return self.resolve_path(self.upload_dir)

    @property
    def synthetic_path(self) -> Path:
        return self.resolve_path(self.synthetic_data_dir)

    @property
    def artifacts_path(self) -> Path:
        return self.resolve_path(self.artifacts_dir)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def load_safety_rules() -> dict[str, Any]:
    path = get_settings().resolve_path(get_settings().safety_rules_path)
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def load_age_defaults() -> dict[str, Any]:
    path = get_settings().resolve_path(get_settings().age_defaults_path)
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_age_group(age: float | int) -> str:
    cfg = load_age_defaults()["age_groups"]
    for group_name, bounds in cfg.items():
        if bounds["min_age"] <= age <= bounds["max_age"]:
            return group_name
    if age < 1:
        return "toddler"
    return "preteen"


def resolve_time_bucket(hour: int) -> str:
    buckets = load_age_defaults()["time_buckets"]
    h = int(hour) % 24
    for bucket_name, hours in buckets.items():
        if h in hours:
            return bucket_name
    return "afternoon"
