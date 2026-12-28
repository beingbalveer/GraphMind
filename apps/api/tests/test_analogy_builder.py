import json
import uuid
from unittest.mock import patch

import pytest
from ai_core import ChatRole, GenerationResult
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.learning_modes import AnalogyModel
from models.user import User, WorkspaceMember
from sqlalchemy import func, select


def unique_email(prefix: str = "ana") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


class _FakeProvider:
    def __init__(self, payload: dict, *, fail: bool = False) -> None:
        self.payload = payload
        self.fail = fail
        self.prompts: list[str] = []

    async def generate(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        self.prompts.append(messages[-1].content)
        if self.fail:
            raise RuntimeError("provider unavailable")
        return GenerationResult(
            content=json.dumps(self.payload),
            role=ChatRole.ASSISTANT,
            model_name="fake-model",
        )


FIRST_ANALOGIES = {
    "analogies": [
        {
            "background": "Cooking",
            "title": "Recipes and prep",
            "text": "An index is like a recipe index: you jump straight to the page instead of reading the book.",
            "explanation": "It trades extra storage for faster lookup.",
        },
        {
            "background": "Sports",
            "title": "Player roster",
            "text": "A database index is like a player roster sorted by jersey number.",
            "explanation": "Sorted order lets you find players quickly.",
        },
    ]
}

SECOND_ANALOGIES = {
    "analogies": [
        {
            "background": "City planning",
            "title": "Street signs",
            "text": "Indexes are street signs that point drivers to a street quickly.",
        },
        {
            "background": "Music",
            "title": "Notation",
            "text": "An index is a musical index of measures so an orchestra can jump to a bar.",
        },
    ]
}


async def _setup_workspace(client: AsyncClient) -> tuple[str, str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email("owner"), "password": "Password123456!"},
    )
    ws_resp = await client.post(
        "/api/v1/workspaces", json={"name": "Analogy Workspace"}
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]
    node_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={
            "role": "assistant",
            "content": "A database index is an auxiliary data structure that speeds up data retrieval.",
        },
    )
    assert node_resp.status_code == 201
    return ws_id, node_resp.json()["id"]


@pytest.mark.asyncio
async def test_analogy_generation_persists_and_votes_toggle() -> None:
    transport = ASGITransport(app=app)
    fake = _FakeProvider(FIRST_ANALOGIES)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ws_id, node_id = await _setup_workspace(client)
        base = f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/analogies"

        with patch("services.analogy_service.get_provider", return_value=fake):
            gen = await client.post(f"{base}/generate", json={})
        assert gen.status_code == 201
        data = gen.json()
        assert data["nodeId"] == node_id
        assert len(data["analogies"]) == 2
        assert {a["background"] for a in data["analogies"]} == {"Cooking", "Sports"}
        assert all(a["vote"] is None for a in data["analogies"])
        assert "untrusted data" in fake.prompts[0].lower()
        first_id = data["analogies"][0]["id"]

        loaded = await client.get(base)
        assert loaded.status_code == 200
        assert loaded.json()["generationId"] == data["generationId"]
        assert len(loaded.json()["analogies"]) == 2

        voted = await client.put(f"{base}/{first_id}/vote", json={"vote": "resonated"})
        assert voted.status_code == 200
        votes = {a["id"]: a["vote"] for a in voted.json()["analogies"]}
        assert votes[first_id] == "resonated"

        changed = await client.put(
            f"{base}/{first_id}/vote", json={"vote": "not_resonated"}
        )
        assert changed.status_code == 200
        assert {a["id"]: a["vote"] for a in changed.json()["analogies"]}[first_id] == "not_resonated"

        cleared = await client.delete(f"{base}/{first_id}/vote")
        assert cleared.status_code == 204
        after = (await client.get(base)).json()
        assert {a["id"]: a["vote"] for a in after["analogies"]}[first_id] is None

        missing_vote = await client.put(
            f"{base}/anl_missing/vote", json={"vote": "resonated"}
        )
        assert missing_vote.status_code == 404


@pytest.mark.asyncio
async def test_votes_influence_future_analogy_framing() -> None:
    transport = ASGITransport(app=app)
    fake = _FakeProvider(FIRST_ANALOGIES)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        ws_id, node_id = await _setup_workspace(client)
        base = f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/analogies"

        with patch("services.analogy_service.get_provider", return_value=fake):
            first = (await client.post(f"{base}/generate", json={})).json()
            liked_id = first["analogies"][0]["id"]
            disliked_id = first["analogies"][1]["id"]
            await client.put(f"{base}/{liked_id}/vote", json={"vote": "resonated"})
            await client.put(
                f"{base}/{disliked_id}/vote", json={"vote": "not_resonated"}
            )

            fake.payload = SECOND_ANALOGIES
            second_resp = await client.post(f"{base}/generate", json={})
            assert second_resp.status_code == 201
            second = second_resp.json()
            assert second["generationId"] != first["generationId"]

        framing_prompt = fake.prompts[-1]
        assert "resonated with these earlier analogies" in framing_prompt.lower()
        assert "Background: Cooking" in framing_prompt
        assert "did NOT resonate" in framing_prompt
        assert "Background: Sports" in framing_prompt

        async with get_session_factory()() as session:
            generation_count = (
                await session.execute(
                    select(func.count(AnalogyModel.id)).where(
                        AnalogyModel.node_id == node_id
                    )
                )
            ).scalar_one()
        assert generation_count == 2


@pytest.mark.asyncio
async def test_analogy_provider_failure_and_workspace_scope() -> None:
    transport = ASGITransport(app=app)
    failing = _FakeProvider(FIRST_ANALOGIES, fail=True)
    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        ws_id, node_id = await _setup_workspace(client_a)
        base = f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/analogies"

        with patch("services.analogy_service.get_provider", return_value=failing):
            failed = await client_a.post(f"{base}/generate", json={})
        assert failed.status_code == 502
        assert (await client_a.get(base)).json()["analogies"] == []

        # Cross-tenant access must look like a missing workspace.
        async with AsyncClient(transport=transport, base_url="http://test") as client_b:
            await client_b.post(
                "/api/v1/auth/register",
                json={"email": unique_email("intruder"), "password": "Password123456!"},
            )
            assert (await client_b.get(base)).status_code == 404
            assert (await client_b.post(f"{base}/generate", json={})).status_code == 404
            assert (
                await client_b.put(f"{base}/anl_x/vote", json={"vote": "resonated"})
            ).status_code == 404

        # A viewer can read but cannot generate or vote.
        async with AsyncClient(transport=transport, base_url="http://test") as viewer:
            viewer_email = unique_email("viewer")
            await viewer.post(
                "/api/v1/auth/register",
                json={"email": viewer_email, "password": "Password123456!"},
            )
            async with get_session_factory()() as session:
                viewer_user = (
                    await session.execute(
                        select(User).where(User.email == viewer_email)
                    )
                ).scalar_one()
                session.add(
                    WorkspaceMember(
                        workspace_id=ws_id, user_id=viewer_user.id, role="viewer"
                    )
                )
                await session.commit()
            assert (await viewer.get(base)).status_code == 200
            assert (await viewer.post(f"{base}/generate", json={})).status_code == 403
            assert (
                await viewer.put(f"{base}/anl_x/vote", json={"vote": "resonated"})
            ).status_code == 403
