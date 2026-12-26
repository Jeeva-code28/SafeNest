from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

BIGINT_PK = BigInteger().with_variant(Integer, "sqlite")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="parent")  # "parent" | "admin"
    phone_e164: Mapped[str | None] = mapped_column(String(20), nullable=True)
    phone_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    onboarding_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    children: Mapped[list[Child]] = relationship(back_populates="owner")


class Child(Base):
    __tablename__ = "children"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # matches CSV child_id
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    age_group: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner: Mapped[User | None] = relationship(back_populates="children")
    readings: Mapped[list[SensorReading]] = relationship(back_populates="child", cascade="all, delete-orphan")
    baselines: Mapped[list[Baseline]] = relationship(back_populates="child", cascade="all, delete-orphan")
    predictions: Mapped[list[WindowPrediction]] = relationship(back_populates="child", cascade="all, delete-orphan")
    zones: Mapped[list[Zone]] = relationship(back_populates="child", cascade="all, delete-orphan")
    contacts: Mapped[list[Contact]] = relationship(back_populates="child", cascade="all, delete-orphan")
    alerts: Mapped[list[Alert]] = relationship(back_populates="child", cascade="all, delete-orphan")


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    child_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="uploaded")
    validation_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    uploaded_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_datasets_uploaded_by_created_at", "uploaded_by", "created_at"),)


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id: Mapped[int] = mapped_column(BIGINT_PK, primary_key=True, autoincrement=True)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    age: Mapped[float | None] = mapped_column(Float, nullable=True)
    heart_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    spo2: Mapped[float | None] = mapped_column(Float, nullable=True)
    skin_temp: Mapped[float | None] = mapped_column(Float, nullable=True)
    acc_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    acc_std: Mapped[float | None] = mapped_column(Float, nullable=True)
    acc_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    jerk_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    gyro_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    activity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sensor_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    quality_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    battery: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Offline evaluation columns only — NEVER passed into feature extraction or live inference
    label: Mapped[str | None] = mapped_column(String(32), nullable=True)
    label_source: Mapped[str | None] = mapped_column(String(32), nullable=True)

    child: Mapped[Child] = relationship(back_populates="readings")

    __table_args__ = (Index("ix_sensor_readings_child_timestamp", "child_id", "timestamp"),)


class Baseline(Base):
    __tablename__ = "baselines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    activity: Mapped[str] = mapped_column(String(32), nullable=False)
    time_bucket: Mapped[str] = mapped_column(String(16), nullable=False)
    hr_median: Mapped[float] = mapped_column(Float, nullable=False)
    hr_mad: Mapped[float] = mapped_column(Float, nullable=False)
    spo2_median: Mapped[float] = mapped_column(Float, nullable=False)
    spo2_mad: Mapped[float] = mapped_column(Float, nullable=False)
    temp_median: Mapped[float] = mapped_column(Float, nullable=False)
    temp_mad: Mapped[float] = mapped_column(Float, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    child: Mapped[Child] = relationship(back_populates="baselines")

    __table_args__ = (
        UniqueConstraint("child_id", "activity", "time_bucket", name="uq_baselines_child_activity_bucket"),
    )


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)  # "Warning" | "Emergency"
    source: Mapped[str] = mapped_column(String(24), nullable=False)    # "model" | "safety_rule"
    rule_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")  # open|acknowledged|resolved
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledge_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    child: Mapped[Child] = relationship(back_populates="alerts")
    feedback_items: Mapped[list[AlertFeedback]] = relationship(back_populates="alert", cascade="all, delete-orphan")
    deliveries: Mapped[list[AlertDelivery]] = relationship(back_populates="alert", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_alerts_child_timestamp", "child_id", "timestamp"),
        Index("ix_alerts_status", "status"),
    )


class AlertFeedback(Base):
    __tablename__ = "alert_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label: Mapped[str] = mapped_column(String(24), nullable=False)  # "false_alarm" | "real"
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    alert: Mapped[Alert] = relationship(back_populates="feedback_items")

    __table_args__ = (UniqueConstraint("alert_id", "user_id", name="uq_alert_feedback_alert_user"),)


class WindowPrediction(Base):
    __tablename__ = "window_predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activity: Mapped[str] = mapped_column(String(32), nullable=False)
    hour: Mapped[int] = mapped_column(Integer, nullable=False)
    hr_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    hr_slope: Mapped[float | None] = mapped_column(Float, nullable=True)
    hr_diff_from_baseline: Mapped[float | None] = mapped_column(Float, nullable=True)
    hr_usual_min: Mapped[float] = mapped_column(Float, nullable=False)
    hr_usual_max: Mapped[float] = mapped_column(Float, nullable=False)
    spo2_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_diff: Mapped[float | None] = mapped_column(Float, nullable=True)
    acc_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    jerk_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    stillness_after_impact: Mapped[float | None] = mapped_column(Float, nullable=True)
    geofence_distance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    time_outside: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_status: Mapped[str] = mapped_column(String(16), nullable=False)  # Safe|Warning|Emergency
    model_probabilities: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    triggered_by: Mapped[str] = mapped_column(String(24), nullable=False)  # model|safety_rule|band_not_worn
    triggered_rule: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    top_shap_features: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    consecutive_risky_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alert_id: Mapped[str | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sensor_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    battery: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    child: Mapped[Child] = relationship(back_populates="predictions")

    __table_args__ = (Index("ix_window_predictions_child_window_end", "child_id", "window_end"),)


class Zone(Base):
    __tablename__ = "zones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    zone_type: Mapped[str] = mapped_column(String(24), nullable=False, default="safe")  # home|school|park|safe|restricted
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    radius_meters: Mapped[float] = mapped_column(Float, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    child: Mapped[Child] = relationship(back_populates="zones")

    __table_args__ = (Index("ix_zones_child_active", "child_id", "active"),)


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    child_id: Mapped[str] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    relationship_label: Mapped[str] = mapped_column("relationship", String(64), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    phone_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    notify_on_warning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_on_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    child: Mapped[Child] = relationship(back_populates="contacts")

    __table_args__ = (Index("ix_contacts_child_priority", "child_id", "priority"),)


class ReplaySession(Base):
    __tablename__ = "replay_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True)
    child_id: Mapped[str | None] = mapped_column(ForeignKey("children.id", ondelete="SET NULL"), nullable=True)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="idle")  # idle|running|paused|stopped|completed
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    battery_level: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    started_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (Index("ix_replay_sessions_state", "state"),)


class OtpVerification(Base):
    __tablename__ = "otp_verifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)  # "parent_phone" | "guardian_phone"
    phone_e164: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="mock")
    provider_sid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)  # sha256 for mock provider only
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending|verified|expired|locked
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (Index("ix_otp_user_phone_created", "user_id", "phone_e164", "created_at"),)


class AlertDelivery(Base):
    __tablename__ = "alert_deliveries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)  # "sms" | "telegram"
    recipient: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending|sent|failed|skipped
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    alert: Mapped[Alert] = relationship(back_populates="deliveries")

    __table_args__ = (
        UniqueConstraint("alert_id", "channel", "recipient", name="uq_alert_deliveries_alert_channel_recipient"),
    )
