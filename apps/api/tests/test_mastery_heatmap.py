from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from main import app
from services.mastery_service import (
    build_workspace_heatmap_entries,
    compute_exploration_depth,
    compute_heat_score,
    recency_factor,
    spaced_repetition_signal,
)


async def _create_workspace(client: AsyncClient, name: str) -> str:
    resp = await client.post("/api/v1/workspaces", json={"name": name})
    assert resp.status_code == 201
    return str(resp.json()["id"])


async def _add_node(
    client: AsyncClient,
    workspace_id: str,
    role: str,
    content: str,
    parent_id: str | None = None,
) -> str:
    payload: dict[str, object] = {"role": role, "content": content}
    if parent_id is not None:
        payload["parentId"] = parent_id
    resp = await client.post(f"/api/v1/workspaces/{workspace_id}/nodes", json=payload)
    assert resp.status_code == 201
    return str(resp.json()["id"])


async def _add_chain(
    client: AsyncClient,
    workspace_id: str,
    question_count: int,
    prefix: str,
) -> list[str]:
    """Create a root user question followed by assistant replies and follow-up questions."""
    ids: list[str] = []
    parent_id: str | None = None
    for index in range(question_count):
        user_id = await _add_node(
            client,
            workspace_id,
            "user",
            f"{prefix} question {index + 1}",
            parent_id,
        )
        ids.append(user_id)
        parent_id = user_id
        assistant_id = await _add_node(
            client,
            workspace_id,
            "assistant",
            f"{prefix} answer {index + 1}",
            parent_id,
        )
        ids.append(assistant_id)
        parent_id = assistant_id
    return ids


@pytest.mark.asyncio
async def test_heatmap_cold_surface_defaults_and_legend() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id = await _create_workspace(client, "Heatmap Cold Defaults")
        root_id = await _add_node(client, workspace_id, "user", "What is an event loop?")
        answer_id = await _add_node(
            client, workspace_id, "assistant", "It schedules coroutines.", root_id
        )

        resp = await client.get(f"/api/v1/workspaces/{workspace_id}/mastery/heatmap")
        assert resp.status_code == 200
        data = resp.json()

        assert data["workspaceId"] == workspace_id
        assert data["stalenessDays"] == 14
        assert set(data["nodes"].keys()) == {root_id, answer_id}

        root = data["nodes"][root_id]
        assert root["temperature"] == "cold"
        assert root["depth"] == "surface"
        assert 0.0 <= root["heatScore"] < 0.25
        assert root["questionsAsked"] == 1
        assert root["branchCount"] == 0
        assert root["conceptIds"] == []
        assert root["conceptNames"] == []
        assert root["quizCompleted"] is False
        assert root["quizAccuracy"] is None
        assert root["spacedRepetitionPresent"] is False
        assert root["spacedRepetitionPassed"] is False
        assert root["depthSignals"] == ["1 question in lineage"]
        assert "Cold" in root["heatRationale"]

        # Assistant node inherits the user question from its lineage and degrades safely.
        answer = data["nodes"][answer_id]
        assert answer["temperature"] == "cold"
        assert answer["depth"] == "surface"
        assert answer["questionsAsked"] == 1

        legend = data["legend"]
        assert [band["temperature"] for band in legend["scale"]] == [
            "cold",
            "cool",
            "warm",
            "hot",
        ]
        assert [level["depth"] for level in legend["depthLevels"]] == [
            "surface",
            "moderate",
            "deep",
            "mastered",
        ]
        thresholds = legend["thresholds"]
        assert thresholds["coldMax"] == 0.25
        assert thresholds["coolMax"] == 0.5
        assert thresholds["warmMax"] == 0.7
        assert thresholds["deepMinQuestions"] == 5
        assert thresholds["deepMinBranches"] == 3


@pytest.mark.asyncio
async def test_heatmap_derives_all_temperatures_and_depth_thresholds() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id = await _create_workspace(client, "Heatmap Full Scale")

        # Cold / surface: one question, no linked concepts or branches.
        cold_ids = await _add_chain(client, workspace_id, 1, "cold")

        # Cool / moderate: three questions in lineage, no concepts yet.
        moderate_ids = await _add_chain(client, workspace_id, 3, "moderate")
        moderate_leaf = moderate_ids[-1]

        # Warm / deep: quiz completed on a linked concept with three questions.
        warm_ids = await _add_chain(client, workspace_id, 3, "warm")
        warm_leaf = warm_ids[-1]
        warm_concept = await client.post(
            f"/api/v1/workspaces/{workspace_id}/concepts",
            json={
                "name": "Vector Embeddings",
                "masteryLevel": "quizzed",
                "confidenceScore": 1.0,
                "timesQuizzed": 1,
                "timesCorrect": 1,
                "nodeIds": [warm_leaf],
            },
        )
        assert warm_concept.status_code == 201

        # Hot / mastered: three questions, two branch children, quiz + spaced repetition.
        mastered_ids = await _add_chain(client, workspace_id, 3, "mastered")
        mastered_leaf = mastered_ids[-1]
        branch_a = await _add_node(
            client, workspace_id, "user", "Branch A follow-up", mastered_leaf
        )
        branch_b = await _add_node(
            client, workspace_id, "user", "Branch B follow-up", mastered_leaf
        )
        reviewed_at = datetime.now(timezone.utc).isoformat()
        mastered_concept = await client.post(
            f"/api/v1/workspaces/{workspace_id}/concepts",
            json={
                "name": "Event Loops & Task Schedulers",
                "masteryLevel": "mastered",
                "confidenceScore": 1.0,
                "timesQuizzed": 2,
                "timesCorrect": 2,
                "nodeIds": [mastered_leaf],
                "metadata": {
                    "spacedRepetition": {
                        "passed": True,
                        "lastRating": "easy",
                        "reviewedAt": reviewed_at,
                    }
                },
            },
        )
        assert mastered_concept.status_code == 201

        resp = await client.get(f"/api/v1/workspaces/{workspace_id}/mastery/heatmap")
        assert resp.status_code == 200
        nodes = resp.json()["nodes"]

        cold = nodes[cold_ids[-1]]
        assert cold["temperature"] == "cold"
        assert cold["depth"] == "surface"
        assert cold["heatScore"] < 0.25

        moderate = nodes[moderate_leaf]
        assert moderate["questionsAsked"] == 3
        assert moderate["temperature"] == "cool"
        assert moderate["depth"] == "moderate"
        assert any("3 questions" in signal for signal in moderate["depthSignals"])

        warm = nodes[warm_leaf]
        assert warm["questionsAsked"] == 3
        assert warm["temperature"] == "warm"
        assert warm["depth"] == "deep"
        assert warm["quizCompleted"] is True
        assert warm["quizAccuracy"] == 1.0
        assert warm["conceptNames"] == ["Vector Embeddings"]
        assert warm["spacedRepetitionPresent"] is False
        assert any("quiz completed" in signal for signal in warm["depthSignals"])

        mastered = nodes[mastered_leaf]
        assert mastered["questionsAsked"] == 3
        assert mastered["branchCount"] == 2
        assert mastered["temperature"] == "hot"
        assert mastered["depth"] == "mastered"
        assert mastered["quizCompleted"] is True
        assert mastered["quizAccuracy"] == 1.0
        assert mastered["spacedRepetitionPresent"] is True
        assert mastered["spacedRepetitionPassed"] is True
        assert "spaced repetition passed" in mastered["depthSignals"]
        assert mastered["heatScore"] >= 0.7

        # Branch children form a split in their parent's subtree.
        for branch_id in (branch_a, branch_b):
            branch_entry = nodes[branch_id]
            assert branch_entry["questionsAsked"] == 4
            assert branch_entry["depth"] == "moderate"


@pytest.mark.asyncio
async def test_spaced_repetition_metadata_is_optional_and_upgrades_depth() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        workspace_id = await _create_workspace(client, "Heatmap SR Upgrade")
        chain = await _add_chain(client, workspace_id, 3, "sr")
        leaf = chain[-1]
        concept_resp = await client.post(
            f"/api/v1/workspaces/{workspace_id}/concepts",
            json={
                "name": "Asyncio High-Level APIs",
                "masteryLevel": "mastered",
                "confidenceScore": 1.0,
                "timesQuizzed": 2,
                "timesCorrect": 2,
                "nodeIds": [leaf],
            },
        )
        assert concept_resp.status_code == 201
        concept_id = concept_resp.json()["id"]

        before = await client.get(f"/api/v1/workspaces/{workspace_id}/mastery/heatmap")
        assert before.status_code == 200
        before_entry = before.json()["nodes"][leaf]
        assert before_entry["depth"] == "deep"
        assert before_entry["spacedRepetitionPresent"] is False
        assert before_entry["spacedRepetitionPassed"] is False

        patch_resp = await client.patch(
            f"/api/v1/workspaces/{workspace_id}/concepts/{concept_id}",
            json={
                "metadata": {
                    "spacedRepetition": {
                        "passed": True,
                        "lastRating": "good",
                    }
                }
            },
        )
        assert patch_resp.status_code == 200

        after = await client.get(f"/api/v1/workspaces/{workspace_id}/mastery/heatmap")
        assert after.status_code == 200
        after_entry = after.json()["nodes"][leaf]
        assert after_entry["depth"] == "mastered"
        assert after_entry["spacedRepetitionPresent"] is True
        assert after_entry["spacedRepetitionPassed"] is True
        assert after_entry["temperature"] == "hot"


@pytest.mark.asyncio
async def test_heatmap_unknown_workspace_404() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/workspaces/ws_missing_heatmap/mastery/heatmap")
        assert resp.status_code == 404


def test_depth_and_recency_pure_helpers() -> None:
    # Documented thresholds.
    assert compute_exploration_depth(2, 0, False, False) == "surface"
    assert compute_exploration_depth(3, 0, False, False) == "moderate"
    assert compute_exploration_depth(0, 2, False, False) == "moderate"
    assert compute_exploration_depth(5, 0, False, False) == "deep"
    assert compute_exploration_depth(0, 3, False, False) == "deep"
    assert compute_exploration_depth(1, 0, True, False) == "deep"
    assert compute_exploration_depth(1, 0, True, True) == "mastered"
    assert compute_exploration_depth(1, 0, False, True) == "surface"

    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert recency_factor(now - timedelta(days=1), now) == 1.0
    assert recency_factor(now - timedelta(days=10), now) == 0.9
    assert recency_factor(now - timedelta(days=30), now) == 0.6
    assert recency_factor(None, now) == 0.85

    fresh = compute_heat_score(
        questions_asked=5,
        branch_count=2,
        mastery_component=1.0,
        quiz_completed=True,
        quiz_accuracy=1.0,
        spaced_repetition_present=True,
        spaced_repetition_passed=True,
        recency=1.0,
    )
    stale = compute_heat_score(
        questions_asked=5,
        branch_count=2,
        mastery_component=1.0,
        quiz_completed=True,
        quiz_accuracy=1.0,
        spaced_repetition_present=True,
        spaced_repetition_passed=True,
        recency=recency_factor(now - timedelta(days=30), now),
    )
    assert fresh == 1.0
    assert stale < fresh
    assert stale < 0.7

    # Missing/malformed SR metadata degrades safely.
    assert spaced_repetition_signal(None) == (False, False, None)
    assert spaced_repetition_signal({"spacedRepetition": "invalid"}) == (False, False, None)
    present, passed, _ = spaced_repetition_signal(
        {"spaced_repetition": {"lastRating": 4, "reviewedAt": "2026-12-01T00:00:00Z"}}
    )
    assert present is True and passed is True


def test_build_workspace_heatmap_handles_deep_thread_chain() -> None:
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    nodes = [
        SimpleNamespace(
            id=f"node_{index}",
            parent_id=f"node_{index - 1}" if index > 0 else None,
            role="user" if index % 2 == 0 else "assistant",
            created_at=now,
            updated_at=now,
        )
        for index in range(1200)
    ]

    entries = build_workspace_heatmap_entries(nodes, [], now=now, staleness_days=14)

    assert len(entries) == 1200
    assert entries["node_0"].questions_asked == 1
    assert entries["node_1199"].questions_asked == 600
    assert entries["node_1199"].branch_count == 0
    assert entries["node_1199"].depth == "deep"
