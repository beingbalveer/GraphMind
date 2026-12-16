import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import WorkspaceMember

LAYOUT = {
    "version": "spine-v1", "positions": {"segment:a": {"x": 12, "y": 24}},
    "viewport": {"x": 0, "y": 10, "zoom": 0.8}, "topologyKey": "a",
    "collapsedNodeIds": [], "focusMode": False, "focusNodeId": None,
}


@pytest.fixture(autouse=True)
def no_provider_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.semantic_service.SemanticService.compute_and_save_node_embedding", AsyncMock())


async def register(client: AsyncClient) -> str:
    response = await client.post("/api/v1/auth/register", json={
        "email": f"canvas_{uuid.uuid4().hex}@example.com", "password": "CanvasTest123!",
    })
    assert response.status_code == 201
    return response.json()["user"]["id"]


async def create_chat(client: AsyncClient) -> tuple[str, str]:
    ws = await client.post("/api/v1/workspaces", json={"name": "Canvas test"})
    assert ws.status_code == 201
    wid = ws.json()["id"]
    node = await client.post(f"/api/v1/workspaces/{wid}/nodes", json={
        "id": f"node_{uuid.uuid4().hex[:12]}", "role": "user", "content": "Hello",
    })
    assert node.status_code == 201
    return wid, node.json()["id"]


def endpoint(wid: str, cid: str) -> str:
    return f"/api/v1/workspaces/{wid}/chats/{cid}/canvas-layout"


@pytest.mark.asyncio
async def test_canvas_create_revision_conflict_and_kind_isolation() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, cid = await create_chat(client)
        url = endpoint(wid, cid)
        missing = await client.get(url)
        assert missing.status_code == 200
        assert missing.json() == {"layout": None, "revision": 0}
        saved = await client.put(url, json={"baseRevision": 0, "layout": LAYOUT})
        assert saved.status_code == 200
        assert saved.json() == {"layout": LAYOUT, "revision": 1}
        stale = await client.put(url, json={"baseRevision": 0, "layout": {**LAYOUT, "positions": {}}})
        assert stale.status_code == 409
        assert (await client.get(url)).json() == saved.json()
        assert (await client.get(url + "?kind=curriculum")).json()["revision"] == 0
        updated = await client.put(url, json={"baseRevision": 1, "layout": LAYOUT})
        assert updated.json()["revision"] == 2


@pytest.mark.asyncio
async def test_canvas_scopes_chat_root_and_membership() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        await register(owner)
        wid, cid = await create_chat(owner)
        other_wid, other_cid = await create_chat(owner)
        assert (await owner.get(endpoint(wid, other_cid))).status_code == 404
        child = await owner.post(f"/api/v1/workspaces/{wid}/nodes", json={
            "id": f"node_{uuid.uuid4().hex[:12]}", "parentId": cid,
            "role": "assistant", "content": "Reply",
        })
        assert (await owner.get(endpoint(wid, child.json()["id"]))).status_code == 404
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as viewer:
            uid = await register(viewer)
            assert (await viewer.get(endpoint(wid, cid))).status_code == 404
            async with get_session_factory()() as db:
                db.add(WorkspaceMember(workspace_id=wid, user_id=uid, role="viewer"))
                await db.commit()
            assert (await viewer.get(endpoint(wid, cid))).status_code == 200
            assert (await viewer.put(endpoint(wid, cid), json={"baseRevision": 0, "layout": LAYOUT})).status_code == 403
        assert other_wid != wid


@pytest.mark.asyncio
async def test_canvas_validation_and_concurrent_first_write() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, cid = await create_chat(client)
        url = endpoint(wid, cid)
        for invalid in [
            {**LAYOUT, "viewport": {"x": 0, "y": 0, "zoom": 0}},
            {**LAYOUT, "positions": {str(i): {"x": 0, "y": 0} for i in range(20001)}},
        ]:
            assert (await client.put(url, json={"baseRevision": 0, "layout": invalid})).status_code == 422
        assert (await client.get(url)).json()["revision"] == 0
        results = await asyncio.gather(*[
            client.put(url, json={"baseRevision": 0, "layout": LAYOUT}) for _ in range(2)
        ])
        assert sorted(r.status_code for r in results) == [200, 409]
        assert (await client.get(url)).json()["revision"] == 1


@pytest.mark.asyncio
async def test_canvas_accepts_large_virtualized_layout() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, cid = await create_chat(client)
        large = {
            **LAYOUT,
            "positions": {
                f"node:{i}": {"x": (i % 100) * 320, "y": (i // 100) * 144}
                for i in range(10000)
            },
            "topologyKey": "k" * 150000,
        }
        saved = await client.put(endpoint(wid, cid), json={"baseRevision": 0, "layout": large})
        assert saved.status_code == 200
        assert saved.json()["revision"] == 1
        loaded = await client.get(endpoint(wid, cid))
        assert loaded.status_code == 200
        assert len(loaded.json()["layout"]["positions"]) == 10000
        assert len(loaded.json()["layout"]["topologyKey"]) == 150000


@pytest.mark.asyncio
async def test_canvas_persists_collapse_and_focus_view_state() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, cid = await create_chat(client)
        url = endpoint(wid, cid)
        legacy = {
            "version": "spine-v1", "positions": {"segment:a": {"x": 1, "y": 2}},
            "viewport": None, "topologyKey": "legacy",
        }
        created = await client.put(url, json={"baseRevision": 0, "layout": legacy})
        assert created.status_code == 200
        assert created.json()["layout"] == {
            **legacy, "collapsedNodeIds": [], "focusMode": False, "focusNodeId": None,
        }
        stored = await client.get(url)
        assert stored.json()["layout"] == created.json()["layout"]

        view_state = {
            **LAYOUT,
            "collapsedNodeIds": ["segment:b", "segment:a", "segment:a"],
            "focusMode": True,
            "focusNodeId": "segment:a",
        }
        saved = await client.put(url, json={"baseRevision": 1, "layout": view_state})
        assert saved.status_code == 200
        assert saved.json()["layout"]["collapsedNodeIds"] == ["segment:b", "segment:a"]
        assert saved.json()["layout"]["focusMode"] is True
        assert saved.json()["layout"]["focusNodeId"] == "segment:a"
        assert (await client.get(url)).json()["layout"] == saved.json()["layout"]

        cleared = await client.put(
            url,
            json={
                "baseRevision": 2,
                "layout": {**LAYOUT, "focusMode": False, "focusNodeId": "   "},
            },
        )
        assert cleared.status_code == 200
        assert cleared.json()["layout"]["focusMode"] is False
        assert cleared.json()["layout"]["focusNodeId"] is None


@pytest.mark.asyncio
async def test_canvas_rejects_invalid_view_state_payloads() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register(client)
        wid, cid = await create_chat(client)
        url = endpoint(wid, cid)
        invalid_layouts = [
            {**LAYOUT, "collapsedNodeIds": "not-a-list"},
            {**LAYOUT, "collapsedNodeIds": ["x" * 65]},
            {**LAYOUT, "collapsedNodeIds": [str(i) for i in range(501)]},
            {**LAYOUT, "focusMode": "yes"},
            {**LAYOUT, "focusNodeId": "x" * 65},
        ]
        for invalid in invalid_layouts:
            assert (
                await client.put(url, json={"baseRevision": 0, "layout": invalid})
            ).status_code == 422
        assert (await client.get(url)).json()["revision"] == 0
