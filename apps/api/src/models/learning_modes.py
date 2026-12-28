import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List

from database import Base
from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.user import User
    from models.workspace import NodeModel, Workspace


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class AnalogyModel(Base):
    """One generated set of 2-3 analogies for a node by a learner."""

    __tablename__ = "analogies"
    __table_args__ = (
        Index("idx_analogies_node_user_created", "node_id", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _id("ana"))
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    items: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    workspace: Mapped["Workspace"] = relationship("Workspace")
    node: Mapped["NodeModel"] = relationship("NodeModel")
    user: Mapped["User"] = relationship("User")


class AnalogyVoteModel(Base):
    """Per-learner vote on a single generated analogy item."""

    __tablename__ = "analogy_votes"
    __table_args__ = (
        UniqueConstraint(
            "analogy_id", "item_id", "user_id", name="uq_analogy_vote_item_user"
        ),
        Index("idx_analogy_votes_user_node", "user_id", "node_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _id("anv"))
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    analogy_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("analogies.id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    vote: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )


class ComparisonModel(Base):
    """A generated side-by-side concept comparison with fill-in-the-blank exercises."""

    __tablename__ = "comparisons"
    __table_args__ = (
        Index("idx_comparisons_user_workspace_created", "user_id", "workspace_id", "created_at"),
        Index("idx_comparisons_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _id("cmp"))
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_a_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    node_b_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    concept_a: Mapped[str] = mapped_column(String(200), nullable=False)
    concept_b: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    dimensions: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    exercises: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )


class ComparisonAttemptModel(Base):
    """A learner's graded submission for a generated comparison."""

    __tablename__ = "comparison_attempts"
    __table_args__ = (
        UniqueConstraint(
            "comparison_id",
            "user_id",
            "client_attempt_id",
            name="uq_comparison_attempt_client",
        ),
        Index("idx_comparison_attempts_comparison_user", "comparison_id", "user_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _id("cma"))
    comparison_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("comparisons.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    client_attempt_id: Mapped[str] = mapped_column(String(64), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    answers: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    results: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
