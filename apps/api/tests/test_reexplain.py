"""BD-115: "Explain it again differently" regeneration into sibling nodes."""

import uuid
from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult
from ai_core.providers import MockProvider
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import WorkspaceMember
from models.workspace import EdgeModel, NodeModel
from sqlalchemy import func, select

ANGLES = ["simpler", "technical", "code_examples", "visual", "tutorial"]
ANGLE_PROMPT_HINTS = {
    "simpler": "simpler",
    "technical": "technical depth",
    "code_examples": "code examples",
    "visual": "visual or diagram",
    "tutorial": "step-by-step tutorial",
}


def unique_email(prefix: str = "re") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str = "re") -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email(prefix),
            "password": "Password123456!",
            "fullName": "Reexplain User",
        },
    )
    assert resp.status_code in (200, 201)
    return str(resp.json()["user"]["id"])


async def _create_workspace(client: AsyncClient, name: str = "Reexplain Workspace") -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201
    return str(resp.json()["id"])


async def _create_node(
    client: AsyncClient,
    workspace_id: str,
    *,
    role: str,
    content: str,
    parent_id: str | None = None,
) -> dict:
    payload: dict[str, object] = {"role": role, "content": content}
    if parent_id is not None:
        payload["parentId"] = parent_id
    resp = await client.post(f"/api/v1/workspaces/{workspace_id}/nodes", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _seed_conversation(
    client: AsyncClient,
) -> tuple[str, str, str]:
    workspace_id = await _create_workspace(client)
    root = await _create_node(
        client,
        workspace_id,
        role="user",
        content="How does write-ahead logging guarantee durability?",
    )
    assistant = await _create_node(
        client,
        workspace_id,
        role="assistant",
        content="PostgreSQL writes redo records to the WAL before modifying data pages.",
        parent_id=root["id"],
    )
    return workspace_id, str(root["id"]), str(assistant["id"])


def _fake_provider(content: str = "A fresh re-explanation.") -> AsyncMock:
    provider = AsyncMock()
    provider.generate.return_value = GenerationResult(
        content=content,
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    return provider


@pytest.mark.asyncio
async def test_reexplain_all_five_angles_create_siblings_preserving_original() -> None:
    session_factory = get_session_factory()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "angles")
        workspace_id, root_id, assistant_id = await _seed_conversation(client)

        url = f"/api/v1/workspaces/{workspace_id}/nodes/{assistant_id}/reexplain"
        created_node_ids: list[str] = []
        for angle in ANGLES:
            fake_provider = _fake_provider(f"Re-explained with angle {angle}.")
            with patch(
                "services.reexplain_service.get_provider", return_value=fake_provider
            ):
                resp = await client.post(
                    url,
                    json={
                        "angle": angle,
                        "provider": "gemini",
                        "model": "gemini-2.5-flash",
                    },
                )
            assert resp.status_code == 201, resp.text
            body = resp.json()
            assert body["angle"] == angle
            assert body["sourceNodeId"] == assistant_id
            node = body["node"]
            assert node["id"] != assistant_id
            assert node["parentId"] == root_id
            assert node["role"] == "assistant"
            assert node["content"] == f"Re-explained with angle {angle}."
            assert node["provider"] == "gemini"
            assert node["model"] == "gemini-2.5-flash"
            assert node["metadata"]["reexplain"] is True
            assert node["metadata"]["reexplainAngle"] == angle
            assert node["metadata"]["reexplainSourceNodeId"] == assistant_id
            created_node_ids.append(node["id"])

            sent_prompt = fake_provider.generate.call_args.kwargs["messages"][0].content
            assert "PostgreSQL writes redo records" in sent_prompt
            assert "write-ahead logging guarantee durability" in sent_prompt
            assert ANGLE_PROMPT_HINTS[angle].lower() in sent_prompt.lower()

            async with session_factory() as session:
                edge = await session.get(EdgeModel, body["edgeId"])
                assert edge is not None
                assert edge.relation_type == "reexplain"
                assert edge.source_id == assistant_id
                assert edge.target_id == node["id"]
                assert edge.workspace_id == workspace_id

        async with session_factory() as session:
            original = await session.get(NodeModel, assistant_id)
            assert original is not None
            assert (
                original.content
                == "PostgreSQL writes redo records to the WAL before modifying data pages."
            )
            assert original.metadata_payload == {}
            assert original.parent_id == root_id
            sibling_count = (
                await session.execute(
                    select(func.count())
                    .select_from(NodeModel)
                    .where(NodeModel.parent_id == root_id, NodeModel.role == "assistant")
                )
            ).scalar_one()
            assert sibling_count == len(ANGLES) + 1
            assert set(created_node_ids).issubset(
                {str(row[0]) for row in await session.execute(select(NodeModel.id))}
            )


@pytest.mark.asyncio
async def test_reexplain_rejects_invalid_source_nodes() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "invalid")
        workspace_id = await _create_workspace(client)
        user_root = await _create_node(
            client,
            workspace_id,
            role="user",
            content="A learner question",
        )
        empty_assistant = await _create_node(
            client,
            workspace_id,
            role="assistant",
            content="   ",
            parent_id=user_root["id"],
        )
        root_assistant = await _create_node(
            client,
            workspace_id,
            role="assistant",
            content="Root assistant with no parent",
        )

        fake_provider = _fake_provider()
        with patch("services.reexplain_service.get_provider", return_value=fake_provider):
            # User node rejected
            user_resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{user_root['id']}/reexplain",
                json={"angle": "simpler"},
            )
            assert user_resp.status_code == 422

            # Root assistant node rejected
            root_resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{root_assistant['id']}/reexplain",
                json={"angle": "simpler"},
            )
            assert root_resp.status_code == 422

            # Empty assistant content rejected
            empty_resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{empty_assistant['id']}/reexplain",
                json={"angle": "simpler"},
            )
            assert empty_resp.status_code == 422

            # Missing node 404
            missing_resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/node_missing/reexplain",
                json={"angle": "simpler"},
            )
            assert missing_resp.status_code == 404

            # Invalid angle validation error
            bad_angle = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{empty_assistant['id']}/reexplain",
                json={"angle": "poetic"},
            )
            assert bad_angle.status_code == 422

        fake_provider.generate.assert_not_awaited()


@pytest.mark.asyncio
async def test_reexplain_generation_failure_returns_502_without_persisting() -> None:
    session_factory = get_session_factory()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "failure")
        workspace_id, root_id, assistant_id = await _seed_conversation(client)

        async def _node_count() -> int:
            async with session_factory() as session:
                return int(
                    (
                        await session.execute(
                            select(func.count())
                            .select_from(NodeModel)
                            .where(NodeModel.workspace_id == workspace_id)
                        )
                    ).scalar_one()
                )

        before_count = await _node_count()

        failing_provider = AsyncMock()
        failing_provider.generate.side_effect = RuntimeError("upstream down")
        with patch(
            "services.reexplain_service.get_provider", return_value=failing_provider
        ):
            resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{assistant_id}/reexplain",
                json={"angle": "simpler", "provider": "gemini"},
            )
        assert resp.status_code == 502
        assert resp.json()["error"]["code"] == "GENERATION_FAILED"
        assert await _node_count() == before_count

        empty_provider = _fake_provider("   ")
        with patch(
            "services.reexplain_service.get_provider", return_value=empty_provider
        ):
            empty_resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{assistant_id}/reexplain",
                json={"angle": "simpler", "provider": "gemini"},
            )
        assert empty_resp.status_code == 502
        assert await _node_count() == before_count

        async with session_factory() as session:
            source = await session.get(NodeModel, assistant_id)
            assert source is not None
            assert source.parent_id == root_id
            assert (
                source.content
                == "PostgreSQL writes redo records to the WAL before modifying data pages."
            )
            reexplain_edges = (
                await session.execute(
                    select(func.count())
                    .select_from(EdgeModel)
                    .where(
                        EdgeModel.relation_type == "reexplain",
                        EdgeModel.workspace_id == workspace_id,
                    )
                )
            ).scalar_one()
            assert reexplain_edges == 0


@pytest.mark.asyncio
async def test_reexplain_missing_provider_returns_503_and_mock_provider_succeeds() -> None:
    session_factory = get_session_factory()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "provider")
        workspace_id, _root_id, assistant_id = await _seed_conversation(client)
        url = f"/api/v1/workspaces/{workspace_id}/nodes/{assistant_id}/reexplain"

        async def _node_count() -> int:
            async with session_factory() as session:
                return int(
                    (
                        await session.execute(
                            select(func.count())
                            .select_from(NodeModel)
                            .where(NodeModel.workspace_id == workspace_id)
                        )
                    ).scalar_one()
                )

        before_count = await _node_count()
        with patch(
            "services.reexplain_service.get_provider",
            return_value=MockProvider(),
        ):
            missing = await client.post(
                url,
                json={"angle": "simpler", "provider": "gemini", "model": "gemini-2.5-flash"},
            )
        assert missing.status_code == 503
        assert missing.json()["error"]["code"] == "MODEL_NOT_CONFIGURED"
        assert await _node_count() == before_count

        # Explicit mock provider remains supported for deterministic offline use.
        mock_resp = await client.post(
            url,
            json={"angle": "visual", "provider": "mock", "model": "mock-model"},
        )
        assert mock_resp.status_code == 201, mock_resp.text
        body = mock_resp.json()
        assert "GraphMind Mock Completion" in body["node"]["content"]
        assert body["node"]["provider"] == "mock"
        assert body["node"]["model"] == "mock-model"
        assert body["node"]["metadata"]["reexplainAngle"] == "visual"
        assert await _node_count() == before_count + 1


@pytest.mark.asyncio
async def test_reexplain_workspace_authorization() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        await _register(owner, "owner")
        workspace_id, _root_id, assistant_id = await _seed_conversation(owner)
        url = f"/api/v1/workspaces/{workspace_id}/nodes/{assistant_id}/reexplain"

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as outsider:
            await _register(outsider, "outsider")
            fake_provider = _fake_provider()
            with patch(
                "services.reexplain_service.get_provider", return_value=fake_provider
            ):
                denied = await outsider.post(url, json={"angle": "simpler"})
            assert denied.status_code == 404

        # Add a viewer member: reads allowed, re-explain write denied with 403.
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as viewer:
            viewer_id = await _register(viewer, "viewer")
            session_factory = get_session_factory()
            async with session_factory() as session:
                session.add(
                    WorkspaceMember(
                        workspace_id=workspace_id,
                        user_id=viewer_id,
                        role="viewer",
                    )
                )
                await session.commit()
            fake_provider = _fake_provider()
            with patch(
                "services.reexplain_service.get_provider", return_value=fake_provider
            ):
                forbidden = await viewer.post(url, json={"angle": "simpler"})
            assert forbidden.status_code == 403
            fake_provider.generate.assert_not_awaited()
