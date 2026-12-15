"""Regression coverage for expanding canvas topology keys to support 10k+ layouts."""

import importlib.util
import uuid
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from database import get_engine
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "20261215_0014_expand_canvas_topology_key.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("canvas_topology_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


async def _run(connection: AsyncConnection, action: str) -> None:
    migration = _migration()

    def invoke(sync_connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_connection)):
            getattr(migration, action)()

    await connection.run_sync(invoke)


@pytest.mark.asyncio
async def test_canvas_topology_key_migration_round_trip() -> None:
    engine = get_engine()
    connection = await engine.connect()
    transaction = await connection.begin()
    schema = f"canvas_migration_{uuid.uuid4().hex}"
    try:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        await connection.execute(
            text(
                "CREATE TABLE canvas_layouts ("
                "workspace_id varchar(64) NOT NULL, "
                "chat_id varchar(64) NOT NULL, "
                "graph_kind varchar(20) NOT NULL, "
                "topology_key varchar(100000) NOT NULL, "
                "PRIMARY KEY (workspace_id, chat_id, graph_kind))"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO canvas_layouts VALUES ('w', 'c', 'conversation', 'short')"
            )
        )

        await _run(connection, "upgrade")
        columns = await connection.run_sync(
            lambda sync: {c["name"]: c["type"] for c in sa.inspect(sync).get_columns("canvas_layouts")}
        )
        assert isinstance(columns["topology_key"], sa.Text)
        long_key = "k" * 150000
        await connection.execute(
            text("UPDATE canvas_layouts SET topology_key = :key"),
            {"key": long_key},
        )
        stored = await connection.scalar(text("SELECT length(topology_key) FROM canvas_layouts"))
        assert stored == 150000

        await _run(connection, "downgrade")
        columns = await connection.run_sync(
            lambda sync: {c["name"]: c["type"] for c in sa.inspect(sync).get_columns("canvas_layouts")}
        )
        assert isinstance(columns["topology_key"], sa.String)
        assert columns["topology_key"].length == 100000
        stored = await connection.scalar(text("SELECT length(topology_key) FROM canvas_layouts"))
        assert stored == 100000
    finally:
        await transaction.rollback()
        await connection.close()
