"""Persistence + authorization service for real-time collaboration."""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from config import get_settings
from models.collaboration import CollabDocument, CollabOp
from models.user import WorkspaceMember
from models.workspace import NodeModel, Workspace
from services import collab_crdt
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession


class CollaborationError(Exception):
    def __init__(self, code: str, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


@dataclass
class AppliedCollabOp:
    op: dict[str, Any]
    revision: int


_room_locks: dict[tuple[int, str, str, str], asyncio.Lock] = {}


def _room_lock(workspace_id: str, chat_id: str, kind: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = (id(loop), workspace_id, chat_id, kind)
    lock = _room_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _room_locks[key] = lock
    return lock


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def collaboration_enabled() -> bool:
    return bool(get_settings().COLLABORATION_ENABLED)


async def authorize_workspace_role(
    db: AsyncSession, workspace_id: str, user_id: str
) -> str | None:
    workspace = await db.scalar(
        select(Workspace).where(Workspace.id == workspace_id)
    )
    if workspace is None:
        return None
    if workspace.owner_id == user_id:
        return "owner"
    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        return None
    return str(member.role)


async def chat_root_in_workspace(db: AsyncSession, workspace_id: str, chat_id: str) -> bool:
    root_id = await db.scalar(
        select(NodeModel.id).where(
            NodeModel.id == chat_id,
            NodeModel.workspace_id == workspace_id,
            NodeModel.parent_id.is_(None),
        )
    )
    return root_id is not None


def normalize_ops(
    raw_ops: list[dict[str, Any]], *, actor_id: str
) -> list[dict[str, Any]]:
    settings = get_settings()
    normalized: list[dict[str, Any]] = []
    for raw in raw_ops:
        if not isinstance(raw, dict):
            raise CollaborationError("invalid_op", "Collaboration op must be an object", 422)
        try:
            op = collab_crdt.normalize_op(raw, actor_id=actor_id)
        except ValueError as error:
            raise CollaborationError("invalid_op", str(error), 422) from None
        encoded = json.dumps(op, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(encoded) > settings.COLLAB_MAX_OP_BYTES:
            raise CollaborationError("op_too_large", "Collaboration op exceeds size limit", 413)
        normalized.append(op)
    return normalized


async def get_snapshot(
    db: AsyncSession,
    workspace_id: str,
    chat_id: str,
    kind: str,
    *,
    limit: int = 100,
) -> tuple[dict[str, Any], int, list[dict[str, Any]]]:
    doc = await db.get(CollabDocument, (workspace_id, chat_id, kind))
    if doc is None:
        return collab_crdt.empty_state(), 0, []
    state = collab_crdt.normalize_state(doc.state)
    rows = list(
        (
            await db.scalars(
                select(CollabOp)
                .where(
                    CollabOp.workspace_id == workspace_id,
                    CollabOp.chat_id == chat_id,
                    CollabOp.doc_kind == kind,
                )
                .order_by(CollabOp.created_at.desc(), CollabOp.id.desc())
                .limit(limit)
            )
        ).all()
    )
    rows.reverse()
    ops: list[dict[str, Any]] = []
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        ops.append(
            {
                "opId": str(payload.get("opId", row.op_id)),
                "actorId": str(payload.get("actorId", row.actor_id)),
                "clock": int(payload.get("clock", row.clock)),
                "type": str(payload.get("type", row.op_type)),
                "field": str(payload.get("field", "")),
                "value": payload.get("value"),
            }
        )
    return state, int(doc.revision), ops


async def apply_ops(
    db: AsyncSession,
    workspace_id: str,
    chat_id: str,
    kind: str,
    actor_id: str,
    raw_ops: list[dict[str, Any]],
) -> list[AppliedCollabOp]:
    """Validate, dedupe and persist accepted ops; caller commits before broadcast."""
    normalized_ops = normalize_ops(raw_ops, actor_id=actor_id)
    if not normalized_ops:
        return []
    lock = _room_lock(workspace_id, chat_id, kind)
    async with lock:
        now = _utc_now()
        await db.execute(
            pg_insert(CollabDocument)
            .values(
                workspace_id=workspace_id,
                chat_id=chat_id,
                doc_kind=kind,
                revision=0,
                state=collab_crdt.empty_state(),
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing()
        )
        doc = await db.scalar(
            select(CollabDocument)
            .where(
                CollabDocument.workspace_id == workspace_id,
                CollabDocument.chat_id == chat_id,
                CollabDocument.doc_kind == kind,
            )
            .with_for_update()
        )
        if doc is None:
            raise CollaborationError("document_unavailable", "Collaboration document unavailable", 500)
        state = collab_crdt.normalize_state(doc.state)
        revision = int(doc.revision)
        accepted: list[AppliedCollabOp] = []
        for op in normalized_ops:
            existing_op = await db.scalar(select(CollabOp).where(CollabOp.op_id == op["opId"]))
            if existing_op is not None:
                if (
                    existing_op.workspace_id == workspace_id
                    and existing_op.chat_id == chat_id
                    and existing_op.doc_kind == kind
                ):
                    continue
                raise CollaborationError(
                    "op_conflict", "Collaboration op id belongs to another room", 409
                )
            next_state, applied = collab_crdt.apply_op(state, op)
            if not applied:
                continue
            state = next_state
            revision += 1
            db.add(
                CollabOp(
                    id=f"cop_{uuid.uuid4().hex[:16]}",
                    workspace_id=workspace_id,
                    chat_id=chat_id,
                    doc_kind=kind,
                    op_id=op["opId"],
                    actor_id=actor_id,
                    clock=int(op["clock"]),
                    op_type=str(op["type"]),
                    payload=op,
                    created_at=now,
                )
            )
            accepted.append(AppliedCollabOp(op=op, revision=revision))
        if accepted:
            doc.state = state
            doc.revision = revision
            doc.updated_at = now
            await db.flush()
            await compact_if_needed(db, workspace_id, chat_id, kind)
            # Commit while the per-room lock still protects revision ordering.
            await db.commit()
        return accepted


async def compact_if_needed(
    db: AsyncSession, workspace_id: str, chat_id: str, kind: str
) -> None:
    """Bound the append-only op log while keeping the compacted snapshot authoritative."""
    settings = get_settings()
    op_ids = list(
        (
            await db.scalars(
                select(CollabOp.id)
                .where(
                    CollabOp.workspace_id == workspace_id,
                    CollabOp.chat_id == chat_id,
                    CollabOp.doc_kind == kind,
                )
                .order_by(CollabOp.created_at, CollabOp.id)
            )
        ).all()
    )
    if len(op_ids) <= settings.COLLAB_OP_LOG_COMPACT_THRESHOLD:
        return
    remove_count = len(op_ids) - settings.COLLAB_OP_LOG_RETAIN
    if remove_count <= 0:
        return
    await db.execute(delete(CollabOp).where(CollabOp.id.in_(op_ids[:remove_count])))
    await db.flush()
