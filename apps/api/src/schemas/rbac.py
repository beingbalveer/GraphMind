from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field
from schemas.auth import BaseAuthSchema, Email

WorkspaceRole = Literal["viewer", "contributor", "editor", "admin"]
BranchRole = Literal["viewer", "contributor", "editor"]


class BranchOverrideResponse(BaseAuthSchema):
    branch_id: str
    role: str
    created_at: Optional[datetime] = None


class AccessResponse(BaseAuthSchema):
    workspace_id: str
    user_id: str
    role: str
    permissions: List[str] = Field(default_factory=list)
    is_admin: bool = False
    branch_overrides: List[BranchOverrideResponse] = Field(default_factory=list)


class MemberResponse(BaseAuthSchema):
    id: str
    workspace_id: str
    user_id: str
    email: str
    full_name: Optional[str] = None
    role: str
    is_owner: bool = False
    created_at: datetime
    branch_overrides: List[BranchOverrideResponse] = Field(default_factory=list)


class MemberAddRequest(BaseAuthSchema):
    email: Email
    role: WorkspaceRole = "viewer"


class MemberRoleUpdateRequest(BaseAuthSchema):
    role: WorkspaceRole


class BranchOverrideRequest(BaseAuthSchema):
    role: BranchRole
