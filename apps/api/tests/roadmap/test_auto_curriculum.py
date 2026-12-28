"""BD-122 auto-curriculum generator: deadline schedule, plans and daily unlocks."""

import uuid
from datetime import date, timedelta

import pytest
from schemas.curriculum import (
    LearningProfile,
    RoadmapRequest,
    WeeklySession,
)
from services.roadmap.daily_plan import DailyScheduleError, build_daily_schedule
from services.roadmap.generator_request import GeneratorRequestError, extend_generator_request
from services.roadmap.validation import validate_curriculum
from services.roadmap.workload import capacity_minutes, normalize_profile

START = date(2026, 12, 15)
TARGET = date(2026, 12, 20)


def deadline_profile(**overrides: object) -> LearningProfile:
    values: dict[str, object] = {
        "prompt": "Pass the AWS Solutions Architect exam in six days",
        "target_date": TARGET,
        "daily_minutes": 60,
    }
    values.update(overrides)
    return normalize_profile(RoadmapRequest(**values), today=START)


def test_schedule_splits_topics_into_daily_unlock_days(small_candidate, small_profile):
    profile = deadline_profile()
    schedule = build_daily_schedule(small_candidate, profile)
    assert len(schedule.days) == 5
    assert [day.day for day in schedule.days] == [1, 2, 3, 4, 5]
    assert [day.date.isoformat() for day in schedule.days] == [
        "2026-12-15",
        "2026-12-16",
        "2026-12-17",
        "2026-12-18",
        "2026-12-19",
    ]
    assert all(day.minutes <= 60 for day in schedule.days)
    assert sum(day.minutes for day in schedule.days) == 270
    assert {topic.topic_id: topic.unlock_day for topic in schedule.topics} == {
        "t1": 1,
        "t2": 2,
        "t3": 4,
    }
    # A split topic keeps its identity and consecutive sequence within a day.
    day_two = schedule.days[1]
    assert [(entry.topic_id, entry.minutes, entry.sequence) for entry in day_two.entries] == [
        ("t1", 30, 1),
        ("t2", 30, 0),
    ]
    assert capacity_minutes(profile) == 360


def test_schedule_rejects_empty_cyclic_and_over_capacity(small_candidate, small_profile):
    profile = deadline_profile()
    root_and_phase = [
        item for item in small_candidate.items if item.kind in {"root", "phase"}
    ]
    empty = small_candidate.model_copy(update={"items": root_and_phase, "relations": [], "resources": []})
    with pytest.raises(DailyScheduleError) as error:
        build_daily_schedule(empty, profile)
    assert error.value.code == "SCHEDULE_EMPTY"

    cyclic = small_candidate.model_copy(deep=True)
    from schemas.curriculum import CurriculumRelationData

    cyclic.relations.append(
        CurriculumRelationData(source_id="t2", target_id="t1", kind="prerequisite")
    )
    with pytest.raises(DailyScheduleError) as error:
        build_daily_schedule(cyclic, profile)
    assert error.value.code == "SCHEDULE_CYCLE"

    short = deadline_profile(target_date=START, daily_minutes=60)
    with pytest.raises(DailyScheduleError) as error:
        build_daily_schedule(small_candidate, short)
    assert error.value.code == "CAPACITY_EXCEEDED"


def test_deadline_request_validation_and_normalization():
    valid = RoadmapRequest(
        prompt="Pass the exam in six days",
        target_date=TARGET,
        daily_minutes=60,
    )
    assert extend_generator_request(valid, today=START) is valid
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(prompt="Learn drawing", target_date=TARGET), today=START
        )
    assert error.value.code == "DEADLINE_INCOMPLETE"
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(prompt="Learn drawing", daily_minutes=60), today=START
        )
    assert error.value.code == "DEADLINE_INCOMPLETE"
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(
                prompt="Learn drawing",
                target_date=date(2026, 12, 14),
                daily_minutes=60,
            ),
            today=START,
        )
    assert error.value.code == "TARGET_DATE_OUT_OF_RANGE"
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(
                prompt="Learn drawing",
                target_date=date(2027, 12, 16),
                daily_minutes=60,
            ),
            today=START,
        )
    assert error.value.code == "TARGET_DATE_OUT_OF_RANGE"
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(prompt="Learn drawing", target_date=TARGET, daily_minutes=17),
            today=START,
        )
    assert error.value.code == "DAILY_MINUTES_INVALID"
    with pytest.raises(GeneratorRequestError) as error:
        extend_generator_request(
            RoadmapRequest(prompt="Learn drawing", target_date=TARGET, daily_minutes=615),
            today=START,
        )
    assert error.value.code == "DAILY_MINUTES_INVALID"
    profile = normalize_profile(valid, today=START)
    assert profile.start_date == START
    assert profile.target_date == TARGET and profile.daily_minutes == 60
    assert profile.study_weeks == 1 and profile.weekly_minutes == 420
    # Non-deadline requests preserve existing duration/hour behavior.
    legacy = normalize_profile(
        RoadmapRequest(
            prompt="Learn drawing",
            duration={"value": 2, "unit": "weeks"},
            hours_per_week=6,
        )
    )
    assert legacy.start_date is None and legacy.target_date is None
    assert legacy.study_weeks == 2 and legacy.weekly_minutes == 360


def test_deadline_capacity_drives_validation(small_candidate, sources):
    profile = deadline_profile()
    small_candidate.items[-1].estimate_minutes = 220
    small_candidate.sessions = [
        WeeklySession(week=1, topic_id=item.id, sequence=0, minutes=item.estimate_minutes or 0)
        for item in small_candidate.items
        if item.kind == "topic" and item.path == "core"
    ]
    report = validate_curriculum(small_candidate, profile, sources)
    assert not report.valid
    assert report.capacity_minutes == 360
    assert "CAPACITY_EXCEEDED" in {issue.code for issue in report.issues}


async def test_deadline_publish_creates_plan(
    job_repo, ready_job, clock, publication, small_candidate, sources, curriculum_session
):
    from models.roadmap import AutoCurriculumPlan
    from schemas.roadmap_job import JobCheckpoint, StageResult

    profile = deadline_profile()
    validation = validate_curriculum(small_candidate, profile, sources)
    assert validation.valid
    for stage in ["understand", "research", "compose", "personalize", "validate"]:
        claim = await job_repo.claim("test-worker", clock.now())
        assert claim.stage == stage
        await job_repo.checkpoint(
            claim,
            stage,
            StageResult(
                checkpoint=JobCheckpoint(
                    profile=profile,
                    candidate=small_candidate,
                    sources=sources,
                    validation=validation,
                ),
                summary=f"{stage} finished",
            ),
        )
    claim = await job_repo.claim("test-worker", clock.now())
    assert claim.stage == "publish"
    result = await publication.publish(claim)
    plan = await curriculum_session.get(AutoCurriculumPlan, result.roadmap_id)
    assert plan is not None
    assert plan.revision_id == result.revision_id
    assert plan.start_date == START and plan.target_date == TARGET
    assert plan.daily_minutes == 60 and plan.catch_up_through_day == 0
    assert len(plan.schedule["days"]) == 5
    assert [topic["unlockDay"] for topic in plan.schedule["topics"]] == [1, 2, 4]


async def test_plan_publication_failure_is_recoverable_and_retry_succeeds(
    worker, worker_job, scripted_executor, small_candidate, sources, monkeypatch
):
    import services.roadmap.daily_plan as daily_plan
    from models.roadmap import AutoCurriculumPlan
    from services.roadmap.job_repository import JobRepository
    from services.roadmap.validation import validate_curriculum
    from sqlalchemy import select

    profile = deadline_profile()
    validation = validate_curriculum(small_candidate, profile, sources)
    for result in scripted_executor.results.values():
        result.checkpoint.profile = profile
        result.checkpoint.candidate = small_candidate
        result.checkpoint.sources = sources
        result.checkpoint.validation = validation

    from database import get_session_factory

    original = daily_plan.build_daily_schedule

    def broken(*args, **kwargs):
        raise DailyScheduleError("SCHEDULE_INVALID", "Injected schedule failure")

    monkeypatch.setattr(daily_plan, "build_daily_schedule", broken)
    for _ in range(5):
        assert await worker.run_once("worker")
    assert await worker.run_once("worker")
    async with get_session_factory()() as session:
        repo = JobRepository(session)
        failed = await repo.read(worker_job.id, worker_job.owner_id)
        assert failed.status == "failed"
        assert failed.error is not None
        assert failed.error.code == "PLAN_SCHEDULE_INVALID"
        assert failed.error.recoverable and failed.error.next_action == "retry"
        await repo.retry(worker_job.id, worker_job.owner_id)
        await session.commit()

    monkeypatch.setattr(daily_plan, "build_daily_schedule", original)
    assert await worker.run_once("worker")
    async with get_session_factory()() as session:
        done = await JobRepository(session).read(worker_job.id, worker_job.owner_id)
        assert done.status == "completed" and done.result is not None
        plan = await session.get(AutoCurriculumPlan, done.result.roadmap_id)
        assert plan is not None
        assert (
            await session.scalar(
                select(AutoCurriculumPlan).where(AutoCurriculumPlan.roadmap_id == plan.roadmap_id)
            )
            is plan
        )


async def _plan_workspace(curriculum_workspace, curriculum_session):
    from models.roadmap import AutoCurriculumPlan, Roadmap

    view = curriculum_workspace.view
    profile = deadline_profile()
    schedule = build_daily_schedule(view.candidate, profile)
    roadmap = await curriculum_session.get(Roadmap, view.roadmap_id)
    assert roadmap is not None
    roadmap.profile = profile.model_dump(mode="json")
    plan = AutoCurriculumPlan(
        roadmap_id=view.roadmap_id,
        revision_id=view.revision_id,
        start_date=START,
        target_date=TARGET,
        daily_minutes=60,
        catch_up_through_day=0,
        schedule=schedule.model_dump(mode="json", by_alias=True),
    )
    curriculum_session.add(plan)
    await curriculum_session.commit()
    return view, roadmap, plan, profile, schedule


@pytest.fixture
def frozen_today(monkeypatch):
    import services.roadmap.daily_plan as daily_plan

    def set_today(value: date):
        monkeypatch.setattr(daily_plan, "utc_today", lambda: value)

    set_today(START)
    return set_today


async def test_daily_plan_unlock_boundaries_and_catch_up(
    curriculum_workspace, curriculum_session, frozen_today
):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from services.auth_service import create_access_token

    view, *_ = await _plan_workspace(curriculum_workspace, curriculum_session)
    path = f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(curriculum_workspace.owner_id)},
    ) as client:
        frozen_today(date(2026, 12, 15))
        day_one = await client.get(path)
        assert day_one.status_code == 200
        data = day_one.json()
        assert data["totalDays"] == 5 and data["todayDay"] == 1
        assert data["effectiveDay"] == 1 and data["canCatchUp"] is True
        assert [topic["topicId"] for topic in data["todayLessons"]] == ["t1"]
        assert {topic["topicId"]: topic["unlocked"] for topic in data["topics"]} == {
            "t1": True,
            "t2": False,
            "t3": False,
        }
        assert data["days"][0]["locked"] is False and data["days"][1]["locked"] is True
        assert data["overdueLessons"] == []

        frozen_today(date(2026, 12, 16))
        day_two = (await client.get(path)).json()
        assert day_two["effectiveDay"] == 2
        assert [topic["topicId"] for topic in day_two["todayLessons"]] == [
            "t1",
            "t2",
        ]
        assert [topic["topicId"] for topic in day_two["overdueLessons"]] == ["t1"]
        assert next(t for t in day_two["topics"] if t["topicId"] == "t2")["unlocked"]

        frozen_today(date(2026, 12, 17))
        day_three = (await client.get(path)).json()
        assert day_three["effectiveDay"] == 3
        assert not next(t for t in day_three["topics"] if t["topicId"] == "t3")["unlocked"]
        caught_up = await client.post(f"{path}/catch-up")
        assert caught_up.status_code == 200
        caught = caught_up.json()
        assert caught["effectiveDay"] == 4 and caught["catchUpThroughDay"] == 4
        assert next(t for t in caught["topics"] if t["topicId"] == "t3")["unlocked"]
        again = (await client.post(f"{path}/catch-up")).json()
        assert again["effectiveDay"] == 5 and again["fullyUnlocked"] is True
        assert again["canCatchUp"] is False
        final = await client.post(f"{path}/catch-up")
        assert final.status_code == 409
        assert final.json()["error"]["code"] == "PLAN_FULLY_UNLOCKED"


async def test_daily_plan_progress_persistence_and_locked_rejection(
    curriculum_workspace, curriculum_session, frozen_today
):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from services.auth_service import create_access_token

    view, *_ = await _plan_workspace(curriculum_workspace, curriculum_session)
    base = f"/api/v1/workspaces/{view.workspace_id}/roadmap"
    frozen_today(date(2026, 12, 15))
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(curriculum_workspace.owner_id)},
    ) as client:
        # Day 1: t2 is locked for both progress writes and lesson starts.
        locked_progress = await client.patch(
            f"{base}/topics/t2/progress", json={"status": "completed"}
        )
        assert locked_progress.status_code == 409
        assert locked_progress.json()["error"]["code"] == "TOPIC_LOCKED"
        locked_session = await client.post(
            f"{base}/topics/t2/sessions",
            json={"fresh": False},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert locked_session.status_code == 409
        assert locked_session.json()["error"]["code"] == "TOPIC_LOCKED"

        frozen_today(date(2026, 12, 16))
        completed = await client.patch(
            f"{base}/topics/t1/progress", json={"status": "completed"}
        )
        assert completed.status_code == 200
        plan = (await client.get(f"{base}/daily-plan")).json()
        t1 = next(topic for topic in plan["topics"] if topic["topicId"] == "t1")
        assert t1["status"] == "completed" and t1["overdue"] is False
        assert "t1" not in [topic["topicId"] for topic in plan["overdueLessons"]]

        # t2 is unlocked on day 2 (also reachable by catch-up from day 1).
        opened = await client.post(
            f"{base}/topics/t2/sessions",
            json={"fresh": False},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert opened.status_code == 201


async def test_daily_plan_permissions_and_absent_plan(
    curriculum_workspace, curriculum_session, frozen_today, worker_job
):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from models.user import User, WorkspaceMember
    from services.auth_service import create_access_token

    view = curriculum_workspace.view
    await curriculum_session.commit()
    owner_client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(curriculum_workspace.owner_id)},
    )
    async with owner_client as client:
        missing = await client.get(
            f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan"
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "PLAN_NOT_FOUND"

    await _plan_workspace(curriculum_workspace, curriculum_session)
    viewer_id = f"usr_{uuid.uuid4().hex[:10]}"
    curriculum_session.add(
        User(
            id=viewer_id,
            email=f"{viewer_id}@example.com",
            full_name="Viewer",
            provider="local",
        )
    )
    curriculum_session.add(
        WorkspaceMember(workspace_id=view.workspace_id, user_id=viewer_id, role="viewer")
    )
    await curriculum_session.commit()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(viewer_id)},
    ) as viewer_client:
        read = await viewer_client.get(
            f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan"
        )
        assert read.status_code == 200
        denied = await viewer_client.post(
            f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan/catch-up"
        )
        assert denied.status_code == 403
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anonymous:
        assert (
            await anonymous.get(f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan")
        ).status_code == 401
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(worker_job.owner_id)},
    ) as outsider:
        assert (
            await outsider.get(f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan")
        ).status_code == 404


async def test_active_revision_edit_refreshes_schedule_and_preserves_dates(
    curriculum_workspace, curriculum_session, frozen_today
):
    from models.roadmap import AutoCurriculumPlan
    from schemas.roadmap_edit import EditRequest, RemoveTopic, UpdateItem
    from services.roadmap.revision_service import RevisionService

    view, *_ = await _plan_workspace(curriculum_workspace, curriculum_session)
    plan = await curriculum_session.get(AutoCurriculumPlan, view.roadmap_id)
    assert plan is not None
    plan.catch_up_through_day = 2
    await curriculum_session.commit()
    result = await RevisionService(curriculum_session).edit(
        view.workspace_id,
        curriculum_workspace.owner_id,
        EditRequest(
            base_revision_id=view.revision_id,
            patches=[
                UpdateItem(op="update_item", item_id="t3", estimate_minutes=180),
                UpdateItem(op="update_item", item_id="t2", estimate_minutes=60),
            ],
        ),
    )
    await curriculum_session.commit()
    await curriculum_session.refresh(plan)
    assert plan.revision_id == result.revision_id
    assert plan.start_date == START and plan.target_date == TARGET
    assert plan.daily_minutes == 60 and plan.catch_up_through_day == 2
    schedule = plan.schedule
    assert len(schedule["days"]) == 6
    assert [topic["topicId"] for topic in schedule["topics"]] == ["t1", "t2", "t3"]

    removed = await RevisionService(curriculum_session).edit(
        view.workspace_id,
        curriculum_workspace.owner_id,
        EditRequest(
            base_revision_id=result.revision_id,
            patches=[RemoveTopic(op="remove_topic", item_id="t3")],
        ),
    )
    await curriculum_session.commit()
    await curriculum_session.refresh(plan)
    assert plan.revision_id == removed.revision_id
    assert [topic["topicId"] for topic in plan.schedule["topics"]] == ["t1", "t2"]
    assert plan.catch_up_through_day == 2


async def test_jobs_api_rejects_invalid_deadline_requests(auth_client):
    future_date = (date.today() + timedelta(days=30)).isoformat()
    for payload, code in [
        ({"prompt": "Learn drawing", "targetDate": future_date}, "DEADLINE_INCOMPLETE"),
        ({"prompt": "Learn drawing", "dailyMinutes": 60}, "DEADLINE_INCOMPLETE"),
        (
            {"prompt": "Learn drawing", "targetDate": "2020-01-01", "dailyMinutes": 60},
            "TARGET_DATE_OUT_OF_RANGE",
        ),
        (
            {"prompt": "Learn drawing", "targetDate": future_date, "dailyMinutes": 17},
            "DAILY_MINUTES_INVALID",
        ),
    ]:
        response = await auth_client.post(
            "/api/v1/roadmap/jobs",
            json=payload,
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == code


async def test_non_deadline_plan_read_returns_typed_not_found(
    curriculum_workspace, curriculum_session, frozen_today
):
    from httpx import ASGITransport, AsyncClient
    from main import app
    from services.auth_service import create_access_token

    view = curriculum_workspace.view
    await curriculum_session.commit()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(curriculum_workspace.owner_id)},
    ) as client:
        response = await client.get(
            f"/api/v1/workspaces/{view.workspace_id}/roadmap/daily-plan"
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PLAN_NOT_FOUND"
