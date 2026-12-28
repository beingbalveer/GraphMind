from typing import Optional, cast

from database import get_db
from dependencies import (
    get_current_user,
    require_workspace_contribute,
    require_workspace_read,
)
from fastapi import APIRouter, Body, Depends, HTTPException, status
from models.user import User
from models.workspace import Workspace
from schemas.teach_back import (
    TeachBackEvaluationRequest,
    TeachBackEvaluationResponse,
    TeachBackSessionCreate,
    TeachBackSessionResponse,
)
from services.teach_back_service import (
    TeachBackConflictError,
    TeachBackGenerationError,
    TeachBackInvalidSourceError,
    TeachBackNotFoundError,
    TeachBackProviderNotConfiguredError,
    TeachBackService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/nodes/{node_id}/teach-back",
    tags=["Feynman Teach-Back"],
)


def _raise_for_teach_back_error(exc: Exception) -> None:
    if isinstance(exc, TeachBackNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, TeachBackInvalidSourceError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if isinstance(exc, TeachBackConflictError):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, TeachBackProviderNotConfiguredError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if isinstance(exc, TeachBackGenerationError):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    raise exc


@router.get("/sessions", response_model=list[TeachBackSessionResponse])
async def list_teach_back_sessions(
    workspace_id: str,
    node_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> list[TeachBackSessionResponse]:
    try:
        sessions = await TeachBackService.list_sessions(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            owner_id=current_user.id,
        )
        return cast(list[TeachBackSessionResponse], sessions)
    except TeachBackNotFoundError as exc:
        _raise_for_teach_back_error(exc)
        raise


@router.post(
    "/sessions",
    response_model=TeachBackSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_teach_back_session(
    workspace_id: str,
    node_id: str,
    body: Optional[TeachBackSessionCreate] = Body(default=None),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_contribute),
    db: AsyncSession = Depends(get_db),
) -> TeachBackSessionResponse:
    try:
        return await TeachBackService.create_session(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            owner_id=current_user.id,
            _data=body,
        )
    except (
        TeachBackNotFoundError,
        TeachBackInvalidSourceError,
    ) as exc:
        _raise_for_teach_back_error(exc)
        raise


@router.get("/sessions/{session_id}", response_model=TeachBackSessionResponse)
async def get_teach_back_session(
    workspace_id: str,
    node_id: str,
    session_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> TeachBackSessionResponse:
    try:
        return await TeachBackService.get_session(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            session_id=session_id,
            owner_id=current_user.id,
        )
    except TeachBackNotFoundError as exc:
        _raise_for_teach_back_error(exc)
        raise


@router.post(
    "/sessions/{session_id}/evaluations",
    response_model=TeachBackEvaluationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def evaluate_teach_back_session(
    workspace_id: str,
    node_id: str,
    session_id: str,
    body: TeachBackEvaluationRequest,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_contribute),
    db: AsyncSession = Depends(get_db),
) -> TeachBackEvaluationResponse:
    try:
        return await TeachBackService.evaluate_session(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            session_id=session_id,
            owner_id=current_user.id,
            request=body,
        )
    except (
        TeachBackNotFoundError,
        TeachBackInvalidSourceError,
        TeachBackConflictError,
        TeachBackProviderNotConfiguredError,
        TeachBackGenerationError,
    ) as exc:
        _raise_for_teach_back_error(exc)
        raise


@router.post(
    "/sessions/{session_id}/complete",
    response_model=TeachBackSessionResponse,
)
async def complete_teach_back_session(
    workspace_id: str,
    node_id: str,
    session_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_contribute),
    db: AsyncSession = Depends(get_db),
) -> TeachBackSessionResponse:
    try:
        return await TeachBackService.complete_session(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            session_id=session_id,
            owner_id=current_user.id,
        )
    except (TeachBackNotFoundError, TeachBackConflictError) as exc:
        _raise_for_teach_back_error(exc)
        raise
