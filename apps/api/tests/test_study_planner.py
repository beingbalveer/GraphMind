import uuid

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardModel
from models.user import WorkspaceMember
from models.workspace import Workspace
from sqlalchemy import select


def unique_email(prefix: str = "planner") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def register(client: AsyncClient, prefix: str) -> str:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email(prefix), "password": "PasswordStrong123!"},
    )
    assert response.status_code in (200, 201), response.text
    return response.json()["user"]["id"]


async def create_workspace(client: AsyncClient, name: str = "Planner test") -> str:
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
            "content": "Promises represent a future value and let you chain async work.",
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


async def seed_flashcard(
    workspace_id: str, node_id: str, question: str, answer: str, position: int = 0
) -> str:
    async with get_session_factory()() as session:
        card = FlashcardModel(
            workspace_id=workspace_id,
            source_node_id=node_id,
            question=question,
            answer=answer,
            position=position,
        )
        session.add(card)
        await session.commit()
        return card.id


@pytest.mark.asyncio
async def test_planner_generates_persisted_budgeted_plan_and_checkoff() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client, "planner_main")
        ws_id = await create_workspace(client)
        _, assistant_id = await create_lesson_node(client, ws_id)

        concept_a = await create_concept(
            client, ws_id, "Async/Await", description="Syntactic sugar over promises", node_id=assistant_id
        )
        await create_concept(client, ws_id, "Event Loop", description="Queues and drains tasks")
        unexplored_id = await create_concept(
            client,
            ws_id,
            "Promise.all",
            description="Wait for many promises",
            mastery="unexplored",
            confidence=0.0,
        )
        await create_concept(client, ws_id, "Microtasks", mastery="stale", confidence=0.3)
        card_id = await seed_flashcard(
            ws_id,
            assistant_id,
            "What does a Promise represent?",
            "A future value from asynchronous work.",
        )

        created = await client.post(
            f"/api/v1/workspaces/{ws_id}/study-plans",
            json={"availableMinutes": 30},
        )
        assert created.status_code == 201, created.text
        plan = created.json()
        assert plan["workspaceId"] == ws_id
        assert plan["availableMinutes"] == 30
        assert plan["totalMinutes"] == sum(item["minutes"] for item in plan["items"])
        assert 0 < plan["totalMinutes"] <= 30
        assert plan["completed"] is False
        assert len(plan["items"]) >= 3
        kinds = {item["kind"] for item in plan["items"]}
        assert {"review", "lesson", "quiz"} <= kinds
        for item in plan["items"]:
            assert item["minutes"] >= 5
            assert item["targetRef"]["workspaceId"] == ws_id
            assert item["completed"] is False
        assert any(
            item["targetRef"].get("conceptId") in {concept_a, unexplored_id}
            or item["targetRef"].get("flashcardId") == card_id
            for item in plan["items"]
        )
        assert any(
            item["targetRef"].get("nodeId") == assistant_id
            or item["targetRef"].get("chatId") == assistant_id
            for item in plan["items"]
        )

        # Reload restores the same persisted plan.
        latest = await client.get(f"/api/v1/workspaces/{ws_id}/study-plans/latest")
        assert latest.status_code == 200
        assert latest.json()["id"] == plan["id"]
        assert [item["id"] for item in latest.json()["items"]] == [
            item["id"] for item in plan["items"]
        ]

        item_id = plan["items"][0]["id"]
        checked = await client.patch(
            f"/api/v1/workspaces/{ws_id}/study-plans/{plan['id']}/items/{item_id}",
            json={"completed": True},
        )
        assert checked.status_code == 200, checked.text
        checked_item = next(item for item in checked.json()["items"] if item["id"] == item_id)
        assert checked_item["completed"] is True
        assert checked_item["completedAt"] is not None

        completed = await client.patch(
            f"/api/v1/workspaces/{ws_id}/study-plans/{plan['id']}",
            json={"completed": True},
        )
        assert completed.status_code == 200, completed.text
        assert completed.json()["completed"] is True
        assert completed.json()["completedAt"] is not None

        # Small budgets still respect the cap and produce at least one item.
        small = await client.post(
            f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 5}
        )
        assert small.status_code == 201, small.text
        assert small.json()["totalMinutes"] == 5
        assert len(small.json()["items"]) == 1

        # Default minutes come from persisted preferences (weekly hours / 7).
        prefs_update = await client.put(
            "/api/v1/users/me/preferences", json={"defaultStudyHours": 7}
        )
        assert prefs_update.status_code == 200, prefs_update.text
        preferred = await client.post(f"/api/v1/workspaces/{ws_id}/study-plans", json={})
        assert preferred.status_code == 201, preferred.text
        assert preferred.json()["availableMinutes"] == 60
        assert preferred.json()["totalMinutes"] <= 60

        # Validation bounds and missing latest-plan contract.
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 4}
            )
        ).status_code == 422
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 241}
            )
        ).status_code == 422
        empty_ws = await create_workspace(client, "Empty planner workspace")
        missing = await client.get(f"/api/v1/workspaces/{empty_ws}/study-plans/latest")
        assert missing.status_code == 404
        empty_plan = await client.post(
            f"/api/v1/workspaces/{empty_ws}/study-plans", json={"availableMinutes": 30}
        )
        assert empty_plan.status_code == 201, empty_plan.text
        assert empty_plan.json()["items"] == []
        assert empty_plan.json()["totalMinutes"] == 0


@pytest.mark.asyncio
async def test_planner_is_scoped_to_user_and_workspace_with_rbac() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        owner_id = await register(owner, "planner_owner")
        ws_id = await create_workspace(owner)
        _, assistant_id = await create_lesson_node(owner, ws_id)
        await create_concept(owner, ws_id, "Scoping", node_id=assistant_id)
        plan = (
            await owner.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 30}
            )
        ).json()
        item_id = plan["items"][0]["id"]

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as member:
            member_id = await register(member, "planner_member")
            async with get_session_factory()() as session:
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=member_id, role="editor")
                )
                await session.commit()

            # A second member cannot read or mutate the owner's personal plan.
            assert (
                await member.get(f"/api/v1/workspaces/{ws_id}/study-plans/latest")
            ).status_code == 404
            assert (
                await member.patch(
                    f"/api/v1/workspaces/{ws_id}/study-plans/{plan['id']}",
                    json={"completed": True},
                )
            ).status_code == 404
            assert (
                await member.patch(
                    f"/api/v1/workspaces/{ws_id}/study-plans/{plan['id']}/items/{item_id}",
                    json={"completed": True},
                )
            ).status_code == 404

            own_plan = await member.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 15}
            )
            assert own_plan.status_code == 201, own_plan.text
            assert own_plan.json()["id"] != plan["id"]
            assert own_plan.json()["totalMinutes"] <= 15

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as outsider:
            await register(outsider, "planner_outsider")
            assert (
                await outsider.get(f"/api/v1/workspaces/{ws_id}/study-plans/latest")
            ).status_code == 404
            assert (
                await outsider.post(
                    f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 15}
                )
            ).status_code == 404

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as viewer:
            viewer_id = await register(viewer, "planner_viewer")
            async with get_session_factory()() as session:
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=viewer_id, role="viewer")
                )
                await session.commit()
            assert (
                await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 15}
                )
            ).status_code == 403

        # Owner's plan remains untouched by other accounts.
        async with get_session_factory()() as session:
            stored = (
                await session.execute(
                    select(Workspace).where(Workspace.id == ws_id)
                )
            ).scalar_one()
            assert stored.owner_id == owner_id
        still = await owner.get(f"/api/v1/workspaces/{ws_id}/study-plans/latest")
        assert still.status_code == 200
        assert still.json()["id"] == plan["id"]
        assert still.json()["completed"] is False


@pytest.mark.asyncio
async def test_planner_reuses_roadmap_next_topic_recommendation() -> None:
    from models.roadmap import (
        CurriculumItem,
        CurriculumRevision,
        RevisionItem,
        Roadmap,
        TopicProgress,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        user_id = await register(client, "planner_roadmap")
        ws_id = await create_workspace(client, "Roadmap planner workspace")
        root_id, assistant_id = await create_lesson_node(client, ws_id)
        await create_concept(client, ws_id, "Promises", node_id=assistant_id)
        async with get_session_factory()() as session:
            session.add(
                Roadmap(
                    id="roadmap-planner",
                    owner_id=user_id,
                    workspace_id=ws_id,
                    canvas_anchor_chat_id=root_id,
                    profile={},
                    current_revision_id=None,
                )
            )
            await session.flush()
            session.add(
                CurriculumRevision(
                    id="rev-planner",
                    roadmap_id="roadmap-planner",
                    status="active",
                    title="Async track",
                    outcome="Understand async JavaScript",
                    assumptions=[],
                    core_minutes=60,
                    validation={},
                )
            )
            session.add_all(
                [
                    CurriculumItem(id="t1", roadmap_id="roadmap-planner"),
                    CurriculumItem(id="t2", roadmap_id="roadmap-planner"),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    RevisionItem(
                        revision_id="rev-planner",
                        item_id="t1",
                        roadmap_id="roadmap-planner",
                        kind="topic",
                        position=0,
                        path="core",
                        participation="active",
                        estimate_minutes=30,
                        payload={"title": "Callbacks"},
                        ordinal=0,
                    ),
                    RevisionItem(
                        revision_id="rev-planner",
                        item_id="t2",
                        roadmap_id="roadmap-planner",
                        kind="topic",
                        position=1,
                        path="core",
                        participation="active",
                        estimate_minutes=30,
                        payload={"title": "Promise Composition"},
                        ordinal=1,
                    ),
                    TopicProgress(
                        roadmap_id="roadmap-planner",
                        topic_id="t1",
                        owner_id=user_id,
                        status="completed",
                    ),
                ]
            )
            roadmap = await session.get(Roadmap, "roadmap-planner")
            assert roadmap is not None
            roadmap.current_revision_id = "rev-planner"
            await session.commit()

        created = await client.post(
            f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 30}
        )
        assert created.status_code == 201, created.text
        plan = created.json()
        topic_items = [
            item for item in plan["items"] if item["targetKind"] == "topic"
        ]
        assert len(topic_items) == 1
        assert topic_items[0]["targetRef"]["topicId"] == "t2"
        assert topic_items[0]["targetRef"]["roadmapId"] == "roadmap-planner"
        assert "Promise Composition" in topic_items[0]["title"]
        assert plan["totalMinutes"] <= 30


@pytest.mark.asyncio
async def test_planner_and_digest_never_leak_another_members_private_lesson() -> None:
    import json

    from models.roadmap import (
        CurriculumItem,
        CurriculumRevision,
        Roadmap,
        TopicChat,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        await register(owner, "planner_privacy_owner")
        ws_id = await create_workspace(owner, "Privacy workspace")
        root_id, assistant_id = await create_lesson_node(owner, ws_id)
        await create_concept(owner, ws_id, "Public Concept", node_id=assistant_id)
        await seed_flashcard(
            ws_id,
            assistant_id,
            "PUBLIC QUESTION",
            "PUBLIC ANSWER",
        )

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as member:
            member_id = await register(member, "planner_privacy_member")
            async with get_session_factory()() as session:
                session.add(
                    WorkspaceMember(workspace_id=ws_id, user_id=member_id, role="editor")
                )
                await session.commit()

            private_root = await member.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "user", "content": "My private lesson question"},
            )
            assert private_root.status_code == 201, private_root.text
            private_root_id = private_root.json()["id"]
            private_assistant = await member.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={
                    "role": "assistant",
                    "content": "SECRET_OTHER_MEMBER_NOTE",
                    "parentId": private_root_id,
                    "metadata": {"title": "Private Member Lesson"},
                },
            )
            assert private_assistant.status_code == 201, private_assistant.text
            private_assistant_id = private_assistant.json()["id"]

            async with get_session_factory()() as session:
                session.add(
                    Roadmap(
                        id="roadmap-private",
                        owner_id=member_id,
                        workspace_id=ws_id,
                        canvas_anchor_chat_id=private_root_id,
                        profile={},
                        current_revision_id=None,
                    )
                )
                await session.flush()
                session.add(
                    CurriculumRevision(
                        id="rev-private",
                        roadmap_id="roadmap-private",
                        status="candidate",
                        title="Private",
                        outcome="Private",
                        assumptions=[],
                        core_minutes=10,
                        validation={},
                    )
                )
                session.add(
                    CurriculumItem(id="topic-private", roadmap_id="roadmap-private")
                )
                await session.flush()
                session.add(
                    TopicChat(
                        id="lesson-private",
                        roadmap_id="roadmap-private",
                        topic_id="topic-private",
                        owner_id=member_id,
                        chat_id=private_root_id,
                        revision_id="rev-private",
                        request_key="private-key",
                        default_key="primary",
                        lesson_start_state="pending",
                    )
                )
                session.add(
                    FlashcardModel(
                        workspace_id=ws_id,
                        source_node_id=private_assistant_id,
                        question="PRIVATE QUESTION",
                        answer="PRIVATE ANSWER",
                        position=0,
                    )
                )
                await session.commit()

            owner_plan = await owner.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 60}
            )
            assert owner_plan.status_code == 201, owner_plan.text
            owner_plan_text = json.dumps(owner_plan.json())
            assert "SECRET_OTHER_MEMBER_NOTE" not in owner_plan_text
            assert "PRIVATE QUESTION" not in owner_plan_text
            assert "PRIVATE ANSWER" not in owner_plan_text
            assert private_root_id not in owner_plan_text
            assert private_assistant_id not in owner_plan_text
            assert "topic-private" not in owner_plan_text

            owner_digest = await owner.get(f"/api/v1/workspaces/{ws_id}/digest/today")
            assert owner_digest.status_code == 200, owner_digest.text
            owner_digest_text = json.dumps(owner_digest.json())
            assert "SECRET_OTHER_MEMBER_NOTE" not in owner_digest_text
            assert "PRIVATE QUESTION" not in owner_digest_text
            assert "PRIVATE ANSWER" not in owner_digest_text
            assert private_root_id not in owner_digest_text
            assert private_assistant_id not in owner_digest_text
            assert owner_digest.json()["payload"]["quiz"]["question"] == "PUBLIC QUESTION"

            # The same member sees their own private flashcard in their digest.
            member_digest = await member.get(f"/api/v1/workspaces/{ws_id}/digest/today")
            assert member_digest.status_code == 200, member_digest.text
            assert (
                member_digest.json()["payload"]["quiz"]["question"]
                == "PRIVATE QUESTION"
            )
            member_plan = await member.post(
                f"/api/v1/workspaces/{ws_id}/study-plans", json={"availableMinutes": 60}
            )
            assert member_plan.status_code == 201, member_plan.text
            assert "Private Member Lesson" in json.dumps(member_plan.json())
            assert private_assistant_id in json.dumps(member_plan.json())
