"""add topic self assessments table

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
    if "topic_self_assessments" not in tables:
        op.create_table(
            "topic_self_assessments",
            sa.Column("roadmap_id", sa.String(length=64), nullable=False),
            sa.Column("topic_id", sa.String(length=64), nullable=False),
            sa.Column("owner_id", sa.String(length=64), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="ready"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint(
                "roadmap_id", "topic_id", "owner_id", name="pk_topic_self_assessments"
            ),
            sa.ForeignKeyConstraint(
                ["roadmap_id", "topic_id"],
                ["curriculum_items.roadmap_id", "curriculum_items.id"],
                ondelete="CASCADE",
                name="fk_self_assessment_identity",
            ),
            sa.ForeignKeyConstraint(
                ["owner_id"],
                ["users.id"],
                ondelete="CASCADE",
                name="fk_self_assessment_owner",
            ),
            sa.CheckConstraint(
                "status IN ('ready','needs_practice')", name="ck_self_assessment_status"
            ),
        )
        op.create_index(
            "idx_self_assessment_owner",
            "topic_self_assessments",
            ["owner_id", "roadmap_id"],
            unique=False,
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "topic_self_assessments" in tables:
        op.drop_index("idx_self_assessment_owner", table_name="topic_self_assessments")
        op.drop_table("topic_self_assessments")
