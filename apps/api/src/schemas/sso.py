from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import Field, field_validator
from schemas.auth import BaseAuthSchema

JitRole = Literal["viewer", "contributor", "editor"]


class SsoProviderCreate(BaseAuthSchema):
    name: str = Field(min_length=1, max_length=128)
    protocol: Literal["oidc", "saml"]
    enabled: bool = True

    # OIDC configuration
    issuer: Optional[str] = Field(default=None, max_length=512)
    authorization_endpoint: Optional[str] = Field(default=None, max_length=512)
    token_endpoint: Optional[str] = Field(default=None, max_length=512)
    jwks_uri: Optional[str] = Field(default=None, max_length=512)
    client_id: Optional[str] = Field(default=None, max_length=255)
    client_secret: Optional[str] = Field(default=None, max_length=2048)
    scopes: Optional[str] = Field(default=None, max_length=255)

    # SAML configuration
    sso_url: Optional[str] = Field(default=None, max_length=512)
    entity_id: Optional[str] = Field(default=None, max_length=512)
    sp_entity_id: Optional[str] = Field(default=None, max_length=512)
    certificate: Optional[str] = Field(default=None)

    # Claim/attribute mapping (OIDC uses *_claim; SAML accepts both families)
    email_claim: Optional[str] = Field(default=None, max_length=128)
    name_claim: Optional[str] = Field(default=None, max_length=128)
    groups_claim: Optional[str] = Field(default=None, max_length=128)
    email_verified_claim: Optional[str] = Field(default=None, max_length=128)
    email_attribute: Optional[str] = Field(default=None, max_length=255)
    name_attribute: Optional[str] = Field(default=None, max_length=255)
    groups_attribute: Optional[str] = Field(default=None, max_length=255)

    allowed_domains: List[str] = Field(min_length=1)
    default_role: JitRole = "viewer"
    group_role_map: Dict[str, JitRole] = Field(default_factory=dict)

    @field_validator("allowed_domains")
    @classmethod
    def _non_empty_domains(cls, value: List[str]) -> List[str]:
        if not value:
            raise ValueError("At least one allowed email domain is required")
        return value


class SsoProviderUpdate(BaseAuthSchema):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    protocol: Optional[Literal["oidc", "saml"]] = None
    enabled: Optional[bool] = None

    issuer: Optional[str] = Field(default=None, max_length=512)
    authorization_endpoint: Optional[str] = Field(default=None, max_length=512)
    token_endpoint: Optional[str] = Field(default=None, max_length=512)
    jwks_uri: Optional[str] = Field(default=None, max_length=512)
    client_id: Optional[str] = Field(default=None, max_length=255)
    client_secret: Optional[str] = Field(default=None, max_length=2048)
    scopes: Optional[str] = Field(default=None, max_length=255)

    sso_url: Optional[str] = Field(default=None, max_length=512)
    entity_id: Optional[str] = Field(default=None, max_length=512)
    sp_entity_id: Optional[str] = Field(default=None, max_length=512)
    certificate: Optional[str] = None

    email_claim: Optional[str] = Field(default=None, max_length=128)
    name_claim: Optional[str] = Field(default=None, max_length=128)
    groups_claim: Optional[str] = Field(default=None, max_length=128)
    email_verified_claim: Optional[str] = Field(default=None, max_length=128)
    email_attribute: Optional[str] = Field(default=None, max_length=255)
    name_attribute: Optional[str] = Field(default=None, max_length=255)
    groups_attribute: Optional[str] = Field(default=None, max_length=255)

    allowed_domains: Optional[List[str]] = None
    default_role: Optional[JitRole] = None
    group_role_map: Optional[Dict[str, JitRole]] = None


class SsoProviderResponse(BaseAuthSchema):
    id: str
    workspace_id: str
    name: str
    protocol: str
    enabled: bool
    issuer: Optional[str] = None
    authorization_endpoint: Optional[str] = None
    token_endpoint: Optional[str] = None
    jwks_uri: Optional[str] = None
    client_id: Optional[str] = None
    has_client_secret: bool = False
    scopes: Optional[str] = None
    sso_url: Optional[str] = None
    entity_id: Optional[str] = None
    sp_entity_id: Optional[str] = None
    certificate: Optional[str] = None
    email_claim: Optional[str] = None
    name_claim: Optional[str] = None
    groups_claim: Optional[str] = None
    email_verified_claim: Optional[str] = None
    email_attribute: Optional[str] = None
    name_attribute: Optional[str] = None
    groups_attribute: Optional[str] = None
    allowed_domains: List[str] = Field(default_factory=list)
    default_role: str = "viewer"
    group_role_map: Dict[str, str] = Field(default_factory=dict)
    callback_url: str
    created_at: datetime
    updated_at: datetime


class SsoDiscoveryProvider(BaseAuthSchema):
    provider_id: str
    name: str
    protocol: str
    start_url: str


class SsoDiscoveryResponse(BaseAuthSchema):
    domain: str
    provider: Optional[SsoDiscoveryProvider] = None
    providers: List[SsoDiscoveryProvider] = Field(default_factory=list)
