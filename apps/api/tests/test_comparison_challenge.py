import json
import uuid

import pytest
from ai_core import ChatRole, GenerationResult
from httpx import ASGITransport, AsyncClient
from main import app


def unique_email(prefix: str = "cmp") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


class _FakeProvider:
    def __init__(self, content: str, *, fail: bool = False) -> None:
        self.content = content
        self.fail = fail
        self.prompts: list[str] = []

    async def generate(self, messages, config, tools=None):  # type: ignore[no-untyped-def]
        self.prompts.append(messages[-1].content)
        if self.fail:
            raise RuntimeError("provider unavailable")
        return GenerationResult(
            content=self.content, role=ChatRole.ASSISTANT, model_name="fake-model"
        )


COMPARISON_PAYLOAD = {
    "conceptA": "WAL",
    "conceptB": "MVCC",
    "summary": "WAL ensures durability while MVCC provides concurrent snapshots.",
    "dimensions": [
        {"label": "Primary goal", "conceptA": "Durability", "conceptB": "Concurrency"},
        {"label": "Writes", "conceptA": "Append log before data", "conceptB": "Versioned rows"},
    ],
    "exercises": [
        {
            "prompt": "PostgreSQL writes changes to the ____ before modifying data pages.",
            "acceptedAnswers": ["WAL", "write-ahead log"],
            "explanation": "The write-ahead log is flushed first for crash recovery.",
            "hint": "Three-letter acronym.",
        },
        {
            "prompt": "____ keeps multiple row versions visible to concurrent transactions.",
            "acceptedAnswers": ["MVCC"],
            "explanation": "Multi-version concurrency control keeps snapshots consistent.",
        },
    ],
}


async def _setup_workspace(client: AsyncClient) -> tuple[str, str, str]:
    await client.post(
        "/api/v1/auth/register",
        json={"email": unique_email("owner"), "password": "Password123456!"},
    )
    ws_resp = await client.post(
        "/api/v1/workspaces", json={"name": "Comparison Workspace"}
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]
    node_a = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "assistant",
                "content": "WAL logs changes before data pages for durability.",
            },
        )
    ).json()["id"]
    node_b = (
        await client.post(
            f"/api/v1/workspaces/{ws_id}/nodes",
            json={
                "role": "assistant",
                "content": "MVCC keeps row versions for concurrent snapshots.",
            },
        )
    ).json()["id"]
    return ws_id, node_a, node_b


@pytest.mark.asyncio
async def test_comparison_generation_grading_and_attempt_persistence() -> None:
    fake = _FakeProvider(json.dumps(COMPARISON_PAYLOAD))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ws_id, node_a, node_b = await _setup_workspace(client)
        base = f"/api/v1/workspaces/{ws_id}/comparisons"

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("services.comparison_service.get_provider", lambda *a, **k: fake)
            gen = await client.post(
                base, json={"nodeAId": node_a, "nodeBId": node_b}
            )
        assert gen.status_code == 201
        comparison = gen.json()
        assert comparison["conceptA"] == "WAL"
        assert comparison["conceptB"] == "MVCC"
        assert len(comparison["dimensions"]) == 2
        assert comparison["dimensions"][0] == {
            "label": "Primary goal",
            "conceptA": "Durability",
            "conceptB": "Concurrency",
        }
        assert len(comparison["exercises"]) == 2
        for exercise in comparison["exercises"]:
            assert "prompt" in exercise and "id" in exercise
            assert "acceptedAnswers" not in exercise
            assert "explanation" not in exercise
        assert comparison["latestAttempt"] is None
        assert "untrusted data" in fake.prompts[0].lower()

        listed = await client.get(base)
        assert listed.status_code == 200
        assert any(item["id"] == comparison["id"] for item in listed.json())

        reloaded = await client.get(f"{base}/{comparison['id']}")
        assert reloaded.status_code == 200
        assert reloaded.json()["id"] == comparison["id"]

        ex1, ex2 = comparison["exercises"]
        attempt_id = "attempt-0001-aaaa"
        attempt = await client.post(
            f"{base}/{comparison['id']}/attempts",
            json={
                "attemptId": attempt_id,
                "answers": {ex1["id"]: "  write-ahead log! ", ex2["id"]: "wrong"},
            },
        )
        assert attempt.status_code == 200
        graded = attempt.json()
        assert graded["attemptNumber"] == 1
        assert graded["correctCount"] == 1
        assert graded["totalCount"] == 2
        assert graded["results"][0]["correct"] is True
        assert graded["results"][0]["correctAnswers"] == ["WAL", "write-ahead log"]
        assert graded["results"][0]["explanation"]
        assert graded["results"][1]["correct"] is False

        # Replaying the same attemptId is idempotent and does not regrade.
        replay = await client.post(
            f"{base}/{comparison['id']}/attempts",
            json={
                "attemptId": attempt_id,
                "answers": {ex1["id"]: "wrong", ex2["id"]: "MVCC"},
            },
        )
        assert replay.status_code == 200
        assert replay.json()["id"] == graded["id"]
        assert replay.json()["attemptNumber"] == 1
        assert replay.json()["correctCount"] == 1

        second = await client.post(
            f"{base}/{comparison['id']}/attempts",
            json={
                "attemptId": "attempt-0002-bbbb",
                "answers": {ex1["id"]: "wal", ex2["id"]: "mvcc"},
            },
        )
        assert second.status_code == 200
        assert second.json()["attemptNumber"] == 2
        assert second.json()["correctCount"] == 2

        latest = (await client.get(f"{base}/{comparison['id']}")).json()["latestAttempt"]
        assert latest["id"] == second.json()["id"]
        assert latest["attemptNumber"] == 2


@pytest.mark.asyncio
async def test_comparison_validation_errors_and_ownership() -> None:
    fake = _FakeProvider(json.dumps(COMPARISON_PAYLOAD))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client_a:
        ws_id, node_a, node_b = await _setup_workspace(client_a)
        base = f"/api/v1/workspaces/{ws_id}/comparisons"

        same = await client_a.post(
            base, json={"nodeAId": node_a, "nodeBId": node_a}
        )
        assert same.status_code == 422

        empty_node = (
            await client_a.post(
                f"/api/v1/workspaces/{ws_id}/nodes",
                json={"role": "assistant", "content": "   "},
            )
        ).json()["id"]
        empty = await client_a.post(
            base, json={"nodeAId": node_a, "nodeBId": empty_node}
        )
        assert empty.status_code == 422

        failing = _FakeProvider("not json", fail=False)
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("services.comparison_service.get_provider", lambda *a, **k: failing)
            bad_json = await client_a.post(
                base, json={"nodeAId": node_a, "nodeBId": node_b}
            )
        assert bad_json.status_code == 502
        failing.fail = True
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("services.comparison_service.get_provider", lambda *a, **k: failing)
            provider_fail = await client_a.post(
                base, json={"nodeAId": node_a, "nodeBId": node_b}
            )
        assert provider_fail.status_code == 502

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("services.comparison_service.get_provider", lambda *a, **k: fake)
            comparison = (
                await client_a.post(base, json={"nodeAId": node_a, "nodeBId": node_b})
            ).json()

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client_b:
            await client_b.post(
                "/api/v1/auth/register",
                json={"email": unique_email("other"), "password": "Password123456!"},
            )
            assert (await client_b.get(f"{base}/{comparison['id']}")).status_code == 404
            assert (
                await client_b.post(
                    f"{base}/{comparison['id']}/attempts",
                    json={"attemptId": "attempt-0003-cccc", "answers": {}},
                )
            ).status_code == 404
            ws_b = (
                await client_b.post("/api/v1/workspaces", json={"name": "Other"})
            ).json()["id"]
            other_node = (
                await client_b.post(
                    f"/api/v1/workspaces/{ws_b}/nodes",
                    json={"role": "assistant", "content": "Other concept content"},
                )
            ).json()["id"]
            cross = await client_b.post(
                base, json={"nodeAId": node_a, "nodeBId": other_node}
            )
            assert cross.status_code == 404
