import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult
from database import get_session_factory
from models.quiz import QuizSessionModel
from models.workspace import ConceptModel, NodeModel, Workspace
from schemas.quiz import QuizGenerateRequest, QuizSubmitRequest
from services.mastery_service import MasteryService
from services.quiz_service import (
    InvalidQuizSourceError,
    InvalidQuizSubmissionError,
    QuizGenerationError,
    QuizNotFoundError,
    QuizService,
)
from sqlalchemy import func, select


def _quiz_provider_json() -> str:
    return """```json
    {
      "concept": "Distributed Consensus",
      "questions": [
        {
          "format": "multiple_choice",
          "question": "Which mechanism elects a Raft leader?",
          "options": [
            {"id": "A", "text": "Randomized election timeouts"},
            {"id": "B", "text": "Proof of work"},
            {"id": "C", "text": "Round-robin DNS"}
          ],
          "answer": "A",
          "explanation": "Raft uses randomized election timeouts to avoid split votes.",
          "concept": "Raft Elections"
        },
        {
          "format": "true_false",
          "question": "True or false: Raft requires a majority quorum to commit entries.",
          "answer": true,
          "explanation": "Committed entries need a majority of the cluster.",
          "concept": "Raft Elections"
        },
        {
          "format": "fill_in_blank",
          "question": "Fill in the blank: Raft replicates its log using the _____. ",
          "answer": "leader",
          "acceptedAnswers": ["leader", "the leader"],
          "explanation": "The leader drives log replication.",
          "concept": "Raft Log Replication"
        },
        {
          "format": "open_ended",
          "question": "Explain why Raft separates leader election from log replication.",
          "answer": "Raft makes consensus easier to understand by isolating leader election from log replication and safety rules.",
          "explanation": "Separation of concerns improves understandability.",
          "concept": "Raft Log Replication"
        }
      ]
    }
    ```"""


async def _seed_workspace(session_factory):
    async with session_factory() as session:
        ws = Workspace(name="Quiz Service WS", owner_id="usr_default_admin")
        session.add(ws)
        await session.flush()
        parent = NodeModel(
            workspace_id=ws.id,
            role="user",
            content="How does Raft consensus keep replicated logs consistent?",
        )
        session.add(parent)
        await session.flush()
        selected = NodeModel(
            workspace_id=ws.id,
            parent_id=parent.id,
            role="assistant",
            content=(
                "Raft achieves consensus through leader election and log replication. "
                "A leader appends entries to its log and replicates them to followers. "
                "Entries become committed once a majority of nodes acknowledge them. "
                "Randomized election timeouts reduce split votes during leader election."
            ),
        )
        sibling = NodeModel(
            workspace_id=ws.id,
            parent_id=parent.id,
            role="assistant",
            content=(
                "Paxos uses proposers and acceptors to agree on values. "
                "Multi-Paxos elects a distinguished proposer to amortize prepare phases."
            ),
        )
        session.add_all([selected, sibling])
        await session.commit()
        return ws.id, parent.id, selected.id, sibling.id


def test_prompt_delimits_source_and_context_for_interleaving() -> None:
    prompt = QuizService._build_generation_prompt(
        "Raft uses leader election.",
        [
            {
                "relation": "sibling",
                "role": "assistant",
                "content": "Paxos uses proposers and acceptors.",
            }
        ],
        4,
        list(("multiple_choice", "true_false", "fill_in_blank", "open_ended")),
    )
    assert "exactly 4" in prompt
    assert '"questions"' in prompt
    assert "BEGIN SELECTED RESPONSE" in prompt
    assert "BEGIN SURROUNDING CONTEXT" in prompt
    assert "Paxos uses proposers and acceptors." in prompt
    assert "multiple_choice, true_false, fill_in_blank, open_ended" in prompt


def test_parse_provider_questions_supports_all_four_formats_and_strips_answer_keys() -> None:
    parsed = QuizService._parse_provider_questions(
        _quiz_provider_json(),
        count=4,
        default_concept="Distributed Consensus",
    )
    assert [q["format"] for q in parsed] == [
        "multiple_choice",
        "true_false",
        "fill_in_blank",
        "open_ended",
    ]
    assert parsed[0]["correct_answer"] == "A"
    assert all("isCorrect" not in opt and "is_correct" not in opt for opt in parsed[0]["options"])
    assert parsed[1]["correct_answer"] == "true"
    assert parsed[2]["acceptable_answers"] == ["leader", "the leader"]
    assert parsed[3]["correct_answer"].startswith("Raft makes consensus easier")


def test_parse_provider_questions_rejects_malformed_or_short_output() -> None:
    with pytest.raises(QuizGenerationError):
        QuizService._parse_provider_questions("not json", count=4, default_concept="Topic")
    with pytest.raises(QuizGenerationError):
        QuizService._parse_provider_questions(
            '{"questions":[{"format":"true_false","question":"Q?","answer":"true"}]}',
            count=4,
            default_concept="Topic",
        )


@pytest.mark.asyncio
async def test_deterministic_generation_grounded_and_interleaved_without_provider_calls() -> None:
    session_factory = get_session_factory()
    ws_id, _parent_id, selected_id, _sibling_id = await _seed_workspace(session_factory)

    async with session_factory() as session:
        response = await QuizService.generate_for_node(
            session,
            ws_id,
            selected_id,
            QuizGenerateRequest(node_id=selected_id, count=4, provider="mock", model="mock"),
        )
        await session.commit()
        model = await session.get(QuizSessionModel, response.id)
        assert model is not None
        questions = model.questions_payload
        assert len(questions) == 4
        assert {q["format"] for q in questions} == {
            "multiple_choice",
            "true_false",
            "fill_in_blank",
            "open_ended",
        }
        joined = " ".join(q["question"] + " " + q["explanation"] for q in questions).lower()
        assert "raft" in joined
        # Parent/sibling context is interleaved into the quiz.
        assert "paxos" in joined or "how does raft consensus" in joined
        assert any(q.get("context_source") == "context" or q.get("context_source") == "selected_node" for q in questions)

    # Public payload never exposes answer keys before submission.
    assert response.status == "in_progress"
    assert response.results is None
    for public_question in response.questions:
        dumped = public_question.model_dump()
        assert "correct_answer" not in dumped
        assert "correctAnswer" not in dumped
        assert "answer" not in dumped
        assert "explanation" not in dumped
        for opt in dumped.get("options", []):
            assert "isCorrect" not in opt
            assert "is_correct" not in opt


@pytest.mark.asyncio
async def test_generate_rejects_invalid_sources_and_foreign_workspace() -> None:
    session_factory = get_session_factory()
    ws_id, parent_id, selected_id, _ = await _seed_workspace(session_factory)

    async with session_factory() as session:
        # User-role node cannot be quizzed.
        with pytest.raises(InvalidQuizSourceError):
            await QuizService.generate_for_node(
                session, ws_id, parent_id, QuizGenerateRequest(node_id=parent_id, count=4)
            )

        # Short and empty assistant nodes fail safely.
        short = NodeModel(workspace_id=ws_id, role="assistant", content="Short")
        blank = NodeModel(workspace_id=ws_id, role="assistant", content="   ")
        streaming = NodeModel(
            workspace_id=ws_id,
            role="assistant",
            content="Still streaming assistant content that is long enough.",
            metadata_payload={"responseState": "streaming"},
        )
        session.add_all([short, blank, streaming])
        await session.flush()
        with pytest.raises(InvalidQuizSourceError):
            await QuizService.generate_for_node(
                session, ws_id, short.id, QuizGenerateRequest(node_id=short.id, count=4)
            )
        with pytest.raises(InvalidQuizSourceError):
            await QuizService.generate_for_node(
                session, ws_id, blank.id, QuizGenerateRequest(node_id=blank.id, count=4)
            )
        with pytest.raises(InvalidQuizSourceError):
            await QuizService.generate_for_node(
                session, ws_id, streaming.id, QuizGenerateRequest(node_id=streaming.id, count=4)
            )

        with pytest.raises(QuizNotFoundError):
            await QuizService.generate_for_node(
                session, ws_id, "node_missing", QuizGenerateRequest(node_id="node_missing", count=4)
            )
        with pytest.raises(QuizNotFoundError):
            await QuizService.generate_for_node(
                session,
                "ws_other",
                selected_id,
                QuizGenerateRequest(node_id=selected_id, count=4),
            )


@pytest.mark.asyncio
async def test_generation_failure_leaves_no_attempt_and_can_retry() -> None:
    session_factory = get_session_factory()
    ws_id, _, selected_id, _ = await _seed_workspace(session_factory)

    failing_provider = AsyncMock()
    failing_provider.generate.side_effect = RuntimeError("provider down")
    with patch("services.quiz_service.get_provider", return_value=failing_provider):
        async with session_factory() as session:
            with pytest.raises(QuizGenerationError):
                await QuizService.generate_for_node(
                    session,
                    ws_id,
                    selected_id,
                    QuizGenerateRequest(node_id=selected_id, count=4, provider="openai"),
                )
            count = (
                await session.execute(
                    select(func.count())
                    .select_from(QuizSessionModel)
                    .where(QuizSessionModel.workspace_id == ws_id)
                )
            ).scalar_one()
            assert count == 0


@pytest.mark.asyncio
async def test_provider_generation_and_submit_updates_mastery_idempotently() -> None:
    session_factory = get_session_factory()
    ws_id, _, selected_id, _ = await _seed_workspace(session_factory)

    fake_provider = AsyncMock()
    fake_provider.generate.return_value = GenerationResult(
        content=_quiz_provider_json(),
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    with patch("services.quiz_service.get_provider", return_value=fake_provider):
        async with session_factory() as session:
            generated = await QuizService.generate_for_node(
                session,
                ws_id,
                selected_id,
                QuizGenerateRequest(node_id=selected_id, count=4, provider="openai"),
            )
            await session.commit()
            quiz_id = generated.id

        async with session_factory() as session:
            submitted = await QuizService.submit_quiz(
                session,
                ws_id,
                quiz_id,
                QuizSubmitRequest(
                    answers=[
                        {"questionId": "q1", "answer": "A"},
                        {"questionId": "q2", "answer": "true"},
                        {"questionId": "q3", "answer": "leader"},
                        {
                            "questionId": "q4",
                            "answer": (
                                "Raft isolates leader election from log replication so each part "
                                "is easier to understand and verify."
                            ),
                        },
                    ],
                    provider="openai",
                ),
            )
            await session.commit()
            assert submitted.status == "completed"
            assert submitted.correct_count == 4
            assert submitted.score == 1.0
            assert submitted.results is not None
            assert all(item.is_correct for item in submitted.results)
            assert submitted.results[3].feedback

        async with session_factory() as session:
            mastery = await MasteryService.get_workspace_mastery_summary(session, ws_id)
            by_name = {c.name: c for c in mastery.concepts}
            assert "Raft Elections" in by_name
            assert "Raft Log Replication" in by_name
            assert by_name["Raft Elections"].times_quizzed == 2
            assert by_name["Raft Elections"].times_correct == 2
            assert by_name["Raft Log Replication"].times_quizzed == 2
            assert by_name["Raft Log Replication"].times_correct == 2
            assert by_name["Raft Elections"].mastery_level == "mastered"
            assert selected_id in by_name["Raft Elections"].node_ids

        # Duplicate submit is idempotent and must not double-count mastery.
        async with session_factory() as session:
            duplicate = await QuizService.submit_quiz(
                session,
                ws_id,
                quiz_id,
                QuizSubmitRequest(
                    answers=[
                        {"questionId": "q1", "answer": "B"},
                        {"questionId": "q2", "answer": "false"},
                        {"questionId": "q3", "answer": "follower"},
                        {"questionId": "q4", "answer": "wrong"},
                    ]
                ),
            )
            await session.commit()
            assert duplicate.correct_count == 4

        async with session_factory() as session:
            concept_res = await session.execute(
                select(ConceptModel).where(
                    ConceptModel.workspace_id == ws_id,
                    func.lower(ConceptModel.name) == "raft elections",
                )
            )
            concept = concept_res.scalar_one()
            assert concept.times_quizzed == 2
            assert concept.times_correct == 2

        # Unknown question ids are rejected without completing the attempt.
        async with session_factory() as session:
            partial = await QuizService.generate_for_node(
                session,
                ws_id,
                selected_id,
                QuizGenerateRequest(node_id=selected_id, count=4, provider="mock"),
            )
            await session.flush()
            with pytest.raises(InvalidQuizSubmissionError):
                await QuizService.submit_quiz(
                    session,
                    ws_id,
                    partial.id,
                    QuizSubmitRequest(answers=[{"questionId": "q999", "answer": "x"}]),
                )
            fetched = await QuizService.get_session(session, ws_id, partial.id)
            assert fetched.status == "in_progress"


@pytest.mark.asyncio
async def test_submit_mixed_answers_and_open_ended_fallback_when_provider_errors() -> None:
    session_factory = get_session_factory()
    ws_id, _, selected_id, _ = await _seed_workspace(session_factory)

    async with session_factory() as session:
        generated = await QuizService.generate_for_node(
            session,
            ws_id,
            selected_id,
            QuizGenerateRequest(node_id=selected_id, count=4, provider="mock"),
        )
        await session.commit()
        model = await session.get(QuizSessionModel, generated.id)
        assert model is not None
        questions = model.questions_payload
        answers = []
        for question in questions:
            if question["format"] == "open_ended":
                answers.append({"questionId": question["id"], "answer": "Completely unrelated text"})
            else:
                answers.append(
                    {"questionId": question["id"], "answer": str(question["correct_answer"])}
                )

    failing_provider = AsyncMock()
    failing_provider.generate.side_effect = RuntimeError("grading offline")
    with patch("services.quiz_service.get_provider", return_value=failing_provider):
        async with session_factory() as session:
            result = await QuizService.submit_quiz(
                session,
                ws_id,
                generated.id,
                QuizSubmitRequest(answers=answers, provider="openai"),
            )
            await session.commit()
            assert result.status == "completed"
            assert result.correct_count == 3
            assert result.score == 0.75
            assert result.results is not None
            assert result.results[3].is_correct is False
            assert "missing key ideas" in (result.results[3].feedback or "")


@pytest.mark.asyncio
async def test_concurrent_duplicate_submit_applies_mastery_once() -> None:
    session_factory = get_session_factory()
    ws_id, _, selected_id, _ = await _seed_workspace(session_factory)

    async with session_factory() as session:
        generated = await QuizService.generate_for_node(
            session,
            ws_id,
            selected_id,
            QuizGenerateRequest(node_id=selected_id, count=4, provider="mock"),
        )
        await session.commit()
        quiz_id = generated.id
        model = await session.get(QuizSessionModel, quiz_id)
        assert model is not None
        questions = model.questions_payload
        answers = [
            {"questionId": question["id"], "answer": str(question["correct_answer"])}
            for question in questions
        ]

    started = asyncio.Event()
    release = asyncio.Event()

    class BlockingProvider:
        async def generate(self, *args, **kwargs):
            started.set()
            await release.wait()
            return GenerationResult(
                content='{"correct": true, "feedback": "Good."}',
                role=ChatRole.ASSISTANT,
                model_name="blocking-provider",
            )

    async def submit_once():
        async with session_factory() as session:
            result = await QuizService.submit_quiz(
                session,
                ws_id,
                quiz_id,
                QuizSubmitRequest(answers=answers, provider="openai"),
            )
            await session.commit()
            return result

    with patch("services.quiz_service.get_provider", return_value=BlockingProvider()):
        first_task = asyncio.create_task(submit_once())
        await asyncio.wait_for(started.wait(), timeout=5)
        second_task = asyncio.create_task(submit_once())
        await asyncio.sleep(0.05)
        assert not second_task.done()
        release.set()
        first, second = await asyncio.wait_for(
            asyncio.gather(first_task, second_task), timeout=10
        )

    assert first.status == "completed"
    assert second.status == "completed"
    assert first.correct_count == 4
    assert second.correct_count == 4

    async with session_factory() as session:
        mastery = await MasteryService.get_workspace_mastery_summary(session, ws_id)
        # Exactly one set of per-question increments was applied.
        assert sum(concept.times_quizzed for concept in mastery.concepts) == len(questions)
        assert sum(concept.times_correct for concept in mastery.concepts) == len(questions)


@pytest.mark.asyncio
async def test_get_session_not_found_for_foreign_workspace() -> None:
    session_factory = get_session_factory()
    ws_id, _, selected_id, _ = await _seed_workspace(session_factory)
    async with session_factory() as session:
        generated = await QuizService.generate_for_node(
            session,
            ws_id,
            selected_id,
            QuizGenerateRequest(node_id=selected_id, count=4, provider="mock"),
        )
        await session.commit()
        with pytest.raises(QuizNotFoundError):
            await QuizService.get_session(session, "ws_other", generated.id)
