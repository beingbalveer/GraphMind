"""add canvas view state (collapse and focus)

Revision ID: 20261215_0012
Revises: 20261215_0011
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0012"
down_revision: Union[str, None] = "20261215_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "canvas_layouts" not in set(inspector.get_table_names()):
        return
    columns = {column["name"] for column in inspector.get_columns("canvas_layouts")}
    if "collapsed_node_ids" not in columns:
        op.add_column(
            "canvas_layouts",
            sa.Column(
                "collapsed_node_ids",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'::json"),
            ),
        )
    if "focus_mode" not in columns:
        op.add_column(
            "canvas_layouts",
            sa.Column(
                "focus_mode",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
        )
    if "focus_node_id" not in columns:
        op.add_column(
            "canvas_layouts",
            sa.Column("focus_node_id", sa.String(length=64), nullable=True),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "canvas_layouts" not in set(inspector.get_table_names()):
        return
    columns = {column["name"] for column in inspector.get_columns("canvas_layouts")}
    if "focus_node_id" in columns:
        op.drop_column("canvas_layouts", "focus_node_id")
    if "focus_mode" in columns:
        op.drop_column("canvas_layouts", "focus_mode")
    if "collapsed_node_ids" in columns:
        op.drop_column("canvas_layouts", "collapsed_node_ids")
