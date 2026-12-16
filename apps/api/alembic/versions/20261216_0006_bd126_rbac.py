"""add enterprise RBAC branch roles and SSO tables

Revision ID: 20261216_0006_bd126_rbac
Revises: 20261216_0005_bd122_curriculum
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_0006_bd126_rbac"
down_revision: Union[str, None] = "20261216_0005_bd122_curriculum"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "workspace_branch_roles" not in tables:
        op.create_table(
            "workspace_branch_roles",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("branch_node_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False, server_default="viewer"),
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
                "role IN ('viewer', 'contributor', 'editor')",
                name="ck_workspace_branch_roles_role",
            ),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["branch_node_id"], ["nodes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "workspace_id",
                "branch_node_id",
                "user_id",
                name="uq_workspace_branch_role_user",
            ),
        )
        op.create_index(
            "idx_branch_roles_workspace_user",
            "workspace_branch_roles",
            ["workspace_id", "user_id"],
            unique=False,
        )

    if "sso_providers" not in tables:
        op.create_table(
            "sso_providers",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False, server_default="SSO Provider"),
            sa.Column("protocol", sa.String(length=16), nullable=False, server_default="oidc"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("config", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("client_secret", sa.Text(), nullable=True),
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
                "protocol IN ('oidc', 'saml')", name="ck_sso_providers_protocol"
            ),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "idx_sso_providers_workspace",
            "sso_providers",
            ["workspace_id"],
            unique=False,
        )

    if "sso_domains" not in tables:
        op.create_table(
            "sso_domains",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("provider_id", sa.String(length=64), nullable=False),
            sa.Column("domain", sa.String(length=255), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["provider_id"], ["sso_providers.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("domain", name="uq_sso_domain"),
        )
        op.create_index(
            "idx_sso_domains_provider",
            "sso_domains",
            ["provider_id"],
            unique=False,
        )

    if "sso_identities" not in tables:
        op.create_table(
            "sso_identities",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("provider_id", sa.String(length=64), nullable=False),
            sa.Column("user_id", sa.String(length=64), nullable=False),
            sa.Column("subject", sa.String(length=512), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["provider_id"], ["sso_providers.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "provider_id", "subject", name="uq_sso_identity_subject"
            ),
        )
        op.create_index(
            "idx_sso_identities_user",
            "sso_identities",
            ["user_id"],
            unique=False,
        )

    if "sso_auth_flows" not in tables:
        op.create_table(
            "sso_auth_flows",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("provider_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", sa.String(length=64), nullable=False),
            sa.Column("protocol", sa.String(length=16), nullable=False),
            sa.Column("state", sa.String(length=255), nullable=False),
            sa.Column("nonce", sa.String(length=255), nullable=True),
            sa.Column("code_verifier", sa.String(length=255), nullable=True),
            sa.Column("request_id", sa.String(length=255), nullable=True),
            sa.Column("return_to", sa.String(length=512), nullable=False, server_default="/"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.ForeignKeyConstraint(["provider_id"], ["sso_providers.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("state", name="uq_sso_auth_flow_state"),
            sa.UniqueConstraint("request_id", name="uq_sso_auth_flow_request_id"),
        )
        op.create_index(
            "idx_sso_auth_flows_provider",
            "sso_auth_flows",
            ["provider_id"],
            unique=False,
        )

    if "sso_consumed_assertions" not in tables:
        op.create_table(
            "sso_consumed_assertions",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("provider_id", sa.String(length=64), nullable=False),
            sa.Column("identifier", sa.String(length=512), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "consumed_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.ForeignKeyConstraint(["provider_id"], ["sso_providers.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "provider_id",
                "identifier",
                name="uq_sso_consumed_assertion_identifier",
            ),
        )
        op.create_index(
            "idx_sso_consumed_assertions_provider",
            "sso_consumed_assertions",
            ["provider_id"],
            unique=False,
        )

    # Safe backfill/normalization of existing membership rows.
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    if {"workspace_members", "workspaces"}.issubset(tables):
        op.execute(
            sa.text(
                "UPDATE workspace_members SET role = 'viewer' "
                "WHERE role IS NULL OR role NOT IN "
                "('viewer', 'contributor', 'editor', 'admin', 'owner')"
            )
        )
        membership_columns = {
            col["name"] for col in inspector.get_columns("workspace_members")
        }
        if {"id", "workspace_id", "user_id", "role", "created_at"}.issubset(membership_columns):
            op.execute(
                sa.text(
                    "INSERT INTO workspace_members "
                    "(id, workspace_id, user_id, role, created_at) "
                    "SELECT 'wsm_' || substr(md5(random()::text || w.id || w.owner_id), 1, 12), "
                    "w.id, w.owner_id, 'owner', NOW() "
                    "FROM workspaces w "
                    "WHERE w.owner_id IS NOT NULL AND NOT EXISTS ("
                    "  SELECT 1 FROM workspace_members wm "
                    "  WHERE wm.workspace_id = w.id AND wm.user_id = w.owner_id"
                    ") ON CONFLICT (workspace_id, user_id) DO NOTHING"
                )
            )


def downgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    for table, index in (
        ("sso_consumed_assertions", "idx_sso_consumed_assertions_provider"),
        ("sso_auth_flows", "idx_sso_auth_flows_provider"),
        ("sso_identities", "idx_sso_identities_user"),
        ("sso_domains", "idx_sso_domains_provider"),
        ("sso_providers", "idx_sso_providers_workspace"),
        ("workspace_branch_roles", "idx_branch_roles_workspace_user"),
    ):
        if table in tables:
            existing_indexes = {
                idx["name"] for idx in inspector.get_indexes(table)
            }
            if index in existing_indexes:
                op.drop_index(index, table_name=table)
            op.drop_table(table)
