import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import WorkspaceMember
from services import collab_service
from services.collab_hub import collab_hub
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


@pytest.fixture(autouse=True)
def no_provider_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "services.semantic_service.SemanticService.compute_and_save_node_embedding",
        AsyncMock(),
    )


@pytest.fixture(autouse=True)
def reset_hub() -> None:
    collab_hub.reset()
    yield
    collab_hub.reset()


async def register_with_token(client: AsyncClient) -> tuple[str, str]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": f"collab_{uuid.uuid4().hex}@example.com", "password": "CollabTest123!"},
    )
    assert response.status_code == 201
    return response.json()["user"]["id"], response.cookies.get("access_token") or ""


async def create_chat(client: AsyncClient) -> tuple[str, str]:
    ws = await client.post("/api/v1/workspaces", json={"name": "Collab test"})
    assert ws.status_code == 201
    wid = ws.json()["id"]
    root = await client.post(
        f"/api/v1/workspaces/{wid}/nodes",
        json={"id": f"node_{uuid.uuid4().hex[:12]}", "role": "user", "content": "Root"},
    )
    assert root.status_code == 201
    return wid, root.json()["id"]


def collab_url(wid: str, cid: str) -> str:
    return f"/api/v1/workspaces/{wid}/chats/{cid}/collaboration"


def ws_url(wid: str, cid: str, kind: str = "conversation") -> str:
    return f"/api/v1/workspaces/{wid}/chats/{cid}/collaboration/ws?kind={kind}"


def op(field: str, value, *, op_id: str, actor: str = "client", clock: int = 1, op_type: str = "set"):
    return {
        "opId": op_id, "actorId": actor, "clock": clock,
        "type": op_type, "field": field, "value": value,
    }


@pytest.mark.asyncio
async def test_collaboration_endpoints_are_gated_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        await register_with_token(owner)
        wid, cid = await create_chat(owner)
        monkeypatch.setattr(collab_service.get_settings(), "COLLABORATION_ENABLED", False)
        response = await owner.get(collab_url(wid, cid))
        assert response.status_code == 404
        token = owner.cookies.get("access_token") or ""
        with TestClient(app) as tc:
            with pytest.raises(WebSocketDisconnect):
                with tc.websocket_connect(
                    ws_url(wid, cid), headers={"Cookie": f"access_token={token}"}
                ):
                    pass


@pytest.mark.asyncio
async def test_snapshot_requires_membership_and_chat_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(collab_service.get_settings(), "COLLABORATION_ENABLED", True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        _owner_id, _token = await register_with_token(owner)
        wid, cid = await create_chat(owner)
        other_wid, other_cid = await create_chat(owner)
        snapshot = await owner.get(collab_url(wid, cid))
        assert snapshot.status_code == 200
        body = snapshot.json()
        assert body["revision"] == 0
        assert body["state"]["fields"] == {}
        assert body["role"] == "owner"
        assert (await owner.get(collab_url(wid, other_cid))).status_code == 404
        child = await owner.post(
            f"/api/v1/workspaces/{wid}/nodes",
            json={"id": f"node_{uuid.uuid4().hex[:8]}", "parentId": cid,
                  "role": "assistant", "content": "Reply"},
        )
        assert child.status_code == 201
        assert (await owner.get(collab_url(wid, child.json()["id"]))).status_code == 404

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as viewer:
            viewer_id, _ = await register_with_token(viewer)
            assert (await viewer.get(collab_url(wid, cid))).status_code == 404
            async with get_session_factory()() as db:
                db.add(WorkspaceMember(workspace_id=wid, user_id=viewer_id, role="viewer"))
                await db.commit()
            viewer_snapshot = await viewer.get(collab_url(wid, cid))
            assert viewer_snapshot.status_code == 200
            assert viewer_snapshot.json()["role"] == "viewer"

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as outsider:
            await register_with_token(outsider)
            own_wid, own_cid = await create_chat(outsider)
            assert (await outsider.get(collab_url(wid, cid))).status_code == 404
            assert (await outsider.get(collab_url(own_wid, own_cid))).status_code == 200


@pytest.mark.asyncio
async def test_concurrent_ops_converge_and_dedupe_in_persistence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(collab_service.get_settings(), "COLLABORATION_ENABLED", True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await register_with_token(client)
        wid, cid = await create_chat(client)
    from database import get_session_factory as factory

    async def apply(actor: str, ops: list[dict]):
        async with factory()() as db:
            return await collab_service.apply_ops(db, wid, cid, "conversation", actor, ops)

    results = await asyncio.gather(
        apply("alice", [op("positions.segment:r", {"x": 10, "y": 20}, op_id="c-op-a", actor="alice", clock=1)]),
        apply("bob", [op("positions.segment:r", {"x": 30, "y": 40}, op_id="c-op-b", actor="bob", clock=1)]),
    )
    assert all(len(result) == 1 for result in results)
    async with factory()() as db:
        state, revision, ops = await collab_service.get_snapshot(db, wid, cid, "conversation")
    assert revision == 2
    assert len(ops) == 2
    # Same actor/opId retry is idempotent.
    async with factory()() as db:
        duplicate = await collab_service.apply_ops(
            db, wid, cid, "conversation", "alice",
            [op("positions.segment:r", {"x": 999, "y": 999}, op_id="c-op-a", actor="alice", clock=1)],
        )
        assert duplicate == []
        state2, revision2, ops2 = await collab_service.get_snapshot(db, wid, cid, "conversation")
    assert revision2 == 2
    assert len(ops2) == 2
    assert state2 == state


@pytest.mark.asyncio
async def test_websocket_sync_presence_authorization_and_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = collab_service.get_settings()
    monkeypatch.setattr(settings, "COLLABORATION_ENABLED", True)
    monkeypatch.setattr(settings, "COLLAB_PRESENCE_TTL_SECONDS", 5.0)
    monkeypatch.setattr(settings, "COLLAB_HEARTBEAT_SECONDS", 1.0)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner_client:
        owner_id, owner_token = await register_with_token(owner_client)
        wid, cid = await create_chat(owner_client)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as editor_client:
        editor_id, editor_token = await register_with_token(editor_client)
        async with get_session_factory()() as db:
            db.add(WorkspaceMember(workspace_id=wid, user_id=editor_id, role="editor"))
            await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as viewer_client:
        viewer_id, viewer_token = await register_with_token(viewer_client)
        async with get_session_factory()() as db:
            db.add(WorkspaceMember(workspace_id=wid, user_id=viewer_id, role="viewer"))
            await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as outsider_client:
        _outsider_id, outsider_token = await register_with_token(outsider_client)
        other_wid, other_cid = await create_chat(outsider_client)

    def cookie(token: str) -> dict[str, str]:
        return {"Cookie": f"access_token={token}"}

    with TestClient(app) as tc:
        # Foreign workspace / unauthenticated connections are rejected before accept.
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(ws_url(wid, cid), headers=cookie(outsider_token)):
                pass
        with pytest.raises(WebSocketDisconnect):
            with tc.websocket_connect(ws_url(wid, cid)):
                pass

        with tc.websocket_connect(ws_url(wid, cid), headers=cookie(owner_token)) as ws_owner:
            hello_owner = ws_owner.receive_json()
            assert hello_owner["type"] == "snapshot"
            assert hello_owner["self"]["userId"] == owner_id
            assert hello_owner["role"] == "owner"
            assert hello_owner["peers"] == []

            with tc.websocket_connect(ws_url(wid, cid), headers=cookie(editor_token)) as ws_editor:
                hello_editor = ws_editor.receive_json()
                assert hello_editor["type"] == "snapshot"
                assert hello_editor["role"] == "editor"
                assert [p["userId"] for p in hello_editor["peers"]] == [owner_id]
                joined = ws_owner.receive_json()
                assert joined["type"] == "presence"
                assert joined["event"] == "join"
                assert joined["peer"]["userId"] == editor_id

                # Editor submits a CRDT op; both clients receive persisted broadcast.
                ws_editor.send_json({"type": "op", "op": op(
                    "positions.segment:r", {"x": 42, "y": 84}, op_id="ws-op-1", actor="spoofed", clock=2,
                )})
                owner_op = ws_owner.receive_json()
                editor_op = ws_editor.receive_json()
                ack = ws_editor.receive_json()
                assert owner_op["type"] == editor_op["type"] == "op"
                assert owner_op["op"]["field"] == "positions.segment:r"
                assert owner_op["op"]["actorId"] == editor_id  # server-derived, never spoofed
                assert owner_op["revision"] == editor_op["revision"] == 1
                assert ack["type"] == "ack" and ack["opIds"] == ["ws-op-1"]

                # Presence cursors/typing/focus propagate to other room members.
                ws_owner.send_json({
                    "type": "presence", "cursor": {"x": 12.5, "y": 33.5},
                    "typing": True, "focusNodeId": "node-abc",
                })
                presence = ws_editor.receive_json()
                assert presence["type"] == "presence"
                assert presence["event"] == "update"
                assert presence["peer"]["userId"] == owner_id
                assert presence["peer"]["cursor"] == {"x": 12.5, "y": 33.5}
                assert presence["peer"]["typing"] is True
                assert presence["peer"]["focusNodeId"] == "node-abc"

                # Viewers can subscribe and see snapshot/presence but cannot mutate.
                with tc.websocket_connect(ws_url(wid, cid), headers=cookie(viewer_token)) as ws_viewer:
                    hello_viewer = ws_viewer.receive_json()
                    assert hello_viewer["role"] == "viewer"
                    assert hello_viewer["revision"] == 1
                    assert hello_viewer["state"]["fields"]["positions.segment:r"]["value"] == {
                        "x": 42, "y": 84,
                    }
                    viewer_join_owner = ws_owner.receive_json()
                    viewer_join_editor = ws_editor.receive_json()
                    assert viewer_join_owner["peer"]["userId"] == viewer_id
                    assert viewer_join_editor["peer"]["userId"] == viewer_id

                    ws_viewer.send_json({"type": "op", "op": op(
                        "positions.segment:r", {"x": 0, "y": 0},
                        op_id="viewer-op", actor="viewer", clock=99,
                    )})
                    forbidden = ws_viewer.receive_json()
                    assert forbidden["type"] == "error"
                    assert forbidden["code"] == "forbidden"
                # Graceful viewer disconnect cleans presence and broadcasts leave.
                leave_viewer_owner = ws_owner.receive_json()
                leave_viewer_editor = ws_editor.receive_json()
                assert leave_viewer_owner["type"] == "presence"
                assert leave_viewer_owner["event"] == "leave"
                assert leave_viewer_owner["peer"]["userId"] == viewer_id
                assert leave_viewer_editor["peer"]["userId"] == viewer_id

            # Editor disconnect propagates leave to remaining owner.
            leave_editor = ws_owner.receive_json()
            assert leave_editor["type"] == "presence"
            assert leave_editor["event"] == "leave"
            assert leave_editor["peer"]["userId"] == editor_id

            # Reconnect/resync restores latest persisted state and active peers.
            with tc.websocket_connect(ws_url(wid, cid), headers=cookie(editor_token)) as ws_resync:
                resync = ws_resync.receive_json()
                assert resync["type"] == "snapshot"
                assert resync["revision"] == 1
                assert resync["state"]["fields"]["positions.segment:r"]["value"] == {
                    "x": 42, "y": 84,
                }
                assert resync["peers"][0]["userId"] == owner_id

                # Cross-workspace room isolation: other workspace op never reaches this room.
                with tc.websocket_connect(
                    ws_url(other_wid, other_cid), headers=cookie(outsider_token)
                ) as ws_other:
                    other_hello = ws_other.receive_json()
                    assert other_hello["type"] == "snapshot"
                    assert other_hello["revision"] == 0
                    ws_other.send_json({"type": "op", "op": op(
                        "positions.segment:isolated", {"x": 1, "y": 1},
                        op_id="other-room-op", actor="outsider", clock=1,
                    )})
                    assert ws_other.receive_json()["type"] == "op"
                    ack_other = ws_other.receive_json()
                    assert ack_other["type"] == "ack"
                    # owner still only sees room state from workspace one
                # After ws_other closes, ws_owner receives its own room's join/leave only.
                join_resync = ws_owner.receive_json()
                assert join_resync["event"] == "join"
                assert join_resync["peer"]["userId"] == editor_id


@pytest.mark.asyncio
async def test_presence_ttl_expiry_closes_idle_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = collab_service.get_settings()
    monkeypatch.setattr(settings, "COLLABORATION_ENABLED", True)
    monkeypatch.setattr(settings, "COLLAB_PRESENCE_TTL_SECONDS", 0.15)
    monkeypatch.setattr(settings, "COLLAB_HEARTBEAT_SECONDS", 0.05)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _uid, token = await register_with_token(client)
        wid, cid = await create_chat(client)
    with TestClient(app) as tc:
        with tc.websocket_connect(ws_url(wid, cid), headers={"Cookie": f"access_token={token}"}) as ws:
            assert ws.receive_json()["type"] == "snapshot"
            await asyncio.sleep(0.45)
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        # Room has no stale peers after missed-heartbeat expiry.
        assert collab_hub.room_size((wid, cid, "conversation")) == 0
        with tc.websocket_connect(ws_url(wid, cid), headers={"Cookie": f"access_token={token}"}) as ws2:
            assert ws2.receive_json()["peers"] == []


@pytest.mark.asyncio
async def test_ws_validation_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = collab_service.get_settings()
    monkeypatch.setattr(settings, "COLLABORATION_ENABLED", True)
    monkeypatch.setattr(settings, "COLLAB_PRESENCE_TTL_SECONDS", 5.0)
    monkeypatch.setattr(settings, "COLLAB_HEARTBEAT_SECONDS", 1.0)
    monkeypatch.setattr(settings, "COLLAB_MAX_OP_BYTES", 512)
    monkeypatch.setattr(settings, "COLLAB_MAX_OPS_PER_FRAME", 2)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        _uid, token = await register_with_token(client)
        wid, cid = await create_chat(client)
    with TestClient(app) as tc:
        with tc.websocket_connect(ws_url(wid, cid), headers={"Cookie": f"access_token={token}"}) as ws:
            assert ws.receive_json()["type"] == "snapshot"
            ws.send_json({"type": "ping"})
            assert ws.receive_json()["type"] == "pong"
            ws.send_text("not json")
            assert ws.receive_json()["code"] == "invalid_json"
            ws.send_json({"type": "ops", "ops": [
                op("f1", 1, op_id="too-1"), op("f2", 2, op_id="too-2"), op("f3", 3, op_id="too-3")
            ]})
            assert ws.receive_json()["code"] == "too_many_ops"
            ws.send_json({"type": "op", "op": op(
                "f", "x" * 600, op_id="too-big"
            )})
            assert ws.receive_json()["code"] == "op_too_large"


@pytest.mark.asyncio
async def test_presence_traffic_does_not_consume_op_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = collab_service.get_settings()
    monkeypatch.setattr(settings, "COLLABORATION_ENABLED", True)
    monkeypatch.setattr(settings, "COLLAB_PRESENCE_TTL_SECONDS", 5.0)
    monkeypatch.setattr(settings, "COLLAB_HEARTBEAT_SECONDS", 1.0)
    monkeypatch.setattr(settings, "COLLAB_RATE_LIMIT_PER_MINUTE", 1)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner_id, token = await register_with_token(client)
        wid, cid = await create_chat(client)
    with TestClient(app) as tc:
        with tc.websocket_connect(
            ws_url(wid, cid), headers={"Cookie": f"access_token={token}"}
        ) as ws:
            assert ws.receive_json()["type"] == "snapshot"
            for index in range(10):
                ws.send_json({
                    "type": "presence",
                    "cursor": {"x": float(index), "y": float(index)},
                })
            ws.send_json({"type": "op", "op": op(
                "positions.segment:r", {"x": 1, "y": 2},
                op_id="after-presence-op", actor="ignored", clock=1,
            )})
            applied = ws.receive_json()
            ack = ws.receive_json()
            assert applied["type"] == "op"
            assert applied["op"]["actorId"] == owner_id
            assert ack["type"] == "ack"
            assert ack["opIds"] == ["after-presence-op"]

            # Operation frames still have their own cap.
            ws.send_json({"type": "op", "op": op(
                "positions.segment:r", {"x": 3, "y": 4},
                op_id="second-op", actor="ignored", clock=2,
            )})
            limited = ws.receive_json()
            assert limited["type"] == "error"
            assert limited["code"] == "rate_limited"
