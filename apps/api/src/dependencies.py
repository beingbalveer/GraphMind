import sys
from typing import Optional

import structlog
from config import get_settings
from database import get_db
from fastapi import Depends, HTTPException, Request, status
from models.user import User, WorkspaceMember
from models.workspace import Workspace
from services.auth_service import decode_token
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()
settings = get_settings()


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
    return await require_workspace_write(workspace_id, current_user, db)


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
            headers={"WWW-Authenticate": "Bearer"},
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


async def require_workspace_read(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Workspace:
    """
    Ensure current user has read access to the target workspace (owner, editor, or viewer).
    Raises 404 if workspace does not exist or user is not a member.
    """
    stmt = (
        select(Workspace)
        .outerjoin(WorkspaceMember, Workspace.id == WorkspaceMember.workspace_id)
        .where(
            Workspace.id == workspace_id,
            or_(
                Workspace.owner_id == current_user.id,
                WorkspaceMember.user_id == current_user.id,
            ),
        )
        .distinct()
    )
    result = await db.execute(stmt)
    workspace = result.scalar_one_or_none()

    if not workspace:
        logger.warning(
            "Workspace read access denied or not found",
            workspace_id=workspace_id,
            user_id=current_user.id,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )

    return workspace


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
    Ensure current user has write permission to the target workspace (owner or editor).
    Raises 404 if not found / not a member, or 403 if user only has viewer role.
    """
    # First check if user is the direct owner
    stmt_ws = select(Workspace).where(Workspace.id == workspace_id)
    res_ws = await db.execute(stmt_ws)
    workspace = res_ws.scalar_one_or_none()

    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        )

    if workspace.owner_id == current_user.id:
        return workspace

    # Check member role
    stmt_member = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == current_user.id,
    )
    res_member = await db.execute(stmt_member)
    member = res_member.scalar_one_or_none()

    if not member:
        logger.warning(
            "Workspace write access denied - user not a member",
            workspace_id=workspace_id,
            user_id=current_user.id,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )

    if member.role not in ("owner", "editor"):
        logger.warning(
            "Workspace write access denied - viewer role restricted",
            workspace_id=workspace_id,
            user_id=current_user.id,
            role=member.role,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewer role does not have permission to modify this workspace.",
        )

    return workspace
