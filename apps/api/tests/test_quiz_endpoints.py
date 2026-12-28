import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from main import app


def unique_email(prefix: str = "quiz") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"


async def _register(client: AsyncClient, prefix: str = "quiz") -> None:
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": unique_email(prefix),
            "password": "Password123456!",
            "fullName": "Quiz Tester",
        },
    )


async def _create_quiz_workspace(client: AsyncClient) -> tuple[str, str, str, str]:
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Quick Quiz Workspace"},
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["id"]

    parent_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={"role": "user", "content": "Explain how PostgreSQL guarantees durability."},
    )
    assert parent_resp.status_code == 201
    parent_id = parent_resp.json()["id"]

    node_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={
            "parentId": parent_id,
            "role": "assistant",
            "content": (
                "PostgreSQL uses Write-Ahead Logging (WAL) for durability. "
                "Every change is appended to the WAL before data pages are updated. "
                "Crash recovery replays WAL records to restore a consistent state. "
                "Checkpoints flush dirty pages so recovery time stays bounded."
            ),
        },
    )
    assert node_resp.status_code == 201
    node_id = node_resp.json()["id"]

    other_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/nodes",
        json={
            "parentId": parent_id,
            "role": "assistant",
            "content": "MVCC keeps multiple row versions so readers avoid blocking writers.",
        },
    )
    assert other_resp.status_code == 201
    other_id = other_resp.json()["id"]
    return ws_id, parent_id, node_id, other_id


def _assert_no_answer_keys(questions: list[dict]) -> None:
    for question in questions:
        assert "correctAnswer" not in question
        assert "correct_answer" not in question
        assert "answer" not in question
        assert "explanation" not in question
        for option in question.get("options", []):
            assert "isCorrect" not in option
            assert "is_correct" not in option


@pytest.mark.asyncio
async def test_quiz_endpoint_lifecycle_mastery_and_idempotent_submit() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register(client, "owner")
        ws_id, _, node_id, other_id = await _create_quiz_workspace(client)

        gen_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": node_id, "count": 4, "provider": "mock"},
        )
        assert gen_resp.status_code == 201
        generated = gen_resp.json()
        assert generated["status"] == "in_progress"
        assert generated["workspaceId"] == ws_id
        assert generated["nodeId"] == node_id
        assert generated["totalQuestions"] == 4
        assert len(generated["questions"]) == 4
        assert {q["format"] for q in generated["questions"]} == {
            "multiple_choice",
            "true_false",
            "fill_in_blank",
            "open_ended",
        }
        assert generated["results"] is None
        _assert_no_answer_keys(generated["questions"])
        quiz_id = generated["id"]

        # Resume/reload via GET returns the same in-progress session.
        get_resp = await client.get(f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == quiz_id
        _assert_no_answer_keys(get_resp.json()["questions"])

        # Fetch server-side answer keys from the database to submit a perfect attempt.
        from database import get_session_factory
        from models.quiz import QuizSessionModel
        from sqlalchemy import select

        async with get_session_factory()() as session:
            quiz = (
                await session.execute(select(QuizSessionModel).where(QuizSessionModel.id == quiz_id))
            ).scalar_one()
            answers = []
            for question in quiz.questions_payload:
                if question["format"] == "open_ended":
                    answers.append(
                        {
                            "questionId": question["id"],
                            "answer": question["correct_answer"],
                        }
                    )
                else:
                    answers.append(
                        {
                            "questionId": question["id"],
                            "answer": str(question["correct_answer"]),
                        }
                    )

        submit_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}/submit",
            json={"answers": answers, "provider": "mock"},
        )
        assert submit_resp.status_code == 200
        completed = submit_resp.json()
        assert completed["status"] == "completed"
        assert completed["score"] == 1.0
        assert completed["correctCount"] == 4
        assert completed["results"] is not None
        assert all(item["isCorrect"] for item in completed["results"])
        assert completed["completedAt"] is not None

        mastery_resp = await client.get(f"/api/v1/workspaces/{ws_id}/mastery")
        assert mastery_resp.status_code == 200
        mastery = mastery_resp.json()
        assert mastery["totalConcepts"] == 1
        concept = mastery["concepts"][0]
        assert concept["timesQuizzed"] == 4
        assert concept["timesCorrect"] == 4
        assert concept["confidenceScore"] == 1.0
        assert concept["masteryLevel"] == "mastered"
        assert node_id in concept["nodeIds"]

        # Duplicate submit must not double-count mastery or overwrite results.
        dup_resp = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}/submit",
            json={
                "answers": [
                    {"questionId": answers[0]["questionId"], "answer": "wrong"},
                ]
            },
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["correctCount"] == 4
        mastery_after = (
            await client.get(f"/api/v1/workspaces/{ws_id}/mastery")
        ).json()
        assert mastery_after["concepts"][0]["timesQuizzed"] == 4
        assert mastery_after["concepts"][0]["timesCorrect"] == 4

        # Unknown question ids are a recoverable validation error.
        bad_submit = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}/submit",
            json={"answers": [{"questionId": "q999", "answer": "A"}]},
        )
        # Completed quiz returns persisted result idempotently before validating again.
        assert bad_submit.status_code == 200

        # A fresh in-progress quiz rejects answers for foreign question ids.
        second_gen = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": other_id, "count": 3, "provider": "mock"},
        )
        assert second_gen.status_code == 201
        second_id = second_gen.json()["id"]
        bad_fresh = await client.post(
            f"/api/v1/workspaces/{ws_id}/quiz/{second_id}/submit",
            json={"answers": [{"questionId": "q999", "answer": "A"}]},
        )
        assert bad_fresh.status_code == 422
        still_open = await client.get(f"/api/v1/workspaces/{ws_id}/quiz/{second_id}")
        assert still_open.status_code == 200
        assert still_open.json()["status"] == "in_progress"


@pytest.mark.asyncio
async def test_quiz_endpoint_workspace_authorization_and_source_errors() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as owner:
        await _register(owner, "owner_auth")
        ws_id, parent_id, node_id, _ = await _create_quiz_workspace(owner)

        # User-role node and missing node are rejected/not found.
        user_node = await owner.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": parent_id, "count": 4},
        )
        assert user_node.status_code == 422
        missing_node = await owner.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": "node_missing", "count": 4},
        )
        assert missing_node.status_code == 404
        out_of_bounds = await owner.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": node_id, "count": 2},
        )
        assert out_of_bounds.status_code == 422

        gen = await owner.post(
            f"/api/v1/workspaces/{ws_id}/quiz/generate",
            json={"nodeId": node_id, "count": 3, "provider": "mock"},
        )
        assert gen.status_code == 201
        quiz_id = gen.json()["id"]

        async with AsyncClient(transport=transport, base_url="http://test") as intruder:
            await _register(intruder, "intruder")
            foreign_get = await intruder.get(f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}")
            assert foreign_get.status_code == 404
            foreign_submit = await intruder.post(
                f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}/submit",
                json={"answers": [{"questionId": "q1", "answer": "A"}]},
            )
            assert foreign_submit.status_code == 404
            foreign_generate = await intruder.post(
                f"/api/v1/workspaces/{ws_id}/quiz/generate",
                json={"nodeId": node_id, "count": 3},
            )
            assert foreign_generate.status_code == 404

            # Intruder's own workspace cannot access the owner's quiz id or node.
            intruder_ws = (
                await intruder.post("/api/v1/workspaces", json={"name": "Intruder WS"})
            ).json()["id"]
            cross_quiz = await intruder.get(
                f"/api/v1/workspaces/{intruder_ws}/quiz/{quiz_id}"
            )
            assert cross_quiz.status_code == 404
            cross_node = await intruder.post(
                f"/api/v1/workspaces/{intruder_ws}/quiz/generate",
                json={"nodeId": node_id, "count": 3},
            )
            assert cross_node.status_code == 404


@pytest.mark.asyncio
async def test_quiz_generation_failure_is_recoverable_and_provider_output_graded() -> None:
    from unittest.mock import AsyncMock, patch

    from ai_core import ChatRole, GenerationResult

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await _register(client, "recover")
        ws_id, _, node_id, _ = await _create_quiz_workspace(client)

        failing_provider = AsyncMock()
        failing_provider.generate.side_effect = RuntimeError("provider unavailable")
        with patch("services.quiz_service.get_provider", return_value=failing_provider):
            failed = await client.post(
                f"/api/v1/workspaces/{ws_id}/quiz/generate",
                json={"nodeId": node_id, "count": 4, "provider": "openai"},
            )
            assert failed.status_code == 502

        provider_json = """{
          "concept": "PostgreSQL Durability",
          "questions": [
            {
              "format": "multiple_choice",
              "question": "What guarantees durable writes in PostgreSQL?",
              "options": [
                {"id": "A", "text": "Write-Ahead Logging (WAL)"},
                {"id": "B", "text": "Browser local storage"}
              ],
              "answer": "A",
              "explanation": "WAL records changes before pages are updated."
            },
            {
              "format": "true_false",
              "question": "True or false: checkpointing helps bound recovery time.",
              "answer": true,
              "explanation": "Checkpoints limit how much WAL must be replayed."
            },
            {
              "format": "fill_in_blank",
              "question": "Fill in the blank: changes are appended to the _____ before data pages.",
              "answer": "WAL",
              "explanation": "Write-ahead means logging precedes page writes."
            },
            {
              "format": "open_ended",
              "question": "Explain what crash recovery replays.",
              "answer": "Crash recovery replays WAL records to restore a consistent state.",
              "explanation": "Recovery re-applies logged changes."
            }
          ]
        }"""
        working_provider = AsyncMock()
        working_provider.generate.return_value = GenerationResult(
            content=provider_json,
            role=ChatRole.ASSISTANT,
            model_name="fake-model",
        )
        with patch("services.quiz_service.get_provider", return_value=working_provider):
            # Retry after failure succeeds (no completed attempt left behind).
            recovered = await client.post(
                f"/api/v1/workspaces/{ws_id}/quiz/generate",
                json={"nodeId": node_id, "count": 4, "provider": "openai"},
            )
            assert recovered.status_code == 201
            quiz_id = recovered.json()["id"]

            submitted = await client.post(
                f"/api/v1/workspaces/{ws_id}/quiz/{quiz_id}/submit",
                json={
                    "answers": [
                        {"questionId": "q1", "answer": "A"},
                        {"questionId": "q2", "answer": "false"},
                        {"questionId": "q3", "answer": "wal"},
                        {
                            "questionId": "q4",
                            "answer": "It replays WAL records to restore a consistent state.",
                        },
                    ],
                    "provider": "openai",
                },
            )
            assert submitted.status_code == 200
            body = submitted.json()
            assert body["status"] == "completed"
            assert body["correctCount"] == 3
            assert body["score"] == 0.75
            assert body["results"][1]["isCorrect"] is False
            assert body["results"][3]["isCorrect"] is True
