from typing import Optional, cast

from database import get_db
from dependencies import get_current_user, require_workspace_read, require_workspace_write
from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.user import User
from models.workspace import Workspace
from schemas.debate import (
    DebateSessionCreate,
    DebateSessionResponse,
    DebateTurnRequest,
)
from services.debate_service import (
    DebateConflictError,
    DebateGenerationError,
    DebateInvalidSourceError,
    DebateNotFoundError,
    DebateProviderNotConfiguredError,
    DebateService,
    DebateValidationError,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/debates",
    tags=["Debate Mode"],
)


def _raise_for_debate_error(exc: Exception) -> None:
    if isinstance(exc, DebateNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, (DebateInvalidSourceError, DebateValidationError)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if isinstance(exc, DebateConflictError):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, DebateProviderNotConfiguredError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    if isinstance(exc, DebateGenerationError):
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    raise exc


@router.get("", response_model=list[DebateSessionResponse])
async def list_debate_sessions(
    workspace_id: str,
    node_id: Optional[str] = Query(default=None, alias="nodeId"),
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> list[DebateSessionResponse]:
    sessions = await DebateService.list_sessions(
        db=db,
        workspace_id=workspace_id,
        node_id=node_id,
    )
    return cast(list[DebateSessionResponse], sessions)


@router.post(
    "",
    response_model=DebateSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_debate_session(
    workspace_id: str,
    body: DebateSessionCreate,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> DebateSessionResponse:
    try:
        return await DebateService.create_session(
            db=db,
            workspace_id=workspace_id,
            owner_id=current_user.id,
            request=body,
        )
    except (
        DebateNotFoundError,
        DebateInvalidSourceError,
        DebateProviderNotConfiguredError,
        DebateGenerationError,
    ) as exc:
        _raise_for_debate_error(exc)
        raise


@router.get("/{session_id}", response_model=DebateSessionResponse)
async def get_debate_session(
    workspace_id: str,
    session_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> DebateSessionResponse:
    try:
        return await DebateService.get_session(
            db=db,
            workspace_id=workspace_id,
            session_id=session_id,
        )
    except DebateNotFoundError as exc:
        _raise_for_debate_error(exc)
        raise


@router.post(
    "/{session_id}/turns",
    response_model=DebateSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_debate_turn(
    workspace_id: str,
    session_id: str,
    body: DebateTurnRequest,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> DebateSessionResponse:
    try:
        return await DebateService.submit_turn(
            db=db,
            workspace_id=workspace_id,
            session_id=session_id,
            request=body,
        )
    except (
        DebateNotFoundError,
        DebateValidationError,
        DebateConflictError,
        DebateProviderNotConfiguredError,
        DebateGenerationError,
    ) as exc:
        _raise_for_debate_error(exc)
        raise


@router.post("/{session_id}/summarize", response_model=DebateSessionResponse)
async def summarize_debate_session(
    workspace_id: str,
    session_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> DebateSessionResponse:
    try:
        return await DebateService.summarize_session(
            db=db,
            workspace_id=workspace_id,
            session_id=session_id,
        )
    except (
        DebateNotFoundError,
        DebateConflictError,
        DebateProviderNotConfiguredError,
        DebateGenerationError,
    ) as exc:
        _raise_for_debate_error(exc)
        raise


@router.post("/{session_id}/exit", response_model=DebateSessionResponse)
async def exit_debate_session(
    workspace_id: str,
    session_id: str,
    current_user: User = Depends(get_current_user),
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> DebateSessionResponse:
    try:
        return await DebateService.exit_session(
            db=db,
            workspace_id=workspace_id,
            session_id=session_id,
        )
    except DebateNotFoundError as exc:
        _raise_for_debate_error(exc)
        raise
