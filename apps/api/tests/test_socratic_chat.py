import uuid

import pytest
from ai_core import GenerationResult, StreamChunk
from httpx import ASGITransport, AsyncClient
from main import app


class PromptCaptureProvider:
    def __init__(self) -> None:
        self.messages = None
        self.system_prompt = ""

    async def generate(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        self.messages = messages
        self.system_prompt = config.system_prompt or ""
        return GenerationResult(content=config.system_prompt or "", model_name=config.model_name)

    async def stream(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        self.messages = messages
        self.system_prompt = config.system_prompt or ""
        yield StreamChunk(content=config.system_prompt or "")


def unique_email(prefix: str = "soc") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient) -> None:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email(), "password": "Password123456!"},
    )
    assert resp.status_code in (200, 201)


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["/api/v1/chat/completions", "/api/v1/chat/stream"])
async def test_socratic_toggle_prefix_and_style_precedence(
    monkeypatch: pytest.MonkeyPatch, endpoint: str
) -> None:
    import routers.chat as chat_router

    provider = PromptCaptureProvider()
    monkeypatch.setattr(chat_router, "get_provider", lambda *args, **kwargs: provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Plain chat should not force Socratic mode.
        resp = await client.post(
            endpoint, json={"prompt": "Explain indexes", "provider": "mock"}
        )
        assert resp.status_code == 200
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" not in provider.system_prompt

        # Explicit request toggle turns it on.
        resp = await client.post(
            endpoint,
            json={"prompt": "Explain indexes", "provider": "mock", "socraticMode": True},
        )
        assert resp.status_code == 200
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" in provider.system_prompt
        assert "guided questions instead of direct answers" in provider.system_prompt

        # `/socratic` prefix activates mode and is stripped from model input.
        resp = await client.post(
            endpoint,
            json={
                "prompt": "/socratic Explain indexes",
                "provider": "mock",
                "socraticMode": False,
            },
        )
        assert resp.status_code == 200
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" in provider.system_prompt
        assert provider.messages is not None
        assert provider.messages[-1].content == "Explain indexes"

        # Persisted preference applies, and explicit false overrides it.
        await _register(client)
        pref_resp = await client.put(
            "/api/v1/users/me/preferences", json={"tutorStyle": "socratic"}
        )
        assert pref_resp.status_code == 200

        await client.post(
            endpoint, json={"prompt": "Explain indexes", "provider": "mock"}
        )
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" in provider.system_prompt

        await client.post(
            endpoint,
            json={"prompt": "Explain indexes", "provider": "mock", "socraticMode": False},
        )
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" not in provider.system_prompt

        # Explicit non-socratic tutor style is honored.
        await client.post(
            endpoint,
            json={"prompt": "Explain indexes", "provider": "mock", "tutorStyle": "concise"},
        )
        assert "TUTOR STYLE — CONCISE" in provider.system_prompt
        assert "SOCRATIC DIALOGUE MODE IS ACTIVE" not in provider.system_prompt

        await client.post(
            endpoint,
            json={"prompt": "Explain indexes", "provider": "mock", "tutorStyle": "detailed"},
        )
        assert "TUTOR STYLE — DETAILED" in provider.system_prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["/api/v1/chat/completions", "/api/v1/chat/stream"])
async def test_socratic_directive_survives_system_prompt_bound(
    monkeypatch: pytest.MonkeyPatch, endpoint: str
) -> None:
    import routers.chat as chat_router

    provider = PromptCaptureProvider()
    monkeypatch.setattr(chat_router, "get_provider", lambda *args, **kwargs: provider)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            endpoint,
            json={
                "prompt": "Explain indexes",
                "provider": "mock",
                "socraticMode": True,
                "systemPrompt": "Reference context. " * 1500,
            },
        )
    assert resp.status_code == 200
    assert "SOCRATIC DIALOGUE MODE IS ACTIVE" in provider.system_prompt
    # Directive is appended after bounding so truncation never removes it.
    assert provider.system_prompt.rfind("SOCRATIC DIALOGUE MODE IS ACTIVE") > provider.system_prompt.find(
        "Optional reference context omitted"
    )
