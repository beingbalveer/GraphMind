import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from database import Base
from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CodeChallengeModel(Base):
    """Persisted code challenge attached 1:1 to a challenge conversation node."""

    __tablename__ = "code_challenges"
    __table_args__ = (
        UniqueConstraint("node_id", name="uq_code_challenges_node"),
        Index("idx_code_challenges_workspace_created", "workspace_id", "created_at"),
        Index("idx_code_challenges_source_node", "source_node_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"chal_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    source_node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    problem_statement: Mapped[str] = mapped_column(Text, nullable=False)
    starter_code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    submissions: Mapped[List["ChallengeSubmissionModel"]] = relationship(
        "ChallengeSubmissionModel",
        back_populates="challenge",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ChallengeSubmissionModel.created_at",
    )


class ChallengeSubmissionModel(Base):
    """A learner's saved code submission and its persisted AI review state."""

    __tablename__ = "challenge_submissions"
    __table_args__ = (
        Index(
            "idx_challenge_submissions_challenge_created",
            "challenge_id",
            "created_at",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"sub_{uuid.uuid4().hex[:12]}"
    )
    challenge_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("code_challenges.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(Text, nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unavailable"
    )
    review: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    review_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    challenge: Mapped["CodeChallengeModel"] = relationship(
        "CodeChallengeModel", back_populates="submissions"
    )
