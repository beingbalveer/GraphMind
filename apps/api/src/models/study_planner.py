import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional

from database import Base
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class StudyPlan(Base):
    """A persisted, user-owned micro-session plan for one workspace."""

    __tablename__ = "study_plans"
    __table_args__ = (
        Index("idx_study_plans_owner_workspace_created", "user_id", "workspace_id", "created_at"),
        CheckConstraint(
            "available_minutes >= 5 AND available_minutes <= 240",
            name="ck_study_plan_available_minutes",
        ),
        CheckConstraint("total_minutes >= 0", name="ck_study_plan_total_minutes"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("plan")
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    available_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    total_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    items: Mapped[list["StudyPlanItem"]] = relationship(
        "StudyPlanItem",
        back_populates="plan",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudyPlanItem.position",
    )


class StudyPlanItem(Base):
    """One actionable step inside a persisted study plan."""

    __tablename__ = "study_plan_items"
    __table_args__ = (
        Index("idx_study_plan_items_plan_position", "plan_id", "position"),
        CheckConstraint("minutes >= 1", name="ck_study_plan_item_minutes"),
        CheckConstraint("position >= 0", name="ck_study_plan_item_position"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("planitem")
    )
    plan_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    target_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    target_ref: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    plan: Mapped["StudyPlan"] = relationship("StudyPlan", back_populates="items")


class DailyRevisionDigest(Base):
    """Per-user, per-workspace, per-UTC-day revision digest."""

    __tablename__ = "daily_revision_digests"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "workspace_id",
            "digest_date",
            name="uq_daily_digest_user_workspace_date",
        ),
        Index(
            "idx_daily_digest_owner_workspace_date", "user_id", "workspace_id", "digest_date"
        ),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("digest")
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    digest_date: Mapped[date] = mapped_column(Date, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    daily_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    dismissed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )

    @property
    def dismissed(self) -> bool:
        return self.dismissed_at is not None

    outbox: Mapped[Optional["DigestOutboxMessage"]] = relationship(
        "DigestOutboxMessage",
        back_populates="digest",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )


class DigestOutboxMessage(Base):
    """Email-ready digest payload queued through the mock/DB-only outbox."""

    __tablename__ = "digest_outbox_messages"
    __table_args__ = (
        UniqueConstraint("digest_id", name="uq_digest_outbox_digest"),
        Index("idx_digest_outbox_owner_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: _new_id("outbox")
    )
    digest_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("daily_revision_digests.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    template_name: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    digest: Mapped["DailyRevisionDigest"] = relationship(
        "DailyRevisionDigest", back_populates="outbox"
    )
