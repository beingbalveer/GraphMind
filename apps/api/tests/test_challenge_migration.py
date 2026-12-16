"""Migration round-trip coverage for code challenges and submissions."""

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
    / "20261215_0011_add_code_challenges.py"
)

OWNED_TABLES = ("code_challenges", "challenge_submissions")


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("code_challenge_migration", MIGRATION_PATH)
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
    schema = f"code_challenge_migration_{uuid.uuid4().hex}"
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


def test_migration_links_to_the_linear_head() -> None:
    migration = _migration()
    assert migration.revision == "20261215_0011"
    assert migration.down_revision == "20261215_0010"

    config = Config(str(Path(__file__).parents[3] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert heads == ["20261216_0008_bd115_annotations"]


@pytest.mark.asyncio
async def test_fresh_migration_is_complete_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")  # Idempotent on an existing schema.

        assert set(OWNED_TABLES) <= await _table_names(connection)

        constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'code_challenges'::regclass"
                )
            )
        }
        assert {"uq_code_challenges_node", "fk_code_challenges_workspace"} <= constraints
        assert {"fk_code_challenges_node", "fk_code_challenges_source_node"} <= constraints

        submission_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'challenge_submissions'::regclass"
                )
            )
        }
        assert "fk_challenge_submissions_challenge" in submission_constraints

        indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = 'code_challenges'"
                )
            )
        }
        assert "idx_code_challenges_workspace_created" in indexes
        assert "idx_code_challenges_source_node" in indexes
        submission_indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() "
                    "AND tablename = 'challenge_submissions'"
                )
            )
        }
        assert "idx_challenge_submissions_challenge_created" in submission_indexes

        # Foreign keys cascade so deleting a challenge node cleans up challenge data.
        delete_rules = {
            row[0]: row[1]
            for row in await connection.execute(
                text(
                    "SELECT conname, confdeltype FROM pg_constraint "
                    "WHERE conrelid = 'challenge_submissions'::regclass "
                    "AND contype = 'f'"
                )
            )
        }
        assert delete_rules["fk_challenge_submissions_challenge"] in ("c", b"c")

        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws_1')"))
        await connection.execute(text("INSERT INTO nodes (id) VALUES ('node_source')"))
        await connection.execute(text("INSERT INTO nodes (id) VALUES ('node_challenge')"))
        await connection.execute(
            text(
                "INSERT INTO code_challenges "
                "(id, workspace_id, node_id, source_node_id, problem_statement, "
                "starter_code, language, created_at, updated_at) "
                "VALUES ('chal_1', 'ws_1', 'node_challenge', 'node_source', 'Solve it', '', "
                "'python', NOW(), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO challenge_submissions "
                "(id, challenge_id, code, review_status, created_at, updated_at) "
                "VALUES ('sub_1', 'chal_1', 'print(1)', 'unavailable', NOW(), NOW())"
            )
        )
        await connection.execute(text("DELETE FROM nodes WHERE id = 'node_source'"))
        remaining_challenges = (
            await connection.execute(text("SELECT COUNT(*) FROM code_challenges"))
        ).scalar_one()
        remaining_submissions = (
            await connection.execute(text("SELECT COUNT(*) FROM challenge_submissions"))
        ).scalar_one()
        assert remaining_challenges == 0
        assert remaining_submissions == 0

        # Deleting the challenge node also cascades through challenge and submission rows.
        await connection.execute(text("INSERT INTO nodes (id) VALUES ('node_source')"))
        await connection.execute(
            text(
                "INSERT INTO code_challenges "
                "(id, workspace_id, node_id, source_node_id, problem_statement, "
                "starter_code, language, created_at, updated_at) "
                "VALUES ('chal_2', 'ws_1', 'node_challenge', 'node_source', 'Solve it', '', "
                "'python', NOW(), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO challenge_submissions "
                "(id, challenge_id, code, review_status, created_at, updated_at) "
                "VALUES ('sub_2', 'chal_2', 'print(2)', 'unavailable', NOW(), NOW())"
            )
        )
        await connection.execute(text("DELETE FROM nodes WHERE id = 'node_challenge'"))
        submissions_after = (
            await connection.execute(text("SELECT COUNT(*) FROM challenge_submissions"))
        ).scalar_one()
        assert submissions_after == 0

        await _run(connection, direction="downgrade")
        assert not (set(OWNED_TABLES) & await _table_names(connection))

        await _run(connection, direction="upgrade")
        assert set(OWNED_TABLES) <= await _table_names(connection)
    finally:
        await transaction.rollback()
        await connection.close()
