"""add debate sessions/turns and weekly knowledge reports/items

Revision ID: 20261215_0015_bd123
Revises: 20261215_0014
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0015_bd123"
down_revision: Union[str, None] = "20261215_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    tables = set(sa.inspect(conn).get_table_names())

    if "debate_sessions" not in tables:
        op.create_table(
            "debate_sessions",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("node_id", sa.String(length=64), nullable=True),
            sa.Column("topic", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
            sa.Column("learner_side", sa.String(length=1), nullable=True),
            sa.Column("viewpoints", sa.JSON(), nullable=False),
            sa.Column("opening_prompt", sa.Text(), nullable=False),
            sa.Column("summary", sa.Text(), nullable=True),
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
            sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "status IN ('active', 'summarized', 'exited')",
                name="ck_debate_sessions_status",
            ),
            sa.CheckConstraint(
                "learner_side IS NULL OR learner_side IN ('a', 'b')",
                name="ck_debate_sessions_learner_side",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_debate_sessions_workspace_node",
            "debate_sessions",
            ["workspace_id", "node_id"],
            unique=False,
        )
        op.create_index(
            "idx_debate_sessions_workspace_created",
            "debate_sessions",
            ["workspace_id", "created_at"],
            unique=False,
        )

    if "debate_turns" not in tables:
        op.create_table(
            "debate_turns",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("session_id", sa.String(length=64), nullable=False),
            sa.Column("turn_index", sa.Integer(), nullable=False),
            sa.Column("speaker", sa.String(length=16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "speaker IN ('learner', 'opponent', 'moderator')",
                name="ck_debate_turns_speaker",
            ),
            sa.ForeignKeyConstraint(
                ["session_id"], ["debate_sessions.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "session_id",
                "turn_index",
                name="uq_debate_turns_session_turn_index",
            ),
        )
        op.create_index(
            "idx_debate_turns_session",
            "debate_turns",
            ["session_id"],
            unique=False,
        )

    if "weekly_knowledge_reports" not in tables:
        op.create_table(
            "weekly_knowledge_reports",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("week_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "generated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("insight", sa.JSON(), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id",
                "week_start",
                name="uq_weekly_knowledge_reports_workspace_week",
            ),
        )
        op.create_index(
            "idx_weekly_knowledge_reports_workspace",
            "weekly_knowledge_reports",
            ["workspace_id"],
            unique=False,
        )

    if "weekly_knowledge_report_items" not in tables:
        op.create_table(
            "weekly_knowledge_report_items",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("report_id", sa.String(length=64), nullable=False),
            sa.Column("item_type", sa.String(length=32), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
            sa.Column("acted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("action_result", sa.JSON(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint(
                "item_type IN ('knowledge_gap', 'connection_suggestion', 'shallow_exploration')",
                name="ck_weekly_report_items_type",
            ),
            sa.CheckConstraint(
                "status IN ('open', 'adopted', 'linked', 'explored')",
                name="ck_weekly_report_items_status",
            ),
            sa.ForeignKeyConstraint(
                ["report_id"],
                ["weekly_knowledge_reports.id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "report_id",
                "position",
                name="uq_weekly_report_items_report_position",
            ),
        )
        op.create_index(
            "idx_weekly_report_items_report",
            "weekly_knowledge_report_items",
            ["report_id"],
            unique=False,
        )


def downgrade() -> None:
    conn = op.get_bind()
    tables = set(sa.inspect(conn).get_table_names())

    if "weekly_knowledge_report_items" in tables:
        op.drop_index(
            "idx_weekly_report_items_report",
            table_name="weekly_knowledge_report_items",
        )
        op.drop_table("weekly_knowledge_report_items")

    if "weekly_knowledge_reports" in tables:
        op.drop_index(
            "idx_weekly_knowledge_reports_workspace",
            table_name="weekly_knowledge_reports",
        )
        op.drop_table("weekly_knowledge_reports")

    if "debate_turns" in tables:
        op.drop_index("idx_debate_turns_session", table_name="debate_turns")
        op.drop_table("debate_turns")

    if "debate_sessions" in tables:
        op.drop_index(
            "idx_debate_sessions_workspace_created",
            table_name="debate_sessions",
        )
        op.drop_index(
            "idx_debate_sessions_workspace_node",
            table_name="debate_sessions",
        )
        op.drop_table("debate_sessions")
