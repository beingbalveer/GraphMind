"""add flashcard review schedules and history

Revision ID: 20261216_0009_bd107_reviews
Revises: 20261216_0008_bd115_annotations
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261216_0009_bd107_reviews"
down_revision: Union[str, None] = "20261216_0008_bd115_annotations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "flashcard_review_states" not in tables:
        op.create_table(
            "flashcard_review_states",
            sa.Column("flashcard_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("difficulty", sa.Float(), nullable=False),
            sa.Column("stability", sa.Float(), nullable=False),
            sa.Column("retrievability", sa.Float(), nullable=False, server_default="0"),
            sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_review_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reps", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("lapses", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("state", sa.String(length=32), nullable=False, server_default="review"),
            sa.Column("elapsed_days", sa.Float(), nullable=False, server_default="0"),
            sa.Column("scheduled_days", sa.Float(), nullable=False, server_default="0"),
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
            sa.ForeignKeyConstraint(
                ["flashcard_id"],
                ["flashcards.id"],
                ondelete="CASCADE",
                name="fk_flashcard_review_states_flashcard",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_flashcard_review_states_workspace",
            ),
            sa.PrimaryKeyConstraint("flashcard_id", name="pk_flashcard_review_states"),
        )
        op.create_index(
            "idx_flashcard_review_states_workspace_due",
            "flashcard_review_states",
            ["workspace_id", "due_at"],
            unique=False,
        )

    if "flashcard_reviews" not in tables:
        op.create_table(
            "flashcard_reviews",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("flashcard_id", sa.String(length=64), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("elapsed_days", sa.Float(), nullable=False, server_default="0"),
            sa.Column("scheduled_days", sa.Float(), nullable=False, server_default="0"),
            sa.Column("retrievability_at_review", sa.Float(), nullable=False, server_default="0"),
            sa.Column("difficulty_before", sa.Float(), nullable=True),
            sa.Column("stability_before", sa.Float(), nullable=True),
            sa.Column("difficulty_after", sa.Float(), nullable=False),
            sa.Column("stability_after", sa.Float(), nullable=False),
            sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "rating >= 1 AND rating <= 4", name="ck_flashcard_reviews_rating"
            ),
            sa.ForeignKeyConstraint(
                ["flashcard_id"],
                ["flashcards.id"],
                ondelete="CASCADE",
                name="fk_flashcard_reviews_flashcard",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_flashcard_reviews_workspace",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_flashcard_reviews"),
        )
        op.create_index(
            "idx_flashcard_reviews_workspace_reviewed",
            "flashcard_reviews",
            ["workspace_id", "reviewed_at"],
            unique=False,
        )
        op.create_index(
            "idx_flashcard_reviews_card_reviewed",
            "flashcard_reviews",
            ["flashcard_id", "reviewed_at"],
            unique=False,
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "flashcard_reviews" in tables:
        op.drop_table("flashcard_reviews")
    if "flashcard_review_states" in tables:
        op.drop_table("flashcard_review_states")
