from unittest.mock import AsyncMock, patch

import pytest
from ai_core import ChatRole, GenerationResult, MockProvider
from database import get_session_factory
from models.challenge import ChallengeSubmissionModel, CodeChallengeModel
from models.workspace import NodeModel, Workspace
from schemas.challenge import ChallengeGenerateRequest, ChallengeSubmissionRequest
from services.challenge_service import (
    REVIEW_UNAVAILABLE_CONFIGURED,
    REVIEW_UNAVAILABLE_FAILURE,
    ChallengeGenerationError,
    ChallengeNotFoundError,
    ChallengeProviderUnavailableError,
    ChallengeReviewParseError,
    ChallengeService,
    InvalidChallengeSourceError,
)
from services.workspace_service import WorkspaceService
from sqlalchemy import func, select


def _fake_provider(content: str) -> AsyncMock:
    provider = AsyncMock()
    provider.generate.return_value = GenerationResult(
        content=content,
        role=ChatRole.ASSISTANT,
        model_name="fake-model",
    )
    return provider


def test_generation_prompt_delimits_untrusted_source_and_requests_shape() -> None:
    prompt = ChallengeService._build_generation_prompt("Closures retain lexical scope.", "python")
    assert "BEGIN SOURCE" in prompt
    assert "END SOURCE" in prompt
    assert "Closures retain lexical scope." in prompt
    assert "python" in prompt
    assert "problemStatement" in prompt
    assert "starterCode" in prompt
    assert "strictly as data" in prompt


def test_review_prompt_delimits_learner_code_as_data() -> None:
    prompt = ChallengeService._build_review_prompt(
        "Implement factorial.",
        "def factorial(n):\n    pass",
        "python",
        "def factorial(n):\n    return 1",
    )
    assert "BEGIN LEARNER CODE" in prompt
    assert "END LEARNER CODE" in prompt
    assert "def factorial(n):\n    return 1" in prompt
    assert "whatIsRight" in prompt
    assert "whatIsWrong" in prompt
    assert "nextSteps" in prompt
    assert "untrusted data" in prompt


def test_draft_parser_strips_fences_and_normalizes_language() -> None:
    raw = """```json
    {
      "problemStatement": " Write a function that adds two numbers. ",
      "starterCode": "def add(a, b):\\n    pass",
      "language": "py"
    }
    ```"""
    draft = ChallengeService._parse_draft(raw, None)
    assert draft.problem_statement == "Write a function that adds two numbers."
    assert draft.starter_code == "def add(a, b):\n    pass"
    assert draft.language == "python"


def test_draft_parser_uses_requested_language() -> None:
    raw = '{"problemStatement": "Reverse a string.", "starterCode": "", "language": "python"}'
    draft = ChallengeService._parse_draft(raw, "javascript")
    assert draft.language == "javascript"


def test_draft_parser_falls_back_for_unknown_language() -> None:
    raw = '{"problemStatement": "Reverse a string.", "starterCode": "", "language": "cobol"}'
    draft = ChallengeService._parse_draft(raw, None)
    assert draft.language == "python"


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "{}",
        '{"problemStatement": "   ", "starterCode": ""}',
        '{"problemStatement": 42, "starterCode": ""}',
    ],
)
def test_draft_parser_rejects_unusable_output(raw: str) -> None:
    with pytest.raises(ChallengeGenerationError):
        ChallengeService._parse_draft(raw, None)


def test_review_parser_accepts_schema_and_normalizes_items() -> None:
    raw = """```json
    {
      "summary": "Good start.",
      "whatIsRight": "Handles the base case.",
      "whatIsWrong": ["Does not validate input."],
      "nextSteps": "Add input validation."
    }
    ```"""
    review = ChallengeService._parse_review(raw)
    assert review.summary == "Good start."
    assert review.what_is_right == ["Handles the base case."]
    assert review.what_is_wrong == ["Does not validate input."]
    assert review.next_steps == ["Add input validation."]


@pytest.mark.parametrize(
    "raw",
    ["not json", "{}", '{"summary": "   "}', '{"summary": "x", "whatIsRight": 4}'],
)
def test_review_parser_rejects_unusable_output(raw: str) -> None:
    with pytest.raises(ChallengeReviewParseError):
        ChallengeService._parse_review(raw)


async def _seed_workspace() -> tuple[str, str, str, str]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        ws = Workspace(name="Challenge Test WS", owner_id="usr_default_admin")
        session.add(ws)
        await session.flush()
        source = NodeModel(
            workspace_id=ws.id,
            role="assistant",
            content="Python closures capture variables from their enclosing lexical scope.",
        )
        user_node = NodeModel(
            workspace_id=ws.id,
            role="user",
            content="Explain Python closures.",
        )
        blank_node = NodeModel(workspace_id=ws.id, role="assistant", content="   ")
        existing_challenge_node = NodeModel(
            workspace_id=ws.id,
            role="assistant",
            content="Existing challenge",
            metadata_payload={"nodeType": "challenge", "challengeId": "chal_existing"},
        )
        session.add_all([source, user_node, blank_node, existing_challenge_node])
        await session.commit()
        return ws.id, source.id, user_node.id, blank_node.id


@pytest.mark.asyncio
async def test_generation_and_submission_lifecycle() -> None:
    session_factory = get_session_factory()
    ws_id, source_id, user_id, blank_id = await _seed_workspace()

    # Invalid sources fail before any provider call.
    async with session_factory() as session:
        with pytest.raises(InvalidChallengeSourceError):
            await ChallengeService.generate_for_node(
                session, ws_id, user_id, ChallengeGenerateRequest()
            )
        with pytest.raises(InvalidChallengeSourceError):
            await ChallengeService.generate_for_node(
                session, ws_id, blank_id, ChallengeGenerateRequest()
            )
        with pytest.raises(ChallengeNotFoundError):
            await ChallengeService.generate_for_node(
                session, ws_id, "node_missing", ChallengeGenerateRequest()
            )
        # Mark source temporarily as a challenge node to reject chaining.
        source_node = (
            await session.execute(select(NodeModel).where(NodeModel.id == source_id))
        ).scalar_one()
        source_node.metadata_payload = {"nodeType": "challenge", "challengeId": "chal_x"}
        await session.flush()
        with pytest.raises(InvalidChallengeSourceError):
            await ChallengeService.generate_for_node(
                session, ws_id, source_id, ChallengeGenerateRequest()
            )
        source_node.metadata_payload = {}
        await session.commit()

    # Unconfigured provider and silent MockProvider fallback both fail honestly.
    async with session_factory() as session:
        with pytest.raises(ChallengeProviderUnavailableError):
            await ChallengeService.generate_for_node(
                session,
                ws_id,
                source_id,
                ChallengeGenerateRequest(provider="mock"),
            )
    with patch("services.challenge_service.get_provider", return_value=MockProvider()):
        async with session_factory() as session:
            with pytest.raises(ChallengeProviderUnavailableError):
                await ChallengeService.generate_for_node(
                    session,
                    ws_id,
                    source_id,
                    ChallengeGenerateRequest(provider="openai", api_key="sk-generated-secret"),
                )

    fake_provider = _fake_provider(
        """```json
        {
          "problemStatement": "Write a closure factory that counts calls.",
          "starterCode": "def make_counter():\\n    pass",
          "language": "javascript"
        }
        ```"""
    )
    with patch("services.challenge_service.get_provider", return_value=fake_provider):
        async with session_factory() as session:
            challenge = await ChallengeService.generate_for_node(
                session,
                ws_id,
                source_id,
                ChallengeGenerateRequest(
                    language="javascript",
                    provider="openai",
                    model="gpt-test",
                    api_key="sk-generated-secret",
                ),
            )
            await session.commit()

    assert challenge.workspace_id == ws_id
    assert challenge.source_node_id == source_id
    assert challenge.problem_statement.startswith("Write a closure factory")
    assert challenge.starter_code == "def make_counter():\n    pass"
    assert challenge.language == "javascript"
    assert challenge.latest_submission is None
    assert fake_provider.generate.await_count == 1

    async with session_factory() as session:
        node = (
            await session.execute(select(NodeModel).where(NodeModel.id == challenge.node_id))
        ).scalar_one()
        assert node.parent_id == source_id
        assert node.role == "assistant"
        assert node.content == challenge.problem_statement
        assert node.metadata_payload["nodeType"] == "challenge"
        assert node.metadata_payload["challengeId"] == challenge.id
        assert node.metadata_payload["language"] == "javascript"
        stored_challenge = (
            await session.execute(
                select(CodeChallengeModel).where(CodeChallengeModel.id == challenge.id)
            )
        ).scalar_one()
        assert stored_challenge.node_id == node.id

    review_provider = _fake_provider(
        """{
          "summary": "You built a closure correctly.",
          "whatIsRight": ["Returns an inner function."],
          "whatIsWrong": ["Counter never increments."],
          "nextSteps": ["Use a nonlocal counter variable."]
        }"""
    )
    with patch("services.challenge_service.get_provider", return_value=review_provider):
        async with session_factory() as session:
            submission = await ChallengeService.submit_code(
                session,
                ws_id,
                challenge.id,
                ChallengeSubmissionRequest(
                    code="def make_counter():\n    return lambda: 0",
                    provider="openai",
                    model="gpt-test",
                    api_key="sk-review-secret",
                ),
            )
            await session.commit()

    assert submission.challenge_id == challenge.id
    assert submission.review_status == "completed"
    assert submission.review is not None
    assert submission.review.summary == "You built a closure correctly."
    assert submission.review.what_is_right == ["Returns an inner function."]
    assert submission.review.what_is_wrong == ["Counter never increments."]
    assert submission.review.next_steps == ["Use a nonlocal counter variable."]
    assert submission.review_error is None
    assert review_provider.generate.await_count == 1

    # Persisted submission is returned as latest by the read path.
    async with session_factory() as session:
        loaded = await ChallengeService.get_challenge(session, ws_id, challenge.id)
    assert loaded.latest_submission is not None
    assert loaded.latest_submission.id == submission.id
    assert loaded.latest_submission.review is not None

    # Unconfigured review persists the code with an honest unavailable state.
    async with session_factory() as session:
        unavailable = await ChallengeService.submit_code(
            session,
            ws_id,
            challenge.id,
            ChallengeSubmissionRequest(
                code="def make_counter():\n    count = 0\n    def inner(): ...",
                provider="mock",
            ),
        )
        await session.commit()
    assert unavailable.review_status == "unavailable"
    assert unavailable.review is None
    assert unavailable.review_error == REVIEW_UNAVAILABLE_CONFIGURED
    assert "count = 0" in unavailable.code

    async with session_factory() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(ChallengeSubmissionModel)
                .where(ChallengeSubmissionModel.challenge_id == challenge.id)
            )
        ).scalar_one()
    assert count == 2


@pytest.mark.asyncio
async def test_submission_provider_failure_and_mock_fallback_stay_honest() -> None:
    session_factory = get_session_factory()
    ws_id, source_id, _, _ = await _seed_workspace()

    fake_generation = _fake_provider(
        '{"problemStatement": "Reverse a string.", "starterCode": "def rev(s): pass", '
        '"language": "python"}'
    )
    with patch("services.challenge_service.get_provider", return_value=fake_generation):
        async with session_factory() as session:
            challenge = await ChallengeService.generate_for_node(
                session,
                ws_id,
                source_id,
                ChallengeGenerateRequest(provider="openai", api_key="sk-test-key"),
            )
            await session.commit()

    failing_provider = AsyncMock()
    failing_provider.generate.side_effect = RuntimeError("upstream failed with sk-review-secret")
    with patch("services.challenge_service.get_provider", return_value=failing_provider):
        async with session_factory() as session:
            failed = await ChallengeService.submit_code(
                session,
                ws_id,
                challenge.id,
                ChallengeSubmissionRequest(
                    code="print('hello')",
                    provider="openai",
                    api_key="sk-review-secret",
                ),
            )
            await session.commit()
    assert failed.review_status == "unavailable"
    assert failed.review is None
    assert failed.review_error == REVIEW_UNAVAILABLE_FAILURE
    assert "sk-review-secret" not in (failed.review_error or "")
    assert failed.code == "print('hello')"

    malformed_provider = _fake_provider("this is not json")
    with patch("services.challenge_service.get_provider", return_value=malformed_provider):
        async with session_factory() as session:
            malformed = await ChallengeService.submit_code(
                session,
                ws_id,
                challenge.id,
                ChallengeSubmissionRequest(
                    code="print('hello')",
                    provider="openai",
                    api_key="sk-test-key",
                ),
            )
            await session.commit()
    assert malformed.review_status == "unavailable"
    assert malformed.review_error == REVIEW_UNAVAILABLE_FAILURE

    with patch("services.challenge_service.get_provider", return_value=MockProvider()):
        async with session_factory() as session:
            mocked = await ChallengeService.submit_code(
                session,
                ws_id,
                challenge.id,
                ChallengeSubmissionRequest(
                    code="print('mock fallback')",
                    provider="openai",
                    api_key="sk-test-key",
                ),
            )
            await session.commit()
    assert mocked.review_status == "unavailable"
    assert mocked.review is None
    assert mocked.review_error == REVIEW_UNAVAILABLE_CONFIGURED


@pytest.mark.asyncio
async def test_generation_provider_failure_surfaces_502_class_error() -> None:
    session_factory = get_session_factory()
    ws_id, source_id, _, _ = await _seed_workspace()
    failing_provider = AsyncMock()
    failing_provider.generate.side_effect = RuntimeError("upstream down")
    with patch("services.challenge_service.get_provider", return_value=failing_provider):
        async with session_factory() as session:
            with pytest.raises(ChallengeGenerationError):
                await ChallengeService.generate_for_node(
                    session,
                    ws_id,
                    source_id,
                    ChallengeGenerateRequest(provider="openai", api_key="sk-test-key"),
                )


@pytest.mark.asyncio
async def test_deleting_source_branch_cascades_challenge_and_submissions() -> None:
    session_factory = get_session_factory()
    ws_id, source_id, _, _ = await _seed_workspace()
    fake_provider = _fake_provider(
        '{"problemStatement": "Write a sum function.", "starterCode": "", "language": "python"}'
    )
    with patch("services.challenge_service.get_provider", return_value=fake_provider):
        async with session_factory() as session:
            challenge = await ChallengeService.generate_for_node(
                session,
                ws_id,
                source_id,
                ChallengeGenerateRequest(provider="openai", api_key="sk-test-key"),
            )
            await session.commit()

    review_provider = _fake_provider(
        '{"summary": "Good.", "whatIsRight": [], "whatIsWrong": [], "nextSteps": []}'
    )
    with patch("services.challenge_service.get_provider", return_value=review_provider):
        async with session_factory() as session:
            await ChallengeService.submit_code(
                session,
                ws_id,
                challenge.id,
                ChallengeSubmissionRequest(
                    code="def sum(a, b): return a + b",
                    provider="openai",
                    api_key="sk-test-key",
                ),
            )
            await session.commit()

    async with session_factory() as session:
        deleted = await WorkspaceService.delete_branch(session, ws_id, source_id)
        await session.commit()
        assert deleted is True

    async with session_factory() as session:
        challenges = (
            await session.execute(
                select(func.count())
                .select_from(CodeChallengeModel)
                .where(CodeChallengeModel.workspace_id == ws_id)
            )
        ).scalar_one()
        submissions = (
            await session.execute(
                select(func.count())
                .select_from(ChallengeSubmissionModel)
                .where(ChallengeSubmissionModel.challenge_id == challenge.id)
            )
        ).scalar_one()
        assert challenges == 0
        assert submissions == 0
