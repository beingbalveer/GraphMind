"""BD-115: migration round-trip coverage for node annotations."""

import importlib.util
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

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "20261216_0008_bd115_annotations.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("annotation_migration", MIGRATION_PATH)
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
    schema = f"annotation_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE nodes (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("INSERT INTO users VALUES ('user-a')"))
    await connection.execute(text("INSERT INTO workspaces VALUES ('ws-a')"))
    await connection.execute(text("INSERT INTO nodes VALUES ('node-a')"))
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


async def test_migration_links_to_the_linear_head() -> None:
    migration = _migration()
    assert migration.revision == "20261216_0008_bd115_annotations"
    assert migration.down_revision == "20261216_0007_bd127_audit_cmek"


@pytest.mark.asyncio
async def test_fresh_migration_is_complete_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")  # Idempotent on an existing schema.

        assert "node_annotations" in await _table_names(connection)

        indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = 'node_annotations'"
                )
            )
        }
        assert "idx_node_annotations_workspace_user" in indexes
        assert "idx_node_annotations_node_user" in indexes

        await connection.execute(
            text(
                "INSERT INTO node_annotations "
                "(id, workspace_id, node_id, user_id, type, content, created_at, updated_at) "
                "VALUES ('ann-1', 'ws-a', 'node-a', 'user-a', 'note', 'hello', NOW(), NOW())"
            )
        )
        row = (
            await connection.execute(
                text("SELECT type, content FROM node_annotations WHERE id = 'ann-1'")
            )
        ).one()
        assert tuple(row) == ("note", "hello")

        await _run(connection, direction="downgrade")
        assert "node_annotations" not in await _table_names(connection)

        # Downgrade is idempotent too.
        await _run(connection, direction="downgrade")
    finally:
        await transaction.rollback()
        await connection.close()
