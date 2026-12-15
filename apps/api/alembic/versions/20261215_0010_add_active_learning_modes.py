"""add active learning modes tables

Revision ID: 20261215_0010
Revises: 20261016_0009
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0010"
down_revision: Union[str, None] = "20261016_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "analogies" not in tables:
        op.create_table(
            "analogies",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("items", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_analogies"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_analogies_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["node_id"], ["nodes.id"], ondelete="CASCADE", name="fk_analogies_node"
            ),
            sa.ForeignKeyConstraint(
                ["user_id"], ["users.id"], ondelete="CASCADE", name="fk_analogies_user"
            ),
        )
        op.create_index(
            "idx_analogies_node_user_created",
            "analogies",
            ["node_id", "user_id", "created_at"],
        )

    if "analogy_votes" not in tables:
        op.create_table(
            "analogy_votes",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=False),
            sa.Column("analogy_id", sa.String(length=64), nullable=False),
            sa.Column("item_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("vote", sa.String(length=16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_analogy_votes"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_analogy_votes_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["node_id"],
                ["nodes.id"],
                ondelete="CASCADE",
                name="fk_analogy_votes_node",
            ),
            sa.ForeignKeyConstraint(
                ["analogy_id"],
                ["analogies.id"],
                ondelete="CASCADE",
                name="fk_analogy_votes_analogy",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_analogy_votes_user",
            ),
            sa.UniqueConstraint(
                "analogy_id", "item_id", "user_id", name="uq_analogy_vote_item_user"
            ),
        )
        op.create_index(
            "idx_analogy_votes_user_node", "analogy_votes", ["user_id", "node_id"]
        )

    if "comparisons" not in tables:
        op.create_table(
            "comparisons",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_a_id", sa.String(length=64), nullable=False),
            sa.Column("node_b_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("concept_a", sa.String(length=200), nullable=False),
            sa.Column("concept_b", sa.String(length=200), nullable=False),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("dimensions", sa.JSON(), nullable=False),
            sa.Column("exercises", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_comparisons"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_comparisons_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["node_a_id"],
                ["nodes.id"],
                ondelete="CASCADE",
                name="fk_comparisons_node_a",
            ),
            sa.ForeignKeyConstraint(
                ["node_b_id"],
                ["nodes.id"],
                ondelete="CASCADE",
                name="fk_comparisons_node_b",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"], ["users.id"], ondelete="CASCADE", name="fk_comparisons_user"
            ),
        )
        op.create_index(
            "idx_comparisons_user_workspace_created",
            "comparisons",
            ["user_id", "workspace_id", "created_at"],
        )
        op.create_index(
            "idx_comparisons_workspace_created",
            "comparisons",
            ["workspace_id", "created_at"],
        )

    if "comparison_attempts" not in tables:
        op.create_table(
            "comparison_attempts",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("comparison_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("client_attempt_id", sa.String(length=64), nullable=False),
            sa.Column("attempt_number", sa.Integer(), nullable=False),
            sa.Column("answers", sa.JSON(), nullable=False),
            sa.Column("results", sa.JSON(), nullable=False),
            sa.Column("correct_count", sa.Integer(), nullable=False),
            sa.Column("total_count", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_comparison_attempts"),
            sa.ForeignKeyConstraint(
                ["comparison_id"],
                ["comparisons.id"],
                ondelete="CASCADE",
                name="fk_comparison_attempts_comparison",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_comparison_attempts_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_comparison_attempts_user",
            ),
            sa.UniqueConstraint(
                "comparison_id",
                "user_id",
                "client_attempt_id",
                name="uq_comparison_attempt_client",
            ),
        )
        op.create_index(
            "idx_comparison_attempts_comparison_user",
            "comparison_attempts",
            ["comparison_id", "user_id", "created_at"],
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table in ("comparison_attempts", "comparisons", "analogy_votes", "analogies"):
        if table in tables:
            op.drop_table(table)
