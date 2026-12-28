import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator
from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult
from database import get_session_factory
from dependencies import get_now
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardReviewModel, FlashcardReviewStateModel
from models.roadmap import (
    CurriculumItem,
    CurriculumRevision,
    CurriculumTopicOrigin,
    Roadmap,
)
from models.user import User, WorkspaceMember
from services import fsrs
from sqlalchemy import func, select

T0 = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)


@contextmanager
def frozen_clock(initial: datetime) -> Iterator[dict[str, datetime]]:
    clock = {"now": initial}
    app.dependency_overrides[get_now] = lambda: clock["now"]
    try:
        yield clock
    finally:
        app.dependency_overrides.pop(get_now, None)


def unique_email(prefix: str = "review") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str = "review") -> str:
    email = unique_email(prefix)
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123456!"},
    )
    assert response.status_code in (200, 201), response.text
    return email


async def _create_workspace_with_cards(
    client: AsyncClient,
    *,
    name: str,
    card_count: int = 2,
    node_content: str = "A closure captures variables from its lexical scope.",
) -> dict[str, Any]:
    ws_resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert ws_resp.status_code == 201, ws_resp.text
    ws_id = ws_resp.json()["id"]
    root_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={"role": "user", "content": "Explain closures"},
    )
    assert root_resp.status_code == 201, root_resp.text
    root_id = root_resp.json()["id"]
    node_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={"role": "assistant", "content": node_content, "parentId": root_id},
    )
    assert node_resp.status_code == 201, node_resp.text
    node_id = node_resp.json()["id"]

    cards_payload = ",".join(
        f'{{"question":"Question {index}?","answer":"Answer {index}."}}'
        for index in range(card_count)
    )
    provider = AsyncMock()
    provider.generate.return_value = GenerationResult(
        content=f'{{"cards":[{cards_payload}]}}',
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    with patch("services.flashcard_service.get_provider", return_value=provider):
        gen_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/flashcards/generate",
            json={"count": card_count},
        )
        assert gen_resp.status_code == 201, gen_resp.text
    cards = gen_resp.json()
    assert len(cards) == card_count
    return {
        "workspace_id": ws_id,
        "root_id": root_id,
        "node_id": node_id,
        "cards": cards,
    }


async def _seed_topic_origin(
    workspace_id: str,
    *,
    owner_id: str,
    root_id: str,
    node_id: str,
    topic_id: str,
) -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        roadmap = Roadmap(
            owner_id=owner_id,
            workspace_id=workspace_id,
            canvas_anchor_chat_id=root_id,
            profile={},
        )
        session.add(roadmap)
        await session.flush()
        revision = CurriculumRevision(
            roadmap_id=roadmap.id,
            status="active",
            title="Closures roadmap",
            outcome="Understand closures",
            assumptions=[],
            core_minutes=60,
            validation={},
        )
        session.add(revision)
        await session.flush()
        item = CurriculumItem(id=topic_id, roadmap_id=roadmap.id)
        session.add(item)
        await session.flush()
        session.add(
            CurriculumTopicOrigin(
                roadmap_id=roadmap.id,
                topic_id=topic_id,
                creation_revision_id=revision.id,
                source_workspace_id=workspace_id,
                source_owner_id=owner_id,
                source_private=False,
                source_chat_id=root_id,
                source_node_id=node_id,
                source_title="Explain closures",
                source_excerpt="A closure captures variables from its lexical scope.",
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_review_lifecycle_summary_queue_grade_and_stats() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register(client, "lifecycle")
        seeded = await _create_workspace_with_cards(
            client, name="FSRS lifecycle workspace", card_count=2
        )
        ws_id = seeded["workspace_id"]
        root_id = seeded["root_id"]
        node_id = seeded["node_id"]
        first_card, second_card = seeded["cards"]

        with frozen_clock(T0) as clock:
            summary = (await client.get(f"/api/v1/workspaces/{ws_id}/reviews/summary")).json()
            assert summary["workspaceId"] == ws_id
            assert summary["dueToday"] == 2
            assert summary["overdue"] == 0
            assert summary["totalCards"] == 2
            assert summary["reviewedToday"] == 0
            assert summary["totalReviews"] == 0
            assert summary["atRisk"] == 0
            assert summary["nextDueAt"] is None

            queue_resp = await client.get(f"/api/v1/workspaces/{ws_id}/reviews/queue")
            assert queue_resp.status_code == 200
            queue = queue_resp.json()
            assert queue["total"] == 2 and queue["dueToday"] == 2 and queue["overdue"] == 0
            assert len(queue["items"]) == 2
            first_item = next(item for item in queue["items"] if item["id"] == first_card["id"])
            assert first_item["isNew"] is True
            assert first_item["isDue"] is True
            assert first_item["dueAt"] is None
            assert first_item["schedule"] is None
            assert first_item["sourceNodeId"] == node_id
            assert first_item["chatId"] == root_id
            assert "closure" in first_item["sourceExcerpt"].lower()

            paged = (
                await client.get(
                    f"/api/v1/workspaces/{ws_id}/reviews/queue?limit=1&offset=1"
                )
            ).json()
            assert paged["total"] == 2 and len(paged["items"]) == 1
            assert paged["limit"] == 1 and paged["offset"] == 1

            grade_resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{first_card['id']}/grade",
                json={"rating": "good"},
            )
            assert grade_resp.status_code == 200, grade_resp.text
            graded = grade_resp.json()
            assert graded["rating"] == "good"
            assert graded["flashcardId"] == first_card["id"]
            assert graded["reviewedAt"].startswith("2026-12-15T12:00:00")
            assert graded["intervalDays"] == pytest.approx(fsrs.initial_stability(3))
            assert graded["elapsedDays"] == 0.0
            assert graded["schedule"]["reps"] == 1
            assert graded["schedule"]["lapses"] == 0
            assert graded["schedule"]["state"] == "review"
            assert graded["schedule"]["difficulty"] == pytest.approx(fsrs.initial_difficulty(3))
            assert graded["schedule"]["stability"] == pytest.approx(fsrs.initial_stability(3))
            assert graded["schedule"]["retrievability"] == pytest.approx(1.0)
            assert graded["nextDueAt"] == graded["schedule"]["dueAt"]
            assert datetime.fromisoformat(graded["nextDueAt"]) > T0

            after_summary = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/summary")
            ).json()
            assert after_summary["dueToday"] == 1
            assert after_summary["reviewedToday"] == 1
            assert after_summary["totalReviews"] == 1
            assert after_summary["nextDueAt"] == graded["nextDueAt"]

            after_queue = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/queue")
            ).json()
            assert after_queue["total"] == 1
            assert [item["id"] for item in after_queue["items"]] == [second_card["id"]]

            stats_resp = await client.get(f"/api/v1/workspaces/{ws_id}/reviews/stats")
            assert stats_resp.status_code == 200
            stats = stats_resp.json()
            assert stats["totalCards"] == 2
            assert stats["newCards"] == 1
            assert stats["reviewedCards"] == 1
            assert stats["dueToday"] == 1
            assert stats["overdue"] == 0
            assert stats["totalReviews"] == 1
            assert stats["reviewsToday"] == 1
            assert stats["retentionRate"] == pytest.approx(1.0)
            assert stats["ratingDistribution"] == {"again": 0, "hard": 0, "good": 1, "easy": 0}
            assert stats["averageDifficulty"] == pytest.approx(graded["schedule"]["difficulty"])
            assert stats["averageStability"] == pytest.approx(graded["schedule"]["stability"])
            assert len(stats["upcoming"]) == 7
            assert sum(bucket["count"] for bucket in stats["upcoming"]) == 1

            # Advance past the scheduled due date: the reviewed card is overdue and ordered first.
            clock["now"] = T0 + timedelta(days=4)
            overdue_summary = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/summary")
            ).json()
            assert overdue_summary["dueToday"] == 2
            assert overdue_summary["overdue"] == 1
            overdue_queue = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/queue")
            ).json()
            assert [item["id"] for item in overdue_queue["items"]] == [
                first_card["id"],
                second_card["id"],
            ]
            overdue_item = overdue_queue["items"][0]
            assert overdue_item["isNew"] is False
            assert overdue_item["isDue"] is True
            assert overdue_item["overdueDays"] > 0
            assert overdue_item["schedule"]["reps"] == 1
            assert overdue_item["schedule"]["retrievability"] < 1.0

            again_resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{first_card['id']}/grade",
                json={"rating": "again"},
            )
            assert again_resp.status_code == 200, again_resp.text
            again = again_resp.json()
            assert again["rating"] == "again"
            assert again["schedule"]["reps"] == 2
            assert again["schedule"]["lapses"] == 1
            assert again["schedule"]["state"] == "relearning"
            assert again["schedule"]["difficulty"] != graded["schedule"]["difficulty"]
            assert again["schedule"]["stability"] <= graded["schedule"]["stability"]
            assert again["intervalDays"] <= 1.0
            assert datetime.fromisoformat(again["nextDueAt"]) > clock["now"]

            stats_after_again = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/stats")
            ).json()
            assert stats_after_again["totalReviews"] == 2
            assert stats_after_again["retentionRate"] == pytest.approx(0.5)
            assert stats_after_again["ratingDistribution"] == {
                "again": 1,
                "hard": 0,
                "good": 1,
                "easy": 0,
            }

        session_factory = get_session_factory()
        async with session_factory() as session:
            state = await session.scalar(
                select(FlashcardReviewStateModel).where(
                    FlashcardReviewStateModel.flashcard_id == first_card["id"]
                )
            )
            assert state is not None
            assert state.reps == 2 and state.lapses == 1
            assert state.state == "relearning"
            review_rows = (
                await session.execute(
                    select(FlashcardReviewModel)
                    .where(FlashcardReviewModel.flashcard_id == first_card["id"])
                    .order_by(FlashcardReviewModel.reviewed_at)
                )
            ).scalars().all()
            assert [row.rating for row in review_rows] == [3, 1]
            assert review_rows[0].difficulty_before is None
            assert review_rows[1].difficulty_before == pytest.approx(
                review_rows[0].difficulty_after
            )
            assert review_rows[1].next_due_at == state.due_at


@pytest.mark.asyncio
async def test_decay_alerts_are_derived_from_persisted_state_and_origins() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register(client, "decay")
        seeded = await _create_workspace_with_cards(
            client,
            name="FSRS decay workspace",
            card_count=1,
            node_content="Closures retain lexical bindings after the outer function returns.",
        )
        ws_id = seeded["workspace_id"]
        root_id = seeded["root_id"]
        node_id = seeded["node_id"]
        card_id = seeded["cards"][0]["id"]

        session_factory = get_session_factory()
        # Workspace owner in this test is the registered user; load its id from the workspace row.
        async with session_factory() as session:
            from models.workspace import Workspace

            workspace = await session.get(Workspace, ws_id)
            assert workspace is not None
            owner_id = workspace.owner_id
        await _seed_topic_origin(
            ws_id,
            owner_id=owner_id,
            root_id=root_id,
            node_id=node_id,
            topic_id="topic_closures",
        )

        with frozen_clock(T0) as clock:
            # Before any review there is no persisted FSRS state to derive alerts from.
            assert (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/decay-alerts")
            ).json()["alerts"] == []
            grade = await client.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{card_id}/grade",
                json={"rating": "good"},
            )
            assert grade.status_code == 200, grade.text

            clock["now"] = T0 + timedelta(days=20)
            alerts_resp = await client.get(
                f"/api/v1/workspaces/{ws_id}/reviews/decay-alerts"
            )
            assert alerts_resp.status_code == 200
            payload = alerts_resp.json()
            assert payload["threshold"] == pytest.approx(0.70)
            assert payload["staleDays"] == 14
            assert len(payload["alerts"]) == 1
            alert = payload["alerts"][0]
            assert alert["nodeId"] == node_id
            assert alert["chatId"] == root_id
            assert "Closures retain lexical bindings" in alert["excerpt"]
            assert alert["minRetrievability"] < 0.70
            assert alert["minRetrievability"] == pytest.approx(
                fsrs.retrievability(20.0, fsrs.initial_stability(3)), abs=1e-4
            )
            assert alert["daysSinceReview"] == pytest.approx(20.0, abs=1e-4)
            assert alert["dueCards"] == 1
            assert alert["totalCards"] == 1
            assert alert["atRiskCards"] == 1
            assert alert["topicIds"] == ["topic_closures"]
            assert alert["flashcardIds"] == [card_id]
            assert alert["isStale"] is True
            assert alert["belowThreshold"] is True

            summary = (
                await client.get(f"/api/v1/workspaces/{ws_id}/reviews/summary")
            ).json()
            assert summary["atRisk"] == 1

            relaxed = (
                await client.get(
                    f"/api/v1/workspaces/{ws_id}/reviews/decay-alerts"
                    "?threshold=0.5&staleDays=30"
                )
            ).json()
            assert relaxed["alerts"] == []
            relaxed_summary = (
                await client.get(
                    f"/api/v1/workspaces/{ws_id}/reviews/summary"
                    "?threshold=0.5&staleDays=30"
                )
            ).json()
            assert relaxed_summary["atRisk"] == 0


@pytest.mark.asyncio
async def test_review_endpoint_rbac_validation_and_unknown_card_contracts() -> None:
    transport = ASGITransport(app=app)
    with frozen_clock(T0):
        async with AsyncClient(transport=transport, base_url="http://test") as owner:
            await _register(owner, "review_owner")
            seeded = await _create_workspace_with_cards(
                owner, name="FSRS RBAC workspace", card_count=1
            )
            ws_id = seeded["workspace_id"]
            card_id = seeded["cards"][0]["id"]

            other_ws = await _create_workspace_with_cards(
                owner, name="FSRS other workspace", card_count=1
            )
            other_card_id = other_ws["cards"][0]["id"]

            # Unknown card / cross-workspace card / invalid rating contracts.
            missing = await owner.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/card_missing_123/grade",
                json={"rating": "good"},
            )
            assert missing.status_code == 404
            wrong_workspace = await owner.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{other_card_id}/grade",
                json={"rating": "good"},
            )
            assert wrong_workspace.status_code == 404
            invalid_rating = await owner.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{card_id}/grade",
                json={"rating": "perfect"},
            )
            assert invalid_rating.status_code == 422
            missing_rating = await owner.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{card_id}/grade",
                json={},
            )
            assert missing_rating.status_code == 422
            invalid_query = await owner.get(
                f"/api/v1/workspaces/{ws_id}/reviews/decay-alerts?threshold=1.5"
            )
            assert invalid_query.status_code == 422

        # Viewer can read review surfaces but cannot grade.
        async with AsyncClient(transport=transport, base_url="http://test") as viewer:
            viewer_email = await _register(viewer, "review_viewer")
            session_factory = get_session_factory()
            async with session_factory() as session:
                viewer_user = await session.scalar(select(User).where(User.email == viewer_email))
                assert viewer_user is not None
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=viewer_user.id, role="viewer")
                )
                await session.commit()

            for path in ("summary", "queue", "stats", "decay-alerts"):
                response = await viewer.get(f"/api/v1/workspaces/{ws_id}/reviews/{path}")
                assert response.status_code == 200, path
            viewer_grade = await viewer.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{card_id}/grade",
                json={"rating": "good"},
            )
            assert viewer_grade.status_code == 403

        # Unrelated users receive 404 for every endpoint.
        async with AsyncClient(transport=transport, base_url="http://test") as intruder:
            await _register(intruder, "review_intruder")
            for path in ("summary", "queue", "stats", "decay-alerts"):
                response = await intruder.get(f"/api/v1/workspaces/{ws_id}/reviews/{path}")
                assert response.status_code == 404, path
            intruder_grade = await intruder.post(
                f"/api/v1/workspaces/{ws_id}/reviews/cards/{card_id}/grade",
                json={"rating": "good"},
            )
            assert intruder_grade.status_code == 404

        session_factory = get_session_factory()
        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count())
                    .select_from(FlashcardReviewStateModel)
                    .where(FlashcardReviewStateModel.workspace_id == ws_id)
                )
                == 0
            )
