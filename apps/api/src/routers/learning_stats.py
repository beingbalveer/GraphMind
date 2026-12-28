from typing import NoReturn, Optional

from database import get_db
from dependencies import get_current_user, require_workspace_contribute, require_workspace_read
from fastapi import APIRouter, Depends, HTTPException, status
from models.user import User
from models.workspace import Workspace
from schemas.learning_stats import (
    FlashcardReviewCreate,
    FlashcardReviewResponse,
    LearningActivityCreate,
    LearningActivityResponse,
    LearningStatsDashboard,
    StreakFreezeCreate,
    StreakStatus,
)
from services.learning_stats_service import (
    LearningStatsConflictError,
    LearningStatsNotFoundError,
    LearningStatsService,
    LearningStatsValidationError,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/learning-stats",
    tags=["Learning Stats"],
)


def _raise_mapped(exc: Exception) -> NoReturn:
    if isinstance(exc, LearningStatsNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, LearningStatsConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, LearningStatsValidationError):
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    raise exc


@router.get("/dashboard", response_model=LearningStatsDashboard)
async def get_learning_stats_dashboard(
    workspace_id: str,
    _auth_ws: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LearningStatsDashboard:
    """Return persisted dashboard and streak metrics for the current user."""
    return await LearningStatsService.get_dashboard(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )


@router.post(
    "/activity",
    response_model=LearningActivityResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_learning_activity(
    workspace_id: str,
    data: LearningActivityCreate,
    _auth_ws: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LearningActivityResponse:
    """Record a meaningful learner action; repeated daily actions are idempotent."""
    try:
        return await LearningStatsService.record_activity(
            db,
            workspace_id=workspace_id,
            user_id=current_user.id,
            data=data,
        )
    except (LearningStatsNotFoundError, LearningStatsConflictError, LearningStatsValidationError) as exc:
        _raise_mapped(exc)


@router.post(
    "/flashcards/{flashcard_id}/reviews",
    response_model=FlashcardReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_flashcard_review(
    workspace_id: str,
    flashcard_id: str,
    data: FlashcardReviewCreate,
    _auth_ws: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FlashcardReviewResponse:
    """Persist a flashcard confidence rating and schedule the next review."""
    try:
        return await LearningStatsService.record_flashcard_review(
            db,
            workspace_id=workspace_id,
            user_id=current_user.id,
            flashcard_id=flashcard_id,
            data=data,
        )
    except (LearningStatsNotFoundError, LearningStatsConflictError, LearningStatsValidationError) as exc:
        _raise_mapped(exc)


@router.post(
    "/streak/freeze",
    response_model=StreakStatus,
    status_code=status.HTTP_201_CREATED,
)
async def use_streak_freeze(
    workspace_id: str,
    data: Optional[StreakFreezeCreate] = None,
    _auth_ws: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreakStatus:
    """Use the once-per-ISO-week streak freeze to protect a missed past day."""
    try:
        return await LearningStatsService.use_streak_freeze(
            db,
            workspace_id=workspace_id,
            user_id=current_user.id,
            data=data,
        )
    except (LearningStatsNotFoundError, LearningStatsConflictError, LearningStatsValidationError) as exc:
        _raise_mapped(exc)
