import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult
from database import get_session_factory
from models.flashcard import (
    FlashcardModel,
    FlashcardReviewModel,
    FlashcardReviewStateModel,
)
from models.workspace import NodeModel, Workspace
from pydantic import ValidationError
from schemas.flashcard import FlashcardGenerateRequest
from schemas.review import (
    DecayAlertsResponse,
    ReviewGradeRequest,
    ReviewSummaryResponse,
)
from services.flashcard_service import FlashcardService
from services.review_service import ReviewService
from services.workspace_service import WorkspaceService
from sqlalchemy import func, select

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


def test_review_tables_contract_and_cascade_foreign_keys() -> None:
    state_table = FlashcardReviewStateModel.__table__
    assert state_table.name == "flashcard_review_states"
    assert {column.name for column in state_table.columns} == {
        "flashcard_id",
        "workspace_id",
        "difficulty",
        "stability",
        "retrievability",
        "due_at",
        "last_review_at",
        "reps",
        "lapses",
        "state",
        "elapsed_days",
        "scheduled_days",
        "created_at",
        "updated_at",
    }
    state_fks = {fk.parent.name: fk for fk in state_table.foreign_keys}
    assert state_fks["flashcard_id"].ondelete == "CASCADE"
    assert state_fks["workspace_id"].ondelete == "CASCADE"
    assert {index.name for index in state_table.indexes} == {
        "idx_flashcard_review_states_workspace_due"
    }

    review_table = FlashcardReviewModel.__table__
    assert review_table.name == "flashcard_reviews"
    assert {column.name for column in review_table.columns} == {
        "id",
        "workspace_id",
        "flashcard_id",
        "rating",
        "reviewed_at",
        "elapsed_days",
        "scheduled_days",
        "retrievability_at_review",
        "difficulty_before",
        "stability_before",
        "difficulty_after",
        "stability_after",
        "next_due_at",
        "created_at",
    }
    review_fks = {fk.parent.name: fk for fk in review_table.foreign_keys}
    assert review_fks["flashcard_id"].ondelete == "CASCADE"
    assert review_fks["workspace_id"].ondelete == "CASCADE"
    assert "ck_flashcard_reviews_rating" in {
        constraint.name for constraint in review_table.constraints if constraint.name
    }
    assert {index.name for index in review_table.indexes} == {
        "idx_flashcard_reviews_workspace_reviewed",
        "idx_flashcard_reviews_card_reviewed",
    }

    # The existing flashcards table contract stays untouched.
    assert {column.name for column in FlashcardModel.__table__.columns} == {
        "id",
        "workspace_id",
        "source_node_id",
        "question",
        "answer",
        "position",
        "created_at",
        "updated_at",
    }
    assert "review_state" in FlashcardModel.__mapper__.relationships
    assert "reviews" in FlashcardModel.__mapper__.relationships


def test_review_schemas_use_camel_case_and_strict_rating_values() -> None:
    request = ReviewGradeRequest.model_validate({"rating": "GOOD"})
    assert request.rating == "good"
    with pytest.raises(ValidationError):
        ReviewGradeRequest.model_validate({"rating": "perfect"})

    summary = ReviewSummaryResponse(
        workspace_id="ws_1",
        due_today=3,
        overdue=1,
        total_cards=5,
        reviewed_today=2,
        total_reviews=7,
        at_risk=1,
        next_due_at=NOW,
        as_of=NOW,
    )
    payload = summary.model_dump(by_alias=True)
    assert payload["workspaceId"] == "ws_1"
    assert payload["dueToday"] == 3
    assert payload["reviewedToday"] == 2
    assert payload["atRisk"] == 1
    assert payload["nextDueAt"] == NOW

    alerts = DecayAlertsResponse(
        workspace_id="ws_1", threshold=0.7, stale_days=14, as_of=NOW, alerts=[]
    ).model_dump(by_alias=True)
    assert alerts["staleDays"] == 14
    assert alerts["threshold"] == 0.7


async def _seed_card(session, label: str):
    workspace = Workspace(name=f"review-{label}-{uuid.uuid4().hex[:6]}", owner_id="usr_default_admin")
    session.add(workspace)
    await session.flush()
    root = NodeModel(
        workspace_id=workspace.id,
        role="user",
        content="What is a closure?",
    )
    session.add(root)
    await session.flush()
    node = NodeModel(
        workspace_id=workspace.id,
        parent_id=root.id,
        role="assistant",
        content="A closure captures variables from its lexical environment.",
    )
    session.add(node)
    await session.flush()
    card = FlashcardModel(
        workspace_id=workspace.id,
        source_node_id=node.id,
        question="What does a closure capture?",
        answer="Variables from its lexical environment.",
        position=0,
    )
    session.add(card)
    await session.flush()
    return workspace, root, node, card


async def _count_rows(session, model) -> int:
    return int((await session.execute(select(func.count()).select_from(model))).scalar_one())


@pytest.mark.asyncio
async def test_review_rows_cascade_with_card_and_workspace_deletion() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        workspace, _root, _node, card = await _seed_card(session, "card-cascade")
        await ReviewService.grade_card(session, workspace.id, card.id, "good", NOW)
        await session.commit()
        card_id = card.id
        workspace_id = workspace.id

    async with session_factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewStateModel)
                .where(FlashcardReviewStateModel.flashcard_id == card_id)
            )
            == 1
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewModel)
                .where(FlashcardReviewModel.flashcard_id == card_id)
            )
            == 1
        )
        card = await session.get(FlashcardModel, card_id)
        assert card is not None
        await session.delete(card)
        await session.commit()

    async with session_factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewStateModel)
                .where(FlashcardReviewStateModel.workspace_id == workspace_id)
            )
            == 0
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewModel)
                .where(FlashcardReviewModel.workspace_id == workspace_id)
            )
            == 0
        )

    async with session_factory() as session:
        workspace, _root, _node, card = await _seed_card(session, "ws-cascade")
        await ReviewService.grade_card(session, workspace.id, card.id, "easy", NOW)
        await session.commit()
        workspace_id = workspace.id

    async with session_factory() as session:
        assert await WorkspaceService.delete_workspace(session, workspace_id) is True
        await session.commit()

    async with session_factory() as session:
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewStateModel)
                .where(FlashcardReviewStateModel.workspace_id == workspace_id)
            )
            == 0
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewModel)
                .where(FlashcardReviewModel.workspace_id == workspace_id)
            )
            == 0
        )


@pytest.mark.asyncio
async def test_replacing_flashcards_clears_previous_review_state() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        workspace, _root, node, card = await _seed_card(session, "replace")
        await ReviewService.grade_card(session, workspace.id, card.id, "good", NOW)
        await session.commit()
        workspace_id = workspace.id
        node_id = node.id
        old_card_id = card.id

    provider = AsyncMock()
    provider.generate.return_value = GenerationResult(
        content='{"cards":[{"question":"Fresh question?","answer":"Fresh answer."}]}',
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    with patch("services.flashcard_service.get_provider", return_value=provider):
        async with session_factory() as session:
            cards = await FlashcardService.generate_for_node(
                session,
                workspace_id,
                node_id,
                FlashcardGenerateRequest(count=5, replace_existing=True),
            )
            await session.commit()
            assert len(cards) == 1
            assert cards[0].id != old_card_id

    async with session_factory() as session:
        assert await session.get(FlashcardModel, old_card_id) is None
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewStateModel)
                .where(FlashcardReviewStateModel.workspace_id == workspace_id)
            )
            == 0
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(FlashcardReviewModel)
                .where(FlashcardReviewModel.workspace_id == workspace_id)
            )
            == 0
        )
