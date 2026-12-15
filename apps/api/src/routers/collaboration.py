"""Authenticated real-time collaboration REST + WebSocket endpoints."""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections import deque
from typing import Any

import anyio
import structlog
from config import get_settings
from database import get_db, get_session_factory
from dependencies import get_current_user, require_workspace_read
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from models.user import User
from models.workspace import Workspace
from schemas.collaboration import (
    CollabKind,
    CollaborationPresenceCursor,
    CollaborationPresencePeer,
    CollaborationPresenceUpdate,
    CollaborationSnapshotResponse,
)
from services import collab_service
from services.auth_service import decode_token
from services.collab_hub import PeerConnection, RoomFullError, collab_hub
from services.collab_service import (
    CollaborationError,
    apply_ops,
    authorize_workspace_role,
    chat_root_in_workspace,
    get_snapshot,
)
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()
router = APIRouter(
    prefix="/workspaces/{workspace_id}/chats/{chat_id}/collaboration",
    tags=["Collaboration"],
)


def _ensure_enabled() -> None:
    if not collab_service.collaboration_enabled():
        raise HTTPException(status_code=404, detail="Collaboration is not enabled")


@router.get("", response_model=CollaborationSnapshotResponse)
async def read_collaboration_snapshot(
    workspace_id: str,
    chat_id: str,
    kind: CollabKind = Query(default="conversation"),
    current_user: User = Depends(get_current_user),
    _workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> CollaborationSnapshotResponse:
    _ensure_enabled()
    if not await chat_root_in_workspace(db, workspace_id, chat_id):
        raise HTTPException(status_code=404, detail="Chat not found in this workspace")
    role = await authorize_workspace_role(db, workspace_id, current_user.id)
    if role is None:
        raise HTTPException(status_code=404, detail="Workspace not found or access denied.")
    state, revision, ops = await get_snapshot(db, workspace_id, chat_id, kind)
    room = (workspace_id, chat_id, kind)
    await collab_hub.sweep(room)
    peer_payloads = [peer.payload() for peer in collab_hub.peers(room)]
    peers = [CollaborationPresencePeer.model_validate(payload) for payload in peer_payloads]
    return CollaborationSnapshotResponse(
        workspace_id=workspace_id,
        chat_id=chat_id,
        kind=kind,
        revision=revision,
        state=state,
        ops=ops,
        peers=peers,
        peer_count=len(peers),
        role=role,
    )


def _extract_ws_token(websocket: WebSocket) -> str | None:
    token = websocket.cookies.get("access_token")
    if token:
        return token
    authorization = websocket.headers.get("authorization") or ""
    if authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()
        if candidate:
            return candidate
    query_token = websocket.query_params.get("token")
    if query_token:
        return query_token.strip()
    return None


async def _resolve_ws_identity(
    workspace_id: str, chat_id: str, kind: str, token: str | None
) -> tuple[User, str] | None:
    if not token:
        return None
    try:
        payload = decode_token(token)
    except Exception:
        return None
    if payload.get("type") != "access":
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    async with get_session_factory()() as db:
        user = await db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        role = await authorize_workspace_role(db, workspace_id, user.id)
        if role is None:
            return None
        if not await chat_root_in_workspace(db, workspace_id, chat_id):
            return None
        db.expunge(user)
        return user, role


def _valid_cursor(cursor: CollaborationPresenceCursor | None) -> dict[str, float] | None:
    if cursor is None:
        return None
    if not (math.isfinite(cursor.x) and math.isfinite(cursor.y)):
        raise ValueError("Cursor coordinates must be finite")
    if abs(cursor.x) > 1_000_000 or abs(cursor.y) > 1_000_000:
        raise ValueError("Cursor coordinates out of bounds")
    return {"x": float(cursor.x), "y": float(cursor.y)}


def _rate_limited(times: deque[float], now: float, limit: int) -> bool:
    window = 60.0
    while times and times[0] < now - window:
        times.popleft()
    if len(times) >= limit:
        return True
    times.append(now)
    return False


async def _send_error(connection: PeerConnection, code: str, detail: str) -> None:
    await collab_hub.send(connection, {"type": "error", "code": code, "detail": detail})


async def _handle_presence(
    connection: PeerConnection, message: dict[str, Any]
) -> None:
    try:
        update = CollaborationPresenceUpdate.model_validate(message)
        fields = set(update.model_fields_set)
        if "cursor" in fields:
            connection.cursor = _valid_cursor(update.cursor)
        if "typing" in fields:
            connection.typing = bool(update.typing)
        if "focusNodeId" in fields or "focus_node_id" in fields:
            connection.focus_node_id = update.focus_node_id
    except Exception:
        await _send_error(connection, "invalid_presence", "Presence update is invalid")
        return
    await collab_hub.broadcast(
        connection.room,
        {"type": "presence", "event": "update", "peer": connection.payload()},
        exclude=connection.connection_id,
    )


async def _connection_loop(connection: PeerConnection) -> None:
    websocket = connection.websocket
    room = connection.room
    settings = get_settings()
    interval = max(
        0.05,
        min(settings.COLLAB_HEARTBEAT_SECONDS, settings.COLLAB_PRESENCE_TTL_SECONDS / 2.0),
    )
    while True:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=interval)
        except asyncio.TimeoutError:
            expired = await collab_hub.sweep(room)
            if collab_hub.get_connection(room, connection.connection_id) is None or any(
                peer.connection_id == connection.connection_id for peer in expired
            ):
                try:
                    await websocket.close(code=1008)
                except Exception:
                    pass
                return
            continue
        except WebSocketDisconnect:
            return
        except Exception:
            return

        frame_limit = settings.COLLAB_MAX_OP_BYTES * 2 + 1024
        if len(raw.encode("utf-8")) > frame_limit:
            await _send_error(connection, "message_too_large", "Message exceeds size limit")
            try:
                await websocket.close(code=1009)
            except Exception:
                pass
            return
        try:
            message = json.loads(raw)
        except Exception:
            await _send_error(connection, "invalid_json", "Message must be valid JSON")
            continue
        if not isinstance(message, dict):
            await _send_error(connection, "invalid_message", "Message must be a JSON object")
            continue

        now = time.monotonic()
        connection.last_seen = now
        await collab_hub.sweep(room, now=now)

        message_type = message.get("type")
        if message_type == "ping":
            await collab_hub.send(connection, {"type": "pong"})
            continue
        if message_type == "presence":
            if _rate_limited(
                connection.presence_times,
                now,
                settings.COLLAB_PRESENCE_RATE_LIMIT_PER_MINUTE,
            ):
                await _send_error(
                    connection, "presence_rate_limited", "Too many presence updates"
                )
                continue
            await _handle_presence(connection, message)
            continue
        if message_type in ("op", "ops"):
            if _rate_limited(connection.message_times, now, settings.COLLAB_RATE_LIMIT_PER_MINUTE):
                await _send_error(connection, "rate_limited", "Too many operation frames")
                continue
            if connection.role not in ("owner", "editor"):
                await _send_error(
                    connection, "forbidden", "Viewer role cannot modify collaborative state"
                )
                continue
            if message_type == "op":
                raw_ops = [message.get("op")]
            else:
                raw_ops = message.get("ops")
            if not isinstance(raw_ops, list) or not raw_ops:
                await _send_error(connection, "invalid_op", "Operations must be a non-empty list")
                continue
            if len(raw_ops) > settings.COLLAB_MAX_OPS_PER_FRAME:
                await _send_error(connection, "too_many_ops", "Too many operations in one frame")
                continue
            async with get_session_factory()() as db:
                try:
                    accepted = await apply_ops(
                        db,
                        connection.room[0],
                        connection.room[1],
                        connection.room[2],
                        connection.user_id,
                        raw_ops,
                    )
                    await db.commit()
                except CollaborationError as error:
                    await db.rollback()
                    await _send_error(connection, error.code, error.detail)
                    continue
                except Exception:
                    await db.rollback()
                    logger.warning(
                        "Collaboration op persistence failed",
                        workspace_id=connection.room[0],
                        chat_id=connection.room[1],
                    )
                    await _send_error(connection, "persistence_failed", "Could not persist op")
                    continue
            last_revision = 0
            for applied in accepted:
                last_revision = applied.revision
                await collab_hub.broadcast(
                    room,
                    {
                        "type": "op",
                        "op": applied.op,
                        "revision": applied.revision,
                        "authorId": connection.user_id,
                    },
                )
            await collab_hub.send(
                connection,
                {
                    "type": "ack",
                    "opIds": [applied.op["opId"] for applied in accepted],
                    "revision": last_revision,
                },
            )
            continue
        if _rate_limited(connection.message_times, now, settings.COLLAB_RATE_LIMIT_PER_MINUTE):
            await _send_error(connection, "rate_limited", "Too many messages")
            continue
        await _send_error(connection, "unknown_type", "Unknown collaboration message type")


@router.websocket("/ws")
async def collaboration_websocket(
    websocket: WebSocket,
    workspace_id: str,
    chat_id: str,
    kind: CollabKind = Query(default="conversation"),
) -> None:
    settings = get_settings()
    if not settings.COLLABORATION_ENABLED or kind not in ("conversation", "curriculum"):
        await websocket.close(code=1008)
        return
    token = _extract_ws_token(websocket)
    identity = await _resolve_ws_identity(workspace_id, chat_id, kind, token)
    if identity is None:
        await websocket.close(code=1008)
        return
    user, role = identity
    await websocket.accept()
    room = (workspace_id, chat_id, kind)
    display_name = user.full_name or user.email.split("@", 1)[0]
    try:
        connection = collab_hub.add_connection(
            room,
            websocket=websocket,
            user_id=user.id,
            display_name=display_name,
            role=role,
        )
    except RoomFullError:
        await websocket.send_json(
            {"type": "error", "code": "room_full", "detail": "Collaboration room is full"}
        )
        await websocket.close(code=1008)
        return

    try:
        async with get_session_factory()() as db:
            await collab_hub.sweep(room)
            state, revision, ops = await get_snapshot(db, workspace_id, chat_id, kind)
        peers = [
            peer.payload()
            for peer in collab_hub.peers(room, exclude=connection.connection_id)
        ]
        await collab_hub.send(
            connection,
            {
                "type": "snapshot",
                "state": state,
                "revision": revision,
                "ops": ops,
                "peers": peers,
                "self": connection.payload(),
                "role": role,
            },
        )
        await collab_hub.broadcast(
            room,
            {"type": "presence", "event": "join", "peer": connection.payload()},
            exclude=connection.connection_id,
        )
        await _connection_loop(connection)
    finally:
        with anyio.CancelScope(shield=True):
            await collab_hub.remove_connection(connection)
            try:
                await websocket.close(code=1000)
            except Exception:
                pass
