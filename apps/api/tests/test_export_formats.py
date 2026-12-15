"""BD-120 — Export formats backend coverage.

Verifies Markdown/Obsidian, PDF study guide, Anki .apkg and Mermaid downloads
built from the allowlisted workspace export: valid file contents, ownership
checks and no leakage of credentials or internal storage paths.
"""

import io
import json
import sqlite3
import uuid
import zipfile

import pytest
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.flashcard import FlashcardModel
from pypdf import PdfReader


async def _register(client: AsyncClient, prefix: str) -> str:
    email = f"exportfmt_{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "PasswordStrong123!"},
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["user"]["id"]


async def _create_workspace(client: AsyncClient, name: str = "Export Formats Lab") -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _seed_workspace(client: AsyncClient, name: str = "Export Formats Lab") -> dict:
    ws_id = await _create_workspace(client, name)
    root = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "user",
                "content": 'Explain "event loops" [brackets] & <tags> — café',
                "metadata": {"api_key": "sk-super-secret", "storage_path": "/internal/secret/path"},
            },
        )
    ).json()["id"]
    child = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "parentId": root,
                "role": "assistant",
                "content": "An event loop schedules callbacks and timers.",
                "provider": "openai",
                "model": "gpt-4o-mini",
            },
        )
    ).json()["id"]
    await client.post(
        f"/api/v1/workspaces/{ws_id}/concepts",
        json={
            "name": "Event Loops",
            "description": "Scheduling mechanism for async work.",
            "masteryLevel": "mastered",
            "confidenceScore": 0.9,
        },
    )
    async with get_session_factory()() as db:
        db.add(
            FlashcardModel(
                id=f"card_{uuid.uuid4().hex[:12]}",
                workspace_id=ws_id,
                source_node_id=child,
                question="What is an event loop?",
                answer="A scheduler that runs callbacks and timers.",
                position=0,
            )
        )
        await db.commit()
    return {"workspace_id": ws_id, "root": root, "child": child}


@pytest.mark.asyncio
async def test_markdown_export_is_obsidian_compatible_and_private() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "md")
        seeded = await _seed_workspace(client, "Systems Design")

        resp = await client.get(f"/api/v1/workspaces/{seeded['workspace_id']}/export/markdown")
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("text/markdown")
        assert "attachment" in resp.headers["content-disposition"]
        assert ".md" in resp.headers["content-disposition"]
        body = resp.text
        assert body.startswith("---\n")
        assert "# Systems Design" in body
        assert "[[Event Loops]]" in body
        assert f"[[Node-{seeded['root'][:8]}]]" in body
        assert "[[Node-" in body
        assert "Event Loops" in body
        assert "What is an event loop?" in body
        for forbidden in ("sk-super-secret", "/internal/secret/path", "api_key", "storage_path"):
            assert forbidden not in body


@pytest.mark.asyncio
async def test_pdf_export_is_parseable_and_handles_non_ascii_and_page_breaks() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "pdf")
        seeded = await _seed_workspace(client, "Algorithms Guide")
        # Add enough content for multiple pages.
        for index in range(30):
            await client.post(
                f"/api/v1/workspaces/{seeded['workspace_id']}/nodes",
                json={
                    "parentId": seeded["root"],
                    "role": "assistant",
                    "content": f"Study note {index}: " + ("dynamic programming recurrence " * 20),
                },
            )

        resp = await client.get(f"/api/v1/workspaces/{seeded['workspace_id']}/export/pdf")
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("application/pdf")
        assert ".pdf" in resp.headers["content-disposition"]
        assert resp.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(resp.content))
        assert len(reader.pages) >= 2
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "Algorithms Guide" in text
        assert "Event Loops" in text
        assert "What is an event loop?" in text
        assert "A scheduler that runs callbacks and timers." in text
        assert "café" in text
        assert "sk-super-secret" not in text
        assert "/internal/secret/path" not in text


@pytest.mark.asyncio
async def test_apkg_export_is_valid_anki_deck_with_flashcards() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "apkg")
        seeded = await _seed_workspace(client, "Flashcard Deck")

        resp = await client.get(f"/api/v1/workspaces/{seeded['workspace_id']}/export/apkg")
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"].startswith("application/octet-stream")
        assert resp.headers["content-disposition"].endswith('.apkg"')
        assert resp.content.startswith(b"PK")

        archive = zipfile.ZipFile(io.BytesIO(resp.content))
        names = set(archive.namelist())
        assert {"collection.anki2", "media"} <= names
        assert json.loads(archive.read("media")) == {}

        conn = sqlite3.connect(":memory:")
        try:
            conn.deserialize(archive.read("collection.anki2"))
            assert conn.execute("select count(*) from notes").fetchone()[0] == 1
            assert conn.execute("select count(*) from cards").fetchone()[0] == 1
            flds = conn.execute("select flds from notes").fetchone()[0]
            assert flds == "What is an event loop?\x1fA scheduler that runs callbacks and timers."
            card = conn.execute("select did, ord, type, queue from cards").fetchone()
            assert card == (1, 0, 0, 0)
            col = conn.execute("select models, decks from col").fetchone()
            models = json.loads(col[0])
            assert any(model["name"] == "GraphMind" for model in models.values())
            decks = json.loads(col[1])
            assert decks["1"]["name"] == "GraphMind"
        finally:
            conn.close()

        forbidden = [b"sk-super-secret", b"/internal/secret/path"]
        for marker in forbidden:
            assert marker not in resp.content


@pytest.mark.asyncio
async def test_apkg_export_with_no_flashcards_is_a_valid_empty_deck() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "apkg_empty")
        ws_id = await _create_workspace(client, "Empty Deck")
        resp = await client.get(f"/api/v1/workspaces/{ws_id}/export/apkg")
        assert resp.status_code == 200, resp.text
        archive = zipfile.ZipFile(io.BytesIO(resp.content))
        conn = sqlite3.connect(":memory:")
        try:
            conn.deserialize(archive.read("collection.anki2"))
            assert conn.execute("select count(*) from notes").fetchone()[0] == 0
            assert conn.execute("select count(*) from cards").fetchone()[0] == 0
            assert conn.execute("select count(*) from col").fetchone()[0] == 1
        finally:
            conn.close()


@pytest.mark.asyncio
async def test_mermaid_export_sanitizes_labels_and_is_deterministic() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await _register(client, "mermaid")
        seeded = await _seed_workspace(client, "Mermaid Graph")

        first = await client.get(f"/api/v1/workspaces/{seeded['workspace_id']}/export/mermaid")
        second = await client.get(f"/api/v1/workspaces/{seeded['workspace_id']}/export/mermaid")
        assert first.status_code == 200, first.text
        assert first.headers["content-type"].startswith("text/plain")
        assert ".mmd" in first.headers["content-disposition"]
        assert first.text == second.text
        assert first.text.startswith("graph TD\n")
        assert "--> " in first.text or " --> " in first.text or "-->" in first.text
        # Node IDs are deterministic indices, not raw user input.
        assert 'n0["' in first.text
        assert 'n1["' in first.text
        assert "&quot;event loops&quot;" in first.text
        assert "(brackets)" in first.text
        assert "&amp;" in first.text
        assert "&lt;tags&gt;" in first.text
        assert "\n  n0 --> n1" in first.text
        assert "sk-super-secret" not in first.text
        assert "/internal/secret/path" not in first.text


@pytest.mark.asyncio
async def test_export_formats_enforce_ownership_and_validate_format() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        await _register(owner, "owner")
        ws_id = await _create_workspace(owner, "Private Formats")

        invalid = await owner.get(f"/api/v1/workspaces/{ws_id}/export/unknown")
        assert invalid.status_code == 404

        async with AsyncClient(transport=transport, base_url="http://test") as intruder:
            await _register(intruder, "intruder")
            for fmt in ("markdown", "pdf", "apkg", "mermaid"):
                resp = await intruder.get(f"/api/v1/workspaces/{ws_id}/export/{fmt}")
                assert resp.status_code in (403, 404)
