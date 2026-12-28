"""Persistence models for real-time collaboration (Enterprise §3.1)."""

from datetime import datetime, timezone
from typing import Any

from database import Base
from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CollabDocument(Base):
    """Latest compacted CRDT snapshot for one workspace/chat/document kind."""

    __tablename__ = "collab_documents"
    __table_args__ = (
        CheckConstraint("doc_kind IN ('conversation', 'curriculum')", name="ck_collab_document_kind"),
        CheckConstraint("revision >= 0", name="ck_collab_document_revision"),
    )

    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), primary_key=True
    )
    doc_kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class CollabOp(Base):
    """Append-only log of accepted collaboration ops, deduplicated by op_id."""

    __tablename__ = "collab_ops"
    __table_args__ = (
        CheckConstraint("doc_kind IN ('conversation', 'curriculum')", name="ck_collab_op_kind"),
        CheckConstraint("op_type IN ('set', 'delete')", name="ck_collab_op_type"),
        Index("idx_collab_ops_room_created", "workspace_id", "chat_id", "doc_kind", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chat_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    doc_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    op_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    clock: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    op_type: Mapped[str] = mapped_column(String(16), nullable=False, default="set")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class BranchMergeResolution(Base):
    """Persisted canonical sibling order and provenance for collaborative branches."""

    __tablename__ = "branch_merge_resolutions"
    __table_args__ = (
        CheckConstraint("rank >= 0", name="ck_branch_merge_rank"),
    )

    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    parent_node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), primary_key=True
    )
    merge_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    winner_node_id: Mapped[str] = mapped_column(String(64), nullable=False)
    ordered_node_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    provenance: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
