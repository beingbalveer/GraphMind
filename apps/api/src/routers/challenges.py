from database import get_db
from dependencies import require_workspace_contribute, require_workspace_read
from fastapi import APIRouter, Depends, HTTPException, status
from models.workspace import Workspace
from schemas.challenge import (
    ChallengeGenerateRequest,
    ChallengeSubmissionRequest,
    ChallengeSubmissionResponse,
    CodeChallengeResponse,
)
from services.challenge_service import (
    ChallengeGenerationError,
    ChallengeNotFoundError,
    ChallengeProviderUnavailableError,
    ChallengeService,
    InvalidChallengeSourceError,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(tags=["Code Challenges"])


@router.post(
    "/workspaces/{workspace_id}/nodes/{node_id}/challenges/generate",
    response_model=CodeChallengeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_code_challenge(
    workspace_id: str,
    node_id: str,
    body: ChallengeGenerateRequest,
    workspace: Workspace = Depends(require_workspace_contribute),
    db: AsyncSession = Depends(get_db),
) -> CodeChallengeResponse:
    try:
        return await ChallengeService.generate_for_node(
            db=db,
            workspace_id=workspace_id,
            node_id=node_id,
            request=body,
        )
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidChallengeSourceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except ChallengeProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except ChallengeGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get(
    "/workspaces/{workspace_id}/challenges/{challenge_id}",
    response_model=CodeChallengeResponse,
)
async def get_code_challenge(
    workspace_id: str,
    challenge_id: str,
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> CodeChallengeResponse:
    try:
        return await ChallengeService.get_challenge(
            db=db,
            workspace_id=workspace_id,
            challenge_id=challenge_id,
        )
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/workspaces/{workspace_id}/challenges/{challenge_id}/submissions",
    response_model=ChallengeSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_code_challenge(
    workspace_id: str,
    challenge_id: str,
    body: ChallengeSubmissionRequest,
    workspace: Workspace = Depends(require_workspace_contribute),
    db: AsyncSession = Depends(get_db),
) -> ChallengeSubmissionResponse:
    try:
        return await ChallengeService.submit_code(
            db=db,
            workspace_id=workspace_id,
            challenge_id=challenge_id,
            request=body,
        )
    except ChallengeNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
