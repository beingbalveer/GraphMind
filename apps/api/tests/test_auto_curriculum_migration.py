"""Migration integrity checks for the additive auto-curriculum plan table."""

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
    / "20261216_0005_bd122_curriculum.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("auto_curriculum_migration", MIGRATION_PATH)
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
    schema = f"auto_curriculum_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE roadmaps (id varchar(64) PRIMARY KEY)"))
    return connection, transaction


def test_alembic_has_single_linear_head() -> None:
    config_path = Path(__file__).parents[1] / "alembic.ini"
    config = Config(str(config_path))
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261216_0008_bd115_annotations"]
    revision = script.get_revision("20261216_0005_bd122_curriculum")
    assert revision is not None
    assert revision.down_revision == "20261216_0004_bd108_quiz"


@pytest.mark.asyncio
async def test_auto_curriculum_migration_is_idempotent_and_reversible() -> None:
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
        assert "auto_curriculum_plans" in tables
        columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'auto_curriculum_plans'"
                )
            )
        }
        assert {
            "roadmap_id",
            "revision_id",
            "start_date",
            "target_date",
            "daily_minutes",
            "catch_up_through_day",
            "schedule",
            "created_at",
            "updated_at",
        } <= columns
        constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT constraint_name FROM information_schema.table_constraints "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'auto_curriculum_plans'"
                )
            )
        }
        assert {
            "ck_auto_curriculum_plan_daily_minutes",
            "ck_auto_curriculum_plan_catch_up",
            "ck_auto_curriculum_plan_dates",
            "fk_auto_curriculum_plans_roadmap",
        } <= constraints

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
        assert "auto_curriculum_plans" not in remaining
    finally:
        await transaction.rollback()
        await connection.close()


@pytest.mark.asyncio
async def test_auto_curriculum_migration_is_defensive_for_existing_table() -> None:
    connection, transaction = await _migration_schema()
    try:
        await connection.execute(
            text(
                "CREATE TABLE auto_curriculum_plans (roadmap_id varchar(64) PRIMARY KEY)"
            )
        )
        await _run_upgrade(connection)
        columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'auto_curriculum_plans'"
                )
            )
        }
        assert columns == {"roadmap_id"}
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
        assert "auto_curriculum_plans" not in remaining
    finally:
        await transaction.rollback()
        await connection.close()
