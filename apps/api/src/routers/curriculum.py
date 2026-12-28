from typing import Annotated, Literal
from uuid import UUID

from database import get_db
from dependencies import (
    get_roadmap_user,
    require_roadmap_contribute,
    require_roadmap_read,
    require_roadmap_write,
)
from errors import RoadmapHTTPError
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from models.roadmap import CurriculumItem, RevisionItem, Roadmap, TopicChat
from models.user import User
from models.workspace import Workspace
from routers.roadmap_jobs import http_error, public_job
from schemas.curriculum import (
    CheckRequest,
    CurriculumSchema,
    CurriculumView,
    DailyPlanData,
    KnowledgeCheckData,
    PracticeDraftData,
    PracticeDraftRequest,
    PracticeStateData,
    PrerequisiteValidationRequest,
    PrerequisiteValidationResult,
    SelfAssessmentRequest,
    SourceData,
    TopicBrief,
    TopicProgressData,
    TopicSelfAssessmentData,
    TopicSessionData,
    TopicSessionHistory,
    TopicSessionSummary,
)
from schemas.roadmap_edit import (
    ArchivedTopic,
    EditRequest,
    InspectSourceRequest,
    PromotionRequest,
    RefinementRequest,
    RevisionProposalData,
    RevisionRequest,
    RevisionSummary,
)
from schemas.roadmap_job import JobError, PublicJobSnapshot
from services.roadmap.curriculum_repository import CurriculumRepository
from services.roadmap.daily_plan import DailyPlanService
from services.roadmap.job_repository import JobStateError
from services.roadmap.practice import PracticeService
from services.roadmap.prerequisites import PrerequisiteService
from services.roadmap.progress import ProgressService
from services.roadmap.promotion import PromotionService
from services.roadmap.revision_service import (
    HistoryRemovalRequiredError,
    RevisionConflictError,
    RevisionService,
    RevisionValidationError,
)
from services.roadmap.source_fetcher import SourceFetcher, SourceFetchError
from services.roadmap.tutor import TutorService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/workspaces/{workspace_id}/roadmap", tags=["Learning curriculum"])
DB = Annotated[AsyncSession, Depends(get_db, scope="function")]
Actor = Annotated[User, Depends(get_roadmap_user)]
Access = Annotated[Workspace, Depends(require_roadmap_read)]
WriteAccess = Annotated[Workspace, Depends(require_roadmap_write)]
ContributeAccess = Annotated[Workspace, Depends(require_roadmap_contribute)]


def not_found(code: str) -> RoadmapHTTPError:
    return RoadmapHTTPError(
        404,
        JobError(
            code=code,
            message="Roadmap or topic not found",
            recoverable=False,
            next_action="new_run",
        ),
    )


@router.get("", response_model=CurriculumView)
async def read_curriculum(workspace_id: str, db: DB, user: Actor, access: Access) -> CurriculumView:
    view = await CurriculumRepository(db, user.id).read(workspace_id)
    if view is None:
        raise not_found("ROADMAP_NOT_FOUND")
    return view


@router.get("/daily-plan", response_model=DailyPlanData)
async def read_daily_plan(
    workspace_id: str, db: DB, user: Actor, access: Access
) -> DailyPlanData:
    return await DailyPlanService(db).read(workspace_id, user.id)


@router.post("/daily-plan/catch-up", response_model=DailyPlanData)
async def catch_up_daily_plan(
    workspace_id: str, db: DB, user: Actor, access: ContributeAccess
) -> DailyPlanData:
    result = await DailyPlanService(db).catch_up(workspace_id, user.id)
    await db.commit()
    return result


@router.get("/topics/{topic_id}", response_model=TopicBrief)
async def read_brief(
    workspace_id: str, topic_id: str, db: DB, user: Actor, access: Access
) -> TopicBrief:
    try:
        return await CurriculumRepository(db, user.id).read_brief(workspace_id, topic_id)
    except ValueError as error:
        if str(error) in {"ROADMAP_NOT_FOUND", "TOPIC_NOT_FOUND"}:
            raise not_found(str(error)) from None
        raise


class SessionRequest(CurriculumSchema):
    fresh: bool = False


class ProgressRequest(CurriculumSchema):
    status: Literal["not_started", "in_progress", "completed"]


@router.post("/topics/{topic_id}/sessions", response_model=TopicSessionData, status_code=201)
async def open_topic_session(
    workspace_id: str,
    topic_id: str,
    body: SessionRequest,
    db: DB,
    user: Actor,
    access: ContributeAccess,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> TopicSessionData:
    return await TutorService(db).open_session(
        workspace_id, topic_id, user.id, str(idempotency_key), body.fresh
    )


@router.get("/sessions/{session_id}", response_model=TopicSessionData)
async def read_topic_session(
    workspace_id: str, session_id: str, db: DB, user: Actor, access: Access
) -> TopicSessionData:
    service = TutorService(db)
    _, roadmap = await service.read_session(session_id, user.id)
    if roadmap.workspace_id != workspace_id:
        raise HTTPException(404, "Topic session not found")
    return await service.session_data(session_id, user.id)


@router.get("/topics/{topic_id}/sessions", response_model=TopicSessionHistory)
async def topic_session_history(
    workspace_id: str,
    topic_id: str,
    db: DB,
    user: Actor,
    access: Access,
    limit: int = Query(default=20, ge=1, le=50),
) -> TopicSessionHistory:
    """Return a bounded, lightweight history of this learner's topic sessions."""
    rows = (
        await db.execute(
            select(TopicChat, Roadmap.current_revision_id)
            .join(Roadmap, Roadmap.id == TopicChat.roadmap_id)
            .where(
                Roadmap.workspace_id == workspace_id,
                TopicChat.topic_id == topic_id,
                TopicChat.owner_id == user.id,
            )
            .order_by(TopicChat.created_at.desc(), TopicChat.id.desc())
            .limit(limit)
        )
    ).all()
    if not rows:
        valid_topic = await db.scalar(
            select(CurriculumItem.id)
            .join(Roadmap, Roadmap.id == CurriculumItem.roadmap_id)
            .where(Roadmap.workspace_id == workspace_id, CurriculumItem.id == topic_id)
        )
        if valid_topic is None:
            raise HTTPException(404, "Topic not found")
        return TopicSessionHistory(sessions=[])
    revisions = {row.revision_id for row, _ in rows}
    revisions.update(active for _, active in rows if active)
    item_rows = (
        await db.execute(
            select(RevisionItem).where(
                RevisionItem.revision_id.in_(revisions), RevisionItem.item_id == topic_id
            )
        )
    ).scalars().all()
    items = {(item.revision_id, item.item_id): item for item in item_rows}
    summaries = []
    for row, active_revision_id in rows:
        current = items.get((active_revision_id, topic_id))
        archived = current is None or current.participation != "active"
        title_item = items.get((row.revision_id, topic_id)) if archived else current
        title = str(
            (title_item.payload or {}).get("title")
            if title_item is not None
            else "Archived topic"
        )
        summaries.append(
            TopicSessionSummary(
                id=row.id,
                chat_id=row.chat_id,
                topic_id=row.topic_id,
                revision_id=row.revision_id,
                title=title,
                is_primary=row.default_key == "primary",
                archived=archived,
                lesson_start_state=row.lesson_start_state,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
        )
    return TopicSessionHistory(sessions=summaries)


@router.patch("/topics/{topic_id}/progress", response_model=TopicProgressData)
async def update_topic_progress(
    workspace_id: str,
    topic_id: str,
    body: ProgressRequest,
    db: DB,
    user: Actor,
    access: ContributeAccess,
) -> TopicProgressData:
    return await ProgressService(db).set_status(workspace_id, topic_id, user.id, body.status)


@router.post("/topics/{topic_id}/self-assessment", response_model=TopicSelfAssessmentData)
async def set_topic_self_assessment(
    workspace_id: str,
    topic_id: str,
    body: SelfAssessmentRequest,
    db: DB,
    user: Actor,
    access: ContributeAccess,
) -> TopicSelfAssessmentData:
    result = await PrerequisiteService(db).set_self_assessment(
        workspace_id, topic_id, user.id, body.status
    )
    await db.commit()
    return result


@router.post("/prerequisites/validate", response_model=PrerequisiteValidationResult)
async def validate_prerequisites(
    workspace_id: str,
    body: PrerequisiteValidationRequest,
    db: DB,
    user: Actor,
    access: Access,
) -> PrerequisiteValidationResult:
    return await PrerequisiteService(db).validate(workspace_id, user.id, body)


@router.get("/topics/{topic_id}/checks", response_model=PracticeStateData)
async def get_topic_checks(
    workspace_id: str, topic_id: str, db: DB, user: Actor, access: Access
) -> PracticeStateData:
    return await PracticeService(db).get_practice_state(workspace_id, topic_id, user.id)


@router.put("/topics/{topic_id}/checks/draft", response_model=PracticeDraftData)
async def save_topic_practice_draft(
    workspace_id: str,
    topic_id: str,
    body: PracticeDraftRequest,
    db: DB,
    user: Actor,
    access: ContributeAccess,
) -> PracticeDraftData:
    service = PracticeService(db)
    result = await service.save_draft(workspace_id, topic_id, user.id, body)
    await db.commit()
    return result


@router.delete("/topics/{topic_id}/checks/draft", status_code=204)
async def delete_topic_practice_draft(
    workspace_id: str,
    topic_id: str,
    db: DB,
    user: Actor,
    access: ContributeAccess,
) -> None:
    service = PracticeService(db)
    await service.delete_draft(workspace_id, topic_id, user.id)
    await db.commit()


@router.post("/topics/{topic_id}/checks", response_model=KnowledgeCheckData, status_code=201)
async def check_topic(
    workspace_id: str, topic_id: str, body: CheckRequest, db: DB, user: Actor, access: ContributeAccess
) -> KnowledgeCheckData:
    if body.activity_id is not None:
        service = PracticeService(db)
        result = await service.record_attempt(workspace_id, topic_id, user.id, body)
        await db.commit()
        return result

    if not body.session_id:
        raise HTTPException(422, "Either activity_id or session_id is required")

    service = ProgressService(db)
    prepared = await service.prepare_check(workspace_id, topic_id, user.id, body.session_id)
    # Snapshot DB-owned evidence and release the transaction before external inference.
    await db.commit()
    return await service.record_check(
        workspace_id, topic_id, user.id, body.session_id, prepared=prepared
    )


def revision_error(error: ValueError) -> RoadmapHTTPError:
    action: Literal["retry", "new_run", "answer", "configure_search"] = "answer"
    if isinstance(error, RevisionConflictError):
        code, status_code = "REVISION_CONFLICT", 409
    elif isinstance(error, HistoryRemovalRequiredError):
        code, status_code = "HISTORY_REMOVAL_ACK_REQUIRED", 409
    else:
        code, status_code = "REVISION_INVALID", 422
    message = str(error)[:500]
    if isinstance(error, RevisionValidationError) and error.report:
        message = "; ".join(
            issue.message for issue in error.report.issues if issue.severity == "error"
        )[:500]
    return RoadmapHTTPError(
        status_code, JobError(code=code, message=message, recoverable=True, next_action=action)
    )


@router.patch("", response_model=CurriculumView)
async def edit_curriculum(
    workspace_id: str, body: EditRequest, db: DB, user: Actor, access: WriteAccess
) -> CurriculumView:
    try:
        result = await RevisionService(db).edit(workspace_id, user.id, body)
        await db.commit()
        return result
    except (RevisionConflictError, HistoryRemovalRequiredError, RevisionValidationError) as error:
        raise revision_error(error) from None


@router.get("/revisions", response_model=list[RevisionSummary])
async def revision_history(
    workspace_id: str, db: DB, user: Actor, access: Access
) -> list[RevisionSummary]:
    return await RevisionService(db).history(workspace_id, user.id)


@router.get("/archived-topics", response_model=list[ArchivedTopic])
async def archived_topics(
    workspace_id: str, db: DB, user: Actor, access: Access
) -> list[ArchivedTopic]:
    return await RevisionService(db).archived_topics(workspace_id, user.id)


@router.post("/revisions/{revision_id}/restore", response_model=CurriculumView)
async def restore_revision(
    workspace_id: str,
    revision_id: str,
    body: RevisionRequest,
    db: DB,
    user: Actor,
    access: WriteAccess,
) -> CurriculumView:
    try:
        result = await RevisionService(db).restore(
            workspace_id, user.id, revision_id, body.base_revision_id, body.history_removal_ack
        )
        await db.commit()
        return result
    except (RevisionConflictError, HistoryRemovalRequiredError, RevisionValidationError) as error:
        raise revision_error(error) from None


@router.post("/sources/inspect", response_model=SourceData)
async def inspect_source(
    workspace_id: str, body: InspectSourceRequest, db: DB, user: Actor, access: WriteAccess
) -> SourceData:
    owner_id = user.id
    await db.commit()  # Close authorization reads before bounded network inspection.
    try:
        source = await SourceFetcher().fetch(body.url)
    except SourceFetchError as error:
        raise RoadmapHTTPError(
            422,
            JobError(code=error.code, message=str(error), recoverable=True, next_action="answer"),
        ) from None
    if source.status == "unavailable":
        raise RoadmapHTTPError(
            422,
            JobError(
                code="SOURCE_UNAVAILABLE",
                message="This link could not be inspected. Choose a usable public source.",
                recoverable=True,
                next_action="answer",
            ),
        )
    db.expire_all()
    try:
        result = await RevisionService(db).associate_source(workspace_id, owner_id, source)
    except RevisionValidationError as error:
        raise revision_error(error) from None
    await db.commit()
    return result


@router.post("/refinements", response_model=PublicJobSnapshot, status_code=202)
async def request_refinement(
    workspace_id: str,
    body: RefinementRequest,
    db: DB,
    user: Actor,
    access: WriteAccess,
    idempotency_key: Annotated[UUID, Header()],
) -> PublicJobSnapshot:
    try:
        result = await RevisionService(db).request_refinement(
            workspace_id, user.id, body.instruction, body.base_revision_id, str(idempotency_key)
        )
        await db.commit()
        return public_job(result)
    except RevisionConflictError as error:
        raise revision_error(error) from None
    except JobStateError as error:
        raise http_error(error) from None


@router.post("/promotions", response_model=PublicJobSnapshot, status_code=202)
async def promote_conversation_branch(
    workspace_id: str,
    body: PromotionRequest,
    db: DB,
    user: Actor,
    access: WriteAccess,
    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")],
) -> PublicJobSnapshot:
    try:
        result = await PromotionService(db).prepare(
            workspace_id, user.id, body, str(idempotency_key)
        )
        await db.commit()
        return public_job(result)
    except RevisionConflictError as error:
        raise revision_error(error) from None
    except JobStateError as error:
        raise http_error(error) from None


@router.get("/revisions/{revision_id}/proposal", response_model=RevisionProposalData)
async def read_proposal(
    workspace_id: str, revision_id: str, db: DB, user: Actor, access: Access
) -> RevisionProposalData:
    return await RevisionService(db).proposal(workspace_id, user.id, revision_id)


@router.post("/revisions/{revision_id}/apply", response_model=CurriculumView)
async def apply_proposal(
    workspace_id: str,
    revision_id: str,
    body: RevisionRequest,
    db: DB,
    user: Actor,
    access: WriteAccess,
) -> CurriculumView:
    try:
        result = await RevisionService(db).apply(
            workspace_id, user.id, revision_id, body.base_revision_id, body.history_removal_ack
        )
        await db.commit()
        return result
    except (RevisionConflictError, HistoryRemovalRequiredError, RevisionValidationError) as error:
        raise revision_error(error) from None


@router.post("/revisions/{revision_id}/reject", status_code=204)
async def reject_proposal(
    workspace_id: str, revision_id: str, db: DB, user: Actor, access: WriteAccess
) -> None:
    await RevisionService(db).reject_proposal(workspace_id, user.id, revision_id)
    await db.commit()
