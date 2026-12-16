"""Migration round-trip coverage for social learning tables and columns."""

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
    / "20261215_0015_add_social_learning.py"
)

OWNED_TABLES = (
    "study_buddy_pairs",
    "study_buddy_notes",
    "weekly_challenges",
    "challenge_participants",
    "user_badges",
)


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("social_learning_migration", MIGRATION_PATH)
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
    schema = f"social_learning_migration_{uuid.uuid4().hex}"
    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)"))
    await connection.execute(text("CREATE TABLE public_snapshots (id varchar(64) PRIMARY KEY)"))
    await connection.execute(
        text("CREATE TABLE public_snapshot_copies (id varchar(64) PRIMARY KEY)")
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


async def _columns(connection: AsyncConnection, table: str) -> set[str]:
    return {
        row[0]
        for row in await connection.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = :table"
            ),
            {"table": table},
        )
    }


def test_migration_links_to_the_linear_head() -> None:
    migration = _migration()
    assert migration.revision == "20261215_0015"
    assert migration.down_revision == "20261215_0014"

    config = Config(str(Path(__file__).parents[3] / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261216_0008_bd115_annotations"]


@pytest.mark.asyncio
async def test_fresh_migration_is_complete_idempotent_and_reversible() -> None:
    connection, transaction = await _migration_schema()
    try:
        await _run(connection, direction="upgrade")
        await _run(connection, direction="upgrade")  # Idempotent on an existing schema.

        assert set(OWNED_TABLES) <= await _table_names(connection)
        assert "author_label" in await _columns(connection, "public_snapshots")
        assert {"source_slug", "source_title"} <= await _columns(
            connection, "public_snapshot_copies"
        )

        pair_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'study_buddy_pairs'::regclass"
                )
            )
        }
        assert {
            "uq_study_buddy_invite_hash",
            "ck_study_buddy_pair_status",
            "fk_study_buddy_pair_requester",
            "fk_study_buddy_pair_requester_workspace",
            "fk_study_buddy_pair_partner",
            "fk_study_buddy_pair_partner_workspace",
        } <= pair_constraints
        note_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'study_buddy_notes'::regclass"
                )
            )
        }
        assert {"ck_study_buddy_note_length", "fk_study_buddy_note_pair"} <= note_constraints

        participant_constraints = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'challenge_participants'::regclass"
                )
            )
        }
        assert {
            "uq_challenge_participant_user",
            "fk_challenge_participant_challenge",
            "fk_challenge_participant_user",
            "fk_challenge_participant_workspace",
        } <= participant_constraints
        badge_constraints = {
            row[0]
            for row in await connection.execute(
                text("SELECT conname FROM pg_constraint WHERE conrelid = 'user_badges'::regclass")
            )
        }
        assert {"uq_user_badge_challenge", "fk_user_badge_user", "fk_user_badge_challenge"} <= (
            badge_constraints
        )

        # Rows can be inserted against the additive columns and new tables.
        await connection.execute(text("INSERT INTO users (id) VALUES ('usr-1'), ('usr-2')"))
        await connection.execute(text("INSERT INTO workspaces (id) VALUES ('ws-1'), ('ws-2')"))
        await connection.execute(text("INSERT INTO public_snapshots (id) VALUES ('pub-1')"))
        await connection.execute(
            text(
                "UPDATE public_snapshots SET author_label = 'Safe Author' WHERE id = 'pub-1'"
            )
        )
        await connection.execute(text("INSERT INTO public_snapshot_copies (id) VALUES ('copy-1')"))
        await connection.execute(
            text(
                "UPDATE public_snapshot_copies SET source_slug = 'drawing', "
                "source_title = 'Drawing' WHERE id = 'copy-1'"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO study_buddy_pairs "
                "(id, invite_code_hash, status, requester_user_id, requester_workspace_id, "
                "partner_user_id, partner_workspace_id, expires_at, created_at, updated_at) "
                "VALUES ('pair-1','hash-1','active','usr-1','ws-1','usr-2','ws-2',NOW(),NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO study_buddy_notes "
                "(id, pair_id, author_user_id, body, created_at, updated_at) "
                "VALUES ('note-1','pair-1','usr-1','Keep going',NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO weekly_challenges "
                "(id, week_key, title, summary, starter_template_id, starter_snapshot_version, "
                "target_completions, starts_at, ends_at, created_at, updated_at) "
                "VALUES ('challenge-1','2026-W51','Sprint','Summary','drawing','v1',3,"
                "NOW(), NOW() + INTERVAL '7 days', NOW(), NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO challenge_participants "
                "(id, challenge_id, user_id, workspace_id, completed_count, created_at, updated_at) "
                "VALUES ('participant-1','challenge-1','usr-1','ws-1',1,NOW(),NOW())"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO user_badges "
                "(id, user_id, challenge_id, badge_key, label, earned_at, created_at, updated_at) "
                "VALUES ('badge-1','usr-1','challenge-1','weekly-challenge:2026-W51','Sprint badge',"
                "NOW(),NOW(),NOW())"
            )
        )
        for table in OWNED_TABLES:
            count = (
                await connection.execute(text(f'SELECT count(*) FROM "{table}"'))
            ).scalar_one()
            assert count == 1

        await _run(connection, direction="downgrade")
        remaining = await _table_names(connection)
        assert not (set(OWNED_TABLES) & remaining)
        assert "author_label" not in await _columns(connection, "public_snapshots")
        assert not (
            {"source_slug", "source_title"}
            & await _columns(connection, "public_snapshot_copies")
        )
    finally:
        await transaction.rollback()
        await connection.close()
