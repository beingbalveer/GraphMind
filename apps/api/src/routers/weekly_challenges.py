"""Weekly learning challenge routes (§8.3)."""

from database import get_db
from dependencies import get_roadmap_user
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends
from models.user import User
from schemas.roadmap_job import JobError
from schemas.weekly_challenges import (
    WeeklyChallengeJoinRequest,
    WeeklyChallengeList,
    WeeklyChallengeView,
)
from services.weekly_challenges import ChallengeError, WeeklyChallengeService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/weekly-challenges", tags=["Weekly Challenges"])


def _challenge_error(error: ChallengeError) -> RoadmapHTTPError:
    return RoadmapHTTPError(
        error.status,
        JobError(
            code=error.code,
            message=error.message[:500],
            recoverable=False,
            next_action="new_run",
            detail=error.detail[:100],
        ),
    )


@router.get("", response_model=WeeklyChallengeList)
async def list_weekly_challenges(
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> WeeklyChallengeList:
    try:
        return await WeeklyChallengeService(db).list_challenges(current_user.id)
    except ChallengeError as error:
        raise _challenge_error(error) from None


@router.get("/{challenge_id}", response_model=WeeklyChallengeView)
async def get_weekly_challenge(
    challenge_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> WeeklyChallengeView:
    try:
        return await WeeklyChallengeService(db).get_challenge(current_user.id, challenge_id)
    except ChallengeError as error:
        raise _challenge_error(error) from None


@router.post("/{challenge_id}/join", response_model=WeeklyChallengeView)
async def join_weekly_challenge(
    challenge_id: str,
    body: WeeklyChallengeJoinRequest | None = None,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> WeeklyChallengeView:
    try:
        return await WeeklyChallengeService(db).join_challenge(
            current_user.id,
            challenge_id,
            body.workspace_id if body is not None else None,
        )
    except ChallengeError as error:
        raise _challenge_error(error) from None
