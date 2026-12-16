"""Round-trip coverage for the additive FSRS review schedule migration."""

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
    / "20261216_0009_bd107_reviews.py"
)

OWNED_TABLES = ("flashcard_review_states", "flashcard_reviews")


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("review_schedule_migration", MIGRATION_PATH)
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
    schema = f"review_schedule_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    await connection.execute(
        text(
            "CREATE TABLE flashcards ("
            "id varchar(64) PRIMARY KEY, "
            "workspace_id varchar(64) NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE)"
        )
    )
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
    assert migration.revision == "20261216_0009_bd107_reviews"
    assert migration.down_revision == "20261216_0008_bd115_annotations"


def test_alembic_script_has_a_single_linear_head() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parents[3]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "apps" / "api" / "alembic"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261216_0009_bd107_reviews"]
    assert len(script.get_heads()) == 1


@pytest.mark.asyncio
async def test_fresh_migration_is_idempotent_cascading_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")

        assert set(OWNED_TABLES) <= await _table_names(connection)

        state_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'flashcard_review_states'"
                )
            )
        }
        assert {"flashcard_id", "workspace_id", "difficulty", "stability", "due_at"} <= (
            state_columns
        )
        indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() "
                    "AND tablename IN ('flashcard_review_states', 'flashcard_reviews')"
                )
            )
        }
        assert {
            "idx_flashcard_review_states_workspace_due",
            "idx_flashcard_reviews_workspace_reviewed",
            "idx_flashcard_reviews_card_reviewed",
        } <= indexes

        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws-1')"))
        await connection.execute(
            text("INSERT INTO flashcards (id, workspace_id) VALUES ('card-1', 'ws-1')")
        )
        await connection.execute(
            text(
                "INSERT INTO flashcard_review_states "
                "(flashcard_id, workspace_id, difficulty, stability, due_at, last_review_at) "
                "VALUES ('card-1', 'ws-1', 5.0, 3.0, NOW(), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO flashcard_reviews "
                "(id, workspace_id, flashcard_id, rating, reviewed_at, "
                "difficulty_after, stability_after, next_due_at) "
                "VALUES ('rev-1', 'ws-1', 'card-1', 3, NOW(), 5.0, 3.0, NOW())"
            )
        )
        counts = {
            table: (
                await connection.execute(text(f'SELECT count(*) FROM "{table}"'))
            ).scalar_one()
            for table in OWNED_TABLES
        }
        assert counts == {table: 1 for table in OWNED_TABLES}

        # Deleting the flashcard cascades both new tables.
        await connection.execute(text("DELETE FROM flashcards WHERE id = 'card-1'"))
        counts_after = {
            table: (
                await connection.execute(text(f'SELECT count(*) FROM "{table}"'))
            ).scalar_one()
            for table in OWNED_TABLES
        }
        assert counts_after == {table: 0 for table in OWNED_TABLES}

        await _run(connection, direction="downgrade")
        remaining = await _table_names(connection)
        assert not (set(OWNED_TABLES) & remaining)
    finally:
        await transaction.rollback()
        await connection.close()
