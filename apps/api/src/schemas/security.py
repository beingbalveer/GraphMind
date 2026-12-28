"""Security, audit log, and CMEK API contracts (Enterprise 3.2)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class BaseSecuritySchema(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=to_camel,
    )


class AuditLogEntryResponse(BaseSecuritySchema):
    id: str
    sequence: int
    workspace_id: str
    actor_id: Optional[str] = None
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    summary: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    prev_hash: str
    entry_hash: str


class AuditLogListResponse(BaseSecuritySchema):
    entries: List[AuditLogEntryResponse]
    total: int
    limit: int
    offset: int


class AuditVerifyResponse(BaseSecuritySchema):
    valid: bool
    entries_checked: int
    first_invalid_sequence: Optional[int] = None


class SecurityStatusResponse(BaseSecuritySchema):
    can_manage: bool
    cmek_available: bool
    cmek_enabled: bool


class CmekKeyMetadata(BaseSecuritySchema):
    key_version: int
    status: str
    provider: str
    key_id: str
    created_at: datetime
    retired_at: Optional[datetime] = None


class CmekConfigResponse(BaseSecuritySchema):
    enabled: bool
    provider: Optional[str] = None
    key_id: Optional[str] = None
    current_key_version: Optional[int] = None
    available: bool
    available_providers: List[str] = Field(default_factory=list)
    keys: List[CmekKeyMetadata] = Field(default_factory=list)
    updated_at: Optional[datetime] = None


class CmekConfigUpdate(BaseSecuritySchema):
    enabled: bool
    provider: Optional[str] = None
    key_id: Optional[str] = None


class CmekRotateRequest(BaseSecuritySchema):
    provider: Optional[str] = None
    key_id: Optional[str] = None
