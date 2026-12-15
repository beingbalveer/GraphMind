"""Migration round-trip coverage for additive canvas view state columns."""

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
    / "20261215_0014_add_canvas_view_state.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("canvas_view_state_migration", MIGRATION_PATH)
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
    schema = f"canvas_view_state_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(
        text(
            "CREATE TABLE canvas_layouts ("
            "workspace_id varchar(64) NOT NULL, chat_id varchar(64) NOT NULL, "
            "graph_kind varchar(20) NOT NULL, layout_version varchar(32) NOT NULL, "
            "positions json NOT NULL, viewport json, topology_key varchar(100000) NOT NULL, "
            "revision integer NOT NULL, created_at timestamptz NOT NULL, "
            "updated_at timestamptz NOT NULL, PRIMARY KEY (workspace_id, chat_id, graph_kind))"
        )
    )
    await connection.execute(
        text(
            "INSERT INTO canvas_layouts (workspace_id, chat_id, graph_kind, layout_version, "
            "positions, viewport, topology_key, revision, created_at, updated_at) "
            "VALUES ('ws-1', 'chat-1', 'conversation', 'spine-v1', '{}'::json, NULL, "
            "'legacy', 1, NOW(), NOW())"
        )
    )
    return connection, transaction


async def _columns(connection: AsyncConnection) -> set[str]:
    return {
        row[0]
        for row in await connection.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'canvas_layouts'"
            )
        )
    }


async def test_migration_chains_after_active_learning_modes() -> None:
    migration = _migration()
    assert migration.revision == "20261215_0014"
    assert migration.down_revision == "20261215_0013"


@pytest.mark.asyncio
async def test_canvas_view_state_migration_is_additive_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")
        columns = await _columns(connection)
        assert {"collapsed_node_ids", "focus_mode", "focus_node_id"} <= columns

        row = (
            await connection.execute(
                text(
                    "SELECT collapsed_node_ids, focus_mode, focus_node_id "
                    "FROM canvas_layouts WHERE workspace_id = 'ws-1'"
                )
            )
        ).one()
        assert row[0] == []
        assert row[1] is False
        assert row[2] is None

        await connection.execute(
            text(
                "UPDATE canvas_layouts SET collapsed_node_ids = '[\"segment:a\"]'::json, "
                "focus_mode = true, focus_node_id = 'segment:a' WHERE workspace_id = 'ws-1'"
            )
        )
        updated = (
            await connection.execute(
                text(
                    "SELECT collapsed_node_ids, focus_mode, focus_node_id "
                    "FROM canvas_layouts WHERE workspace_id = 'ws-1'"
                )
            )
        ).one()
        assert updated[0] == ["segment:a"]
        assert updated[1] is True
        assert updated[2] == "segment:a"

        await _run(connection, direction="downgrade")
        remaining = await _columns(connection)
        assert not ({"collapsed_node_ids", "focus_mode", "focus_node_id"} & remaining)
        count = (
            await connection.execute(text("SELECT count(*) FROM canvas_layouts"))
        ).scalar_one()
        assert count == 1
    finally:
        await transaction.rollback()
        await connection.close()
