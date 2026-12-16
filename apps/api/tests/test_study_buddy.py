"""Study buddy pairing privacy and authorization tests (§8.2)."""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from models.roadmap import TopicChat, TopicProgress, new_id
from models.social_learning import StudyBuddyPair
from models.user import User
from models.workspace import NodeModel
from schemas.curriculum import CurriculumCandidate, RoadmapRequest, SourceData
from schemas.workspace import NodeCreate, WorkspaceCreate
from services.auth_service import create_access_token
from services.roadmap.curriculum_repository import CurriculumRepository
from services.roadmap.validation import validate_curriculum
from services.roadmap.workload import normalize_profile
from services.workspace_service import WorkspaceService
from sqlalchemy import delete, select

PREFIX = "social-buddy-"
EVIDENCE = (
    "Practise contour lines by observing the boundary of an object, then compare "
    "proportions and draw simple forms from direct observation."
)


def _client(token: str | None = None) -> AsyncClient:
    cookies = {"access_token": token} if token else {}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies)


@pytest.fixture(autouse=True)
async def cleanup_buddies():
    yield
    from database import get_session_factory

    async with get_session_factory()() as session:
        await session.execute(delete(User).where(User.email.like(f"{PREFIX}%")))
        await session.commit()


async def _user(session, role: str) -> User:
    user = User(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=f"{PREFIX}{role}-{uuid.uuid4().hex[:8]}@example.com",
        full_name=role.title(),
        provider="local",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return user


async def _workspace_with_roadmap(session, user: User, name: str):
    fixture = Path(__file__).parent / "roadmap" / "fixtures" / "intro-curriculum.json"
    candidate = CurriculumCandidate.model_validate_json(fixture.read_text())
    for resource in candidate.resources:
        resource.evidence_excerpt = EVIDENCE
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
    sources = [
        SourceData(
            id=source_id_map[f"s{i}"],
            title=f"Drawing source {i}",
            url=f"https://example.com/drawing-{i}",
            reference_id=None,
            locator="section:practice",
            verified_at=datetime.now(timezone.utc),
            status="inspected",
            access="free",
            kind="article",
            evidence=EVIDENCE,
            provenance={"testFixture": True},
        )
        for i in (1, 2)
    ]
    ws = await WorkspaceService.create_workspace(
        session, WorkspaceCreate(name=name), owner_id=user.id
    )
    anchor = await WorkspaceService.add_node_and_edge(
        session,
        ws.id,
        NodeCreate(id=f"node_{uuid.uuid4().hex[:12]}", role="user", content="Roadmap anchor"),
    )
    view = await CurriculumRepository(session, reader_id=user.id).create(
        user.id,
        ws.id,
        anchor.id,
        profile,
        candidate,
        sources,
        validate_curriculum(candidate, profile, sources),
    )
    await session.commit()
    return ws, view


async def test_pair_signals_notes_and_revocation():
    from database import get_session_factory

    async with get_session_factory()() as session:
        alice = await _user(session, "alice")
        bob = await _user(session, "bob")
        carol = await _user(session, "carol")
        alice_ws, alice_view = await _workspace_with_roadmap(session, alice, "Alice roadmap")
        bob_ws, bob_view = await _workspace_with_roadmap(session, bob, "Bob roadmap")
        carol_ws, _ = await _workspace_with_roadmap(session, carol, "Carol roadmap")

        topics = [
            item
            for item in bob_view.candidate.items
            if item.kind == "topic" and item.participation == "active"
        ]
        explored = topics[0]
        # Bob completed one topic with an active topic chat; its lesson body/brief must never leak.
        secret_content = "SECRET_PRIVATE_LESSON_CONTENT"
        node = NodeModel(
            id=f"node_{uuid.uuid4().hex[:12]}",
            workspace_id=bob_ws.id,
            role="assistant",
            content=secret_content,
            metadata_payload={},
        )
        session.add(node)
        await session.flush()
        session.add(
            TopicProgress(
                roadmap_id=bob_view.roadmap_id,
                topic_id=explored.id,
                owner_id=bob.id,
                status="completed",
                completed_at=datetime.now(timezone.utc),
            )
        )
        session.add(
            TopicChat(
                id=new_id("lesson"),
                roadmap_id=bob_view.roadmap_id,
                topic_id=explored.id,
                owner_id=bob.id,
                chat_id=node.id,
                revision_id=bob_view.revision_id,
                request_key=f"req-{uuid.uuid4().hex[:8]}",
                default_key=None,
                lesson_start_state="started",
            )
        )
        alice_topic = next(
            item
            for item in alice_view.candidate.items
            if item.kind == "topic" and item.participation == "active"
        )
        session.add(
            TopicProgress(
                roadmap_id=alice_view.roadmap_id,
                topic_id=alice_topic.id,
                owner_id=alice.id,
                status="in_progress",
                completed_at=None,
            )
        )
        await session.commit()

    alice_token = create_access_token(alice.id)
    bob_token = create_access_token(bob.id)
    carol_token = create_access_token(carol.id)

    # Invite creation is authenticated and owner/editor scoped.
    async with _client() as anonymous:
        assert (
            await anonymous.post(f"/api/v1/workspaces/{alice_ws.id}/study-buddy/invite")
        ).status_code == 401
    async with _client(bob_token) as bob_api:
        assert (
            await bob_api.post(f"/api/v1/workspaces/{alice_ws.id}/study-buddy/invite")
        ).status_code == 404

    async with _client(alice_token) as alice_api:
        invite = await alice_api.post(f"/api/v1/workspaces/{alice_ws.id}/study-buddy/invite")
        assert invite.status_code == 201
        invite_body = invite.json()
        code = invite_body["inviteCode"]
        pair_id = invite_body["pairId"]
        pending = await alice_api.get(f"/api/v1/workspaces/{alice_ws.id}/study-buddy")
        assert pending.status_code == 200
        assert pending.json()["pair"]["status"] == "pending"
        assert pending.json()["notes"] == [] and pending.json()["signals"] == []
        # A pending pair is not yet a notes channel.
        assert (
            await alice_api.post(
                f"/api/v1/study-buddies/{pair_id}/notes", json={"body": "too early"}
            )
        ).status_code == 404

    # Self-accept is rejected without exposing anything.
    async with _client(alice_token) as alice_api:
        self_accept = await alice_api.post(
            "/api/v1/study-buddies/accept",
            json={"inviteCode": code, "workspaceId": alice_ws.id},
        )
        assert self_accept.status_code == 400

    async with _client(bob_token) as bob_api:
        accepted = await bob_api.post(
            "/api/v1/study-buddies/accept",
            json={"inviteCode": code.lower(), "workspaceId": bob_ws.id},
        )
        assert accepted.status_code == 200
        assert accepted.json()["pair"]["status"] == "active"
        assert accepted.json()["pair"]["role"] == "partner"
        # Bob sees Alice's in-progress exploration title and pattern only.
        assert accepted.json()["signals"] == [
            {
                "title": alice_topic.title,
                "status": "in_progress",
                "sessionCount": 0,
                "lastExploredAt": accepted.json()["signals"][0]["lastExploredAt"],
                "alsoInYourRoadmap": alice_topic.title
                in {t.title for t in topics},
            }
        ]

    async with _client(alice_token) as alice_api:
        state_response = await alice_api.get(f"/api/v1/workspaces/{alice_ws.id}/study-buddy")
        assert state_response.status_code == 200
        state = state_response.json()
        assert state["pair"]["status"] == "active"
        assert state["pair"]["role"] == "requester"
        assert len(state["signals"]) == 1
        signal = state["signals"][0]
        assert signal["title"] == explored.title
        assert signal["status"] == "completed"
        assert signal["sessionCount"] == 1
        assert signal["lastExploredAt"] is not None
        assert signal["alsoInYourRoadmap"] is True
        raw_state = state_response.text
        for secret in (
            secret_content,
            "SECRET",
            bob.id,
            bob_ws.id,
            bob_view.roadmap_id,
            bob_view.revision_id,
            node.id,
            bob.email,
            "objectives",
            "contentMarkdown",
            "brief",
        ):
            assert secret not in raw_state

        # Notes are shared with both paired sides and deletion is author-only.
        note = await alice_api.post(
            f"/api/v1/study-buddies/{pair_id}/notes", json={"body": "Keep going!"}
        )
        assert note.status_code == 201
        note_id = note.json()["id"]
        assert note.json()["mine"] is True

        # Carol is a third party: every pair-scoped operation fails closed with 404.
    async with _client(carol_token) as carol_api:
        assert (
            await carol_api.get(f"/api/v1/workspaces/{alice_ws.id}/study-buddy")
        ).status_code == 404
        assert (
            await carol_api.post(
                f"/api/v1/study-buddies/{pair_id}/notes", json={"body": "intrude"}
            )
        ).status_code == 404
        assert (await carol_api.delete(f"/api/v1/study-buddies/{pair_id}")).status_code == 404

    async with _client(bob_token) as bob_api:
        bob_state = (await bob_api.get(f"/api/v1/workspaces/{bob_ws.id}/study-buddy")).json()
        assert [n["body"] for n in bob_state["notes"]] == ["Keep going!"]
        assert bob_state["notes"][0]["mine"] is False
        # Bob cannot delete Alice's note.
        assert (
            await bob_api.delete(f"/api/v1/study-buddies/{pair_id}/notes/{note_id}")
        ).status_code == 404
        bob_note = await bob_api.post(
            f"/api/v1/study-buddies/{pair_id}/notes", json={"body": "Thanks!"}
        )
        assert bob_note.status_code == 201

    async with _client(alice_token) as alice_api:
        deleted = await alice_api.delete(f"/api/v1/study-buddies/{pair_id}/notes/{note_id}")
        assert deleted.status_code == 204
        state = (await alice_api.get(f"/api/v1/workspaces/{alice_ws.id}/study-buddy")).json()
        assert [n["body"] for n in state["notes"]] == ["Thanks!"]
        assert state["notes"][0]["mine"] is False

        revoked = await alice_api.delete(f"/api/v1/study-buddies/{pair_id}")
        assert revoked.status_code == 204
        after = await alice_api.get(f"/api/v1/workspaces/{alice_ws.id}/study-buddy")
        assert after.status_code == 200
        assert after.json()["pair"] is None
        assert after.json()["signals"] == [] and after.json()["notes"] == []
        assert (
            await alice_api.post(
                f"/api/v1/study-buddies/{pair_id}/notes", json={"body": "after revoke"}
            )
        ).status_code == 404

    async with _client(bob_token) as bob_api:
        after = await bob_api.get(f"/api/v1/workspaces/{bob_ws.id}/study-buddy")
        assert after.json()["pair"] is None
        # Revoked invite code can never be reused.
        reuse = await bob_api.post(
            "/api/v1/study-buddies/accept",
            json={"inviteCode": code, "workspaceId": bob_ws.id},
        )
        assert reuse.status_code == 404
        # Bob can create a fresh invite now that the old pair is revoked.
        fresh = await bob_api.post(f"/api/v1/workspaces/{bob_ws.id}/study-buddy/invite")
        assert fresh.status_code == 201

    from database import get_session_factory

    async with get_session_factory()() as verify_session:
        pair = await verify_session.scalar(
            select(StudyBuddyPair).where(StudyBuddyPair.id == pair_id)
        )
        assert pair is not None and pair.status == "revoked"
        # Expired invites fail closed.
        alice_user = await verify_session.get(User, alice.id)
        assert alice_user is not None
        pair2 = await verify_session.scalar(
            select(StudyBuddyPair).where(
                StudyBuddyPair.id == fresh.json()["pairId"]
            )
        )
        assert pair2 is not None
        pair2.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await verify_session.commit()
    async with _client(alice_token) as alice_api:
        expired = await alice_api.post(
            "/api/v1/study-buddies/accept",
            json={"inviteCode": fresh.json()["inviteCode"], "workspaceId": alice_ws.id},
        )
        assert expired.status_code == 404
