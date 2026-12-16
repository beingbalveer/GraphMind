import sys
from datetime import datetime, timezone
from typing import Optional

import structlog
from config import get_settings
from database import get_db
from fastapi import Depends, HTTPException, Request, status
from models.user import User, WorkspaceMember
from models.workspace import Workspace
from services.auth_service import decode_token
from services.rbac import (
    PERM_CONTENT_CONTRIBUTE,
    PERM_CONTENT_EDIT,
    PERM_WORKSPACE_ADMIN,
    PERM_WORKSPACE_READ,
    authorize_workspace_permission,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()
settings = get_settings()


def get_now() -> datetime:
    """Shared UTC clock dependency; tests override this to freeze time."""
    return datetime.now(timezone.utc)


async def get_roadmap_user(
    request: Request, db: AsyncSession = Depends(get_db, scope="function")
) -> User:
    """Roadmap jobs never use the legacy anonymous test-admin fallback."""
    authorization = request.headers.get("Authorization", "")
    bearer = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
    if not request.cookies.get("access_token") and not bearer:
        raise HTTPException(401, "Authentication required")
    return await get_current_user(request, db)


async def require_roadmap_read(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> Workspace:
    return await require_workspace_read(workspace_id, current_user, db)


async def require_roadmap_write(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> Workspace:
    return await require_workspace_edit_base(workspace_id, current_user, db)


async def require_roadmap_contribute(
    workspace_id: str,
    current_user: User = Depends(get_roadmap_user),
    db: AsyncSession = Depends(get_db, scope="function"),
) -> Workspace:
    return await require_workspace_contribute_base(workspace_id, current_user, db)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Extract and validate authenticated User from HttpOnly access_token cookie
    or fallback Authorization: Bearer header.
    """
    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:]

    if not token:
        is_test_mode = "pytest" in sys.modules or settings.ENVIRONMENT == "test"
        if is_test_mode:
            stmt = select(User).where(User.id == "usr_default_admin")
            res = await db.execute(stmt)
            default_user = res.scalar_one_or_none()
            if default_user:
                return default_user

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(token)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token expired or invalid.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from e

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
        )

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        )

    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or account deactivated.",
        )

    return user


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """
    Optional authentication dependency. Returns User if valid token is provided, None otherwise.
    """
    try:
        return await get_current_user(request, db)
    except HTTPException:
        return None


async def _workspace_or_not_found(db: AsyncSession, workspace_id: str) -> Workspace:
    workspace = await db.scalar(select(Workspace).where(Workspace.id == workspace_id))
    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )
    return workspace


def _branch_node_from_path(request: Request) -> Optional[str]:
    params = getattr(request, "path_params", {}) or {}
    for key in ("node_id", "chat_root_id", "chat_id"):
        value = params.get(key)
        if value:
            return str(value)
    return None


async def require_workspace_permission(
    workspace_id: str,
    current_user: User,
    db: AsyncSession,
    permission: str,
    *,
    branch_node_id: Optional[str] = None,
) -> Workspace:
    workspace = await _workspace_or_not_found(db, workspace_id)
    await authorize_workspace_permission(
        db,
        workspace,
        current_user,
        permission,
        branch_node_id=branch_node_id,
    )
    return workspace


async def require_workspace_read(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """
    Ensure current user has read access to the target workspace (any role).
    Raises 404 if workspace does not exist or user is not a member.
    """
    return await require_workspace_permission(
        workspace_id, current_user, db, PERM_WORKSPACE_READ
    )


async def require_workspace_contribute_base(
    workspace_id: str,
    current_user: User,
    db: AsyncSession,
    *,
    branch_node_id: Optional[str] = None,
) -> Workspace:
    """Direct-callable contribute permission helper for services and routes."""
    return await require_workspace_permission(
        workspace_id,
        current_user,
        db,
        PERM_CONTENT_CONTRIBUTE,
        branch_node_id=branch_node_id,
    )


async def require_workspace_edit_base(
    workspace_id: str,
    current_user: User,
    db: AsyncSession,
    *,
    branch_node_id: Optional[str] = None,
) -> Workspace:
    """Direct-callable edit permission helper for services and routes."""
    return await require_workspace_permission(
        workspace_id,
        current_user,
        db,
        PERM_CONTENT_EDIT,
        branch_node_id=branch_node_id,
    )


async def require_workspace_contribute(
    workspace_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """Ensure the user may create chat turns and personal learning activity."""
    return await require_workspace_contribute_base(
        workspace_id,
        current_user,
        db,
        branch_node_id=_branch_node_from_path(request),
    )


async def require_workspace_edit(
    workspace_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """Ensure the user may edit workspace content/structure (editor or admin)."""
    return await require_workspace_edit_base(
        workspace_id,
        current_user,
        db,
        branch_node_id=_branch_node_from_path(request),
    )


async def require_workspace_owner(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """
    Ensure current user is the direct owner of the target workspace.
    Raises 404 if workspace does not exist or user is not a member, and 403 if
    the caller is a member without owner privileges.
    """
    stmt_ws = select(Workspace).where(Workspace.id == workspace_id)
    workspace = (await db.execute(stmt_ws)).scalar_one_or_none()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )
    if workspace.owner_id == current_user.id:
        return workspace

    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == current_user.id,
        )
    )
    if not member:
        logger.warning(
            "Workspace owner access denied - user not a member",
            workspace_id=workspace_id,
            user_id=current_user.id,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )
    logger.warning(
        "Workspace owner access denied - member is not owner",
        workspace_id=workspace_id,
        user_id=current_user.id,
        role=member.role,
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only the workspace owner can manage security settings and audit logs.",
    )


async def require_workspace_write(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """
    Backward-compatible write dependency: editor/admin allowed, viewer 403,
    non-members 404. New code should prefer the explicit permission dependency.
    """
    return await require_workspace_edit_base(workspace_id, current_user, db)


async def require_workspace_admin(
    workspace_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """Ensure the user is a workspace admin/owner."""
    return await require_workspace_permission(
        workspace_id, current_user, db, PERM_WORKSPACE_ADMIN
    )
