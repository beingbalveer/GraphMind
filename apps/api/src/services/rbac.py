"""Central role-based access control policy and resolution helpers.

Roles (least to most privileged): viewer, contributor, editor, admin.
Legacy ``owner`` rows are treated as ``admin``. Branch overrides can only
adjust ``content.contribute`` / ``content.edit`` for a node subtree and can
never grant ``workspace.admin``.
"""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, status
from models.rbac import WorkspaceBranchRole
from models.user import User, WorkspaceMember
from models.workspace import NodeModel, Workspace
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ROLE_VIEWER = "viewer"
ROLE_CONTRIBUTOR = "contributor"
ROLE_EDITOR = "editor"
ROLE_ADMIN = "admin"

ROLES = (ROLE_VIEWER, ROLE_CONTRIBUTOR, ROLE_EDITOR, ROLE_ADMIN)
BRANCH_ROLES = (ROLE_VIEWER, ROLE_CONTRIBUTOR, ROLE_EDITOR)
LEGACY_ROLE_ALIASES = {"owner": ROLE_ADMIN}

PERM_WORKSPACE_READ = "workspace.read"
PERM_CONTENT_CONTRIBUTE = "content.contribute"
PERM_CONTENT_EDIT = "content.edit"
PERM_WORKSPACE_ADMIN = "workspace.admin"

ALL_PERMISSIONS = (
    PERM_WORKSPACE_READ,
    PERM_CONTENT_CONTRIBUTE,
    PERM_CONTENT_EDIT,
    PERM_WORKSPACE_ADMIN,
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    ROLE_VIEWER: frozenset({PERM_WORKSPACE_READ}),
    ROLE_CONTRIBUTOR: frozenset({PERM_WORKSPACE_READ, PERM_CONTENT_CONTRIBUTE}),
    ROLE_EDITOR: frozenset(
        {PERM_WORKSPACE_READ, PERM_CONTENT_CONTRIBUTE, PERM_CONTENT_EDIT}
    ),
    ROLE_ADMIN: frozenset(
        {
            PERM_WORKSPACE_READ,
            PERM_CONTENT_CONTRIBUTE,
            PERM_CONTENT_EDIT,
            PERM_WORKSPACE_ADMIN,
        }
    ),
}


def normalize_role(role: Optional[str]) -> Optional[str]:
    """Map legacy/unknown role strings to a canonical role safely."""
    if role is None:
        return None
    cleaned = str(role).strip().lower()
    mapped = LEGACY_ROLE_ALIASES.get(cleaned, cleaned)
    if mapped in ROLES:
        return mapped
    if cleaned in {"member", "read", "readonly", "guest"}:
        return ROLE_VIEWER
    if cleaned in {"write", "writer"}:
        return ROLE_EDITOR
    return ROLE_VIEWER


def sanitize_branch_role(role: str) -> Optional[str]:
    normalized = normalize_role(role)
    if normalized in BRANCH_ROLES:
        return normalized
    return None


def permissions_for(role: Optional[str]) -> list[str]:
    normalized = normalize_role(role)
    if normalized is None:
        return []
    return sorted(ROLE_PERMISSIONS[normalized])


def has_permission(role: Optional[str], permission: str) -> bool:
    normalized = normalize_role(role)
    if normalized is None:
        return False
    return permission in ROLE_PERMISSIONS[normalized]


def role_rank(role: Optional[str]) -> int:
    normalized = normalize_role(role)
    return ROLES.index(normalized) if normalized in ROLES else -1


async def get_workspace_role(
    session: AsyncSession, workspace: Workspace, user_id: str
) -> Optional[str]:
    """Return the canonical workspace role for a user, or None for non-members."""
    if workspace.owner_id == user_id:
        return ROLE_ADMIN
    member = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace.id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if member is None:
        return None
    return normalize_role(member.role)


async def get_membership(
    session: AsyncSession, workspace_id: str, user_id: str
) -> Optional[WorkspaceMember]:
    member: Optional[WorkspaceMember] = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    return member


async def node_ancestor_ids(
    session: AsyncSession, workspace_id: str, node_id: str
) -> list[str]:
    """Return [node_id, parent, ..., root] for a node within the workspace."""
    chain: list[str] = []
    seen: set[str] = set()
    current_id: Optional[str] = node_id
    while current_id and current_id not in seen and len(chain) < 200:
        node = await session.get(NodeModel, current_id)
        if node is None or node.workspace_id != workspace_id:
            break
        chain.append(node.id)
        seen.add(node.id)
        current_id = node.parent_id
    return chain


async def resolve_effective_role(
    session: AsyncSession,
    workspace: Workspace,
    user_id: str,
    branch_node_id: Optional[str] = None,
) -> Optional[str]:
    """Resolve effective role, applying the nearest branch override when scoped.

    Workspace admins are never downgraded by branch overrides and branch
    overrides cannot grant admin. Non-members always receive ``None``.
    """
    base = await get_workspace_role(session, workspace, user_id)
    if base is None or base == ROLE_ADMIN or not branch_node_id:
        return base
    ancestors = await node_ancestor_ids(session, workspace.id, branch_node_id)
    if not ancestors:
        return base
    rows = (
        await session.scalars(
            select(WorkspaceBranchRole).where(
                WorkspaceBranchRole.workspace_id == workspace.id,
                WorkspaceBranchRole.user_id == user_id,
                WorkspaceBranchRole.branch_node_id.in_(ancestors),
            )
        )
    ).all()
    by_branch = {row.branch_node_id: row for row in rows}
    for ancestor_id in ancestors:
        row = by_branch.get(ancestor_id)
        if row is not None:
            override = sanitize_branch_role(row.role)
            if override is not None:
                return override
    return base


async def authorize_workspace_permission(
    session: AsyncSession,
    workspace: Workspace,
    user: User,
    permission: str,
    *,
    branch_node_id: Optional[str] = None,
) -> str:
    """Enforce a permission; raises 404 for non-members and 403 for denied roles."""
    effective = await resolve_effective_role(session, workspace, user.id, branch_node_id)
    if effective is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found or access denied.",
        )
    scoped_permission = (
        permission
        if permission in (PERM_CONTENT_CONTRIBUTE, PERM_CONTENT_EDIT)
        else None
    )
    if scoped_permission is None:
        # Workspace-level permissions are always evaluated against the base role.
        base = await get_workspace_role(session, workspace, user.id)
        allowed = has_permission(base, permission)
    else:
        allowed = has_permission(effective, permission)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your role does not have permission to perform this action.",
        )
    return effective


async def can_workspace_permission(
    session: AsyncSession,
    workspace: Workspace,
    user_id: str,
    permission: str,
    *,
    branch_node_id: Optional[str] = None,
) -> bool:
    effective = await resolve_effective_role(session, workspace, user_id, branch_node_id)
    return has_permission(effective, permission)


async def count_workspace_admins(session: AsyncSession, workspace: Workspace) -> int:
    """Count active admins including the direct workspace owner."""
    members = (
        await session.scalars(
            select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace.id)
        )
    ).all()
    admin_ids = {workspace.owner_id}
    for member in members:
        if normalize_role(member.role) == ROLE_ADMIN:
            admin_ids.add(member.user_id)
    return len(admin_ids)
