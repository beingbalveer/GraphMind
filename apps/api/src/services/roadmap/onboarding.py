"""Onboarding profile persistence and job creation through the real pipeline.

The service owns no commit: the request-scoped session commits the onboarding
row and generation job together, and any error rolls both back so no orphan
onboarding row or half-started job can remain.
"""

from dataclasses import dataclass

from models.onboarding import UserOnboardingProfile
from models.roadmap import Roadmap
from schemas.curriculum import RoadmapRequest
from schemas.onboarding import MinutesPerDay, OnboardingLevel
from schemas.roadmap_job import JobSnapshot
from services.roadmap.career_templates import (
    build_request_from_onboarding,
    resolve_career_template,
)
from services.roadmap.generator_request import extend_generator_request
from services.roadmap.job_repository import JobRepository, JobStateError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class OnboardingSnapshot:
    row: UserOnboardingProfile | None
    needs_onboarding: bool
    job: JobSnapshot | None


class OnboardingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.jobs = JobRepository(session)

    async def _row(
        self, user_id: str, *, for_update: bool = False
    ) -> UserOnboardingProfile | None:
        statement = (
            select(UserOnboardingProfile)
            .where(UserOnboardingProfile.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        if for_update:
            statement = statement.with_for_update()
        return await self.session.scalar(statement)

    async def has_owned_roadmap(self, user_id: str) -> bool:
        return (
            await self.session.scalar(
                select(Roadmap.id).where(Roadmap.owner_id == user_id).limit(1)
            )
            is not None
        )

    async def _job_snapshot(self, user_id: str, job_id: str | None) -> JobSnapshot | None:
        if not job_id:
            return None
        try:
            return await self.jobs.read(job_id, user_id)
        except JobStateError:
            return None

    async def _sync_completed(
        self, row: UserOnboardingProfile | None, job: JobSnapshot | None
    ) -> None:
        if row is None or row.status == "skipped" or job is None:
            return
        if (
            job.status == "completed"
            and job.operation == "generate"
            and job.result is not None
            and job.result.kind == "published"
        ):
            changed = False
            if row.workspace_id != job.result.workspace_id:
                row.workspace_id = job.result.workspace_id
                changed = True
            if row.status != "completed":
                row.status = "completed"
                changed = True
            if changed:
                await self.session.flush()

    async def read_state(self, user_id: str) -> OnboardingSnapshot:
        row = await self._row(user_id)
        job = await self._job_snapshot(user_id, row.roadmap_job_id) if row else None
        await self._sync_completed(row, job)
        needs_onboarding = row is None and not await self.has_owned_roadmap(user_id)
        return OnboardingSnapshot(row=row, needs_onboarding=needs_onboarding, job=job)

    async def _link_profile(
        self,
        user_id: str,
        *,
        request: RoadmapRequest,
        job: JobSnapshot,
        goal: str,
        level: OnboardingLevel,
        minutes_per_day: MinutesPerDay,
        template_id: str | None,
        only_if_not_completed: bool = False,
    ) -> UserOnboardingProfile | None:
        row = await self._row(user_id, for_update=True)
        if only_if_not_completed and row is not None and row.status == "completed":
            return row
        if row is None:
            row = UserOnboardingProfile(user_id=user_id, status="in_progress")
            self.session.add(row)
        row.status = "in_progress"
        row.goal = goal
        row.level = level
        row.minutes_per_day = minutes_per_day
        row.career_template_id = template_id
        row.roadmap_job_id = job.id
        row.workspace_id = None
        if (
            job.status == "completed"
            and job.operation == "generate"
            and job.result is not None
            and job.result.kind == "published"
        ):
            row.status = "completed"
            row.workspace_id = job.result.workspace_id
        await self.session.flush()
        return row

    async def submit_onboarding(
        self,
        user_id: str,
        *,
        goal: str,
        level: OnboardingLevel,
        minutes_per_day: MinutesPerDay,
        career_template_id: str | None,
        key: str,
    ) -> OnboardingSnapshot:
        template = (
            resolve_career_template(career_template_id) if career_template_id else None
        )
        request = build_request_from_onboarding(
            goal=goal,
            level=level,
            minutes_per_day=minutes_per_day,
            template_id=template.id if template else None,
        )
        request = extend_generator_request(request)
        created = await self.jobs.create(user_id, request, key)
        snapshot = await self.jobs.start(created.id, user_id)
        effective_goal = goal.strip() or request.prompt
        row = await self._link_profile(
            user_id,
            request=request,
            job=snapshot,
            goal=effective_goal,
            level=level,
            minutes_per_day=minutes_per_day,
            template_id=template.id if template else None,
        )
        return OnboardingSnapshot(row=row, needs_onboarding=False, job=snapshot)

    async def create_from_template(
        self,
        user_id: str,
        *,
        template_id: str,
        level: OnboardingLevel,
        minutes_per_day: MinutesPerDay,
        goal: str | None,
        key: str,
    ) -> JobSnapshot:
        template = resolve_career_template(template_id)
        request = build_request_from_onboarding(
            goal=goal,
            level=level,
            minutes_per_day=minutes_per_day,
            template_id=template.id,
        )
        request = extend_generator_request(request)
        created = await self.jobs.create(user_id, request, key)
        snapshot = await self.jobs.start(created.id, user_id)
        await self._link_profile(
            user_id,
            request=request,
            job=snapshot,
            goal=request.prompt,
            level=level,
            minutes_per_day=minutes_per_day,
            template_id=template.id,
            only_if_not_completed=True,
        )
        return snapshot

    async def skip_onboarding(self, user_id: str) -> OnboardingSnapshot:
        row = await self._row(user_id, for_update=True)
        if row is None:
            row = UserOnboardingProfile(user_id=user_id, status="skipped")
            self.session.add(row)
            await self.session.flush()
        elif row.status != "completed":
            row.status = "skipped"
            await self.session.flush()
        job = await self._job_snapshot(user_id, row.roadmap_job_id)
        return OnboardingSnapshot(row=row, needs_onboarding=False, job=job)
