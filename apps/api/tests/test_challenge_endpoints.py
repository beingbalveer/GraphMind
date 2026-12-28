import uuid
from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult, MockProvider
from database import get_session_factory
from httpx import ASGITransport, AsyncClient
from main import app
from models.user import User, WorkspaceMember
from sqlalchemy import select


def unique_email(prefix: str = "challenge") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


def _provider(content: str) -> AsyncMock:
    provider = AsyncMock()
    provider.generate.return_value = GenerationResult(
        content=content,
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    return provider


GENERATION_JSON = (
    '{"problemStatement":"Write a function that returns the square of a number.", '
    '"starterCode":"def square(n):\\n    pass", "language":"python"}'
)
REVIEW_JSON = (
    '{"summary":"Correct approach.","whatIsRight":["Returns n * n."], '
    '"whatIsWrong":["Missing type hints."],"nextSteps":["Add type annotations."]}'
)


@pytest.mark.asyncio
async def test_challenge_endpoint_lifecycle() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": unique_email("owner"),
                "password": "Password123456!",
                "fullName": "Challenge Owner",
            },
        )
        ws_resp = await client.post("/api/v1/workspaces", json={"name": "Challenge Lifecycle"})
        assert ws_resp.status_code == 201
        ws_id = ws_resp.json()["id"]

        node_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "assistant",
                "content": "A function maps each input to exactly one output.",
            },
        )
        assert node_resp.status_code == 201
        node_id = node_resp.json()["id"]

        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider(GENERATION_JSON),
        ):
            gen_resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/challenges/generate",
                json={
                    "provider": "openai",
                    "model": "gpt-test",
                    "apiKey": "sk-generation-secret",
                    "language": "python",
                },
            )
        assert gen_resp.status_code == 201
        challenge = gen_resp.json()
        assert challenge["workspaceId"] == ws_id
        assert challenge["sourceNodeId"] == node_id
        assert challenge["problemStatement"].startswith("Write a function")
        assert challenge["starterCode"] == "def square(n):\n    pass"
        assert challenge["language"] == "python"
        assert challenge["latestSubmission"] is None
        assert "sk-generation-secret" not in gen_resp.text
        challenge_id = challenge["id"]
        assert challenge["nodeId"] != node_id

        get_resp = await client.get(f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == challenge_id
        assert get_resp.json()["latestSubmission"] is None

        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider(REVIEW_JSON),
        ):
            submit_resp = await client.post(
                f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
                json={
                    "code": "def square(n):\n    return n * n",
                    "provider": "openai",
                    "model": "gpt-test",
                    "apiKey": "sk-review-secret",
                },
            )
        assert submit_resp.status_code == 201
        submission = submit_resp.json()
        assert submission["challengeId"] == challenge_id
        assert submission["reviewStatus"] == "completed"
        assert submission["review"]["summary"] == "Correct approach."
        assert submission["review"]["whatIsRight"] == ["Returns n * n."]
        assert submission["review"]["whatIsWrong"] == ["Missing type hints."]
        assert submission["review"]["nextSteps"] == ["Add type annotations."]
        assert submission["code"] == "def square(n):\n    return n * n"
        assert "sk-review-secret" not in submit_resp.text

        reloaded = await client.get(f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}")
        assert reloaded.status_code == 200
        latest = reloaded.json()["latestSubmission"]
        assert latest["id"] == submission["id"]
        assert latest["reviewStatus"] == "completed"


@pytest.mark.asyncio
async def test_challenge_endpoint_error_contracts() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/api/v1/auth/register",
            json={"email": unique_email("errors"), "password": "Password123456!"},
        )
        ws_id = (
            await client.post("/api/v1/workspaces", json={"name": "Challenge Errors"})
        ).json()["id"]

        user_node = (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "user", "content": "How do loops work?"},
            )
        ).json()["id"]
        assistant_node = (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "assistant", "content": "Loops repeat a block of code."},
            )
        ).json()["id"]

        bad_source = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes/{user_node}/challenges/generate",
            json={"provider": "mock"},
        )
        assert bad_source.status_code == 422

        missing_node = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes/node_missing/challenges/generate",
            json={"provider": "mock"},
        )
        assert missing_node.status_code == 404

        missing_challenge = await client.get(
            f"/api/v1/workspaces/{ws_id}/challenges/chal_missing"
        )
        assert missing_challenge.status_code == 404

        unconfigured = await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes/{assistant_node}/challenges/generate",
            json={"provider": "mock"},
        )
        assert unconfigured.status_code == 503
        assert "configured" in unconfigured.text.lower()

        with patch("services.challenge_service.get_provider", return_value=MockProvider()):
            silent_mock = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{assistant_node}/challenges/generate",
                json={"provider": "openai", "apiKey": "sk-mock-secret"},
            )
        assert silent_mock.status_code == 503
        assert "sk-mock-secret" not in silent_mock.text

        failing_provider = AsyncMock()
        failing_provider.generate.side_effect = RuntimeError("upstream down")
        with patch("services.challenge_service.get_provider", return_value=failing_provider):
            failed_generation = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{assistant_node}/challenges/generate",
                json={"provider": "openai", "apiKey": "sk-fail-secret"},
            )
        assert failed_generation.status_code == 502
        assert "sk-fail-secret" not in failed_generation.text

        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider("not json at all"),
        ):
            malformed = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{assistant_node}/challenges/generate",
                json={"provider": "openai", "apiKey": "sk-malformed-secret"},
            )
        assert malformed.status_code == 502

        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider(GENERATION_JSON),
        ):
            generated = await client.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{assistant_node}/challenges/generate",
                json={"provider": "openai", "apiKey": "sk-test-key"},
            )
        assert generated.status_code == 201
        challenge_id = generated.json()["id"]

        blank_submission = await client.post(
            f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
            json={"code": "   ", "provider": "mock"},
        )
        assert blank_submission.status_code == 422

        unavailable_submission = await client.post(
            f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
            json={"code": "def square(n): return n * n", "provider": "mock"},
        )
        assert unavailable_submission.status_code == 201
        body = unavailable_submission.json()
        assert body["reviewStatus"] == "unavailable"
        assert body["review"] is None
        assert "saved" in body["reviewError"].lower()

        # Provider parse failure during submission still persists code with safe feedback.
        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider("still not json"),
        ):
            parse_failure = await client.post(
                f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
                json={
                    "code": "def square(n): return n * n",
                    "provider": "openai",
                    "apiKey": "sk-submit-secret",
                },
            )
        assert parse_failure.status_code == 201
        assert parse_failure.json()["reviewStatus"] == "unavailable"
        assert "sk-submit-secret" not in parse_failure.text


@pytest.mark.asyncio
async def test_challenge_cross_tenant_and_viewer_rbac() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client_a:
        await client_a.post(
            "/api/v1/auth/register",
            json={"email": unique_email("owner_a"), "password": "Password123456!"},
        )
        ws_id = (
            await client_a.post("/api/v1/workspaces", json={"name": "Owner A Challenge"})
        ).json()["id"]
        node_id = (
            await client_a.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "assistant", "content": "Recursion calls itself."},
            )
        ).json()["id"]
        with patch(
            "services.challenge_service.get_provider",
            return_value=_provider(GENERATION_JSON),
        ):
            gen = await client_a.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/challenges/generate",
                json={"provider": "openai", "apiKey": "sk-owner-a"},
            )
        assert gen.status_code == 201
        challenge_id = gen.json()["id"]

    async with AsyncClient(transport=transport, base_url="http://test") as client_b:
        email_b = unique_email("viewer_b")
        await client_b.post(
            "/api/v1/auth/register",
            json={"email": email_b, "password": "Password123456!"},
        )
        session_factory = get_session_factory()
        async with session_factory() as session:
            user_b = (
                await session.execute(select(User).where(User.email == email_b))
            ).scalar_one()
            session.add(
                WorkspaceMember(workspace_id=ws_id, user_id=user_b.id, role="viewer")
            )
            await session.commit()

        assert (
            await client_b.get(f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}")
        ).status_code == 200
        assert (
            await client_b.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/challenges/generate",
                json={"provider": "mock"},
            )
        ).status_code == 403
        assert (
            await client_b.post(
                f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
                json={"code": "print(1)", "provider": "mock"},
            )
        ).status_code == 403

    async with AsyncClient(transport=transport, base_url="http://test") as client_c:
        await client_c.post(
            "/api/v1/auth/register",
            json={"email": unique_email("intruder_c"), "password": "Password123456!"},
        )
        assert (
            await client_c.get(f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}")
        ).status_code == 404
        assert (
            await client_c.post(
                f"/api/v1/workspaces/{ws_id}/nodes/{node_id}/challenges/generate",
                json={"provider": "mock"},
            )
        ).status_code == 404
        assert (
            await client_c.post(
                f"/api/v1/workspaces/{ws_id}/challenges/{challenge_id}/submissions",
                json={"code": "print(1)", "provider": "mock"},
            )
        ).status_code == 404
