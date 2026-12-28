from datetime import datetime

from database import get_db
from dependencies import get_now, require_workspace_read, require_workspace_write
from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.workspace import Workspace
from schemas.review import (
    DecayAlertsResponse,
    ReviewGradeRequest,
    ReviewGradeResponse,
    ReviewQueueResponse,
    ReviewStatsResponse,
    ReviewSummaryResponse,
)
from services.fsrs import FsrsValidationError
from services.review_service import (
    DEFAULT_DECAY_THRESHOLD,
    DEFAULT_STALE_DAYS,
    ReviewCardNotFoundError,
    ReviewService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/reviews",
    tags=["Spaced Repetition & Review"],
)


@router.get("/summary", response_model=ReviewSummaryResponse)
async def get_review_summary(
    workspace_id: str,
    threshold: float = Query(default=DEFAULT_DECAY_THRESHOLD, ge=0.0, le=1.0),
    stale_days: int = Query(default=DEFAULT_STALE_DAYS, alias="staleDays", ge=1, le=365),
    _workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
    now: datetime = Depends(get_now),
) -> ReviewSummaryResponse:
    return await ReviewService.get_summary(
        db,
        workspace_id=workspace_id,
        now=now,
        threshold=threshold,
        stale_days=stale_days,
    )


@router.get("/queue", response_model=ReviewQueueResponse)
async def get_review_queue(
    workspace_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
    now: datetime = Depends(get_now),
) -> ReviewQueueResponse:
    return await ReviewService.get_queue(
        db,
        workspace_id=workspace_id,
        now=now,
        limit=limit,
        offset=offset,
    )


@router.post("/cards/{flashcard_id}/grade", response_model=ReviewGradeResponse)
async def grade_flashcard(
    workspace_id: str,
    flashcard_id: str,
    body: ReviewGradeRequest,
    _workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
    now: datetime = Depends(get_now),
) -> ReviewGradeResponse:
    try:
        return await ReviewService.grade_card(
            db,
            workspace_id=workspace_id,
            flashcard_id=flashcard_id,
            rating=body.rating,
            now=now,
        )
    except ReviewCardNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except FsrsValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get("/stats", response_model=ReviewStatsResponse)
async def get_review_stats(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
    now: datetime = Depends(get_now),
) -> ReviewStatsResponse:
    return await ReviewService.get_stats(db, workspace_id=workspace_id, now=now)


@router.get("/decay-alerts", response_model=DecayAlertsResponse)
async def get_decay_alerts(
    workspace_id: str,
    threshold: float = Query(default=DEFAULT_DECAY_THRESHOLD, ge=0.0, le=1.0),
    stale_days: int = Query(default=DEFAULT_STALE_DAYS, alias="staleDays", ge=1, le=365),
    _workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
    now: datetime = Depends(get_now),
) -> DecayAlertsResponse:
    return await ReviewService.get_decay_alerts(
        db,
        workspace_id=workspace_id,
        now=now,
        threshold=threshold,
        stale_days=stale_days,
    )
