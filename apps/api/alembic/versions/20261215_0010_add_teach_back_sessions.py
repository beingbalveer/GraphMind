"""add teach-back sessions and evaluations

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

COMPLETED_FK_NAME = "fk_teach_back_sessions_completed_by_evaluation"


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "teach_back_sessions" not in tables:
        op.create_table(
            "teach_back_sessions",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=False),
            sa.Column("owner_id", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_by_evaluation_id", sa.String(length=64), nullable=True),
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
            sa.CheckConstraint(
                "status IN ('active', 'completed')",
                name="ck_teach_back_sessions_status",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_teach_back_sessions_scope",
            "teach_back_sessions",
            ["workspace_id", "node_id", "owner_id"],
            unique=False,
        )

    if "teach_back_evaluations" not in tables:
        op.create_table(
            "teach_back_evaluations",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("session_id", sa.String(length=64), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
            sa.Column("explanation", sa.Text(), nullable=False),
            sa.Column("evaluation", sa.JSON(), nullable=False),
            sa.Column("adequate", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("provider", sa.String(length=64), nullable=True),
            sa.Column("model", sa.String(length=64), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.ForeignKeyConstraint(
                ["session_id"], ["teach_back_sessions.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "session_id",
                "revision",
                name="uq_teach_back_evaluations_session_revision",
            ),
        )
        op.create_index(
            "idx_teach_back_evaluations_session",
            "teach_back_evaluations",
            ["session_id"],
            unique=False,
        )

    session_fks = {fk.get("name") for fk in sa.inspect(conn).get_foreign_keys("teach_back_sessions")}
    if COMPLETED_FK_NAME not in session_fks:
        op.create_foreign_key(
            COMPLETED_FK_NAME,
            "teach_back_sessions",
            "teach_back_evaluations",
            ["completed_by_evaluation_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "teach_back_sessions" in tables:
        session_fks = {fk.get("name") for fk in inspector.get_foreign_keys("teach_back_sessions")}
        if COMPLETED_FK_NAME in session_fks:
            op.drop_constraint(COMPLETED_FK_NAME, "teach_back_sessions", type_="foreignkey")

    if "teach_back_evaluations" in tables:
        op.drop_index("idx_teach_back_evaluations_session", table_name="teach_back_evaluations")
        op.drop_table("teach_back_evaluations")

    if "teach_back_sessions" in tables:
        op.drop_index("idx_teach_back_sessions_scope", table_name="teach_back_sessions")
        op.drop_table("teach_back_sessions")
