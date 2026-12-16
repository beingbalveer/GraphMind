import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from database import get_engine, get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardModel
from models.learning_stats import FlashcardReviewState, LearningStreak, StreakFreeze
from models.user import User, WorkspaceMember
from models.workspace import ConceptModel, NodeModel, Workspace
from schemas.learning_stats import (
    FlashcardReviewCreate,
    LearningActivityCreate,
    StreakFreezeCreate,
)
from services.learning_stats_service import (
    LearningStatsConflictError,
    LearningStatsService,
    LearningStatsValidationError,
)
from sqlalchemy import select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection

MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "20261215_0017_add_learning_stats.py"
)
OWNED_TABLES = (
    "learning_stats_activity_events",
    "learning_stats_flashcard_states",
    "learning_stats_streaks",
    "learning_stats_streak_freezes",
)


def unique_email(prefix: str = "stats") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _make_user_and_workspace(
    session: Any, prefix: str = "stats"
) -> tuple[User, Workspace]:
    user = User(
        email=unique_email(prefix),
        hashed_password="x",
        full_name="Stats Learner",
        provider="local",
        token_version=1,
        is_active=True,
    )
    session.add(user)
    await session.flush()
    workspace = Workspace(name=f"Stats {prefix}", owner_id=user.id)
    session.add(workspace)
    await session.flush()
    return user, workspace


async def _make_node(
    session: Any,
    workspace_id: str,
    *,
    role: str = "assistant",
    created_at: datetime | None = None,
    content: str = "Node content",
) -> NodeModel:
    node = NodeModel(
        workspace_id=workspace_id,
        role=role,
        content=content,
        metadata_payload={},
    )
    if created_at is not None:
        node.created_at = created_at
    session.add(node)
    await session.flush()
    return node


async def _make_flashcard(
    session: Any,
    workspace_id: str,
    source_node_id: str,
    *,
    created_at: datetime | None = None,
    question: str = "Question?",
) -> FlashcardModel:
    card = FlashcardModel(
        workspace_id=workspace_id,
        source_node_id=source_node_id,
        question=question,
        answer="Answer",
        position=0,
    )
    if created_at is not None:
        card.created_at = created_at
    session.add(card)
    await session.flush()
    return card


@pytest.mark.asyncio
async def test_learning_stats_dashboard_and_idempotent_activity_flow() -> None:
    clock = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": unique_email("dash_owner"), "password": "Password123456!"},
        )
        ws_resp = await client.post(
            "/api/v1/workspaces", json={"name": "Learning Stats Flow"}
        )
        assert ws_resp.status_code == 201
        ws_id = ws_resp.json()["id"]

        assistant_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={"role": "assistant", "content": "Transformers use attention."},
        )
        assert assistant_resp.status_code == 201
        assistant_id = assistant_resp.json()["id"]

        user_node_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={"role": "user", "content": "How does attention work?"},
        )
        assert user_node_resp.status_code == 201
        user_node_id = user_node_resp.json()["id"]

        session_factory = get_session_factory()
        async with session_factory() as session:
            assistant_node = (
                await session.execute(select(NodeModel).where(NodeModel.id == assistant_id))
            ).scalar_one()
            assistant_node.created_at = clock - timedelta(days=1)
            user_node = (
                await session.execute(select(NodeModel).where(NodeModel.id == user_node_id))
            ).scalar_one()
            user_node.created_at = clock - timedelta(hours=1)
            card = FlashcardModel(
                workspace_id=ws_id,
                source_node_id=assistant_id,
                question="What does attention weigh?",
                answer="Token relevance.",
                position=0,
                created_at=clock - timedelta(hours=2),
                updated_at=clock - timedelta(hours=2),
            )
            session.add(card)
            await session.commit()
            card_id = card.id

        with patch("services.learning_stats_service.utc_now", return_value=clock):
            initial = await client.get(
                f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard"
            )
            assert initial.status_code == 200
            initial_data = initial.json()
            assert initial_data["today"]["date"] == "2026-12-15"
            assert initial_data["today"]["topicsCovered"] == 0
            assert initial_data["today"]["questionsAsked"] == 1
            assert initial_data["today"]["flashcardsReviewed"] == 0
            assert initial_data["today"]["quizzesCompleted"] == 0
            assert initial_data["today"]["totalActions"] == 0
            assert initial_data["today"]["isActive"] is False
            assert initial_data["streak"]["state"] == "broken"
            assert initial_data["streak"]["current"] == 0
            assert initial_data["dueReviews"] == {"due": 1, "overdue": 0}
            assert len(initial_data["consistency"]["weeks"]) == 12
            assert initial_data["consistency"]["totalActiveDays"] == 0

            direct_review = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json={"eventType": "flashcard_reviewed", "subjectId": card_id},
            )
            assert direct_review.status_code == 422

            explore_payload = {
                "eventType": "node_explored",
                "subjectId": assistant_id,
            }
            first_explore = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json=explore_payload,
            )
            assert first_explore.status_code == 201
            second_explore = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json=explore_payload,
            )
            assert second_explore.status_code == 201
            assert second_explore.json()["id"] == first_explore.json()["id"]

            quiz = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json={
                    "eventType": "quiz_completed",
                    "subjectId": "Vector Embeddings",
                    "metadata": {"correct": True},
                },
            )
            assert quiz.status_code == 201

            review = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "got_it"},
            )
            assert review.status_code == 201
            review_data = review.json()
            assert review_data["flashcardId"] == card_id
            assert review_data["intervalDays"] == 3
            assert review_data["reviewCount"] == 1
            assert review_data["lastRating"] == "got_it"
            assert review_data["dueAt"].replace("Z", "+00:00") == (
                clock + timedelta(days=3)
            ).isoformat()

            # A second same-day review updates the schedule without double-counting the day.
            again_review = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "almost"},
            )
            assert again_review.status_code == 201
            assert again_review.json()["reviewCount"] == 2
            assert again_review.json()["intervalDays"] == 4

            dashboard = await client.get(
                f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard"
            )
            assert dashboard.status_code == 200
            data = dashboard.json()
            assert data["today"]["topicsCovered"] == 2
            assert data["today"]["questionsAsked"] == 1
            assert data["today"]["flashcardsReviewed"] == 1
            assert data["today"]["quizzesCompleted"] == 1
            assert data["today"]["totalActions"] == 3
            assert data["today"]["isActive"] is True
            assert data["streak"]["state"] == "active"
            assert data["streak"]["current"] == 1
            assert data["streak"]["longest"] == 1
            assert data["dueReviews"] == {"due": 0, "overdue": 0}
            today_cells = [
                day
                for week in data["consistency"]["weeks"]
                for day in week["days"]
                if day["date"] == "2026-12-15"
            ]
            assert len(today_cells) == 1
            assert today_cells[0]["count"] == 3
            assert today_cells[0]["level"] == 3
            assert today_cells[0]["isToday"] is True
            assert data["consistency"]["totalActiveDays"] == 1

        async with session_factory() as session:
            streak_row = (
                await session.execute(
                    select(LearningStreak).where(LearningStreak.workspace_id == ws_id)
                )
            ).scalar_one()
            assert streak_row.current_streak == 1
            assert streak_row.longest_streak == 1
            assert streak_row.last_qualifying_date.isoformat() == "2026-12-15"


@pytest.mark.asyncio
async def test_streak_states_and_weekly_freeze() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        user, workspace = await _make_user_and_workspace(session, "streak")
        node = await _make_node(session, workspace.id, role="assistant")
        await session.commit()

        dec12 = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
        dec13 = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
        dec14 = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        dec15 = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
        payload = LearningActivityCreate(event_type="node_explored", subject_id=node.id)

        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec12
        )
        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec13
        )
        await session.commit()

        at_risk = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec14
        )
        assert at_risk.streak.state == "at_risk"
        assert at_risk.streak.current == 2
        assert at_risk.streak.longest == 2
        assert at_risk.streak.can_use_freeze is False

        broken = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert broken.streak.state == "broken"
        assert broken.streak.current == 0
        assert broken.streak.longest == 2
        assert broken.streak.can_use_freeze is True
        assert broken.streak.freeze_target_date.isoformat() == "2026-12-14"

        with pytest.raises(LearningStatsValidationError):
            await LearningStatsService.use_streak_freeze(
                session,
                workspace.id,
                user.id,
                StreakFreezeCreate(date=dec15.date()),
                now=dec15,
            )
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session,
                workspace.id,
                user.id,
                StreakFreezeCreate(date=dec13.date()),
                now=dec15,
            )

        frozen = await LearningStatsService.use_streak_freeze(
            session, workspace.id, user.id, now=dec15
        )
        assert frozen.state == "frozen"
        assert frozen.current == 2
        assert frozen.longest == 2
        assert frozen.freeze_used_this_week is True
        assert frozen.last_freeze_date.isoformat() == "2026-12-14"
        await session.commit()

        # A second freeze in the same ISO week is rejected.
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session, workspace.id, user.id, now=dec15
            )

        after_activity = await LearningStatsService.record_activity(
            session,
            workspace.id,
            user.id,
            payload,
            now=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc),
        )
        assert after_activity.activity_date.isoformat() == "2026-12-15"
        dashboard = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert dashboard.streak.state == "active"
        assert dashboard.streak.current == 3
        assert dashboard.streak.longest == 3
        assert dashboard.streak.freeze_used_this_week is True


@pytest.mark.asyncio
async def test_streak_freeze_requires_protective_adjacent_streak() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        user, workspace = await _make_user_and_workspace(session, "freeze_guard")
        node = await _make_node(session, workspace.id, role="assistant")
        await session.commit()

        dec15 = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
        payload = LearningActivityCreate(event_type="node_explored", subject_id=node.id)

        # Fresh/empty user: there is no streak to protect, so no freeze is offered.
        fresh = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert fresh.streak.state == "broken"
        assert fresh.streak.can_use_freeze is False
        assert fresh.streak.freeze_target_date is None
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session, workspace.id, user.id, now=dec15
            )
        freeze_rows = (
            await session.execute(
                select(StreakFreeze).where(StreakFreeze.workspace_id == workspace.id)
            )
        ).scalars().all()
        assert freeze_rows == []
        after_reject = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert after_reject.streak.current == 0
        assert after_reject.streak.freeze_used_this_week is False
        assert after_reject.streak.state == "broken"

        # Long-broken streak: last activity Dec 11, so Dec 13/14 cannot be bridged.
        dec10 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        dec11 = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)
        dec14 = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec10
        )
        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec11
        )
        await session.commit()

        broken = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert broken.streak.state == "broken"
        assert broken.streak.current == 0
        assert broken.streak.longest == 2
        assert broken.streak.can_use_freeze is False
        assert broken.streak.freeze_target_date is None
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session, workspace.id, user.id, now=dec15
            )
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session,
                workspace.id,
                user.id,
                StreakFreezeCreate(date=dec14.date()),
                now=dec15,
            )
        freeze_rows = (
            await session.execute(
                select(StreakFreeze).where(StreakFreeze.workspace_id == workspace.id)
            )
        ).scalars().all()
        assert freeze_rows == []


@pytest.mark.asyncio
async def test_streak_freeze_rejects_explicit_non_adjacent_past_date() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        user, workspace = await _make_user_and_workspace(session, "freeze_date")
        node = await _make_node(session, workspace.id, role="assistant")
        await session.commit()

        dec12 = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)
        dec13 = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
        dec15 = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
        payload = LearningActivityCreate(event_type="node_explored", subject_id=node.id)
        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec12
        )
        await LearningStatsService.record_activity(
            session, workspace.id, user.id, payload, now=dec13
        )
        await session.commit()

        # Dec 11 is missed but Dec 10 is not qualifying/frozen, so it is not protective.
        with pytest.raises(LearningStatsConflictError):
            await LearningStatsService.use_streak_freeze(
                session,
                workspace.id,
                user.id,
                StreakFreezeCreate(date=datetime(2026, 12, 11, tzinfo=timezone.utc).date()),
                now=dec15,
            )
        # Dec 17 is in the future.
        with pytest.raises(LearningStatsValidationError):
            await LearningStatsService.use_streak_freeze(
                session,
                workspace.id,
                user.id,
                StreakFreezeCreate(date=datetime(2026, 12, 17, tzinfo=timezone.utc).date()),
                now=dec15,
            )
        freeze_rows = (
            await session.execute(
                select(StreakFreeze).where(StreakFreeze.workspace_id == workspace.id)
            )
        ).scalars().all()
        assert freeze_rows == []

        # Dec 14 is missed and Dec 13 qualifies, so the freeze is protective.
        dashboard = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec15
        )
        assert dashboard.streak.can_use_freeze is True
        assert dashboard.streak.freeze_target_date.isoformat() == "2026-12-14"
        frozen = await LearningStatsService.use_streak_freeze(
            session, workspace.id, user.id, now=dec15
        )
        assert frozen.state == "frozen"
        assert frozen.current == 2


@pytest.mark.asyncio
async def test_flashcard_review_only_qualifies_when_card_is_due() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        user, workspace = await _make_user_and_workspace(session, "due_review")
        node = await _make_node(session, workspace.id, role="assistant")
        dec10 = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)
        card_one = await _make_flashcard(
            session,
            workspace.id,
            node.id,
            created_at=datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc),
        )
        card_two = await _make_flashcard(
            session,
            workspace.id,
            node.id,
            created_at=datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc),
        )
        await session.commit()

        first = await LearningStatsService.record_flashcard_review(
            session,
            workspace.id,
            user.id,
            card_one.id,
            FlashcardReviewCreate(rating="got_it"),
            now=dec10,
        )
        assert first.interval_days == 3
        await session.commit()
        despite_early = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec10
        )
        assert despite_early.today.flashcards_reviewed == 1
        assert despite_early.streak.state == "active"
        assert despite_early.streak.current == 1

        # Dec 11: card_one is not due until Dec 13, so this review must not qualify.
        dec11 = datetime(2026, 12, 11, 9, 0, tzinfo=timezone.utc)
        early = await LearningStatsService.record_flashcard_review(
            session,
            workspace.id,
            user.id,
            card_one.id,
            FlashcardReviewCreate(rating="got_it"),
            now=dec11,
        )
        assert early.review_count == 2
        assert early.due_at > dec11
        await session.commit()
        dashboard_early = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec11
        )
        assert dashboard_early.today.flashcards_reviewed == 0
        assert dashboard_early.today.total_actions == 0
        assert dashboard_early.today.is_active is False
        assert dashboard_early.streak.state == "at_risk"
        assert dashboard_early.streak.current == 1
        cell_early = {
            day.date: day
            for week in dashboard_early.consistency.weeks
            for day in week.days
        }[dec11.date()]
        assert cell_early.count == 0

        # Dec 13: card_two was created Dec 12 and is unreviewed, so it is due and qualifies.
        dec13 = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
        due = await LearningStatsService.record_flashcard_review(
            session,
            workspace.id,
            user.id,
            card_two.id,
            FlashcardReviewCreate(rating="got_it"),
            now=dec13,
        )
        assert due.review_count == 1
        await session.commit()
        dashboard_due = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=dec13
        )
        assert dashboard_due.today.flashcards_reviewed == 1
        assert dashboard_due.today.total_actions == 1
        assert dashboard_due.today.is_active is True
        assert dashboard_due.streak.state == "active"
        assert dashboard_due.streak.current == 1


@pytest.mark.asyncio
async def test_dashboard_aggregates_exact_persisted_activity() -> None:
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    today = now.date()
    yesterday = today - timedelta(days=1)
    session_factory = get_session_factory()
    async with session_factory() as session:
        user, workspace = await _make_user_and_workspace(session, "aggregate")
        assistant = await _make_node(session, workspace.id, role="assistant")
        await _make_node(
            session,
            workspace.id,
            role="user",
            created_at=now - timedelta(hours=1),
            content="Question today",
        )
        await _make_node(
            session,
            workspace.id,
            role="user",
            created_at=now - timedelta(days=1),
            content="Question yesterday",
        )

        card_overdue_today = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=2)
        )
        card_due_today = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=2)
        )
        await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(hours=3)
        )
        await _make_flashcard(
            session,
            workspace.id,
            assistant.id,
            created_at=datetime(
                yesterday.year, yesterday.month, yesterday.day, 9, 0, tzinfo=timezone.utc
            ),
        )
        card_overdue_yesterday = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=3)
        )
        card_future = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=2)
        )
        card_reviewed_one = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=2)
        )
        card_reviewed_two = await _make_flashcard(
            session, workspace.id, assistant.id, created_at=now - timedelta(days=2)
        )
        session.add_all(
            [
                FlashcardReviewState(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    flashcard_id=card_overdue_today.id,
                    due_at=datetime(today.year, today.month, today.day, 8, 0, tzinfo=timezone.utc),
                    interval_days=3,
                    ease_factor=2.5,
                    review_count=1,
                    last_rating="got_it",
                    last_reviewed_at=now - timedelta(days=3),
                ),
                FlashcardReviewState(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    flashcard_id=card_due_today.id,
                    due_at=datetime(today.year, today.month, today.day, 10, 0, tzinfo=timezone.utc),
                    interval_days=3,
                    ease_factor=2.5,
                    review_count=1,
                    last_rating="got_it",
                    last_reviewed_at=now - timedelta(days=3),
                ),
                FlashcardReviewState(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    flashcard_id=card_overdue_yesterday.id,
                    due_at=datetime(
                        yesterday.year, yesterday.month, yesterday.day, 8, 0, tzinfo=timezone.utc
                    ),
                    interval_days=3,
                    ease_factor=2.5,
                    review_count=1,
                    last_rating="got_it",
                    last_reviewed_at=now - timedelta(days=4),
                ),
                FlashcardReviewState(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    flashcard_id=card_future.id,
                    due_at=now + timedelta(days=2),
                    interval_days=3,
                    ease_factor=2.5,
                    review_count=1,
                    last_rating="got_it",
                    last_reviewed_at=now,
                ),
            ]
        )
        session.add_all(
            [
                ConceptModel(
                    workspace_id=workspace.id,
                    name="Mastered Concept",
                    mastery_level="mastered",
                    confidence_score=1.0,
                    times_quizzed=2,
                    times_correct=2,
                    last_reviewed_at=now - timedelta(hours=2),
                ),
                ConceptModel(
                    workspace_id=workspace.id,
                    name="Quizzed Concept",
                    mastery_level="quizzed",
                    confidence_score=0.5,
                    times_quizzed=1,
                    times_correct=1,
                    last_reviewed_at=datetime(
                        yesterday.year, yesterday.month, yesterday.day, 9, 0, tzinfo=timezone.utc
                    ),
                ),
                ConceptModel(
                    workspace_id=workspace.id,
                    name="Old Concept",
                    mastery_level="mastered",
                    confidence_score=1.0,
                    times_quizzed=2,
                    times_correct=2,
                    last_reviewed_at=now - timedelta(days=8),
                ),
                ConceptModel(
                    workspace_id=workspace.id,
                    name="Explored Concept",
                    mastery_level="explored",
                    confidence_score=0.2,
                    times_quizzed=1,
                    times_correct=0,
                    last_reviewed_at=now - timedelta(hours=1),
                ),
                ConceptModel(
                    workspace_id=workspace.id,
                    name="Manual Concept",
                    mastery_level="mastered",
                    confidence_score=1.0,
                    times_quizzed=0,
                    times_correct=0,
                    last_reviewed_at=now - timedelta(hours=1),
                ),
            ]
        )
        await session.commit()

        await LearningStatsService.record_activity(
            session,
            workspace.id,
            user.id,
            LearningActivityCreate(event_type="node_explored", subject_id=assistant.id),
            now=now - timedelta(days=1),
        )
        await LearningStatsService.record_activity(
            session,
            workspace.id,
            user.id,
            LearningActivityCreate(event_type="node_explored", subject_id=assistant.id),
            now=now,
        )
        await LearningStatsService.record_activity(
            session,
            workspace.id,
            user.id,
            LearningActivityCreate(event_type="quiz_completed", subject_id="Attention"),
            now=now,
        )
        await LearningStatsService.record_flashcard_review(
            session,
            workspace.id,
            user.id,
            card_reviewed_one.id,
            FlashcardReviewCreate(rating="got_it"),
            now=now,
        )
        await LearningStatsService.record_flashcard_review(
            session,
            workspace.id,
            user.id,
            card_reviewed_two.id,
            FlashcardReviewCreate(rating="review_again"),
            now=now,
        )
        await session.commit()

        dashboard = await LearningStatsService.get_dashboard(
            session, workspace.id, user.id, now=now
        )
        assert dashboard.today.date == today
        assert dashboard.today.topics_covered == 2
        assert dashboard.today.questions_asked == 1
        assert dashboard.today.flashcards_reviewed == 2
        assert dashboard.today.quizzes_completed == 1
        assert dashboard.today.total_actions == 4
        assert dashboard.today.is_active is True
        assert dashboard.due_reviews.due == 5
        assert dashboard.due_reviews.overdue == 2
        assert dashboard.mastery_movement.week_start == date_from_week_monday(today)
        assert dashboard.mastery_movement.quizzed == 1
        assert dashboard.mastery_movement.mastered == 1
        assert {c.name for c in dashboard.mastery_movement.concepts} == {
            "Mastered Concept",
            "Quizzed Concept",
        }
        assert dashboard.streak.state == "active"
        assert dashboard.streak.current == 2
        assert dashboard.streak.longest == 2
        assert dashboard.consistency.total_active_days == 2
        cells = {
            day.date: day
            for week in dashboard.consistency.weeks
            for day in week.days
        }
        assert cells[today].count == 4
        assert cells[today].level == 3
        assert cells[today].is_today is True
        assert cells[yesterday].count == 1
        assert cells[yesterday].level == 1
        assert len(dashboard.consistency.weeks) == 12
        assert all(len(week.days) == 7 for week in dashboard.consistency.weeks)


def date_from_week_monday(day: Any) -> Any:
    return day - timedelta(days=day.weekday())


@pytest.mark.asyncio
async def test_learning_stats_endpoint_rbac_and_errors() -> None:
    fixed_clock = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        owner_email = unique_email("stats_owner")
        await owner.post(
            "/api/v1/auth/register",
            json={"email": owner_email, "password": "Password123456!"},
        )
        ws_resp = await owner.post(
            "/api/v1/workspaces", json={"name": "Stats RBAC Workspace"}
        )
        ws_id = ws_resp.json()["id"]
        node_resp = await owner.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={"role": "assistant", "content": "Source node"},
        )
        node_id = node_resp.json()["id"]

        async with AsyncClient(transport=transport, base_url="http://test") as viewer:
            viewer_email = unique_email("stats_viewer")
            await viewer.post(
                "/api/v1/auth/register",
                json={"email": viewer_email, "password": "Password123456!"},
            )
            session_factory = get_session_factory()
            async with session_factory() as session:
                viewer_user = (
                    await session.execute(select(User).where(User.email == viewer_email))
                ).scalar_one()
                session.add(
                    WorkspaceMember(
                        workspace_id=ws_id, user_id=viewer_user.id, role="viewer"
                    )
                )
                await session.commit()

            with patch("services.learning_stats_service.utc_now", return_value=fixed_clock):
                viewer_dashboard = await viewer.get(
                    f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard"
                )
                assert viewer_dashboard.status_code == 200

                viewer_activity = await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                    json={"eventType": "node_explored", "subjectId": node_id},
                )
                assert viewer_activity.status_code == 403

                viewer_review = await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/card_missing/reviews",
                    json={"rating": "got_it"},
                )
                assert viewer_review.status_code == 403

                viewer_freeze = await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/learning-stats/streak/freeze",
                    json={},
                )
                assert viewer_freeze.status_code == 403

        async with AsyncClient(transport=transport, base_url="http://test") as intruder:
            await intruder.post(
                "/api/v1/auth/register",
                json={"email": unique_email("stats_intruder"), "password": "Password123456!"},
            )
            with patch("services.learning_stats_service.utc_now", return_value=fixed_clock):
                assert (
                    await intruder.get(
                        f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard"
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                        json={"eventType": "node_explored", "subjectId": node_id},
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/card_missing/reviews",
                        json={"rating": "got_it"},
                    )
                ).status_code == 404
                assert (
                    await intruder.post(
                        f"/api/v1/workspaces/{ws_id}/learning-stats/streak/freeze",
                        json={},
                    )
                ).status_code == 404

        with patch("services.learning_stats_service.utc_now", return_value=fixed_clock):
            missing_node = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": "node_missing"},
            )
            assert missing_node.status_code == 404

            invalid_payload = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json={"eventType": "node_explored"},
            )
            assert invalid_payload.status_code == 422

            missing_card = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/card_missing/reviews",
                json={"rating": "got_it"},
            )
            assert missing_card.status_code == 404

            # A fresh workspace user has no streak to protect, so freezing is rejected.
            unprotected_freeze = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
            assert unprotected_freeze.status_code == 409

        with patch(
            "services.learning_stats_service.utc_now",
            return_value=datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc),
        ):
            seed_activity = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": node_id},
            )
            assert seed_activity.status_code == 201

        with patch("services.learning_stats_service.utc_now", return_value=fixed_clock):
            freeze = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
            assert freeze.status_code == 201
            second_freeze = await owner.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
            assert second_freeze.status_code == 409


def _load_migration() -> Any:
    spec = importlib.util.spec_from_file_location("learning_stats_migration", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def test_learning_stats_migration_links_to_linear_head() -> None:
    migration = _load_migration()
    assert migration.revision == "20261215_0017"
    assert migration.down_revision == "20261215_0016"


async def _run_migration(connection: AsyncConnection, direction: str) -> None:
    migration = _load_migration()

    def run(sync_connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(sync_connection)):
            if direction == "upgrade":
                migration.upgrade()
            else:
                migration.downgrade()

    await connection.run_sync(run)


@pytest.mark.asyncio
async def test_learning_stats_migration_is_idempotent_and_reversible() -> None:
    engine = get_engine()
    connection = await engine.connect()
    transaction = await connection.begin()
    schema = f"learning_stats_migration_{uuid.uuid4().hex}"
    try:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        await connection.execute(text("CREATE TABLE users (id varchar(64) PRIMARY KEY)"))
        await connection.execute(
            text("CREATE TABLE workspaces (id varchar(64) PRIMARY KEY)")
        )
        await connection.execute(text("CREATE TABLE flashcards (id varchar(64) PRIMARY KEY)"))
        await _run_migration(connection, "upgrade")
        await _run_migration(connection, "upgrade")
        tables = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert set(OWNED_TABLES) <= tables
        await _run_migration(connection, "downgrade")
        tables_after = {
            row[0]
            for row in await connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = current_schema()"
                )
            )
        }
        assert not (set(OWNED_TABLES) & tables_after)
    finally:
        await transaction.rollback()
        await connection.close()


@pytest.mark.asyncio
async def test_unreviewed_flashcard_review_endpoint_updates_due_schedule() -> None:
    clock = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": unique_email("review_owner"), "password": "Password123456!"},
        )
        ws_id = (
            await client.post("/api/v1/workspaces", json={"name": "Review Workspace"})
        ).json()["id"]
        node_id = (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "assistant", "content": "Review source"},
            )
        ).json()["id"]
        session_factory = get_session_factory()
        async with session_factory() as session:
            card = await _make_flashcard(session, ws_id, node_id, created_at=clock)
            await session.commit()
            card_id = card.id

        with patch("services.learning_stats_service.utc_now", return_value=clock):
            dash_before = (
                await client.get(f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard")
            ).json()
            assert dash_before["dueReviews"] == {"due": 1, "overdue": 0}
            resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "review_again"},
            )
            assert resp.status_code == 201
            assert resp.json()["intervalDays"] == 1
            dash_after = (
                await client.get(f"/api/v1/workspaces/{ws_id}/learning-stats/dashboard")
            ).json()
            assert dash_after["dueReviews"] == {"due": 0, "overdue": 0}
            assert dash_after["today"]["flashcardsReviewed"] == 1
