"""Onboarding goal-setting flow: state, skip, idempotency, completion, failure."""

import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from schemas.curriculum import CurriculumCandidate, RoadmapRequest, SourceData
from schemas.roadmap_job import JobCheckpoint, StageResult
from services.roadmap.validation import validate_curriculum
from services.roadmap.worker import RoadmapWorker
from services.roadmap.workload import normalize_profile

INSTRUCTIONAL_DRAWING_EVIDENCE = (
    "Practise contour lines by observing the boundary of an object, then compare "
    "proportions and draw simple forms from direct observation."
)


@pytest.fixture(autouse=True)
def no_embedding_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "services.semantic_service.SemanticService.compute_and_save_node_embedding", AsyncMock()
    )


@pytest.fixture
async def make_client():
    created_clients: list[AsyncClient] = []
    created_ids: list[str] = []

    async def _make(prefix: str = "onboarding") -> AsyncClient:
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"{prefix}_{uuid.uuid4().hex[:8]}@example.com",
                "password": "StrongPassword123!",
                "fullName": "Onboarding Learner",
            },
        )
        assert response.status_code == 201
        created_clients.append(client)
        created_ids.append(response.json()["user"]["id"])
        return client

    yield _make
    for created in created_clients:
        await created.aclose()
    if created_ids:
        from database import get_session_factory
        from models.user import User
        from sqlalchemy import delete

        async with get_session_factory()() as session:
            await session.execute(delete(User).where(User.id.in_(created_ids)))
            await session.commit()


@pytest.fixture
async def client(make_client):
    return await make_client()


@pytest.fixture
def scripted_results():
    fixture_path = Path(__file__).parent / "roadmap" / "fixtures" / "intro-curriculum.json"
    candidate = CurriculumCandidate.model_validate_json(fixture_path.read_text())
    for resource in candidate.resources:
        resource.evidence_excerpt = INSTRUCTIONAL_DRAWING_EVIDENCE
        resource.objective_index = 0
    profile = normalize_profile(
        RoadmapRequest(
            prompt="Learn beginner drawing through short practical exercises",
            hours_per_week=6,
            duration={"value": 2, "unit": "weeks"},
        )
    )
    sources = [
        SourceData(
            id=f"s{i}",
            title=f"Drawing source {i}",
            url=f"https://example.com/drawing-{i}",
            reference_id=None,
            locator="section:practice",
            verified_at=datetime.now(timezone.utc),
            status="inspected",
            access="free",
            kind="article",
            evidence=INSTRUCTIONAL_DRAWING_EVIDENCE,
            provenance={"testFixture": True},
        )
        for i in (1, 2)
    ]
    checkpoint = JobCheckpoint(
        profile=profile,
        candidate=candidate,
        sources=sources,
        validation=validate_curriculum(candidate, profile, sources),
    )
    return {
        stage: StageResult(checkpoint=checkpoint, summary=f"{stage} finished")
        for stage in ["understand", "research", "compose", "personalize", "validate"]
    }


class ScriptedStageExecutor:
    def __init__(self, results):
        self.results = results
        self.calls: list[str] = []

    async def run(self, stage, job, claim):
        self.calls.append(stage)
        return self.results[stage].model_copy(deep=True)


async def _run_worker_to_completion(results) -> ScriptedStageExecutor:
    from database import get_session_factory

    executor = ScriptedStageExecutor(results)
    worker = RoadmapWorker(
        get_session_factory(), executor, heartbeat_interval=0.01
    )
    for _ in range(8):
        worked = await worker.run_once("onboarding-test-worker")
        if not worked:
            break
    return executor


async def test_onboarding_endpoints_require_authentication() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        read = await anonymous.get("/api/v1/onboarding")
        submit = await anonymous.post(
            "/api/v1/onboarding",
            json={"goal": "Learn practical backend engineering", "level": "beginner", "minutesPerDay": 30},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        skip = await anonymous.post("/api/v1/onboarding/skip")
    assert read.status_code == 401
    assert submit.status_code == 401
    assert skip.status_code == 401


async def test_new_account_has_auto_workspace_but_still_needs_onboarding(
    client: AsyncClient,
) -> None:
    workspaces = await client.get("/api/v1/workspaces")
    assert workspaces.status_code == 200
    assert len(workspaces.json()["workspaces"]) >= 1

    state = await client.get("/api/v1/onboarding")
    assert state.status_code == 200
    body = state.json()
    assert body["needsOnboarding"] is True
    assert body["status"] == "not_started"
    assert body["roadmapJobId"] is None
    assert body["workspaceId"] is None


async def test_skip_persists_and_is_not_regated(
    client: AsyncClient, make_client
) -> None:
    skipped = await client.post("/api/v1/onboarding/skip")
    assert skipped.status_code == 200
    body = skipped.json()
    assert body["status"] == "skipped"
    assert body["needsOnboarding"] is False

    reloaded = (await client.get("/api/v1/onboarding")).json()
    assert reloaded["status"] == "skipped"
    assert reloaded["needsOnboarding"] is False

    # Skip is idempotent and never changes another account.
    again = await client.post("/api/v1/onboarding/skip")
    assert again.json()["status"] == "skipped"
    other = await make_client("onboarding-other")
    other_state = (await other.get("/api/v1/onboarding")).json()
    assert other_state["needsOnboarding"] is True
    assert other_state["status"] == "not_started"

    # A skipped learner can still choose to complete onboarding later.
    resumed = await client.post(
        "/api/v1/onboarding",
        json={
            "goal": "Learn practical backend engineering",
            "level": "beginner",
            "minutesPerDay": 30,
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert resumed.status_code == 202
    assert resumed.json()["status"] == "in_progress"


async def test_onboarding_validation_and_conflict_states(client: AsyncClient) -> None:
    short_goal = await client.post(
        "/api/v1/onboarding",
        json={"goal": "short", "level": "beginner", "minutesPerDay": 30},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert short_goal.status_code == 422

    bad_minutes = await client.post(
        "/api/v1/onboarding",
        json={"goal": "Learn practical backend engineering", "level": "beginner", "minutesPerDay": 20},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert bad_minutes.status_code == 422

    unknown_template = await client.post(
        "/api/v1/onboarding",
        json={
            "goal": "Learn practical backend engineering",
            "level": "beginner",
            "minutesPerDay": 30,
            "careerTemplateId": "not-a-template",
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert unknown_template.status_code == 422
    assert unknown_template.json()["error"]["code"] == "CAREER_TEMPLATE_UNKNOWN"

    bad_key = await client.post(
        "/api/v1/onboarding",
        json={"goal": "Learn practical backend engineering", "level": "beginner", "minutesPerDay": 30},
        headers={"Idempotency-Key": "not-a-uuid"},
    )
    assert bad_key.status_code == 422

    key = str(uuid.uuid4())
    payload = {"goal": "Learn practical backend engineering", "level": "beginner", "minutesPerDay": 15}
    first = await client.post("/api/v1/onboarding", json=payload, headers={"Idempotency-Key": key})
    assert first.status_code == 202
    job_id = first.json()["roadmapJobId"]
    assert job_id
    assert first.json()["workspaceId"] is None
    assert first.json()["job"]["status"] == "queued"

    replay = await client.post("/api/v1/onboarding", json=payload, headers={"Idempotency-Key": key})
    assert replay.status_code == 202
    assert replay.json()["roadmapJobId"] == job_id

    mismatch = await client.post(
        "/api/v1/onboarding",
        json={**payload, "level": "advanced"},
        headers={"Idempotency-Key": key},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "IDEMPOTENCY_MISMATCH"

    conflict = await client.post(
        "/api/v1/onboarding",
        json={**payload, "goal": "Learn a different backend topic"},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "ACTIVE_JOB_EXISTS"

    jobs = (await client.get("/api/v1/roadmap/jobs")).json()
    assert [job["id"] for job in jobs] == [job_id]
    state = (await client.get("/api/v1/onboarding")).json()
    assert state["roadmapJobId"] == job_id
    assert state["goal"] == payload["goal"]


async def test_onboarding_template_job_completes_and_persists_provenance(
    client: AsyncClient, scripted_results
) -> None:
    submitted = await client.post(
        "/api/v1/onboarding",
        json={
            "goal": "Master backend engineering",
            "level": "intermediate",
            "minutesPerDay": 60,
            "careerTemplateId": "backend-engineer",
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert submitted.status_code == 202
    state = submitted.json()
    job_id = state["roadmapJobId"]
    assert state["careerTemplateId"] == "backend-engineer"
    assert state["level"] == "intermediate"
    assert state["minutesPerDay"] == 60
    assert state["status"] == "in_progress"

    from database import get_session_factory
    from models.roadmap_job import RoadmapJob
    from sqlalchemy import select

    async with get_session_factory()() as session:
        row = await session.scalar(select(RoadmapJob).where(RoadmapJob.id == job_id))
        assert row is not None
        owner_id = row.owner_id
        stored = RoadmapRequest.model_validate(row.request)
        assert stored.career_template_id == "backend-engineer"
        assert str(stored.hours_per_week.normalize()) == "7"

    # Carry the persisted request provenance into the scripted checkpoint, as the
    # real understand stage derives its profile from the job request.
    for result in scripted_results.values():
        result.checkpoint.profile = result.checkpoint.profile.model_copy(
            update={"career_template_id": "backend-engineer"}
        )

    executor = await _run_worker_to_completion(scripted_results)
    assert executor.calls == [
        "understand",
        "research",
        "compose",
        "personalize",
        "validate",
    ]

    job = (await client.get(f"/api/v1/roadmap/jobs/{job_id}")).json()
    assert job["status"] == "completed"
    workspace_id = job["result"]["workspaceId"]

    completed = (await client.get("/api/v1/onboarding")).json()
    assert completed["status"] == "completed"
    assert completed["workspaceId"] == workspace_id
    assert completed["roadmapJobId"] == job_id
    assert completed["needsOnboarding"] is False
    assert completed["job"]["status"] == "completed"

    curriculum = await client.get(f"/api/v1/workspaces/{workspace_id}/roadmap")
    assert curriculum.status_code == 200
    assert curriculum.json()["profile"]["careerTemplateId"] == "backend-engineer"

    # Completing/skipping never downgrades a completed onboarding profile.
    skipped = await client.post("/api/v1/onboarding/skip")
    assert skipped.status_code == 200
    assert skipped.json()["status"] == "completed"

    # Existing users (owning a roadmap) are not gated even without an onboarding row.
    from models.onboarding import UserOnboardingProfile
    from sqlalchemy import delete

    async with get_session_factory()() as session:
        await session.execute(
            delete(UserOnboardingProfile).where(UserOnboardingProfile.user_id == owner_id)
        )
        await session.commit()

    existing = (await client.get("/api/v1/onboarding")).json()
    assert existing["needsOnboarding"] is False
    assert existing["status"] == "not_started"


async def test_unconfigured_provider_fails_honestly_and_recovers_on_retry(
    client: AsyncClient, scripted_results
) -> None:
    submitted = await client.post(
        "/api/v1/onboarding",
        json={
            "goal": "Learn practical backend engineering",
            "level": "beginner",
            "minutesPerDay": 30,
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert submitted.status_code == 202
    job_id = submitted.json()["roadmapJobId"]

    from config import Settings
    from database import get_session_factory
    from models.roadmap import Roadmap
    from models.roadmap_job import RoadmapJob
    from services.roadmap.stages import RoadmapStageExecutor
    from sqlalchemy import select

    settings = Settings(
        DEFAULT_PROVIDER="openai",
        OPENAI_API_KEY=None,
        ANTHROPIC_API_KEY=None,
        DEEPSEEK_API_KEY=None,
        GEMINI_API_KEY=None,
        GOOGLE_API_KEY=None,
    )
    worker = RoadmapWorker(
        get_session_factory(),
        RoadmapStageExecutor(get_session_factory(), settings=settings),
        settings=settings,
        heartbeat_interval=0.01,
    )
    assert await worker.run_once("onboarding-fail-worker") is True

    failed = (await client.get(f"/api/v1/roadmap/jobs/{job_id}")).json()
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "MODEL_NOT_CONFIGURED"
    assert failed["error"]["recoverable"] is True
    assert failed["error"]["nextAction"] == "retry"

    failed_state = (await client.get("/api/v1/onboarding")).json()
    assert failed_state["status"] == "in_progress"
    assert failed_state["workspaceId"] is None
    assert failed_state["job"]["status"] == "failed"

    async with get_session_factory()() as session:
        job_row = await session.scalar(select(RoadmapJob).where(RoadmapJob.id == job_id))
        assert job_row is not None
        roadmap = await session.scalar(
            select(Roadmap.id).where(Roadmap.owner_id == job_row.owner_id).limit(1)
        )
        assert roadmap is None

    retried = await client.post(f"/api/v1/roadmap/jobs/{job_id}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "queued"
    assert retried.json()["startupReady"] is True

    await _run_worker_to_completion(scripted_results)
    completed = (await client.get("/api/v1/onboarding")).json()
    assert completed["status"] == "completed"
    assert completed["workspaceId"] == completed["job"]["result"]["workspaceId"]
