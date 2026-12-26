from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import alerts, auth, children, contacts, datasets, onboarding, replay, ws, zones
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_session_factory, init_db
from app.models import User
from app.schemas import ClientConfigResponse
from app.services.replay_service import replay_service

settings = get_settings()
logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    settings.synthetic_path.mkdir(parents=True, exist_ok=True)
    settings.artifacts_path.mkdir(parents=True, exist_ok=True)

    init_db()
    replay_service.reload_predictor()

    yield

    db = get_session_factory()()
    try:
        await replay_service.stop(db)
    finally:
        db.close()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="SafeNest child safety monitoring prototype backend (CSV replay + ML + WebSocket).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(onboarding.router)
app.include_router(datasets.router)
app.include_router(replay.router)
app.include_router(children.router)
app.include_router(zones.router)
app.include_router(contacts.router)
app.include_router(alerts.router)
app.include_router(ws.router)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@app.get("/config/client", response_model=ClientConfigResponse, tags=["system"])
def client_config(_current_user: User = Depends(get_current_user)) -> ClientConfigResponse:
    """Return non-secret client configuration (Test Mode dialer override)."""
    active = get_settings()
    return ClientConfigResponse(
        test_phone_number=active.test_phone_number.strip() or None,
    )
