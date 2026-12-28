import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.collaboration import BranchMergeResolution
from models.user import WorkspaceMember
from sqlalchemy import select


@pytest.fixture(autouse=True)
def no_provider_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "services.semantic_service.SemanticService.compute_and_save_node_embedding",
        AsyncMock(),
    )


async def new_client() -> tuple[AsyncClient, str]:
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": f"merge_{uuid.uuid4().hex}@example.com", "password": "MergeTest123!"},
    )
    assert response.status_code == 201
    return client, response.json()["user"]["id"]


async def add_member(wid: str, user_id: str, role: str = "editor") -> None:
    async with get_session_factory()() as db:
        db.add(WorkspaceMember(workspace_id=wid, user_id=user_id, role=role))
        await db.commit()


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
    actor_id: str | None,
    clock: int,
    op_id: str,
):
    collaboration: dict[str, object] = {"clock": clock, "opId": op_id}
    if actor_id is not None:
        collaboration["actorId"] = actor_id
    return await client.post(
        f"/api/v1/workspaces/{wid}/nodes",
        json={
            "id": node_id,
            "parentId": root_id,
            "role": "assistant",
            "content": content,
            "collaboration": collaboration,
        },
    )


async def resolution_rows(wid: str, root_id: str) -> list[BranchMergeResolution]:
    async with get_session_factory()() as db:
        return list(
            (
                await db.scalars(
                    select(BranchMergeResolution)
                    .where(
                        BranchMergeResolution.workspace_id == wid,
                        BranchMergeResolution.parent_node_id == root_id,
                    )
                    .order_by(BranchMergeResolution.rank)
                )
            ).all()
        )


@pytest.mark.asyncio
async def test_concurrent_sibling_branches_preserve_both_in_deterministic_order() -> None:
    owner, owner_id = await new_client()
    editor, editor_id = await new_client()
    try:

        async def run(arrival: list[str]) -> tuple[dict[str, int], list[str], list[str], dict]:
            wid, root_id = await create_root(owner)
            await add_member(wid, editor_id, "editor")
            suffix = uuid.uuid4().hex[:8]
            ids = {"a": f"node_a_{suffix}", "b": f"node_b_{suffix}"}
            specs = {
                "a": {
                    "client": owner,
                    "authenticated_id": owner_id,
                    "content": "Branch A",
                    "actor_id": "spoofed-alice",
                    "clock": 1,
                    "op_id": f"op-a-{suffix}",
                },
                "b": {
                    "client": editor,
                    "authenticated_id": editor_id,
                    "content": "Branch B",
                    "actor_id": "spoofed-bob",
                    "clock": 2,
                    "op_id": f"op-b-{suffix}",
                },
            }
            for label in arrival:
                spec = specs[label]
                resp = await create_branch(
                    spec["client"],
                    wid,
                    root_id,
                    node_id=ids[label],
                    content=spec["content"],
                    actor_id=spec["actor_id"],
                    clock=spec["clock"],
                    op_id=spec["op_id"],
                )
                assert resp.status_code == 201
                branch_merge = resp.json()["metadata"]["branchMerge"]
                assert branch_merge["actorId"] == spec["authenticated_id"]
                assert branch_merge["authorId"] == spec["authenticated_id"]
            graph = await owner.get(f"/api/v1/workspaces/{wid}/graph?root_id={root_id}")
            assert graph.status_code == 200
            children = [
                node for node in graph.json()["nodes"] if node["parentId"] == root_id
            ]
            ordered_contents = [node["content"] for node in children]
            ranks = {node["content"]: node["metadata"]["branchMerge"]["rank"] for node in children}
            rows = await resolution_rows(wid, root_id)
            assert len(rows) == 2
            assert rows[0].ordered_node_ids == rows[1].ordered_node_ids
            resolved_order = [
                next(node["content"] for node in graph.json()["nodes"] if node["id"] == rid)
                for rid in rows[0].ordered_node_ids
            ]
            provenance = {
                row.rank: (
                    row.provenance["actorId"],
                    row.provenance["authorId"],
                )
                for row in rows
            }
            return ranks, ordered_contents, resolved_order, provenance

        ranks_ab, order_ab, resolved_ab, prov_ab = await run(["a", "b"])
        ranks_ba, order_ba, resolved_ba, prov_ba = await run(["b", "a"])
        assert ranks_ab == {"Branch A": 0, "Branch B": 1}
        assert ranks_ba == ranks_ab
        assert order_ab == order_ba == ["Branch A", "Branch B"]
        assert resolved_ab == resolved_ba == ["Branch A", "Branch B"]
        assert prov_ab == prov_ba == {
            0: (owner_id, owner_id),
            1: (editor_id, editor_id),
        }
    finally:
        await owner.aclose()
        await editor.aclose()


@pytest.mark.asyncio
async def test_truly_concurrent_sibling_creation_serializes_ranks_and_resolution_rows() -> None:
    owner, owner_id = await new_client()
    editor, editor_id = await new_client()
    try:
        wid, root_id = await create_root(owner)
        await add_member(wid, editor_id, "editor")
        suffix = uuid.uuid4().hex[:8]
        node_a = f"node_a_{suffix}"
        node_b = f"node_b_{suffix}"
        resp_a, resp_b = await asyncio.gather(
            create_branch(
                owner,
                wid,
                root_id,
                node_id=node_a,
                content="Concurrent A",
                actor_id="spoofed-a",
                clock=1,
                op_id=f"op-a-{suffix}",
            ),
            create_branch(
                editor,
                wid,
                root_id,
                node_id=node_b,
                content="Concurrent B",
                actor_id="spoofed-b",
                clock=2,
                op_id=f"op-b-{suffix}",
            ),
        )
        assert resp_a.status_code == 201
        assert resp_b.status_code == 201
        graph = await owner.get(f"/api/v1/workspaces/{wid}/graph?root_id={root_id}")
        assert graph.status_code == 200
        children = [
            node for node in graph.json()["nodes"] if node["parentId"] == root_id
        ]
        by_content = {node["content"]: node for node in children}
        assert by_content["Concurrent A"]["metadata"]["branchMerge"]["rank"] == 0
        assert by_content["Concurrent B"]["metadata"]["branchMerge"]["rank"] == 1
        rows = await resolution_rows(wid, root_id)
        assert len(rows) == 2
        assert sorted(row.rank for row in rows) == [0, 1]
        expected_order = [node_a, node_b]
        assert all(row.ordered_node_ids == expected_order for row in rows)
        assert {row.merge_key for row in rows} == {node_a, node_b}
        assert rows[0].provenance["actorId"] == owner_id
        assert rows[1].provenance["actorId"] == editor_id
    finally:
        await owner.aclose()
        await editor.aclose()


@pytest.mark.asyncio
async def test_conflicting_same_node_id_picks_deterministic_winner_and_keeps_loser() -> None:
    owner, owner_id = await new_client()
    editor, editor_id = await new_client()
    try:

        async def run(arrival: list[str]) -> tuple[str, dict, dict]:
            wid, root_id = await create_root(owner)
            await add_member(wid, editor_id, "editor")
            node_id = f"node_shared_{uuid.uuid4().hex[:10]}"
            specs = {
                "a": {
                    "client": owner,
                    "content": "Alpha answer",
                    "actor_id": "spoofed-alice",
                    "clock": 3,
                    "op_id": "op-win-a",
                },
                "b": {
                    "client": editor,
                    "content": "Beta answer",
                    "actor_id": "spoofed-bob",
                    "clock": 4,
                    "op_id": "op-win-b",
                },
            }
            for label in arrival:
                spec = specs[label]
                resp = await create_branch(
                    spec["client"],
                    wid,
                    root_id,
                    node_id=node_id,
                    content=spec["content"],
                    actor_id=spec["actor_id"],
                    clock=spec["clock"],
                    op_id=spec["op_id"],
                )
                assert resp.status_code == 201
            graph = await owner.get(f"/api/v1/workspaces/{wid}/graph?root_id={root_id}")
            node = next(n for n in graph.json()["nodes"] if n["id"] == node_id)
            return node["content"], node["metadata"]["branchMerge"], {"wid": wid}

        content_ab, meta_ab, _ = await run(["a", "b"])
        content_ba, meta_ba, _ = await run(["b", "a"])
        assert content_ab == content_ba == "Beta answer"
        assert meta_ab["actorId"] == meta_ba["actorId"] == editor_id
        assert meta_ab["authorId"] == meta_ba["authorId"] == editor_id
        assert meta_ab["opId"] == meta_ba["opId"] == "op-win-b"
        # Reversed arrival retains identical loser provenance in canonical order.
        assert meta_ab["mergedFrom"] == meta_ba["mergedFrom"]
        assert [v["content"] for v in meta_ab["mergedFrom"]] == ["Alpha answer"]
        assert meta_ab["mergedFrom"][0]["actorId"] == owner_id
    finally:
        await owner.aclose()
        await editor.aclose()


@pytest.mark.asyncio
async def test_legacy_node_overwrite_retains_original_content_as_losing_variant() -> None:
    owner, owner_id = await new_client()
    try:
        wid, root_id = await create_root(owner)
        node_id = f"node_legacy_{uuid.uuid4().hex[:8]}"
        original = await owner.post(
            f"/api/v1/workspaces/{wid}/nodes",
            json={
                "id": node_id,
                "parentId": root_id,
                "role": "assistant",
                "content": "Original offline content",
                "metadata": {"source": "manual"},
            },
        )
        assert original.status_code == 201
        assert "branchMerge" not in original.json()["metadata"]

        collaborative = await create_branch(
            owner,
            wid,
            root_id,
            node_id=node_id,
            content="Collaborative update",
            actor_id="spoofed-legacy",
            clock=1,
            op_id=f"op-legacy-{uuid.uuid4().hex[:8]}",
        )
        assert collaborative.status_code == 201
        body = collaborative.json()
        assert body["content"] == "Collaborative update"
        assert body["metadata"]["source"] == "manual"
        branch_merge = body["metadata"]["branchMerge"]
        assert branch_merge["actorId"] == owner_id
        assert branch_merge["authorId"] == owner_id
        assert any(
            variant["content"] == "Original offline content"
            for variant in branch_merge["mergedFrom"]
        )
        assert [variant["content"] for variant in branch_merge["mergedFrom"]] == [
            "Original offline content"
        ]
    finally:
        await owner.aclose()


@pytest.mark.asyncio
async def test_branch_provenance_cannot_be_spoofed_by_workspace_editor() -> None:
    owner, owner_id = await new_client()
    editor, editor_id = await new_client()
    try:
        wid, root_id = await create_root(owner)
        await add_member(wid, editor_id, "editor")
        node_id = f"node_spoof_{uuid.uuid4().hex[:8]}"
        response = await create_branch(
            editor,
            wid,
            root_id,
            node_id=node_id,
            content="Editor branch",
            actor_id=owner_id,
            clock=1,
            op_id=f"op-spoof-{uuid.uuid4().hex[:8]}",
        )
        assert response.status_code == 201
        branch_merge = response.json()["metadata"]["branchMerge"]
        assert branch_merge["actorId"] == editor_id
        assert branch_merge["authorId"] == editor_id
        assert branch_merge["actorId"] != owner_id
        rows = await resolution_rows(wid, root_id)
        assert len(rows) == 1
        assert rows[0].provenance["actorId"] == editor_id
        assert rows[0].provenance["authorId"] == editor_id
    finally:
        await owner.aclose()
        await editor.aclose()


@pytest.mark.asyncio
async def test_idempotent_retry_returns_existing_resolution_without_duplicates() -> None:
    owner, owner_id = await new_client()
    try:
        wid, root_id = await create_root(owner)
        suffix = uuid.uuid4().hex[:8]
        node_id = f"node_retry_{suffix}"
        first = await create_branch(
            owner,
            wid,
            root_id,
            node_id=node_id,
            content="First",
            actor_id="alice",
            clock=1,
            op_id=f"op-retry-{suffix}",
        )
        assert first.status_code == 201
        assert first.json()["metadata"]["branchMerge"]["actorId"] == owner_id
        retry = await create_branch(
            owner,
            wid,
            root_id,
            node_id=node_id,
            content="Changed on retry",
            actor_id="alice",
            clock=1,
            op_id=f"op-retry-{suffix}",
        )
        assert retry.status_code == 201
        assert retry.json()["content"] == "First"
        metadata = retry.json()["metadata"]["branchMerge"]
        assert metadata["mergedFrom"] == []
        rows = await resolution_rows(wid, root_id)
        assert len(rows) == 1
        assert rows[0].merge_key == node_id
        assert rows[0].rank == 0
    finally:
        await owner.aclose()


@pytest.mark.asyncio
async def test_single_user_node_creation_keeps_existing_metadata_shape() -> None:
    owner, _owner_id = await new_client()
    try:
        wid, root_id = await create_root(owner)
        node_id = f"node_solo_{uuid.uuid4().hex[:8]}"
        resp = await owner.post(
            f"/api/v1/workspaces/{wid}/nodes",
            json={
                "id": node_id,
                "parentId": root_id,
                "role": "assistant",
                "content": "Solo",
                "metadata": {"source": "manual"},
            },
        )
        assert resp.status_code == 201
        assert resp.json()["metadata"] == {"source": "manual"}
        assert "branchMerge" not in resp.json()["metadata"]
        rows = await resolution_rows(wid, root_id)
        assert rows == []
    finally:
        await owner.aclose()
