"""Role-based access control matrix, branch overrides and member management tests."""

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from ai_core import ChatRole, GenerationResult, StreamChunk
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardModel
from models.rbac import WorkspaceBranchRole
from models.user import User, WorkspaceMember
from models.workspace import NodeModel, Workspace
from services.auth_service import create_access_token
from services.graph_tools import (
    CreateSubnodeTool,
    reset_tool_actor_user_id,
    set_tool_actor_user_id,
)
from sqlalchemy import select


def _email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"


async def _create_user(label: str) -> User:
    async with get_session_factory()() as session:
        user = User(
            id=f"usr_{uuid.uuid4().hex[:12]}",
            email=_email(label),
            full_name=label.title(),
            provider="local",
            is_active=True,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def _create_workspace(owner_id: str, name: str = "RBAC Workspace") -> Workspace:
    async with get_session_factory()() as session:
        ws = Workspace(id=f"ws_{uuid.uuid4().hex[:12]}", name=name, owner_id=owner_id)
        session.add(ws)
        await session.flush()
        session.add(
            WorkspaceMember(workspace_id=ws.id, user_id=owner_id, role="owner")
        )
        await session.commit()
        await session.refresh(ws)
        return ws


async def _add_root_node(workspace_id: str, content: str = "Root node") -> NodeModel:
    async with get_session_factory()() as session:
        node = NodeModel(
            id=f"node_{uuid.uuid4().hex[:12]}",
            workspace_id=workspace_id,
            role="user",
            content=content,
        )
        session.add(node)
        await session.commit()
        await session.refresh(node)
        return node


def _client(user_id: str) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(user_id)},
    )


async def _add_member_via_api(admin_client: AsyncClient, ws_id: str, email: str, role: str) -> dict:
    resp = await admin_client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        json={"email": email, "role": role},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


_ROADMAP_EVIDENCE = (
    "Practise contour lines by observing the boundary of an object, then compare "
    "proportions and draw simple forms from direct observation."
)


async def _create_roadmap_workspace(owner_id: str, name: str) -> tuple[str, str]:
    """Create a workspace with a persisted roadmap and return (workspace_id, topic_id)."""
    from pathlib import Path

    from schemas.curriculum import CurriculumCandidate, RoadmapRequest, SourceData
    from schemas.workspace import NodeCreate, WorkspaceCreate
    from services.roadmap.curriculum_repository import CurriculumRepository
    from services.roadmap.validation import validate_curriculum
    from services.roadmap.workload import normalize_profile
    from services.workspace_service import WorkspaceService

    fixture = Path(__file__).parent / "roadmap" / "fixtures" / "intro-curriculum.json"
    candidate = CurriculumCandidate.model_validate_json(fixture.read_text())
    for resource in candidate.resources:
        resource.evidence_excerpt = _ROADMAP_EVIDENCE
        resource.objective_index = 0
    suffix = uuid.uuid4().hex[:6]
    source_id_map = {f"s{i}": f"s{i}-{suffix}" for i in (1, 2)}
    for item in candidate.items:
        item.id = f"{item.id}-{suffix}"
    for relation in candidate.relations:
        relation.source_id = f"{relation.source_id}-{suffix}"
        relation.target_id = f"{relation.target_id}-{suffix}"
    for choice in candidate.choices:
        choice.choice_id = f"{choice.choice_id}-{suffix}"
        choice.selected_id = f"{choice.selected_id}-{suffix}"
    for weekly_session in candidate.sessions:
        weekly_session.topic_id = f"{weekly_session.topic_id}-{suffix}"
    for resource in candidate.resources:
        resource.topic_id = f"{resource.topic_id}-{suffix}"
        resource.source_id = source_id_map.get(resource.source_id, resource.source_id)
    profile = normalize_profile(
        RoadmapRequest(
            prompt="Learn beginner drawing through short practical exercises",
            hours_per_week=6,
            duration={"value": 2, "unit": "weeks"},
        )
    )
    now = datetime.now(timezone.utc)
    sources = [
        SourceData(
            id=source_id_map[f"s{i}"],
            title=f"Drawing source {i}",
            url=f"https://example.com/drawing-{i}",
            reference_id=None,
            locator="section:practice",
            verified_at=now,
            status="inspected",
            access="free",
            kind="article",
            evidence=_ROADMAP_EVIDENCE,
            provenance={"testFixture": True},
        )
        for i in (1, 2)
    ]
    async with get_session_factory()() as session:
        ws = await WorkspaceService.create_workspace(
            session, WorkspaceCreate(name=name), owner_id=owner_id
        )
        anchor = await WorkspaceService.add_node_and_edge(
            session,
            ws.id,
            NodeCreate(
                id=f"node_{uuid.uuid4().hex[:12]}",
                role="user",
                content="Roadmap anchor",
            ),
            compute_embedding=False,
        )
        await CurriculumRepository(session, reader_id=owner_id).create(
            owner_id,
            ws.id,
            anchor.id,
            profile,
            candidate,
            sources,
            validate_curriculum(candidate, profile, sources),
        )
        await session.commit()
    return ws.id, f"t1-{suffix}"


async def _open_topic_session(client: AsyncClient, workspace_id: str, topic_id: str) -> dict:
    response = await client.post(
        f"/api/v1/workspaces/{workspace_id}/roadmap/topics/{topic_id}/sessions",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"fresh": False},
    )
    assert response.status_code == 201, response.text
    return response.json()


class _FakeTutorProvider:
    async def generate(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        return GenerationResult(model_name="scripted", content="A manageable lesson")

    async def stream(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        yield StreamChunk(content="A manageable lesson")


@pytest.mark.asyncio
async def test_role_matrix_enforced_across_content_and_admin_actions() -> None:
    owner = await _create_user("owner")
    viewer = await _create_user("viewer")
    contributor = await _create_user("contributor")
    editor = await _create_user("editor")
    second_admin = await _create_user("admin")
    ws = await _create_workspace(owner.id)
    root = await _add_root_node(ws.id)

    async with _client(owner.id) as admin_client:
        members = {}
        for user, role in (
            (viewer, "viewer"),
            (contributor, "contributor"),
            (editor, "editor"),
            (second_admin, "admin"),
        ):
            members[user.id] = await _add_member_via_api(admin_client, ws.id, user.email, role)

        expected = {
            viewer.id: {"node": 403, "rename": 403, "delete_ws": 403, "members": 403},
            contributor.id: {"node": 201, "rename": 403, "delete_ws": 403, "members": 403},
            editor.id: {"node": 201, "rename": 200, "delete_ws": 403, "members": 403},
            owner.id: {"node": 201, "rename": 200, "delete_ws": None, "members": 200},
            second_admin.id: {"node": 201, "rename": 200, "delete_ws": None, "members": 200},
        }
        # Access endpoint reflects canonical role and permissions for each user.
        for user, role in (
            (owner, "admin"),
            (viewer, "viewer"),
            (contributor, "contributor"),
            (editor, "editor"),
            (second_admin, "admin"),
        ):
            async with _client(user.id) as client:
                access = await client.get(f"/api/v1/workspaces/{ws.id}/access")
                assert access.status_code == 200
                data = access.json()
                assert data["role"] == role
                assert data["workspaceId"] == ws.id
                assert data["isAdmin"] is (role == "admin")
                assert "workspace.read" in data["permissions"]
                assert ("workspace.admin" in data["permissions"]) is (role == "admin")

        for user_id, actions in expected.items():
            async with _client(user_id) as client:
                graph = await client.get(f"/api/v1/workspaces/{ws.id}/graph")
                assert graph.status_code == 200

                node_resp = await client.post(
                    f"/api/v1/workspaces/{ws.id}/nodes",
                    json={
                        "id": f"node_{uuid.uuid4().hex[:12]}",
                        "parentId": root.id,
                        "role": "user",
                        "content": f"created by {user_id}",
                    },
                )
                assert node_resp.status_code == actions["node"]

                if actions["node"] == 201:
                    created_id = node_resp.json()["id"]
                    patch_resp = await client.patch(
                        f"/api/v1/workspaces/{ws.id}/nodes/{created_id}",
                        json={"content": "edited"},
                    )
                    expected_patch = 403 if actions["rename"] == 403 and user_id == contributor.id else None
                    if expected_patch is not None:
                        # Contributors may create turns but cannot edit content structure.
                        assert patch_resp.status_code == expected_patch

                rename_resp = await client.patch(
                    f"/api/v1/workspaces/{ws.id}", json={"name": f"Renamed by {user_id}"}
                )
                assert rename_resp.status_code == actions["rename"]

                members_resp = await client.get(f"/api/v1/workspaces/{ws.id}/members")
                assert members_resp.status_code == actions["members"]

                if actions["delete_ws"] is not None:
                    delete_ws = await client.delete(f"/api/v1/workspaces/{ws.id}")
                    assert delete_ws.status_code == actions["delete_ws"]

        # Contributor cannot edit an existing node or delete a branch.
        async with _client(contributor.id) as client:
            assert (
                await client.patch(
                    f"/api/v1/workspaces/{ws.id}/nodes/{root.id}",
                    json={"content": "hijack"},
                )
            ).status_code == 403
            assert (
                await client.delete(f"/api/v1/workspaces/{ws.id}/nodes/{root.id}")
            ).status_code == 403

        # Editor can edit and delete a node.
        async with _client(editor.id) as client:
            node = await client.post(
                f"/api/v1/workspaces/{ws.id}/nodes",
                json={
                    "id": f"node_{uuid.uuid4().hex[:12]}",
                    "parentId": root.id,
                    "role": "user",
                    "content": "editor branch",
                },
            )
            assert node.status_code == 201
            node_id = node.json()["id"]
            edited = await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{node_id}",
                json={"content": "editor edited"},
            )
            assert edited.status_code == 200
            assert (
                await client.delete(f"/api/v1/workspaces/{ws.id}/nodes/{node_id}")
            ).status_code == 204

        # Member management: duplicate 409, unknown email 404, owner protection.
        dup = await admin_client.post(
            f"/api/v1/workspaces/{ws.id}/members",
            json={"email": viewer.email, "role": "viewer"},
        )
        assert dup.status_code == 409
        missing = await admin_client.post(
            f"/api/v1/workspaces/{ws.id}/members",
            json={"email": _email("ghost"), "role": "viewer"},
        )
        assert missing.status_code == 404
        owner_member = members.get(owner.id)
        if owner_member is None:
            owner_member = next(
                m
                for m in (await admin_client.get(f"/api/v1/workspaces/{ws.id}/members")).json()
                if m["userId"] == owner.id
            )
        assert owner_member["isOwner"] is True
        assert owner_member["role"] == "admin"
        demote_owner = await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/members/{owner_member['id']}",
            json={"role": "viewer"},
        )
        assert demote_owner.status_code == 409
        remove_owner = await admin_client.delete(
            f"/api/v1/workspaces/{ws.id}/members/{owner_member['id']}"
        )
        assert remove_owner.status_code == 409

        # Invalid role is rejected by schema validation.
        bad_role = await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/members/{members[viewer.id]['id']}",
            json={"role": "superuser"},
        )
        assert bad_role.status_code == 422

        # Admin can change a role and remove a member.
        promoted = await admin_client.patch(
            f"/api/v1/workspaces/{ws.id}/members/{members[viewer.id]['id']}",
            json={"role": "contributor"},
        )
        assert promoted.status_code == 200 and promoted.json()["role"] == "contributor"
        removed = await admin_client.delete(
            f"/api/v1/workspaces/{ws.id}/members/{members[second_admin.id]['id']}"
        )
        assert removed.status_code == 204

        # Owner/admin can delete the workspace at the end.
        assert (await admin_client.delete(f"/api/v1/workspaces/{ws.id}")).status_code == 204


@pytest.mark.asyncio
async def test_cross_workspace_isolation_and_member_protection() -> None:
    owner_a = await _create_user("owner_a")
    member_a = await _create_user("member_a")
    owner_b = await _create_user("owner_b")
    member_b = await _create_user("member_b")
    ws_a = await _create_workspace(owner_a.id, "Workspace A")
    ws_b = await _create_workspace(owner_b.id, "Workspace B")
    node_b = await _add_root_node(ws_b.id)

    async with _client(owner_a.id) as client_a:
        added_a = await _add_member_via_api(client_a, ws_a.id, member_a.email, "viewer")
        async with _client(owner_b.id) as client_b:
            added_b = await _add_member_via_api(client_b, ws_b.id, member_b.email, "viewer")

            # Workspace admin in A cannot see/mutate B or its members/branches.
            assert (await client_a.get(f"/api/v1/workspaces/{ws_b.id}/access")).status_code == 404
            assert (await client_a.get(f"/api/v1/workspaces/{ws_b.id}/members")).status_code == 404
            assert (
                await client_a.patch(
                    f"/api/v1/workspaces/{ws_b.id}/members/{added_b['id']}",
                    json={"role": "editor"},
                )
            ).status_code == 404
            assert (
                await client_a.put(
                    f"/api/v1/workspaces/{ws_b.id}/members/{added_b['id']}/branches/{node_b.id}",
                    json={"role": "editor"},
                )
            ).status_code == 404
            # Cross-workspace ids cannot be mixed inside A's own path either.
            assert (
                await client_a.patch(
                    f"/api/v1/workspaces/{ws_a.id}/members/{added_b['id']}",
                    json={"role": "editor"},
                )
            ).status_code == 404
            assert (
                await client_a.put(
                    f"/api/v1/workspaces/{ws_a.id}/members/{added_a['id']}/branches/{node_b.id}",
                    json={"role": "editor"},
                )
            ).status_code == 404
            # Non-admin members cannot manage members.
            async with _client(member_a.id) as member_client:
                assert (
                    await member_client.post(
                        f"/api/v1/workspaces/{ws_a.id}/members",
                        json={"email": owner_b.email, "role": "viewer"},
                    )
                ).status_code == 403
                assert (
                    await member_client.get(f"/api/v1/workspaces/{ws_a.id}/members")
                ).status_code == 403


@pytest.mark.asyncio
async def test_branch_overrides_scope_permissions_and_never_grant_admin() -> None:
    owner = await _create_user("branch_owner")
    scoped_editor = await _create_user("branch_editor")
    restricted_editor = await _create_user("restricted_editor")
    ws = await _create_workspace(owner.id)
    root = await _add_root_node(ws.id, "Root")
    branch = await _add_root_node(ws.id, "Branch")
    branch.parent_id = root.id
    grandchild = await _add_root_node(ws.id, "Grandchild")
    grandchild.parent_id = branch.id
    sibling = await _add_root_node(ws.id, "Sibling")
    sibling.parent_id = root.id
    async with get_session_factory()() as session:
        b = await session.get(NodeModel, branch.id)
        g = await session.get(NodeModel, grandchild.id)
        s = await session.get(NodeModel, sibling.id)
        assert b and g and s
        b.parent_id = root.id
        g.parent_id = branch.id
        s.parent_id = root.id
        await session.commit()

    async with _client(owner.id) as admin_client:
        scoped_member = await _add_member_via_api(
            admin_client, ws.id, scoped_editor.email, "viewer"
        )
        restricted_member = await _add_member_via_api(
            admin_client, ws.id, restricted_editor.email, "editor"
        )

        # Branch override cannot be admin.
        bad_override = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{scoped_member['id']}/branches/{branch.id}",
            json={"role": "admin"},
        )
        assert bad_override.status_code == 422

        # Grant viewer -> editor on the branch subtree.
        granted = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{scoped_member['id']}/branches/{branch.id}",
            json={"role": "editor"},
        )
        assert granted.status_code == 200
        assert granted.json()["role"] == "editor"
        assert granted.json()["branchId"] == branch.id

        # Restrict editor -> viewer on the branch subtree.
        restricted = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{restricted_member['id']}/branches/{branch.id}",
            json={"role": "viewer"},
        )
        assert restricted.status_code == 200

    async with _client(scoped_editor.id) as client:
        # Inside the branch (including descendants) the override grants edit.
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{branch.id}",
                json={"content": "branch edit ok"},
            )
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{grandchild.id}",
                json={"content": "grandchild edit ok"},
            )
        ).status_code == 200
        # Creating a child under the branch is allowed.
        created = await client.post(
            f"/api/v1/workspaces/{ws.id}/nodes",
            json={
                "id": f"node_{uuid.uuid4().hex[:12]}",
                "parentId": branch.id,
                "role": "user",
                "content": "branch child",
            },
        )
        assert created.status_code == 201
        # Outside the branch, base viewer role still denies edits/creates.
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{root.id}",
                json={"content": "denied"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{sibling.id}",
                json={"content": "denied"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/nodes",
                json={"parentId": sibling.id, "role": "user", "content": "denied"},
            )
        ).status_code == 403
        # Workspace-level rename and admin actions remain denied.
        assert (
            await client.patch(f"/api/v1/workspaces/{ws.id}", json={"name": "Hijack"})
        ).status_code == 403
        assert (await client.get(f"/api/v1/workspaces/{ws.id}/members")).status_code == 403
        assert (await client.delete(f"/api/v1/workspaces/{ws.id}")).status_code == 403
        access = await client.get(f"/api/v1/workspaces/{ws.id}/access")
        assert access.status_code == 200
        assert access.json()["role"] == "viewer"
        assert access.json()["isAdmin"] is False
        assert len(access.json()["branchOverrides"]) == 1

    async with _client(restricted_editor.id) as client:
        # Override restricts edits inside the branch, but other branches stay editable.
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{branch.id}",
                json={"content": "denied by override"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{grandchild.id}",
                json={"content": "denied by override"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{sibling.id}",
                json={"content": "sibling editable"},
            )
        ).status_code == 200
        assert (
            await client.patch(f"/api/v1/workspaces/{ws.id}", json={"name": "Allowed rename"})
        ).status_code == 200

    # Deleting the branch node cascades its override rows.
    async with _client(owner.id) as admin_client:
        deleted = await admin_client.delete(f"/api/v1/workspaces/{ws.id}/nodes/{branch.id}")
        assert deleted.status_code == 204
        assert (
            await admin_client.delete(
                f"/api/v1/workspaces/{ws.id}/members/{scoped_member['id']}/branches/{branch.id}"
            )
        ).status_code == 404
        async with get_session_factory()() as session:
            remaining = (
                await session.scalars(
                    select(WorkspaceBranchRole).where(
                        WorkspaceBranchRole.workspace_id == ws.id,
                        WorkspaceBranchRole.branch_node_id == branch.id,
                    )
                )
            ).all()
            assert remaining == []


@pytest.mark.asyncio
async def test_branch_override_without_workspace_membership_is_not_an_access_grant() -> None:
    owner = await _create_user("nomember_owner")
    outsider = await _create_user("nomember_outsider")
    ws = await _create_workspace(owner.id)
    root = await _add_root_node(ws.id)
    async with get_session_factory()() as session:
        # Deliberately insert an override for a non-member; resolution must still 404.
        session.add(
            WorkspaceBranchRole(
                workspace_id=ws.id,
                branch_node_id=root.id,
                user_id=outsider.id,
                role="editor",
            )
        )
        await session.commit()
    async with _client(outsider.id) as client:
        assert (await client.get(f"/api/v1/workspaces/{ws.id}/graph")).status_code == 404
        assert (
            await client.patch(
                f"/api/v1/workspaces/{ws.id}/nodes/{root.id}",
                json={"content": "still denied"},
            )
        ).status_code == 404
        assert (await client.get(f"/api/v1/workspaces/{ws.id}/access")).status_code == 404


@pytest.mark.asyncio
async def test_stage_social_gallery_and_flashcard_routes_enforce_rbac_roles() -> None:
    owner = await _create_user("stage_owner")
    viewer = await _create_user("stage_viewer")
    contributor = await _create_user("stage_contributor")
    editor = await _create_user("stage_editor")
    admin = await _create_user("stage_admin")
    outsider = await _create_user("stage_outsider")
    ws = await _create_workspace(owner.id, "Stage RBAC")
    await _add_root_node(ws.id)

    async with _client(owner.id) as admin_client:
        for user, role in (
            (viewer, "viewer"),
            (contributor, "contributor"),
            (editor, "editor"),
            (admin, "admin"),
        ):
            await _add_member_via_api(admin_client, ws.id, user.email, role)

    # Study buddy invite writes are editor/admin scoped (hidden as 404 otherwise).
    for user, expected in ((viewer, 404), (contributor, 404), (editor, 201), (admin, 201)):
        async with _client(user.id) as client:
            assert (
                await client.post(f"/api/v1/workspaces/{ws.id}/study-buddy/invite")
            ).status_code == expected
    for user in (owner, viewer, contributor, editor, admin):
        async with _client(user.id) as client:
            assert (
                await client.get(f"/api/v1/workspaces/{ws.id}/study-buddy")
            ).status_code == 200
    async with _client(outsider.id) as client:
        assert (
            await client.get(f"/api/v1/workspaces/{ws.id}/study-buddy")
        ).status_code == 404

    # Gallery publication is owner/admin only; other roles and outsiders get 403.
    for user in (owner, admin):
        async with _client(user.id) as client:
            assert (
                await client.get(f"/api/v1/workspaces/{ws.id}/publication")
            ).status_code == 200
    for user in (viewer, contributor, editor, outsider):
        async with _client(user.id) as client:
            assert (
                await client.get(f"/api/v1/workspaces/{ws.id}/publication")
            ).status_code == 403

    # Workspace flashcards read requires membership only.
    for user in (owner, viewer, contributor, editor, admin):
        async with _client(user.id) as client:
            assert (
                await client.get(f"/api/v1/workspaces/{ws.id}/flashcards")
            ).status_code == 200
    async with _client(outsider.id) as client:
        assert (
            await client.get(f"/api/v1/workspaces/{ws.id}/flashcards")
        ).status_code == 404

    # Weekly challenge join into an existing workspace requires content.edit.
    from services.weekly_challenges import ChallengeError, WeeklyChallengeService

    async with get_session_factory()() as session:
        service = WeeklyChallengeService(session)
        for user in (viewer, contributor, outsider):
            with pytest.raises(ChallengeError) as error:
                await service._authorized_workspace(user.id, ws.id)
            assert error.value.status == 404
        for user in (owner, editor, admin):
            authorized = await service._authorized_workspace(user.id, ws.id)
            assert authorized.id == ws.id


class _FakeComparisonProvider:
    async def generate(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        return GenerationResult(
            content=json.dumps(
                {
                    "conceptA": "WAL",
                    "conceptB": "MVCC",
                    "summary": "WAL provides durability while MVCC provides snapshots.",
                    "dimensions": [
                        {
                            "label": "Primary goal",
                            "conceptA": "Durability",
                            "conceptB": "Concurrency",
                        },
                        {
                            "label": "Mechanism",
                            "conceptA": "Append-only log",
                            "conceptB": "Versioned rows",
                        },
                    ],
                    "exercises": [
                        {
                            "prompt": "WAL writes to the ____ before data pages.",
                            "acceptedAnswers": ["log"],
                            "explanation": "Write-ahead logging is flushed first.",
                        }
                    ],
                }
            ),
            role=ChatRole.ASSISTANT,
            model_name="fake-model",
        )


@pytest.mark.asyncio
async def test_body_node_routes_enforce_branch_overrides() -> None:
    owner = await _create_user("bodynode_owner")
    editor = await _create_user("bodynode_editor")
    ws = await _create_workspace(owner.id, "Body node branch RBAC")
    branch = await _add_root_node(ws.id, "Restricted branch content")
    sibling = await _add_root_node(ws.id, "Editable sibling content")
    other = await _add_root_node(ws.id, "Other editable content")

    async with _client(owner.id) as admin_client:
        member = await _add_member_via_api(admin_client, ws.id, editor.email, "editor")
        restricted = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{member['id']}/branches/{branch.id}",
            json={"role": "viewer"},
        )
        assert restricted.status_code == 200

    async with _client(editor.id) as client:
        # Discovery accept/enrich take the node ID in the body, not the path.
        accept_restricted = await client.post(
            f"/api/v1/workspaces/{ws.id}/discovery/related/accept",
            json={"nodeId": branch.id, "suggestionId": "catalog:not-a-concept"},
        )
        assert accept_restricted.status_code == 403
        accept_allowed = await client.post(
            f"/api/v1/workspaces/{ws.id}/discovery/related/accept",
            json={"nodeId": sibling.id, "suggestionId": "catalog:not-a-concept"},
        )
        assert accept_allowed.status_code == 404

        enrich_restricted = await client.post(
            f"/api/v1/workspaces/{ws.id}/discovery/enrich",
            json={"nodeId": branch.id},
        )
        assert enrich_restricted.status_code == 403
        enrich_allowed = await client.post(
            f"/api/v1/workspaces/{ws.id}/discovery/enrich",
            json={"nodeId": sibling.id},
        )
        assert enrich_allowed.status_code == 503

        # Comparisons must authorize both referenced nodes.
        for node_a, node_b in (
            (branch.id, sibling.id),
            (sibling.id, branch.id),
        ):
            denied = await client.post(
                f"/api/v1/workspaces/{ws.id}/comparisons",
                json={"nodeAId": node_a, "nodeBId": node_b},
            )
            assert denied.status_code == 403
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(
                "services.comparison_service.get_provider",
                lambda *a, **k: _FakeComparisonProvider(),
            )
            allowed = await client.post(
                f"/api/v1/workspaces/{ws.id}/comparisons",
                json={"nodeAId": sibling.id, "nodeBId": other.id},
            )
        assert allowed.status_code == 201, allowed.text


@pytest.mark.asyncio
async def test_learning_stats_contributor_records_own_activity() -> None:
    """content.contribute covers own learning progress: contributor writes pass."""
    owner = await _create_user("stats_owner")
    contributor = await _create_user("stats_contributor")
    viewer = await _create_user("stats_viewer")
    outsider = await _create_user("stats_outsider")
    ws = await _create_workspace(owner.id, "Learning stats RBAC")
    root = await _add_root_node(ws.id, "Stats source node")
    async with get_session_factory()() as session:
        card = FlashcardModel(
            workspace_id=ws.id,
            source_node_id=root.id,
            question="What is RBAC?",
            answer="Role based access control.",
            position=0,
        )
        session.add(card)
        await session.commit()
        card_id = card.id

    async with _client(owner.id) as admin_client:
        await _add_member_via_api(admin_client, ws.id, contributor.email, "contributor")
        await _add_member_via_api(admin_client, ws.id, viewer.email, "viewer")

    fixed_clock = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    seed_clock = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

    async with _client(contributor.id) as client:
        with patch("services.learning_stats_service.utc_now", return_value=seed_clock):
            seeded = await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": root.id},
            )
            assert seeded.status_code == 201, seeded.text
        with patch("services.learning_stats_service.utc_now", return_value=fixed_clock):
            activity = await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": root.id},
            )
            assert activity.status_code == 201
            review = await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "got_it"},
            )
            assert review.status_code == 201, review.text
            freeze = await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
            assert freeze.status_code == 201, freeze.text

    async with _client(viewer.id) as client:
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": root.id},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "got_it"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
        ).status_code == 403

    async with _client(outsider.id) as client:
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/activity",
                json={"eventType": "node_explored", "subjectId": root.id},
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/flashcards/{card_id}/reviews",
                json={"rating": "got_it"},
            )
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws.id}/learning-stats/streak/freeze",
                json={"date": "2026-12-14"},
            )
        ).status_code == 404


@pytest.mark.asyncio
async def test_tree_chat_authorizes_active_node_not_root() -> None:
    """A restricted active node must deny tree chat even with no parent_node_id."""
    owner = await _create_user("tree_owner")
    editor = await _create_user("tree_editor")
    ws = await _create_workspace(owner.id, "Tree chat RBAC")
    root = await _add_root_node(ws.id, "Root")
    branch = await _add_root_node(ws.id, "Restricted branch")
    async with get_session_factory()() as session:
        row = await session.get(NodeModel, branch.id)
        assert row is not None
        row.parent_id = root.id
        await session.commit()

    async with _client(owner.id) as admin_client:
        member = await _add_member_via_api(admin_client, ws.id, editor.email, "editor")
        restricted = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{member['id']}/branches/{branch.id}",
            json={"role": "viewer"},
        )
        assert restricted.status_code == 200

    stamp = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc).isoformat()

    def tree(active_id: str) -> dict:
        return {
            "id": f"tree_{uuid.uuid4().hex[:12]}",
            "rootNodeId": root.id,
            "activeNodeId": active_id,
            "nodes": {
                root.id: {
                    "id": root.id,
                    "parentId": None,
                    "childrenIds": [branch.id],
                    "role": "user",
                    "content": root.content,
                    "createdAt": stamp,
                },
                branch.id: {
                    "id": branch.id,
                    "parentId": root.id,
                    "childrenIds": [],
                    "role": "assistant",
                    "content": branch.content,
                    "createdAt": stamp,
                },
            },
            "createdAt": stamp,
            "updatedAt": stamp,
        }

    async with _client(editor.id) as client:
        # No parentNodeId: authorization must use tree.activeNodeId (branch).
        denied = await client.post(
            "/api/v1/chat/completions",
            json={
                "prompt": "Continue in the restricted branch",
                "provider": "mock",
                "workspaceId": ws.id,
                "tree": tree(branch.id),
                "enableRag": False,
            },
        )
        assert denied.status_code == 403, denied.text
        denied_stream = await client.post(
            "/api/v1/chat/stream",
            json={
                "prompt": "Continue in the restricted branch",
                "provider": "mock",
                "workspaceId": ws.id,
                "tree": tree(branch.id),
                "enableRag": False,
            },
        )
        assert denied_stream.status_code == 403, denied_stream.text

        allowed = await client.post(
            "/api/v1/chat/completions",
            json={
                "prompt": "Continue at the root",
                "provider": "mock",
                "workspaceId": ws.id,
                "tree": tree(root.id),
                "enableRag": False,
            },
        )
        assert allowed.status_code == 200, allowed.text


@pytest.mark.asyncio
async def test_create_subnode_tool_enforces_actor_and_branch_permissions() -> None:
    """create_subnode fails closed without an actor and honors branch overrides."""
    owner = await _create_user("tool_owner")
    editor = await _create_user("tool_editor")
    viewer = await _create_user("tool_viewer")
    ws = await _create_workspace(owner.id, "Tool RBAC")
    root = await _add_root_node(ws.id, "Root")
    branch = await _add_root_node(ws.id, "Restricted branch")
    sibling = await _add_root_node(ws.id, "Editable sibling")
    async with get_session_factory()() as session:
        for node_id in (branch.id, sibling.id):
            row = await session.get(NodeModel, node_id)
            assert row is not None
            row.parent_id = root.id
        await session.commit()

    async with _client(owner.id) as admin_client:
        editor_member = await _add_member_via_api(admin_client, ws.id, editor.email, "editor")
        await _add_member_via_api(admin_client, ws.id, viewer.email, "viewer")
        restricted = await admin_client.put(
            f"/api/v1/workspaces/{ws.id}/members/{editor_member['id']}/branches/{branch.id}",
            json={"role": "viewer"},
        )
        assert restricted.status_code == 200

    tool = CreateSubnodeTool()

    async def run_as(user_id: str | None, parent_id: str, content: str):
        token = set_tool_actor_user_id(user_id)
        try:
            return await tool.run(
                {
                    "parent_id": parent_id,
                    "content": content,
                    "workspace_id": ws.id,
                },
                tool_call_id="call_rbac",
            )
        finally:
            reset_tool_actor_user_id(token)

    # No authenticated actor context: fail closed, nothing persists.
    no_actor = await run_as(None, sibling.id, "denied no actor")
    assert no_actor.is_error

    # Restricted editor cannot write under the viewer-override branch.
    restricted_res = await run_as(editor.id, branch.id, "denied restricted branch")
    assert restricted_res.is_error

    # Viewer cannot create subnodes anywhere.
    viewer_res = await run_as(viewer.id, sibling.id, "denied viewer")
    assert viewer_res.is_error

    # The same editor can write under an unrestricted sibling.
    allowed_res = await run_as(editor.id, sibling.id, "allowed tool subnode")
    assert not allowed_res.is_error, allowed_res.content

    async with get_session_factory()() as session:
        contents = (
            await session.scalars(
                select(NodeModel.content).where(NodeModel.workspace_id == ws.id)
            )
        ).all()
    assert "allowed tool subnode" in contents
    assert "denied no actor" not in contents
    assert "denied restricted branch" not in contents
    assert "denied viewer" not in contents


@pytest.mark.asyncio
async def test_self_assessment_allows_contributor_denies_viewer_and_hides_outsider() -> None:
    owner = await _create_user("sa_owner")
    contributor = await _create_user("sa_contributor")
    viewer = await _create_user("sa_viewer")
    outsider = await _create_user("sa_outsider")
    ws_id, topic_id = await _create_roadmap_workspace(owner.id, "Self assessment RBAC")

    async with _client(owner.id) as admin_client:
        await _add_member_via_api(admin_client, ws_id, contributor.email, "contributor")
        await _add_member_via_api(admin_client, ws_id, viewer.email, "viewer")

    url = f"/api/v1/workspaces/{ws_id}/roadmap/topics/{topic_id}/self-assessment"
    async with _client(contributor.id) as client:
        response = await client.post(url, json={"status": "ready"})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["topicId"] == topic_id
        assert data["status"] == "ready"

    async with _client(viewer.id) as client:
        denied = await client.post(url, json={"status": "ready"})
        assert denied.status_code == 403, denied.text

    async with _client(outsider.id) as client:
        hidden = await client.post(url, json={"status": "ready"})
        assert hidden.status_code == 404, hidden.text


@pytest.mark.asyncio
async def test_daily_plan_catch_up_allows_contributor_denies_viewer_and_hides_outsider() -> None:
    from datetime import timedelta

    from models.roadmap import AutoCurriculumPlan, Roadmap

    owner = await _create_user("plan_owner")
    contributor = await _create_user("plan_contributor")
    viewer = await _create_user("plan_viewer")
    outsider = await _create_user("plan_outsider")
    ws_id, _topic_id = await _create_roadmap_workspace(owner.id, "Daily plan catch-up RBAC")

    today = datetime.now(timezone.utc).date()
    async with get_session_factory()() as session:
        roadmap = await session.scalar(select(Roadmap).where(Roadmap.workspace_id == ws_id))
        assert roadmap is not None and roadmap.current_revision_id is not None
        session.add(
            AutoCurriculumPlan(
                roadmap_id=roadmap.id,
                revision_id=roadmap.current_revision_id,
                start_date=today,
                target_date=today + timedelta(days=1),
                daily_minutes=30,
                catch_up_through_day=0,
                schedule={
                    "days": [
                        {"day": 1, "date": today.isoformat(), "minutes": 30, "entries": []},
                        {
                            "day": 2,
                            "date": (today + timedelta(days=1)).isoformat(),
                            "minutes": 30,
                            "entries": [],
                        },
                    ],
                    "topics": [],
                },
            )
        )
        await session.commit()

    async with _client(owner.id) as admin_client:
        await _add_member_via_api(admin_client, ws_id, contributor.email, "contributor")
        await _add_member_via_api(admin_client, ws_id, viewer.email, "viewer")

    url = f"/api/v1/workspaces/{ws_id}/roadmap/daily-plan/catch-up"
    async with _client(contributor.id) as client:
        response = await client.post(url)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["effectiveDay"] == 2
        assert data["fullyUnlocked"] is True

    async with _client(viewer.id) as client:
        denied = await client.post(url)
        assert denied.status_code == 403, denied.text

    async with _client(outsider.id) as client:
        hidden = await client.post(url)
        assert hidden.status_code == 404, hidden.text


@pytest.mark.asyncio
async def test_topic_session_chat_requires_contribute_and_branch_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from routers import chat as chat_router

    monkeypatch.setattr(chat_router, "get_provider", lambda *a, **k: _FakeTutorProvider())

    owner = await _create_user("topic_owner")
    contributor = await _create_user("topic_contributor")
    demoted = await _create_user("topic_demoted")
    editor = await _create_user("topic_editor")
    outsider = await _create_user("topic_outsider")
    ws_id, topic_id = await _create_roadmap_workspace(owner.id, "Topic chat RBAC")

    async with _client(owner.id) as admin_client:
        await _add_member_via_api(admin_client, ws_id, contributor.email, "contributor")
        demoted_member = await _add_member_via_api(
            admin_client, ws_id, demoted.email, "contributor"
        )
        editor_member = await _add_member_via_api(
            admin_client, ws_id, editor.email, "editor"
        )

    # Sessions are opened while the demoted member is still a contributor.
    async with _client(demoted.id) as client:
        demoted_session = await _open_topic_session(client, ws_id, topic_id)
    async with _client(editor.id) as client:
        editor_session = await _open_topic_session(client, ws_id, topic_id)
    async with _client(contributor.id) as client:
        contributor_session = await _open_topic_session(client, ws_id, topic_id)

    async with _client(owner.id) as admin_client:
        demote_resp = await admin_client.patch(
            f"/api/v1/workspaces/{ws_id}/members/{demoted_member['id']}",
            json={"role": "viewer"},
        )
        assert demote_resp.status_code == 200, demote_resp.text
        override_resp = await admin_client.put(
            f"/api/v1/workspaces/{ws_id}/members/{editor_member['id']}"
            f"/branches/{editor_session['chatId']}",
            json={"role": "viewer"},
        )
        assert override_resp.status_code == 200, override_resp.text

    def payload(session: dict) -> dict:
        return {
            "prompt": "Teach me line control",
            "provider": "mock",
            "workspaceId": ws_id,
            "topicSessionId": session["id"],
            "parentNodeId": session["chatId"],
            "enableRag": False,
        }

    async with _client(contributor.id) as client:
        allowed = await client.post("/api/v1/chat/completions", json=payload(contributor_session))
        assert allowed.status_code == 200, allowed.text
        allowed_stream = await client.post(
            "/api/v1/chat/stream", json=payload(contributor_session)
        )
        assert allowed_stream.status_code == 200, allowed_stream.text

    async with _client(demoted.id) as client:
        denied = await client.post("/api/v1/chat/completions", json=payload(demoted_session))
        assert denied.status_code == 403, denied.text
        denied_stream = await client.post("/api/v1/chat/stream", json=payload(demoted_session))
        assert denied_stream.status_code == 403, denied_stream.text

    async with _client(editor.id) as client:
        restricted = await client.post("/api/v1/chat/completions", json=payload(editor_session))
        assert restricted.status_code == 403, restricted.text
        restricted_stream = await client.post(
            "/api/v1/chat/stream", json=payload(editor_session)
        )
        assert restricted_stream.status_code == 403, restricted_stream.text

    async with _client(outsider.id) as client:
        hidden = await client.post("/api/v1/chat/completions", json=payload(contributor_session))
        assert hidden.status_code == 404, hidden.text

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        unauthenticated = await anonymous.post(
            "/api/v1/chat/completions", json=payload(contributor_session)
        )
        assert unauthenticated.status_code == 401, unauthenticated.text


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["/api/v1/chat/completions", "/api/v1/chat/stream"])
async def test_workspace_scoped_fallback_chat_requires_contribution(endpoint: str) -> None:
    owner = await _create_user("fallback_owner")
    contributor = await _create_user("fallback_contributor")
    viewer = await _create_user("fallback_viewer")
    outsider = await _create_user("fallback_outsider")
    ws = await _create_workspace(owner.id, "Fallback chat RBAC")

    async with _client(owner.id) as admin_client:
        await _add_member_via_api(admin_client, ws.id, contributor.email, "contributor")
        await _add_member_via_api(admin_client, ws.id, viewer.email, "viewer")

    body = {
        "prompt": "Hello from a workspace-scoped chat",
        "provider": "mock",
        "workspaceId": ws.id,
        "enableRag": False,
    }

    async with _client(contributor.id) as client:
        allowed = await client.post(endpoint, json=body)
        assert allowed.status_code == 200, allowed.text

    async with _client(viewer.id) as client:
        denied = await client.post(endpoint, json=body)
        assert denied.status_code == 403, denied.text

    async with _client(outsider.id) as client:
        hidden = await client.post(endpoint, json=body)
        assert hidden.status_code == 404, hidden.text

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": "not-a-valid-token"},
    ) as invalid_client:
        invalid = await invalid_client.post(endpoint, json=body)
        assert invalid.status_code == 401, invalid.text

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        unauthenticated = await anonymous.post(endpoint, json=body)
        assert unauthenticated.status_code in (401, 404), unauthenticated.text
