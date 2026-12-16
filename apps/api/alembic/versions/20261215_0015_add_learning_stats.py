"""add learning stats, activity events, review states and streaks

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


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "learning_stats_activity_events" not in tables:
        op.create_table(
            "learning_stats_activity_events",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("event_type", sa.String(length=32), nullable=False),
            sa.Column("subject_id", sa.String(length=128), nullable=True),
            sa.Column("activity_date", sa.Date(), nullable=False),
            sa.Column("dedupe_key", sa.String(length=255), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.PrimaryKeyConstraint("id", name="pk_learning_stats_activity_events"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_activity_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_activity_user",
            ),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "dedupe_key",
                name="uq_learning_stats_activity_dedupe",
            ),
            sa.CheckConstraint(
                "event_type IN ('node_explored','flashcard_reviewed','quiz_completed')",
                name="ck_learning_stats_activity_type",
            ),
        )
        op.create_index(
            "idx_learning_stats_activity_user_date",
            "learning_stats_activity_events",
            ["workspace_id", "user_id", "activity_date"],
            unique=False,
        )

    if "learning_stats_flashcard_states" not in tables:
        op.create_table(
            "learning_stats_flashcard_states",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("flashcard_id", sa.String(length=64), nullable=False),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("interval_days", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
            sa.Column("review_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_rating", sa.String(length=32), nullable=False),
            sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=False),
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
            sa.PrimaryKeyConstraint("id", name="pk_learning_stats_flashcard_states"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_review_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_review_user",
            ),
            sa.ForeignKeyConstraint(
                ["flashcard_id"],
                ["flashcards.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_review_card",
            ),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "flashcard_id",
                name="uq_learning_stats_flashcard_state_card",
            ),
            sa.CheckConstraint("interval_days >= 0", name="ck_learning_stats_review_interval"),
            sa.CheckConstraint("review_count >= 0", name="ck_learning_stats_review_count"),
        )
        op.create_index(
            "idx_learning_stats_review_due",
            "learning_stats_flashcard_states",
            ["workspace_id", "user_id", "due_at"],
            unique=False,
        )

    if "learning_stats_streaks" not in tables:
        op.create_table(
            "learning_stats_streaks",
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("current_streak", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("longest_streak", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_qualifying_date", sa.Date(), nullable=True),
            sa.Column("last_freeze_week", sa.String(length=10), nullable=True),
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
            sa.PrimaryKeyConstraint("workspace_id", "user_id", name="pk_learning_stats_streaks"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_streak_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_streak_user",
            ),
            sa.CheckConstraint("current_streak >= 0", name="ck_learning_stats_streak_current"),
            sa.CheckConstraint("longest_streak >= 0", name="ck_learning_stats_streak_longest"),
        )

    if "learning_stats_streak_freezes" not in tables:
        op.create_table(
            "learning_stats_streak_freezes",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("iso_week", sa.String(length=10), nullable=False),
            sa.Column("frozen_date", sa.Date(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.PrimaryKeyConstraint("id", name="pk_learning_stats_streak_freezes"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_freeze_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_learning_stats_freeze_user",
            ),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "iso_week",
                name="uq_learning_stats_freeze_week",
            ),
        )
        op.create_index(
            "idx_learning_stats_freeze_user_date",
            "learning_stats_streak_freezes",
            ["workspace_id", "user_id", "frozen_date"],
            unique=False,
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "learning_stats_streak_freezes" in tables:
        op.drop_index("idx_learning_stats_freeze_user_date", table_name="learning_stats_streak_freezes")
        op.drop_table("learning_stats_streak_freezes")
    if "learning_stats_streaks" in tables:
        op.drop_table("learning_stats_streaks")
    if "learning_stats_flashcard_states" in tables:
        op.drop_index("idx_learning_stats_review_due", table_name="learning_stats_flashcard_states")
        op.drop_table("learning_stats_flashcard_states")
    if "learning_stats_activity_events" in tables:
        op.drop_index(
            "idx_learning_stats_activity_user_date", table_name="learning_stats_activity_events"
        )
        op.drop_table("learning_stats_activity_events")
