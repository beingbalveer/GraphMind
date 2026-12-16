"""Migration round-trip coverage for the study planner and daily digest tables."""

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
    / "20261215_0012_add_study_planner_and_digest.py"
)

OWNED_TABLES = (
    "study_plans",
    "study_plan_items",
    "daily_revision_digests",
    "digest_outbox_messages",
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("study_planner_migration", MIGRATION_PATH)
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
    schema = f"study_planner_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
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
    assert migration.revision == "20261215_0012"
    assert migration.down_revision == "20261215_0011"

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(Path(__file__).parents[3] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261216_0008_bd115_annotations"]


@pytest.mark.asyncio
async def test_fresh_migration_is_complete_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")

        assert set(OWNED_TABLES) <= await _table_names(connection)

        constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE conrelid IN "
                    "(SELECT oid FROM pg_class WHERE relname = ANY(ARRAY["
                    "'study_plans','study_plan_items','daily_revision_digests','digest_outbox_messages']))"
                )
            )
        }
        assert {
            "fk_study_plans_workspace",
            "fk_study_plans_user",
            "fk_study_plan_items_plan",
            "fk_daily_revision_digests_workspace",
            "fk_daily_revision_digests_user",
            "uq_daily_digest_user_workspace_date",
            "fk_digest_outbox_digest",
            "fk_digest_outbox_workspace",
            "fk_digest_outbox_user",
            "uq_digest_outbox_digest",
            "ck_study_plan_available_minutes",
            "ck_study_plan_item_minutes",
        } <= constraints

        indexes = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = current_schema() AND tablename = ANY(ARRAY["
                    "'study_plans','study_plan_items','daily_revision_digests','digest_outbox_messages'])"
                )
            )
        }
        assert {
            "idx_study_plans_owner_workspace_created",
            "idx_study_plan_items_plan_position",
            "idx_daily_digest_owner_workspace_date",
            "idx_digest_outbox_owner_status",
        } <= indexes

        await connection.execute(text("INSERT INTO users (id) VALUES ('usr-1')"))
        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws-1')"))
        await connection.execute(
            text(
                "INSERT INTO study_plans "
                "(id, workspace_id, user_id, available_minutes, total_minutes, completed, "
                "created_at, updated_at) VALUES "
                "('plan-1','ws-1','usr-1',30,30,false,NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO study_plan_items "
                "(id, plan_id, position, kind, title, reason, minutes, target_kind, "
                "target_ref, completed, created_at, updated_at) VALUES "
                "('item-1','plan-1',0,'review','Review','Due',5,'concept','{}',false,NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO daily_revision_digests "
                "(id, workspace_id, user_id, digest_date, payload, daily_minutes, "
                "created_at, updated_at) VALUES "
                "('digest-1','ws-1','usr-1','2026-12-15','{}',34,NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO digest_outbox_messages "
                "(id, digest_id, workspace_id, user_id, template_name, subject, payload, "
                "status, created_at) VALUES "
                "('outbox-1','digest-1','ws-1','usr-1','daily_revision_digest_v1',"
                "'Digest','{}','queued',NOW())"
            )
        )
        counts = {
            table: (await connection.execute(text(f'SELECT count(*) FROM "{table}"'))).scalar_one()
            for table in OWNED_TABLES
        }
        assert counts == {table: 1 for table in OWNED_TABLES}

        await _run(connection, direction="downgrade")
        remaining = await _table_names(connection)
        assert not (set(OWNED_TABLES) & remaining)
    finally:
        await transaction.rollback()
        await connection.close()
