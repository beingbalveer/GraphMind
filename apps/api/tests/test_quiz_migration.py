"""Migration round-trip coverage for the quiz_sessions table (BD-108)."""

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
    Path(__file__).parents[1] / "alembic" / "versions" / "20261216_0004_bd108_quiz.py"
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("quiz_migration", MIGRATION_PATH)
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
    schema = f"quiz_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE nodes (id varchar(64) PRIMARY KEY)"))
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


async def test_quiz_migration_is_linear_after_previous_head() -> None:
    migration = _migration()
    assert migration.revision == "20261216_0004_bd108_quiz"
    assert migration.down_revision == "20261215_0020_onboarding"


@pytest.mark.asyncio
async def test_quiz_migration_is_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")

        assert "quiz_sessions" in await _table_names(connection)
        columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() AND table_name = 'quiz_sessions'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "node_id",
            "concept",
            "status",
            "total_questions",
            "correct_count",
            "score",
            "questions",
            "results",
            "created_at",
            "updated_at",
            "completed_at",
        } <= columns
        indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = 'quiz_sessions'"
                )
            )
        }
        assert {
            "idx_quiz_sessions_workspace_created",
            "idx_quiz_sessions_node",
        } <= indexes

        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws-1')"))
        await connection.execute(text("INSERT INTO nodes (id) VALUES ('node-1')"))
        await connection.execute(
            text(
                "INSERT INTO quiz_sessions "
                "(id, workspace_id, node_id, concept, status, total_questions, correct_count, "
                "score, questions, results) VALUES "
                "('quiz-1', 'ws-1', 'node-1', 'Topic', 'in_progress', 0, 0, 0, '[]'::json, '[]'::json)"
            )
        )
        row = (
            await connection.execute(
                text("SELECT id, status FROM quiz_sessions WHERE id = 'quiz-1'")
            )
        ).one()
        assert tuple(row) == ("quiz-1", "in_progress")

        await _run(connection, direction="downgrade")
        await _run(connection, direction="downgrade")
        assert "quiz_sessions" not in await _table_names(connection)
    finally:
        await transaction.rollback()
        await connection.close()
