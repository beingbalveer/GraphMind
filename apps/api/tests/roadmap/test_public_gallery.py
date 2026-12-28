"""Public roadmap gallery publish/fork/privacy tests (§8.1)."""

import uuid
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from models.public_snapshot import PublicSnapshot, PublicSnapshotOrigin
from models.public_snapshot_copy import PublicSnapshotCopy
from models.user import User
from schemas.public import PublicSnapshotPublication
from schemas.workspace import WorkspaceCreate
from services.auth_service import create_access_token
from services.roadmap.public_snapshots import PublicSnapshotService
from services.workspace_service import WorkspaceService
from sqlalchemy import delete, func, select

PREFIX = "social-gallery-"
FORBIDDEN = (
    "workspaceId",
    "roadmapId",
    "revisionId",
    "ownerId",
    "canvasAnchorChatId",
    "storagePath",
    "uploadPath",
    "provenance",
    "referenceId",
)


def _client(*, token: str | None = None) -> AsyncClient:
    cookies = {"access_token": token} if token else {}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies)


@pytest.fixture(autouse=True)
async def cleanup_gallery(curriculum_session):
    yield
    await curriculum_session.rollback()
    await curriculum_session.execute(
        delete(User).where(User.email.like(f"{PREFIX}%"))
    )
    await curriculum_session.execute(
        delete(PublicSnapshot).where(PublicSnapshot.template_id.like(f"{PREFIX}%"))
    )
    await curriculum_session.commit()


async def _user(session, role: str) -> User:
    user = User(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=f"{PREFIX}{role}-{uuid.uuid4().hex[:8]}@example.com",
        full_name=f"{role.title()} Author",
        provider="local",
        is_active=True,
    )
    session.add(user)
    await session.commit()
    return user


async def test_publication_rejects_non_owner_and_anonymous(
    curriculum_workspace, curriculum_session
):
    workspace_id = curriculum_workspace.view.workspace_id
    await curriculum_session.commit()
    outsider = await _user(curriculum_session, "outsider")

    async with _client() as anonymous:
        response = await anonymous.get(f"/api/v1/workspaces/{workspace_id}/publication")
        assert response.status_code == 401
        response = await anonymous.post(
            f"/api/v1/workspaces/{workspace_id}/publication",
            json={"slug": f"{PREFIX}anon"},
        )
        assert response.status_code == 401

    async with _client(token=create_access_token(outsider.id)) as api:
        response = await api.post(
            f"/api/v1/workspaces/{workspace_id}/publication",
            json={"slug": f"{PREFIX}outsider"},
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "PUBLICATION_FORBIDDEN"


async def test_publish_gallery_privacy_and_unpublish(
    curriculum_workspace, curriculum_session
):
    workspace_id = curriculum_workspace.view.workspace_id
    owner_id = curriculum_workspace.owner_id
    await curriculum_session.commit()
    slug = f"{PREFIX}drawing-{uuid.uuid4().hex[:6]}"
    token = create_access_token(owner_id)

    async with _client(token=token) as api:
        initial = await api.get(f"/api/v1/workspaces/{workspace_id}/publication")
        assert initial.status_code == 200
        assert initial.json()["published"] is False

        published = await api.post(
            f"/api/v1/workspaces/{workspace_id}/publication",
            json={
                "slug": slug,
                "category": "visual-arts",
                "level": "beginner",
                "summary": "A gallery drawing roadmap.",
                "tags": ["drawing", "practice"],
            },
        )
        assert published.status_code == 201
        state = published.json()
        assert state["published"] is True
        assert state["slug"] == slug
        assert state["templateId"] == slug
        assert state["authorLabel"] == "Default Admin"
        assert state["tags"] == ["drawing", "practice"]
        # Owner-facing state must never expose private source identity.
        raw_state = published.text
        assert workspace_id not in raw_state
        assert owner_id not in raw_state
        assert "admin@graphmind.dev" not in raw_state
        # Republishing identical content is idempotent.
        again = await api.post(
            f"/api/v1/workspaces/{workspace_id}/publication",
            json={
                "slug": slug,
                "category": "visual-arts",
                "level": "beginner",
                "summary": "A gallery drawing roadmap.",
                "tags": ["drawing", "practice"],
            },
        )
        assert again.status_code == 201
        assert again.json()["snapshotVersion"] == state["snapshotVersion"]
        rows = await curriculum_session.scalar(
            select(func.count())
            .select_from(PublicSnapshot)
            .where(PublicSnapshot.template_id == slug)
        )
        assert rows == 1

    async with _client() as anonymous:
        catalog = await anonymous.get("/api/v1/public/roadmaps", params={"category": "visual-arts"})
        assert catalog.status_code == 200
        cards = [item for item in catalog.json()["items"] if item["id"] == slug]
        assert len(cards) == 1
        card = cards[0]
        assert card["authorLabel"] == "Default Admin"
        raw_catalog = catalog.text
        for token_name in FORBIDDEN:
            assert token_name not in raw_catalog
        assert workspace_id not in raw_catalog
        assert owner_id not in raw_catalog
        assert "admin@graphmind.dev" not in raw_catalog

        detail = await anonymous.get(f"/api/v1/public/roadmaps/{slug}")
        assert detail.status_code == 200
        body = detail.json()
        assert body["authorLabel"] == "Default Admin"
        assert body["id"] == slug
        for token_name in FORBIDDEN:
            assert token_name not in detail.text
        for private_value in (
            workspace_id,
            curriculum_workspace.view.roadmap_id,
            curriculum_workspace.view.revision_id,
            owner_id,
            "admin@graphmind.dev",
        ):
            assert private_value not in detail.text

    async with _client(token=token) as api:
        unpublished = await api.delete(f"/api/v1/workspaces/{workspace_id}/publication")
        assert unpublished.status_code == 200
        assert unpublished.json()["published"] is False

    async with _client() as anonymous:
        gone = await anonymous.get(f"/api/v1/public/roadmaps/{slug}")
        assert gone.status_code == 404
        catalog = await anonymous.get("/api/v1/public/roadmaps", params={"category": "visual-arts"})
        assert slug not in {item["id"] for item in catalog.json()["items"]}


async def test_publish_slug_cannot_be_hijacked_by_another_workspace(
    curriculum_workspace, curriculum_session
):
    owner_id = curriculum_workspace.owner_id
    await curriculum_session.commit()
    slug = f"{PREFIX}owned-{uuid.uuid4().hex[:6]}"
    async with _client(token=create_access_token(owner_id)) as api:
        first = await api.post(
            f"/api/v1/workspaces/{curriculum_workspace.view.workspace_id}/publication",
            json={"slug": slug, "category": "visual-arts"},
        )
        assert first.status_code == 201

    other = await _user(curriculum_session, "hijacker")
    other_ws, _ = await _build_user_roadmap(curriculum_session, other, "Hijack roadmap")
    async with _client(token=create_access_token(other.id)) as api:
        conflict = await api.post(
            f"/api/v1/workspaces/{other_ws.id}/publication",
            json={"slug": slug, "category": "visual-arts"},
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "SNAPSHOT_SLUG_CONFLICT"


async def _build_user_roadmap(session, user: User, name: str):
    from pathlib import Path

    from schemas.curriculum import (
        CurriculumCandidate,
        RoadmapRequest,
        SourceData,
    )
    from schemas.workspace import NodeCreate
    from services.roadmap.curriculum_repository import CurriculumRepository
    from services.roadmap.validation import validate_curriculum
    from services.roadmap.workload import normalize_profile

    fixture = Path(__file__).parent / "fixtures" / "intro-curriculum.json"
    candidate = CurriculumCandidate.model_validate_json(fixture.read_text())
    evidence = (
        "Practise contour lines by observing the boundary of an object, then compare "
        "proportions and draw simple forms from direct observation."
    )
    for resource in candidate.resources:
        resource.evidence_excerpt = evidence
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
            evidence=evidence,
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
    repository = CurriculumRepository(session, reader_id=user.id)
    view = await repository.create(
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


async def test_fork_provenance_survives_unpublish(curriculum_workspace, curriculum_session):
    owner_id = curriculum_workspace.owner_id
    await curriculum_session.commit()
    slug = f"{PREFIX}fork-{uuid.uuid4().hex[:6]}"
    title = curriculum_workspace.view.candidate.title
    async with _client(token=create_access_token(owner_id)) as api:
        published = await api.post(
            f"/api/v1/workspaces/{curriculum_workspace.view.workspace_id}/publication",
            json={"slug": slug, "category": "visual-arts"},
        )
        assert published.status_code == 201
        version = published.json()["snapshotVersion"]

    fork_user = await _user(curriculum_session, "forker")
    fork_token = create_access_token(fork_user.id)
    async with _client(token=fork_token) as api:
        workspace = await api.post("/api/v1/workspaces", json={"name": "My fork"})
        assert workspace.status_code == 201
        fork_ws = workspace.json()["id"]
        saved = await api.post(
            f"/api/v1/workspaces/{fork_ws}/learning-roadmaps",
            json={"templateId": slug, "snapshotVersion": version},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert saved.status_code == 201
        fork = saved.json()["forkedFrom"]
        assert fork == {
            "templateId": slug,
            "slug": slug,
            "title": title,
            "snapshotVersion": version,
        }
        copy_row = await curriculum_session.scalar(
            select(PublicSnapshotCopy).where(PublicSnapshotCopy.workspace_id == fork_ws)
        )
        assert copy_row is not None
        assert copy_row.source_slug == slug and copy_row.source_title == title

        listing = await api.get("/api/v1/workspaces")
        assert listing.status_code == 200
        item = next(ws for ws in listing.json()["workspaces"] if ws["id"] == fork_ws)
        assert item["curriculum"]["forkedFrom"] == fork

        roadmap_view = await api.get(f"/api/v1/workspaces/{fork_ws}/roadmap")
        assert roadmap_view.status_code == 200
        assert roadmap_view.json()["forkedFrom"] == fork

    # Owner withdraws the public snapshot; the fork's durable provenance remains.
    async with _client(token=create_access_token(owner_id)) as api:
        await api.delete(f"/api/v1/workspaces/{curriculum_workspace.view.workspace_id}/publication")
    async with _client() as anonymous:
        assert (await anonymous.get(f"/api/v1/public/roadmaps/{slug}")).status_code == 404

    async with _client(token=fork_token) as api:
        replayed = await api.post(
            f"/api/v1/workspaces/{fork_ws}/learning-roadmaps",
            json={"templateId": slug, "snapshotVersion": version},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert replayed.status_code == 200
        assert replayed.json()["forkedFrom"] == fork
        listing = await api.get("/api/v1/workspaces")
        item = next(ws for ws in listing.json()["workspaces"] if ws["id"] == fork_ws)
        assert item["curriculum"]["forkedFrom"] == fork


async def test_legacy_publication_service_accepts_author_label(curriculum_workspace, curriculum_session):
    template = f"{PREFIX}svc-{uuid.uuid4().hex[:6]}"
    record = await PublicSnapshotService(curriculum_session).publish_revision(
        curriculum_workspace.owner_id,
        publication=PublicSnapshotPublication(
            template_id=template, snapshot_version="2026-12-15.1", category="visual-arts"
        ),
        workspace_id=curriculum_workspace.view.workspace_id,
        revision_id=curriculum_workspace.view.revision_id,
        author_label="Safe Author",
    )
    await curriculum_session.commit()
    detail = await PublicSnapshotService(curriculum_session).read_roadmap(template_id=template)
    assert detail is not None and detail.author_label == "Safe Author"
    assert record.template_id == template
    origin = await curriculum_session.get(PublicSnapshotOrigin, record.id)
    assert origin is not None and origin.published_by == curriculum_workspace.owner_id
