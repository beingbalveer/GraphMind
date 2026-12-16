import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from database import Base
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SsoProvider(Base):
    """Workspace-scoped OIDC or SAML identity provider configuration."""

    __tablename__ = "sso_providers"
    __table_args__ = (
        Index("idx_sso_providers_workspace", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"sso_{uuid.uuid4().hex[:12]}",
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, default="SSO Provider")
    protocol: Mapped[str] = mapped_column(String(16), nullable=False, default="oidc")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Non-secret provider configuration (endpoints, claim names, role map, etc.).
    config: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    # Write-only OIDC client secret. Never serialized in API responses.
    client_secret: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )


class SsoDomain(Base):
    """Globally unique normalized email domain bound to one SSO provider."""

    __tablename__ = "sso_domains"
    __table_args__ = (
        UniqueConstraint("domain", name="uq_sso_domain"),
        Index("idx_sso_domains_provider", "provider_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"ssod_{uuid.uuid4().hex[:12]}",
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sso_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class SsoIdentity(Base):
    """Links an external SSO subject to a local user account."""

    __tablename__ = "sso_identities"
    __table_args__ = (
        UniqueConstraint("provider_id", "subject", name="uq_sso_identity_subject"),
        Index("idx_sso_identities_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"ssoid_{uuid.uuid4().hex[:12]}",
    )
    provider_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sso_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject: Mapped[str] = mapped_column(String(512), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class SsoAuthFlow(Base):
    """Single-use, expiring authorization flow state for OIDC and SAML."""

    __tablename__ = "sso_auth_flows"
    __table_args__ = (
        UniqueConstraint("state", name="uq_sso_auth_flow_state"),
        UniqueConstraint("request_id", name="uq_sso_auth_flow_request_id"),
        Index("idx_sso_auth_flows_provider", "provider_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"ssoflow_{uuid.uuid4().hex[:12]}",
    )
    provider_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sso_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    protocol: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[str] = mapped_column(String(255), nullable=False)
    nonce: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    code_verifier: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    return_to: Mapped[str] = mapped_column(String(512), nullable=False, default="/")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class SsoConsumedAssertion(Base):
    """Replay protection record for OIDC jti / token hashes and SAML assertion IDs."""

    __tablename__ = "sso_consumed_assertions"
    __table_args__ = (
        UniqueConstraint(
            "provider_id", "identifier", name="uq_sso_consumed_assertion_identifier"
        ),
        Index("idx_sso_consumed_assertions_provider", "provider_id"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: f"ssoassert_{uuid.uuid4().hex[:12]}",
    )
    provider_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("sso_providers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    identifier: Mapped[str] = mapped_column(String(512), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
