"""Opt-in study buddy pairing routes (§8.2)."""

from database import get_db
from dependencies import get_roadmap_user
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.roadmap_job import JobError
from schemas.study_buddy import (
    BuddyAcceptRequest,
    BuddyInviteResponse,
    BuddyNoteCreate,
    BuddyNoteView,
    StudyBuddyState,
)
from services.study_buddy_service import StudyBuddyError, StudyBuddyService
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["Study Buddy"])


def _buddy_error(error: StudyBuddyError) -> RoadmapHTTPError:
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


@router.post(
    "/workspaces/{workspace_id}/study-buddy/invite",
    response_model=BuddyInviteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_study_buddy_invite(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> BuddyInviteResponse:
    try:
        return await StudyBuddyService(db).create_invite(current_user.id, workspace_id)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None


@router.post("/study-buddies/accept", response_model=StudyBuddyState)
async def accept_study_buddy_invite(
    body: BuddyAcceptRequest,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> StudyBuddyState:
    try:
        return await StudyBuddyService(db).accept_invite(current_user.id, body)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None


@router.get("/workspaces/{workspace_id}/study-buddy", response_model=StudyBuddyState)
async def get_study_buddy_state(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> StudyBuddyState:
    try:
        return await StudyBuddyService(db).state(current_user.id, workspace_id)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None


@router.post(
    "/study-buddies/{pair_id}/notes",
    response_model=BuddyNoteView,
    status_code=status.HTTP_201_CREATED,
)
async def add_study_buddy_note(
    pair_id: str,
    body: BuddyNoteCreate,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> BuddyNoteView:
    try:
        return await StudyBuddyService(db).add_note(current_user.id, pair_id, body.body)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None


@router.delete(
    "/study-buddies/{pair_id}/notes/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_study_buddy_note(
    pair_id: str,
    note_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await StudyBuddyService(db).delete_note(current_user.id, pair_id, note_id)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None


@router.delete("/study-buddies/{pair_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_study_buddy_pair(
    pair_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await StudyBuddyService(db).revoke(current_user.id, pair_id)
    except StudyBuddyError as error:
        raise _buddy_error(error) from None
