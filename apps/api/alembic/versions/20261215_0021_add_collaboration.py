"""add real-time collaboration tables

Revision ID: 20261215_0021
Revises: 20261216_0006_bd126_rbac
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261215_0021"
down_revision: Union[str, None] = "20261216_0006_bd126_rbac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "collab_documents" not in tables:
        op.create_table(
            "collab_documents",
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("chat_id", sa.String(length=64), nullable=False),
            sa.Column("doc_kind", sa.String(length=20), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("state", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("workspace_id", "chat_id", "doc_kind", name="pk_collab_documents"),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
                name="fk_collab_documents_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["chat_id"], ["nodes.id"], ondelete="CASCADE",
                name="fk_collab_documents_chat",
            ),
            sa.CheckConstraint(
                "doc_kind IN ('conversation', 'curriculum')", name="ck_collab_document_kind"
            ),
            sa.CheckConstraint("revision >= 0", name="ck_collab_document_revision"),
        )
    if "collab_ops" not in tables:
        op.create_table(
            "collab_ops",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("chat_id", sa.String(length=64), nullable=False),
            sa.Column("doc_kind", sa.String(length=20), nullable=False),
            sa.Column("op_id", sa.String(length=128), nullable=False),
            sa.Column("actor_id", sa.String(length=128), nullable=False),
            sa.Column("clock", sa.BigInteger(), nullable=False),
            sa.Column("op_type", sa.String(length=16), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_collab_ops"),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
                name="fk_collab_ops_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["chat_id"], ["nodes.id"], ondelete="CASCADE",
                name="fk_collab_ops_chat",
            ),
            sa.UniqueConstraint("op_id", name="uq_collab_ops_op_id"),
            sa.CheckConstraint(
                "doc_kind IN ('conversation', 'curriculum')", name="ck_collab_op_kind"
            ),
            sa.CheckConstraint("op_type IN ('set', 'delete')", name="ck_collab_op_type"),
        )
        op.create_index("ix_collab_ops_workspace_id", "collab_ops", ["workspace_id"])
        op.create_index("ix_collab_ops_chat_id", "collab_ops", ["chat_id"])
        op.create_index("ix_collab_ops_op_id", "collab_ops", ["op_id"], unique=True)
        op.create_index(
            "idx_collab_ops_room_created",
            "collab_ops",
            ["workspace_id", "chat_id", "doc_kind", "created_at"],
        )
    if "branch_merge_resolutions" not in tables:
        op.create_table(
            "branch_merge_resolutions",
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("parent_node_id", sa.String(length=64), nullable=False),
            sa.Column("merge_key", sa.String(length=128), nullable=False),
            sa.Column("winner_node_id", sa.String(length=64), nullable=False),
            sa.Column("ordered_node_ids", sa.JSON(), nullable=False),
            sa.Column("rank", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("provenance", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint(
                "workspace_id", "parent_node_id", "merge_key", name="pk_branch_merge_resolutions"
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
                name="fk_branch_merge_workspace",
            ),
            sa.ForeignKeyConstraint(
                ["parent_node_id"], ["nodes.id"], ondelete="CASCADE",
                name="fk_branch_merge_parent",
            ),
            sa.CheckConstraint("rank >= 0", name="ck_branch_merge_rank"),
        )


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "branch_merge_resolutions" in tables:
        op.drop_table("branch_merge_resolutions")
    if "collab_ops" in tables:
        op.drop_table("collab_ops")
    if "collab_documents" in tables:
        op.drop_table("collab_documents")
