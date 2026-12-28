"""Customer-managed envelope encryption service (Enterprise 3.2).

Each workspace gets a random 32-byte data encryption key (DEK) that is wrapped
by the configured key provider and stored only in wrapped form. Sensitive text
fields are encrypted with AES-256-GCM using a fresh nonce and AAD binding
``workspace_id:field_name``. Envelopes are self-describing (provider, keyId,
keyVersion, nonce, ciphertext) so decrypt resolves the exact retained key
version after rotation. Global CMEK disabled (the default) is a pass-through
for new writes; already-encrypted values remain decryptable after disable and
rotation.
"""

import base64
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import get_settings
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from models.security import WorkspaceCmekConfig, WorkspaceCmekKey
from services.audit_service import AuditService
from services.security.key_providers import (
    SUPPORTED_PROVIDERS,
    KeyProvider,
    KeyProviderError,
    build_key_provider,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ENVELOPE_PREFIX = "gmcmek:v1:"
ENVELOPE_VERSION = 1
FIELD_CIPHER = "AES-256-GCM"
MAX_KEY_ID_LENGTH = 512


class CmekError(RuntimeError):
    """Base error for CMEK operations."""


class CmekUnavailableError(CmekError):
    """Enabled or provider configuration cannot satisfy the request."""


class CmekValidationError(CmekError):
    """Caller supplied an invalid provider or key identifier."""


class CmekDecryptionError(CmekError):
    """Stored ciphertext failed key resolution, unwrapping, or integrity checks."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def field_aad(workspace_id: str, field_name: str) -> bytes:
    return f"{workspace_id}:{field_name}".encode("utf-8")


def is_encrypted_value(value: Optional[str]) -> bool:
    return isinstance(value, str) and value.startswith(ENVELOPE_PREFIX)


def encode_envelope(
    *,
    provider: str,
    key_id: str,
    key_version: int,
    nonce: bytes,
    ciphertext: bytes,
) -> str:
    payload = {
        "v": ENVELOPE_VERSION,
        "alg": FIELD_CIPHER,
        "provider": provider,
        "keyId": key_id,
        "keyVersion": key_version,
        "nonce": base64.urlsafe_b64encode(nonce).decode("ascii"),
        "ciphertext": base64.urlsafe_b64encode(ciphertext).decode("ascii"),
    }
    return ENVELOPE_PREFIX + json.dumps(payload, sort_keys=True, separators=(",", ":"))


def parse_envelope(value: str) -> Dict[str, Any]:
    if not is_encrypted_value(value):
        raise CmekDecryptionError("Value is not an encrypted envelope.")
    try:
        payload = json.loads(value[len(ENVELOPE_PREFIX) :])
    except Exception as exc:
        raise CmekDecryptionError("Encrypted field envelope is malformed.") from exc
    if not isinstance(payload, dict) or payload.get("v") != ENVELOPE_VERSION:
        raise CmekDecryptionError("Encrypted field envelope version is unsupported.")
    for key in ("provider", "keyId", "keyVersion", "nonce", "ciphertext"):
        if key not in payload:
            raise CmekDecryptionError("Encrypted field envelope is incomplete.")
    if not isinstance(payload.get("keyVersion"), int) or payload["keyVersion"] < 1:
        raise CmekDecryptionError("Encrypted field envelope key version is invalid.")
    return payload


class CmeKService:
    """Envelope-encryption lifecycle and field helpers."""

    def __init__(self, providers: Optional[Dict[str, KeyProvider]] = None):
        self._provider_overrides: Dict[str, KeyProvider] = dict(providers or {})

    def _build_provider(self, provider_name: str) -> KeyProvider:
        if provider_name in self._provider_overrides:
            return self._provider_overrides[provider_name]
        settings = get_settings()
        try:
            return build_key_provider(provider_name, settings)
        except KeyProviderError as exc:
            raise CmekValidationError(str(exc)) from exc

    def _provider_availability_error(self, provider_name: str) -> str:
        if provider_name not in SUPPORTED_PROVIDERS and provider_name not in self._provider_overrides:
            return (
                f"Unsupported CMEK key provider '{provider_name}'. "
                f"Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
            )
        provider = self._build_provider(provider_name)
        config_error = getattr(provider, "configuration_error", None)
        if callable(config_error):
            message = config_error()
            if message:
                return str(message)
        if provider_name == "local":
            return "CMEK local provider requires CMEK_LOCAL_MASTER_KEY (32-byte base64 or hex)."
        if provider_name == "aws_kms":
            return (
                "AWS KMS provider is not configured: set CMEK_AWS_KMS_KEY_ID, "
                "CMEK_AWS_REGION and install/configure the AWS SDK."
            )
        if provider_name == "gcp_kms":
            return (
                "GCP Cloud KMS provider is not configured: set CMEK_GCP_KMS_KEY_NAME "
                "and install/configure the GCP KMS SDK."
            )
        return f"CMEK key provider '{provider_name}' is not available."

    def get_provider(self, provider_name: str) -> KeyProvider:
        provider = self._build_provider(provider_name)
        if not provider.is_available():
            raise CmekUnavailableError(self._provider_availability_error(provider_name))
        return provider

    def available_providers(self) -> List[str]:
        available: List[str] = []
        candidates = list(dict.fromkeys([*SUPPORTED_PROVIDERS, *self._provider_overrides.keys()]))
        for name in candidates:
            try:
                provider = self._build_provider(name)
                if provider.is_available():
                    available.append(name)
            except CmekError:
                continue
        return available

    def cmek_available(self) -> bool:
        settings = get_settings()
        return bool(settings.CMEK_ENABLED and self.available_providers())

    def _resolve_key_id(
        self,
        provider_name: str,
        requested_key_id: Optional[str],
        settings: object,
    ) -> str:
        if requested_key_id is not None and requested_key_id.strip():
            key_id = requested_key_id.strip()
            if len(key_id) > MAX_KEY_ID_LENGTH:
                raise CmekValidationError(
                    f"Key identifier must be at most {MAX_KEY_ID_LENGTH} characters."
                )
            return key_id
        if provider_name == "local":
            return "local-master"
        if provider_name == "aws_kms":
            configured = getattr(settings, "CMEK_AWS_KMS_KEY_ID", None)
            if isinstance(configured, str) and configured.strip():
                return configured.strip()
            raise CmekValidationError("AWS KMS provider requires a key identifier.")
        if provider_name == "gcp_kms":
            configured = getattr(settings, "CMEK_GCP_KMS_KEY_NAME", None)
            if isinstance(configured, str) and configured.strip():
                return configured.strip()
            raise CmekValidationError("GCP Cloud KMS provider requires a key identifier.")
        raise CmekValidationError(f"Unsupported CMEK key provider '{provider_name}'.")

    async def get_config(
        self, session: AsyncSession, workspace_id: str
    ) -> Optional[WorkspaceCmekConfig]:
        return await session.get(WorkspaceCmekConfig, workspace_id)

    async def get_keys(
        self, session: AsyncSession, workspace_id: str
    ) -> List[WorkspaceCmekKey]:
        return list(
            (
                await session.scalars(
                    select(WorkspaceCmekKey)
                    .where(WorkspaceCmekKey.workspace_id == workspace_id)
                    .order_by(WorkspaceCmekKey.key_version.asc())
                )
            ).all()
        )

    async def _get_key_row(
        self, session: AsyncSession, workspace_id: str, key_version: int
    ) -> Optional[WorkspaceCmekKey]:
        return await session.scalar(
            select(WorkspaceCmekKey).where(
                WorkspaceCmekKey.workspace_id == workspace_id,
                WorkspaceCmekKey.key_version == key_version,
            )
        )

    async def _create_key_version(
        self,
        session: AsyncSession,
        workspace_id: str,
        provider_name: str,
        key_id: str,
        existing_keys: List[WorkspaceCmekKey],
        provider: KeyProvider,
    ) -> WorkspaceCmekKey:
        now = _utc_now()
        for key in existing_keys:
            if key.status == "active":
                key.status = "retired"
                key.retired_at = now
        next_version = max((key.key_version for key in existing_keys), default=0) + 1
        dek = os.urandom(32)
        try:
            wrapped_dek = provider.wrap_dek(dek, key_id)
        except KeyProviderError as exc:
            raise CmekUnavailableError(str(exc)) from exc
        finally:
            del dek
        key_row = WorkspaceCmekKey(
            id=f"cmk_{uuid.uuid4().hex[:12]}",
            workspace_id=workspace_id,
            key_version=next_version,
            provider=provider_name,
            key_id=key_id,
            wrapped_dek=wrapped_dek,
            status="active",
            created_at=now,
        )
        session.add(key_row)
        return key_row

    async def enable_workspace(
        self,
        session: AsyncSession,
        workspace_id: str,
        *,
        actor_id: Optional[str],
        provider_name: Optional[str] = None,
        key_id: Optional[str] = None,
    ) -> WorkspaceCmekConfig:
        settings = get_settings()
        if not settings.CMEK_ENABLED:
            raise CmekUnavailableError(
                "CMEK is disabled globally. Set CMEK_ENABLED=true and configure a key provider."
            )
        requested_provider = (provider_name or settings.CMEK_PROVIDER or "").strip()
        if (
            requested_provider not in SUPPORTED_PROVIDERS
            and requested_provider not in self._provider_overrides
        ):
            raise CmekValidationError(
                f"Unsupported CMEK key provider '{requested_provider}'. "
                f"Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
            )
        provider = self.get_provider(requested_provider)
        resolved_key_id = self._resolve_key_id(requested_provider, key_id, settings)

        config = await session.get(WorkspaceCmekConfig, workspace_id)
        if config is not None and config.enabled:
            if config.provider == requested_provider and config.key_id == resolved_key_id:
                return config
            action = "cmek.rotated"
        else:
            action = "cmek.enabled"

        existing_keys = await self.get_keys(session, workspace_id)
        if (
            config is not None
            and not config.enabled
            and config.provider == requested_provider
            and config.key_id == resolved_key_id
        ):
            active = next(
                (
                    key
                    for key in existing_keys
                    if key.key_version == config.current_key_version and key.status == "active"
                ),
                None,
            )
            if active is not None:
                now = _utc_now()
                config.enabled = True
                config.updated_at = now
                await session.flush()
                await AuditService.append_workspace_event(
                    session,
                    workspace_id,
                    "cmek.enabled",
                    actor_id=actor_id,
                    target_type="workspace",
                    target_id=workspace_id,
                    summary="Enabled workspace customer-managed encryption",
                    metadata={
                        "provider": config.provider,
                        "key_id": config.key_id,
                        "key_version": config.current_key_version,
                    },
                )
                return config

        key_row = await self._create_key_version(
            session,
            workspace_id,
            requested_provider,
            resolved_key_id,
            existing_keys,
            provider,
        )
        now = _utc_now()
        if config is None:
            config = WorkspaceCmekConfig(
                workspace_id=workspace_id,
                provider=requested_provider,
                key_id=resolved_key_id,
                current_key_version=key_row.key_version,
                enabled=True,
                created_at=now,
                updated_at=now,
            )
            session.add(config)
        else:
            config.provider = requested_provider
            config.key_id = resolved_key_id
            config.current_key_version = key_row.key_version
            config.enabled = True
            config.updated_at = now
        await session.flush()
        await AuditService.append_workspace_event(
            session,
            workspace_id,
            action,
            actor_id=actor_id,
            target_type="workspace",
            target_id=workspace_id,
            summary=(
                "Rotated workspace customer-managed encryption key"
                if action == "cmek.rotated"
                else "Enabled workspace customer-managed encryption"
            ),
            metadata={
                "provider": requested_provider,
                "key_id": resolved_key_id,
                "key_version": key_row.key_version,
            },
        )
        return config

    async def disable_workspace(
        self,
        session: AsyncSession,
        workspace_id: str,
        *,
        actor_id: Optional[str],
    ) -> Optional[WorkspaceCmekConfig]:
        config = await session.get(WorkspaceCmekConfig, workspace_id)
        if config is None:
            return None
        if not config.enabled:
            return config
        config.enabled = False
        config.updated_at = _utc_now()
        await session.flush()
        await AuditService.append_workspace_event(
            session,
            workspace_id,
            "cmek.disabled",
            actor_id=actor_id,
            target_type="workspace",
            target_id=workspace_id,
            summary="Disabled workspace customer-managed encryption",
            metadata={
                "provider": config.provider,
                "key_id": config.key_id,
                "key_version": config.current_key_version,
            },
        )
        return config

    async def rotate_workspace(
        self,
        session: AsyncSession,
        workspace_id: str,
        *,
        actor_id: Optional[str],
        provider_name: Optional[str] = None,
        key_id: Optional[str] = None,
    ) -> WorkspaceCmekConfig:
        config = await session.get(WorkspaceCmekConfig, workspace_id)
        if config is None or not config.enabled:
            raise CmekUnavailableError("CMEK is not enabled for this workspace.")
        settings = get_settings()
        if not settings.CMEK_ENABLED:
            raise CmekUnavailableError(
                "CMEK is disabled globally. Set CMEK_ENABLED=true and configure a key provider."
            )
        target_provider_name = (provider_name or config.provider).strip()
        if (
            target_provider_name not in SUPPORTED_PROVIDERS
            and target_provider_name not in self._provider_overrides
        ):
            raise CmekValidationError(
                f"Unsupported CMEK key provider '{target_provider_name}'."
            )
        provider = self.get_provider(target_provider_name)
        requested_key_id = key_id
        if (
            (requested_key_id is None or not requested_key_id.strip())
            and target_provider_name == config.provider
        ):
            requested_key_id = config.key_id
        resolved_key_id = self._resolve_key_id(target_provider_name, requested_key_id, settings)

        existing_keys = await self.get_keys(session, workspace_id)
        key_row = await self._create_key_version(
            session,
            workspace_id,
            target_provider_name,
            resolved_key_id,
            existing_keys,
            provider,
        )
        config.provider = target_provider_name
        config.key_id = resolved_key_id
        config.current_key_version = key_row.key_version
        config.updated_at = _utc_now()
        await session.flush()
        await AuditService.append_workspace_event(
            session,
            workspace_id,
            "cmek.rotated",
            actor_id=actor_id,
            target_type="workspace",
            target_id=workspace_id,
            summary="Rotated workspace customer-managed encryption key",
            metadata={
                "provider": target_provider_name,
                "key_id": resolved_key_id,
                "key_version": key_row.key_version,
            },
        )
        return config

    async def encrypt_field(
        self,
        session: AsyncSession,
        workspace_id: str,
        field_name: str,
        value: Optional[str],
        *,
        config: Optional[WorkspaceCmekConfig] = None,
    ) -> Optional[str]:
        if value is None:
            return None
        settings = get_settings()
        if not settings.CMEK_ENABLED:
            return value
        if config is None:
            config = await session.get(WorkspaceCmekConfig, workspace_id)
        if config is None or not config.enabled:
            return value
        key_row = await self._get_key_row(session, workspace_id, config.current_key_version)
        if key_row is None or key_row.status != "active":
            raise CmekError("Active encryption key version is missing for this workspace.")
        try:
            provider = self.get_provider(key_row.provider)
            dek = provider.unwrap_dek(key_row.wrapped_dek, key_row.key_id)
        except KeyProviderError as exc:
            raise CmekError(f"Unable to unwrap active data encryption key: {exc}") from exc
        except CmekError as exc:
            raise CmekError(f"Unable to unwrap active data encryption key: {exc}") from exc
        try:
            nonce = os.urandom(12)
            ciphertext = AESGCM(dek).encrypt(
                nonce,
                value.encode("utf-8"),
                field_aad(workspace_id, field_name),
            )
        finally:
            del dek
        return encode_envelope(
            provider=key_row.provider,
            key_id=key_row.key_id,
            key_version=key_row.key_version,
            nonce=nonce,
            ciphertext=ciphertext,
        )

    async def decrypt_field(
        self,
        session: AsyncSession,
        workspace_id: str,
        field_name: str,
        value: Optional[str],
    ) -> Optional[str]:
        if value is None:
            return None
        if not is_encrypted_value(value):
            return value
        payload = parse_envelope(value)
        key_version = payload["keyVersion"]
        key_row = await self._get_key_row(session, workspace_id, key_version)
        if key_row is None:
            raise CmekDecryptionError(
                "Encryption key version not found for this workspace."
            )
        if key_row.provider != payload["provider"] or key_row.key_id != payload["keyId"]:
            raise CmekDecryptionError("Encryption key metadata does not match the envelope.")
        try:
            provider = self.get_provider(key_row.provider)
            dek = provider.unwrap_dek(key_row.wrapped_dek, key_row.key_id)
        except CmekError as exc:
            raise CmekDecryptionError(
                "Unable to unwrap the encryption key for this workspace."
            ) from exc
        except KeyProviderError as exc:
            raise CmekDecryptionError(
                "Unable to unwrap the encryption key for this workspace."
            ) from exc
        try:
            nonce = base64.urlsafe_b64decode(payload["nonce"].encode("ascii"))
            ciphertext = base64.urlsafe_b64decode(payload["ciphertext"].encode("ascii"))
            if len(nonce) != 12 or len(ciphertext) < 16:
                raise ValueError("invalid encrypted payload length")
            plaintext = AESGCM(dek).decrypt(
                nonce,
                ciphertext,
                field_aad(workspace_id, field_name),
            )
            return plaintext.decode("utf-8")
        except InvalidTag as exc:
            raise CmekDecryptionError(
                "Encrypted field failed integrity verification."
            ) from exc
        except CmekDecryptionError:
            raise
        except Exception as exc:
            raise CmekDecryptionError("Encrypted field could not be decrypted.") from exc
        finally:
            del dek


cmek_service = CmeKService()
