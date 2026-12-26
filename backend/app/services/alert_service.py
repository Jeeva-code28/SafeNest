from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Alert, AlertFeedback, User


def create_alert(
    db: Session,
    child_id: str,
    timestamp: datetime,
    severity: str,
    source: str,
    reason: str,
    rule_name: str | None = None,
    is_test: bool = False,
    latitude: float | None = None,
    longitude: float | None = None,
) -> Alert:
    alert = Alert(
        child_id=child_id,
        timestamp=timestamp,
        severity=severity,
        source=source,
        rule_name=rule_name,
        reason=reason,
        status="open",
        is_test=is_test,
        latitude=latitude,
        longitude=longitude,
    )
    db.add(alert)
    db.flush()
    return alert


def acknowledge_alert(db: Session, alert: Alert, user: User, note: str = "I'm checking") -> Alert:
    alert.status = "acknowledged"
    alert.acknowledged_by = user.id
    alert.acknowledged_at = datetime.now(timezone.utc)
    alert.acknowledge_note = note
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def upsert_alert_feedback(
    db: Session,
    alert: Alert,
    user: User,
    label: str,
    comment: str | None = None,
) -> AlertFeedback:
    fb = (
        db.query(AlertFeedback)
        .filter(AlertFeedback.alert_id == alert.id, AlertFeedback.user_id == user.id)
        .first()
    )
    if fb is None:
        fb = AlertFeedback(
            alert_id=alert.id,
            user_id=user.id,
            label=label,
            comment=comment,
        )
        db.add(fb)
    else:
        fb.label = label
        fb.comment = comment
        db.add(fb)
    db.commit()
    db.refresh(fb)
    return fb
