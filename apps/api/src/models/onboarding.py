from database import Base
from models.roadmap import Timestamps
from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class UserOnboardingProfile(Timestamps, Base):
    """Per-account onboarding goal, answer, and generation provenance.

    One row per authenticated account. A missing row means the account has not
    answered or skipped onboarding yet (``needs_onboarding`` is derived with the
    account's owned roadmaps). New accounts already receive an auto-provisioned
    workspace at registration, so workspace existence is deliberately never
    used as an onboarding signal.
    """

    __tablename__ = "user_onboarding_profiles"
    __table_args__ = (
        CheckConstraint(
            "status IN ('in_progress','completed','skipped')", name="ck_onboarding_status"
        ),
        CheckConstraint(
            "level IS NULL OR level IN ('beginner','intermediate','advanced')",
            name="ck_onboarding_level",
        ),
        CheckConstraint(
            "minutes_per_day IS NULL OR minutes_per_day IN (15,30,60)",
            name="ck_onboarding_minutes",
        ),
        CheckConstraint(
            "status <> 'completed' OR "
            "(goal IS NOT NULL AND level IS NOT NULL AND minutes_per_day IS NOT NULL)",
            name="ck_onboarding_completed_answers",
        ),
    )

    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(String(16), default="in_progress")
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    minutes_per_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    career_template_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    roadmap_job_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("roadmap_jobs.id", ondelete="SET NULL"), nullable=True
    )
    workspace_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
