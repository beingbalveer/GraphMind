import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, Optional

from database import Base
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class LearningActivityEvent(Base):
    """Persisted meaningful learner action used for dashboard/streak aggregation."""

    __tablename__ = "learning_stats_activity_events"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "dedupe_key",
            name="uq_learning_stats_activity_dedupe",
        ),
        CheckConstraint(
            "event_type IN ('node_explored','flashcard_reviewed','quiz_completed')",
            name="ck_learning_stats_activity_type",
        ),
        Index(
            "idx_learning_stats_activity_user_date",
            "workspace_id",
            "user_id",
            "activity_date",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("act")
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    activity_date: Mapped[date] = mapped_column(Date, nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(255), nullable=False)
    metadata_payload: Mapped[Dict[str, Any]] = mapped_column(
        "metadata", JSON, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class FlashcardReviewState(Base):
    """Per-user spaced-repetition schedule for a workspace flashcard."""

    __tablename__ = "learning_stats_flashcard_states"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "flashcard_id",
            name="uq_learning_stats_flashcard_state_card",
        ),
        CheckConstraint("interval_days >= 0", name="ck_learning_stats_review_interval"),
        CheckConstraint("review_count >= 0", name="ck_learning_stats_review_count"),
        Index(
            "idx_learning_stats_review_due",
            "workspace_id",
            "user_id",
            "due_at",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("rev")
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    flashcard_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("flashcards.id", ondelete="CASCADE"), nullable=False
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ease_factor: Mapped[float] = mapped_column(Float, nullable=False, default=2.5)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_rating: Mapped[str] = mapped_column(String(32), nullable=False)
    last_reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )


class LearningStreak(Base):
    """Persisted streak snapshot per user/workspace pair."""

    __tablename__ = "learning_stats_streaks"
    __table_args__ = (
        CheckConstraint("current_streak >= 0", name="ck_learning_stats_streak_current"),
        CheckConstraint("longest_streak >= 0", name="ck_learning_stats_streak_longest"),
    )

    workspace_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    current_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    longest_streak: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_qualifying_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_freeze_week: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )


class StreakFreeze(Base):
    """Audit record of an explicitly used weekly streak freeze."""

    __tablename__ = "learning_stats_streak_freezes"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "user_id",
            "iso_week",
            name="uq_learning_stats_freeze_week",
        ),
        Index(
            "idx_learning_stats_freeze_user_date",
            "workspace_id",
            "user_id",
            "frozen_date",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("frz")
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    iso_week: Mapped[str] = mapped_column(String(10), nullable=False)
    frozen_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
