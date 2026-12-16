"""Migration integrity checks for enterprise RBAC and SSO tables."""

import importlib.util
import uuid
from pathlib import Path
from types import ModuleType

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from database import get_engine
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncTransaction

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "20261216_0006_bd126_rbac.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("enterprise_rbac_sso_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def _run_upgrade(connection: AsyncConnection) -> None:
    migration = _migration()

    def run(sync_connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_connection)):
            migration.upgrade()

    await connection.run_sync(run)


async def _run_downgrade(connection: AsyncConnection) -> None:
    migration = _migration()

    def run(sync_connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_connection)):
            migration.downgrade()

    await connection.run_sync(run)


async def _migration_schema() -> tuple[AsyncConnection, AsyncTransaction]:
    engine = get_engine()
    connection = await engine.connect()
    transaction = await connection.begin()
    schema = f"enterprise_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
    await connection.execute(
        text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY, owner_id varchar(64))")
    )
    await connection.execute(text("CREATE TABLE nodes (id varchar(64) PRIMARY KEY)"))
    await connection.execute(
        text(
            "CREATE TABLE workspace_members ("
            "id varchar(64) PRIMARY KEY, "
            "workspace_id varchar(64) NOT NULL, "
            "user_id varchar(64) NOT NULL, "
            "role varchar(32), "
            "created_at timestamptz NOT NULL DEFAULT NOW(), "
            "CONSTRAINT uq_workspace_member_user UNIQUE (workspace_id, user_id))"
        )
    )
    return connection, transaction


def test_alembic_has_single_linear_head_after_enterprise_migration() -> None:
    config_path = Path(__file__).parents[1] / "alembic.ini"
    config = Config(str(config_path))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert heads == ["20261216_0008_bd115_annotations"]
    revision = script.get_revision("20261216_0006_bd126_rbac")
    assert revision is not None
    assert revision.down_revision == "20261216_0005_bd122_curriculum"


@pytest.mark.asyncio
async def test_migration_is_idempotent_reversible_and_backfills_memberships() -> None:
    connection, transaction = await _migration_schema()
    try:
        await connection.execute(
            text("INSERT INTO users (id) VALUES ('u1'), ('u2'), ('u3')")
        )
        await connection.execute(
            text(
                "INSERT INTO workspaces (id, owner_id) VALUES "
                "('w_missing', 'u1'), ('w_existing', 'u2'), ('w_weird', 'u3')"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO workspace_members (id, workspace_id, user_id, role) VALUES "
                "('wm1', 'w_existing', 'u2', 'owner'), "
                "('wm2', 'w_existing', 'u3', 'legacy_unknown'), "
                "('wm3', 'w_weird', 'u3', 'viewer')"
            )
        )

        await _run_upgrade(connection)
        await _run_upgrade(connection)

        tables = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert {
            "workspace_branch_roles",
            "sso_providers",
            "sso_domains",
            "sso_identities",
            "sso_auth_flows",
            "sso_consumed_assertions",
        } <= tables

        branch_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'workspace_branch_roles'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "branch_node_id",
            "user_id",
            "role",
            "created_at",
            "updated_at",
        } <= branch_columns
        provider_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'sso_providers'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "name",
            "protocol",
            "enabled",
            "config",
            "client_secret",
            "created_at",
            "updated_at",
        } <= provider_columns
        constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT constraint_name FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert {
            "uq_workspace_branch_role_user",
            "ck_workspace_branch_roles_role",
            "ck_sso_providers_protocol",
            "uq_sso_domain",
            "uq_sso_identity_subject",
            "uq_sso_auth_flow_state",
            "uq_sso_auth_flow_request_id",
            "uq_sso_consumed_assertion_identifier",
        } <= constraints

        # Invalid legacy role normalized safely.
        normalized = await connection.scalar(
            text("SELECT role FROM workspace_members WHERE id = 'wm2'")
        )
        assert normalized == "viewer"

        # Missing owner membership row is backfilled; existing rows are preserved.
        backfilled = await connection.scalar(
            text(
                "SELECT role FROM workspace_members "
                "WHERE workspace_id = 'w_missing' AND user_id = 'u1'"
            )
        )
        assert backfilled == "owner"
        existing_role = await connection.scalar(
            text("SELECT role FROM workspace_members WHERE id = 'wm1'")
        )
        assert existing_role == "owner"
        weird_role = await connection.scalar(
            text("SELECT role FROM workspace_members WHERE id = 'wm3'")
        )
        assert weird_role == "viewer"
        missing_count = await connection.scalar(
            text(
                "SELECT count(*) FROM workspace_members "
                "WHERE workspace_id = 'w_missing'"
            )
        )
        assert missing_count == 1

        await _run_downgrade(connection)
        await _run_downgrade(connection)
        remaining = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert "workspace_branch_roles" not in remaining
        assert "sso_providers" not in remaining
        assert "sso_domains" not in remaining
        assert "sso_identities" not in remaining
        assert "sso_auth_flows" not in remaining
        assert "sso_consumed_assertions" not in remaining
        # Pre-existing membership rows survive downgrade.
        assert (
            await connection.scalar(
                text("SELECT count(*) FROM workspace_members")
            )
            == 4
        )
    finally:
        await transaction.rollback()
        await connection.close()
