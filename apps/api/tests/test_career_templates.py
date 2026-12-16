"""Career path templates: curated catalog, previews, provenance, and job API."""

import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from schemas.curriculum import RoadmapRequest
from services.roadmap.career_templates import (
    MINUTES_PER_DAY_TO_HOURS,
    CareerTemplateError,
    build_request_from_onboarding,
    get_career_template,
    list_career_templates,
)
from services.roadmap.generator_request import GeneratorRequestError, extend_generator_request

TEMPLATE_IDS = {"backend-engineer", "ai-engineer", "full-stack", "data-scientist"}


@pytest.fixture
async def make_client():
    created_clients: list[AsyncClient] = []
    created_ids: list[str] = []

    async def _make(prefix: str = "templates") -> AsyncClient:
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": f"{prefix}_{uuid.uuid4().hex[:8]}@example.com",
                "password": "StrongPassword123!",
                "fullName": "Template Learner",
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
async def db_session():
    from database import get_session_factory

    async with get_session_factory()() as session:
        try:
            yield session
        finally:
            await session.rollback()


def test_catalog_has_the_four_required_structured_templates() -> None:
    templates = list_career_templates()
    assert {template.id for template in templates} == TEMPLATE_IDS
    assert len(templates) == 4
    for template in templates:
        assert template.phases and template.topics
        assert template.summary and template.outcome
        phase_ids = {phase.id for phase in template.phases}
        topic_by_id = {topic.id: topic for topic in template.topics}
        assert all(topic.phase_id in phase_ids for topic in template.topics)
        for phase in template.phases:
            assert phase.topic_ids
            for topic_id in phase.topic_ids:
                assert topic_by_id[topic_id].phase_id == phase.id
        for topic in template.topics:
            assert topic.estimated_minutes > 0
            for prerequisite in topic.prerequisites:
                assert prerequisite in topic_by_id
                assert prerequisite != topic.id
        assert get_career_template(template.id) == template
    assert get_career_template("does-not-exist") is None


@pytest.mark.parametrize(
    "minutes,hours",
    [(15, "2.0"), (30, "3.5"), (60, "7.0")],
)
def test_minutes_per_day_map_to_allowed_half_hour_capacity(minutes: int, hours: str) -> None:
    assert MINUTES_PER_DAY_TO_HOURS[minutes] == Decimal(hours)
    request = build_request_from_onboarding(
        goal="Become a backend engineer",
        level="beginner",
        minutes_per_day=minutes,
        template_id="backend-engineer",
    )
    assert str(request.hours_per_week) == hours
    assert request.hours_per_week % Decimal("0.5") == 0
    assert request.career_template_id == "backend-engineer"


def test_level_seeds_known_skills_without_dropping_goal_or_template_context() -> None:
    beginner = build_request_from_onboarding(
        goal="Become a backend engineer",
        level="beginner",
        minutes_per_day=30,
        template_id="backend-engineer",
    )
    advanced = build_request_from_onboarding(
        goal="Become a backend engineer",
        level="advanced",
        minutes_per_day=30,
        template_id="backend-engineer",
    )
    assert beginner.prompt == "Become a backend engineer"
    assert beginner.level == "beginner"
    assert beginner.known_skills == []
    assert advanced.level == "advanced"
    assert advanced.known_skills
    assert advanced.career_template_id == "backend-engineer"
    assert advanced.background and "Backend Engineer" in advanced.background
    assert advanced.outcome and "backend" in advanced.outcome.lower()


def test_goal_or_template_is_required_for_mapping() -> None:
    with pytest.raises(CareerTemplateError) as no_input:
        build_request_from_onboarding(
            goal="", level="beginner", minutes_per_day=30, template_id=None
        )
    assert no_input.value.code == "GOAL_INVALID"
    with pytest.raises(CareerTemplateError):
        build_request_from_onboarding(
            goal="short", level="beginner", minutes_per_day=30, template_id="backend-engineer"
        )
    derived = build_request_from_onboarding(
        goal="", level="beginner", minutes_per_day=30, template_id="ai-engineer"
    )
    assert "AI Engineer" in derived.prompt
    assert derived.career_template_id == "ai-engineer"


def test_unknown_career_template_provenance_is_rejected_loudly() -> None:
    request = RoadmapRequest(prompt="Learn practical backend engineering", career_template_id="nope")
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(request)
    assert error.value.code == "CAREER_TEMPLATE_UNKNOWN"


async def test_templates_require_authentication() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        listing = await anonymous.get("/api/v1/career-templates")
        detail = await anonymous.get("/api/v1/career-templates/backend-engineer")
    assert listing.status_code == 401
    assert detail.status_code == 401


async def test_list_and_preview_templates(client: AsyncClient) -> None:
    listing = await client.get("/api/v1/career-templates")
    assert listing.status_code == 200
    items = listing.json()
    assert {item["id"] for item in items} == TEMPLATE_IDS
    backend = next(item for item in items if item["id"] == "backend-engineer")
    assert "Python" in backend["summary"] or "Python" in backend["outcome"] or any(
        "Python" in phase["title"] for phase in backend["phases"]
    )
    assert all("prerequisites" in topic for topic in backend["topics"])

    detail = await client.get("/api/v1/career-templates/ai-engineer")
    assert detail.status_code == 200
    body = detail.json()
    assert body["id"] == "ai-engineer"
    assert any(topic["id"] == "retrieval-augmented-generation" for topic in body["topics"])

    missing = await client.get("/api/v1/career-templates/unknown-path")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "CAREER_TEMPLATE_NOT_FOUND"


@pytest.mark.parametrize("template_id", sorted(TEMPLATE_IDS))
async def test_every_template_creates_a_valid_roadmap_job_with_provenance(
    template_id: str, db_session, make_client
) -> None:
    client = await make_client(f"tpl-{template_id}")
    try:
        response = await client.post(
            f"/api/v1/career-templates/{template_id}/roadmap",
            json={"level": "intermediate", "minutesPerDay": 30},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert response.status_code == 202
        job = response.json()
        assert job["status"] == "queued" and job["startupReady"] is True
        assert job["operation"] == "generate"
        assert "careerTemplateId" not in job

        from models.roadmap_job import RoadmapJob
        from sqlalchemy import select

        row = await db_session.scalar(select(RoadmapJob).where(RoadmapJob.id == job["id"]))
        assert row is not None
        request = RoadmapRequest.model_validate(row.request)
        assert request.career_template_id == template_id
        assert request.level == "intermediate"
        assert str(request.hours_per_week.normalize()) == "3.5"
        assert request.title and request.prompt
        assert request.known_skills

        onboarding = (await client.get("/api/v1/onboarding")).json()
        assert onboarding["roadmapJobId"] == job["id"]
        assert onboarding["careerTemplateId"] == template_id
        assert onboarding["minutesPerDay"] == 30
        assert onboarding["level"] == "intermediate"
        assert onboarding["status"] == "in_progress"
        assert onboarding["needsOnboarding"] is False

        # Release the active job slot so this user's next request is not blocked.
        canceled = await client.post(f"/api/v1/roadmap/jobs/{job['id']}/cancel")
        assert canceled.status_code == 200
    finally:
        await client.aclose()


async def test_template_roadmap_idempotency_conflicts_and_rollback(client: AsyncClient) -> None:
    key = str(uuid.uuid4())
    body = {"level": "beginner", "minutesPerDay": 15, "goal": "Become a backend engineer"}
    first = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap",
        json=body,
        headers={"Idempotency-Key": key},
    )
    assert first.status_code == 202
    job_id = first.json()["id"]

    replay = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap",
        json=body,
        headers={"Idempotency-Key": key},
    )
    assert replay.status_code == 202
    assert replay.json()["id"] == job_id

    mismatch = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap",
        json={**body, "level": "advanced"},
        headers={"Idempotency-Key": key},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "IDEMPOTENCY_MISMATCH"

    conflict = await client.post(
        "/api/v1/career-templates/ai-engineer/roadmap",
        json=body,
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "ACTIVE_JOB_EXISTS"

    jobs = (await client.get("/api/v1/roadmap/jobs")).json()
    assert [job["id"] for job in jobs] == [job_id]
    onboarding = (await client.get("/api/v1/onboarding")).json()
    assert onboarding["roadmapJobId"] == job_id
    assert onboarding["careerTemplateId"] == "backend-engineer"


async def test_template_roadmap_validation_and_unknown_template(client: AsyncClient) -> None:
    missing = await client.post(
        "/api/v1/career-templates/unknown-template/roadmap",
        json={"level": "beginner", "minutesPerDay": 30},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "CAREER_TEMPLATE_NOT_FOUND"

    bad_minutes = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap",
        json={"level": "beginner", "minutesPerDay": 20},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert bad_minutes.status_code == 422

    short_goal = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap",
        json={"goal": "short"},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert short_goal.status_code == 422

    missing_key = await client.post(
        "/api/v1/career-templates/backend-engineer/roadmap", json={"level": "beginner"}
    )
    assert missing_key.status_code == 422

    unknown_provenance = await client.post(
        "/api/v1/roadmap/jobs",
        json={
            "prompt": "Learn practical backend engineering",
            "careerTemplateId": "unknown-template",
        },
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert unknown_provenance.status_code == 422
    assert unknown_provenance.json()["error"]["code"] == "CAREER_TEMPLATE_UNKNOWN"
