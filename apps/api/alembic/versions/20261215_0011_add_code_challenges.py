"""add code challenges and submissions

Revision ID: 20261215_0011
Revises: 20261215_0010
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0011"
down_revision: Union[str, None] = "20261215_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "code_challenges" not in tables:
        op.create_table(
            "code_challenges",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=False),
            sa.Column("source_node_id", sa.String(length=64), nullable=False),
            sa.Column("problem_statement", sa.Text(), nullable=False),
            sa.Column("starter_code", sa.Text(), nullable=False, server_default=""),
            sa.Column("language", sa.String(length=32), nullable=False, server_default="python"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("node_id", name="uq_code_challenges_node"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_code_challenges_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["node_id"],
                ["nodes.id"],
                ondelete="CASCADE",
                name="fk_code_challenges_node",
            ),
            sa.ForeignKeyConstraint(
                ["source_node_id"],
                ["nodes.id"],
                ondelete="CASCADE",
                name="fk_code_challenges_source_node",
            ),
        )
        op.create_index(
            "idx_code_challenges_workspace_created",
            "code_challenges",
            ["workspace_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "idx_code_challenges_source_node",
            "code_challenges",
            ["source_node_id"],
            unique=False,
        )

    if "challenge_submissions" not in tables:
        op.create_table(
            "challenge_submissions",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("challenge_id", sa.String(length=64), nullable=False),
            sa.Column("code", sa.Text(), nullable=False),
            sa.Column("review_status", sa.String(length=16), nullable=False, server_default="unavailable"),
            sa.Column("review", sa.JSON(), nullable=True),
            sa.Column("review_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.ForeignKeyConstraint(
                ["challenge_id"],
                ["code_challenges.id"],
                ondelete="CASCADE",
                name="fk_challenge_submissions_challenge",
            ),
        )
        op.create_index(
            "idx_challenge_submissions_challenge_created",
            "challenge_submissions",
            ["challenge_id", "created_at"],
            unique=False,
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "challenge_submissions" in tables:
        op.drop_table("challenge_submissions")
    if "code_challenges" in tables:
        op.drop_table("code_challenges")
