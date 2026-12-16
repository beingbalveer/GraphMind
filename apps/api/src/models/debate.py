import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from database import Base
from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DebateSessionModel(Base):
    __tablename__ = "debate_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'summarized', 'exited')",
            name="ck_debate_sessions_status",
        ),
        CheckConstraint(
            "learner_side IS NULL OR learner_side IN ('a', 'b')",
            name="ck_debate_sessions_learner_side",
        ),
        Index("idx_debate_sessions_workspace_node", "workspace_id", "node_id"),
        Index("idx_debate_sessions_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"ds_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("nodes.id", ondelete="SET NULL"),
        nullable=True,
    )
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    learner_side: Mapped[str | None] = mapped_column(String(1), nullable=True)
    viewpoints: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False)
    opening_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DebateTurnModel(Base):
    __tablename__ = "debate_turns"
    __table_args__ = (
        CheckConstraint(
            "speaker IN ('learner', 'opponent', 'moderator')",
            name="ck_debate_turns_speaker",
        ),
        UniqueConstraint(
            "session_id",
            "turn_index",
            name="uq_debate_turns_session_turn_index",
        ),
        Index("idx_debate_turns_session", "session_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"dt_{uuid.uuid4().hex[:12]}"
    )
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("debate_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
