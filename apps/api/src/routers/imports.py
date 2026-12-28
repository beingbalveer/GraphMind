"""Workspace import endpoints (FEATURE_RESEARCH §7.5).

``POST /api/v1/workspaces/{workspace_id}/import`` accepts either:

* ``application/json`` with ``{"sourceUrl": "https://..."}`` for YouTube, article
  and GitHub README URLs; or
* ``multipart/form-data`` with a ``file`` field for PDF/TXT/Markdown uploads.

Both paths require workspace write permission and return structured,
retry-aware error envelopes (``URL_BLOCKED``, ``UNSUPPORTED_SOURCE``,
``TRANSCRIPT_UNAVAILABLE``, ``SOURCE_UNAVAILABLE`` ...).
"""

from typing import Any, Dict

import structlog
from database import get_db
from dependencies import require_workspace_write
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, Request
from models.workspace import Workspace
from schemas.imports import ImportResultResponse
from schemas.roadmap_job import JobError
from services.file_service import MAX_FILE_SIZE_BYTES
from services.import_service import ImportService, ImportServiceError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile as StarletteUploadFile

logger = structlog.get_logger()

router = APIRouter(prefix="/workspaces/{workspace_id}/import", tags=["Import & Export"])


def get_import_service() -> ImportService:
    """Overridable dependency for deterministic fetcher/provider fixtures in tests."""
    return ImportService()


def _import_http_error(error: ImportServiceError) -> RoadmapHTTPError:
    return RoadmapHTTPError(
        error.status_code,
        JobError(
            code=error.code,
            message=error.message[:500],
            recoverable=error.retryable,
            next_action="retry" if error.retryable else "new_run",
            detail=[warning[:200] for warning in error.warnings[:20]],
        ),
    )


@router.post(
    "",
    response_model=ImportResultResponse,
    status_code=201,
    summary="Import a URL or uploaded document into a workspace graph draft",
)
async def import_source(
    workspace_id: str,
    request: Request,
    workspace: Workspace = Depends(require_workspace_write),
    service: ImportService = Depends(get_import_service),
    db: AsyncSession = Depends(get_db),
) -> Dict[str, Any]:
    content_type = (request.headers.get("content-type") or "").lower()
    try:
        if content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
            except Exception:
                raise ImportServiceError(
                    "VALIDATION_ERROR", "The upload form could not be read.", status_code=400
                ) from None
            upload = form.get("file")
            if not isinstance(upload, StarletteUploadFile):
                raise ImportServiceError(
                    "VALIDATION_ERROR", "Attach a file to import.", status_code=400
                )
            content = await upload.read(MAX_FILE_SIZE_BYTES + 1)
            result = await service.import_file(
                db,
                workspace,
                filename=upload.filename or "uploaded_document",
                content=content,
                content_type=upload.content_type,
            )
            return ImportResultResponse.model_validate(result).model_dump(by_alias=True)

        try:
            payload = await request.json()
        except Exception:
            raise ImportServiceError(
                "VALIDATION_ERROR", "Send a JSON body with a sourceUrl field.", status_code=400
            ) from None
        if not isinstance(payload, dict):
            raise ImportServiceError(
                "VALIDATION_ERROR", "Send a JSON object with a sourceUrl field.", status_code=400
            )
        source_url = payload.get("sourceUrl") or payload.get("source_url")
        if not isinstance(source_url, str):
            raise ImportServiceError(
                "VALIDATION_ERROR", "sourceUrl must be a string.", status_code=400
            )
        result = await service.import_url(db, workspace, source_url)
        return ImportResultResponse.model_validate(result).model_dump(by_alias=True)
    except ImportServiceError as error:
        raise _import_http_error(error) from None
    except RoadmapHTTPError:
        raise
    except Exception as exc:  # noqa: BLE001 - remove request body from JSONB via string
        logger.error("Import failed", workspace_id=workspace_id, error=str(exc))
        raise _import_http_error(
            ImportServiceError(
                "IMPORT_FAILED",
                "The source could not be imported. Please try again.",
                status_code=500,
                retryable=True,
            )
        ) from None
