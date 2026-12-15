"""Expand canvas topology key storage for 10k+ node layouts.

Revision ID: 20261215_0010
Revises: 20261016_0009
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0010"
down_revision: Union[str, None] = "20261016_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "canvas_layouts" not in inspector.get_table_names():
        return
    columns = {column["name"]: column for column in inspector.get_columns("canvas_layouts")}
    column = columns.get("topology_key")
    if column is None:
        return
    if isinstance(column["type"], sa.Text):
        return
    op.alter_column(
        "canvas_layouts",
        "topology_key",
        existing_type=sa.String(length=100000),
        type_=sa.Text(),
        existing_nullable=False,
    )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if "canvas_layouts" not in inspector.get_table_names():
        return
    columns = {column["name"]: column for column in inspector.get_columns("canvas_layouts")}
    column = columns.get("topology_key")
    if column is None or not isinstance(column["type"], sa.Text):
        return
    op.alter_column(
        "canvas_layouts",
        "topology_key",
        existing_type=sa.Text(),
        type_=sa.String(length=100000),
        existing_nullable=False,
        postgresql_using="left(topology_key, 100000)",
    )
