"""Migration integrity checks for the additive teach-back tables."""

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
    / "20261215_0010_add_teach_back_sessions.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("teach_back_migration", MIGRATION_PATH)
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
    schema = f"teach_back_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE nodes (id varchar(64) PRIMARY KEY)"))
    return connection, transaction


def test_alembic_has_single_linear_head() -> None:
    config_path = Path(__file__).parents[1] / "alembic.ini"
    config = Config(str(config_path))
    config.set_main_option(
        "script_location", str(Path(__file__).parents[1] / "alembic")
    )
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert heads == ["20261216_0008_bd115_annotations"]
    revision = script.get_revision("20261215_0010")
    assert revision is not None
    assert revision.down_revision == "20261016_0009"
    head_revision = script.get_revision("20261215_0011")
    assert head_revision is not None
    assert head_revision.down_revision == "20261215_0010"
    self_assessment = script.get_revision("20261215_0018")
    assert self_assessment is not None
    assert self_assessment.down_revision == "20261215_0017"
    collaboration = script.get_revision("20261215_0021")
    assert collaboration is not None
    assert collaboration.down_revision == "20261216_0006_bd126_rbac"


@pytest.mark.asyncio
async def test_teach_back_migration_is_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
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
        assert {"teach_back_sessions", "teach_back_evaluations"} <= tables

        session_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'teach_back_sessions'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "node_id",
            "owner_id",
            "status",
            "completed_at",
            "completed_by_evaluation_id",
            "created_at",
            "updated_at",
        } <= session_columns

        evaluation_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'teach_back_evaluations'"
                )
            )
        }
        assert {
            "id",
            "session_id",
            "revision",
            "explanation",
            "evaluation",
            "adequate",
            "provider",
            "model",
            "created_at",
        } <= evaluation_columns

        constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT constraint_name FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert "fk_teach_back_sessions_completed_by_evaluation" in constraints
        assert "uq_teach_back_evaluations_session_revision" in constraints
        assert "ck_teach_back_sessions_status" in constraints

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
        assert "teach_back_sessions" not in remaining
        assert "teach_back_evaluations" not in remaining
    finally:
        await transaction.rollback()
        await connection.close()
