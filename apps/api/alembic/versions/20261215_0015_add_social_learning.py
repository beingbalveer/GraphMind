"""add social learning gallery, study buddies, and weekly challenges

Revision ID: 20261215_0015
Revises: 20261215_0014
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0015"
down_revision: Union[str, None] = "20261215_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SOCIAL_TABLES = (
    "study_buddy_pairs",
    "study_buddy_notes",
    "weekly_challenges",
    "challenge_participants",
    "user_badges",
)


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in set(inspector.get_table_names()):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    ]


def upgrade() -> None:
    tables = _tables()

    if "author_label" not in _columns("public_snapshots"):
        op.add_column(
            "public_snapshots", sa.Column("author_label", sa.String(length=120), nullable=True)
        )
    for column in ("source_slug", "source_title"):
        if column not in _columns("public_snapshot_copies"):
            op.add_column(
                "public_snapshot_copies",
                sa.Column(
                    column,
                    sa.String(length=64 if column == "source_slug" else 180),
                    nullable=True,
                ),
            )

    if "study_buddy_pairs" not in tables:
        op.create_table(
            "study_buddy_pairs",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("invite_code_hash", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("requester_user_id", sa.String(length=64), nullable=False),
            sa.Column("requester_workspace_id", sa.String(length=64), nullable=False),
            sa.Column("partner_user_id", sa.String(length=64), nullable=True),
            sa.Column("partner_workspace_id", sa.String(length=64), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("invite_code_hash", name="uq_study_buddy_invite_hash"),
            sa.CheckConstraint(
                "status IN ('pending','active','revoked')", name="ck_study_buddy_pair_status"
            ),
            sa.ForeignKeyConstraint(
                ["requester_user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_pair_requester",
            ),
            sa.ForeignKeyConstraint(
                ["requester_workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_pair_requester_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["partner_user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_pair_partner",
            ),
            sa.ForeignKeyConstraint(
                ["partner_workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_pair_partner_workspace",
            ),
        )
        op.create_index(
            "idx_study_buddy_pair_requester",
            "study_buddy_pairs",
            ["requester_user_id"],
            unique=False,
        )
        op.create_index(
            "idx_study_buddy_pair_partner",
            "study_buddy_pairs",
            ["partner_user_id"],
            unique=False,
        )
        op.create_index(
            "idx_study_buddy_pair_status", "study_buddy_pairs", ["status"], unique=False
        )

    if "study_buddy_notes" not in tables:
        op.create_table(
            "study_buddy_notes",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("pair_id", sa.String(length=64), nullable=False),
            sa.Column("author_user_id", sa.String(length=64), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
            sa.CheckConstraint(
                "char_length(body) BETWEEN 1 AND 1000", name="ck_study_buddy_note_length"
            ),
            sa.ForeignKeyConstraint(
                ["pair_id"],
                ["study_buddy_pairs.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_note_pair",
            ),
            sa.ForeignKeyConstraint(
                ["author_user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_study_buddy_note_author",
            ),
        )
        op.create_index(
            "idx_study_buddy_note_pair",
            "study_buddy_notes",
            ["pair_id", "created_at"],
            unique=False,
        )

    if "weekly_challenges" not in tables:
        op.create_table(
            "weekly_challenges",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("week_key", sa.String(length=32), nullable=False),
            sa.Column("title", sa.String(length=180), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("starter_template_id", sa.String(length=64), nullable=False),
            sa.Column("starter_snapshot_version", sa.String(length=32), nullable=False),
            sa.Column("target_completions", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("week_key", name="uq_weekly_challenge_week_key"),
            sa.CheckConstraint(
                "target_completions BETWEEN 1 AND 1000", name="ck_weekly_challenge_target"
            ),
            sa.CheckConstraint("ends_at > starts_at", name="ck_weekly_challenge_window"),
        )
        op.create_index(
            "idx_weekly_challenge_starts", "weekly_challenges", ["starts_at"], unique=False
        )

    if "challenge_participants" not in tables:
        op.create_table(
            "challenge_participants",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("challenge_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("completed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "challenge_id", "user_id", name="uq_challenge_participant_user"
            ),
            sa.CheckConstraint(
                "completed_count >= 0", name="ck_challenge_participant_progress"
            ),
            sa.ForeignKeyConstraint(
                ["challenge_id"],
                ["weekly_challenges.id"],
                ondelete="CASCADE",
                name="fk_challenge_participant_challenge",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_challenge_participant_user",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_challenge_participant_workspace",
            ),
        )
        op.create_index(
            "idx_challenge_participant_user",
            "challenge_participants",
            ["user_id"],
            unique=False,
        )

    if "user_badges" not in tables:
        op.create_table(
            "user_badges",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("challenge_id", sa.String(length=64), nullable=False),
            sa.Column("badge_key", sa.String(length=96), nullable=False),
            sa.Column("label", sa.String(length=180), nullable=False),
            sa.Column(
                "earned_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            *_timestamps(),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "user_id", "badge_key", "challenge_id", name="uq_user_badge_challenge"
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_user_badge_user",
            ),
            sa.ForeignKeyConstraint(
                ["challenge_id"],
                ["weekly_challenges.id"],
                ondelete="CASCADE",
                name="fk_user_badge_challenge",
            ),
        )
        op.create_index("idx_user_badge_user", "user_badges", ["user_id"], unique=False)


def downgrade() -> None:
    tables = _tables()
    for table in (
        "user_badges",
        "challenge_participants",
        "weekly_challenges",
        "study_buddy_notes",
        "study_buddy_pairs",
    ):
        if table in tables:
            op.drop_table(table)

    if "author_label" in _columns("public_snapshots"):
        op.drop_column("public_snapshots", "author_label")
    copy_columns = _columns("public_snapshot_copies")
    for column in ("source_title", "source_slug"):
        if column in copy_columns:
            op.drop_column("public_snapshot_copies", column)
