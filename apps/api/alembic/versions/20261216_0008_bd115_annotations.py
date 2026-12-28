"""add node annotations

Revision ID: 20261216_0008_bd115_annotations
Revises: 20261216_0007_bd127_audit_cmek
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261216_0008_bd115_annotations"
down_revision: Union[str, None] = "20261216_0007_bd127_audit_cmek"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "node_annotations" in tables:
        return

    op.create_table(
        "node_annotations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("node_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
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
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "idx_node_annotations_workspace_user",
        "node_annotations",
        ["workspace_id", "user_id"],
        unique=False,
    )
    op.create_index(
        "idx_node_annotations_node_user",
        "node_annotations",
        ["node_id", "user_id"],
        unique=False,
    )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "node_annotations" not in tables:
        return

    op.drop_index("idx_node_annotations_node_user", table_name="node_annotations")
    op.drop_index("idx_node_annotations_workspace_user", table_name="node_annotations")
    op.drop_table("node_annotations")
