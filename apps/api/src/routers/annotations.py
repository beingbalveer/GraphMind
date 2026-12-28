from typing import cast

from database import get_db
from dependencies import get_current_user, require_workspace_read, require_workspace_write
from fastapi import APIRouter, Depends, HTTPException, status
from models.user import User
from models.workspace import Workspace
from schemas.annotation import AnnotationCreate, AnnotationResponse, AnnotationUpdate
from services.annotation_service import (
    AnnotationNotFoundError,
    AnnotationService,
    InvalidAnnotationError,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}",
    tags=["Node Annotations"],
)


@router.get("/annotations", response_model=list[AnnotationResponse])
async def list_workspace_annotations(
    workspace_id: str,
    _workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnnotationResponse]:
    annotations = await AnnotationService.list_workspace_annotations(
        db=db,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )
    return cast(list[AnnotationResponse], annotations)


@router.get("/nodes/{node_id}/annotations", response_model=list[AnnotationResponse])
async def list_node_annotations(
    workspace_id: str,
    node_id: str,
    _workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnnotationResponse]:
    try:
        annotations = await AnnotationService.list_for_node(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            user_id=current_user.id,
        )
        return cast(list[AnnotationResponse], annotations)
    except AnnotationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post(
    "/nodes/{node_id}/annotations",
    response_model=AnnotationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_node_annotation(
    workspace_id: str,
    node_id: str,
    body: AnnotationCreate,
    _workspace: Workspace = Depends(require_workspace_write),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnnotationResponse:
    try:
        return await AnnotationService.create_annotation(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            user_id=current_user.id,
            data=body,
        )
    except AnnotationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidAnnotationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.patch(
    "/nodes/{node_id}/annotations/{annotation_id}",
    response_model=AnnotationResponse,
)
async def update_node_annotation(
    workspace_id: str,
    node_id: str,
    annotation_id: str,
    body: AnnotationUpdate,
    _workspace: Workspace = Depends(require_workspace_write),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnnotationResponse:
    try:
        return await AnnotationService.update_annotation(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            annotation_id=annotation_id,
            user_id=current_user.id,
            data=body,
        )
    except AnnotationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidAnnotationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.delete(
    "/nodes/{node_id}/annotations/{annotation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_node_annotation(
    workspace_id: str,
    node_id: str,
    annotation_id: str,
    _workspace: Workspace = Depends(require_workspace_write),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await AnnotationService.delete_annotation(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            annotation_id=annotation_id,
            user_id=current_user.id,
        )
    except AnnotationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
