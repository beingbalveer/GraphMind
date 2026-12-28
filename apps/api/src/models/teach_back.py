import uuid
from datetime import datetime, timezone
from typing import Any, Dict

from database import Base
from sqlalchemy import (
    JSON,
    Boolean,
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


class TeachBackSessionModel(Base):
    __tablename__ = "teach_back_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed')",
            name="ck_teach_back_sessions_status",
        ),
        Index("idx_teach_back_sessions_scope", "workspace_id", "node_id", "owner_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"tb_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    owner_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_by_evaluation_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey(
            "teach_back_evaluations.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_teach_back_sessions_completed_by_evaluation",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )


class TeachBackEvaluationModel(Base):
    __tablename__ = "teach_back_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "revision",
            name="uq_teach_back_evaluations_session_revision",
        ),
        Index("idx_teach_back_evaluations_session", "session_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"tbe_{uuid.uuid4().hex[:12]}"
    )
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("teach_back_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evaluation: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    adequate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
