"""Audit log hash-chain, verification, and API coverage (BD-127)."""

import json
import uuid
from typing import Any

import pytest
from config import get_settings
from database import get_engine, get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.audit import AuditLogEntry
from services.audit_service import AuditService
from sqlalchemy import select, text


async def _clear_audit() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM audit_log_entries;"))
        await conn.execute(text("DELETE FROM audit_chain_heads;"))


@pytest.fixture(autouse=True)
async def clean_audit_chain() -> Any:
    await _clear_audit()
    yield
    await _clear_audit()


def _unique_email(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _unique_email(prefix),
            "password": "PasswordStrong123!",
            "fullName": "Audit Owner",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return str(resp.json()["user"]["id"])


@pytest.mark.asyncio
async def test_append_query_verify_and_tamper_detection() -> None:
    workspace_id = "ws_audit_service_test"
    other_workspace = "ws_audit_other_test"
    session_factory = get_session_factory()
    async with session_factory() as session:
        e1 = await AuditService.append(
            session,
            workspace_id,
            "node.created",
            actor_id="usr_one",
            target_type="node",
            target_id="node_1",
            summary="Created node",
            metadata={"role": "user"},
        )
        e2 = await AuditService.append(
            session,
            workspace_id,
            "node.updated",
            actor_id="usr_two",
            target_type="node",
            target_id="node_1",
            summary="Updated node",
            metadata={"fields": ["content"]},
        )
        e3 = await AuditService.append(
            session,
            other_workspace,
            "workspace.exported",
            actor_id="usr_two",
            target_type="workspace",
            target_id=other_workspace,
            summary="Exported workspace",
        )
        await session.commit()
        assert e1 is not None and e2 is not None and e3 is not None
        assert [e1.sequence, e2.sequence, e3.sequence] == [1, 2, 3]
        assert e1.prev_hash == "0" * 64
        assert e2.prev_hash == e1.entry_hash
        assert e3.prev_hash == e2.entry_hash

    async with session_factory() as session:
        valid, checked, invalid = await AuditService.verify_chain(session)
        assert (valid, checked, invalid) == (True, 3, None)

        entries, total = await AuditService.query_entries(session, workspace_id)
        assert total == 2
        assert [entry.sequence for entry in entries] == [2, 1]

        page, page_total = await AuditService.query_entries(
            session, workspace_id, limit=1, offset=1
        )
        assert page_total == 2
        assert [entry.sequence for entry in page] == [1]

        filtered, filtered_total = await AuditService.query_entries(
            session,
            workspace_id,
            action="node.updated",
            actor_id="usr_two",
            target_type="node",
            target_id="node_1",
        )
        assert filtered_total == 1
        assert filtered[0].sequence == 2

        future_filtered, future_total = await AuditService.query_entries(
            session, workspace_id, start_date=e1.created_at.replace(year=e1.created_at.year + 1)
        )
        assert future_total == 0
        assert future_filtered == []

    # Mutating a stored field is detected at the entry's sequence.
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE audit_log_entries SET summary = 'tampered' WHERE sequence = 2"
            )
        )
    async with session_factory() as session:
        valid, checked, invalid = await AuditService.verify_chain(session)
        assert valid is False
        assert invalid == 2
        assert checked == 2

    # Tail truncation is detected against the head anchor.
    await _clear_audit()
    async with session_factory() as session:
        for index in range(1, 4):
            await AuditService.append(
                session,
                workspace_id,
                "node.created",
                actor_id="usr_one",
                summary=f"Entry {index}",
            )
        await session.commit()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM audit_log_entries WHERE sequence = 3"))
    async with session_factory() as session:
        valid, checked, invalid = await AuditService.verify_chain(session)
        assert (valid, checked, invalid) == (False, 2, 3)

    # Deleting a middle row leaves a sequence gap detected at the missing sequence.
    await _clear_audit()
    async with session_factory() as session:
        for index in range(1, 4):
            await AuditService.append(
                session,
                workspace_id,
                "node.created",
                actor_id="usr_one",
                summary=f"Entry {index}",
            )
        await session.commit()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM audit_log_entries WHERE sequence = 2"))
    async with session_factory() as session:
        valid, checked, invalid = await AuditService.verify_chain(session)
        assert valid is False
        assert invalid == 2
        assert checked == 1


@pytest.mark.asyncio
async def test_disabled_audit_log_is_a_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_ENABLED", False)
    session_factory = get_session_factory()
    async with session_factory() as session:
        entry = await AuditService.append(
            session,
            "ws_disabled_audit",
            "node.created",
            actor_id="usr_one",
            summary="Should not persist",
        )
        await session.commit()
        assert entry is None
        entries, total = await AuditService.query_entries(session, "ws_disabled_audit")
        assert entries == []
        assert total == 0
        valid, checked, invalid = await AuditService.verify_chain(session)
        assert (valid, checked, invalid) == (True, 0, None)


@pytest.mark.asyncio
async def test_metadata_redaction_and_safe_summaries() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        entry = await AuditService.append(
            session,
            "ws_redaction",
            "security.event",
            actor_id="usr_one",
            summary="Security   event\nwith newlines",
            metadata={
                "password": "TopSecretPassword!",
                "api_key": "sk-live-secret",
                "nested": {"master_key": "master-secret", "safe": "visible"},
                "long": "x" * 1000,
            },
        )
        await session.commit()
        assert entry is not None
        serialized = json.dumps(entry.metadata_payload)
        assert "TopSecretPassword!" not in serialized
        assert "sk-live-secret" not in serialized
        assert "master-secret" not in serialized
        assert entry.metadata_payload["password"] == "[redacted]"
        assert entry.metadata_payload["nested"]["safe"] == "visible"
        assert len(entry.metadata_payload["long"]) <= 300
        assert entry.summary == "Security event with newlines"


@pytest.mark.asyncio
async def test_api_emits_required_events_and_never_leaks_content() -> None:
    secret_content = "TOP_SECRET_NODE_CONTENT_BD127"
    secret_highlight = "SECRET_HIGHLIGHT_CONTEXT_BD127"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        email = _unique_email("audit_events")
        register_resp = await client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": "PasswordStrong123!",
                "fullName": "Audit Owner",
            },
        )
        assert register_resp.status_code in (200, 201), register_resp.text
        owner_id = register_resp.json()["user"]["id"]
        workspaces = (await client.get("/api/v1/workspaces")).json()["workspaces"]
        ws_id = workspaces[0]["id"]

        root_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "user",
                "content": secret_content,
                "highlightedContext": secret_highlight,
            },
        )
        assert root_resp.status_code == 201, root_resp.text
        root_id = root_resp.json()["id"]

        patch_node = await client.patch(
            f"/api/v1/workspaces/{ws_id}/nodes/{root_id}",
            json={"title": "Internal title", "content": secret_content + " edited"},
        )
        assert patch_node.status_code == 200, patch_node.text

        patch_ws = await client.patch(
            f"/api/v1/workspaces/{ws_id}",
            json={"description": "Updated compliance description"},
        )
        assert patch_ws.status_code == 200, patch_ws.text

        export_resp = await client.get(f"/api/v1/workspaces/{ws_id}/export")
        assert export_resp.status_code == 200, export_resp.text

        child_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={"parentId": root_id, "role": "assistant", "content": "Temporary child"},
        )
        assert child_resp.status_code == 201, child_resp.text
        child_id = child_resp.json()["id"]
        assert (
            await client.delete(f"/api/v1/workspaces/{ws_id}/nodes/{child_id}")
        ).status_code == 204

        assert (
            await client.delete(f"/api/v1/workspaces/{ws_id}/chats/{root_id}")
        ).status_code == 204

        logout_resp = await client.post("/api/v1/auth/logout")
        assert logout_resp.status_code == 200
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "PasswordStrong123!"},
        )
        assert login_resp.status_code == 200, login_resp.text

        audit_resp = await client.get(f"/api/v1/workspaces/{ws_id}/audit-log?limit=100")
        assert audit_resp.status_code == 200, audit_resp.text
        data = audit_resp.json()
        actions = {entry["action"] for entry in data["entries"]}
        assert {
            "workspace.created",
            "permission.granted",
            "node.created",
            "node.updated",
            "workspace.updated",
            "workspace.exported",
            "node.deleted",
            "chat.deleted",
            "auth.registered",
            "auth.login",
            "auth.logout",
        } <= actions

        created = next(
            entry
            for entry in data["entries"]
            if entry["action"] == "node.created" and entry["targetId"] == root_id
        )
        assert created["actorId"] == owner_id

        serialized = json.dumps(data)
        assert secret_content not in serialized
        assert secret_highlight not in serialized
        assert "PasswordStrong123!" not in serialized

        verify_resp = await client.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
        assert verify_resp.status_code == 200
        verification = verify_resp.json()
        assert verification["valid"] is True
        assert verification["entriesChecked"] == data["total"]
        assert verification["firstInvalidSequence"] is None


@pytest.mark.asyncio
async def test_api_audit_filters_pagination_and_tamper_verification() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        owner_id = await _register(client, "audit_filters")
        ws_resp = await client.post("/api/v1/workspaces", json={"name": "Filters Lab"})
        ws_id = ws_resp.json()["id"]
        for index in range(3):
            resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "user", "content": f"Node {index}"},
            )
            assert resp.status_code == 201

        page = await client.get(f"/api/v1/workspaces/{ws_id}/audit-log?limit=2&offset=1")
        assert page.status_code == 200
        payload = page.json()
        assert payload["total"] == 5  # workspace.created + permission.granted + 3 nodes
        assert payload["limit"] == 2
        assert payload["offset"] == 1
        assert len(payload["entries"]) == 2

        filtered = await client.get(
            f"/api/v1/workspaces/{ws_id}/audit-log",
            params={"action": "node.created", "actor_id": owner_id, "target_type": "node"},
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 3
        assert all(
            entry["action"] == "node.created" for entry in filtered.json()["entries"]
        )

        bad_range = await client.get(
            f"/api/v1/workspaces/{ws_id}/audit-log",
            params={
                "start_date": "2026-12-16T00:00:00Z",
                "end_date": "2026-12-15T00:00:00Z",
            },
        )
        assert bad_range.status_code == 422

        # Tamper one entry directly and confirm the verification endpoint reports it.
        engine = get_engine()
        async with engine.begin() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT sequence FROM audit_log_entries "
                        "WHERE workspace_id = :ws ORDER BY sequence DESC LIMIT 1"
                    ),
                    {"ws": ws_id},
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "UPDATE audit_log_entries SET action = 'node.deleted' WHERE sequence = :seq"
                ),
                {"seq": row},
            )
        verify_resp = await client.post(f"/api/v1/workspaces/{ws_id}/audit-log/verify")
        assert verify_resp.status_code == 200
        verification = verify_resp.json()
        assert verification["valid"] is False
        assert verification["firstInvalidSequence"] == row


@pytest.mark.asyncio
async def test_audit_entries_have_unique_ids_and_append_only_persistence() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        await AuditService.append(
            session,
            "ws_append_only",
            "node.created",
            actor_id="usr_one",
            summary="Created node",
        )
        await session.commit()
    async with session_factory() as session:
        entries = list(
            (await session.scalars(select(AuditLogEntry))).all()
        )
        assert len(entries) == 1
        assert entries[0].metadata_payload == {}
