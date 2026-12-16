"""Append-only, tamper-evident audit log service (Enterprise 3.2).

Entries form one global SHA-256 hash chain ordered by ``sequence``. Appends
take a transaction-scoped PostgreSQL advisory lock so concurrent writers cannot
fork the chain, and every append updates the single-row ``AuditChainHead``
anchor in the caller's transaction. Verification replays the whole chain and
compares the replayed tail with the anchor to detect row edits, deletions, or
tail truncation.

Only safe summaries and allowlisted metadata belong in entries: content bodies,
highlighted context, passwords, tokens, API keys, and encryption key material
must never be passed here. Metadata is defensively redacted and bounded.
"""

import hashlib
import json
import math
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from config import get_settings
from models.audit import AuditChainHead, AuditLogEntry
from models.workspace import Workspace
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

GENESIS_HASH = "0" * 64
AUDIT_CHAIN_HEAD_ID = "global"
# Fixed PostgreSQL advisory lock key for the global audit chain (fits bigint).
AUDIT_CHAIN_LOCK_KEY = 0x4155444954

MAX_SUMMARY_LENGTH = 500
MAX_METADATA_STRING = 300
MAX_METADATA_ITEMS = 50
MAX_METADATA_DEPTH = 4

_REDACTED_KEY_MARKERS = (
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "master_key",
    "wrapped_dek",
    "plaintext_dek",
    "private_key",
    "credential",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def compute_entry_hash(
    *,
    sequence: int,
    prev_hash: str,
    workspace_id: str,
    actor_id: Optional[str],
    action: str,
    target_type: Optional[str],
    target_id: Optional[str],
    summary: str,
    metadata: Dict[str, Any],
    created_at: datetime,
) -> str:
    """Return the canonical SHA-256 hash for an audit entry."""
    payload = {
        "sequence": sequence,
        "prev_hash": prev_hash,
        "workspace_id": workspace_id,
        "actor_id": actor_id,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "summary": summary,
        "metadata": metadata,
        "created_at": _canonical_timestamp(created_at),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _redact_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_")
    if normalized == "dek":
        return True
    return any(marker in normalized for marker in _REDACTED_KEY_MARKERS)


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, str):
        return value[:MAX_METADATA_STRING]
    if depth >= MAX_METADATA_DEPTH:
        return "[truncated]"
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_value(item, depth + 1) for item in list(value)[:MAX_METADATA_ITEMS]]
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for raw_key, item in list(value.items())[:MAX_METADATA_ITEMS]:
            key = str(raw_key)
            if _redact_key(key):
                result[key] = "[redacted]"
            else:
                result[key] = _sanitize_value(item, depth + 1)
        return result
    if isinstance(value, datetime):
        return _canonical_timestamp(value)
    return str(value)[:MAX_METADATA_STRING]


def sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(metadata, dict):
        return {}
    sanitized = _sanitize_value(metadata)
    return sanitized if isinstance(sanitized, dict) else {}


def sanitize_summary(summary: str) -> str:
    compact = " ".join(str(summary).split())
    return (compact or "Activity recorded")[:MAX_SUMMARY_LENGTH]


class AuditService:
    """Append, query, and verify the global tamper-evident audit chain."""

    @staticmethod
    async def append(
        session: AsyncSession,
        workspace_id: str,
        action: str,
        *,
        summary: str,
        actor_id: Optional[str] = None,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[AuditLogEntry]:
        """Append an entry in the caller's transaction; no-op when disabled."""
        if not get_settings().AUDIT_LOG_ENABLED:
            return None

        bind = session.get_bind()
        dialect_name = getattr(getattr(bind, "dialect", None), "name", None)
        if dialect_name is None:
            connection = await session.connection()
            dialect_name = connection.dialect.name
        if dialect_name == "postgresql":
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": AUDIT_CHAIN_LOCK_KEY},
            )

        head = await session.scalar(
            select(AuditChainHead)
            .where(AuditChainHead.id == AUDIT_CHAIN_HEAD_ID)
            .with_for_update()
        )
        now = _utc_now()
        if head is None:
            head = AuditChainHead(
                id=AUDIT_CHAIN_HEAD_ID,
                last_sequence=0,
                last_hash=GENESIS_HASH,
                updated_at=now,
            )
            session.add(head)

        next_sequence = head.last_sequence + 1
        prev_hash = head.last_hash
        safe_summary = sanitize_summary(summary)
        safe_metadata = sanitize_metadata(metadata)
        safe_target_type = target_type[:64] if target_type else None
        safe_target_id = target_id[:128] if target_id else None
        entry_hash = compute_entry_hash(
            sequence=next_sequence,
            prev_hash=prev_hash,
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action[:64],
            target_type=safe_target_type,
            target_id=safe_target_id,
            summary=safe_summary,
            metadata=safe_metadata,
            created_at=now,
        )
        entry = AuditLogEntry(
            id=f"aud_{uuid.uuid4().hex[:16]}",
            sequence=next_sequence,
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action[:64],
            target_type=safe_target_type,
            target_id=safe_target_id,
            summary=safe_summary,
            metadata_payload=safe_metadata,
            created_at=now,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        session.add(entry)
        head.last_sequence = next_sequence
        head.last_hash = entry_hash
        head.updated_at = now
        await session.flush()
        return entry

    @staticmethod
    async def resolve_actor_id(
        session: AsyncSession,
        workspace_id: str,
        actor_id: Optional[str],
    ) -> Optional[str]:
        """Use the explicit actor, falling back to the workspace owner for system paths."""
        if actor_id:
            return actor_id
        owner_id = await session.scalar(
            select(Workspace.owner_id).where(Workspace.id == workspace_id)
        )
        return owner_id

    @classmethod
    async def append_workspace_event(
        cls,
        session: AsyncSession,
        workspace_id: str,
        action: str,
        *,
        summary: str,
        actor_id: Optional[str] = None,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[AuditLogEntry]:
        """Append a workspace event with owner fallback when actor is omitted."""
        resolved_actor = await cls.resolve_actor_id(session, workspace_id, actor_id)
        return await cls.append(
            session,
            workspace_id,
            action,
            summary=summary,
            actor_id=resolved_actor,
            target_type=target_type,
            target_id=target_id,
            metadata=metadata,
        )

    @staticmethod
    async def query_entries(
        session: AsyncSession,
        workspace_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        action: Optional[str] = None,
        actor_id: Optional[str] = None,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Tuple[List[AuditLogEntry], int]:
        """Return workspace-scoped audit entries newest-first plus total count."""
        conditions = [AuditLogEntry.workspace_id == workspace_id]
        if action:
            conditions.append(AuditLogEntry.action == action)
        if actor_id:
            conditions.append(AuditLogEntry.actor_id == actor_id)
        if target_type:
            conditions.append(AuditLogEntry.target_type == target_type)
        if target_id:
            conditions.append(AuditLogEntry.target_id == target_id)
        if start_date is not None:
            conditions.append(AuditLogEntry.created_at >= start_date)
        if end_date is not None:
            conditions.append(AuditLogEntry.created_at <= end_date)

        total = (
            await session.scalar(select(func.count(AuditLogEntry.id)).where(*conditions))
        ) or 0
        entries = list(
            (
                await session.scalars(
                    select(AuditLogEntry)
                    .where(*conditions)
                    .order_by(AuditLogEntry.sequence.desc())
                    .limit(limit)
                    .offset(offset)
                )
            ).all()
        )
        return entries, int(total)

    @staticmethod
    async def verify_chain(
        session: AsyncSession,
    ) -> Tuple[bool, int, Optional[int]]:
        """Re-hash the entire chain and compare it with the head anchor.

        Returns ``(valid, entries_checked, first_invalid_sequence)``.
        """
        entries = list(
            (
                await session.scalars(
                    select(AuditLogEntry).order_by(AuditLogEntry.sequence.asc())
                )
            ).all()
        )
        head = await session.get(AuditChainHead, AUDIT_CHAIN_HEAD_ID)

        if not entries:
            if head is None:
                return True, 0, None
            if head.last_sequence == 0 and head.last_hash == GENESIS_HASH:
                return True, 0, None
            return False, 0, 1

        if head is None:
            return False, 0, entries[0].sequence

        expected_prev = GENESIS_HASH
        expected_sequence = 1
        checked = 0
        for entry in entries:
            if entry.sequence != expected_sequence:
                return False, checked, expected_sequence
            checked += 1
            if entry.prev_hash != expected_prev:
                return False, checked, entry.sequence
            recomputed = compute_entry_hash(
                sequence=entry.sequence,
                prev_hash=entry.prev_hash,
                workspace_id=entry.workspace_id,
                actor_id=entry.actor_id,
                action=entry.action,
                target_type=entry.target_type,
                target_id=entry.target_id,
                summary=entry.summary,
                metadata=entry.metadata_payload or {},
                created_at=entry.created_at,
            )
            if recomputed != entry.entry_hash:
                return False, checked, entry.sequence
            expected_prev = entry.entry_hash
            expected_sequence += 1

        last_sequence = expected_sequence - 1
        if head.last_sequence > last_sequence:
            # Tail entries were deleted after the anchor recorded them.
            return False, checked, last_sequence + 1
        if head.last_sequence < last_sequence:
            # Rows exist beyond the anchored tail.
            return False, checked, head.last_sequence + 1
        if head.last_hash != expected_prev:
            return False, checked, last_sequence
        return True, checked, None


def to_audit_entry_dict(entry: AuditLogEntry) -> Dict[str, Any]:
    """Serialize an entry for API responses (no internal state)."""
    return {
        "id": entry.id,
        "sequence": entry.sequence,
        "workspace_id": entry.workspace_id,
        "actor_id": entry.actor_id,
        "action": entry.action,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "summary": entry.summary,
        "metadata": entry.metadata_payload or {},
        "created_at": entry.created_at,
        "prev_hash": entry.prev_hash,
        "entry_hash": entry.entry_hash,
    }
