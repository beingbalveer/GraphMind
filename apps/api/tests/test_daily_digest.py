import uuid
from datetime import date, datetime, timezone

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardModel
from models.study_planner import DailyRevisionDigest, DigestOutboxMessage
from models.user import WorkspaceMember
from services.digest_service import DIGEST_TEMPLATE_NAME, DigestService
from sqlalchemy import func, select


def unique_email(prefix: str = "digest") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def register(client: AsyncClient, prefix: str) -> str:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email(prefix), "password": "PasswordStrong123!"},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["user"]["id"]


async def create_workspace(client: AsyncClient, name: str = "Digest test") -> str:
    response = await client.post("/api/v1/workspaces", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def create_lesson_node(client: AsyncClient, workspace_id: str) -> tuple[str, str]:
    root = await client.post(
        f"/api/v1/workspaces/{workspace_id}/nodes",
        json={"role": "user", "content": "Teach me JavaScript Promises"},
    )
    assert root.status_code == 201, root.text
    assistant = await client.post(
        f"/api/v1/workspaces/{workspace_id}/nodes",
        json={
            "role": "assistant",
            "content": "Promises and the event loop coordinate asynchronous work.",
            "parentId": root.json()["id"],
            "metadata": {"title": "JavaScript Promises"},
        },
    )
    assert assistant.status_code == 201, assistant.text
    return root.json()["id"], assistant.json()["id"]


async def create_concept(
    client: AsyncClient,
    workspace_id: str,
    name: str,
    *,
    description: str | None = None,
    mastery: str = "explored",
    confidence: float = 0.2,
    node_id: str | None = None,
) -> str:
    payload = {
        "name": name,
        "description": description,
        "masteryLevel": mastery,
        "confidenceScore": confidence,
    }
    if node_id:
        payload["nodeIds"] = [node_id]
    response = await client.post(f"/api/v1/workspaces/{workspace_id}/concepts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def seed_flashcards(workspace_id: str, node_id: str, pairs: list[tuple[str, str]]) -> None:
    async with get_session_factory()() as session:
        for index, (question, answer) in enumerate(pairs):
            session.add(
                FlashcardModel(
                    workspace_id=workspace_id,
                    source_node_id=node_id,
                    question=question,
                    answer=answer,
                    position=index,
                )
            )
        await session.commit()


async def outbox_rows(digest_id: str) -> list[DigestOutboxMessage]:
    async with get_session_factory()() as session:
        return list(
            (
                await session.execute(
                    select(DigestOutboxMessage).where(DigestOutboxMessage.digest_id == digest_id)
                )
            )
            .scalars()
            .all()
        )


@pytest.mark.asyncio
async def test_digest_is_deterministic_grounded_idempotent_and_dismissible() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client, "digest_main")
        ws_id = await create_workspace(client)
        root_id, assistant_id = await create_lesson_node(client, ws_id)
        concept_ids = [
            await create_concept(
                client,
                ws_id,
                "JavaScript Promises",
                description="A value representing a future async result.",
                node_id=assistant_id,
            ),
            await create_concept(
                client, ws_id, "Event Loop", description="Schedules and drains queued tasks."
            ),
            await create_concept(
                client, ws_id, "Async/Await", description="Syntax for awaiting promises."
            ),
            await create_concept(
                client, ws_id, "Microtasks", description="High priority promise callbacks."
            ),
        ]
        await seed_flashcards(
            ws_id,
            assistant_id,
            [
                ("What is a Promise?", "A future value from asynchronous work."),
                ("What does await do?", "Pauses an async function until a promise settles."),
                ("What is the event loop?", "It drains queued tasks onto the call stack."),
            ],
        )

        today = datetime.now(timezone.utc).date().isoformat()
        first = await client.get(f"/api/v1/workspaces/{ws_id}/digest/today")
        assert first.status_code == 200, first.text
        digest = first.json()
        assert digest["workspaceId"] == ws_id
        assert digest["digestDate"] == today
        assert digest["dismissed"] is False
        assert digest["dismissedAt"] is None
        assert digest["dailyMinutes"] == 34  # default 4h/week -> 34 min/day

        payload = digest["payload"]
        assert len(payload["concepts"]) == 3
        assert {entry["conceptId"] for entry in payload["concepts"]} <= set(concept_ids)
        for entry in payload["concepts"]:
            assert entry["name"]
            assert entry["reason"]
            assert entry["targetRef"]["workspaceId"] == ws_id

        quiz = payload["quiz"]
        assert quiz is not None
        assert quiz["sourceKind"] == "flashcard"
        assert quiz["mode"] == "choices"
        expected_answers = {
            "What is a Promise?": "A future value from asynchronous work.",
            "What does await do?": "Pauses an async function until a promise settles.",
            "What is the event loop?": "It drains queued tasks onto the call stack.",
        }
        assert quiz["question"] in expected_answers
        assert quiz["answer"] == expected_answers[quiz["question"]]
        assert 2 <= len(quiz["options"]) <= 4
        correct = [option for option in quiz["options"] if option["isCorrect"]]
        assert len(correct) == 1
        assert correct[0]["text"] == quiz["answer"]
        assert quiz["targetRef"]["flashcardId"]
        assert quiz["targetRef"]["chatId"] == root_id

        insight = payload["insight"]
        assert insight is not None
        assert len(insight["conceptIds"]) == 2
        assert len(set(insight["conceptIds"])) == 2
        assert any(name in insight["title"] for name in ("JavaScript Promises", "Event Loop", "Async/Await", "Microtasks"))

        # Same day GET is idempotent: same row, same payload, single queued outbox row.
        second = await client.get(f"/api/v1/workspaces/{ws_id}/digest/today")
        assert second.status_code == 200
        assert second.json()["id"] == digest["id"]
        assert second.json()["payload"] == digest["payload"]

        rows = await outbox_rows(digest["id"])
        assert len(rows) == 1
        message = rows[0]
        assert message.status == "queued"
        assert message.sent_at is None
        assert message.template_name == DIGEST_TEMPLATE_NAME
        assert today in message.subject
        assert message.payload["template"] == DIGEST_TEMPLATE_NAME
        assert message.payload["delivery"] == "queued_mock_only"
        assert message.payload["recipientUserId"]
        assert message.payload["sections"] == digest["payload"]

        # Dismiss is idempotent and survives reload.
        dismissed = await client.post(f"/api/v1/workspaces/{ws_id}/digest/today/dismiss")
        assert dismissed.status_code == 200, dismissed.text
        assert dismissed.json()["id"] == digest["id"]
        assert dismissed.json()["dismissed"] is True
        dismissed_at = dismissed.json()["dismissedAt"]
        assert dismissed_at is not None

        dismissed_again = await client.post(
            f"/api/v1/workspaces/{ws_id}/digest/today/dismiss"
        )
        assert dismissed_again.status_code == 200
        assert dismissed_again.json()["dismissedAt"] == dismissed_at
        assert dismissed_again.json()["payload"] == digest["payload"]

        reloaded = await client.get(f"/api/v1/workspaces/{ws_id}/digest/today")
        assert reloaded.status_code == 200
        assert reloaded.json()["dismissed"] is True
        assert reloaded.json()["dismissedAt"] == dismissed_at

        rows_after = await outbox_rows(digest["id"])
        assert len(rows_after) == 1


@pytest.mark.asyncio
async def test_digest_respects_preferences_and_has_honest_empty_state() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client, "digest_prefs")
        ws_id = await create_workspace(client, "Empty digest workspace")
        prefs = await client.put(
            "/api/v1/users/me/preferences", json={"defaultStudyHours": 8.4}
        )
        assert prefs.status_code == 200, prefs.text
        response = await client.get(f"/api/v1/workspaces/{ws_id}/digest/today")
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["dailyMinutes"] == 72
        assert data["payload"]["concepts"] == []
        assert data["payload"]["quiz"] is None
        assert data["payload"]["insight"] is None
        rows = await outbox_rows(data["id"])
        assert len(rows) == 1
        assert rows[0].status == "queued"


@pytest.mark.asyncio
async def test_digest_scoping_concurrent_safety_and_daily_rotation() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        owner_id = await register(owner, "digest_owner")
        ws_id = await create_workspace(owner, "Scoped digest workspace")
        _, assistant_id = await create_lesson_node(owner, ws_id)
        await create_concept(
            owner, ws_id, "Only Concept", description="One fact", node_id=assistant_id
        )
        owner_digest = (
            await owner.get(f"/api/v1/workspaces/{ws_id}/digest/today")
        ).json()

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as member:
            member_id = await register(member, "digest_member")
            async with get_session_factory()() as session:
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=member_id, role="editor")
                )
                await session.commit()
            own = await member.get(f"/api/v1/workspaces/{ws_id}/digest/today")
            assert own.status_code == 200, own.text
            assert own.json()["id"] != owner_digest["id"]
            assert len(await outbox_rows(own.json()["id"])) == 1

            # The owner digest row remains separate and single.
            async with get_session_factory()() as session:
                rows = (
                    await session.execute(
                        select(DailyRevisionDigest).where(
                            DailyRevisionDigest.workspace_id == ws_id
                        )
                    )
                ).scalars().all()
                assert {row.user_id for row in rows} == {owner_id, member_id}
                assert (
                    await session.scalar(
                        select(func.count())
                        .select_from(DigestOutboxMessage)
                        .where(DigestOutboxMessage.digest_id == owner_digest["id"])
                    )
                ) == 1

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as outsider:
            await register(outsider, "digest_outsider")
            assert (
                await outsider.get(f"/api/v1/workspaces/{ws_id}/digest/today")
            ).status_code == 404
            assert (
                await outsider.post(f"/api/v1/workspaces/{ws_id}/digest/today/dismiss")
            ).status_code == 404

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as viewer:
            viewer_id = await register(viewer, "digest_viewer")
            async with get_session_factory()() as session:
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=viewer_id, role="viewer")
                )
                await session.commit()
            assert (
                await viewer.get(f"/api/v1/workspaces/{ws_id}/digest/today")
            ).status_code == 200
            assert (
                await viewer.post(f"/api/v1/workspaces/{ws_id}/digest/today/dismiss")
            ).status_code == 403

    # Explicit UTC dates rotate deterministically and keep separate outbox rows.
    async with get_session_factory()() as session:
        day_one = await DigestService.get_or_create_today(
            session,
            ws_id,
            owner_id,
            today=date(2026, 12, 15),
        )
        day_one_again = await DigestService.get_or_create_today(
            session,
            ws_id,
            owner_id,
            today=date(2026, 12, 15),
        )
        day_two = await DigestService.get_or_create_today(
            session,
            ws_id,
            owner_id,
            today=date(2026, 12, 16),
        )
        await session.commit()
        assert day_one.id == day_one_again.id
        assert day_two.id != day_one.id
        assert day_one.digest_date == date(2026, 12, 15)
        assert day_two.digest_date == date(2026, 12, 16)
        assert day_two.payload == day_one.payload
        async with get_session_factory()() as check:
            assert (
                await check.scalar(
                    select(func.count())
                    .select_from(DigestOutboxMessage)
                    .where(DigestOutboxMessage.digest_id == day_one.id)
                )
            ) == 1
            assert (
                await check.scalar(
                    select(func.count())
                    .select_from(DigestOutboxMessage)
                    .where(DigestOutboxMessage.digest_id == day_two.id)
                )
            ) == 1
