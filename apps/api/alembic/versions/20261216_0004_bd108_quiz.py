"""add quiz sessions table

Revision ID: 20261216_0004_bd108_quiz
Revises: 20261215_0020_onboarding
Create Date: 2026-12-16

The stored revision id stays within Alembic's default 32-character
``alembic_version.version_num`` column; the descriptive feature suffix lives in
the migration filename.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine.reflection import Inspector

# revision identifiers, used by Alembic.
revision: str = "20261216_0004_bd108_quiz"
down_revision: Union[str, None] = "20261215_0020_onboarding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    tables = set(inspector.get_table_names())

    if "quiz_sessions" not in tables:
        op.create_table(
            "quiz_sessions",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=False),
            sa.Column("concept", sa.String(length=255), nullable=False, server_default=""),
            sa.Column(
                "status",
                sa.String(length=32),
                nullable=False,
                server_default="in_progress",
            ),
            sa.Column("total_questions", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("score", sa.Float(), nullable=False, server_default="0"),
            sa.Column(
                "questions",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'::json"),
            ),
            sa.Column(
                "results",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'::json"),
            ),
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
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_quiz_sessions_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["node_id"], ["nodes.id"], ondelete="CASCADE", name="fk_quiz_sessions_node"
            ),
            sa.PrimaryKeyConstraint("id", name="pk_quiz_sessions"),
        )
        op.create_index(
            "idx_quiz_sessions_workspace_created",
            "quiz_sessions",
            ["workspace_id", "created_at"],
            unique=False,
        )
        op.create_index(
            "idx_quiz_sessions_node",
            "quiz_sessions",
            ["node_id"],
            unique=False,
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    tables = set(inspector.get_table_names())
    if "quiz_sessions" in tables:
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("quiz_sessions")}
        if "idx_quiz_sessions_node" in existing_indexes:
            op.drop_index("idx_quiz_sessions_node", table_name="quiz_sessions")
        if "idx_quiz_sessions_workspace_created" in existing_indexes:
            op.drop_index("idx_quiz_sessions_workspace_created", table_name="quiz_sessions")
        op.drop_table("quiz_sessions")
