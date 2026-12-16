"""Migration integrity checks for the additive debate + weekly report tables."""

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
    / "20261215_0019_bd123_debate_weekly_report.py"
)
REVISION_ID = "20261215_0019_bd123"


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("debate_weekly_migration", MIGRATION_PATH)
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
    schema = f"bd123_debate_weekly_migration_{uuid.uuid4().hex}"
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
    assert len(REVISION_ID) <= 32  # matches alembic_version.version_num VARCHAR(32)
    revision = script.get_revision(REVISION_ID)
    assert revision is not None
    assert revision.down_revision == "20261215_0018"
    chain = list(script.iterate_revisions(REVISION_ID, "base"))
    assert len(chain) == 19
    assert chain[-1].revision == "20260911_0001"
    assert all(
        len([child for child in script.get_revision(rev.revision).nextrev]) <= 1
        for rev in chain
    )


@pytest.mark.asyncio
async def test_debate_weekly_report_migration_is_idempotent_and_reversible() -> None:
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
        assert {
            "debate_sessions",
            "debate_turns",
            "weekly_knowledge_reports",
            "weekly_knowledge_report_items",
        } <= tables

        session_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'debate_sessions'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "node_id",
            "topic",
            "status",
            "learner_side",
            "viewpoints",
            "opening_prompt",
            "summary",
            "created_at",
            "updated_at",
            "closed_at",
        } <= session_columns

        turn_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'debate_turns'"
                )
            )
        }
        assert {
            "id",
            "session_id",
            "turn_index",
            "speaker",
            "content",
            "created_at",
        } <= turn_columns

        report_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'weekly_knowledge_reports'"
                )
            )
        }
        assert {
            "id",
            "workspace_id",
            "week_start",
            "generated_at",
            "dismissed_at",
            "insight",
        } <= report_columns

        item_columns = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'weekly_knowledge_report_items'"
                )
            )
        }
        assert {
            "id",
            "report_id",
            "item_type",
            "position",
            "status",
            "payload",
            "rationale",
            "acted_at",
            "action_result",
            "created_at",
        } <= item_columns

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
            "ck_debate_sessions_status",
            "ck_debate_sessions_learner_side",
            "ck_debate_turns_speaker",
            "uq_debate_turns_session_turn_index",
            "uq_weekly_knowledge_reports_workspace_week",
            "ck_weekly_report_items_type",
            "ck_weekly_report_items_status",
            "uq_weekly_report_items_report_position",
        } <= constraints

        fk_delete_rules = {
            (row[0], row[1], row[2], row[3], row[4]): row[5]
            for row in await connection.execute(
                text(
                    "SELECT tc.table_name, kcu.column_name, ccu.table_name, "
                    "ccu.column_name, tc.constraint_name, rc.delete_rule "
                    "FROM information_schema.table_constraints tc "
                    "JOIN information_schema.key_column_usage kcu "
                    "  ON tc.constraint_name = kcu.constraint_name "
                    "  AND tc.table_schema = kcu.table_schema "
                    "JOIN information_schema.constraint_column_usage ccu "
                    "  ON ccu.constraint_name = tc.constraint_name "
                    "  AND ccu.table_schema = tc.table_schema "
                    "JOIN information_schema.referential_constraints rc "
                    "  ON rc.constraint_name = tc.constraint_name "
                    "  AND rc.constraint_schema = tc.table_schema "
                    "WHERE tc.table_schema = current_schema() "
                    "AND tc.constraint_type = 'FOREIGN KEY'"
                )
            )
        }
        assert ("debate_sessions", "workspace_id", "workspaces", "id") in {
            key[:4] for key in fk_delete_rules
        }
        assert any(
            key[0] == "debate_sessions"
            and key[1] == "node_id"
            and rule == "SET NULL"
            for key, rule in fk_delete_rules.items()
        )
        assert any(
            key[0] == "debate_turns"
            and key[1] == "session_id"
            and rule == "CASCADE"
            for key, rule in fk_delete_rules.items()
        )
        assert any(
            key[0] == "weekly_knowledge_report_items"
            and key[1] == "report_id"
            and rule == "CASCADE"
            for key, rule in fk_delete_rules.items()
        )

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
        assert "debate_sessions" not in remaining
        assert "debate_turns" not in remaining
        assert "weekly_knowledge_reports" not in remaining
        assert "weekly_knowledge_report_items" not in remaining
    finally:
        await transaction.rollback()
        await connection.close()
