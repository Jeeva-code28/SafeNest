from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import check_child_access, get_accessible_child_ids, get_current_user
from app.core.database import get_db
from app.models import User, Zone
from app.schemas import ZoneCreate, ZoneResponse, ZoneUpdate

router = APIRouter(prefix="/zones", tags=["zones"])


@router.get("", response_model=list[ZoneResponse])
def list_zones(
    child_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ZoneResponse]:
    q = db.query(Zone)
    if child_id is not None:
        check_child_access(db, current_user, child_id)
        q = q.filter(Zone.child_id == child_id)
    else:
        allowed = get_accessible_child_ids(db, current_user)
        if allowed is not None:
            q = q.filter(Zone.child_id.in_(allowed)) if allowed else q.filter(False)
    return [ZoneResponse.model_validate(z) for z in q.order_by(Zone.created_at.desc()).all()]


@router.post("", response_model=ZoneResponse, status_code=status.HTTP_201_CREATED)
def create_zone(
    payload: ZoneCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ZoneResponse:
    check_child_access(db, current_user, payload.child_id)
    zone = Zone(
        child_id=payload.child_id,
        name=payload.name,
        zone_type=payload.zone_type,
        latitude=payload.latitude,
        longitude=payload.longitude,
        radius_meters=payload.radius_meters,
        active=payload.active,
        created_by=current_user.id,
    )
    db.add(zone)
    db.commit()
    db.refresh(zone)
    return ZoneResponse.model_validate(zone)


@router.get("/{zone_id}", response_model=ZoneResponse)
def get_zone(
    zone_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ZoneResponse:
    zone = db.query(Zone).filter(Zone.id == zone_id).first()
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")
    check_child_access(db, current_user, zone.child_id)
    return ZoneResponse.model_validate(zone)


def _apply_zone_update(zone: Zone, payload: ZoneUpdate, db: Session) -> ZoneResponse:
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(zone, k, v)
    db.add(zone)
    db.commit()
    db.refresh(zone)
    return ZoneResponse.model_validate(zone)


@router.put("/{zone_id}", response_model=ZoneResponse)
def replace_zone(
    zone_id: str,
    payload: ZoneUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ZoneResponse:
    zone = db.query(Zone).filter(Zone.id == zone_id).first()
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")
    check_child_access(db, current_user, zone.child_id)
    return _apply_zone_update(zone, payload, db)


@router.patch("/{zone_id}", response_model=ZoneResponse)
def update_zone(
    zone_id: str,
    payload: ZoneUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ZoneResponse:
    zone = db.query(Zone).filter(Zone.id == zone_id).first()
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")
    check_child_access(db, current_user, zone.child_id)
    return _apply_zone_update(zone, payload, db)


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_zone(
    zone_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    zone = db.query(Zone).filter(Zone.id == zone_id).first()
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")
    check_child_access(db, current_user, zone.child_id)
    db.delete(zone)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
