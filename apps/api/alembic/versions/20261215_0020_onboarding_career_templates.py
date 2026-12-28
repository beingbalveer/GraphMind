"""add user onboarding profiles for goal-setting and career templates

Revision ID: 20261215_0020_onboarding
Revises: 20261215_0019_bd123
Create Date: 2026-12-15

The stored revision id stays within Alembic's default 32-character
``alembic_version.version_num`` column; the descriptive feature suffix lives in
the migration filename.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0020_onboarding"
down_revision: Union[str, None] = "20261215_0019_bd123"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "user_onboarding_profiles" not in tables:
        op.create_table(
            "user_onboarding_profiles",
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column(
                "status", sa.String(length=16), nullable=False, server_default="in_progress"
            ),
            sa.Column("goal", sa.Text(), nullable=True),
            sa.Column("level", sa.String(length=16), nullable=True),
            sa.Column("minutes_per_day", sa.Integer(), nullable=True),
            sa.Column("career_template_id", sa.String(length=64), nullable=True),
            sa.Column("roadmap_job_id", sa.String(length=64), nullable=True),
            sa.Column("workspace_id", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("user_id", name="pk_user_onboarding_profiles"),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_onboarding_user",
            ),
            sa.ForeignKeyConstraint(
                ["roadmap_job_id"],
                ["roadmap_jobs.id"],
                ondelete="SET NULL",
                name="fk_onboarding_roadmap_job",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="SET NULL",
                name="fk_onboarding_workspace",
            ),
            sa.CheckConstraint(
                "status IN ('in_progress','completed','skipped')",
                name="ck_onboarding_status",
            ),
            sa.CheckConstraint(
                "level IS NULL OR level IN ('beginner','intermediate','advanced')",
                name="ck_onboarding_level",
            ),
            sa.CheckConstraint(
                "minutes_per_day IS NULL OR minutes_per_day IN (15,30,60)",
                name="ck_onboarding_minutes",
            ),
            sa.CheckConstraint(
                "status <> 'completed' OR "
                "(goal IS NOT NULL AND level IS NOT NULL AND minutes_per_day IS NOT NULL)",
                name="ck_onboarding_completed_answers",
            ),
        )


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "user_onboarding_profiles" in tables:
        op.drop_table("user_onboarding_profiles")
