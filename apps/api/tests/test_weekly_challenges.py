"""Weekly learning challenge join/progress/badge tests (§8.3)."""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from models.public_snapshot import PublicSnapshot
from models.public_snapshot_copy import PublicSnapshotCopy, PublicSnapshotCopyTopic
from models.roadmap import TopicProgress
from models.social_learning import ChallengeParticipant, UserBadge, WeeklyChallenge
from models.user import User
from schemas.curriculum import CurriculumCandidate, RoadmapRequest, SourceData
from schemas.public import PublicSnapshotPublication
from schemas.weekly_challenges import WeeklyChallengeSeed
from schemas.workspace import NodeCreate, WorkspaceCreate
from services.auth_service import create_access_token
from services.roadmap.curriculum_repository import CurriculumRepository
from services.roadmap.public_snapshots import PublicSnapshotService
from services.roadmap.validation import validate_curriculum
from services.roadmap.workload import normalize_profile
from services.weekly_challenges import (
    ChallengeError,
    WeeklyChallengeService,
    seed_weekly_challenges,
)
from services.workspace_service import WorkspaceService
from sqlalchemy import delete, func, select

PREFIX = "weekly-challenge-"
EVIDENCE = (
    "Practise contour lines by observing the boundary of an object, then compare "
    "proportions and draw simple forms from direct observation."
)


def _client(token: str | None = None) -> AsyncClient:
    cookies = {"access_token": token} if token else {}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", cookies=cookies)


@pytest.fixture(autouse=True)
async def cleanup_challenges():
    yield
    from database import get_session_factory

    async with get_session_factory()() as session:
        await session.execute(
            delete(WeeklyChallenge).where(WeeklyChallenge.week_key.like(f"{PREFIX}%"))
        )
        await session.execute(
            delete(PublicSnapshot).where(PublicSnapshot.template_id.like(f"{PREFIX}%"))
        )
        await session.execute(delete(User).where(User.email.like(f"{PREFIX}%")))
        await session.commit()


@pytest.fixture
async def curriculum_session():
    from database import get_session_factory

    async with get_session_factory()() as session:
        try:
            yield session
        finally:
            await session.rollback()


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


async def test_seed_is_idempotent_and_requires_published_starter(curriculum_session):
    owner = await _user(curriculum_session, "owner")
    _, view = await _workspace_with_roadmap(curriculum_session, owner, "Starter")
    template = f"{PREFIX}starter-{uuid.uuid4().hex[:6]}"
    now = datetime.now(timezone.utc)
    with pytest.raises(ChallengeError) as missing:
        await seed_weekly_challenges(
            curriculum_session,
            [
                WeeklyChallengeSeed(
                    week_key=f"{PREFIX}{uuid.uuid4().hex[:6]}",
                    title="Missing starter",
                    starter_template_id=template,
                    starter_snapshot_version="2026-12-15.1",
                    starts_at=now,
                    ends_at=now + timedelta(days=7),
                )
            ],
        )
    assert missing.value.code == "CHALLENGE_SNAPSHOT_NOT_PUBLISHED"

    await PublicSnapshotService(curriculum_session).publish_revision(
        owner.id,
        publication=PublicSnapshotPublication(
            template_id=template, snapshot_version="2026-12-15.1", category="visual-arts"
        ),
        workspace_id=view.workspace_id,
        revision_id=view.revision_id,
    )
    await curriculum_session.commit()
    seed = WeeklyChallengeSeed(
        week_key=f"{PREFIX}{uuid.uuid4().hex[:6]}",
        title="Drawing sprint",
        summary="Finish two drawing topics this week.",
        starter_template_id=template,
        starter_snapshot_version="2026-12-15.1",
        target_completions=2,
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(days=6),
    )
    first = await seed_weekly_challenges(curriculum_session, [seed])
    second = await seed_weekly_challenges(curriculum_session, [seed])
    await curriculum_session.commit()
    assert first[0].id == second[0].id
    assert first[0].title == "Drawing sprint"
    count = await curriculum_session.scalar(
        select(func.count())
        .select_from(WeeklyChallenge)
        .where(WeeklyChallenge.week_key == seed.week_key)
    )
    assert count == 1


async def test_join_progress_completion_badge_and_authorization(curriculum_session):
    owner = await _user(curriculum_session, "owner")
    learner = await _user(curriculum_session, "learner")
    intruder = await _user(curriculum_session, "intruder")
    owner_ws, owner_view = await _workspace_with_roadmap(curriculum_session, owner, "Starter")
    learner_ws, _ = await _workspace_with_roadmap(curriculum_session, learner, "Occupied")
    intruder_ws, _ = await _workspace_with_roadmap(curriculum_session, intruder, "Other")

    template = f"{PREFIX}starter-{uuid.uuid4().hex[:6]}"
    version = "2026-12-15.1"
    await PublicSnapshotService(curriculum_session).publish_revision(
        owner.id,
        publication=PublicSnapshotPublication(
            template_id=template, snapshot_version=version, category="visual-arts"
        ),
        workspace_id=owner_ws.id,
        revision_id=owner_view.revision_id,
    )
    now = datetime.now(timezone.utc)
    week_key = f"{PREFIX}{uuid.uuid4().hex[:6]}"
    challenges = await seed_weekly_challenges(
        curriculum_session,
        [
            WeeklyChallengeSeed(
                week_key=week_key,
                title="Drawing sprint",
                summary="Finish two drawing topics.",
                starter_template_id=template,
                starter_snapshot_version=version,
                target_completions=2,
                starts_at=now - timedelta(hours=1),
                ends_at=now + timedelta(days=6),
            )
        ],
    )
    await curriculum_session.commit()
    challenge_id = challenges[0].id

    learner_token = create_access_token(learner.id)
    intruder_token = create_access_token(intruder.id)

    async with _client() as anonymous:
        assert (await anonymous.get("/api/v1/weekly-challenges")).status_code == 401

    async with _client(learner_token) as api:
        original_view = await api.get(f"/api/v1/workspaces/{learner_ws.id}/roadmap")
        assert original_view.status_code == 200
        original_revision = original_view.json()["revisionId"]
        listed = await api.get("/api/v1/weekly-challenges")
        assert listed.status_code == 200
        item = next(i for i in listed.json()["items"] if i["id"] == challenge_id)
        assert item["joined"] is False and item["badge"] is None
        assert item["windowStatus"] == "active"

        # Passing an occupied workspace forks into a fresh workspace instead of failing.
        joined = await api.post(
            f"/api/v1/weekly-challenges/{challenge_id}/join",
            json={"workspaceId": learner_ws.id},
        )
        assert joined.status_code == 200
        body = joined.json()
        assert body["joined"] is True
        assert body["completedCount"] == 0
        assert body["workspaceId"] is not None and body["workspaceId"] != learner_ws.id
        challenge_ws = body["workspaceId"]

        # The original occupied workspace was untouched.
        original_view = await api.get(f"/api/v1/workspaces/{learner_ws.id}/roadmap")
        assert original_view.status_code == 200
        assert original_view.json()["revisionId"] == original_revision

        # Idempotent retry reuses the participant/workspace.
        retried = await api.post(f"/api/v1/weekly-challenges/{challenge_id}/join", json={})
        assert retried.status_code == 200
        assert retried.json()["workspaceId"] == challenge_ws
        participant_count = await curriculum_session.scalar(
            select(func.count())
            .select_from(ChallengeParticipant)
            .where(ChallengeParticipant.challenge_id == challenge_id)
        )
        assert participant_count == 1

        copy = await curriculum_session.scalar(
            select(PublicSnapshotCopy).where(PublicSnapshotCopy.workspace_id == challenge_ws)
        )
        assert copy is not None and copy.template_id == template
        map_rows = (
            await curriculum_session.scalars(
                select(PublicSnapshotCopyTopic)
                .where(PublicSnapshotCopyTopic.copy_id == copy.id)
                .order_by(PublicSnapshotCopyTopic.position)
            )
        ).all()
        assert len(map_rows) == 3

        # One completion advances progress without completing or awarding a badge.
        first_topic = map_rows[0].private_topic_id
        curriculum_session.add(
            TopicProgress(
                roadmap_id=copy.roadmap_id,
                topic_id=first_topic,
                owner_id=learner.id,
                status="completed",
                completed_at=datetime.now(timezone.utc),
            )
        )
        await curriculum_session.commit()
        partial = await api.get(f"/api/v1/weekly-challenges/{challenge_id}")
        assert partial.json()["completedCount"] == 1
        assert partial.json()["completedAt"] is None
        assert partial.json()["badge"] is None

        # Second completion finishes the challenge and persists the badge.
        second_topic = map_rows[1].private_topic_id
        curriculum_session.add(
            TopicProgress(
                roadmap_id=copy.roadmap_id,
                topic_id=second_topic,
                owner_id=learner.id,
                status="completed",
                completed_at=datetime.now(timezone.utc),
            )
        )
        await curriculum_session.commit()
        completed = await api.get(f"/api/v1/weekly-challenges/{challenge_id}")
        assert completed.json()["completedCount"] == 2
        assert completed.json()["completedAt"] is not None
        badge = completed.json()["badge"]
        assert badge is not None
        assert badge["key"] == f"weekly-challenge:{week_key}"
        assert "Drawing sprint" in badge["label"]
        again = await api.get("/api/v1/weekly-challenges")
        again_item = next(i for i in again.json()["items"] if i["id"] == challenge_id)
        assert again_item["badge"]["earnedAt"] == badge["earnedAt"]

    async with _client(intruder_token) as api:
        # Another user cannot join into someone else's workspace.
        denied = await api.post(
            f"/api/v1/weekly-challenges/{challenge_id}/join",
            json={"workspaceId": learner_ws.id},
        )
        assert denied.status_code == 404
        # Intruder sees no participation or badge of the learner.
        listed = await api.get("/api/v1/weekly-challenges")
        item = next(i for i in listed.json()["items"] if i["id"] == challenge_id)
        assert item["joined"] is False and item["badge"] is None
        # A valid own empty workspace is accepted for the intruder's own join.
        empty_ws = await api.post("/api/v1/workspaces", json={"name": "Intruder empty"})
        assert empty_ws.status_code == 201
        empty_workspace_id = empty_ws.json()["id"]
        own = await api.post(
            f"/api/v1/weekly-challenges/{challenge_id}/join",
            json={"workspaceId": empty_workspace_id},
        )
        assert own.status_code == 200
        assert own.json()["workspaceId"] == empty_workspace_id
        assert own.json()["completedCount"] == 0

    # Persisted badge uniqueness: repeated refreshes never duplicate rows.
    await WeeklyChallengeService(curriculum_session).get_challenge(learner.id, challenge_id)
    await curriculum_session.commit()
    badges = await curriculum_session.scalar(
        select(func.count())
        .select_from(UserBadge)
        .where(
            UserBadge.user_id == learner.id,
            UserBadge.challenge_id == challenge_id,
        )
    )
    assert badges == 1

