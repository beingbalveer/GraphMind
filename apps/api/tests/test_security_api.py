"""Security API coverage: authorization, audit filters, and CMEK lifecycle (BD-127)."""

import base64
import io
import json
import os
import uuid
from typing import Any

import pytest
from config import get_settings
from database import get_engine, get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import WorkspaceMember
from models.workspace import WorkspaceFile
from services.security.cmek import ENVELOPE_PREFIX, parse_envelope
from sqlalchemy import select, text


async def _clear_security_tables() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM audit_log_entries;"))
        await conn.execute(text("DELETE FROM audit_chain_heads;"))
        await conn.execute(text("DELETE FROM workspace_cmek_configs;"))
        await conn.execute(text("DELETE FROM workspace_cmek_keys;"))


@pytest.fixture(autouse=True)
async def clean_security_tables() -> Any:
    await _clear_security_tables()
    yield
    await _clear_security_tables()


def _unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _unique_email(prefix),
            "password": "PasswordStrong123!",
            "fullName": f"{prefix} user",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return str(resp.json()["user"]["id"])


async def _create_workspace(client: AsyncClient, name: str) -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201, resp.text
    return str(resp.json()["id"])


def _configure_cmek(monkeypatch: pytest.MonkeyPatch) -> str:
    settings = get_settings()
    master_key = base64.b64encode(os.urandom(32)).decode("ascii")
    monkeypatch.setattr(settings, "CMEK_ENABLED", True)
    monkeypatch.setattr(settings, "CMEK_PROVIDER", "local")
    monkeypatch.setattr(settings, "CMEK_LOCAL_MASTER_KEY", master_key)
    return master_key


async def _upload_text(client: AsyncClient, workspace_id: str, body: str) -> Any:
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/files/upload",
        files={"file": ("secret.txt", io.BytesIO(body.encode("utf-8")), "text/plain")},
    )


def _error_message(response: Any) -> str:
    body = response.json()
    error = body.get("error")
    if isinstance(error, dict) and "message" in error:
        return str(error["message"])
    return str(body.get("detail", ""))


async def _stored_extracted_text(file_id: str) -> str:
    async with get_session_factory()() as session:
        stored = await session.scalar(
            select(WorkspaceFile.extracted_text).where(WorkspaceFile.id == file_id)
        )
        assert stored is not None
        return str(stored)


@pytest.mark.asyncio
async def test_security_endpoints_are_owner_gated_and_status_is_read_gated() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        await _register(owner, "sec_owner")
        ws_id = await _create_workspace(owner, "Security Ownership")

        status_resp = await owner.get(f"/api/v1/workspaces/{ws_id}/security/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["canManage"] is True

        # Member (editor) can read status but cannot manage audit/CMEK.
        async with AsyncClient(transport=transport, base_url="http://test") as member:
            member_id = await _register(member, "sec_member")
            async with get_session_factory()() as db:
                db.add(WorkspaceMember(workspace_id=ws_id, user_id=member_id, role="editor"))
                await db.commit()
            member_status = await member.get(f"/api/v1/workspaces/{ws_id}/security/status")
            assert member_status.status_code == 200
            assert member_status.json()["canManage"] is False

            assert (await member.get(f"/api/v1/workspaces/{ws_id}/audit-log")).status_code == 403
            assert (
                await member.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
            ).status_code == 403
            assert (await member.get(f"/api/v1/workspaces/{ws_id}/security/cmek")).status_code == 403
            assert (
                await member.put(
                    f"/api/v1/workspaces/{ws_id}/security/cmek", json={"enabled": True}
                )
            ).status_code == 403
            assert (
                await member.post(f"/api/v1/workspaces/{ws_id}/security/cmek/rotate")
            ).status_code == 403

        # Non-member receives 404 rather than existence disclosure.
        async with AsyncClient(transport=transport, base_url="http://test") as outsider:
            await _register(outsider, "sec_outsider")
            assert (await outsider.get(f"/api/v1/workspaces/{ws_id}/security/status")).status_code == 404
            assert (await outsider.get(f"/api/v1/workspaces/{ws_id}/audit-log")).status_code == 404
            assert (
                await outsider.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
            ).status_code == 404
            assert (await outsider.get(f"/api/v1/workspaces/{ws_id}/security/cmek")).status_code == 404
            assert (
                await outsider.put(
                    f"/api/v1/workspaces/{ws_id}/security/cmek", json={"enabled": True}
                )
            ).status_code == 404


@pytest.mark.asyncio
async def test_audit_log_api_pagination_filters_and_tamper_detection() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as owner:
        owner_id = await _register(owner, "audit_api")
        ws_id = await _create_workspace(owner, "Audit API Lab")

        node_resp = await owner.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={"role": "user", "content": "AUDIT_API_SECRET_BODY"},
        )
        assert node_resp.status_code == 201
        node_id = node_resp.json()["id"]
        assert (
            await owner.patch(
                f"/api/v1/workspaces/{ws_id}/nodes/{node_id}",
                json={"content": "AUDIT_API_SECRET_BODY_UPDATED"},
            )
        ).status_code == 200
        assert (
            await owner.get(f"/api/v1/workspaces/{ws_id}/export")
        ).status_code == 200

        listing = await owner.get(
            f"/api/v1/workspaces/{ws_id}/audit-log",
            params={"limit": 2, "offset": 1, "action": "node.created"},
        )
        assert listing.status_code == 200
        payload = listing.json()
        assert payload["total"] == 1
        assert payload["limit"] == 2
        assert payload["offset"] == 1
        # limit=2 offset=1 skips the single matching entry.
        assert payload["entries"] == []

        all_entries = await owner.get(
            f"/api/v1/workspaces/{ws_id}/audit-log",
            params={"limit": 100, "actor_id": owner_id, "target_type": "node"},
        )
        assert all_entries.status_code == 200
        entries = all_entries.json()["entries"]
        assert {entry["action"] for entry in entries} == {"node.created", "node.updated"}
        serialized = json.dumps(all_entries.json())
        assert "AUDIT_API_SECRET_BODY" not in serialized
        assert "AUDIT_API_SECRET_BODY_UPDATED" not in serialized

        verify_ok = await owner.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
        assert verify_ok.status_code == 200
        assert verify_ok.json()["valid"] is True
        assert verify_ok.json()["entriesChecked"] >= 5

        # Tamper the newest entry directly in storage.
        engine = get_engine()
        async with engine.begin() as conn:
            target_seq = (
                await conn.execute(
                    text("SELECT max(sequence) FROM audit_log_entries")
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "UPDATE audit_log_entries SET summary = 'tampered' WHERE sequence = :seq"
                ),
                {"seq": target_seq},
            )
        verify_bad = await owner.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
        assert verify_bad.status_code == 200
        result = verify_bad.json()
        assert result["valid"] is False
        assert result["firstInvalidSequence"] == target_seq


@pytest.mark.asyncio
async def test_cmek_api_disabled_default_rejects_enable(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "CMEK_ENABLED", False)
    monkeypatch.setattr(settings, "CMEK_PROVIDER", "local")
    monkeypatch.setattr(settings, "CMEK_LOCAL_MASTER_KEY", None)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "cmek_disabled")
        ws_id = await _create_workspace(client, "CMEK Disabled Workspace")

        status_resp = await client.get(f"/api/v1/workspaces/{ws_id}/security/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["cmekAvailable"] is False
        assert status_resp.json()["cmekEnabled"] is False

        config_resp = await client.get(f"/api/v1/workspaces/{ws_id}/security/cmek")
        assert config_resp.status_code == 200
        config = config_resp.json()
        assert config["enabled"] is False
        assert config["available"] is False
        assert config["keys"] == []

        enable_resp = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": True, "provider": "local"},
        )
        assert enable_resp.status_code == 409

        rotate_resp = await client.post(f"/api/v1/workspaces/{ws_id}/security/cmek/rotate")
        assert rotate_resp.status_code == 409

        # Plaintext file behavior is unchanged when CMEK is disabled.
        body = "PLAINTEXT_FILE_BODY_DISABLED_CMEK"
        upload = await _upload_text(client, ws_id, body)
        assert upload.status_code == 201, upload.text
        assert upload.json()["extractedText"] == body
        file_id = upload.json()["id"]
        assert await _stored_extracted_text(file_id) == body


@pytest.mark.asyncio
async def test_cmek_enable_fails_closed_for_unconfigured_or_unsupported_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "CMEK_ENABLED", True)
    monkeypatch.setattr(settings, "CMEK_PROVIDER", "local")
    monkeypatch.setattr(settings, "CMEK_LOCAL_MASTER_KEY", None)
    monkeypatch.setattr(settings, "CMEK_AWS_KMS_KEY_ID", None)
    monkeypatch.setattr(settings, "CMEK_AWS_REGION", None)
    monkeypatch.setattr(settings, "CMEK_GCP_KMS_KEY_NAME", None)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "cmek_bad_config")
        ws_id = await _create_workspace(client, "CMEK Bad Config Workspace")

        status_resp = await client.get(f"/api/v1/workspaces/{ws_id}/security/status")
        assert status_resp.json()["cmekAvailable"] is False

        missing_key = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": True, "provider": "local"},
        )
        assert missing_key.status_code == 409
        assert "CMEK_LOCAL_MASTER_KEY" in _error_message(missing_key)

        unsupported = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": True, "provider": "bogus"},
        )
        assert unsupported.status_code == 400

        cloud_unavailable = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": True, "provider": "aws_kms", "keyId": "arn:aws:kms:test"},
        )
        assert cloud_unavailable.status_code == 409


@pytest.mark.asyncio
async def test_cmek_lifecycle_file_encryption_rotation_and_disable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    master_key = _configure_cmek(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "cmek_lifecycle")
        ws_id = await _create_workspace(client, "CMEK Lifecycle Workspace")

        # Before enabling: stored text remains plaintext.
        before_body = "BEFORE_CMEK_PLAINTEXT_BODY"
        before_upload = await _upload_text(client, ws_id, before_body)
        assert before_upload.status_code == 201, before_upload.text
        before_file_id = before_upload.json()["id"]
        assert await _stored_extracted_text(before_file_id) == before_body

        enable_resp = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": True},
        )
        assert enable_resp.status_code == 200, enable_resp.text
        enabled = enable_resp.json()
        assert enabled["enabled"] is True
        assert enabled["provider"] == "local"
        assert enabled["keyId"] == "local-master"
        assert enabled["currentKeyVersion"] == 1
        assert len(enabled["keys"]) == 1
        assert enabled["keys"][0]["status"] == "active"
        assert "wrapped" not in enable_resp.text.lower()
        assert master_key not in enable_resp.text

        status_after_enable = await client.get(f"/api/v1/workspaces/{ws_id}/security/status")
        assert status_after_enable.json()["cmekEnabled"] is True

        secret_body = "CMEK_ENCRYPTED_SECRET_FILE_BODY_V1"
        upload_v1 = await _upload_text(client, ws_id, secret_body)
        assert upload_v1.status_code == 201, upload_v1.text
        file_v1_id = upload_v1.json()["id"]
        assert upload_v1.json()["extractedText"] == secret_body
        stored_v1 = await _stored_extracted_text(file_v1_id)
        assert stored_v1.startswith(ENVELOPE_PREFIX)
        assert secret_body not in stored_v1
        assert parse_envelope(stored_v1)["keyVersion"] == 1
        assert master_key not in stored_v1

        # Authorized reads decrypt back to plaintext; stored ciphertext never leaks.
        meta_v1 = await client.get(f"/api/v1/workspaces/{ws_id}/files/{file_v1_id}")
        assert meta_v1.status_code == 200
        assert meta_v1.json()["extractedText"] == secret_body
        listing = await client.get(f"/api/v1/workspaces/{ws_id}/files")
        listed_v1 = next(item for item in listing.json() if item["id"] == file_v1_id)
        assert listed_v1["extractedText"] == secret_body

        # Rotation creates version 2 and keeps version 1 decryptable.
        rotate_resp = await client.post(f"/api/v1/workspaces/{ws_id}/security/cmek/rotate")
        assert rotate_resp.status_code == 200, rotate_resp.text
        rotated = rotate_resp.json()
        assert rotated["currentKeyVersion"] == 2
        assert [(key["keyVersion"], key["status"]) for key in rotated["keys"]] == [
            (1, "retired"),
            (2, "active"),
        ]
        assert rotated["keys"][0]["retiredAt"] is not None
        assert "wrapped" not in rotate_resp.text.lower()

        meta_v1_after_rotate = await client.get(
            f"/api/v1/workspaces/{ws_id}/files/{file_v1_id}"
        )
        assert meta_v1_after_rotate.status_code == 200
        assert meta_v1_after_rotate.json()["extractedText"] == secret_body

        secret_body_v2 = "CMEK_ENCRYPTED_SECRET_FILE_BODY_V2"
        upload_v2 = await _upload_text(client, ws_id, secret_body_v2)
        assert upload_v2.status_code == 201, upload_v2.text
        file_v2_id = upload_v2.json()["id"]
        stored_v2 = await _stored_extracted_text(file_v2_id)
        assert stored_v2.startswith(ENVELOPE_PREFIX)
        assert parse_envelope(stored_v2)["keyVersion"] == 2
        assert secret_body_v2 not in stored_v2

        # Disabling keeps old ciphertext decryptable while new writes become plaintext.
        disable_resp = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek",
            json={"enabled": False},
        )
        assert disable_resp.status_code == 200, disable_resp.text
        disabled = disable_resp.json()
        assert disabled["enabled"] is False
        assert len(disabled["keys"]) == 2

        meta_v2_after_disable = await client.get(
            f"/api/v1/workspaces/{ws_id}/files/{file_v2_id}"
        )
        assert meta_v2_after_disable.status_code == 200
        assert meta_v2_after_disable.json()["extractedText"] == secret_body_v2

        after_body = "AFTER_DISABLE_PLAINTEXT_BODY"
        upload_after = await _upload_text(client, ws_id, after_body)
        assert upload_after.status_code == 201, upload_after.text
        after_id = upload_after.json()["id"]
        assert await _stored_extracted_text(after_id) == after_body

        rotate_disabled = await client.post(f"/api/v1/workspaces/{ws_id}/security/cmek/rotate")
        assert rotate_disabled.status_code == 409

        audit_resp = await client.get(
            f"/api/v1/workspaces/{ws_id}/audit-log", params={"limit": 100}
        )
        assert audit_resp.status_code == 200
        actions = {entry["action"] for entry in audit_resp.json()["entries"]}
        assert {"cmek.enabled", "cmek.rotated", "cmek.disabled"} <= actions
        audit_text = json.dumps(audit_resp.json())
        assert master_key not in audit_text
        assert "wrapped" not in audit_text.lower()
        assert "CMEK_ENCRYPTED_SECRET_FILE_BODY" not in audit_text
        assert stored_v1 not in audit_text


@pytest.mark.asyncio
async def test_security_api_never_discloses_keys_or_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    master_key = _configure_cmek(monkeypatch)
    secret_content = "TOP_SECRET_SECURITY_API_CONTENT_BD127"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "sec_disclosure")
        ws_id = await _create_workspace(client, "Disclosure Workspace")

        node_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "user",
                "content": secret_content,
                "highlightedContext": secret_content + "_highlight",
            },
        )
        assert node_resp.status_code == 201
        assert (await client.get(f"/api/v1/workspaces/{ws_id}/export")).status_code == 200
        assert (
            await client.put(
                f"/api/v1/workspaces/{ws_id}/security/cmek", json={"enabled": True}
            )
        ).status_code == 200
        file_upload = await _upload_text(client, ws_id, secret_content + "_file")
        assert file_upload.status_code == 201
        stored_file_text = await _stored_extracted_text(file_upload.json()["id"])
        assert stored_file_text.startswith(ENVELOPE_PREFIX)

        audit_resp = await client.get(
            f"/api/v1/workspaces/{ws_id}/audit-log", params={"limit": 100}
        )
        assert audit_resp.status_code == 200
        cmek_resp = await client.get(f"/api/v1/workspaces/{ws_id}/security/cmek")
        assert cmek_resp.status_code == 200
        combined = json.dumps(audit_resp.json()) + cmek_resp.text
        assert secret_content not in combined
        assert master_key not in combined
        assert stored_file_text not in combined
        assert "wrapped_dek" not in combined
        assert "wrappedDek" not in combined
        assert "password" not in combined.lower()


@pytest.mark.asyncio
async def test_format_export_emits_workspace_exported_audit_event() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner_id = await _register(client, "fmt_export_audit")
        ws_id = await _create_workspace(client, "Format Export Audit Workspace")

        resp = await client.get(f"/api/v1/workspaces/{ws_id}/export/markdown")
        assert resp.status_code == 200, resp.text

        audit_resp = await client.get(
            f"/api/v1/workspaces/{ws_id}/audit-log",
            params={"action": "workspace.exported", "limit": 100},
        )
        assert audit_resp.status_code == 200, audit_resp.text
        entries = audit_resp.json()["entries"]
        assert len(entries) == 1
        entry = entries[0]
        assert entry["actorId"] == owner_id
        assert entry["targetType"] == "workspace"
        assert entry["targetId"] == ws_id
        assert entry["metadata"]["format"] == "markdown"


@pytest.mark.asyncio
async def test_roadmap_reference_file_extracted_text_is_cmek_encrypted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from models.roadmap_job import RoadmapJob, RoadmapJobReference
    from services.roadmap.publication import PublicationService

    master_key = _configure_cmek(monkeypatch)
    secret_body = "ROADMAP_REFERENCE_SECRET_BODY_BD127"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner_id = await _register(client, "roadmap_cmek_ref")
        ws_id = await _create_workspace(client, "Roadmap CMEK Reference Workspace")
        enable_resp = await client.put(
            f"/api/v1/workspaces/{ws_id}/security/cmek", json={"enabled": True}
        )
        assert enable_resp.status_code == 200, enable_resp.text

        job_id = f"job_{uuid.uuid4().hex[:12]}"
        async with get_session_factory()() as db:
            db.add(
                RoadmapJob(
                    id=job_id,
                    owner_id=owner_id,
                    operation="generate",
                    idempotency_key=f"cmek-ref-{uuid.uuid4().hex[:12]}",
                    request_hash="hash",
                    request={},
                    checkpoint={},
                    usage={},
                )
            )
            await db.flush()
            db.add(
                RoadmapJobReference(
                    id=f"ref_{uuid.uuid4().hex[:12]}",
                    job_id=job_id,
                    kind="file",
                    name="reference.txt",
                    dedup_key=f"dedup-{uuid.uuid4().hex[:12]}",
                    status="ready",
                    size_bytes=len(secret_body),
                    content_type="text/plain",
                    storage_path=f"/tmp/{uuid.uuid4().hex}/reference.txt",
                    sections=[
                        {
                            "referenceId": f"ref-{uuid.uuid4().hex[:8]}",
                            "locator": "Page 1",
                            "text": secret_body,
                        }
                    ],
                )
            )
            await db.commit()

        async with get_session_factory()() as db:
            await PublicationService(db)._associate_references(job_id, ws_id)
            await db.commit()

        async with get_session_factory()() as db:
            stored_file = await db.scalar(
                select(WorkspaceFile).where(WorkspaceFile.workspace_id == ws_id)
            )
            assert stored_file is not None
            stored_text = stored_file.extracted_text or ""
            file_id = stored_file.id
        assert stored_text.startswith(ENVELOPE_PREFIX)
        assert secret_body not in stored_text
        assert master_key not in stored_text

        meta_resp = await client.get(f"/api/v1/workspaces/{ws_id}/files/{file_id}")
        assert meta_resp.status_code == 200, meta_resp.text
        assert secret_body in (meta_resp.json()["extractedText"] or "")
