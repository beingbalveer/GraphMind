"""add immutable audit log and per-workspace CMEK tables

Revision ID: 20261216_0003_bd127_audit_cmek
Revises: 20261215_0020_onboarding
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20261216_0003_bd127_audit_cmek"
down_revision: Union[str, None] = "20261215_0020_onboarding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNED_TABLES = (
    "audit_log_entries",
    "audit_chain_heads",
    "workspace_cmek_configs",
    "workspace_cmek_keys",
)


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())

    if "audit_log_entries" not in tables:
        op.create_table(
            "audit_log_entries",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("sequence", sa.BigInteger(), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("actor_id", sa.String(length=64), nullable=True),
            sa.Column("action", sa.String(length=64), nullable=False),
            sa.Column("target_type", sa.String(length=64), nullable=True),
            sa.Column("target_id", sa.String(length=128), nullable=True),
            sa.Column("summary", sa.String(length=512), nullable=False),
            sa.Column("metadata", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("prev_hash", sa.String(length=64), nullable=False),
            sa.Column("entry_hash", sa.String(length=64), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_audit_log_entries"),
            sa.UniqueConstraint("sequence", name="uq_audit_log_sequence"),
            sa.UniqueConstraint("entry_hash", name="uq_audit_log_entry_hash"),
        )
        op.create_index(
            "idx_audit_log_workspace_sequence",
            "audit_log_entries",
            ["workspace_id", "sequence"],
        )
        op.create_index(
            "idx_audit_log_workspace_created",
            "audit_log_entries",
            ["workspace_id", "created_at"],
        )
        op.create_index("idx_audit_log_action", "audit_log_entries", ["action"])
        op.create_index("ix_audit_log_entries_workspace_id", "audit_log_entries", ["workspace_id"])
        op.create_index("ix_audit_log_entries_actor_id", "audit_log_entries", ["actor_id"])

    if "audit_chain_heads" not in tables:
        op.create_table(
            "audit_chain_heads",
            sa.Column("id", sa.String(length=32), nullable=False),
            sa.Column("last_sequence", sa.BigInteger(), nullable=False),
            sa.Column("last_hash", sa.String(length=64), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id", name="pk_audit_chain_heads"),
        )

    if "workspace_cmek_configs" not in tables:
        op.create_table(
            "workspace_cmek_configs",
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("key_id", sa.String(length=512), nullable=False),
            sa.Column("current_key_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_workspace_cmek_config_workspace",
            ),
            sa.PrimaryKeyConstraint("workspace_id", name="pk_workspace_cmek_configs"),
        )

    if "workspace_cmek_keys" not in tables:
        op.create_table(
            "workspace_cmek_keys",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("key_version", sa.Integer(), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("key_id", sa.String(length=512), nullable=False),
            sa.Column("wrapped_dek", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                ondelete="CASCADE",
                name="fk_workspace_cmek_key_workspace",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_workspace_cmek_keys"),
            sa.UniqueConstraint(
                "workspace_id", "key_version", name="uq_workspace_cmek_key_version"
            ),
        )
        op.create_index(
            "ix_workspace_cmek_keys_workspace_id", "workspace_cmek_keys", ["workspace_id"]
        )


def downgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in reversed(OWNED_TABLES):
        if table in tables:
            op.drop_table(table)
