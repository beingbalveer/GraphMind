"""Authenticated onboarding and curated career-template routes.

Both surfaces require a signed-in roadmap actor (never the legacy test-admin
fallback). Template generation and onboarding submissions share the durable
roadmap job contract: creation and start happen in one transaction, so any
conflict or validation failure leaves no onboarding row or unstarted job.
"""

from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from database import get_db
from dependencies import get_roadmap_user
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, Header
from models.user import User
from routers.roadmap_jobs import http_error, public_job
from schemas.onboarding import (
    CareerTemplate,
    CareerTemplateRoadmapRequest,
    OnboardingState,
    OnboardingSubmitRequest,
)
from schemas.roadmap_job import JobError, PublicJobSnapshot
from services.roadmap.career_templates import (
    CareerTemplateError,
    get_career_template,
    list_career_templates,
)
from services.roadmap.generator_request import GeneratorRequestError
from services.roadmap.job_repository import JobStateError
from services.roadmap.onboarding import OnboardingService, OnboardingSnapshot
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["Onboarding and career templates"])
Session = Annotated[AsyncSession, Depends(get_db, scope="function")]
Actor = Annotated[User, Depends(get_roadmap_user)]


async def onboarding_db(db: Session) -> AsyncIterator[AsyncSession]:
    try:
        yield db
    except JobStateError as error:
        raise http_error(error) from None


DB = Annotated[AsyncSession, Depends(onboarding_db, scope="function")]


def _job_error(status: int, code: str, message: str) -> RoadmapHTTPError:
    return RoadmapHTTPError(
        status,
        JobError(code=code, message=message[:500], recoverable=False, next_action="new_run"),
    )


def _template_not_found(template_id: str) -> RoadmapHTTPError:
    return _job_error(
        404, "CAREER_TEMPLATE_NOT_FOUND", f"Career template '{template_id}' not found"
    )


def _onboarding_state(snapshot: OnboardingSnapshot) -> OnboardingState:
    row = snapshot.row
    if row is None:
        return OnboardingState(needs_onboarding=snapshot.needs_onboarding, status="not_started")
    return OnboardingState.model_validate(
        {
            "needsOnboarding": snapshot.needs_onboarding,
            "status": row.status,
            "goal": row.goal,
            "level": row.level,
            "minutesPerDay": row.minutes_per_day,
            "careerTemplateId": row.career_template_id,
            "roadmapJobId": row.roadmap_job_id,
            "workspaceId": row.workspace_id,
            "job": public_job(snapshot.job) if snapshot.job is not None else None,
        }
    )


@router.get("/career-templates", response_model=list[CareerTemplate])
async def list_templates(user: Actor) -> list[CareerTemplate]:
    return list(list_career_templates())


@router.get("/career-templates/{template_id}", response_model=CareerTemplate)
async def read_template(template_id: str, user: Actor) -> CareerTemplate:
    template = get_career_template(template_id)
    if template is None:
        raise _template_not_found(template_id)
    return template


@router.post(
    "/career-templates/{template_id}/roadmap",
    response_model=PublicJobSnapshot,
    status_code=202,
)
async def create_template_roadmap(
    template_id: str,
    data: CareerTemplateRoadmapRequest,
    db: DB,
    user: Actor,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> PublicJobSnapshot:
    try:
        snapshot = await OnboardingService(db).create_from_template(
            user.id,
            template_id=template_id,
            level=data.level,
            minutes_per_day=data.minutes_per_day,
            goal=data.goal,
            key=str(idempotency_key),
        )
    except CareerTemplateError as error:
        if get_career_template(template_id) is None:
            raise _template_not_found(template_id) from None
        raise _job_error(422, error.code, str(error)) from None
    except GeneratorRequestError as error:
        raise _job_error(422, error.code, str(error)) from None
    return public_job(snapshot)


@router.get("/onboarding", response_model=OnboardingState)
async def read_onboarding(db: DB, user: Actor) -> OnboardingState:
    return _onboarding_state(await OnboardingService(db).read_state(user.id))


@router.post("/onboarding", response_model=OnboardingState, status_code=202)
async def submit_onboarding(
    data: OnboardingSubmitRequest,
    db: DB,
    user: Actor,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> OnboardingState:
    try:
        snapshot = await OnboardingService(db).submit_onboarding(
            user.id,
            goal=data.goal,
            level=data.level,
            minutes_per_day=data.minutes_per_day,
            career_template_id=data.career_template_id,
            key=str(idempotency_key),
        )
    except CareerTemplateError as error:
        raise _job_error(422, error.code, str(error)) from None
    except GeneratorRequestError as error:
        raise _job_error(422, error.code, str(error)) from None
    return _onboarding_state(snapshot)


@router.post("/onboarding/skip", response_model=OnboardingState)
async def skip_onboarding(db: DB, user: Actor) -> OnboardingState:
    return _onboarding_state(await OnboardingService(db).skip_onboarding(user.id))
