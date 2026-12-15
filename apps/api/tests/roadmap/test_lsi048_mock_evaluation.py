"""Deterministic MOCK LSI-048 gate: five metrics + integrated journey.

Every scenario is hermetic: scripted providers, mock HTTP/search transports, and
the isolated test database only. No live provider credentials, network calls, or
API spend are used. The committed evidence artifact is generated from the same
scenario checks via ``python -m evaluation.mock_gate``.
"""

import asyncio
import contextlib
import io
import json
import os
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
from ai_core import StreamChunk
from ai_core.base import GenerationResult, ModelConfig, ToolCall
from evaluation.mock_gate import (
    SYNTHETIC_REDACTION_PROBE,
    assert_scenario_passed,
    render_evidence,
)
from evaluation.redact import REDACTED, redact_json
from evaluation.redact import main as redact_main
from services.roadmap.job_repository import JobRepository


def test_grounding_metric_records_only_mock_sources_and_drops_fabricated_refs(
    small_candidate, sources
):
    from schemas.curriculum import ResourceData
    from services.roadmap.coverage import resource_grounding_issues
    from services.roadmap.grounding_repair import repair_topic_batch_grounding
    from services.roadmap.prompts import TeachingResourceData, TopicBatch, TopicDetail

    recorded = sorted(source.id for source in sources if source.status in {"inspected", "grounded"})
    referenced = sorted({resource.source_id for resource in small_candidate.resources})
    issues = resource_grounding_issues(small_candidate, sources)

    fabricated = small_candidate.model_copy(deep=True)
    fabricated.resources.append(
        ResourceData(
            topic_id="t1",
            source_id="s_fabricated",
            order=2,
            rationale="Fabricated reference should be rejected.",
            evidence_excerpt=(
                "Invented instructional passage absent from recorded mock sources. " * 2
            ),
            objective_index=0,
        )
    )
    fabricated_rejected = bool(resource_grounding_issues(fabricated, sources))

    def detail(topic_id: str) -> TopicDetail:
        return TopicDetail(
            id=topic_id,
            brief="Purpose of the topic in one clear paragraph.",
            objectives=["Recognize the core idea.", "Apply it to a worked example."],
            exercise="Practice building a small example end to end.",
            format="concepts",
            estimate_minutes=30,
        )

    def resource(topic_id: str, source_id: str) -> TeachingResourceData:
        return TeachingResourceData(
            topic_id=topic_id,
            source_id=source_id,
            order=0,
            rationale="This source teaches the objective in recorded evidence.",
            evidence_excerpt="e" * 120,
            objective_index=0,
        )

    batch = TopicBatch(
        topics=[detail("t1"), detail("t2"), detail("invented_topic")],
        resources=[
            resource("t1", "s1"),
            resource("t2", "s2"),
            resource("t1", "s_fabricated"),
        ],
    )
    dropped, accepted = repair_topic_batch_grounding(batch, ["t1", "t2"], set(recorded))
    repair_ok = (
        dropped == 2
        and accepted
        and {topic.id for topic in batch.topics} == {"t1", "t2"}
        and all(item.source_id in recorded for item in batch.resources)
    )

    checks = {
        "recorded_sources_only": set(referenced) <= set(recorded),
        "excerpts_match_recorded_evidence": issues == [],
        "fabricated_reference_rejected": fabricated_rejected,
        "grounding_repair_drops_invented": repair_ok,
    }
    record = assert_scenario_passed(
        "grounding",
        checks,
        {
            "recorded_sources": recorded,
            "referenced_sources": referenced,
            "resource_count": len(small_candidate.resources),
            "grounding_issues": issues,
            "fabricated_reference_rejected": fabricated_rejected,
            "grounding_repair_dropped": dropped,
            "grounding_repair_accepted": accepted,
        },
    )
    assert record["verdict"] == "PASS"


def test_coverage_metric_marks_expected_subtopics_and_rejects_invented_or_missing(
    small_candidate,
):
    from schemas.roadmap_job import CoverageTopic
    from services.roadmap.coverage import coverage_issues, select_core

    expected = sorted(item.id for item in small_candidate.items if item.kind == "topic")
    active = sorted(
        item.id
        for item in small_candidate.items
        if item.kind == "topic" and item.participation == "active"
    )
    inventory = [
        CoverageTopic(id=item.id, title=item.title, area="Drawing", source_ids=["s1"])
        for item in small_candidate.items
        if item.kind == "topic"
    ]
    issues = coverage_issues(small_candidate, inventory)

    missing = small_candidate.model_copy(deep=True)
    next(item for item in missing.items if item.id == "t3").participation = "archived"
    missing_issues = coverage_issues(missing, inventory)
    missing_reported = any(
        "MISSING_COVERAGE" in issue and "t3" in issue for issue in missing_issues
    )

    invented_rejected = False
    try:
        select_core(small_candidate, ["invented"], "Outcome", [])
    except ValueError:
        invented_rejected = True

    checks = {
        "all_expected_subtopics_active": active == expected,
        "coverage_issues_empty": issues == [],
        "missing_topic_reported": missing_reported,
        "invented_topic_rejected": invented_rejected,
    }
    record = assert_scenario_passed(
        "coverage",
        checks,
        {
            "expected_subtopics": expected,
            "active_topics": active,
            "coverage_issues": issues,
            "missing_topic_reported": missing_reported,
            "invented_topic_rejected": invented_rejected,
        },
    )
    assert record["verdict"] == "PASS"


async def test_clarification_metric_changes_output_and_rejects_stale_or_duplicate_answers(
    auth_client, worker, worker_job, scripted_executor, small_profile
):
    from database import get_session_factory
    from schemas.curriculum import LearningProfile
    from schemas.roadmap_job import ClarificationQuestion, JobCheckpoint, StageResult

    async def read_job(job_id: str):
        async with get_session_factory()() as session:
            return await JobRepository(session).read(job_id, worker_job.owner_id)

    def profile_for(answer: str) -> LearningProfile:
        return LearningProfile.model_validate(
            {
                **small_profile.model_dump(),
                "assumptions": [f"Clarification answer: {answer}"],
            }
        )

    question = ClarificationQuestion(
        id="outcome",
        text="Which practical outcome?",
        suggestions=["Still life", "Portrait"],
    )

    scripted_executor.results["understand"] = StageResult(
        checkpoint=JobCheckpoint(),
        question=question,
        summary="An outcome answer is needed",
    )
    assert await worker.run_once("clarification-worker")
    awaiting = (await auth_client.get(f"/api/v1/roadmap/jobs/{worker_job.id}")).json()
    question_queued = (
        awaiting["status"] == "awaiting_input"
        and awaiting["question"] is not None
        and awaiting["question"]["id"] == "outcome"
    )

    stale = await auth_client.post(
        f"/api/v1/roadmap/jobs/{worker_job.id}/answers",
        json={"questionId": "stale-question", "answer": "Ignored"},
    )
    after_stale = await read_job(worker_job.id)
    stale_rejected = (
        stale.status_code == 409
        and stale.json()["error"]["code"] == "QUESTION_MISMATCH"
        and after_stale.status == "awaiting_input"
        and after_stale.question is not None
        and after_stale.question.id == "outcome"
        and after_stale.checkpoint.clarification_answers == []
    )

    answered = await auth_client.post(
        f"/api/v1/roadmap/jobs/{worker_job.id}/answers",
        json={"questionId": "outcome", "answer": "Still life"},
    )
    after_answer = await read_job(worker_job.id)
    answer_recorded = (
        answered.status_code == 200
        and answered.json()["status"] == "queued"
        and after_answer.status == "queued"
        and after_answer.question is None
        and after_answer.checkpoint.clarification_answers == ["Still life"]
        and after_answer.checkpoint.clarification_context[-1].question_id == "outcome"
        and after_answer.checkpoint.clarification_context[-1].answer == "Still life"
    )

    duplicate = await auth_client.post(
        f"/api/v1/roadmap/jobs/{worker_job.id}/answers",
        json={"questionId": "outcome", "answer": "Still life again"},
    )
    after_duplicate = await read_job(worker_job.id)
    duplicate_rejected = (
        duplicate.status_code == 409
        and duplicate.json()["error"]["code"] == "QUESTION_MISMATCH"
        and after_duplicate.status == "queued"
        and after_duplicate.checkpoint.clarification_answers == ["Still life"]
    )

    scripted_executor.results["understand"] = StageResult(
        checkpoint=JobCheckpoint(profile=profile_for("Still life")),
        summary="Goal understood",
    )
    assert await worker.run_once("clarification-worker")
    profile_a = (await read_job(worker_job.id)).checkpoint.profile
    assert (await auth_client.post(f"/api/v1/roadmap/jobs/{worker_job.id}/cancel")).status_code == 200

    request = small_profile.model_dump(mode="json", by_alias=True)
    request = {key: request[key] for key in ("prompt", "level", "duration", "hoursPerWeek")}
    created = await auth_client.post(
        "/api/v1/roadmap/jobs",
        json=request,
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert created.status_code == 202
    job_b = created.json()["id"]
    assert (await auth_client.post(f"/api/v1/roadmap/jobs/{job_b}/start")).status_code == 200

    scripted_executor.results["understand"] = StageResult(
        checkpoint=JobCheckpoint(),
        question=question,
        summary="An outcome answer is needed",
    )
    assert await worker.run_once("clarification-worker")
    waiting_b = (await auth_client.get(f"/api/v1/roadmap/jobs/{job_b}")).json()
    assert waiting_b["status"] == "awaiting_input"
    assert (
        await auth_client.post(
            f"/api/v1/roadmap/jobs/{job_b}/answers",
            json={"questionId": "outcome", "answer": "Portrait"},
        )
    ).status_code == 200
    scripted_executor.results["understand"] = StageResult(
        checkpoint=JobCheckpoint(profile=profile_for("Portrait")),
        summary="Goal understood",
    )
    assert await worker.run_once("clarification-worker")
    profile_b = (await read_job(job_b)).checkpoint.profile

    different_answers_change_output = (
        profile_a is not None
        and profile_b is not None
        and "Clarification answer: Still life" in profile_a.assumptions
        and "Clarification answer: Portrait" in profile_b.assumptions
        and profile_a.model_dump() != profile_b.model_dump()
    )

    checks = {
        "question_queued_for_input": question_queued,
        "answer_requeues_job": answer_recorded,
        "stale_question_answer_rejected": stale_rejected,
        "duplicate_answer_rejected": duplicate_rejected,
        "different_answers_change_output": different_answers_change_output,
    }
    record = assert_scenario_passed(
        "clarification",
        checks,
        {
            "question_status": awaiting["status"],
            "answer_status_after_post": answered.json()["status"],
            "stale_answer_status": stale.status_code,
            "duplicate_answer_status": duplicate.status_code,
            "answer_rejection_code": duplicate.json()["error"]["code"],
            "answer_changed_profile": different_answers_change_output,
        },
    )
    assert record["verdict"] == "PASS"


async def test_cancellation_metric_stops_publication_and_fences_stale_execution(
    auth_client, worker, worker_job, scripted_executor, clock
):
    from database import get_session_factory
    from models.workspace import Workspace
    from schemas.curriculum import RoadmapRequest
    from schemas.roadmap_job import JobCheckpoint, StageResult
    from services.roadmap.job_repository import StaleLeaseError
    from services.roadmap.publication import PublicationService
    from sqlalchemy import func, select

    scripted_executor.block_stage = "understand"
    running = asyncio.create_task(worker.run_once("late-result-worker"))
    await asyncio.wait_for(scripted_executor.started.wait(), 2)
    cancel_response = await auth_client.post(f"/api/v1/roadmap/jobs/{worker_job.id}/cancel")
    scripted_executor.release.set()
    await asyncio.wait_for(running, 2)
    final = (await auth_client.get(f"/api/v1/roadmap/jobs/{worker_job.id}")).json()

    async with get_session_factory()() as session:
        saved = await JobRepository(session, clock=clock.now).read(
            worker_job.id, worker_job.owner_id
        )
        workspaces = await session.scalar(
            select(func.count())
            .select_from(Workspace)
            .where(Workspace.owner_id == worker_job.owner_id)
        )

    cancel_stops_publication = (
        cancel_response.status_code == 200
        and final["status"] == "canceled"
        and final["result"] is None
        and workspaces == 0
    )
    late_result_discarded = (
        saved.status == "canceled" and saved.checkpoint.completed_stages == []
    )

    async with get_session_factory()() as session:
        repo = JobRepository(session, clock=clock.now)
        created = await repo.create(
            worker_job.owner_id,
            RoadmapRequest(prompt="Learn practical drawing beyond a stale fence"),
            str(uuid.uuid4()),
        )
        await repo.start(created.id, worker_job.owner_id)
        await session.commit()
        first = await repo.claim("old-worker", clock.now())
        assert first is not None
        clock.advance(seconds=61)
        second = await repo.claim("new-worker", clock.now())
        assert second is not None and second.fence > first.fence
        await session.commit()

        stale_checkpoint_rejected = False
        try:
            await repo.checkpoint(
                first,
                "understand",
                StageResult(checkpoint=JobCheckpoint(), summary="Late result"),
            )
        except StaleLeaseError:
            stale_checkpoint_rejected = True

        stale_publish_rejected = False
        try:
            await PublicationService(session, clock=clock.now).publish(first)
        except StaleLeaseError:
            stale_publish_rejected = True
        await session.rollback()

    checks = {
        "cancel_stops_publication": cancel_stops_publication,
        "late_result_discarded": late_result_discarded,
        "stale_checkpoint_fenced": stale_checkpoint_rejected,
        "stale_publish_fenced": stale_publish_rejected,
    }
    record = assert_scenario_passed(
        "cancellation",
        checks,
        {
            "cancel_http_status": cancel_response.status_code,
            "status_after_cancel": final["status"],
            "canceled_job_result": final["result"],
            "late_checkpoint_completed_stages": saved.checkpoint.completed_stages,
            "published_workspaces": workspaces,
            "stale_checkpoint_rejected": stale_checkpoint_rejected,
            "stale_publish_rejected": stale_publish_rejected,
        },
    )
    assert record["verdict"] == "PASS"


async def test_recovery_metric_resumes_saved_state_without_repeating_stage(
    auth_client, worker, worker_job, scripted_executor, clock
):
    from database import get_session_factory

    async def read_job(job_id: str):
        async with get_session_factory()() as session:
            return await JobRepository(session, clock=clock.now).read(
                job_id, worker_job.owner_id
            )

    class RecoveryExecutor:
        def __init__(self, base):
            self.base = base
            self.fail_research = True
            self.seen_receipt = None
            self.seen_profile = None

        async def run(self, stage, job, claim):
            if stage == "research" and self.fail_research:
                self.fail_research = False
                async with get_session_factory()() as session:
                    repo = JobRepository(session, clock=clock.now)
                    await repo.charge(claim, "search", "mock-search-receipt")
                    await repo.save_receipt(
                        claim,
                        "mock-search-receipt",
                        {
                            "name": "search_web",
                            "content": "Recorded mock source evidence",
                            "is_error": False,
                        },
                    )
                    await session.commit()
                raise RuntimeError("Synthetic recoverable provider failure")
            if stage == "research":
                async with get_session_factory()() as session:
                    repo = JobRepository(session, clock=clock.now)
                    self.seen_receipt = await repo.get_receipt(claim, "mock-search-receipt")
                self.seen_profile = (
                    job.checkpoint.profile.model_dump() if job.checkpoint.profile else None
                )
            return await self.base.run(stage, job, claim)

    executor = RecoveryExecutor(scripted_executor)
    worker.executor = executor

    assert await worker.run_once("recovery-worker")
    before = await read_job(worker_job.id)
    assert before.stage == "research" and before.checkpoint.profile is not None
    profile_before = before.checkpoint.profile.model_dump()
    limits_before = before.limits.model_dump()

    assert await worker.run_once("recovery-worker")
    failed = await read_job(worker_job.id)
    failure_recoverable = (
        failed.status == "failed"
        and failed.error is not None
        and failed.error.recoverable
        and failed.stage == "research"
        and failed.checkpoint.completed_stages == ["understand"]
        and failed.checkpoint.profile is not None
        and failed.checkpoint.profile.model_dump() == profile_before
    )

    retry_response = await auth_client.post(f"/api/v1/roadmap/jobs/{worker_job.id}/retry")
    retried = await read_job(worker_job.id)
    retry_resumes = (
        retry_response.status_code == 200
        and retry_response.json()["status"] == "queued"
        and retried.status == "queued"
        and retried.stage == "research"
        and retried.error is None
        and retried.checkpoint.completed_stages == ["understand"]
        and retried.checkpoint.profile is not None
        and retried.checkpoint.profile.model_dump() == profile_before
        and retried.limits.model_dump() == limits_before
        and retried.usage.searches == 1
    )

    assert await worker.run_once("resume-worker")
    resumed = await read_job(worker_job.id)
    receipt_reused = (
        executor.seen_receipt
        == {
            "name": "search_web",
            "content": "Recorded mock source evidence",
            "is_error": False,
        }
        and executor.seen_profile == profile_before
    )
    resume_continues = (
        resumed.status == "queued"
        and resumed.stage == "compose"
        and resumed.checkpoint.completed_stages == ["understand", "research"]
        and resumed.usage.searches == 1
        and resumed.limits.model_dump() == limits_before
        and resumed.checkpoint.profile is not None
        and resumed.checkpoint.profile.model_dump() == profile_before
        and scripted_executor.calls.count("understand") == 1
        and scripted_executor.calls.count("research") == 1
    )

    checks = {
        "recoverable_failure_preserves_checkpoint": failure_recoverable,
        "retry_requeues_from_saved_stage": retry_resumes,
        "saved_receipt_reused_on_resume": receipt_reused,
        "resume_does_not_repeat_completed_stage": resume_continues,
    }
    record = assert_scenario_passed(
        "recovery",
        checks,
        {
            "failure_recoverable": failed.error.recoverable if failed.error else False,
            "saved_usage_searches": failed.usage.searches,
            "completed_stages_after_resume": resumed.checkpoint.completed_stages,
            "resumed_stage": resumed.stage,
            "saved_limits_preserved": resumed.limits.model_dump() == limits_before,
            "saved_profile_preserved": resumed.checkpoint.profile is not None
            and resumed.checkpoint.profile.model_dump() == profile_before,
            "saved_receipt_reused": receipt_reused,
        },
    )
    assert record["verdict"] == "PASS"


async def test_integrated_journey_grounded_roadmap_and_resumable_tutor_are_mock_only(
    auth_client, worker_job, small_candidate, small_profile, tmp_path, monkeypatch
):
    from config import get_settings
    from database import get_session_factory
    from models.workspace import NodeModel
    from routers import chat as chat_router
    from services.roadmap.orchestrator import RoadmapStageExecutor
    from services.roadmap.references import ReferenceService
    from services.roadmap.search import SearchResponse, SearchResult
    from services.roadmap.source_fetcher import SourceFetcher
    from services.roadmap.tools import RoadmapToolContext, build_roadmap_tools
    from services.roadmap.worker import RoadmapWorker
    from services.skill_service import SkillRegistry

    clarification_answer = "Complete an observed still life"
    allowed_mock_urls = {
        "https://example.com/drawing-1",
        "https://example.com/drawing-2",
    }
    monkeypatch.setattr(get_settings(), "ROADMAP_REFERENCE_DIR", str(tmp_path))
    assert (
        await auth_client.post(f"/api/v1/roadmap/jobs/{worker_job.id}/cancel")
    ).status_code == 200
    request = small_profile.model_dump(mode="json", by_alias=True)
    request = {key: request[key] for key in ("prompt", "level", "duration", "hoursPerWeek")}
    created = await auth_client.post(
        "/api/v1/roadmap/jobs",
        json=request,
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert created.status_code == 202
    job_id = created.json()["id"]
    reference = await auth_client.post(
        f"/api/v1/roadmap/jobs/{job_id}/references",
        files={
            "file": (
                "goals.txt",
                b"Practice observing and drawing household objects.",
                "text/plain",
            )
        },
    )
    assert reference.status_code == 201
    assert (await auth_client.post(f"/api/v1/roadmap/jobs/{job_id}/start")).status_code == 200

    @asynccontextmanager
    async def repositories():
        async with get_session_factory()() as session:
            yield JobRepository(session)
            await session.commit()

    class SearchTransport:
        calls = 0

        def require_configured(self):
            pass

        async def search(self, query):
            self.calls += 1
            return SearchResponse(
                results=[
                    SearchResult(
                        title=f"Drawing practice {index}",
                        url=f"https://example.com/drawing-{index}",
                        snippet="Practical observation, line control and shapes.",
                        provenance={"supported": True, "testFixture": True},
                    )
                    for index in (1, 2)
                ],
                queries=[query],
                attribution_html=None,
                provider="scripted-source-transport",
                searched_at="2026-12-15T00:00:00Z",
            )

    search = SearchTransport()
    fetch_urls: list[str] = []

    async def resolve(host, port):
        return ["93.184.216.34"]

    def fetch_handler(request):
        fetch_urls.append(str(request.url))
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html"},
            text=(
                f"<title>{request.url.path}</title><h1>Practice drawing</h1>"
                "<p>Observe shapes, practice line control and review a still life. "
                "Compare the proportions of the drawn forms with the observed object, "
                "then repeat the exercise with a new object.</p>"
            ),
        )

    fetcher = SourceFetcher(
        resolver=resolve,
        transport_factory=lambda host, address: httpx.MockTransport(fetch_handler),
    )
    context = None
    researched = False
    asked = False

    def tool_factory(job, claim):
        nonlocal context
        context = RoadmapToolContext(
            job.id,
            job.owner_id,
            claim,
            job.checkpoint.profile,
            job.checkpoint,
            get_session_factory(),
            lambda session: ReferenceService(session, tmp_path),
            fetcher,
            search,
            SkillRegistry(scope="roadmap"),
        )
        return build_roadmap_tools(context)

    async def generate(*args, **kwargs):
        nonlocal researched, asked
        stage = context.claim.stage
        data = {}
        for message in reversed(args[0]):
            if getattr(message.role, "value", message.role) != "user":
                continue
            try:
                data = json.loads(message.content.split("\n", 1)[1])
                break
            except (json.JSONDecodeError, IndexError):
                continue
        if (data.get("task") or {}).get("mode") == "evidence_review":
            return GenerationResult(
                model_name="scripted",
                content=json.dumps(
                    {
                        "verdicts": [
                            {
                                "checkId": check["checkId"],
                                "approved": True,
                                "reason": (
                                    "The instructional passage supports the stated drawing "
                                    "objective and exercise."
                                ),
                            }
                            for check in data["task"]["checks"]
                        ]
                    }
                ),
            )
        if stage == "understand" and not asked:
            asked = True
            output = {
                "question": {
                    "id": "outcome",
                    "text": "Which practical outcome?",
                    "suggestions": ["Still life", "Portrait"],
                }
            }
        elif stage == "understand":
            answer = context.checkpoint.clarification_context[-1].answer
            profile = small_profile.model_copy(
                update={"assumptions": [f"Clarification answer: {answer}"]}
            )
            output = {"profile": profile.model_dump(mode="json", by_alias=True)}
        elif (
            stage == "research"
            and (data.get("task") or {}).get("mode") == "inventory_plan"
            and not researched
        ):
            researched = True
            return GenerationResult(
                model_name="scripted",
                content="",
                tool_calls=[
                    ToolCall(
                        id="search",
                        name="search_web",
                        arguments={"query": "beginner drawing curriculum"},
                    ),
                    ToolCall(
                        id="fetch-1",
                        name="fetch_source",
                        arguments={"url": "https://example.com/drawing-1"},
                    ),
                    ToolCall(
                        id="fetch-2",
                        name="fetch_source",
                        arguments={"url": "https://example.com/drawing-2"},
                    ),
                ],
            )
        elif stage == "research" and (data.get("task") or {}).get("mode") == "inventory_plan":
            output = {
                "sourceIds": [source.id for source in context.checkpoint.sources if source.url],
                "coverageNotes": ["Compared observed drawing and deliberate practice."],
                "areas": [{"title": "Drawing", "scope": "Foundations, observation and practice"}],
            }
        elif stage == "research":
            output = {
                "coverageTopics": [
                    {
                        "id": item.id,
                        "title": item.title,
                        "area": "Drawing",
                        "sourceIds": [context.checkpoint.sources[0].id],
                    }
                    for item in small_candidate.items
                    if item.kind == "topic"
                ],
            }
        elif stage in ("compose", "personalize"):
            candidate = small_candidate.model_copy(deep=True)
            inspected = [
                source.id
                for source in context.checkpoint.sources
                if source.url and source.status == "inspected"
            ]
            mapping = dict(zip(("s1", "s2"), inspected, strict=True))
            for resource in candidate.resources:
                resource.source_id = mapping[resource.source_id]
                resource.evidence_excerpt = next(
                    source.evidence
                    for source in context.checkpoint.sources
                    if source.id == resource.source_id
                )
                resource.objective_index = 0
            output = candidate.model_dump(mode="json", by_alias=True)
            mode = (data.get("task") or {}).get("mode")
            if mode == "outline":
                output = {
                    "title": candidate.title,
                    "outcome": candidate.outcome,
                    "relations": [
                        relation.model_dump(mode="json", by_alias=True)
                        for relation in candidate.relations
                        if relation.kind == "prerequisite"
                    ],
                }
            elif mode == "topic_details":
                output = {
                    "topics": [
                        item.model_dump(
                            mode="json",
                            by_alias=True,
                            include={
                                "id",
                                "brief",
                                "objectives",
                                "exercise",
                                "format",
                                "estimate_minutes",
                            },
                        )
                        for item in candidate.items
                        if item.kind == "topic"
                    ],
                    "resources": [
                        resource.model_dump(mode="json", by_alias=True)
                        for resource in candidate.resources
                    ],
                }
            elif mode == "core_selection":
                output = {"coreTopicIds": ["t1", "t2", "t3"], "outcome": candidate.outcome}
        else:
            output = {"approved": True, "issues": []}
        return GenerationResult(model_name="scripted", content=json.dumps(output))

    provider = AsyncMock()
    provider.generate.side_effect = generate
    executor = RoadmapStageExecutor(
        provider, ModelConfig(model_name="scripted"), tool_factory, repositories
    )
    worker = RoadmapWorker(get_session_factory(), executor, heartbeat_interval=0.01)
    assert await worker.run_once("journey-worker")
    waiting = (await auth_client.get(f"/api/v1/roadmap/jobs/{job_id}")).json()
    answered = await auth_client.post(
        f"/api/v1/roadmap/jobs/{job_id}/answers",
        json={"questionId": "outcome", "answer": clarification_answer},
    )
    assert answered.status_code == 200
    for _ in range(8):
        if (await auth_client.get(f"/api/v1/roadmap/jobs/{job_id}")).json()["status"] == "completed":
            break
        await worker.run_once("journey-worker")
    ready = (await auth_client.get(f"/api/v1/roadmap/jobs/{job_id}")).json()
    http_journey_completed = (
        waiting["status"] == "awaiting_input"
        and ready["status"] == "completed"
        and ready["result"] is not None
    )

    wid = ready["result"]["workspaceId"]
    view = (await auth_client.get(f"/api/v1/workspaces/{wid}/roadmap")).json()
    assumptions = view["profile"].get("assumptions") or []
    clarification_answer_applied = any(
        clarification_answer in assumption for assumption in assumptions
    )
    referenced_ids = sorted(
        {resource["sourceId"] for resource in view["candidate"]["resources"]}
    )
    sources_by_id = {source["id"]: source for source in view["sources"]}
    published_valid = bool(view.get("validation", {}).get("valid"))
    grounded_resources_only = (
        published_valid
        and bool(referenced_ids)
        and set(referenced_ids) <= set(sources_by_id)
        and all(
            sources_by_id[source_id].get("url") in allowed_mock_urls
            for source_id in referenced_ids
        )
    )
    expected_titles = sorted(
        item.title for item in small_candidate.items if item.kind == "topic"
    )
    published_titles = sorted(
        item["title"]
        for item in view["candidate"]["items"]
        if item["kind"] == "topic" and item["participation"] == "active"
    )
    expected_subtopics_published = set(expected_titles) <= set(published_titles)

    topic = next(
        item["id"] for item in view["candidate"]["items"] if item["kind"] == "topic"
    )
    lesson_response = await auth_client.post(
        f"/api/v1/workspaces/{wid}/roadmap/topics/{topic}/sessions",
        json={"fresh": False},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert lesson_response.status_code == 201
    lesson = lesson_response.json()

    class ScriptedTutorProvider:
        def __init__(self):
            self.stream_calls = 0

        async def generate(self, messages, config, tools=None):
            return GenerationResult(model_name="scripted", content="Scripted lesson summary")

        async def stream(self, messages, config, tools=None):
            self.stream_calls += 1
            if self.stream_calls == 1:
                yield StreamChunk(content="First useful explanation")
                raise RuntimeError("Synthetic tutor stream interruption")
            yield StreamChunk(content="Resumed complete lesson")

    tutor_provider = ScriptedTutorProvider()
    monkeypatch.setattr(chat_router, "get_provider", lambda *args, **kwargs: tutor_provider)
    payload = {
        "prompt": "Teach me line control",
        "workspaceId": wid,
        "topicSessionId": lesson["id"],
        "parentNodeId": lesson["chatId"],
        "lessonStart": True,
        "enableRag": False,
    }
    interrupted_response = await auth_client.post("/api/v1/chat/stream", json=payload)
    assert interrupted_response.status_code == 200
    assert "event: error" in interrupted_response.text
    interrupted = (
        await auth_client.get(f"/api/v1/workspaces/{wid}/roadmap/sessions/{lesson['id']}")
    ).json()
    async with get_session_factory()() as session:
        partial = await session.get(NodeModel, f"{lesson['chatId']}_lesson")
        partial_content = partial.content if partial else None
    resumed_response = await auth_client.post("/api/v1/chat/stream", json=payload)
    assert resumed_response.status_code == 200
    assert "event: done" in resumed_response.text
    resumed = (
        await auth_client.get(f"/api/v1/workspaces/{wid}/roadmap/sessions/{lesson['id']}")
    ).json()
    async with get_session_factory()() as session:
        completed = await session.get(NodeModel, f"{lesson['chatId']}_lesson")
        completed_content = completed.content if completed else None
    tutor_interrupted_stream_resumed = (
        interrupted["lessonStartState"] == "interrupted"
        and partial_content == "First useful explanation"
        and resumed["lessonStartState"] == "completed"
        and completed_content == "Resumed complete lesson"
        and tutor_provider.stream_calls == 2
    )
    no_live_provider_calls = (
        search.calls == 1
        and set(fetch_urls) == allowed_mock_urls
        and all(url in allowed_mock_urls for url in fetch_urls)
        and tutor_provider.stream_calls == 2
        and provider.generate.await_count > 0
    )

    checks = {
        "http_journey_completed": http_journey_completed,
        "clarification_answer_applied": clarification_answer_applied,
        "grounded_resources_only_from_recorded_sources": grounded_resources_only,
        "expected_subtopics_published": expected_subtopics_published,
        "tutor_interrupted_stream_resumed": tutor_interrupted_stream_resumed,
        "no_live_provider_calls": no_live_provider_calls,
    }
    record = assert_scenario_passed(
        "integrated_journey",
        checks,
        {
            "clarification_answer": clarification_answer,
            "expected_subtopics_published": published_titles,
            "fetch_transport_urls": sorted(set(fetch_urls)),
            "live_provider_calls": 0,
            "roadmap_workflow": (
                "create -> clarification -> grounded research -> publication"
            ),
            "search_transport_calls": search.calls,
            "tutor_stream_calls": tutor_provider.stream_calls,
            "tutor_stream_outcome": "interrupted partial lesson resumed and completed",
        },
    )
    assert record["verdict"] == "PASS"


def test_mock_gate_artifact_is_deterministic_redacted_and_cli_matches():
    root = Path(__file__).resolve().parents[4]
    artifact = root / "docs/integration/evidence/LSI-048.mock-evidence.json"
    committed = artifact.read_text(encoding="utf-8")
    assert committed == render_evidence()

    environment = {**os.environ, "PYTHONPATH": str(root / "apps/api/src")}
    cli = subprocess.run(
        [sys.executable, "-m", "evaluation.mock_gate"],
        cwd=root,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    assert cli.stderr == ""
    assert cli.stdout == committed

    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        assert redact_main([str(artifact)]) == 0
    assert output.getvalue() == committed

    parsed = json.loads(committed)
    assert parsed == redact_json(parsed)
    assert parsed["mode"] == "MOCK"
    assert parsed["live_provider_evidence"] is False
    assert parsed["gate_status"] == "DONE"
    assert [record["id"] for record in parsed["metrics"]] == [
        "grounding",
        "coverage",
        "clarification",
        "cancellation",
        "recovery",
    ]
    for record in [*parsed["metrics"], parsed["integrated_journey"]]:
        assert record["verdict"] == "PASS"
        assert all(check["passed"] is True for check in record["checks"])

    probe = parsed["redaction"]["probe_redacted"]
    assert probe["api_key"] == REDACTED
    assert probe["google_key"] == REDACTED
    assert probe["authorization"] == REDACTED
    assert probe["note"] == "Mock learner m***@example.invalid"
    assert probe["token_count"] == 42
    assert probe["coverage_percent"] == 100
    assert parsed["redaction"]["redaction_verified"] is True
    for raw_value in (
        SYNTHETIC_REDACTION_PROBE["api_key"],
        SYNTHETIC_REDACTION_PROBE["google_key"],
        "mock-bearer-token",
        "mock.learner@example.invalid",
    ):
        assert raw_value not in committed
    limitations = " ".join(parsed["limitations"]).lower()
    assert "not live provider evidence" in limitations
    assert "unverified" in limitations
