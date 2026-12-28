"""Owner-gated audit-log and CMEK security routes (Enterprise 3.2)."""

from datetime import datetime
from typing import Optional

from database import get_db
from dependencies import (
    get_current_user,
    require_workspace_owner,
    require_workspace_read,
)
from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.audit import AuditLogEntry
from models.user import User
from models.workspace import Workspace
from schemas.security import (
    AuditLogEntryResponse,
    AuditLogListResponse,
    AuditVerifyResponse,
    CmekConfigResponse,
    CmekConfigUpdate,
    CmekKeyMetadata,
    CmekRotateRequest,
    SecurityStatusResponse,
)
from services.audit_service import AuditService, to_audit_entry_dict
from services.security.cmek import (
    CmeKService,
    CmekUnavailableError,
    CmekValidationError,
    cmek_service,
)
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Audit Log & CMEK"])


def _entry_response(entry: AuditLogEntry) -> AuditLogEntryResponse:
    return AuditLogEntryResponse.model_validate(to_audit_entry_dict(entry))


async def _build_cmek_response(
    db: AsyncSession,
    workspace_id: str,
    service: CmeKService = cmek_service,
) -> CmekConfigResponse:
    config = await service.get_config(db, workspace_id)
    keys = await service.get_keys(db, workspace_id) if config is not None else []
    return CmekConfigResponse(
        enabled=bool(config and config.enabled),
        provider=config.provider if config else None,
        key_id=config.key_id if config else None,
        current_key_version=config.current_key_version if config else None,
        available=service.cmek_available(),
        available_providers=service.available_providers(),
        keys=[
            CmekKeyMetadata(
                key_version=key.key_version,
                status=key.status,
                provider=key.provider,
                key_id=key.key_id,
                created_at=key.created_at,
                retired_at=key.retired_at,
            )
            for key in keys
        ],
        updated_at=config.updated_at if config else None,
    )


@router.get("/audit-log", response_model=AuditLogListResponse)
async def list_audit_log(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    action: Optional[str] = Query(default=None),
    actor_id: Optional[str] = Query(default=None),
    target_type: Optional[str] = Query(default=None),
    target_id: Optional[str] = Query(default=None),
    start_date: Optional[datetime] = Query(default=None),
    end_date: Optional[datetime] = Query(default=None),
    _auth_ws: Workspace = Depends(require_workspace_owner),
    db: AsyncSession = Depends(get_db),
) -> AuditLogListResponse:
    """Return a paginated, filterable slice of this workspace's audit trail."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date must be before or equal to end_date.",
        )
    entries, total = await AuditService.query_entries(
        db,
        workspace_id,
        limit=limit,
        offset=offset,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        start_date=start_date,
        end_date=end_date,
    )
    return AuditLogListResponse(
        entries=[_entry_response(entry) for entry in entries],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/audit-log/verify", response_model=AuditVerifyResponse)
async def verify_audit_log(
    workspace_id: str,
    _auth_ws: Workspace = Depends(require_workspace_owner),
    db: AsyncSession = Depends(get_db),
) -> AuditVerifyResponse:
    """Re-hash the audit chain and compare it against the head anchor."""
    valid, entries_checked, first_invalid = await AuditService.verify_chain(db)
    return AuditVerifyResponse(
        valid=valid,
        entries_checked=entries_checked,
        first_invalid_sequence=first_invalid,
    )


@router.get("/security/status", response_model=SecurityStatusResponse)
async def get_security_status(
    workspace_id: str,
    auth_ws: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityStatusResponse:
    """Read-gated status that tells clients whether to show owner controls."""
    config = await cmek_service.get_config(db, workspace_id)
    return SecurityStatusResponse(
        can_manage=auth_ws.owner_id == current_user.id,
        cmek_available=cmek_service.cmek_available(),
        cmek_enabled=bool(config and config.enabled),
    )


@router.get("/security/cmek", response_model=CmekConfigResponse)
async def get_cmek_config(
    workspace_id: str,
    _auth_ws: Workspace = Depends(require_workspace_owner),
    db: AsyncSession = Depends(get_db),
) -> CmekConfigResponse:
    """Return workspace CMEK metadata and retained key versions (never key material)."""
    return await _build_cmek_response(db, workspace_id)


@router.put("/security/cmek", response_model=CmekConfigResponse)
async def update_cmek_config(
    workspace_id: str,
    payload: CmekConfigUpdate,
    _auth_ws: Workspace = Depends(require_workspace_owner),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CmekConfigResponse:
    """Enable or disable CMEK for this workspace."""
    if payload.enabled:
        try:
            await cmek_service.enable_workspace(
                db,
                workspace_id,
                actor_id=current_user.id,
                provider_name=payload.provider,
                key_id=payload.key_id,
            )
        except CmekValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        except CmekUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(exc),
            ) from exc
    else:
        await cmek_service.disable_workspace(
            db, workspace_id, actor_id=current_user.id
        )
    return await _build_cmek_response(db, workspace_id)


@router.post("/security/cmek/rotate", response_model=CmekConfigResponse)
async def rotate_cmek_key(
    workspace_id: str,
    payload: Optional[CmekRotateRequest] = None,
    _auth_ws: Workspace = Depends(require_workspace_owner),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CmekConfigResponse:
    """Create a new active DEK version while retaining old wrapped keys."""
    try:
        await cmek_service.rotate_workspace(
            db,
            workspace_id,
            actor_id=current_user.id,
            provider_name=payload.provider if payload else None,
            key_id=payload.key_id if payload else None,
        )
    except CmekValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except CmekUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return await _build_cmek_response(db, workspace_id)
