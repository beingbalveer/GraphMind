from typing import Optional

from database import get_db
from dependencies import (
    get_current_user,
    require_workspace_contribute_base,
    require_workspace_read,
)
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.user import User
from models.workspace import Workspace
from schemas.discovery import (
    AcceptRelatedConceptRequest,
    AcceptRelatedConceptResponse,
    CrossWorkspaceResponse,
    EnrichNodeRequest,
    EnrichNodeResponse,
    RelatedConceptsResponse,
)
from schemas.roadmap_job import JobError
from services.discovery_service import (
    DiscoveryError,
    DiscoverySearchError,
    DiscoveryService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/discovery", tags=["Smart Discovery"]
)


def get_discovery_service() -> DiscoveryService:
    """Injectable service factory so tests can supply deterministic backends."""
    return DiscoveryService()


@router.get("/related", response_model=RelatedConceptsResponse)
async def get_related_concepts(
    workspace_id: str,
    node_id: str = Query(..., min_length=1, description="Source node to relate from"),
    limit: int = Query(default=5, ge=1, le=5),
    _auth_ws: Workspace = Depends(require_workspace_read),
    service: DiscoveryService = Depends(get_discovery_service),
    db: AsyncSession = Depends(get_db),
) -> RelatedConceptsResponse:
    """Compute unexplored related concepts for a node (read permission required)."""
    try:
        return await service.get_related_concepts(
            db,
            workspace_id,
            node_id=node_id,
            limit=limit,
        )
    except DiscoveryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None


@router.post(
    "/related/accept",
    response_model=AcceptRelatedConceptResponse,
    status_code=status.HTTP_201_CREATED,
)
async def accept_related_concept(
    workspace_id: str,
    data: AcceptRelatedConceptRequest,
    current_user: User = Depends(get_current_user),
    service: DiscoveryService = Depends(get_discovery_service),
    db: AsyncSession = Depends(get_db),
) -> AcceptRelatedConceptResponse:
    """Persist an accepted ghost suggestion as a real user prompt node (contribute permission required)."""
    await require_workspace_contribute_base(
        workspace_id, current_user, db, branch_node_id=data.node_id
    )
    try:
        return await service.accept_related_concept(
            db,
            workspace_id,
            node_id=data.node_id,
            suggestion_id=data.suggestion_id,
        )
    except DiscoveryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None


@router.get("/cross-workspace", response_model=CrossWorkspaceResponse)
async def get_cross_workspace_matches(
    workspace_id: str,
    node_id: Optional[str] = Query(default=None, description="Current node to derive a concept/title from"),
    query: Optional[str] = Query(default=None, max_length=500, description="Explicit concept or title to match"),
    _auth_ws: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    service: DiscoveryService = Depends(get_discovery_service),
    db: AsyncSession = Depends(get_db),
) -> CrossWorkspaceResponse:
    """Find same-owner workspaces where the active concept/title already appears (owner-scoped)."""
    try:
        return await service.get_cross_workspace_matches(
            db,
            workspace_id,
            owner_id=current_user.id,
            node_id=node_id,
            query=query,
        )
    except DiscoveryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None


@router.post("/enrich", response_model=EnrichNodeResponse)
async def enrich_node(
    workspace_id: str,
    data: EnrichNodeRequest,
    current_user: User = Depends(get_current_user),
    service: DiscoveryService = Depends(get_discovery_service),
    db: AsyncSession = Depends(get_db),
) -> EnrichNodeResponse:
    """Append a labeled [Web Source] sub-branch using the configured grounding backend."""
    await require_workspace_contribute_base(
        workspace_id, current_user, db, branch_node_id=data.node_id
    )
    try:
        return await service.enrich_node(db, workspace_id, node_id=data.node_id)
    except DiscoverySearchError as error:
        raise RoadmapHTTPError(
            422 if error.code == "SEARCH_QUERY_INVALID" else 503,
            JobError(
                code=error.code,
                message=error.message[:500],
                recoverable=error.recoverable,
                next_action=error.next_action,
            ),
        ) from None
    except DiscoveryError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from None
