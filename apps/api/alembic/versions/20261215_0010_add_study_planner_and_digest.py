"""add study planner and daily revision digest tables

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

    if "study_plans" not in tables:
        op.create_table(
            "study_plans",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("available_minutes", sa.Integer(), nullable=False),
            sa.Column("total_minutes", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_study_plans"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_study_plans_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_study_plans_user",
            ),
            sa.CheckConstraint(
                "available_minutes >= 5 AND available_minutes <= 240",
                name="ck_study_plan_available_minutes",
            ),
            sa.CheckConstraint("total_minutes >= 0", name="ck_study_plan_total_minutes"),
        )
        op.create_index(
            "idx_study_plans_owner_workspace_created",
            "study_plans",
            ["user_id", "workspace_id", "created_at"],
            unique=False,
        )

    if "study_plan_items" not in tables:
        op.create_table(
            "study_plan_items",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("plan_id", sa.String(length=64), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("kind", sa.String(length=16), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("minutes", sa.Integer(), nullable=False),
            sa.Column("target_kind", sa.String(length=24), nullable=False),
            sa.Column("target_ref", sa.JSON(), nullable=False),
            sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_study_plan_items"),
            sa.ForeignKeyConstraint(
                ["plan_id"],
                ["study_plans.id"],
                ondelete="CASCADE",
                name="fk_study_plan_items_plan",
            ),
            sa.CheckConstraint("minutes >= 1", name="ck_study_plan_item_minutes"),
            sa.CheckConstraint("position >= 0", name="ck_study_plan_item_position"),
        )
        op.create_index(
            "idx_study_plan_items_plan_position",
            "study_plan_items",
            ["plan_id", "position"],
            unique=False,
        )

    if "daily_revision_digests" not in tables:
        op.create_table(
            "daily_revision_digests",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("digest_date", sa.Date(), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("daily_minutes", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_daily_revision_digests"),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_daily_revision_digests_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_daily_revision_digests_user",
            ),
            sa.UniqueConstraint(
                "user_id",
                "workspace_id",
                "digest_date",
                name="uq_daily_digest_user_workspace_date",
            ),
        )
        op.create_index(
            "idx_daily_digest_owner_workspace_date",
            "daily_revision_digests",
            ["user_id", "workspace_id", "digest_date"],
            unique=False,
        )

    if "digest_outbox_messages" not in tables:
        op.create_table(
            "digest_outbox_messages",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("digest_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("template_name", sa.String(length=64), nullable=False),
            sa.Column("subject", sa.String(length=255), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id", name="pk_digest_outbox_messages"),
            sa.ForeignKeyConstraint(
                ["digest_id"],
                ["daily_revision_digests.id"],
                ondelete="CASCADE",
                name="fk_digest_outbox_digest",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_digest_outbox_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_digest_outbox_user",
            ),
            sa.UniqueConstraint("digest_id", name="uq_digest_outbox_digest"),
        )
        op.create_index(
            "idx_digest_outbox_owner_status",
            "digest_outbox_messages",
            ["user_id", "status"],
            unique=False,
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "digest_outbox_messages" in tables:
        op.drop_index(
            "idx_digest_outbox_owner_status", table_name="digest_outbox_messages"
        )
        op.drop_table("digest_outbox_messages")
    if "daily_revision_digests" in tables:
        op.drop_index(
            "idx_daily_digest_owner_workspace_date", table_name="daily_revision_digests"
        )
        op.drop_table("daily_revision_digests")
    if "study_plan_items" in tables:
        op.drop_index("idx_study_plan_items_plan_position", table_name="study_plan_items")
        op.drop_table("study_plan_items")
    if "study_plans" in tables:
        op.drop_index("idx_study_plans_owner_workspace_created", table_name="study_plans")
        op.drop_table("study_plans")
