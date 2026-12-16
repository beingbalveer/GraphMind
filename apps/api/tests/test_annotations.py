"""BD-115: personal node annotations CRUD, ownership isolation, and cascades."""

import uuid

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.annotation import NodeAnnotationModel
from models.user import WorkspaceMember
from sqlalchemy import func, select


def unique_email(prefix: str = "ann") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str = "ann") -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email(prefix),
            "password": "Password123456!",
            "fullName": "Annotations User",
        },
    )
    assert resp.status_code in (200, 201)
    return str(resp.json()["user"]["id"])


async def _create_workspace(client: AsyncClient, name: str = "Annotations Workspace") -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201
    return str(resp.json()["id"])


async def _create_node(
    client: AsyncClient,
    workspace_id: str,
    *,
    role: str = "assistant",
    content: str = "WAL guarantees durability in PostgreSQL.",
    parent_id: str | None = None,
) -> str:
    payload: dict[str, object] = {"role": role, "content": content}
    if parent_id is not None:
        payload["parentId"] = parent_id
    resp = await client.post(f"/api/v1/workspaces/{workspace_id}/nodes", json=payload)
    assert resp.status_code == 201
    return str(resp.json()["id"])


@pytest.mark.asyncio
async def test_annotation_lifecycle_all_types() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "lifecycle")
        workspace_id = await _create_workspace(client)
        node_id = await _create_node(client, workspace_id)

        created_ids: list[str] = []
        for annotation_type, content in (
            ("note", "  WAL writes redo records before data pages  "),
            ("insight", "This is like a journal before editing a document."),
            ("confusion", "Why does checkpoint frequency matter?"),
            ("mastery", ""),
        ):
            resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
                json={"type": annotation_type, "content": content},
            )
            assert resp.status_code == 201, resp.text
            body = resp.json()
            assert body["workspaceId"] == workspace_id
            assert body["nodeId"] == node_id
            assert body["type"] == annotation_type
            assert body["content"] == content.strip()
            assert body["userId"]
            assert body["id"].startswith("ann_")
            assert body["createdAt"]
            assert body["updatedAt"]
            created_ids.append(body["id"])

        node_list = await client.get(
            f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations"
        )
        assert node_list.status_code == 200
        assert [item["id"] for item in node_list.json()] == created_ids

        workspace_list = await client.get(f"/api/v1/workspaces/{workspace_id}/annotations")
        assert workspace_list.status_code == 200
        assert {item["id"] for item in workspace_list.json()} == set(created_ids)

        note_id = created_ids[0]
        patch_resp = await client.patch(
            f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations/{note_id}",
            json={"content": "Updated note content", "type": "insight"},
        )
        assert patch_resp.status_code == 200
        patched = patch_resp.json()
        assert patched["content"] == "Updated note content"
        assert patched["type"] == "insight"

        delete_resp = await client.delete(
            f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations/{note_id}"
        )
        assert delete_resp.status_code == 204
        after_delete = await client.get(f"/api/v1/workspaces/{workspace_id}/annotations")
        assert [item["id"] for item in after_delete.json()] == created_ids[1:]


@pytest.mark.asyncio
async def test_annotation_validation_errors() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "validation")
        workspace_id = await _create_workspace(client)
        node_id = await _create_node(client, workspace_id)
        base = f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations"

        # Unsupported annotation type
        bad_type = await client.post(base, json={"type": "highlight", "content": "x"})
        assert bad_type.status_code == 422

        # Note/insight require non-empty content
        for annotation_type in ("note", "insight"):
            blank = await client.post(
                base, json={"type": annotation_type, "content": "   "}
            )
            assert blank.status_code == 422

        # All content is capped at 4000 characters
        too_long = await client.post(
            base, json={"type": "note", "content": "x" * 4001}
        )
        assert too_long.status_code == 422

        # PATCH requires at least one field
        create_resp = await client.post(
            base, json={"type": "note", "content": "Initial"}
        )
        assert create_resp.status_code == 201
        annotation_id = create_resp.json()["id"]
        empty_patch = await client.patch(f"{base}/{annotation_id}", json={})
        assert empty_patch.status_code == 422
        blank_patch = await client.patch(f"{base}/{annotation_id}", json={"content": "  "})
        assert blank_patch.status_code == 422

        # Node lookup 404
        missing_node = await client.get(
            f"/api/v1/workspaces/{workspace_id}/nodes/node_missing/annotations"
        )
        assert missing_node.status_code == 404
        missing_create = await client.post(
            f"/api/v1/workspaces/{workspace_id}/nodes/node_missing/annotations",
            json={"type": "note", "content": "x"},
        )
        assert missing_create.status_code == 404


@pytest.mark.asyncio
async def test_annotation_privacy_and_workspace_authorization() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as user_a:
        await _register(user_a, "iso_a")
        workspace_id = await _create_workspace(user_a, "Private Annotations")
        node_id = await _create_node(user_a, workspace_id)
        create_resp = await user_a.post(
            f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
            json={"type": "note", "content": "Only A should see this"},
        )
        assert create_resp.status_code == 201
        annotation_a_id = create_resp.json()["id"]

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as user_b:
            user_b_id = await _register(user_b, "iso_b")

            # Non-member cannot read or write annotations.
            assert (
                await user_b.get(f"/api/v1/workspaces/{workspace_id}/annotations")
            ).status_code == 404
            assert (
                await user_b.post(
                    f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
                    json={"type": "note", "content": "intrusion"},
                )
            ).status_code == 404

            # Make B an editor member of A's workspace.
            session_factory = get_session_factory()
            async with session_factory() as session:
                session.add(
                    WorkspaceMember(
                        workspace_id=workspace_id,
                        user_id=user_b_id,
                        role="editor",
                    )
                )
                await session.commit()

            # B can read the workspace but never sees A's annotations.
            list_b = await user_b.get(f"/api/v1/workspaces/{workspace_id}/annotations")
            assert list_b.status_code == 200
            assert list_b.json() == []
            node_list_b = await user_b.get(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations"
            )
            assert node_list_b.status_code == 200
            assert node_list_b.json() == []

            # B cannot mutate or delete A's annotation by ID.
            patch_b = await user_b.patch(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations/{annotation_a_id}",
                json={"content": "hijacked"},
            )
            assert patch_b.status_code == 404
            delete_b = await user_b.delete(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations/{annotation_a_id}"
            )
            assert delete_b.status_code == 404

            # B's own annotation is isolated from A.
            create_b = await user_b.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
                json={"type": "confusion", "content": "B is unsure"},
            )
            assert create_b.status_code == 201
            list_a = await user_a.get(f"/api/v1/workspaces/{workspace_id}/annotations")
            assert [item["id"] for item in list_a.json()] == [annotation_a_id]

            # Promote B to viewer: reads allowed, writes forbidden.
            async with session_factory() as session:
                member = (
                    await session.execute(
                        select(WorkspaceMember).where(
                            WorkspaceMember.workspace_id == workspace_id,
                            WorkspaceMember.user_id == user_b_id,
                        )
                    )
                ).scalar_one()
                member.role = "viewer"
                await session.commit()
            assert (
                await user_b.get(f"/api/v1/workspaces/{workspace_id}/annotations")
            ).status_code == 200
            assert (
                await user_b.post(
                    f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
                    json={"type": "note", "content": "viewer write"},
                )
            ).status_code == 403


@pytest.mark.asyncio
async def test_annotations_cascade_on_node_and_workspace_delete() -> None:
    session_factory = get_session_factory()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "cascade")
        workspace_id = await _create_workspace(client, "Cascade Annotations")
        node_a = await _create_node(client, workspace_id, content="Node A")
        node_b = await _create_node(client, workspace_id, content="Node B")
        for node_id in (node_a, node_b):
            resp = await client.post(
                f"/api/v1/workspaces/{workspace_id}/nodes/{node_id}/annotations",
                json={"type": "note", "content": f"note for {node_id}"},
            )
            assert resp.status_code == 201

        delete_node = await client.delete(
            f"/api/v1/workspaces/{workspace_id}/nodes/{node_a}"
        )
        assert delete_node.status_code == 204
        async with session_factory() as session:
            remaining = (
                await session.execute(
                    select(func.count())
                    .select_from(NodeAnnotationModel)
                    .where(NodeAnnotationModel.workspace_id == workspace_id)
                )
            ).scalar_one()
        assert remaining == 1

        delete_workspace = await client.delete(f"/api/v1/workspaces/{workspace_id}")
        assert delete_workspace.status_code == 204
        async with session_factory() as session:
            remaining = (
                await session.execute(
                    select(func.count())
                    .select_from(NodeAnnotationModel)
                    .where(NodeAnnotationModel.workspace_id == workspace_id)
                )
            ).scalar_one()
        assert remaining == 0
