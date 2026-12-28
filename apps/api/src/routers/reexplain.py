from database import get_db
from dependencies import require_workspace_write
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, HTTPException, status
from models.workspace import Workspace
from schemas.annotation import ReexplainRequest, ReexplainResponse
from schemas.roadmap_job import JobError
from services.reexplain_service import (
    InvalidReexplainSourceError,
    ReexplainGenerationError,
    ReexplainModelNotConfiguredError,
    ReexplainNotFoundError,
    ReexplainService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/nodes/{node_id}",
    tags=["Node Re-explain"],
)


@router.post(
    "/reexplain",
    response_model=ReexplainResponse,
    status_code=status.HTTP_201_CREATED,
)
async def reexplain_node(
    workspace_id: str,
    node_id: str,
    body: ReexplainRequest,
    _workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> ReexplainResponse:
    try:
        return await ReexplainService.reexplain_node(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            request=body,
        )
    except ReexplainNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidReexplainSourceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except ReexplainModelNotConfiguredError as exc:
        raise RoadmapHTTPError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            JobError(
                code="MODEL_NOT_CONFIGURED",
                message=str(exc),
                recoverable=True,
                next_action="retry",
            ),
        ) from exc
    except ReexplainGenerationError as exc:
        raise RoadmapHTTPError(
            status.HTTP_502_BAD_GATEWAY,
            JobError(
                code="GENERATION_FAILED",
                message=str(exc),
                recoverable=True,
                next_action="retry",
            ),
        ) from exc
