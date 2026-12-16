from typing import Optional, cast

from database import get_db
from dependencies import (
    get_current_user,
    require_workspace_contribute,
    require_workspace_contribute_base,
    require_workspace_read,
)
from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.user import User
from models.workspace import Workspace
from schemas.learning_modes import (
    AnalogyGenerateRequest,
    AnalogySetResponse,
    AnalogyVoteRequest,
    ComparisonAttemptCreate,
    ComparisonAttemptResponse,
    ComparisonGenerateRequest,
    ComparisonResponse,
)
from services.analogy_service import (
    AnalogyGenerationError,
    AnalogyNotFoundError,
    AnalogyService,
    InvalidAnalogySourceError,
)
from services.comparison_service import (
    ComparisonGenerationError,
    ComparisonNotFoundError,
    ComparisonService,
    InvalidComparisonSourceError,
)
from sqlalchemy.ext.asyncio import AsyncSession

analogies_router = APIRouter(
    prefix="/workspaces/{workspace_id}/nodes/{node_id}/analogies",
    tags=["Analogy Builder"],
)
comparisons_router = APIRouter(
    prefix="/workspaces/{workspace_id}/comparisons",
    tags=["Concept Comparison Challenge"],
)


@analogies_router.get("", response_model=AnalogySetResponse)
async def get_analogies(
    workspace_id: str,
    node_id: str,
    workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalogySetResponse:
    try:
        return await AnalogyService.current_for_node(
            db, workspace_id, node_id, current_user.id
        )
    except AnalogyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@analogies_router.post(
    "/generate", response_model=AnalogySetResponse, status_code=status.HTTP_201_CREATED
)
async def generate_analogies(
    workspace_id: str,
    node_id: str,
    body: AnalogyGenerateRequest,
    workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalogySetResponse:
    try:
        return await AnalogyService.generate_for_node(
            db, workspace_id, node_id, current_user.id, body
        )
    except AnalogyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidAnalogySourceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except AnalogyGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@analogies_router.put("/{item_id}/vote", response_model=AnalogySetResponse)
async def vote_analogy(
    workspace_id: str,
    node_id: str,
    item_id: str,
    body: AnalogyVoteRequest,
    workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalogySetResponse:
    try:
        return await AnalogyService.set_vote(
            db, workspace_id, node_id, current_user.id, item_id, body.vote
        )
    except AnalogyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@analogies_router.delete("/{item_id}/vote", status_code=status.HTTP_204_NO_CONTENT)
async def clear_analogy_vote(
    workspace_id: str,
    node_id: str,
    item_id: str,
    workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        await AnalogyService.clear_vote(
            db, workspace_id, node_id, current_user.id, item_id
        )
    except AnalogyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@comparisons_router.get("", response_model=list[ComparisonResponse])
async def list_comparisons(
    workspace_id: str,
    node_id: Optional[str] = Query(default=None, alias="nodeId"),
    workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ComparisonResponse]:
    comparisons = await ComparisonService.list_for_user(
        db, workspace_id, current_user.id, node_id
    )
    return cast(list[ComparisonResponse], comparisons)


@comparisons_router.post(
    "", response_model=ComparisonResponse, status_code=status.HTTP_201_CREATED
)
async def generate_comparison(
    workspace_id: str,
    body: ComparisonGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ComparisonResponse:
    await require_workspace_contribute_base(
        workspace_id, current_user, db, branch_node_id=body.node_a_id
    )
    await require_workspace_contribute_base(
        workspace_id, current_user, db, branch_node_id=body.node_b_id
    )
    try:
        return await ComparisonService.generate(
            db, workspace_id, current_user.id, body
        )
    except ComparisonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidComparisonSourceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except ComparisonGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@comparisons_router.get("/{comparison_id}", response_model=ComparisonResponse)
async def get_comparison(
    workspace_id: str,
    comparison_id: str,
    workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ComparisonResponse:
    try:
        return await ComparisonService.get_one(
            db, workspace_id, comparison_id, current_user.id
        )
    except ComparisonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@comparisons_router.post(
    "/{comparison_id}/attempts", response_model=ComparisonAttemptResponse
)
async def submit_comparison_attempt(
    workspace_id: str,
    comparison_id: str,
    body: ComparisonAttemptCreate,
    workspace: Workspace = Depends(require_workspace_contribute),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ComparisonAttemptResponse:
    try:
        return await ComparisonService.submit_attempt(
            db, workspace_id, comparison_id, current_user.id, body
        )
    except ComparisonNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
