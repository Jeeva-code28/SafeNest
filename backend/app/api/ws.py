from __future__ import annotations

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.deps import get_or_provision_firebase_user
from app.core.database import get_session_factory
from app.core.firebase_auth import FirebaseAuthError, verify_firebase_id_token
from app.models import Child
from app.services.replay_service import ws_manager

router = APIRouter(tags=["websocket"])


def _extract_ws_token(websocket: WebSocket) -> str | None:
    token = websocket.query_params.get("token")
    if token:
        return token
    auth = websocket.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


@router.websocket("/ws/live/{child_id}")
async def ws_live(websocket: WebSocket, child_id: str) -> None:
    token = _extract_ws_token(websocket)
    if not token:
        await websocket.close(code=4401, reason="Firebase ID token required")
        return

    try:
        claims = verify_firebase_id_token(token)
    except FirebaseAuthError:
        await websocket.close(code=4401, reason="Invalid or expired token")
        return

    db = get_session_factory()()
    try:
        try:
            user = get_or_provision_firebase_user(db, claims)
        except HTTPException:
            await websocket.close(code=4403, reason="Forbidden")
            return

        child = db.query(Child).filter(Child.id == child_id).first()
        if child is None:
            await websocket.close(code=4404, reason="Child not found")
            return
        if user.role != "admin" and child.owner_id != user.id:
            await websocket.close(code=4403, reason="Forbidden")
            return
    finally:
        db.close()

    await ws_manager.connect(child_id, websocket)
    try:
        while True:
            # Keep socket alive; ignore client pings/messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(child_id, websocket)
    except Exception:
        await ws_manager.disconnect(child_id, websocket)
