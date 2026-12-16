"""Append-only, hash-chained workspace audit log models (Enterprise 3.2)."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from database import Base
from sqlalchemy import JSON, BigInteger, DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuditLogEntry(Base):
    """A single immutable audit record in the global hash chain.

    ``workspace_id`` and ``actor_id`` are intentionally stored without foreign
    keys: audit history must outlive deleted workspaces and users, and cascade
    deletes must never be able to remove evidence. The application only exposes
    append/query/verify operations; tampering is detected by re-hashing.
    """

    __tablename__ = "audit_log_entries"
    __table_args__ = (
        Index("idx_audit_log_workspace_sequence", "workspace_id", "sequence"),
        Index("idx_audit_log_workspace_created", "workspace_id", "created_at"),
        Index("idx_audit_log_action", "action"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True, index=True)
    workspace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    metadata_payload: Mapped[Dict[str, Any]] = mapped_column(
        "metadata",
        JSON,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


class AuditChainHead(Base):
    """Single-row anchor for the global audit hash chain.

    Comparing the recorded tail sequence/hash against a full re-hash detects
    tail truncation or appended-without-anchor tampering.
    """

    __tablename__ = "audit_chain_heads"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="global")
    last_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )
