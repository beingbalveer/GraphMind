import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from main import app
from models.roadmap import KnowledgeCheck, TopicSelfAssessment
from models.user import User, WorkspaceMember
from models.workspace import ConceptModel
from schemas.curriculum import (
    CurriculumRelationData,
    PrerequisiteValidationRequest,
)
from services.auth_service import create_access_token
from services.roadmap.curriculum_repository import CurriculumRepository
from services.roadmap.prerequisites import PrerequisiteService
from services.roadmap.progress import ProgressService
from services.roadmap.tutor import TutorService
from services.roadmap.validation import validate_curriculum
from sqlalchemy import delete, select


async def _read_gates(curriculum_workspace, curriculum_session, *relations):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    repository = CurriculumRepository(curriculum_session, owner)
    if not relations:
        current = await repository.read(view.workspace_id)
        assert current is not None
        return current, current.gates
    candidate = view.candidate.model_copy(deep=True)
    for source_id, target_id in relations:
        candidate.relations.append(
            CurriculumRelationData(
                source_id=source_id, target_id=target_id, kind="prerequisite"
            )
        )
    report = validate_curriculum(candidate, view.profile, view.sources)
    assert report.valid, [issue.message for issue in report.issues]
    revision_id = await repository.save_revision(
        view.roadmap_id,
        view.revision_id,
        candidate,
        view.sources,
        report,
        "active",
    )
    current = await repository.read_revision(view.roadmap_id, revision_id)
    return current, current.gates


async def test_gate_states_reflect_direct_prerequisites(curriculum_workspace, curriculum_session):
    view, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t1"].locked is False and gates["t1"].missing_prerequisites == []
    assert gates["t2"].locked is True
    assert [(p.topic_id, p.title) for p in gates["t2"].missing_prerequisites] == [
        ("t1", "Line control")
    ]
    assert gates["t3"].locked is False

    repo = CurriculumRepository(curriculum_session, curriculum_workspace.owner_id)
    brief = await repo.read_brief(view.workspace_id, "t2")
    assert brief.gate is not None and brief.gate.locked is True
    assert [p.topic_id for p in brief.missing_prerequisites] == ["t1"]
    unlocked_brief = await repo.read_brief(view.workspace_id, "t1")
    assert unlocked_brief.gate is not None and unlocked_brief.gate.locked is False
    assert unlocked_brief.missing_prerequisites == []


async def test_prerequisite_chain_unlocks_and_revokes_with_completion(
    curriculum_workspace, curriculum_session
):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    progress = ProgressService(curriculum_session)
    _, gates = await _read_gates(curriculum_workspace, curriculum_session, ("t2", "t3"))
    assert gates["t2"].locked and gates["t3"].locked
    assert [p.topic_id for p in gates["t3"].missing_prerequisites] == ["t2"]

    await progress.set_status(view.workspace_id, "t1", owner, "completed")
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is False
    assert gates["t3"].locked is True

    await progress.set_status(view.workspace_id, "t1", owner, "in_progress")
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is True

    await progress.set_status(view.workspace_id, "t1", owner, "completed")
    await progress.set_status(view.workspace_id, "t2", owner, "completed")
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t3"].locked is False

    await progress.set_status(view.workspace_id, "t2", owner, "in_progress")
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t3"].locked is True


async def test_correct_practice_check_unlocks_dependents(
    curriculum_workspace, curriculum_session
):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    lesson = await TutorService(curriculum_session).open_session(
        view.workspace_id, "t1", owner, "practice-gate"
    )
    incorrect = KnowledgeCheck(
        roadmap_id=view.roadmap_id,
        topic_id="t1",
        owner_id=owner,
        session_id=lesson.id,
        revision_id=view.revision_id,
        rubric={"kind": "choice"},
        result={"assessmentType": "practice-activity", "correct": False},
    )
    curriculum_session.add(incorrect)
    await curriculum_session.flush()
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is True

    reflection = KnowledgeCheck(
        roadmap_id=view.roadmap_id,
        topic_id="t1",
        owner_id=owner,
        session_id=lesson.id,
        revision_id=view.revision_id,
        rubric={"kind": "reflection"},
        result={"assessmentType": "practice-activity", "correct": None},
    )
    curriculum_session.add(reflection)
    await curriculum_session.flush()
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is True

    correct = KnowledgeCheck(
        roadmap_id=view.roadmap_id,
        topic_id="t1",
        owner_id=owner,
        session_id=lesson.id,
        revision_id=view.revision_id,
        rubric={"kind": "choice"},
        result={"assessmentType": "practice-activity", "correct": True},
    )
    curriculum_session.add(correct)
    await curriculum_session.flush()
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is False


async def test_self_assessment_persists_unlocks_and_relocks(
    curriculum_workspace, curriculum_session
):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    service = PrerequisiteService(curriculum_session)
    saved = await service.set_self_assessment(view.workspace_id, "t1", owner, "ready")
    assert saved.topic_id == "t1" and saved.status == "ready" and saved.updated_at

    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is False
    brief = await CurriculumRepository(curriculum_session, owner).read_brief(
        view.workspace_id, "t1"
    )
    assert brief.self_assessment is not None
    assert brief.self_assessment.status == "ready"

    changed = await service.set_self_assessment(
        view.workspace_id, "t1", owner, "needs_practice"
    )
    assert changed.status == "needs_practice"
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is True
    brief = await CurriculumRepository(curriculum_session, owner).read_brief(
        view.workspace_id, "t1"
    )
    assert brief.self_assessment is not None
    assert brief.self_assessment.status == "needs_practice"
    rows = (
        await curriculum_session.scalars(
            select(TopicSelfAssessment).where(
                TopicSelfAssessment.roadmap_id == view.roadmap_id,
                TopicSelfAssessment.topic_id == "t1",
                TopicSelfAssessment.owner_id == owner,
            )
        )
    ).all()
    assert len(rows) == 1

    other_owner = "usr_other_self_assessment"
    curriculum_session.add(
        User(
            id=other_owner,
            email="other-self-assessment@example.com",
            full_name="Other learner",
            provider="local",
        )
    )
    curriculum_session.add(
        WorkspaceMember(workspace_id=view.workspace_id, user_id=other_owner, role="editor")
    )
    await curriculum_session.flush()
    other_view = await CurriculumRepository(curriculum_session, other_owner).read(
        view.workspace_id
    )
    assert other_view is not None and other_view.gates["t2"].locked is True
    await curriculum_session.execute(
        delete(WorkspaceMember).where(WorkspaceMember.user_id == other_owner)
    )
    await curriculum_session.execute(delete(User).where(User.id == other_owner))


@pytest.mark.parametrize(
    ("name", "level", "confidence", "unlocked"),
    [
        ("  LINE-control! ", "mastered", 0.0, True),
        ("Line control", "quizzed", 0.1, True),
        ("Line control", "stale", 0.85, True),
        ("Line control", "explored", 0.79, False),
        ("Line control advanced", "mastered", 1.0, False),
    ],
)
async def test_concept_mastery_is_normalized_and_exact(
    curriculum_workspace, curriculum_session, name, level, confidence, unlocked
):
    view = curriculum_workspace.view
    curriculum_session.add(
        ConceptModel(
            workspace_id=view.workspace_id,
            name=name,
            mastery_level=level,
            confidence_score=confidence,
        )
    )
    await curriculum_session.flush()
    _, gates = await _read_gates(curriculum_workspace, curriculum_session)
    assert gates["t2"].locked is (not unlocked)


async def test_validator_names_missing_prerequisites_and_degrades_for_unrelated_prompts(
    curriculum_workspace, curriculum_session
):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    service = PrerequisiteService(curriculum_session)

    explicit = await service.validate(
        view.workspace_id, owner, PrerequisiteValidationRequest(topic_id="t2")
    )
    assert explicit.needs_attention is True
    assert explicit.topic_ids == ["t2"]
    assert [(p.topic_id, p.title) for p in explicit.missing_prerequisites] == [
        ("t1", "Line control")
    ]
    assert "Simple forms" in explicit.message and "Line control" in explicit.message

    by_prompt = await service.validate(
        view.workspace_id,
        owner,
        PrerequisiteValidationRequest(prompt="How do I get better at simple forms?"),
    )
    assert by_prompt.needs_attention is True and by_prompt.topic_ids == ["t2"]
    assert [p.topic_id for p in by_prompt.missing_prerequisites] == ["t1"]

    partial = await service.validate(
        view.workspace_id, owner, PrerequisiteValidationRequest(prompt="Explain simple shapes")
    )
    assert partial.needs_attention is False and partial.message == ""

    unrelated = await service.validate(
        view.workspace_id,
        owner,
        PrerequisiteValidationRequest(prompt="Tell me a joke about penguins"),
    )
    assert unrelated.needs_attention is False
    assert unrelated.message == "" and unrelated.missing_prerequisites == []

    no_prereq = await service.validate(
        view.workspace_id, owner, PrerequisiteValidationRequest(topic_id="t1")
    )
    assert no_prereq.needs_attention is False and no_prereq.topic_ids == ["t1"]

    await ProgressService(curriculum_session).set_status(
        view.workspace_id, "t1", owner, "completed"
    )
    unlocked = await service.validate(
        view.workspace_id,
        owner,
        PrerequisiteValidationRequest(topic_ids=["t2", "t2"]),
    )
    assert unlocked.needs_attention is False
    assert unlocked.topic_ids == ["t2"] and unlocked.missing_prerequisites == []

    with pytest.raises(HTTPException) as error:
        await service.validate(
            view.workspace_id, owner, PrerequisiteValidationRequest(topic_id="unknown")
        )
    assert error.value.status_code == 404


def test_gate_builder_ignores_missing_and_archived_prerequisites(curriculum_workspace):
    view = curriculum_workspace.view
    candidate = view.candidate.model_copy(deep=True)
    candidate.relations.append(
        CurriculumRelationData(source_id="ghost", target_id="t3", kind="prerequisite")
    )
    item = next(i for i in candidate.items if i.id == "t1")
    item.participation = "archived"
    from services.roadmap.prerequisites import PrerequisiteEvidence

    gates = PrerequisiteService.build_gates(
        candidate,
        PrerequisiteEvidence(
            completed_topics=set(),
            correct_checks=set(),
            ready_assessments=set(),
            mastered_concepts=set(),
        ),
    )
    assert gates["t3"].locked is False and gates["t3"].prerequisites == []
    assert gates["t2"].locked is False and gates["t2"].prerequisites == []


async def test_chat_and_tutor_context_include_advisory_guidance(
    curriculum_workspace, curriculum_session
):
    from schemas.workspace import NodeCreate
    from services.roadmap.conversation_context import resolve_persisted_conversation
    from services.workspace_service import WorkspaceService

    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    root = await WorkspaceService.add_node_and_edge(
        curriculum_session,
        view.workspace_id,
        NodeCreate(id="gate-root", role="user", content="Explain simple forms"),
        compute_embedding=False,
    )
    verified = await resolve_persisted_conversation(
        curriculum_session,
        workspace_id=view.workspace_id,
        root_id=root.id,
        target_id=root.id,
        owner_id=owner,
        selected_topic_ids=["t2"],
    )
    assert "Advisory prerequisite guidance" in verified.roadmap_context
    assert "never refuse or block" in verified.roadmap_context
    assert "Simple forms" in verified.roadmap_context
    assert "Line control" in verified.roadmap_context

    lesson = await TutorService(curriculum_session).open_session(
        view.workspace_id, "t2", owner, "gate-advisory"
    )
    system, user = await TutorService(curriculum_session).build_context(lesson.id, owner)
    assert "Prerequisite guidance in the context is advisory" in system.content
    assert "never refuse or block the learner's question" in system.content
    assert '"prerequisiteGuidance":' in user.content
    assert "Line control" in user.content

    await ProgressService(curriculum_session).set_status(
        view.workspace_id, "t1", owner, "completed"
    )
    _, user = await TutorService(curriculum_session).build_context(lesson.id, owner)
    assert '"prerequisiteGuidance": null' in user.content


async def test_prerequisite_api_gates_self_assessment_validate_and_auth(
    curriculum_workspace, curriculum_session
):
    view = curriculum_workspace.view
    owner = curriculum_workspace.owner_id
    await curriculum_session.commit()
    base = f"/api/v1/workspaces/{view.workspace_id}/roadmap"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(owner)},
    ) as client:
        roadmap = await client.get(base)
        assert roadmap.status_code == 200
        gates = roadmap.json()["gates"]
        assert gates["t1"]["locked"] is False
        assert gates["t2"]["locked"] is True
        assert gates["t2"]["missingPrerequisites"] == [
            {"topicId": "t1", "title": "Line control"}
        ]

        validate = await client.post(
            f"{base}/prerequisites/validate", json={"topicId": "t2"}
        )
        assert validate.status_code == 200
        payload = validate.json()
        assert payload["needsAttention"] is True
        assert "Line control" in payload["message"]
        assert payload["missingPrerequisites"][0]["topicId"] == "t1"

        for malformed in (123, ["a"], {"a": 1}):
            bad_prompt = await client.post(
                f"{base}/prerequisites/validate", json={"prompt": malformed}
            )
            assert bad_prompt.status_code == 422

        assessed = await client.post(
            f"{base}/topics/t1/self-assessment", json={"status": "ready"}
        )
        assert assessed.status_code == 200
        assessed_data = assessed.json()
        assert assessed_data["topicId"] == "t1"
        assert assessed_data["status"] == "ready"
        assert assessed_data["updatedAt"]

        roadmap = await client.get(base)
        assert roadmap.json()["gates"]["t2"]["locked"] is False
        brief = await client.get(f"{base}/topics/t1")
        assert brief.status_code == 200
        assert brief.json()["selfAssessment"]["status"] == "ready"
        locked_brief = await client.get(f"{base}/topics/t2")
        assert locked_brief.json()["gate"]["locked"] is False
        assert locked_brief.json()["missingPrerequisites"] == []

        relocked = await client.post(
            f"{base}/topics/t1/self-assessment", json={"status": "needs_practice"}
        )
        assert relocked.status_code == 200
        roadmap = await client.get(base)
        assert roadmap.json()["gates"]["t2"]["locked"] is True

        invalid = await client.post(
            f"{base}/topics/t1/self-assessment", json={"status": "mastered"}
        )
        assert invalid.status_code == 422

        unknown = await client.post(
            f"{base}/topics/missing/self-assessment", json={"status": "ready"}
        )
        assert unknown.status_code == 404

    viewer_id = "usr_gate_viewer"
    curriculum_session.add(
        User(
            id=viewer_id,
            email="gate-viewer@example.com",
            full_name="Gate viewer",
            provider="local",
        )
    )
    curriculum_session.add(
        WorkspaceMember(workspace_id=view.workspace_id, user_id=viewer_id, role="viewer")
    )
    await curriculum_session.commit()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token(viewer_id)},
    ) as viewer:
        viewer_roadmap = await viewer.get(base)
        assert viewer_roadmap.status_code == 200
        assert viewer_roadmap.json()["gates"]["t2"]["locked"] is True
        viewer_validate = await viewer.post(
            f"{base}/prerequisites/validate", json={"topicId": "t2"}
        )
        assert viewer_validate.status_code == 200
        denied = await viewer.post(
            f"{base}/topics/t1/self-assessment", json={"status": "ready"}
        )
        assert denied.status_code == 403

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"access_token": create_access_token("usr_gate_outsider")},
    ) as outsider:
        assert (await outsider.get(base)).status_code in (401, 403, 404)
        denied_validate = await outsider.post(
            f"{base}/prerequisites/validate", json={"topicId": "t2"}
        )
        assert denied_validate.status_code in (401, 403, 404)
