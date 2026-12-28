import uuid
from datetime import datetime, timezone
from typing import Any, Dict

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


class WeeklyKnowledgeReportModel(Base):
    __tablename__ = "weekly_knowledge_reports"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "week_start",
            name="uq_weekly_knowledge_reports_workspace_week",
        ),
        Index("idx_weekly_knowledge_reports_workspace", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"wkr_{uuid.uuid4().hex[:12]}"
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    week_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    insight: Mapped[Dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class WeeklyKnowledgeReportItemModel(Base):
    __tablename__ = "weekly_knowledge_report_items"
    __table_args__ = (
        CheckConstraint(
            "item_type IN ('knowledge_gap', 'connection_suggestion', 'shallow_exploration')",
            name="ck_weekly_report_items_type",
        ),
        CheckConstraint(
            "status IN ('open', 'adopted', 'linked', 'explored')",
            name="ck_weekly_report_items_status",
        ),
        UniqueConstraint(
            "report_id",
            "position",
            name="uq_weekly_report_items_report_position",
        ),
        Index("idx_weekly_report_items_report", "report_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: f"wkri_{uuid.uuid4().hex[:12]}"
    )
    report_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("weekly_knowledge_reports.id", ondelete="CASCADE"),
        nullable=False,
    )
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    action_result: Mapped[Dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
