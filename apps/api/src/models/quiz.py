import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from database import Base
from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class QuizSessionModel(Base):
    """
    Persisted quick-quiz attempt for an assistant node.

    Questions (including answer keys) stay server-side until submission so the
    client never receives answer keys before grading. Results are stored on the
    same row once the attempt is graded, which keeps duplicate submissions
    idempotent and lets clients resume an in-progress quiz.
    """

    __tablename__ = "quiz_sessions"
    __table_args__ = (
        Index("idx_quiz_sessions_workspace_created", "workspace_id", "created_at"),
        Index("idx_quiz_sessions_node", "node_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"quiz_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    node_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("nodes.id", ondelete="CASCADE"), nullable=False
    )
    concept: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="in_progress")
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    questions_payload: Mapped[List[Dict[str, Any]]] = mapped_column(
        "questions", JSON, nullable=False, default=list
    )
    results_payload: Mapped[List[Dict[str, Any]]] = mapped_column(
        "results", JSON, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
