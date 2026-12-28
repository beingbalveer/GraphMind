import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from database import Base
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from models.workspace import NodeModel, Workspace


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class FlashcardModel(Base):
    __tablename__ = "flashcards"
    __table_args__ = (
        Index("idx_flashcards_source_position", "source_node_id", "position"),
        Index("idx_flashcards_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"card_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    source_node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="flashcards")
    source_node: Mapped["NodeModel"] = relationship("NodeModel", back_populates="flashcards")
    review_state: Mapped["FlashcardReviewStateModel | None"] = relationship(
        "FlashcardReviewStateModel",
        back_populates="flashcard",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
    reviews: Mapped[list["FlashcardReviewModel"]] = relationship(
        "FlashcardReviewModel",
        back_populates="flashcard",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="FlashcardReviewModel.reviewed_at",
    )


class FlashcardReviewStateModel(Base):
    """Persisted FSRS scheduling state for a reviewed flashcard.

    Cards without a state row are new and due immediately. The persisted
    ``retrievability`` records the recall probability observed at the most
    recent review; live decay values are always derived from ``stability`` and
    ``last_review_at`` for the requested clock instant.
    """

    __tablename__ = "flashcard_review_states"
    __table_args__ = (
        Index("idx_flashcard_review_states_workspace_due", "workspace_id", "due_at"),
    )

    flashcard_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("flashcards.id", ondelete="CASCADE"),
        primary_key=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    difficulty: Mapped[float] = mapped_column(Float, nullable=False)
    stability: Mapped[float] = mapped_column(Float, nullable=False)
    retrievability: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_review_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="review")
    elapsed_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scheduled_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    flashcard: Mapped["FlashcardModel"] = relationship(
        "FlashcardModel", back_populates="review_state"
    )


class FlashcardReviewModel(Base):
    """Append-only review history entry used for stats and evidence."""

    __tablename__ = "flashcard_reviews"
    __table_args__ = (
        CheckConstraint("rating >= 1 AND rating <= 4", name="ck_flashcard_reviews_rating"),
        Index("idx_flashcard_reviews_workspace_reviewed", "workspace_id", "reviewed_at"),
        Index("idx_flashcard_reviews_card_reviewed", "flashcard_id", "reviewed_at"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"rev_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    flashcard_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("flashcards.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    elapsed_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scheduled_days: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retrievability_at_review: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    difficulty_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    stability_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    difficulty_after: Mapped[float] = mapped_column(Float, nullable=False)
    stability_after: Mapped[float] = mapped_column(Float, nullable=False)
    next_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    flashcard: Mapped["FlashcardModel"] = relationship(
        "FlashcardModel", back_populates="reviews"
    )
