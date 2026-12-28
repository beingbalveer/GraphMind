"""Owner-only public gallery publication controls (§8.1)."""

from database import get_db
from dependencies import get_roadmap_user
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, status
from models.user import User
from schemas.public import RoadmapPublicationRequest, RoadmapPublicationState
from schemas.roadmap_job import JobError
from services.roadmap.gallery_publication import (
    GalleryPublicationError,
    GalleryPublicationService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/workspaces/{workspace_id}/publication", tags=["Public Gallery"])


def _publication_error(error: GalleryPublicationError) -> RoadmapHTTPError:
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


@router.get("", response_model=RoadmapPublicationState)
async def get_publication_state(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> RoadmapPublicationState:
    """Return whether this workspace's roadmap is currently in the public gallery."""
    try:
        return await GalleryPublicationService(db).current_state(current_user.id, workspace_id)
    except GalleryPublicationError as error:
        raise _publication_error(error) from None


@router.post("", response_model=RoadmapPublicationState, status_code=status.HTTP_201_CREATED)
async def publish_to_gallery(
    workspace_id: str,
    body: RoadmapPublicationRequest,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> RoadmapPublicationState:
    """Explicitly publish the workspace's current roadmap revision to ``/learn``."""
    try:
        return await GalleryPublicationService(db).publish(current_user.id, workspace_id, body)
    except GalleryPublicationError as error:
        raise _publication_error(error) from None


@router.delete("", response_model=RoadmapPublicationState)
async def unpublish_from_gallery(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db),
) -> RoadmapPublicationState:
    """Withdraw this workspace's roadmap from the public gallery immediately."""
    try:
        return await GalleryPublicationService(db).unpublish(current_user.id, workspace_id)
    except GalleryPublicationError as error:
        raise _publication_error(error) from None
