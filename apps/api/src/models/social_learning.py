"""Social learning persistence (Phase 7 §8.1–8.3).

* Study buddy pairs and their notes — opt-in, revocable, content-free signals.
* Weekly learning challenges, participation progress, and persisted badges.

Private rows cascade on workspace/user/challenge deletion, and invite codes are
stored only as hashes so a database read cannot reveal a shareable code.
"""

from datetime import datetime

from database import Base
from models.roadmap import Timestamps, new_id, utc_now
from sqlalchemy import (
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


class StudyBuddyPair(Timestamps, Base):
    __tablename__ = "study_buddy_pairs"
    __table_args__ = (
        UniqueConstraint("invite_code_hash", name="uq_study_buddy_invite_hash"),
        CheckConstraint(
            "status IN ('pending','active','revoked')", name="ck_study_buddy_pair_status"
        ),
        Index("idx_study_buddy_pair_requester", "requester_user_id"),
        Index("idx_study_buddy_pair_partner", "partner_user_id"),
        Index("idx_study_buddy_pair_status", "status"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: new_id("buddy")
    )
    invite_code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    requester_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    requester_workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    partner_user_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    partner_workspace_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudyBuddyNote(Timestamps, Base):
    __tablename__ = "study_buddy_notes"
    __table_args__ = (
        CheckConstraint(
            "char_length(body) BETWEEN 1 AND 1000", name="ck_study_buddy_note_length"
        ),
        Index("idx_study_buddy_note_pair", "pair_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("note"))
    pair_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("study_buddy_pairs.id", ondelete="CASCADE"), nullable=False
    )
    author_user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)


class WeeklyChallenge(Timestamps, Base):
    __tablename__ = "weekly_challenges"
    __table_args__ = (
        UniqueConstraint("week_key", name="uq_weekly_challenge_week_key"),
        CheckConstraint(
            "target_completions BETWEEN 1 AND 1000", name="ck_weekly_challenge_target"
        ),
        CheckConstraint("ends_at > starts_at", name="ck_weekly_challenge_window"),
        Index("idx_weekly_challenge_starts", "starts_at"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: new_id("challenge")
    )
    week_key: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    starter_template_id: Mapped[str] = mapped_column(String(64), nullable=False)
    starter_snapshot_version: Mapped[str] = mapped_column(String(32), nullable=False)
    target_completions: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ChallengeParticipant(Timestamps, Base):
    __tablename__ = "challenge_participants"
    __table_args__ = (
        UniqueConstraint("challenge_id", "user_id", name="uq_challenge_participant_user"),
        CheckConstraint("completed_count >= 0", name="ck_challenge_participant_progress"),
        Index("idx_challenge_participant_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64), primary_key=True, default=lambda: new_id("participant")
    )
    challenge_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("weekly_challenges.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    completed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserBadge(Timestamps, Base):
    __tablename__ = "user_badges"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "badge_key", "challenge_id", name="uq_user_badge_challenge"
        ),
        Index("idx_user_badge_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: new_id("badge"))
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    challenge_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("weekly_challenges.id", ondelete="CASCADE"), nullable=False
    )
    badge_key: Mapped[str] = mapped_column(String(96), nullable=False)
    label: Mapped[str] = mapped_column(String(180), nullable=False)
    earned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
