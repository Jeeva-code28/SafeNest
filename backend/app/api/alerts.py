from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import check_child_access, get_accessible_child_ids, get_current_user
from app.core.database import get_db
from app.models import Alert, User
from app.schemas import (
    AlertAcknowledgeRequest,
    AlertDeliveryResponse,
    AlertFeedbackCreate,
    AlertFeedbackResponse,
    AlertResponse,
)
from app.services.alert_service import acknowledge_alert, upsert_alert_feedback

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _to_response(alert: Alert) -> AlertResponse:
    return AlertResponse(
        id=alert.id,
        child_id=alert.child_id,
        timestamp=alert.timestamp,
        severity=alert.severity,  # type: ignore[arg-type]
        source=alert.source,      # type: ignore[arg-type]
        rule_name=alert.rule_name,
        reason=alert.reason,
        status=alert.status,      # type: ignore[arg-type]
        is_test=bool(alert.is_test),
        latitude=alert.latitude,
        longitude=alert.longitude,
        acknowledged_by=alert.acknowledged_by,
        acknowledged_at=alert.acknowledged_at,
        acknowledge_note=alert.acknowledge_note,
        created_at=alert.created_at,
        feedback=[AlertFeedbackResponse.model_validate(f) for f in alert.feedback_items],
        deliveries=[AlertDeliveryResponse.model_validate(d) for d in alert.deliveries],
    )


@router.get("", response_model=list[AlertResponse])
def list_alerts(
    child_id: str | None = Query(default=None),
    alert_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AlertResponse]:
    q = db.query(Alert)
    if child_id is not None:
        check_child_access(db, current_user, child_id)
        q = q.filter(Alert.child_id == child_id)
    else:
        allowed = get_accessible_child_ids(db, current_user)
        if allowed is not None:
            q = q.filter(Alert.child_id.in_(allowed)) if allowed else q.filter(False)
    if alert_status is not None:
        q = q.filter(Alert.status == alert_status)
    rows = q.order_by(Alert.timestamp.desc()).limit(limit).all()
    return [_to_response(a) for a in rows]


@router.post("/{alert_id}/acknowledge", response_model=AlertResponse)
def acknowledge(
    alert_id: str,
    payload: AlertAcknowledgeRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AlertResponse:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    check_child_access(db, current_user, alert.child_id)
    note = payload.note if payload else "I'm checking"
    updated = acknowledge_alert(db, alert, current_user, note=note)
    return _to_response(updated)


@router.post("/{alert_id}/feedback", response_model=AlertFeedbackResponse)
def submit_feedback(
    alert_id: str,
    payload: AlertFeedbackCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AlertFeedbackResponse:
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    check_child_access(db, current_user, alert.child_id)
    fb = upsert_alert_feedback(db, alert, current_user, label=payload.label, comment=payload.comment)
    return AlertFeedbackResponse.model_validate(fb)
