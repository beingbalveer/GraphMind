from typing import cast

from database import get_db
from dependencies import require_workspace_read, require_workspace_write
from fastapi import APIRouter, Depends, HTTPException, status
from models.workspace import Workspace
from schemas.quiz import QuizGenerateRequest, QuizSessionResponse, QuizSubmitRequest
from services.quiz_service import (
    InvalidQuizSourceError,
    InvalidQuizSubmissionError,
    QuizGenerationError,
    QuizNotFoundError,
    QuizService,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/quiz",
    tags=["Quick Quiz"],
)


@router.post(
    "/generate",
    response_model=QuizSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def generate_quiz(
    workspace_id: str,
    body: QuizGenerateRequest,
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> QuizSessionResponse:
    try:
        return cast(
            QuizSessionResponse,
            await QuizService.generate_for_node(
                db=db,
                workspace_id=workspace_id,
                node_id=body.node_id,
                request=body,
            ),
        )
    except QuizNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidQuizSourceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except QuizGenerationError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/{quiz_id}", response_model=QuizSessionResponse)
async def get_quiz(
    workspace_id: str,
    quiz_id: str,
    workspace: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> QuizSessionResponse:
    try:
        return cast(
            QuizSessionResponse,
            await QuizService.get_session(db=db, workspace_id=workspace_id, quiz_id=quiz_id),
        )
    except QuizNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{quiz_id}/submit", response_model=QuizSessionResponse)
async def submit_quiz(
    workspace_id: str,
    quiz_id: str,
    body: QuizSubmitRequest,
    workspace: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> QuizSessionResponse:
    try:
        return cast(
            QuizSessionResponse,
            await QuizService.submit_quiz(
                db=db,
                workspace_id=workspace_id,
                quiz_id=quiz_id,
                request=body,
            ),
        )
    except QuizNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidQuizSubmissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
