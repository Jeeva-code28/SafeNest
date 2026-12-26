from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import User
from app.schemas import ReplaySpeedRequest, ReplayStartRequest, ReplayStatusResponse
from app.services.replay_service import replay_service

router = APIRouter(prefix="/replay", tags=["replay"])


@router.get("/status", response_model=ReplayStatusResponse)
def get_replay_status(_admin: User = Depends(require_admin)) -> ReplayStatusResponse:
    return ReplayStatusResponse(**replay_service.get_status())


@router.post("/start", response_model=ReplayStatusResponse)
async def start_replay(
    payload: ReplayStartRequest | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> ReplayStatusResponse:
    body = payload or ReplayStartRequest()
    try:
        st = await replay_service.start(
            db=db,
            actor_id=admin.id,
            dataset_id=body.dataset_id,
            child_id=body.child_id,
            speed=body.speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    return ReplayStatusResponse(**st)


@router.post("/pause", response_model=ReplayStatusResponse)
async def pause_replay(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> ReplayStatusResponse:
    return ReplayStatusResponse(**(await replay_service.pause(db)))


@router.post("/stop", response_model=ReplayStatusResponse)
async def stop_replay(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> ReplayStatusResponse:
    return ReplayStatusResponse(**(await replay_service.stop(db)))


@router.post("/speed", response_model=ReplayStatusResponse)
def set_replay_speed(
    payload: ReplaySpeedRequest,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
) -> ReplayStatusResponse:
    return ReplayStatusResponse(**replay_service.set_speed(payload.speed, db))
