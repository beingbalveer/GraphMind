import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import User, WorkspaceMember
from models.weekly_report import (
    WeeklyKnowledgeReportItemModel,
    WeeklyKnowledgeReportModel,
)
from models.workspace import ConceptModel, EdgeModel, NodeModel
from sqlalchemy import func, select


def unique_email(prefix: str = "weekly") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


def fixed_now() -> datetime:
    return datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)


async def create_workspace(client: AsyncClient, name: str = "Weekly Report Workspace") -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201
    return resp.json()["id"]


async def add_node(
    client: AsyncClient,
    workspace_id: str,
    content: str,
    *,
    role: str = "assistant",
    parent_id: str | None = None,
) -> str:
    payload: dict[str, object] = {"role": role, "content": content}
    if parent_id is not None:
        payload["parentId"] = parent_id
    resp = await client.post(f"/api/v1/workspaces/{workspace_id}/nodes", json=payload)
    assert resp.status_code == 201
    return resp.json()["id"]


async def add_concept(
    client: AsyncClient,
    workspace_id: str,
    name: str,
    *,
    mastery_level: str = "explored",
    confidence_score: float = 0.3,
    times_quizzed: int = 1,
    node_ids: list[str] | None = None,
) -> dict:
    payload: dict[str, object] = {
        "name": name,
        "masteryLevel": mastery_level,
        "confidenceScore": confidence_score,
        "timesQuizzed": times_quizzed,
    }
    if node_ids:
        payload["nodeIds"] = node_ids
    resp = await client.post(
        f"/api/v1/workspaces/{workspace_id}/concepts", json=payload
    )
    assert resp.status_code == 201
    return resp.json()


async def add_member(client: AsyncClient, workspace_id: str, role: str) -> str:
    email = unique_email(role)
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123456!"},
    )
    assert reg.status_code in (200, 201)
    session_factory = get_session_factory()
    async with session_factory() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one()
        session.add(
            WorkspaceMember(workspace_id=workspace_id, user_id=user.id, role=role)
        )
        await session.commit()
    return email


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@pytest.mark.asyncio
async def test_weekly_report_derives_from_real_state_and_stays_idempotent() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ws_id = await create_workspace(client)
        root_id = await add_node(
            client,
            ws_id,
            "Asyncio event loops coordinate coroutines on one thread.",
            role="user",
        )
        child_id = await add_node(
            client,
            ws_id,
            "Coroutines yield control back to the event loop on await.",
            role="assistant",
            parent_id=root_id,
        )
        isolated_id = await add_node(
            client,
            ws_id,
            "Coroutines and asyncio tasks need careful cancellation handling.",
            role="assistant",
        )
        await add_concept(
            client,
            ws_id,
            "Coroutines & Tasks",
            mastery_level="mastered",
            confidence_score=0.9,
            times_quizzed=2,
            node_ids=[root_id, isolated_id],
        )
        await add_concept(
            client,
            ws_id,
            "Asyncio High-Level APIs",
            mastery_level="explored",
            confidence_score=0.3,
            times_quizzed=1,
            node_ids=[child_id],
        )
        stale_concept = await add_concept(
            client,
            ws_id,
            "Vector Embeddings & Dense Representations",
            mastery_level="explored",
            confidence_score=0.6,
            times_quizzed=2,
        )
        session_factory = get_session_factory()
        async with session_factory() as session:
            stale_row = await session.get(ConceptModel, stale_concept["id"])
            assert stale_row is not None
            stale_row.last_reviewed_at = fixed_now() - timedelta(days=30)
            await session.commit()

        weekly_url = f"/api/v1/workspaces/{ws_id}/curator/reports/weekly"
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            first = await client.get(weekly_url)
            assert first.status_code == 200
            report = first.json()
            assert report["id"].startswith("wkr_")
            assert report["dismissed"] is False
            assert report["dismissedAt"] is None
            assert parse_dt(report["weekStart"]).date().isoformat() == "2026-12-14"
            assert parse_dt(report["weekEnd"]).date().isoformat() == "2026-12-20"
            assert parse_dt(report["generatedAt"]).date().isoformat() == "2026-12-16"

            by_type: dict[str, list[dict]] = {}
            for item in report["items"]:
                by_type.setdefault(item["type"], []).append(item)
            assert set(by_type) == {
                "knowledge_gap",
                "connection_suggestion",
                "shallow_exploration",
            }

            gap_items = by_type["knowledge_gap"]
            event_loop_gap = next(
                item
                for item in gap_items
                if item["payload"]["gapId"] == "python:event_loop"
            )
            assert event_loop_gap["payload"]["conceptName"] == "Event Loops & Task Schedulers"
            assert event_loop_gap["payload"]["status"] == "missing"
            assert event_loop_gap["payload"]["severity"] == "high"
            assert event_loop_gap["status"] == "open"
            assert event_loop_gap["rationale"]

            connection = by_type["connection_suggestion"][0]
            assert connection["payload"]["sourceNodeId"] == isolated_id
            assert connection["payload"]["sourceChatId"] == isolated_id
            assert connection["payload"]["targetNodeId"] == root_id
            assert connection["payload"]["targetChatId"] == root_id
            assert "Coroutines & Tasks" in connection["payload"]["sharedConcepts"]
            assert connection["payload"]["suggestedRelation"] == "connection"
            assert "Shares concept" in connection["rationale"]
            assert child_id not in {
                item["payload"]["sourceNodeId"] for item in by_type["connection_suggestion"]
            }

            shallow_by_name = {
                item["payload"]["conceptName"]: item
                for item in by_type["shallow_exploration"]
            }
            assert "Coroutines & Tasks" not in shallow_by_name
            assert shallow_by_name["Asyncio High-Level APIs"]["payload"]["reason"] == "low_confidence"
            stale_item = shallow_by_name["Vector Embeddings & Dense Representations"]
            assert stale_item["payload"]["reason"] == "stale_review"
            assert "Last review was 30 days ago" in stale_item["rationale"]

            insight = report["insight"]
            assert insight is not None
            names = {insight["conceptA"]["name"], insight["conceptB"]["name"]}
            assert names == {"Asyncio High-Level APIs", "Coroutines & Tasks"}
            assert insight["relation"] == "shared_domain"
            assert insight["rationale"]

            repeat = await client.get(weekly_url)
            assert repeat.status_code == 200
            repeat_data = repeat.json()
            assert repeat_data["id"] == report["id"]
            assert [item["id"] for item in repeat_data["items"]] == [
                item["id"] for item in report["items"]
            ]

            adopted = await client.post(
                f"{weekly_url[: -len('/weekly')]}/{report['id']}/items/{event_loop_gap['id']}/actions",
                json={"action": "adopt_gap"},
            )
            assert adopted.status_code == 200
            adopted_data = adopted.json()
            assert adopted_data["item"]["status"] == "adopted"
            assert adopted_data["item"]["actedAt"] is not None
            assert adopted_data["result"]["type"] == "concept"
            assert adopted_data["result"]["conceptName"] == "Event Loops & Task Schedulers"
            concept_id = adopted_data["result"]["conceptId"]

            adopted_again = await client.post(
                f"{weekly_url[: -len('/weekly')]}/{report['id']}/items/{event_loop_gap['id']}/actions",
                json={"action": "adopt_gap"},
            )
            assert adopted_again.status_code == 200
            assert adopted_again.json()["result"]["conceptId"] == concept_id
            assert adopted_again.json()["item"]["status"] == "adopted"

            cross_action = await client.post(
                f"{weekly_url[: -len('/weekly')]}/{report['id']}/items/{connection['id']}/actions",
                json={"action": "adopt_gap"},
            )
            assert cross_action.status_code == 422

        session_factory = get_session_factory()
        async with session_factory() as session:
            report_rows = (
                await session.execute(
                    select(WeeklyKnowledgeReportModel).where(
                        WeeklyKnowledgeReportModel.workspace_id == ws_id
                    )
                )
            ).scalars().all()
            assert len(report_rows) == 1
            concept_count = await session.scalar(
                select(func.count(ConceptModel.id)).where(
                    ConceptModel.workspace_id == ws_id,
                    ConceptModel.name == "Event Loops & Task Schedulers",
                )
            )
            assert concept_count == 1

        with patch(
            "services.weekly_report_service._utc_now",
            return_value=fixed_now() + timedelta(days=7),
        ):
            next_week = await client.get(weekly_url)
        assert next_week.status_code == 200
        next_data = next_week.json()
        assert next_data["id"] != report["id"]
        assert parse_dt(next_data["weekStart"]).date().isoformat() == "2026-12-21"
        assert all(item["id"] != event_loop_gap["id"] for item in next_data["items"])
        assert next_data["dismissed"] is False

        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(WeeklyKnowledgeReportModel.id)).where(
                        WeeklyKnowledgeReportModel.workspace_id == ws_id
                    )
                )
                == 2
            )

        dismissed = await client.post(
            f"{weekly_url[: -len('/weekly')]}/{report['id']}/dismiss"
        )
        assert dismissed.status_code == 200
        dismissed_at = dismissed.json()["dismissedAt"]
        assert dismissed.json()["dismissed"] is True
        assert dismissed_at is not None
        dismissed_again = await client.post(
            f"{weekly_url[: -len('/weekly')]}/{report['id']}/dismiss"
        )
        assert dismissed_again.status_code == 200
        assert dismissed_again.json()["dismissedAt"] == dismissed_at


@pytest.mark.asyncio
async def test_weekly_report_empty_state_and_two_known_concept_insight() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        empty_ws = await create_workspace(client, "Empty weekly workspace")
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            empty_report = await client.get(
                f"/api/v1/workspaces/{empty_ws}/curator/reports/weekly"
            )
        assert empty_report.status_code == 200
        empty_data = empty_report.json()
        assert empty_data["items"] == []
        assert empty_data["insight"] is None
        assert empty_data["dismissed"] is False

        single_ws = await create_workspace(client, "Single known concept")
        await add_concept(
            client,
            single_ws,
            "Generators & Iterators",
            mastery_level="explored",
            confidence_score=0.6,
            times_quizzed=2,
        )
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            single_report = await client.get(
                f"/api/v1/workspaces/{single_ws}/curator/reports/weekly"
            )
        assert single_report.status_code == 200
        single_data = single_report.json()
        assert single_data["insight"] is None
        assert single_data["items"] == []

        two_ws = await create_workspace(client, "Two known concepts")
        await add_concept(
            client,
            two_ws,
            "Coroutines & Tasks",
            mastery_level="mastered",
            confidence_score=0.9,
            times_quizzed=2,
        )
        await add_concept(
            client,
            two_ws,
            "Event Loops & Task Schedulers",
            mastery_level="explored",
            confidence_score=0.7,
            times_quizzed=1,
        )
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            two_report = await client.get(
                f"/api/v1/workspaces/{two_ws}/curator/reports/weekly"
            )
        assert two_report.status_code == 200
        two_data = two_report.json()
        insight = two_data["insight"]
        assert insight is not None
        assert insight["relation"] == "prerequisite"
        assert insight["conceptA"]["name"] == "Coroutines & Tasks"
        assert insight["conceptB"]["name"] == "Event Loops & Task Schedulers"
        assert insight["conceptA"]["domain"] == "Python Concurrency"
        assert insight["rationale"]


@pytest.mark.asyncio
async def test_weekly_report_create_link_and_explore_actions() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ws_id = await create_workspace(client, "Action workspace")
        root_id = await add_node(
            client,
            ws_id,
            "Asyncio event loop overview for async Python services.",
            role="user",
        )
        child_id = await add_node(
            client,
            ws_id,
            "Asyncio coroutine example yielding to the event loop.",
            role="assistant",
            parent_id=root_id,
        )
        isolated_id = await add_node(
            client,
            ws_id,
            "Asyncio event loop scheduling deep notes.",
            role="assistant",
        )
        await add_concept(
            client,
            ws_id,
            "Asyncio High-Level APIs",
            mastery_level="explored",
            confidence_score=0.3,
            times_quizzed=1,
            node_ids=[root_id, isolated_id],
        )
        generators_concept = await add_concept(
            client,
            ws_id,
            "Generators & Iterators",
            mastery_level="explored",
            confidence_score=0.3,
            times_quizzed=1,
        )
        await add_concept(
            client,
            ws_id,
            "Vector Embeddings & Dense Representations",
            mastery_level="explored",
            confidence_score=0.3,
            times_quizzed=1,
            node_ids=[child_id],
        )

        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            response = await client.get(
                f"/api/v1/workspaces/{ws_id}/curator/reports/weekly"
            )
        assert response.status_code == 200
        report = response.json()
        report_base = f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}"

        connection = next(
            item for item in report["items"] if item["type"] == "connection_suggestion"
        )
        shallow = {
            item["payload"]["conceptName"]: item
            for item in report["items"]
            if item["type"] == "shallow_exploration"
        }
        assert set(shallow) >= {
            "Asyncio High-Level APIs",
            "Generators & Iterators",
            "Vector Embeddings & Dense Representations",
        }

        # Create link persists a connection edge without touching tree parent_id.
        linked = await client.post(
            f"{report_base}/items/{connection['id']}/actions",
            json={"action": "create_link"},
        )
        assert linked.status_code == 200
        linked_data = linked.json()
        assert linked_data["item"]["status"] == "linked"
        assert linked_data["result"]["type"] == "edge"
        edge_id = linked_data["result"]["edgeId"]
        assert linked_data["result"]["sourceNodeId"] == isolated_id
        assert linked_data["result"]["targetNodeId"] == root_id

        linked_again = await client.post(
            f"{report_base}/items/{connection['id']}/actions",
            json={"action": "create_link"},
        )
        assert linked_again.status_code == 200
        assert linked_again.json()["result"]["edgeId"] == edge_id

        session_factory = get_session_factory()
        async with session_factory() as session:
            connection_edges = (
                await session.execute(
                    select(EdgeModel).where(
                        EdgeModel.workspace_id == ws_id,
                        EdgeModel.relation_type == "connection",
                    )
                )
            ).scalars().all()
            assert len(connection_edges) == 1
            assert connection_edges[0].id == edge_id
            assert {connection_edges[0].source_id, connection_edges[0].target_id} == {
                isolated_id,
                root_id,
            }
            root_row = await session.get(NodeModel, root_id)
            child_row = await session.get(NodeModel, child_id)
            isolated_row = await session.get(NodeModel, isolated_id)
            assert root_row is not None and root_row.parent_id is None
            assert child_row is not None and child_row.parent_id == root_id
            assert isolated_row is not None and isolated_row.parent_id is None

        # Explore without a linked node creates one saved root node exactly once.
        generators_item = shallow["Generators & Iterators"]
        explored = await client.post(
            f"{report_base}/items/{generators_item['id']}/actions",
            json={"action": "explore"},
        )
        assert explored.status_code == 200
        explored_data = explored.json()
        assert explored_data["item"]["status"] == "explored"
        assert explored_data["result"]["type"] == "node"
        assert explored_data["result"]["created"] is True
        created_node_id = explored_data["result"]["nodeId"]
        assert explored_data["result"]["chatId"] == created_node_id

        explored_again = await client.post(
            f"{report_base}/items/{generators_item['id']}/actions",
            json={"action": "explore"},
        )
        assert explored_again.status_code == 200
        assert explored_again.json()["result"]["nodeId"] == created_node_id

        async with session_factory() as session:
            created_node = await session.get(NodeModel, created_node_id)
            assert created_node is not None
            assert created_node.parent_id is None
            assert created_node.role == "user"
            assert created_node.metadata_payload.get("source") == "weekly_knowledge_report"
            assert created_node.metadata_payload.get("reportId") == report["id"]
            assert created_node.metadata_payload.get("itemId") == generators_item["id"]
            assert created_node.metadata_payload.get("conceptId") == generators_concept["id"]
            assert "Go deeper on Generators & Iterators" in created_node.content
            explicit_count = await session.scalar(
                select(func.count(NodeModel.id)).where(
                    NodeModel.workspace_id == ws_id,
                    NodeModel.parent_id.is_(None),
                )
            )
            assert explicit_count == 3  # root_id, isolated_id, created_node_id

        concepts_resp = await client.get(f"/api/v1/workspaces/{ws_id}/concepts")
        assert concepts_resp.status_code == 200
        generator_concept = next(
            concept
            for concept in concepts_resp.json()
            if concept["id"] == generators_concept["id"]
        )
        assert created_node_id in generator_concept["nodeIds"]

        # Explore with a linked child node returns the canonical root chat target.
        vector_item = shallow["Vector Embeddings & Dense Representations"]
        vector_explored = await client.post(
            f"{report_base}/items/{vector_item['id']}/actions",
            json={"action": "explore"},
        )
        assert vector_explored.status_code == 200
        vector_result = vector_explored.json()["result"]
        assert vector_result["nodeId"] == child_id
        assert vector_result["chatId"] == root_id
        assert vector_result["created"] is False

        # Explore with multiple linked nodes resolves an existing node, not a new one.
        asyncio_item = shallow["Asyncio High-Level APIs"]
        asyncio_explored = await client.post(
            f"{report_base}/items/{asyncio_item['id']}/actions",
            json={"action": "explore"},
        )
        assert asyncio_explored.status_code == 200
        asyncio_result = asyncio_explored.json()["result"]
        assert asyncio_result["created"] is False
        assert asyncio_result["nodeId"] in {root_id, isolated_id}

        # Mismatched action and conflicting resolution.
        mismatch = await client.post(
            f"{report_base}/items/{connection['id']}/actions",
            json={"action": "explore"},
        )
        assert mismatch.status_code == 422
        wrong_type = await client.post(
            f"{report_base}/items/{generators_item['id']}/actions",
            json={"action": "create_link"},
        )
        assert wrong_type.status_code == 422

        # Unknown report/item and cross-workspace paths.
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/curator/reports/wkr_missing/items/{connection['id']}/actions",
                json={"action": "create_link"},
            )
        ).status_code == 404
        assert (
            await client.post(
                f"{report_base}/items/wkri_missing/actions",
                json={"action": "create_link"},
            )
        ).status_code == 404
        other_ws = await create_workspace(client, "Other action workspace")
        assert (
            await client.post(
                f"/api/v1/workspaces/{other_ws}/curator/reports/{report['id']}/dismiss"
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/workspaces/{other_ws}/curator/reports/{report['id']}/items/{connection['id']}/actions",
                json={"action": "create_link"},
            )
        ).status_code == 404


@pytest.mark.asyncio
async def test_weekly_report_auth_cascade_and_concurrent_persistence() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        email_a = unique_email("owner")
        reg = await owner.post(
            "/api/v1/auth/register",
            json={"email": email_a, "password": "Password123456!"},
        )
        assert reg.status_code in (200, 201)
        ws_id = await create_workspace(owner, "Auth report workspace")
        await add_concept(
            owner,
            ws_id,
            "Generators & Iterators",
            mastery_level="explored",
            confidence_score=0.3,
            times_quizzed=1,
        )
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            report_resp = await owner.get(
                f"/api/v1/workspaces/{ws_id}/curator/reports/weekly"
            )
        assert report_resp.status_code == 200
        report = report_resp.json()
        shallow_item = next(
            item for item in report["items"] if item["type"] == "shallow_exploration"
        )

        # Viewer can read but cannot dismiss or act.
        async with AsyncClient(transport=transport, base_url="http://test") as viewer:
            viewer_email = await add_member(viewer, ws_id, "viewer")
            await viewer.post(
                "/api/v1/auth/login",
                json={"email": viewer_email, "password": "Password123456!"},
            )
            with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
                viewer_read = await viewer.get(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/weekly"
                )
            assert viewer_read.status_code == 200
            assert viewer_read.json()["id"] == report["id"]
            assert (
                await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/dismiss"
                )
            ).status_code == 403
            assert (
                await viewer.post(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/items/{shallow_item['id']}/actions",
                    json={"action": "explore"},
                )
            ).status_code == 403

        # Editor can perform actions and dismiss.
        async with AsyncClient(transport=transport, base_url="http://test") as editor:
            editor_email = await add_member(editor, ws_id, "editor")
            await editor.post(
                "/api/v1/auth/login",
                json={"email": editor_email, "password": "Password123456!"},
            )
            editor_action = await editor.post(
                f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/items/{shallow_item['id']}/actions",
                json={"action": "explore"},
            )
            assert editor_action.status_code == 200
            assert editor_action.json()["item"]["status"] == "explored"
            dismissed = await editor.post(
                f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/dismiss"
            )
            assert dismissed.status_code == 200
            assert dismissed.json()["dismissed"] is True

        # Non-member receives 404 on read/write.
        async with AsyncClient(transport=transport, base_url="http://test") as outsider:
            await outsider.post(
                "/api/v1/auth/register",
                json={"email": unique_email("outsider"), "password": "Password123456!"},
            )
            assert (
                await outsider.get(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/weekly"
                )
            ).status_code == 404
            assert (
                await outsider.post(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/dismiss"
                )
            ).status_code == 404
            assert (
                await outsider.post(
                    f"/api/v1/workspaces/{ws_id}/curator/reports/{report['id']}/items/{shallow_item['id']}/actions",
                    json={"action": "explore"},
                )
            ).status_code == 404

        # Concurrent same-week GETs return one persisted report.
        race_ws = await create_workspace(owner, "Race report workspace")
        race_url = f"/api/v1/workspaces/{race_ws}/curator/reports/weekly"
        with patch("services.weekly_report_service._utc_now", return_value=fixed_now()):
            first_batch = await asyncio.gather(
                owner.get(race_url),
                owner.get(race_url),
                owner.get(race_url),
            )
        assert [resp.status_code for resp in first_batch] == [200, 200, 200]
        ids = {resp.json()["id"] for resp in first_batch}
        assert len(ids) == 1
        session_factory = get_session_factory()
        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(WeeklyKnowledgeReportModel.id)).where(
                        WeeklyKnowledgeReportModel.workspace_id == race_ws
                    )
                )
                == 1
            )
            assert (
                await session.scalar(
                    select(func.count(WeeklyKnowledgeReportItemModel.id))
                    .select_from(WeeklyKnowledgeReportItemModel)
                    .join(
                        WeeklyKnowledgeReportModel,
                        WeeklyKnowledgeReportModel.id
                        == WeeklyKnowledgeReportItemModel.report_id,
                    )
                    .where(WeeklyKnowledgeReportModel.workspace_id == race_ws)
                )
                == 0
            )

        # Workspace deletion cascades reports and items.
        async with session_factory() as session:
            report_row = await session.get(WeeklyKnowledgeReportModel, report["id"])
            assert report_row is not None
        delete_ws = await owner.delete(f"/api/v1/workspaces/{ws_id}")
        assert delete_ws.status_code == 204
        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(WeeklyKnowledgeReportModel.id)).where(
                        WeeklyKnowledgeReportModel.workspace_id == ws_id
                    )
                )
                == 0
            )
            assert (
                await session.scalar(
                    select(func.count(WeeklyKnowledgeReportItemModel.id))
                    .select_from(WeeklyKnowledgeReportItemModel)
                    .join(
                        WeeklyKnowledgeReportModel,
                        WeeklyKnowledgeReportModel.id
                        == WeeklyKnowledgeReportItemModel.report_id,
                    )
                    .where(WeeklyKnowledgeReportModel.workspace_id == ws_id)
                )
                == 0
            )
