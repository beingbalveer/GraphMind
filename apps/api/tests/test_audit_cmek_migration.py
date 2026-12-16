"""Migration round-trip and linear-head coverage for audit log + CMEK (BD-127)."""

import importlib.util
import re
import uuid
from pathlib import Path
from types import ModuleType

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from database import get_engine
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncTransaction

VERSIONS_DIR = Path(__file__).parents[1] / "alembic" / "versions"
MIGRATION_PATH = VERSIONS_DIR / "20261216_0003_bd127_audit_cmek.py"

OWNED_TABLES = (
    "audit_log_entries",
    "audit_chain_heads",
    "workspace_cmek_configs",
    "workspace_cmek_keys",
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("audit_cmek_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def _run(connection: AsyncConnection, *, direction: str) -> None:
    migration = _migration()

    def run(sync_connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_connection)):
            if direction == "upgrade":
                migration.upgrade()
            else:
                migration.downgrade()

    await connection.run_sync(run)


async def _migration_schema() -> tuple[AsyncConnection, AsyncTransaction]:
    engine = get_engine()
    connection = await engine.connect()
    transaction = await connection.begin()
    schema = f"audit_cmek_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    # Minimal prerequisite referenced by workspace_cmek_configs/keys.
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    return connection, transaction


async def _table_names(connection: AsyncConnection) -> set[str]:
    return {
        row[0]
        for row in await connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema()"
            )
        )
    }


def test_migration_links_to_the_linear_head() -> None:
    migration = _migration()
    assert migration.revision == "20261216_0003_bd127_audit_cmek"
    assert migration.down_revision == "20261215_0020_onboarding"

    revisions: set[str] = set()
    down_revisions: set[str] = set()
    for path in sorted(VERSIONS_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        revision_match = re.search(r'^revision(?:\s*:\s*\w+)?\s*=\s*"([^"]+)"', source, re.M)
        assert revision_match, f"missing revision in {path.name}"
        revisions.add(revision_match.group(1))
        down_match = re.search(
            r'^down_revision(?:\s*:\s*[^=]+)?\s*=\s*(?:"([^"]+)"|None)',
            source,
            re.M,
        )
        assert down_match, f"missing down_revision in {path.name}"
        if down_match.group(1):
            down_revisions.add(down_match.group(1))
    heads = revisions - down_revisions
    assert heads == {"20261216_0003_bd127_audit_cmek"}, f"expected a single linear head, found {sorted(heads)}"


@pytest.mark.asyncio
async def test_fresh_migration_is_complete_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")  # Idempotent on an existing schema.

        assert set(OWNED_TABLES) <= await _table_names(connection)

        audit_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'audit_log_entries'::regclass"
                )
            )
        }
        assert {
            "pk_audit_log_entries",
            "uq_audit_log_sequence",
            "uq_audit_log_entry_hash",
        } <= audit_constraints

        audit_indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = 'audit_log_entries'"
                )
            )
        }
        assert {
            "idx_audit_log_workspace_sequence",
            "idx_audit_log_workspace_created",
            "idx_audit_log_action",
        } <= audit_indexes

        cmek_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'workspace_cmek_keys'::regclass"
                )
            )
        }
        assert "uq_workspace_cmek_key_version" in cmek_constraints

        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws-1')"))
        await connection.execute(
            text(
                "INSERT INTO audit_log_entries "
                "(id, sequence, workspace_id, actor_id, action, target_type, target_id, "
                "summary, metadata, created_at, prev_hash, entry_hash) VALUES "
                "('aud-1', 1, 'ws-1', 'usr-1', 'node.created', 'node', 'node-1', "
                "'Created node', '{}'::json, NOW(), repeat('0', 64), repeat('a', 64))"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO audit_chain_heads (id, last_sequence, last_hash, updated_at) "
                "VALUES ('global', 1, repeat('a', 64), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO workspace_cmek_configs "
                "(workspace_id, provider, key_id, current_key_version, enabled, "
                "created_at, updated_at) VALUES "
                "('ws-1', 'local', 'local-master', 1, true, NOW(), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO workspace_cmek_keys "
                "(id, workspace_id, key_version, provider, key_id, wrapped_dek, status, "
                "created_at, retired_at) VALUES "
                "('cmk-1', 'ws-1', 1, 'local', 'local-master', 'wrapped', 'active', NOW(), NULL)"
            )
        )
        counts = {
            table: (await connection.execute(text(f'SELECT count(*) FROM "{table}"'))).scalar_one()
            for table in OWNED_TABLES
        }
        assert counts == {
            "audit_log_entries": 1,
            "audit_chain_heads": 1,
            "workspace_cmek_configs": 1,
            "workspace_cmek_keys": 1,
        }

        await _run(connection, direction="downgrade")
        remaining = await _table_names(connection)
        assert not (set(OWNED_TABLES) & remaining)
    finally:
        await transaction.rollback()
        await connection.close()
