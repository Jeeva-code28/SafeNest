from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StatusType = Literal["Safe", "Warning", "Emergency"]
RoleType = Literal["parent", "admin"]
ZoneType = Literal["home", "school", "park", "safe", "restricted"]
AlertFeedbackLabel = Literal["false_alarm", "real"]


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    firebase_uid: str | None = None
    email: str
    full_name: str
    role: RoleType
    phone_e164: str | None = None
    phone_verified: bool = False
    onboarding_completed: bool = False
    child_ids: list[str] = Field(default_factory=list)


class OnboardingStatusResponse(BaseModel):
    phone_e164: str | None = None
    phone_verified: bool = False
    child_ids: list[str] = Field(default_factory=list)
    verified_guardian_count: int = 0
    onboarding_completed: bool = False


class PhoneOtpSendRequest(BaseModel):
    phone: str = Field(..., min_length=4, max_length=24)


class PhoneOtpVerifyRequest(BaseModel):
    phone: str = Field(..., min_length=4, max_length=24)
    code: str = Field(..., min_length=4, max_length=10)


class OtpSentResponse(BaseModel):
    sent: bool = True
    phone_e164: str
    expires_in_minutes: int
    provider: str


class OnboardingChildRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    age: int = Field(..., ge=1, le=17)
    child_id: str | None = Field(default=None, max_length=64)


class GuardianOtpSendRequest(BaseModel):
    child_id: str = Field(..., min_length=1, max_length=64)
    phone: str = Field(..., min_length=4, max_length=24)


class GuardianVerifyAddRequest(BaseModel):
    child_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    relationship: str = Field(..., min_length=1, max_length=64)
    phone: str = Field(..., min_length=4, max_length=24)
    code: str = Field(..., min_length=4, max_length=10)
    email: str | None = Field(default=None, max_length=255)
    priority: int = Field(default=1, ge=1, le=20)


class DeleteAccountResponse(BaseModel):
    deleted: bool = True
    deleted_children: int = 0
    deleted_dataset_files: int = 0
    firebase_user_deleted: bool = True


class ChildResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str | None
    name: str
    age: int
    age_group: str
    created_at: datetime
    updated_at: datetime
    latest_status: StatusType | None = None
    latest_timestamp: datetime | None = None
    latest_reason: str | None = None
    latest_battery: float | None = None


class BaselineEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    child_id: str
    activity: str
    time_bucket: str
    hr_median: float
    hr_mad: float
    hr_usual_min: float
    hr_usual_max: float
    spo2_median: float
    spo2_mad: float
    temp_median: float
    temp_mad: float
    sample_count: int
    is_default: bool
    updated_at: datetime


class TrendPointResponse(BaseModel):
    timestamp: datetime
    status: StatusType
    reason: str
    activity: str
    hr_mean: float | None
    hr_usual_min: float
    hr_usual_max: float
    spo2_min: float | None
    temp_diff: float | None
    geofence_distance: float
    time_outside: float
    speed: float
    anomaly_score: float | None
    battery: float
    sensor_contact: bool
    alert_id: str | None


class LocationPointResponse(BaseModel):
    timestamp: datetime
    latitude: float | None
    longitude: float | None
    gps_valid: bool
    geofence_distance: float
    time_outside: float
    speed: float
    activity: str | None
    status: StatusType | None = None


class ZoneBase(BaseModel):
    child_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    zone_type: ZoneType = "safe"
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    radius_meters: float = Field(..., gt=0.0, le=50000.0)
    active: bool = True


class ZoneCreate(ZoneBase):
    pass


class ZoneUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    zone_type: ZoneType | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    radius_meters: float | None = Field(default=None, gt=0.0, le=50000.0)
    active: bool | None = None


class ZoneResponse(ZoneBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class ContactBase(BaseModel):
    child_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    relationship: str = Field(..., min_length=1, max_length=64)
    phone: str = Field(..., min_length=3, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    priority: int = Field(default=1, ge=1, le=20)
    notify_on_warning: bool = False
    notify_on_emergency: bool = True


class ContactCreate(ContactBase):
    pass


class ContactUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    relationship: str | None = Field(default=None, min_length=1, max_length=64)
    phone: str | None = Field(default=None, min_length=3, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    priority: int | None = Field(default=None, ge=1, le=20)
    notify_on_warning: bool | None = None
    notify_on_emergency: bool | None = None


class ContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    child_id: str
    name: str
    relationship: str
    phone: str
    phone_verified: bool = False
    verified_at: datetime | None = None
    email: str | None
    priority: int
    notify_on_warning: bool
    notify_on_emergency: bool
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class AlertFeedbackCreate(BaseModel):
    label: AlertFeedbackLabel
    comment: str | None = Field(default=None, max_length=1000)


class AlertFeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    alert_id: str
    user_id: str
    label: AlertFeedbackLabel
    comment: str | None
    created_at: datetime


class AlertAcknowledgeRequest(BaseModel):
    note: str = Field(default="I'm checking", max_length=255)


class AlertDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    alert_id: str
    channel: Literal["sms", "telegram"]
    recipient: str
    provider: str
    status: Literal["pending", "sent", "failed", "skipped"]
    attempt_count: int
    provider_message_id: str | None = None
    last_error: str | None = None
    is_test: bool = False
    sent_at: datetime | None = None


class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    child_id: str
    timestamp: datetime
    severity: Literal["Warning", "Emergency"]
    source: Literal["model", "safety_rule"]
    rule_name: str | None
    reason: str
    status: Literal["open", "acknowledged", "resolved"]
    is_test: bool = False
    latitude: float | None = None
    longitude: float | None = None
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    acknowledge_note: str | None
    created_at: datetime
    feedback: list[AlertFeedbackResponse] = Field(default_factory=list)
    deliveries: list[AlertDeliveryResponse] = Field(default_factory=list)


class DatasetUploadResponse(BaseModel):
    id: str
    filename: str
    size_bytes: int
    row_count: int
    child_ids: list[str]
    status: str
    validation_summary: dict
    created_at: datetime


class ReplayStartRequest(BaseModel):
    dataset_id: str | None = None
    child_id: str | None = None
    speed: float | None = Field(default=None, gt=0.0, le=120.0)


class ReplaySpeedRequest(BaseModel):
    speed: float = Field(..., gt=0.0, le=120.0)


class ReplayStatusResponse(BaseModel):
    session_id: str | None = None
    dataset_id: str | None = None
    child_id: str | None = None
    state: str
    is_test: bool = True
    test_phone_number: str | None = None
    speed: float
    current_index: int
    total_rows: int
    current_timestamp: datetime | None = None
    battery_level: float


class ClientConfigResponse(BaseModel):
    test_phone_number: str | None = None


class DeleteChildDataResponse(BaseModel):
    child_id: str
    deleted_sensor_readings: int
    deleted_window_predictions: int
    deleted_baselines: int
    deleted_alerts: int
    deleted_alert_feedback: int
    deleted_dataset_files: int
    preserved_profile: bool = True
    preserved_zones: bool = True
    preserved_contacts: bool = True


class LiveMessage(BaseModel):
    """Exact WebSocket contract consumed by the Flutter parent app."""

    child_id: str
    timestamp: str
    status: StatusType
    reason: str
    alert_id: str | None = None
    heart_rate: float | None = None
    hr_usual_min: float
    hr_usual_max: float
    spo2: float | None = None
    skin_temp: float | None = None
    activity: str
    latitude: float | None = None
    longitude: float | None = None
    gps_valid: bool
    sensor_contact: bool
    battery: float
    is_test: bool = True
    test_phone_number: str | None = None
