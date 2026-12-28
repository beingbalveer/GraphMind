"""Workspace-scoped study session planner and daily revision digest APIs."""

from database import get_db
from dependencies import get_current_user, require_workspace_contribute, require_workspace_read
from fastapi import APIRouter, Depends, HTTPException, status
from models.study_planner import DailyRevisionDigest, StudyPlan
from models.user import User
from models.workspace import Workspace
from schemas.study_planner import (
    DailyDigestResponse,
    StudyPlanCreateRequest,
    StudyPlanItemUpdateRequest,
    StudyPlanResponse,
    StudyPlanUpdateRequest,
)
from services.digest_service import DigestService
from services.study_planner_service import StudyPlannerService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Study Planner & Revision Digest"])


def _plan_response(plan: StudyPlan) -> StudyPlanResponse:
    return StudyPlanResponse.model_validate(plan)


def _digest_response(digest: DailyRevisionDigest) -> DailyDigestResponse:
    return DailyDigestResponse.model_validate(digest)


@router.post(
    "/study-plans",
    response_model=StudyPlanResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_study_plan(
    workspace_id: str,
    body: StudyPlanCreateRequest,
    _workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudyPlanResponse:
    try:
        plan = await StudyPlannerService.generate_plan(
            db,
            workspace_id=workspace_id,
            user_id=current_user.id,
            available_minutes=body.available_minutes,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return _plan_response(plan)


@router.get("/study-plans/latest", response_model=StudyPlanResponse)
async def get_latest_study_plan(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudyPlanResponse:
    plan = await StudyPlannerService.latest_plan(db, workspace_id, current_user.id)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No study plan has been generated for this workspace yet.",
        )
    return _plan_response(plan)


@router.patch("/study-plans/{plan_id}", response_model=StudyPlanResponse)
async def update_study_plan(
    workspace_id: str,
    plan_id: str,
    body: StudyPlanUpdateRequest,
    _workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudyPlanResponse:
    plan = await StudyPlannerService.set_plan_completed(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        plan_id=plan_id,
        completed=body.completed,
    )
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found."
        )
    return _plan_response(plan)


@router.patch("/study-plans/{plan_id}/items/{item_id}", response_model=StudyPlanResponse)
async def update_study_plan_item(
    workspace_id: str,
    plan_id: str,
    item_id: str,
    body: StudyPlanItemUpdateRequest,
    _workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudyPlanResponse:
    plan, found = await StudyPlannerService.set_item_completed(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        plan_id=plan_id,
        item_id=item_id,
        completed=body.completed,
    )
    if plan is None or not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Study plan item not found.",
        )
    return _plan_response(plan)


@router.get("/digest/today", response_model=DailyDigestResponse)
async def get_today_digest(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DailyDigestResponse:
    digest = await DigestService.get_or_create_today(
        db, workspace_id=workspace_id, user_id=current_user.id
    )
    return _digest_response(digest)


@router.post("/digest/today/dismiss", response_model=DailyDigestResponse)
async def dismiss_today_digest(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DailyDigestResponse:
    digest = await DigestService.dismiss_today(
        db, workspace_id=workspace_id, user_id=current_user.id
    )
    return _digest_response(digest)
