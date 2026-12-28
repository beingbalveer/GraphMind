"""Workspace access, member role management and branch override endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

from database import get_db
from dependencies import get_current_user, require_workspace_admin, require_workspace_read
from fastapi import APIRouter, Depends, HTTPException, status
from models.rbac import WorkspaceBranchRole
from models.user import User, WorkspaceMember
from models.workspace import NodeModel, Workspace
from schemas.rbac import (
    AccessResponse,
    BranchOverrideRequest,
    BranchOverrideResponse,
    MemberAddRequest,
    MemberResponse,
    MemberRoleUpdateRequest,
)
from services.rbac import (
    ROLE_ADMIN,
    count_workspace_admins,
    get_workspace_role,
    normalize_role,
    permissions_for,
    sanitize_branch_role,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Workspace Access & RBAC"])


def _override_response(row: WorkspaceBranchRole) -> BranchOverrideResponse:
    return BranchOverrideResponse(
        branch_id=row.branch_node_id,
        role=normalize_role(row.role) or "viewer",
        created_at=row.created_at,
    )


async def _overrides_for_workspace(
    db: AsyncSession, workspace_id: str
) -> Dict[str, List[BranchOverrideResponse]]:
    rows = (
        await db.scalars(
            select(WorkspaceBranchRole)
            .where(WorkspaceBranchRole.workspace_id == workspace_id)
            .order_by(WorkspaceBranchRole.created_at)
        )
    ).all()
    grouped: Dict[str, List[BranchOverrideResponse]] = {}
    for row in rows:
        grouped.setdefault(row.user_id, []).append(_override_response(row))
    return grouped


async def _member_response(db: AsyncSession, workspace: Workspace, member: WorkspaceMember) -> MemberResponse:
    user = await db.get(User, member.user_id)
    overrides = (
        await db.scalars(
            select(WorkspaceBranchRole)
            .where(
                WorkspaceBranchRole.workspace_id == workspace.id,
                WorkspaceBranchRole.user_id == member.user_id,
            )
            .order_by(WorkspaceBranchRole.created_at)
        )
    ).all()
    return MemberResponse(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=user.email if user else "",
        full_name=user.full_name if user else None,
        role=normalize_role(member.role) or "viewer",
        is_owner=workspace.owner_id == member.user_id,
        created_at=member.created_at,
        branch_overrides=[_override_response(row) for row in overrides],
    )


async def _get_member(db: AsyncSession, workspace_id: str, member_id: str) -> WorkspaceMember:
    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.id == member_id,
            WorkspaceMember.workspace_id == workspace_id,
        )
    )
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")
    return member


@router.get("/access", response_model=AccessResponse)
async def get_my_access(
    workspace_id: str,
    workspace: Workspace = Depends(require_workspace_read),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AccessResponse:
    role = await get_workspace_role(db, workspace, current_user.id)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )
    overrides = (
        await db.scalars(
            select(WorkspaceBranchRole)
            .where(
                WorkspaceBranchRole.workspace_id == workspace.id,
                WorkspaceBranchRole.user_id == current_user.id,
            )
            .order_by(WorkspaceBranchRole.created_at)
        )
    ).all()
    return AccessResponse(
        workspace_id=workspace.id,
        user_id=current_user.id,
        role=role,
        permissions=permissions_for(role),
        is_admin=role == ROLE_ADMIN,
        branch_overrides=[_override_response(row) for row in overrides],
    )


@router.get("/members", response_model=List[MemberResponse])
async def list_workspace_members(
    workspace_id: str,
    workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> List[MemberResponse]:
    members = (
        await db.scalars(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    overrides = await _overrides_for_workspace(db, workspace_id)
    responses: List[MemberResponse] = []
    for member in members:
        user = await db.get(User, member.user_id)
        responses.append(
            MemberResponse(
                id=member.id,
                workspace_id=member.workspace_id,
                user_id=member.user_id,
                email=user.email if user else "",
                full_name=user.full_name if user else None,
                role=normalize_role(member.role) or "viewer",
                is_owner=workspace.owner_id == member.user_id,
                created_at=member.created_at,
                branch_overrides=overrides.get(member.user_id, []),
            )
        )
    return responses


@router.post("/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
async def add_workspace_member(
    workspace_id: str,
    payload: MemberAddRequest,
    workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> MemberResponse:
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No existing account found with that email address.",
        )
    existing = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user.id,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this workspace.",
        )
    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=user.id,
        role=payload.role,
    )
    db.add(member)
    await db.flush()
    await db.refresh(member)
    return await _member_response(db, workspace, member)


@router.patch("/members/{member_id}", response_model=MemberResponse)
async def update_member_role(
    workspace_id: str,
    member_id: str,
    payload: MemberRoleUpdateRequest,
    workspace: Workspace = Depends(require_workspace_admin),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemberResponse:
    member = await _get_member(db, workspace_id, member_id)
    if member.user_id == workspace.owner_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The workspace owner's role cannot be changed.",
        )
    old_role = normalize_role(member.role)
    new_role = normalize_role(payload.role) or "viewer"
    if old_role == ROLE_ADMIN and new_role != ROLE_ADMIN:
        admins = await count_workspace_admins(db, workspace)
        if admins <= 1 or (member.user_id == current_user.id and admins <= 1):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one workspace admin must remain.",
            )
    member.role = new_role
    await db.flush()
    await db.refresh(member)
    return await _member_response(db, workspace, member)


@router.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_workspace_member(
    workspace_id: str,
    member_id: str,
    workspace: Workspace = Depends(require_workspace_admin),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    member = await _get_member(db, workspace_id, member_id)
    if member.user_id == workspace.owner_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The workspace owner cannot be removed.",
        )
    if normalize_role(member.role) == ROLE_ADMIN:
        admins = await count_workspace_admins(db, workspace)
        if admins <= 1 or (member.user_id == current_user.id and admins <= 1):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="At least one workspace admin must remain.",
            )
    await db.execute(
        delete(WorkspaceBranchRole).where(
            WorkspaceBranchRole.workspace_id == workspace_id,
            WorkspaceBranchRole.user_id == member.user_id,
        )
    )
    await db.delete(member)
    await db.flush()


@router.put(
    "/members/{member_id}/branches/{branch_id}",
    response_model=BranchOverrideResponse,
)
async def set_branch_override(
    workspace_id: str,
    member_id: str,
    branch_id: str,
    payload: BranchOverrideRequest,
    workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> BranchOverrideResponse:
    member = await _get_member(db, workspace_id, member_id)
    branch = await db.get(NodeModel, branch_id)
    if branch is None or branch.workspace_id != workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch node not found in this workspace.",
        )
    role = sanitize_branch_role(payload.role)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Branch overrides may only be viewer, contributor, or editor.",
        )
    existing = await db.scalar(
        select(WorkspaceBranchRole).where(
            WorkspaceBranchRole.workspace_id == workspace_id,
            WorkspaceBranchRole.branch_node_id == branch_id,
            WorkspaceBranchRole.user_id == member.user_id,
        )
    )
    if existing is not None:
        existing.role = role
        existing.updated_at = datetime.now(timezone.utc)
        row = existing
    else:
        row = WorkspaceBranchRole(
            workspace_id=workspace_id,
            branch_node_id=branch_id,
            user_id=member.user_id,
            role=role,
        )
        db.add(row)
    await db.flush()
    await db.refresh(row)
    return _override_response(row)


@router.delete(
    "/members/{member_id}/branches/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_branch_override(
    workspace_id: str,
    member_id: str,
    branch_id: str,
    workspace: Workspace = Depends(require_workspace_admin),
    db: AsyncSession = Depends(get_db),
) -> None:
    member = await _get_member(db, workspace_id, member_id)
    row = await db.scalar(
        select(WorkspaceBranchRole).where(
            WorkspaceBranchRole.workspace_id == workspace_id,
            WorkspaceBranchRole.branch_node_id == branch_id,
            WorkspaceBranchRole.user_id == member.user_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch override not found.")
    await db.delete(row)
    await db.flush()
