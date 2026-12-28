"""Deterministic daily schedule, persistence, reads and unlock enforcement.

The scheduler consumes the existing prerequisite-first core topic order and
splits each topic's estimate across days of the learner's daily budget. Server
UTC dates are authoritative for unlock boundaries; catch-up advances the
persisted effective day one step at a time.
"""

from collections.abc import Callable
from datetime import date, timedelta

from errors import RoadmapHTTPError
from models.roadmap import AutoCurriculumPlan, Roadmap, utc_now
from pydantic import ValidationError
from schemas.curriculum import (
    CurriculumCandidate,
    DailyPlanData,
    DailyPlanDayData,
    DailyPlanEntryData,
    DailyPlanTopicData,
    DailyScheduleData,
    DailyScheduleDay,
    DailyScheduleEntry,
    DailyScheduleTopic,
    LearningProfile,
    TopicProgressData,
)
from schemas.roadmap_job import JobError
from services.roadmap.curriculum_repository import CurriculumRepository
from services.roadmap.progress import ProgressService
from services.roadmap.workload import (
    WorkloadError,
    has_deadline,
    selected_core_topics,
    utc_today,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class DailyScheduleError(ValueError):
    def __init__(self, code: str, message: str | None = None) -> None:
        self.code = code
        super().__init__(message or code)


def build_daily_schedule(
    candidate: CurriculumCandidate, profile: LearningProfile
) -> DailyScheduleData:
    """Split the selected core path into daily unlock days, rejecting bad plans."""
    if (
        profile.start_date is None
        or profile.target_date is None
        or profile.daily_minutes is None
    ):
        raise DailyScheduleError(
            "DEADLINE_MISSING", "A deadline plan needs a start date, target date and daily time"
        )
    daily = profile.daily_minutes
    if not 15 <= daily <= 600 or daily % 15:
        raise DailyScheduleError(
            "INVALID_DAILY_MINUTES", "Choose 15–600 daily minutes in 15-minute steps"
        )
    deadline_days = (profile.target_date - profile.start_date).days + 1
    if deadline_days < 1:
        raise DailyScheduleError(
            "INVALID_DEADLINE", "Choose a target date on or after the plan start date"
        )
    try:
        topics = selected_core_topics(candidate)
    except WorkloadError as error:
        if error.code == "ORDER_CYCLE":
            raise DailyScheduleError(
                "SCHEDULE_CYCLE", "The core path has a prerequisite cycle and cannot be scheduled"
            ) from None
        raise DailyScheduleError(error.code) from None
    if not topics:
        raise DailyScheduleError("SCHEDULE_EMPTY", "The core path has no actionable topics")
    day_number = 1
    used = 0
    day_entries: dict[int, list[DailyScheduleEntry]] = {}
    topic_starts: list[DailyScheduleTopic] = []
    for topic in topics:
        remaining = topic.estimate_minutes or 0
        if remaining <= 0:
            raise DailyScheduleError(
                "SCHEDULE_INVALID", f"Topic {topic.id} needs a positive effort estimate"
            )
        sequence = 0
        unlocked_day: int | None = None
        while remaining > 0:
            if used >= daily:
                day_number += 1
                used = 0
            if day_number > deadline_days:
                raise DailyScheduleError(
                    "CAPACITY_EXCEEDED",
                    "The core path cannot fit before the target date at this daily study time",
                )
            minutes = min(remaining, daily - used)
            day_entries.setdefault(day_number, []).append(
                DailyScheduleEntry(topic_id=topic.id, minutes=minutes, sequence=sequence)
            )
            unlocked_day = unlocked_day or day_number
            remaining -= minutes
            used += minutes
            sequence += 1
        total = topic.estimate_minutes or 0
        assert unlocked_day is not None
        topic_starts.append(
            DailyScheduleTopic(
                topic_id=topic.id,
                unlock_day=unlocked_day,
                unlock_date=profile.start_date + timedelta(days=unlocked_day - 1),
                minutes=total,
            )
        )
    total_days = max(day_entries)
    days = [
        DailyScheduleDay(
            day=number,
            date=profile.start_date + timedelta(days=number - 1),
            minutes=sum(entry.minutes for entry in day_entries.get(number, [])),
            entries=day_entries.get(number, []),
        )
        for number in range(1, total_days + 1)
    ]
    return DailyScheduleData(days=days, topics=topic_starts)


async def create_plan(
    session: AsyncSession,
    *,
    roadmap_id: str,
    revision_id: str,
    profile: LearningProfile,
    candidate: CurriculumCandidate,
) -> AutoCurriculumPlan | None:
    if not has_deadline(profile):
        return None
    if profile.start_date is None or profile.target_date is None or profile.daily_minutes is None:
        raise DailyScheduleError(
            "DEADLINE_MISSING", "A deadline profile needs a start date, target date and daily time"
        )
    schedule = build_daily_schedule(candidate, profile)
    row = AutoCurriculumPlan(
        roadmap_id=roadmap_id,
        revision_id=revision_id,
        start_date=profile.start_date,
        target_date=profile.target_date,
        daily_minutes=profile.daily_minutes,
        catch_up_through_day=0,
        schedule=schedule.model_dump(mode="json", by_alias=True),
    )
    session.add(row)
    await session.flush()
    return row


async def refresh_active_plan(
    session: AsyncSession,
    *,
    roadmap_id: str,
    revision_id: str,
    candidate: CurriculumCandidate,
    profile: LearningProfile,
) -> AutoCurriculumPlan | None:
    """Recompute the persisted schedule when the active revision changes."""
    row = await session.scalar(
        select(AutoCurriculumPlan)
        .where(AutoCurriculumPlan.roadmap_id == roadmap_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        return None
    schedule_profile = profile.model_copy(
        update={
            "start_date": row.start_date,
            "target_date": row.target_date,
            "daily_minutes": row.daily_minutes,
        }
    )
    schedule = build_daily_schedule(candidate, schedule_profile)
    row.revision_id = revision_id
    row.schedule = schedule.model_dump(mode="json", by_alias=True)
    row.updated_at = utc_now()
    await session.flush()
    return row


def _schedule(plan: AutoCurriculumPlan) -> DailyScheduleData:
    try:
        return DailyScheduleData.model_validate(plan.schedule)
    except ValidationError:
        raise DailyScheduleError(
            "SCHEDULE_INVALID", "The saved daily schedule is no longer readable"
        ) from None


def today_day_number(plan: AutoCurriculumPlan, total_days: int, today: date) -> int:
    day = (today - plan.start_date).days + 1
    return min(max(day, 1), max(total_days, 1))


def effective_day_number(
    plan: AutoCurriculumPlan, total_days: int, today: date
) -> int:
    return min(
        max(today_day_number(plan, total_days, today), plan.catch_up_through_day),
        max(total_days, 1),
    )


async def locked_topic_info(
    session: AsyncSession,
    roadmap: Roadmap,
    topic_id: str,
    *,
    today: date | None = None,
) -> tuple[bool, date | None]:
    """Return ``(locked, unlock_date)`` for one topic on a deadline roadmap."""
    plan = await session.get(AutoCurriculumPlan, roadmap.id)
    if plan is None:
        return False, None
    try:
        schedule = _schedule(plan)
    except DailyScheduleError:
        return False, None
    if not schedule.days:
        return False, None
    current = today or utc_today()
    effective = effective_day_number(plan, len(schedule.days), current)
    topic = next((item for item in schedule.topics if item.topic_id == topic_id), None)
    if topic is None or topic.unlock_day <= effective:
        return False, None
    return True, topic.unlock_date


def topic_locked_error(unlock_date: date | None) -> RoadmapHTTPError:
    message = (
        f"This topic unlocks on {unlock_date.isoformat()}. Catch up or wait for its day."
        if unlock_date is not None
        else "This topic is not unlocked yet."
    )
    return RoadmapHTTPError(
        409,
        JobError(
            code="TOPIC_LOCKED",
            message=message,
            recoverable=True,
            next_action="retry",
        ),
    )


def plan_not_found() -> RoadmapHTTPError:
    return RoadmapHTTPError(
        404,
        JobError(
            code="PLAN_NOT_FOUND",
            message="This roadmap has no deadline plan",
            recoverable=False,
            next_action="new_run",
        ),
    )


class DailyPlanService:
    def __init__(
        self, session: AsyncSession, *, today: Callable[[], date] | None = None
    ) -> None:
        self.session = session
        self.today = today or utc_today

    async def _roadmap(self, workspace_id: str, *, lock: bool = False) -> Roadmap:
        query = select(Roadmap).where(Roadmap.workspace_id == workspace_id)
        if lock:
            query = query.with_for_update()
        roadmap = await self.session.scalar(query)
        if roadmap is None:
            raise RoadmapHTTPError(
                404,
                JobError(
                    code="ROADMAP_NOT_FOUND",
                    message="Roadmap not found",
                    recoverable=False,
                    next_action="new_run",
                ),
            )
        return roadmap

    async def read(self, workspace_id: str, owner_id: str) -> DailyPlanData:
        await ProgressService(self.session).authorize(workspace_id, owner_id, write=False)
        roadmap = await self._roadmap(workspace_id)
        plan = await self.session.get(AutoCurriculumPlan, roadmap.id)
        if plan is None:
            raise plan_not_found()
        return await self._build(roadmap, plan, owner_id)

    async def catch_up(self, workspace_id: str, owner_id: str) -> DailyPlanData:
        await ProgressService(self.session).authorize(workspace_id, owner_id, write=True)
        roadmap = await self._roadmap(workspace_id, lock=True)
        plan = await self.session.scalar(
            select(AutoCurriculumPlan)
            .where(AutoCurriculumPlan.roadmap_id == roadmap.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if plan is None:
            raise plan_not_found()
        schedule = _schedule(plan)
        total_days = len(schedule.days)
        if total_days < 1:
            raise DailyScheduleError("SCHEDULE_EMPTY", "The saved daily schedule has no days")
        today = self.today()
        effective = effective_day_number(plan, total_days, today)
        if effective >= total_days:
            raise RoadmapHTTPError(
                409,
                JobError(
                    code="PLAN_FULLY_UNLOCKED",
                    message="Every day in this plan is already unlocked",
                    recoverable=False,
                    next_action="retry",
                ),
            )
        plan.catch_up_through_day = effective + 1
        plan.updated_at = utc_now()
        await self.session.flush()
        return await self._build(roadmap, plan, owner_id)

    async def _build(
        self, roadmap: Roadmap, plan: AutoCurriculumPlan, owner_id: str
    ) -> DailyPlanData:
        schedule = _schedule(plan)
        total_days = len(schedule.days)
        today = self.today()
        today_day = today_day_number(plan, total_days, today)
        effective = effective_day_number(plan, total_days, today)
        if roadmap.current_revision_id is None:
            raise plan_not_found()
        view = await CurriculumRepository(self.session, reader_id=owner_id).read_revision(
            roadmap.id, roadmap.current_revision_id
        )
        items = {item.id: item for item in view.candidate.items}
        progress_by_topic = {
            key: value for key, value in view.progress.items()
        }
        unlock_by_topic = {topic.topic_id: topic.unlock_day for topic in schedule.topics}
        topics: list[DailyPlanTopicData] = []
        for topic in schedule.topics:
            item = items.get(topic.topic_id)
            if item is None:
                continue
            status = (
                progress_by_topic.get(topic.topic_id)
                or TopicProgressData(topic_id=topic.topic_id)
            ).status
            unlocked = topic.unlock_day <= effective
            overdue = unlocked and topic.unlock_date < today and status != "completed"
            topics.append(
                DailyPlanTopicData(
                    topic_id=topic.topic_id,
                    title=item.title,
                    brief=item.brief,
                    day=topic.unlock_day,
                    date=topic.unlock_date,
                    minutes=topic.minutes,
                    status=status,
                    unlocked=unlocked,
                    overdue=overdue,
                )
            )
        today_lessons = [
            topic
            for topic in topics
            if topic.unlocked and (topic.day == effective or topic.status != "completed")
        ]
        overdue_lessons = [topic for topic in topics if topic.overdue]
        days = [
            DailyPlanDayData(
                day=day.day,
                date=day.date,
                minutes=day.minutes,
                locked=day.day > effective,
                entries=[
                    DailyPlanEntryData(
                        topic_id=entry.topic_id,
                        title=items[entry.topic_id].title
                        if entry.topic_id in items
                        else entry.topic_id,
                        minutes=entry.minutes,
                        sequence=entry.sequence,
                        status=(
                            progress_by_topic.get(entry.topic_id)
                            or TopicProgressData(topic_id=entry.topic_id)
                        ).status,
                        unlocked=unlock_by_topic.get(entry.topic_id, day.day) <= effective,
                    )
                    for entry in day.entries
                ],
            )
            for day in schedule.days
        ]
        fully_unlocked = effective >= total_days
        return DailyPlanData(
            roadmap_id=roadmap.id,
            revision_id=roadmap.current_revision_id,
            start_date=plan.start_date,
            target_date=plan.target_date,
            daily_minutes=plan.daily_minutes,
            total_days=total_days,
            today=today,
            today_day=today_day,
            effective_day=effective,
            catch_up_through_day=plan.catch_up_through_day,
            fully_unlocked=fully_unlocked,
            can_catch_up=not fully_unlocked,
            today_lessons=today_lessons,
            overdue_lessons=overdue_lessons,
            topics=topics,
            days=days,
        )
