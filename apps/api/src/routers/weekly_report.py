from database import get_db
from dependencies import require_workspace_read, require_workspace_write
from fastapi import APIRouter, Depends, HTTPException, status
from models.workspace import Workspace
from schemas.weekly_report import (
    WeeklyKnowledgeReportResponse,
    WeeklyReportActionRequest,
    WeeklyReportActionResponse,
)
from services.weekly_report_service import (
    WeeklyReportConflictError,
    WeeklyReportNotFoundError,
    WeeklyReportService,
    WeeklyReportValidationError,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/workspaces/{workspace_id}/curator/reports",
    tags=["Weekly Knowledge Report"],
)


def _raise_for_weekly_report_error(exc: Exception) -> None:
    if isinstance(exc, WeeklyReportNotFoundError):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, WeeklyReportValidationError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if isinstance(exc, WeeklyReportConflictError):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    raise exc


@router.get("/weekly", response_model=WeeklyKnowledgeReportResponse)
async def get_weekly_knowledge_report(
    workspace_id: str,
    _auth_ws: Workspace = Depends(require_workspace_read),
    db: AsyncSession = Depends(get_db),
) -> WeeklyKnowledgeReportResponse:
    try:
        return await WeeklyReportService.get_weekly_report(db, workspace_id)
    except WeeklyReportNotFoundError as exc:
        _raise_for_weekly_report_error(exc)
        raise


@router.post(
    "/{report_id}/dismiss",
    response_model=WeeklyKnowledgeReportResponse,
)
async def dismiss_weekly_knowledge_report(
    workspace_id: str,
    report_id: str,
    _auth_ws: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> WeeklyKnowledgeReportResponse:
    try:
        return await WeeklyReportService.dismiss_report(db, workspace_id, report_id)
    except WeeklyReportNotFoundError as exc:
        _raise_for_weekly_report_error(exc)
        raise


@router.post(
    "/{report_id}/items/{item_id}/actions",
    response_model=WeeklyReportActionResponse,
)
async def apply_weekly_report_item_action(
    workspace_id: str,
    report_id: str,
    item_id: str,
    body: WeeklyReportActionRequest,
    _auth_ws: Workspace = Depends(require_workspace_write),
    db: AsyncSession = Depends(get_db),
) -> WeeklyReportActionResponse:
    try:
        return await WeeklyReportService.apply_item_action(
            db,
            workspace_id=workspace_id,
            report_id=report_id,
            item_id=item_id,
            action=body.action,
        )
    except (
        WeeklyReportNotFoundError,
        WeeklyReportValidationError,
        WeeklyReportConflictError,
    ) as exc:
        _raise_for_weekly_report_error(exc)
        raise
