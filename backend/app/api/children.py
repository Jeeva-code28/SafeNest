from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import check_child_access, get_current_user
from app.core.config import load_age_defaults
from app.core.database import get_db
from app.ml.baseline import MAD_TO_STD
from app.models import Alert, AlertFeedback, Baseline, SensorReading, User, WindowPrediction
from app.schemas import (
    BaselineEntryResponse,
    ChildResponse,
    DeleteChildDataResponse,
    LocationPointResponse,
    TrendPointResponse,
)
from app.services.dataset_service import delete_uploaded_files_for_child

router = APIRouter(prefix="/children", tags=["children"])


@router.get("/{child_id}", response_model=ChildResponse)
def get_child(
    child_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChildResponse:
    child = check_child_access(db, current_user, child_id)
    latest = (
        db.query(WindowPrediction)
        .filter(WindowPrediction.child_id == child.id)
        .order_by(WindowPrediction.window_end.desc())
        .first()
    )
    return ChildResponse(
        id=child.id,
        owner_id=child.owner_id,
        name=child.name,
        age=child.age,
        age_group=child.age_group,
        created_at=child.created_at,
        updated_at=child.updated_at,
        latest_status=latest.predicted_status if latest else None,  # type: ignore[arg-type]
        latest_timestamp=latest.window_end if latest else None,
        latest_reason=latest.reason if latest else None,
        latest_battery=latest.battery if latest else None,
    )


@router.get("/{child_id}/baseline", response_model=list[BaselineEntryResponse])
def get_child_baseline(
    child_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BaselineEntryResponse]:
    child = check_child_access(db, current_user, child_id)
    cfg = load_age_defaults()
    k = float(cfg["usual_range_mad_multiplier"])
    floor = float(cfg["min_mad_floor"]["hr"])

    rows = (
        db.query(Baseline)
        .filter(Baseline.child_id == child.id)
        .order_by(Baseline.activity, Baseline.time_bucket)
        .all()
    )
    result: list[BaselineEntryResponse] = []
    for r in rows:
        spread = k * MAD_TO_STD * max(r.hr_mad, floor)
        result.append(
            BaselineEntryResponse(
                child_id=r.child_id,
                activity=r.activity,
                time_bucket=r.time_bucket,
                hr_median=r.hr_median,
                hr_mad=r.hr_mad,
                hr_usual_min=round(max(30.0, r.hr_median - spread), 1),
                hr_usual_max=round(min(240.0, r.hr_median + spread), 1),
                spo2_median=r.spo2_median,
                spo2_mad=r.spo2_mad,
                temp_median=r.temp_median,
                temp_mad=r.temp_mad,
                sample_count=r.sample_count,
                is_default=r.is_default,
                updated_at=r.updated_at,
            )
        )
    return result


@router.get("/{child_id}/trends", response_model=list[TrendPointResponse])
def get_child_trends(
    child_id: str,
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[TrendPointResponse]:
    child = check_child_access(db, current_user, child_id)
    rows = (
        db.query(WindowPrediction)
        .filter(WindowPrediction.child_id == child.id)
        .order_by(WindowPrediction.window_end.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [
        TrendPointResponse(
            timestamp=r.window_end,
            status=r.predicted_status,  # type: ignore[arg-type]
            reason=r.reason,
            activity=r.activity,
            hr_mean=r.hr_mean if r.sensor_contact else None,
            hr_usual_min=r.hr_usual_min,
            hr_usual_max=r.hr_usual_max,
            spo2_min=r.spo2_min if r.sensor_contact else None,
            temp_diff=r.temp_diff if r.sensor_contact else None,
            geofence_distance=r.geofence_distance,
            time_outside=r.time_outside,
            speed=r.speed,
            anomaly_score=r.anomaly_score,
            battery=r.battery,
            sensor_contact=r.sensor_contact,
            alert_id=r.alert_id,
        )
        for r in rows
    ]


@router.get("/{child_id}/locations", response_model=list[LocationPointResponse])
def get_child_locations(
    child_id: str,
    limit: int = Query(default=200, ge=1, le=2000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[LocationPointResponse]:
    child = check_child_access(db, current_user, child_id)
    rows = (
        db.query(WindowPrediction)
        .filter(WindowPrediction.child_id == child.id)
        .order_by(WindowPrediction.window_end.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [
        LocationPointResponse(
            timestamp=r.window_end,
            latitude=r.latitude if r.gps_valid else None,
            longitude=r.longitude if r.gps_valid else None,
            gps_valid=r.gps_valid,
            geofence_distance=r.geofence_distance,
            time_outside=r.time_outside,
            speed=r.speed,
            activity=r.activity,
            status=r.predicted_status,  # type: ignore[arg-type]
        )
        for r in rows
    ]


@router.delete("/{child_id}/data", response_model=DeleteChildDataResponse)
def delete_child_data(
    child_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DeleteChildDataResponse:
    """Delete monitoring data & uploaded files for this child while preserving
    child profile, safe zones, and emergency contacts.
    """
    child = check_child_access(db, current_user, child_id)

    alert_ids = [r[0] for r in db.query(Alert.id).filter(Alert.child_id == child.id).all()]
    deleted_feedback = 0
    if alert_ids:
        deleted_feedback = (
            db.query(AlertFeedback)
            .filter(AlertFeedback.alert_id.in_(alert_ids))
            .delete(synchronize_session=False)
        )

    deleted_predictions = (
        db.query(WindowPrediction)
        .filter(WindowPrediction.child_id == child.id)
        .delete(synchronize_session=False)
    )
    deleted_readings = (
        db.query(SensorReading)
        .filter(SensorReading.child_id == child.id)
        .delete(synchronize_session=False)
    )
    deleted_baselines = (
        db.query(Baseline)
        .filter(Baseline.child_id == child.id)
        .delete(synchronize_session=False)
    )
    deleted_alerts = (
        db.query(Alert)
        .filter(Alert.child_id == child.id)
        .delete(synchronize_session=False)
    )
    deleted_files = delete_uploaded_files_for_child(db, child.id)

    db.commit()
    return DeleteChildDataResponse(
        child_id=child.id,
        deleted_sensor_readings=int(deleted_readings),
        deleted_window_predictions=int(deleted_predictions),
        deleted_baselines=int(deleted_baselines),
        deleted_alerts=int(deleted_alerts),
        deleted_alert_feedback=int(deleted_feedback),
        deleted_dataset_files=int(deleted_files),
        preserved_profile=True,
        preserved_zones=True,
        preserved_contacts=True,
    )
