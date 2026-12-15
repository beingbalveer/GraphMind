import uuid
from unittest.mock import AsyncMock

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.collaboration import BranchMergeResolution
from sqlalchemy import select


@pytest.fixture(autouse=True)
def no_provider_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "services.semantic_service.SemanticService.compute_and_save_node_embedding",
        AsyncMock(),
    )


async def register(client: AsyncClient) -> str:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": f"merge_{uuid.uuid4().hex}@example.com", "password": "MergeTest123!"},
    )
    assert response.status_code == 201
    return response.json()["user"]["id"]


async def create_root(client: AsyncClient) -> tuple[str, str]:
    ws = await client.post("/api/v1/workspaces", json={"name": "Merge test"})
    assert ws.status_code == 201
    wid = ws.json()["id"]
    root = await client.post(
        f"/api/v1/workspaces/{wid}/nodes",
        json={"id": f"node_root_{uuid.uuid4().hex[:10]}", "role": "user", "content": "Root"},
    )
    assert root.status_code == 201
    return wid, root.json()["id"]


async def create_branch(
    client: AsyncClient,
    wid: str,
    root_id: str,
    *,
    node_id: str,
    content: str,
    actor_id: str,
    clock: int,
    op_id: str,
):
    return await client.post(
        f"/api/v1/workspaces/{wid}/nodes",
        json={
            "id": node_id,
            "parentId": root_id,
            "role": "assistant",
            "content": content,
            "collaboration": {"actorId": actor_id, "clock": clock, "opId": op_id},
        },
    )


@pytest.mark.asyncio
async def test_concurrent_sibling_branches_preserve_both_in_deterministic_order() -> None:
    async def run(arrival: list[str]) -> tuple[dict[str, int], list[str], list[str]]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await register(client)
            wid, root_id = await create_root(client)
            suffix = uuid.uuid4().hex[:8]
            ids = {"a": f"node_a_{suffix}", "b": f"node_b_{suffix}"}
            specs = {
                "a": {"content": "Branch A", "actor_id": "alice", "clock": 1, "op_id": f"op-a-{suffix}"},
                "b": {"content": "Branch B", "actor_id": "bob", "clock": 2, "op_id": f"op-b-{suffix}"},
            }
            for label in arrival:
                resp = await create_branch(client, wid, root_id, node_id=ids[label], **specs[label])
                assert resp.status_code == 201
            graph = await client.get(f"/api/v1/workspaces/{wid}/graph?root_id={root_id}")
            assert graph.status_code == 200
            ordered_contents = [
                node["content"]
                for node in graph.json()["nodes"]
                if node["parentId"] == root_id
            ]
            ranks = {}
            for node in graph.json()["nodes"]:
                if node["parentId"] == root_id:
                    ranks[node["content"]] = node["metadata"]["branchMerge"]["rank"]
            async with get_session_factory()() as db:
                rows = list(
                    (
                        await db.scalars(
                            select(BranchMergeResolution).where(
                                BranchMergeResolution.workspace_id == wid,
                                BranchMergeResolution.parent_node_id == root_id,
                            )
                        )
                    ).all()
                )
                resolved_order = [
                    next(node["content"] for node in graph.json()["nodes"] if node["id"] == rid)
                    for rid in rows[0].ordered_node_ids
                ]
            return ranks, ordered_contents, resolved_order

    ranks_ab, order_ab, resolved_ab = await run(["a", "b"])
    ranks_ba, order_ba, resolved_ba = await run(["b", "a"])
    assert ranks_ab == {"Branch A": 0, "Branch B": 1}
    assert ranks_ba == ranks_ab
    assert order_ab == order_ba == ["Branch A", "Branch B"]
    assert resolved_ab == resolved_ba == ["Branch A", "Branch B"]


@pytest.mark.asyncio
async def test_conflicting_same_node_id_picks_deterministic_winner_and_keeps_loser() -> None:
    async def run(arrival: list[str]) -> tuple[str, dict, dict]:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await register(client)
            wid, root_id = await create_root(client)
            node_id = f"node_shared_{uuid.uuid4().hex[:10]}"
            specs = {
                "a": {
                    "content": "Alpha answer", "actor_id": "alice", "clock": 3,
                    "op_id": "op-win-a",
                },
                "b": {
                    "content": "Beta answer", "actor_id": "bob", "clock": 4,
                    "op_id": "op-win-b",
                },
            }
            responses = []
            for label in arrival:
                resp = await create_branch(client, wid, root_id, node_id=node_id, **specs[label])
                assert resp.status_code == 201
                responses.append(resp.json())
            graph = await client.get(f"/api/v1/workspaces/{wid}/graph?root_id={root_id}")
            node = next(n for n in graph.json()["nodes"] if n["id"] == node_id)
            return node["content"], node["metadata"]["branchMerge"], {"resp": responses[-1]}

    content_ab, meta_ab, _ = await run(["a", "b"])
    content_ba, meta_ba, _ = await run(["b", "a"])
    assert content_ab == content_ba == "Beta answer"
    assert meta_ab["actorId"] == meta_ba["actorId"] == "bob"
    assert meta_ab["opId"] == meta_ba["opId"]
    # Reversed arrival retains identical loser provenance in canonical order.
    assert meta_ab["mergedFrom"] == meta_ba["mergedFrom"]
    assert [v["content"] for v in meta_ab["mergedFrom"]] == ["Alpha answer"]
    assert meta_ab["mergedFrom"][0]["actorId"] == "alice"


@pytest.mark.asyncio
async def test_idempotent_retry_returns_existing_resolution_without_duplicates() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, root_id = await create_root(client)
        suffix = uuid.uuid4().hex[:8]
        node_id = f"node_retry_{suffix}"
        first = await create_branch(
            client, wid, root_id, node_id=node_id, content="First",
            actor_id="alice", clock=1, op_id=f"op-retry-{suffix}",
        )
        assert first.status_code == 201
        retry = await create_branch(
            client, wid, root_id, node_id=node_id, content="Changed on retry",
            actor_id="alice", clock=1, op_id=f"op-retry-{suffix}",
        )
        assert retry.status_code == 201
        assert retry.json()["content"] == "First"
        metadata = retry.json()["metadata"]["branchMerge"]
        assert metadata["mergedFrom"] == []
        async with get_session_factory()() as db:
            rows = list(
                (
                    await db.scalars(
                        select(BranchMergeResolution).where(
                            BranchMergeResolution.workspace_id == wid,
                            BranchMergeResolution.parent_node_id == root_id,
                        )
                    )
                ).all()
            )
            assert len(rows) == 1
            assert rows[0].merge_key == node_id
            assert rows[0].rank == 0


@pytest.mark.asyncio
async def test_single_user_node_creation_keeps_existing_metadata_shape() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, root_id = await create_root(client)
        node_id = f"node_solo_{uuid.uuid4().hex[:8]}"
        resp = await client.post(
            f"/api/v1/workspaces/{wid}/nodes",
            json={
                "id": node_id, "parentId": root_id, "role": "assistant",
                "content": "Solo", "metadata": {"source": "manual"},
            },
        )
        assert resp.status_code == 201
        assert resp.json()["metadata"] == {"source": "manual"}
        assert "branchMerge" not in resp.json()["metadata"]
        async with get_session_factory()() as db:
            rows = list(
                (
                    await db.scalars(
                        select(BranchMergeResolution).where(
                            BranchMergeResolution.workspace_id == wid,
                            BranchMergeResolution.parent_node_id == root_id,
                        )
                    )
                ).all()
            )
            assert rows == []
