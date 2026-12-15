"""Deterministic, persisted study session planner grounded in workspace data.

The planner never calls an LLM or the network. It reads only persisted rows in
the owning workspace, excludes other members' private lesson chats, allocates a
bounded session that fits the requested minutes, and stores the plan so reloads
and check-offs survive.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import structlog
from models.flashcard import FlashcardModel
from models.roadmap import KnowledgeCheck, RevisionItem, Roadmap, TopicChat, TopicProgress
from models.study_planner import StudyPlan, StudyPlanItem
from models.workspace import ConceptModel, NodeModel, node_concepts
from services.preferences_service import PreferencesService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

DEFAULT_STALENESS_DAYS = 14
STUDY_MINUTES_MIN = 5
STUDY_MINUTES_MAX = 240


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_default_daily_minutes(study_hours: float) -> int:
    """Turn the weekly study-hours preference into a clamped daily slice."""
    minutes = int(study_hours * 60 / 7 + 0.5)
    return max(STUDY_MINUTES_MIN, min(STUDY_MINUTES_MAX, minutes))


def _shorten(text: str, limit: int) -> str:
    normalized = " ".join((text or "").split())
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 1].rstrip() + "…"


@dataclass(frozen=True)
class AccessibleNode:
    id: str
    chat_id: str
    role: str
    content: str
    title: str
    created_at: datetime


@dataclass(frozen=True)
class RoadmapTopic:
    id: str
    title: str
    path: str


@dataclass
class RoadmapInfo:
    roadmap_id: str
    revision_id: str
    topics: list[RoadmapTopic]
    progress: dict[str, str]

    def topic_title(self, topic_id: str) -> Optional[str]:
        for topic in self.topics:
            if topic.id == topic_id:
                return topic.title
        return None


async def load_accessible_nodes(
    db: AsyncSession, workspace_id: str, user_id: str
) -> list[AccessibleNode]:
    """Return workspace nodes visible to the member, excluding private chats
    owned by other members (e.g. another learner's roadmap lesson chats)."""
    rows = (
        await db.execute(
            select(
                NodeModel.id,
                NodeModel.parent_id,
                NodeModel.role,
                NodeModel.content,
                NodeModel.metadata_payload,
                NodeModel.created_at,
            )
            .where(NodeModel.workspace_id == workspace_id)
            .order_by(NodeModel.created_at.asc(), NodeModel.id.asc())
        )
    ).all()
    parent_by_id = {row.id: row.parent_id for row in rows}

    private_roots = set(
        (
            await db.execute(
                select(TopicChat.chat_id)
                .join(Roadmap, Roadmap.id == TopicChat.roadmap_id)
                .where(
                    Roadmap.workspace_id == workspace_id,
                    TopicChat.owner_id != user_id,
                )
            )
        )
        .scalars()
        .all()
    )

    def root_of(node_id: str) -> str:
        current = node_id
        seen: set[str] = set()
        while True:
            if current in seen:
                return current
            seen.add(current)
            parent_id = parent_by_id.get(current)
            if not parent_id or parent_id not in parent_by_id:
                return current
            current = parent_id

    accessible: list[AccessibleNode] = []
    for row in rows:
        chat_id = root_of(row.id)
        if chat_id in private_roots:
            continue
        metadata = row.metadata_payload if isinstance(row.metadata_payload, dict) else {}
        raw_title = metadata.get("title") if isinstance(metadata.get("title"), str) else None
        title = _shorten(raw_title or row.content or "Untitled node", 80)
        accessible.append(
            AccessibleNode(
                id=row.id,
                chat_id=chat_id,
                role=row.role,
                content=row.content or "",
                title=title,
                created_at=row.created_at,
            )
        )
    return accessible


async def load_accessible_flashcards(
    db: AsyncSession, workspace_id: str, accessible_nodes: list[AccessibleNode]
) -> list[FlashcardModel]:
    accessible_ids = {node.id for node in accessible_nodes}
    cards = (
        (
            await db.execute(
                select(FlashcardModel)
                .where(FlashcardModel.workspace_id == workspace_id)
                .order_by(FlashcardModel.updated_at.asc(), FlashcardModel.id.asc())
            )
        )
        .scalars()
        .all()
    )
    return [card for card in cards if card.source_node_id in accessible_ids]


async def load_concept_node_map(
    db: AsyncSession, accessible_nodes: list[AccessibleNode]
) -> dict[str, list[str]]:
    if not accessible_nodes:
        return {}
    order = {node.id: index for index, node in enumerate(accessible_nodes)}
    rows = (
        await db.execute(
            select(node_concepts.c.concept_id, node_concepts.c.node_id).where(
                node_concepts.c.node_id.in_(order.keys())
            )
        )
    ).all()
    mapping: dict[str, list[str]] = {}
    for concept_id, node_id in rows:
        if node_id in order:
            mapping.setdefault(concept_id, []).append(node_id)
    for concept_id in mapping:
        mapping[concept_id].sort(key=lambda node_id: order[node_id])
    return mapping


def concept_is_due(concept: ConceptModel, now: datetime) -> bool:
    if concept.mastery_level in ("unexplored", "explored", "quizzed", "stale"):
        return True
    if concept.confidence_score < 0.8:
        return True
    if concept.last_reviewed_at is None:
        return True
    if concept.times_quizzed > concept.times_correct:
        return True
    reviewed: datetime = concept.last_reviewed_at
    if reviewed.tzinfo is None:
        reviewed = reviewed.replace(tzinfo=timezone.utc)
    return bool((now - reviewed).days >= DEFAULT_STALENESS_DAYS)


def concept_review_reason(concept: ConceptModel, now: datetime) -> str:
    if concept.last_reviewed_at is None:
        return "Not reviewed yet — a short review builds your baseline."
    reviewed = concept.last_reviewed_at
    if reviewed.tzinfo is None:
        reviewed = reviewed.replace(tzinfo=timezone.utc)
    if concept.mastery_level == "stale" or (now - reviewed).days >= DEFAULT_STALENESS_DAYS:
        return "Not reviewed in over two weeks — due for spaced review."
    if concept.times_quizzed > concept.times_correct:
        return "Missed in a recent quiz — a quick review will consolidate it."
    if concept.confidence_score < 0.5:
        return "Low confidence — review it to strengthen recall."
    return "Still building mastery — review to reinforce what you know."


async def load_due_concepts(
    db: AsyncSession, workspace_id: str, *, now: Optional[datetime] = None
) -> list[ConceptModel]:
    moment = now or utc_now()
    concepts = (
        (
            await db.execute(
                select(ConceptModel)
                .where(ConceptModel.workspace_id == workspace_id)
                .order_by(ConceptModel.name.asc(), ConceptModel.id.asc())
            )
        )
        .scalars()
        .all()
    )
    due = [concept for concept in concepts if concept_is_due(concept, moment)]
    epoch = datetime.min.replace(tzinfo=timezone.utc)

    def review_time(concept: ConceptModel) -> datetime:
        value = concept.last_reviewed_at or epoch
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    due.sort(
        key=lambda concept: (
            0
            if concept.mastery_level in ("stale", "unexplored", "explored", "quizzed")
            or concept.confidence_score < 0.8
            else 1,
            review_time(concept),
            concept.confidence_score,
            concept.name.casefold(),
            concept.id,
        )
    )
    return due


async def load_roadmap_info(
    db: AsyncSession, workspace_id: str, user_id: str
) -> Optional[RoadmapInfo]:
    roadmap = (
        await db.execute(select(Roadmap).where(Roadmap.workspace_id == workspace_id))
    ).scalar_one_or_none()
    if roadmap is None:
        return None
    revision_id = roadmap.current_revision_id
    if not revision_id:
        return None
    items = (
        (
            await db.execute(
                select(RevisionItem)
                .where(
                    RevisionItem.revision_id == revision_id,
                    RevisionItem.kind == "topic",
                    RevisionItem.participation == "active",
                )
                .order_by(RevisionItem.position.asc(), RevisionItem.item_id.asc())
            )
        )
        .scalars()
        .all()
    )
    topics: list[RoadmapTopic] = []
    for item in items:
        payload = item.payload if isinstance(item.payload, dict) else {}
        raw_title = payload.get("title")
        title = raw_title.strip() if isinstance(raw_title, str) and raw_title.strip() else item.item_id
        topics.append(RoadmapTopic(id=item.item_id, title=title, path=item.path))
    progress_rows = (
        (
            await db.execute(
                select(TopicProgress).where(
                    TopicProgress.roadmap_id == roadmap.id,
                    TopicProgress.owner_id == user_id,
                )
            )
        )
        .scalars()
        .all()
    )
    return RoadmapInfo(
        roadmap_id=roadmap.id,
        revision_id=revision_id,
        topics=topics,
        progress={row.topic_id: row.status for row in progress_rows},
    )


def _concept_target(
    workspace_id: str,
    concept_id: str,
    concept_node_map: dict[str, list[str]],
    node_by_id: dict[str, AccessibleNode],
) -> dict[str, Any]:
    target: dict[str, Any] = {"workspaceId": workspace_id, "conceptId": concept_id}
    linked_nodes = concept_node_map.get(concept_id, [])
    if linked_nodes and linked_nodes[0] in node_by_id:
        node = node_by_id[linked_nodes[0]]
        target["nodeId"] = node.id
        target["chatId"] = node.chat_id
    return target


def _flashcard_target(workspace_id: str, card: FlashcardModel, node: AccessibleNode) -> dict[str, Any]:
    return {
        "workspaceId": workspace_id,
        "flashcardId": card.id,
        "sourceNodeId": card.source_node_id,
        "nodeId": card.source_node_id,
        "chatId": node.chat_id,
    }


def _node_target(workspace_id: str, node: AccessibleNode) -> dict[str, Any]:
    return {"workspaceId": workspace_id, "nodeId": node.id, "chatId": node.chat_id}


def _topic_target(workspace_id: str, roadmap_id: str, topic_id: str) -> dict[str, Any]:
    return {"workspaceId": workspace_id, "roadmapId": roadmap_id, "topicId": topic_id}


@dataclass
class _Candidate:
    kind: str
    title: str
    reason: str
    minutes: int
    target_kind: str
    target_ref: dict[str, Any]

    @property
    def identity(self) -> tuple[str, str, str]:
        base = (self.kind, self.target_kind)
        for key in ("flashcardId", "conceptId", "topicId", "nodeId"):
            value = self.target_ref.get(key)
            if isinstance(value, str):
                return (*base, value)
        return (*base, self.title)


async def _build_candidates(
    db: AsyncSession,
    workspace_id: str,
    user_id: str,
    *,
    accessible_nodes: list[AccessibleNode],
    flashcards: list[FlashcardModel],
    due_concepts: list[ConceptModel],
    roadmap: Optional[RoadmapInfo],
    now: datetime,
) -> tuple[list[_Candidate], list[_Candidate], list[_Candidate], list[_Candidate]]:
    node_by_id = {node.id: node for node in accessible_nodes}
    concept_nodes = await load_concept_node_map(db, accessible_nodes)

    reviews: list[_Candidate] = []
    for concept in due_concepts:
        reviews.append(
            _Candidate(
                kind="review",
                title=_shorten(f"Review concept: {concept.name}", 255),
                reason=concept_review_reason(concept, now),
                minutes=5,
                target_kind="concept",
                target_ref=_concept_target(workspace_id, concept.id, concept_nodes, node_by_id),
            )
        )
    for card in flashcards:
        node = node_by_id.get(card.source_node_id)
        if node is None:
            continue
        reviews.append(
            _Candidate(
                kind="review",
                title=_shorten(f"Review flashcard: {card.question}", 255),
                reason=f"Due for review from “{node.title}”.",
                minutes=5,
                target_kind="flashcard",
                target_ref=_flashcard_target(workspace_id, card, node),
            )
        )

    assistant_nodes = [node for node in accessible_nodes if node.role == "assistant" and node.content.strip()]
    # Most recently created assistant messages first, stable tie-breaker by id.
    assistant_nodes.sort(key=lambda node: (node.created_at, node.id), reverse=True)
    lessons: list[_Candidate] = []
    for node in assistant_nodes[:3]:
        chat_title = node_by_id.get(node.chat_id, node).title
        lessons.append(
            _Candidate(
                kind="lesson",
                title=_shorten(f"Revisit: {node.title}", 255),
                reason=f"Recent lesson from “{chat_title}”.",
                minutes=10,
                target_kind="node",
                target_ref=_node_target(workspace_id, node),
            )
        )

    quizzes: list[_Candidate] = []
    if roadmap is not None:
        checks = (
            (
                await db.execute(
                    select(KnowledgeCheck)
                    .where(
                        KnowledgeCheck.owner_id == user_id,
                        KnowledgeCheck.roadmap_id == roadmap.roadmap_id,
                    )
                    .order_by(KnowledgeCheck.created_at.desc(), KnowledgeCheck.id.asc())
                    .limit(20)
                )
            )
            .scalars()
            .all()
        )
        for check in checks:
            title = roadmap.topic_title(check.topic_id)
            if not title:
                continue
            quizzes.append(
                _Candidate(
                    kind="quiz",
                    title=_shorten(f"Quick quiz on {title}", 255),
                    reason="Follow up on your recent knowledge check.",
                    minutes=5,
                    target_kind="topic",
                    target_ref=_topic_target(workspace_id, roadmap.roadmap_id, check.topic_id),
                )
            )
            break
    if not quizzes:
        quiz_concepts: list[ConceptModel] = list(due_concepts)
        if not quiz_concepts:
            quiz_concepts = list(
                (
                    await db.execute(
                        select(ConceptModel)
                        .where(ConceptModel.workspace_id == workspace_id)
                        .order_by(ConceptModel.updated_at.desc(), ConceptModel.id.asc())
                        .limit(5)
                    )
                )
                .scalars()
                .all()
            )
        if quiz_concepts:
            concept = quiz_concepts[0]
            quizzes.append(
                _Candidate(
                    kind="quiz",
                    title=_shorten(f"Quick quiz on {concept.name}", 255),
                    reason=f"Check your recall of {concept.name}.",
                    minutes=5,
                    target_kind="concept",
                    target_ref=_concept_target(workspace_id, concept.id, concept_nodes, node_by_id),
                )
            )
    if not quizzes and assistant_nodes:
        node = assistant_nodes[0]
        quizzes.append(
            _Candidate(
                kind="quiz",
                title=_shorten(f"Quick quiz on {node.title}", 255),
                reason="Test yourself on your most recent lesson.",
                minutes=5,
                target_kind="node",
                target_ref=_node_target(workspace_id, node),
            )
        )

    concepts_next: list[_Candidate] = []
    if roadmap is not None:
        ordered_topics = [t for t in roadmap.topics if t.path == "core"] + [
            t for t in roadmap.topics if t.path != "core"
        ]
        next_topic = next(
            (topic for topic in ordered_topics if roadmap.progress.get(topic.id) != "completed"),
            None,
        )
        if next_topic is not None:
            in_progress = roadmap.progress.get(next_topic.id) == "in_progress"
            concepts_next.append(
                _Candidate(
                    kind="concept",
                    title=_shorten(
                        f"{'Continue' if in_progress else 'Explore'}: {next_topic.title}", 255
                    ),
                    reason=(
                        f"Continue {next_topic.title} from your roadmap."
                        if in_progress
                        else "Next recommended topic in your roadmap."
                    ),
                    minutes=10,
                    target_kind="topic",
                    target_ref=_topic_target(workspace_id, roadmap.roadmap_id, next_topic.id),
                )
            )
    if not concepts_next:
        unexplored = (
            (
                await db.execute(
                    select(ConceptModel)
                    .where(
                        ConceptModel.workspace_id == workspace_id,
                        ConceptModel.mastery_level == "unexplored",
                    )
                    .order_by(ConceptModel.created_at.asc(), ConceptModel.id.asc())
                    .limit(5)
                )
            )
            .scalars()
            .all()
        )
        for concept in unexplored:
            concepts_next.append(
                _Candidate(
                    kind="concept",
                    title=_shorten(f"Explore concept: {concept.name}", 255),
                    reason="An unexplored concept already tracked in this workspace.",
                    minutes=10,
                    target_kind="concept",
                    target_ref=_concept_target(workspace_id, concept.id, concept_nodes, node_by_id),
                )
            )
            break

    return reviews, lessons, quizzes, concepts_next


def _allocate_minutes(candidates: list[_Candidate], available_minutes: int) -> list[tuple[_Candidate, int]]:
    if not candidates:
        return []
    total_desired = sum(candidate.minutes for candidate in candidates)
    if total_desired <= available_minutes:
        scale = available_minutes / total_desired
        allocated = [max(1, int(candidate.minutes * scale)) for candidate in candidates]
        remainder = available_minutes - sum(allocated)
        if remainder > 0:
            allocated[-1] += remainder
        return list(zip(candidates, allocated))

    chosen: list[tuple[_Candidate, int]] = []
    remaining = available_minutes
    for candidate in candidates:
        if remaining < 5:
            break
        minutes = min(candidate.minutes, remaining)
        if minutes < 5:
            continue
        chosen.append((candidate, minutes))
        remaining -= minutes
    return chosen


class StudyPlannerService:
    @classmethod
    async def generate_plan(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        available_minutes: Optional[int] = None,
    ) -> StudyPlan:
        if available_minutes is not None and not (
            STUDY_MINUTES_MIN <= available_minutes <= STUDY_MINUTES_MAX
        ):
            raise ValueError("available_minutes must be between 5 and 240")
        if available_minutes is None:
            prefs = await PreferencesService.get_or_create(db, user_id)
            available_minutes = compute_default_daily_minutes(prefs.default_study_hours)

        now = utc_now()
        accessible_nodes = await load_accessible_nodes(db, workspace_id, user_id)
        flashcards = await load_accessible_flashcards(db, workspace_id, accessible_nodes)
        due_concepts = await load_due_concepts(db, workspace_id, now=now)
        roadmap = await load_roadmap_info(db, workspace_id, user_id)
        reviews, lessons, quizzes, concepts_next = await _build_candidates(
            db,
            workspace_id,
            user_id,
            accessible_nodes=accessible_nodes,
            flashcards=flashcards,
            due_concepts=due_concepts,
            roadmap=roadmap,
            now=now,
        )

        ordered_selections: list[_Candidate] = []
        used: set[tuple[str, str, str]] = set()

        def pick(pool: list[_Candidate]) -> None:
            for candidate in pool:
                if candidate.identity in used:
                    continue
                ordered_selections.append(candidate)
                used.add(candidate.identity)
                return

        pick(reviews)
        pick(lessons)
        pick(quizzes)
        pick(concepts_next)
        pick(reviews)
        pick(lessons)

        allocated = _allocate_minutes(ordered_selections, available_minutes)
        total_minutes = sum(minutes for _, minutes in allocated)
        plan = StudyPlan(
            workspace_id=workspace_id,
            user_id=user_id,
            available_minutes=available_minutes,
            total_minutes=total_minutes,
            completed=False,
        )
        plan.items = [
            StudyPlanItem(
                position=index,
                kind=candidate.kind,
                title=candidate.title,
                reason=candidate.reason,
                minutes=minutes,
                target_kind=candidate.target_kind,
                target_ref=candidate.target_ref,
                completed=False,
            )
            for index, (candidate, minutes) in enumerate(allocated)
        ]
        db.add(plan)
        await db.flush()
        logger.info(
            "study_plan_generated",
            plan_id=plan.id,
            workspace_id=workspace_id,
            user_id=user_id,
            available_minutes=available_minutes,
            total_minutes=total_minutes,
            item_count=len(plan.items),
        )
        return plan

    @classmethod
    async def latest_plan(
        cls, db: AsyncSession, workspace_id: str, user_id: str, *, for_update: bool = False
    ) -> Optional[StudyPlan]:
        stmt = (
            select(StudyPlan)
            .where(
                StudyPlan.workspace_id == workspace_id,
                StudyPlan.user_id == user_id,
            )
            .order_by(StudyPlan.created_at.desc(), StudyPlan.id.desc())
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update()
        plan = (await db.execute(stmt)).scalar_one_or_none()
        if plan is not None:
            await db.refresh(plan, ["items"])
        return plan

    @classmethod
    async def get_owned_plan(
        cls, db: AsyncSession, workspace_id: str, user_id: str, plan_id: str
    ) -> Optional[StudyPlan]:
        stmt = (
            select(StudyPlan)
            .where(
                StudyPlan.id == plan_id,
                StudyPlan.workspace_id == workspace_id,
                StudyPlan.user_id == user_id,
            )
            .with_for_update()
        )
        plan = (await db.execute(stmt)).scalar_one_or_none()
        if plan is not None:
            await db.refresh(plan, ["items"])
        return plan

    @classmethod
    async def set_plan_completed(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        plan_id: str,
        completed: bool,
    ) -> Optional[StudyPlan]:
        plan = await cls.get_owned_plan(db, workspace_id, user_id, plan_id)
        if plan is None:
            return None
        plan.completed = completed
        plan.completed_at = utc_now() if completed else None
        await db.flush()
        await db.refresh(plan, ["items"])
        return plan

    @classmethod
    async def set_item_completed(
        cls,
        db: AsyncSession,
        workspace_id: str,
        user_id: str,
        plan_id: str,
        item_id: str,
        completed: bool,
    ) -> tuple[Optional[StudyPlan], bool]:
        plan = await cls.get_owned_plan(db, workspace_id, user_id, plan_id)
        if plan is None:
            return None, False
        item = next((entry for entry in plan.items if entry.id == item_id), None)
        if item is None:
            found = (
                await db.execute(
                    select(StudyPlanItem).where(
                        StudyPlanItem.id == item_id,
                        StudyPlanItem.plan_id == plan.id,
                    )
                )
            ).scalar_one_or_none()
            if found is None:
                return None, False
            item = found
        item.completed = completed
        item.completed_at = utc_now() if completed else None
        await db.flush()
        await db.refresh(plan, ["items"])
        return plan, True
