"""add auto-curriculum daily plan table

Revision ID: 20261216_0002_bd122_curriculum
Revises: 20261215_0020_onboarding
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261216_0002_bd122_curriculum"
down_revision: Union[str, None] = "20261215_0020_onboarding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "auto_curriculum_plans" not in tables:
        op.create_table(
            "auto_curriculum_plans",
            sa.Column("roadmap_id", sa.String(length=64), nullable=False),
            sa.Column("revision_id", sa.String(length=64), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("target_date", sa.Date(), nullable=False),
            sa.Column("daily_minutes", sa.Integer(), nullable=False),
            sa.Column(
                "catch_up_through_day",
                sa.Integer(),
                nullable=False,
                server_default="0",
            ),
            sa.Column("schedule", sa.JSON(), nullable=False),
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
                "daily_minutes BETWEEN 15 AND 600",
                name="ck_auto_curriculum_plan_daily_minutes",
            ),
            sa.CheckConstraint(
                "catch_up_through_day >= 0",
                name="ck_auto_curriculum_plan_catch_up",
            ),
            sa.CheckConstraint(
                "target_date >= start_date",
                name="ck_auto_curriculum_plan_dates",
            ),
            sa.ForeignKeyConstraint(
                ["roadmap_id"],
                ["roadmaps.id"],
                ondelete="CASCADE",
                name="fk_auto_curriculum_plans_roadmap",
            ),
            sa.PrimaryKeyConstraint("roadmap_id"),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "auto_curriculum_plans" in tables:
        op.drop_table("auto_curriculum_plans")
