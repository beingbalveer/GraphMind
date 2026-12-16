"""CMEK envelope encryption, key rotation, and key-provider coverage (BD-127)."""

import base64
import os
import uuid
from typing import Any

import pytest
from config import get_settings
from database import get_session_factory
from models.security import WorkspaceCmekKey
from models.workspace import Workspace
from services.audit_service import AuditService
from services.security.cmek import (
    CmekDecryptionError,
    CmeKService,
    CmekUnavailableError,
    encode_envelope,
    parse_envelope,
)
from services.security.key_providers import (
    AwsKmsKeyProvider,
    GcpCloudKmsKeyProvider,
    InMemoryKeyProvider,
    KeyProviderError,
    LocalKeyProvider,
    build_key_provider,
)
from sqlalchemy import delete


def _master_key() -> str:
    return base64.b64encode(os.urandom(32)).decode("ascii")


async def _new_workspace(session: Any) -> str:
    workspace = Workspace(
        id=f"ws_cmek_{uuid.uuid4().hex[:8]}",
        name="CMEK Test Workspace",
        owner_id="usr_default_admin",
    )
    session.add(workspace)
    await session.flush()
    return str(workspace.id)


def _flip_ciphertext(envelope: str) -> str:
    payload = parse_envelope(envelope)
    raw = bytearray(
        base64.urlsafe_b64decode(str(payload["ciphertext"]).encode("ascii"))
    )
    raw[0] ^= 0xFF
    return str(
        encode_envelope(
            provider=str(payload["provider"]),
            key_id=str(payload["keyId"]),
            key_version=int(payload["keyVersion"]),
            nonce=bytes(base64.urlsafe_b64decode(str(payload["nonce"]).encode("ascii"))),
            ciphertext=bytes(raw),
        )
    )


def test_local_key_provider_roundtrip_and_failures() -> None:
    key = _master_key()
    provider = LocalKeyProvider(key)
    assert provider.is_available() is True
    dek = os.urandom(32)
    wrapped = provider.wrap_dek(dek, "local-master")
    assert wrapped.startswith("local:v1:")
    assert provider.unwrap_dek(wrapped, "local-master") == dek

    wrong_key = LocalKeyProvider(_master_key())
    assert wrong_key.is_available() is True
    with pytest.raises(KeyProviderError):
        wrong_key.unwrap_dek(wrapped, "local-master")
    with pytest.raises(KeyProviderError):
        provider.unwrap_dek(wrapped, "different-key-id")
    with pytest.raises(KeyProviderError):
        provider.unwrap_dek(wrapped[:-4] + "AAAA", "local-master")

    missing = LocalKeyProvider(None)
    assert missing.is_available() is False
    assert "CMEK_LOCAL_MASTER_KEY" in (missing.configuration_error() or "")
    with pytest.raises(KeyProviderError):
        missing.wrap_dek(dek, "local-master")
    assert LocalKeyProvider("too-short").is_available() is False


def test_in_memory_provider_roundtrip_and_wrong_seed() -> None:
    provider = InMemoryKeyProvider(seed="test-seed")
    dek = os.urandom(32)
    wrapped = provider.wrap_dek(dek, "local-master")
    assert wrapped.startswith("memory:v1:")
    assert provider.unwrap_dek(wrapped, "local-master") == dek
    wrong = InMemoryKeyProvider(seed="other-seed")
    with pytest.raises(KeyProviderError):
        wrong.unwrap_dek(wrapped, "local-master")


def test_cloud_providers_fail_closed_without_sdk_or_config() -> None:
    aws_no_config = AwsKmsKeyProvider(None, None)
    assert aws_no_config.is_available() is False
    with pytest.raises(KeyProviderError) as aws_exc:
        aws_no_config.wrap_dek(os.urandom(32), "")
    assert "CMEK_AWS_KMS_KEY_ID" in str(aws_exc.value) or "AWS KMS" in str(aws_exc.value)

    aws_configured = AwsKmsKeyProvider("key-id", "us-east-1")
    if not aws_configured.is_available():
        with pytest.raises(KeyProviderError) as sdk_exc:
            aws_configured.wrap_dek(os.urandom(32), "key-id")
        assert "boto3" in str(sdk_exc.value) or "AWS KMS" in str(sdk_exc.value)

    gcp_no_config = GcpCloudKmsKeyProvider(None)
    assert gcp_no_config.is_available() is False
    with pytest.raises(KeyProviderError) as gcp_exc:
        gcp_no_config.wrap_dek(os.urandom(32), "")
    assert "CMEK_GCP_KMS_KEY_NAME" in str(gcp_exc.value) or "GCP" in str(gcp_exc.value)

    with pytest.raises(KeyProviderError):
        build_key_provider("unknown", get_settings())


@pytest.mark.asyncio
async def test_field_encryption_roundtrip_tamper_wrong_key_and_disabled_pass_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "CMEK_ENABLED", False)
    service = CmeKService(providers={"local": InMemoryKeyProvider(seed="roundtrip")})
    session_factory = get_session_factory()

    async with session_factory() as session:
        ws_id = await _new_workspace(session)
        # Disabled by default: pass-through for plaintext values.
        assert (
            await service.encrypt_field(session, ws_id, "extracted_text", "plain text")
            == "plain text"
        )
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", "plain text")
            == "plain text"
        )
        assert service.cmek_available() is False

        monkeypatch.setattr(settings, "CMEK_ENABLED", True)
        monkeypatch.setattr(settings, "CMEK_PROVIDER", "local")
        assert service.cmek_available() is True
        config = await service.enable_workspace(
            session,
            ws_id,
            actor_id="usr_default_admin",
            provider_name="local",
        )
        assert config.enabled is True
        assert config.current_key_version == 1
        keys = await service.get_keys(session, ws_id)
        assert len(keys) == 1
        assert keys[0].provider == "local"
        assert keys[0].key_id == "local-master"
        assert keys[0].wrapped_dek.startswith("memory:v1:")
        assert keys[0].status == "active"

        plaintext = "Sensitive extracted text body"
        envelope = await service.encrypt_field(session, ws_id, "extracted_text", plaintext)
        assert envelope is not None
        assert envelope.startswith("gmcmek:v1:")
        assert plaintext not in envelope
        parsed = parse_envelope(envelope)
        assert parsed["provider"] == "local"
        assert parsed["keyId"] == "local-master"
        assert parsed["keyVersion"] == 1
        assert parsed["nonce"] and parsed["ciphertext"]
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", envelope)
            == plaintext
        )

        # Wrong field AAD, wrong workspace key lookup, tampered ciphertext, wrong KEK.
        with pytest.raises(CmekDecryptionError):
            await service.decrypt_field(session, ws_id, "other_field", envelope)
        with pytest.raises(CmekDecryptionError):
            await service.decrypt_field(session, "ws_missing_key", "extracted_text", envelope)
        with pytest.raises(CmekDecryptionError):
            await service.decrypt_field(
                session, ws_id, "extracted_text", _flip_ciphertext(envelope)
            )
        wrong_key_service = CmeKService(
            providers={"local": InMemoryKeyProvider(seed="another-seed")}
        )
        with pytest.raises(CmekDecryptionError):
            await wrong_key_service.decrypt_field(
                session, ws_id, "extracted_text", envelope
            )

        # Missing key version row also fails safely instead of returning ciphertext.
        await session.execute(
            delete(WorkspaceCmekKey).where(WorkspaceCmekKey.workspace_id == ws_id)
        )
        await session.flush()
        with pytest.raises(CmekDecryptionError):
            await service.decrypt_field(session, ws_id, "extracted_text", envelope)
        await session.rollback()


@pytest.mark.asyncio
async def test_rotation_retains_old_versions_and_disable_preserves_decryptability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "CMEK_ENABLED", True)
    monkeypatch.setattr(settings, "CMEK_PROVIDER", "local")
    service = CmeKService(providers={"local": InMemoryKeyProvider(seed="rotation")})
    session_factory = get_session_factory()

    async with session_factory() as session:
        ws_id = await _new_workspace(session)
        await service.enable_workspace(
            session, ws_id, actor_id="usr_default_admin", provider_name="local"
        )
        old_envelope = await service.encrypt_field(
            session, ws_id, "extracted_text", "old value"
        )
        assert old_envelope is not None
        assert parse_envelope(old_envelope)["keyVersion"] == 1

        rotated = await service.rotate_workspace(
            session, ws_id, actor_id="usr_default_admin"
        )
        assert rotated.current_key_version == 2
        keys = await service.get_keys(session, ws_id)
        assert [(key.key_version, key.status) for key in keys] == [
            (1, "retired"),
            (2, "active"),
        ]
        assert keys[0].retired_at is not None
        assert keys[0].wrapped_dek != keys[1].wrapped_dek

        new_envelope = await service.encrypt_field(
            session, ws_id, "extracted_text", "new value"
        )
        assert new_envelope is not None
        assert parse_envelope(new_envelope)["keyVersion"] == 2
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", old_envelope)
            == "old value"
        )
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", new_envelope)
            == "new value"
        )

        await service.disable_workspace(session, ws_id, actor_id="usr_default_admin")
        assert (
            await service.encrypt_field(session, ws_id, "extracted_text", "plain again")
            == "plain again"
        )
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", old_envelope)
            == "old value"
        )
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", new_envelope)
            == "new value"
        )

        # Re-enabling with the same key configuration preserves the existing active key.
        reenabled = await service.enable_workspace(
            session, ws_id, actor_id="usr_default_admin", provider_name="local"
        )
        assert reenabled.enabled is True
        assert reenabled.current_key_version == 2
        keys_after = await service.get_keys(session, ws_id)
        assert len(keys_after) == 2
        assert keys_after[1].status == "active"
        assert (
            await service.decrypt_field(session, ws_id, "extracted_text", old_envelope)
            == "old value"
        )

        entries, total = await AuditService.query_entries(session, ws_id)
        actions = [entry.action for entry in entries]
        assert "cmek.enabled" in actions
        assert "cmek.rotated" in actions
        assert "cmek.disabled" in actions
        assert total >= 4
        import json

        serialized = json.dumps(
            [{"summary": entry.summary, "metadata": entry.metadata_payload} for entry in entries]
        )
        for key in keys:
            assert key.wrapped_dek not in serialized
        assert "Sensitive" not in serialized
        assert "old value" not in serialized
        assert "new value" not in serialized


@pytest.mark.asyncio
async def test_enable_fails_closed_when_global_disabled_or_provider_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    session_factory = get_session_factory()
    async with session_factory() as session:
        ws_id = await _new_workspace(session)
        service = CmeKService(providers={"local": InMemoryKeyProvider(seed="unavailable")})
        monkeypatch.setattr(settings, "CMEK_ENABLED", False)
        with pytest.raises(CmekUnavailableError):
            await service.enable_workspace(
                session, ws_id, actor_id="usr_default_admin", provider_name="local"
            )
        monkeypatch.setattr(settings, "CMEK_ENABLED", True)
        with pytest.raises(CmekUnavailableError):
            await service.enable_workspace(
                session, ws_id, actor_id="usr_default_admin", provider_name="aws_kms"
            )
        with pytest.raises(CmekUnavailableError):
            await service.rotate_workspace(session, ws_id, actor_id="usr_default_admin")
        await session.rollback()
