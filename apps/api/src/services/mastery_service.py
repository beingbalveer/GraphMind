import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import structlog
from models.workspace import ConceptModel, NodeModel, Workspace
from schemas.mastery import (
    ConceptCreate,
    ConceptMasteryDistribution,
    ConceptResponse,
    ConceptUpdate,
    ExplorationDepth,
    HeatmapDepthLevel,
    HeatmapLegend,
    HeatmapScaleBand,
    HeatmapThresholds,
    HeatTemperature,
    NodeHeatmapEntry,
    WorkspaceMasteryHeatmap,
    WorkspaceMasterySummary,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

logger = structlog.get_logger()

DEFAULT_STALENESS_DAYS = 14

# Heatmap temperature thresholds (0..1 heat score)
HEAT_COLD_MAX = 0.25
HEAT_COOL_MAX = 0.50
HEAT_WARM_MAX = 0.70

# Exploration depth thresholds (documented in FEATURE_RESEARCH §4.3)
SURFACE_MAX_QUESTIONS = 2
MODERATE_MIN_QUESTIONS = 3
DEEP_MIN_QUESTIONS = 5
MODERATE_MIN_BRANCHES = 1
DEEP_MIN_BRANCHES = 3

# Mastery level weights used inside the deterministic heat score
MASTERY_LEVEL_WEIGHTS: Dict[str, float] = {
    "unexplored": 0.0,
    "explored": 0.45,
    "quizzed": 0.7,
    "mastered": 1.0,
    "stale": 0.2,
}
MASTERY_LEVEL_PRIORITY: Dict[str, int] = {
    "unexplored": 0,
    "stale": 1,
    "explored": 2,
    "quizzed": 3,
    "mastered": 4,
}
DEPTH_RANK: Dict[ExplorationDepth, int] = {
    "surface": 0,
    "moderate": 1,
    "deep": 2,
    "mastered": 3,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_datetime(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return _ensure_utc(value)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return _ensure_utc(parsed)
    return None


def effective_mastery_level(
    concept: ConceptModel,
    now: datetime,
    staleness_days: int = DEFAULT_STALENESS_DAYS,
) -> str:
    """Apply the same staleness rule as the workspace mastery summary."""
    if (
        concept.last_reviewed_at is not None
        and (now - _ensure_utc(concept.last_reviewed_at)).days >= staleness_days
        and concept.mastery_level in ("mastered", "quizzed", "explored")
    ):
        return "stale"
    return concept.mastery_level


def spaced_repetition_signal(
    metadata: Optional[Dict[str, Any]],
) -> Tuple[bool, bool, Optional[datetime]]:
    """
    Read optional spaced-repetition metadata from a linked concept.

    Contract: concept.metadata.spacedRepetition may contain:
      - passed: bool (authoritative when present)
      - lastRating: numeric >= 3 or "good"/"easy" (fallback when passed is absent)
      - reviewedAt: ISO date/datetime string
    Missing or malformed metadata degrades to (present=False, passed=False, None).
    """
    if not isinstance(metadata, dict):
        return False, False, None
    payload = metadata.get("spacedRepetition")
    if payload is None:
        payload = metadata.get("spaced_repetition")
    if not isinstance(payload, dict):
        return False, False, None

    if "passed" in payload:
        passed = bool(payload.get("passed"))
    else:
        rating = payload.get("lastRating", payload.get("last_rating"))
        if isinstance(rating, (int, float)) and not isinstance(rating, bool):
            passed = rating >= 3
        elif isinstance(rating, str):
            passed = rating.strip().lower() in {"good", "easy", "3", "4", "5"}
        else:
            passed = False

    reviewed_at = _parse_datetime(payload.get("reviewedAt") or payload.get("reviewed_at"))
    return True, passed, reviewed_at


def temperature_for_score(score: float) -> HeatTemperature:
    if score < HEAT_COLD_MAX:
        return "cold"
    if score < HEAT_COOL_MAX:
        return "cool"
    if score < HEAT_WARM_MAX:
        return "warm"
    return "hot"


def compute_exploration_depth(
    questions_asked: int,
    branch_count: int,
    quiz_completed: bool,
    spaced_repetition_passed: bool,
) -> ExplorationDepth:
    """
    Deterministic depth thresholds from FEATURE_RESEARCH §4.3:
    - Surface: 1-2 questions
    - Moderate: 3-5 questions or 1-2 branches
    - Deep: 5+ questions, 3+ branches, or a completed quiz
    - Mastered: deep + passed spaced-repetition review
    """
    deep = (
        questions_asked >= DEEP_MIN_QUESTIONS
        or branch_count >= DEEP_MIN_BRANCHES
        or quiz_completed
    )
    if deep and spaced_repetition_passed:
        return "mastered"
    if deep:
        return "deep"
    if questions_asked >= MODERATE_MIN_QUESTIONS or branch_count >= MODERATE_MIN_BRANCHES:
        return "moderate"
    return "surface"


def recency_label(
    last_interaction_at: Optional[datetime],
    now: datetime,
    staleness_days: int = DEFAULT_STALENESS_DAYS,
) -> str:
    if last_interaction_at is None:
        return "no recorded interaction"
    days = max(0.0, (now - _ensure_utc(last_interaction_at)).total_seconds() / 86400.0)
    if days <= 3:
        return "fresh (last 3 days)"
    if days <= staleness_days:
        return "recent"
    return f"stale ({int(days)} days since last interaction)"


def recency_factor(
    last_interaction_at: Optional[datetime],
    now: datetime,
    staleness_days: int = DEFAULT_STALENESS_DAYS,
) -> float:
    if last_interaction_at is None:
        return 0.85
    days = max(0.0, (now - _ensure_utc(last_interaction_at)).total_seconds() / 86400.0)
    if days <= 3:
        return 1.0
    if days <= staleness_days:
        return 0.9
    return 0.6


def compute_heat_score(
    *,
    questions_asked: int,
    branch_count: int,
    mastery_component: float,
    quiz_completed: bool,
    quiz_accuracy: Optional[float],
    spaced_repetition_present: bool,
    spaced_repetition_passed: bool,
    recency: float,
) -> float:
    questions_component = min(1.0, max(0, questions_asked) / 5.0)
    branch_component = min(1.0, max(0, branch_count) / 2.0)
    mastery = max(0.0, min(1.0, mastery_component))
    quiz = 0.0
    if quiz_completed and quiz_accuracy is not None:
        quiz = max(0.0, min(1.0, quiz_accuracy))
    if spaced_repetition_passed:
        sr_component = 1.0
    elif spaced_repetition_present:
        sr_component = 0.5
    else:
        sr_component = 0.0
    base = (
        0.45 * questions_component
        + 0.10 * branch_component
        + 0.15 * mastery
        + 0.20 * quiz
        + 0.10 * sr_component
    )
    return round(max(0.0, min(1.0, base * recency)), 4)


def build_heatmap_legend() -> HeatmapLegend:
    return HeatmapLegend(
        scale=[
            HeatmapScaleBand(
                temperature="cold",
                label="Cold",
                min_score=0.0,
                max_score=HEAT_COLD_MAX,
                description="Unexplored — little or no persisted practice yet.",
            ),
            HeatmapScaleBand(
                temperature="cool",
                label="Cool",
                min_score=HEAT_COLD_MAX,
                max_score=HEAT_COOL_MAX,
                description="Familiar — some questions or early concept exploration.",
            ),
            HeatmapScaleBand(
                temperature="warm",
                label="Warm",
                min_score=HEAT_COOL_MAX,
                max_score=HEAT_WARM_MAX,
                description="Practiced — repeated exploration, branches, or quiz work.",
            ),
            HeatmapScaleBand(
                temperature="hot",
                label="Hot",
                min_score=HEAT_WARM_MAX,
                max_score=None,
                description="Mastered — deep exploration with strong quiz/review signals.",
            ),
        ],
        depth_levels=[
            HeatmapDepthLevel(
                depth="surface",
                label="Surface",
                description="1–2 questions asked in the lineage; still skimming.",
            ),
            HeatmapDepthLevel(
                depth="moderate",
                label="Moderate",
                description="3–5 questions or 1–2 branches explored.",
            ),
            HeatmapDepthLevel(
                depth="deep",
                label="Deep",
                description="5+ questions, 3+ branches, or a completed quiz.",
            ),
            HeatmapDepthLevel(
                depth="mastered",
                label="Mastered",
                description="Deep exploration plus a passed spaced-repetition review.",
            ),
        ],
        thresholds=HeatmapThresholds(
            cold_max=HEAT_COLD_MAX,
            cool_max=HEAT_COOL_MAX,
            warm_max=HEAT_WARM_MAX,
            surface_max_questions=SURFACE_MAX_QUESTIONS,
            moderate_min_questions=MODERATE_MIN_QUESTIONS,
            deep_min_questions=DEEP_MIN_QUESTIONS,
            moderate_min_branches=MODERATE_MIN_BRANCHES,
            deep_min_branches=DEEP_MIN_BRANCHES,
        ),
    )


def _lineage_question_count(
    node_id: str,
    nodes_by_id: Dict[str, NodeModel],
) -> int:
    count = 0
    current_id: Optional[str] = node_id
    visited: set[str] = set()
    while current_id and current_id not in visited:
        visited.add(current_id)
        node = nodes_by_id.get(current_id)
        if node is None:
            break
        if node.role == "user":
            count += 1
        current_id = node.parent_id
    return count


def _subtree_branch_counts(
    children_by_parent: Dict[Optional[str], List[str]],
) -> Dict[str, int]:
    """Count distinct child branch edges inside each node's descendant subtree."""
    memo: Dict[str, int] = {}
    visiting: set[str] = set()
    roots: List[str] = []
    for child_ids in children_by_parent.values():
        roots.extend(child_ids)
    roots.extend(children_by_parent.get(None, []))

    for root in roots:
        if root in memo:
            continue
        stack: List[tuple[str, bool]] = [(root, False)]
        while stack:
            node_id, expanded = stack.pop()
            if node_id in memo:
                continue
            children = children_by_parent.get(node_id, [])
            if expanded:
                total = 0
                for child_id in children:
                    total += memo.get(child_id, 0)
                if len(children) >= 2:
                    total += len(children)
                memo[node_id] = total
                visiting.discard(node_id)
                continue
            if node_id in visiting:
                continue
            visiting.add(node_id)
            stack.append((node_id, True))
            for child_id in children:
                if child_id not in memo and child_id not in visiting:
                    stack.append((child_id, False))
    return memo


def _entry_for_node(
    node: NodeModel,
    *,
    nodes_by_id: Dict[str, NodeModel],
    branch_counts: Dict[str, int],
    concepts_by_node: Dict[str, List[ConceptModel]],
    now: datetime,
    staleness_days: int,
) -> NodeHeatmapEntry:
    linked = concepts_by_node.get(node.id, [])
    linked_sorted = sorted(linked, key=lambda c: (c.name.lower(), c.id))
    questions_asked = _lineage_question_count(node.id, nodes_by_id)
    branch_count = branch_counts.get(node.id, 0)

    concept_ids = [c.id for c in linked_sorted]
    concept_names = [c.name for c in linked_sorted]
    times_quizzed = sum(c.times_quizzed or 0 for c in linked_sorted)
    times_correct = sum(c.times_correct or 0 for c in linked_sorted)
    quiz_completed = times_quizzed > 0
    quiz_accuracy = (
        round(times_correct / times_quizzed, 4) if times_quizzed > 0 else None
    )

    effective_levels = [
        effective_mastery_level(c, now, staleness_days) for c in linked_sorted
    ]
    if effective_levels:
        mastery_component = sum(
            MASTERY_LEVEL_WEIGHTS.get(level, 0.0) for level in effective_levels
        ) / len(effective_levels)
        mastery_level: Optional[str] = max(
            effective_levels,
            key=lambda level: MASTERY_LEVEL_PRIORITY.get(level, 0),
        )
        confidence_score = round(
            sum(c.confidence_score or 0.0 for c in linked_sorted) / len(linked_sorted),
            4,
        )
    else:
        mastery_component = 0.0
        mastery_level = None
        confidence_score = 0.0

    sr_present = False
    sr_passed = False
    last_candidates: List[datetime] = []
    node_timestamp = node.updated_at or node.created_at
    if node_timestamp is not None:
        last_candidates.append(_ensure_utc(node_timestamp))
    for concept in linked_sorted:
        present, passed, reviewed_at = spaced_repetition_signal(concept.metadata_payload)
        sr_present = sr_present or present
        sr_passed = sr_passed or passed
        if concept.last_reviewed_at is not None:
            last_candidates.append(_ensure_utc(concept.last_reviewed_at))
        if concept.updated_at is not None:
            last_candidates.append(_ensure_utc(concept.updated_at))
        if reviewed_at is not None:
            last_candidates.append(reviewed_at)
    last_interaction_at = max(last_candidates) if last_candidates else None

    heat_score = compute_heat_score(
        questions_asked=questions_asked,
        branch_count=branch_count,
        mastery_component=mastery_component,
        quiz_completed=quiz_completed,
        quiz_accuracy=quiz_accuracy,
        spaced_repetition_present=sr_present,
        spaced_repetition_passed=sr_passed,
        recency=recency_factor(last_interaction_at, now, staleness_days),
    )
    temperature = temperature_for_score(heat_score)
    depth = compute_exploration_depth(
        questions_asked=questions_asked,
        branch_count=branch_count,
        quiz_completed=quiz_completed,
        spaced_repetition_passed=sr_passed,
    )

    depth_signals: List[str] = []
    if questions_asked > 0:
        suffix = "" if questions_asked == 1 else "s"
        depth_signals.append(f"{questions_asked} question{suffix} in lineage")
    if branch_count > 0:
        branch_word = "branch" if branch_count == 1 else "branches"
        depth_signals.append(f"{branch_count} {branch_word} explored")
    if quiz_completed and quiz_accuracy is not None:
        depth_signals.append(f"quiz completed ({round(quiz_accuracy * 100)}% accuracy)")
    if sr_passed:
        depth_signals.append("spaced repetition passed")
    elif sr_present:
        depth_signals.append("spaced repetition present (not passed)")
    if not depth_signals:
        depth_signals.append("no persisted exploration signals yet")

    if linked_sorted:
        concept_part = (
            f"{len(linked_sorted)} linked concept"
            f"{'' if len(linked_sorted) == 1 else 's'}, "
            f"{mastery_level or 'unexplored'} at {round(confidence_score * 100)}% confidence"
        )
    else:
        concept_part = "no linked concepts"
    heat_rationale = (
        f"{questions_asked} question{'' if questions_asked == 1 else 's'} in lineage, "
        f"{branch_count} branch{'es' if branch_count != 1 else ''}, "
        f"{concept_part}, {recency_label(last_interaction_at, now, staleness_days)}; "
        f"{temperature.capitalize()} ({round(heat_score * 100)}% heat)"
    )

    return NodeHeatmapEntry(
        node_id=node.id,
        temperature=temperature,
        heat_score=heat_score,
        depth=depth,
        questions_asked=questions_asked,
        branch_count=branch_count,
        concept_ids=concept_ids,
        concept_names=concept_names,
        mastery_level=mastery_level,
        confidence_score=confidence_score,
        quiz_completed=quiz_completed,
        quiz_accuracy=quiz_accuracy,
        spaced_repetition_present=sr_present,
        spaced_repetition_passed=sr_passed,
        last_interaction_at=last_interaction_at,
        depth_signals=depth_signals,
        heat_rationale=heat_rationale,
    )


def build_workspace_heatmap_entries(
    nodes: Sequence[NodeModel],
    concepts: Sequence[ConceptModel],
    *,
    now: datetime,
    staleness_days: int = DEFAULT_STALENESS_DAYS,
) -> Dict[str, NodeHeatmapEntry]:
    """Pure deterministic heatmap/depth aggregation shared by mastery and curator."""
    nodes_by_id = {node.id: node for node in nodes}
    children_by_parent: Dict[Optional[str], List[str]] = defaultdict(list)
    for node in nodes:
        if node.parent_id and node.parent_id in nodes_by_id:
            children_by_parent[node.parent_id].append(node.id)
        else:
            children_by_parent[None].append(node.id)
    branch_counts = _subtree_branch_counts(children_by_parent)

    concepts_by_node: Dict[str, List[ConceptModel]] = defaultdict(list)
    for concept in concepts:
        for node in concept.nodes or []:
            if node.id in nodes_by_id:
                concepts_by_node[node.id].append(concept)

    entries: Dict[str, NodeHeatmapEntry] = {}
    for node in sorted(nodes, key=lambda n: (n.created_at, n.id)):
        entries[node.id] = _entry_for_node(
            node,
            nodes_by_id=nodes_by_id,
            branch_counts=branch_counts,
            concepts_by_node=concepts_by_node,
            now=now,
            staleness_days=staleness_days,
        )
    return entries


def _to_concept_response(concept: ConceptModel) -> ConceptResponse:
    node_ids = [n.id for n in concept.nodes] if concept.nodes else []
    return ConceptResponse(
        id=concept.id,
        workspace_id=concept.workspace_id,
        name=concept.name,
        description=concept.description,
        mastery_level=concept.mastery_level,
        confidence_score=round(concept.confidence_score, 4),
        times_quizzed=concept.times_quizzed,
        times_correct=concept.times_correct,
        last_reviewed_at=concept.last_reviewed_at,
        created_at=concept.created_at,
        updated_at=concept.updated_at,
        metadata=concept.metadata_payload or {},
        node_ids=node_ids,
    )


class MasteryService:
    """
    Service managing user knowledge profiles, concept mastery levels,
    and visual heatmap data.
    """

    @staticmethod
    async def get_workspace_mastery_summary(
        db: AsyncSession,
        workspace_id: str,
        staleness_days: int = DEFAULT_STALENESS_DAYS,
    ) -> WorkspaceMasterySummary:
        """
        Calculates and aggregates the mastery profile for a workspace,
        evaluating staleness and concept distribution.
        """
        stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(ConceptModel.workspace_id == workspace_id)
            .order_by(ConceptModel.name.asc())
        )
        result = await db.execute(stmt)
        concepts = list(result.scalars().all())

        now = _utc_now()
        dist = ConceptMasteryDistribution()
        total_score = 0.0
        responses: List[ConceptResponse] = []

        for c in concepts:
            # Check for staleness based on elapsed time since last review
            is_stale = False
            if (
                c.last_reviewed_at is not None
                and (now - c.last_reviewed_at).days >= staleness_days
                and c.mastery_level in ("mastered", "quizzed", "explored")
            ):
                is_stale = True

            effective_level = "stale" if is_stale else c.mastery_level

            # Update distribution
            if effective_level == "mastered":
                dist.mastered += 1
            elif effective_level == "quizzed":
                dist.quizzed += 1
            elif effective_level == "explored":
                dist.explored += 1
            elif effective_level == "stale":
                dist.stale += 1
            else:
                dist.unexplored += 1

            total_score += c.confidence_score
            responses.append(_to_concept_response(c))

        total_count = len(concepts)
        overall_score = round(total_score / total_count, 4) if total_count > 0 else 0.0

        # Top mastered concepts (highest confidence, mastered status)
        top_mastered = sorted(
            [r for r in responses if r.mastery_level == "mastered" or r.confidence_score >= 0.8],
            key=lambda x: x.confidence_score,
            reverse=True,
        )[:5]

        # Concepts needing review (stale, low confidence, or tested incorrectly)
        needing_review = sorted(
            [
                r
                for r in responses
                if r.mastery_level in ("stale", "explored", "quizzed")
                and r.confidence_score < 0.8
            ],
            key=lambda x: (x.confidence_score, x.last_reviewed_at or datetime.min.replace(tzinfo=timezone.utc)),
        )[:5]

        return WorkspaceMasterySummary(
            workspace_id=workspace_id,
            total_concepts=total_count,
            overall_score=overall_score,
            distribution=dist,
            top_mastered=top_mastered,
            needing_review=needing_review,
            concepts=responses,
        )

    @staticmethod
    async def get_workspace_heatmap(
        db: AsyncSession,
        workspace_id: str,
        staleness_days: int = DEFAULT_STALENESS_DAYS,
    ) -> WorkspaceMasteryHeatmap:
        """
        Build the persisted per-node mastery heatmap and exploration-depth
        aggregation for a workspace. Missing nodes/concepts degrade safely to
        cold/surface defaults rather than failing.
        """
        ws_stmt = select(Workspace).where(Workspace.id == workspace_id)
        ws_res = await db.execute(ws_stmt)
        if not ws_res.scalar_one_or_none():
            raise ValueError(f"Workspace '{workspace_id}' not found")

        nodes_stmt = (
            select(NodeModel)
            .where(NodeModel.workspace_id == workspace_id)
            .order_by(NodeModel.created_at.asc(), NodeModel.id.asc())
        )
        nodes_res = await db.execute(nodes_stmt)
        nodes = list(nodes_res.scalars().all())

        concepts_stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(ConceptModel.workspace_id == workspace_id)
            .order_by(ConceptModel.name.asc())
        )
        concepts_res = await db.execute(concepts_stmt)
        concepts = list(concepts_res.scalars().all())

        now = _utc_now()
        entries = build_workspace_heatmap_entries(
            nodes,
            concepts,
            now=now,
            staleness_days=staleness_days,
        )
        logger.info(
            "Computed workspace mastery heatmap",
            workspace_id=workspace_id,
            node_count=len(entries),
            staleness_days=staleness_days,
        )
        return WorkspaceMasteryHeatmap(
            workspace_id=workspace_id,
            generated_at=now,
            staleness_days=staleness_days,
            nodes=entries,
            legend=build_heatmap_legend(),
        )

    @staticmethod
    async def get_workspace_concepts(
        db: AsyncSession,
        workspace_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> List[ConceptResponse]:
        """
        List concepts for a workspace with pagination.
        """
        stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(ConceptModel.workspace_id == workspace_id)
            .order_by(ConceptModel.name.asc())
            .offset(offset)
            .limit(limit)
        )
        result = await db.execute(stmt)
        return [_to_concept_response(c) for c in result.scalars().all()]

    @staticmethod
    async def get_concept(
        db: AsyncSession,
        concept_id: str,
    ) -> Optional[ConceptResponse]:
        """
        Fetch a single concept by ID.
        """
        stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(ConceptModel.id == concept_id)
        )
        result = await db.execute(stmt)
        concept = result.scalar_one_or_none()
        if not concept:
            return None
        return _to_concept_response(concept)

    @staticmethod
    async def create_or_get_concept(
        db: AsyncSession,
        workspace_id: str,
        data: ConceptCreate,
    ) -> ConceptResponse:
        """
        Create a new concept or return existing concept with same name in workspace.
        Optionally links provided node IDs.
        """
        # Check if workspace exists
        ws_stmt = select(Workspace).where(Workspace.id == workspace_id)
        ws_res = await db.execute(ws_stmt)
        if not ws_res.scalar_one_or_none():
            raise ValueError(f"Workspace '{workspace_id}' not found")

        # Check for existing concept by name
        clean_name = data.name.strip()
        stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(
                ConceptModel.workspace_id == workspace_id,
                func.lower(ConceptModel.name) == clean_name.lower(),
            )
        )
        result = await db.execute(stmt)
        concept = result.scalar_one_or_none()

        if concept:
            # Concept already exists; link new nodes if any
            if data.node_ids:
                existing_node_ids = {n.id for n in concept.nodes}
                new_node_ids = [nid for nid in data.node_ids if nid not in existing_node_ids]
                if new_node_ids:
                    nodes_stmt = select(NodeModel).where(
                        NodeModel.id.in_(new_node_ids),
                        NodeModel.workspace_id == workspace_id,
                    )
                    nodes_res = await db.execute(nodes_stmt)
                    concept.nodes.extend(nodes_res.scalars().all())
                    await db.flush()
            return _to_concept_response(concept)

        # Create new concept
        concept_id = data.id or f"concept_{uuid.uuid4().hex[:12]}"
        concept = ConceptModel(
            id=concept_id,
            workspace_id=workspace_id,
            name=clean_name,
            description=data.description,
            mastery_level=data.mastery_level,
            confidence_score=data.confidence_score,
            times_quizzed=data.times_quizzed,
            times_correct=data.times_correct,
            last_reviewed_at=_utc_now(),
            metadata_payload=data.metadata or {},
        )

        if data.node_ids:
            nodes_stmt = select(NodeModel).where(
                NodeModel.id.in_(data.node_ids),
                NodeModel.workspace_id == workspace_id,
            )
            nodes_res = await db.execute(nodes_stmt)
            concept.nodes = list(nodes_res.scalars().all())

        db.add(concept)
        await db.flush()
        await db.refresh(concept, ["nodes"])
        logger.info("Created concept", concept_id=concept.id, name=concept.name, workspace_id=workspace_id)
        return _to_concept_response(concept)

    @staticmethod
    async def update_concept(
        db: AsyncSession,
        concept_id: str,
        data: ConceptUpdate,
    ) -> Optional[ConceptResponse]:
        """
        Update concept fields, or register quiz feedback with automatic mastery score recalculation.
        """
        stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(ConceptModel.id == concept_id)
        )
        result = await db.execute(stmt)
        concept = result.scalar_one_or_none()
        if not concept:
            return None

        # Process quiz result feedback
        if data.quiz_result is not None:
            concept.times_quizzed += 1
            if data.quiz_result:
                concept.times_correct += 1

            # Recalculate confidence score
            score = concept.times_correct / concept.times_quizzed
            concept.confidence_score = round(score, 4)

            # Auto-assign mastery level based on quiz performance
            if concept.confidence_score >= 0.8 and concept.times_quizzed >= 2:
                concept.mastery_level = "mastered"
            elif concept.confidence_score >= 0.5:
                concept.mastery_level = "quizzed"
            elif concept.confidence_score > 0.0:
                concept.mastery_level = "explored"
            else:
                concept.mastery_level = "explored"

            concept.last_reviewed_at = _utc_now()

        # Explicit confidence score update
        if data.confidence_score is not None:
            concept.confidence_score = data.confidence_score
            concept.last_reviewed_at = _utc_now()
            if data.mastery_level is None:
                if concept.confidence_score >= 0.8:
                    concept.mastery_level = "mastered"
                elif concept.confidence_score >= 0.5:
                    concept.mastery_level = "quizzed"
                elif concept.confidence_score > 0.0:
                    concept.mastery_level = "explored"
                else:
                    concept.mastery_level = "unexplored"

        if data.mastery_level is not None:
            concept.mastery_level = data.mastery_level
        if data.name is not None:
            concept.name = data.name.strip()
        if data.description is not None:
            concept.description = data.description
        if data.times_quizzed is not None:
            concept.times_quizzed = data.times_quizzed
        if data.times_correct is not None:
            concept.times_correct = data.times_correct
        if data.metadata is not None:
            merged = {**(concept.metadata_payload or {}), **data.metadata}
            concept.metadata_payload = merged

        await db.flush()
        return _to_concept_response(concept)

    @staticmethod
    async def link_node_concepts(
        db: AsyncSession,
        node_id: str,
        concept_ids: List[str],
    ) -> List[ConceptResponse]:
        """
        Link a conversation node to one or more concepts.
        """
        node_stmt = (
            select(NodeModel)
            .options(selectinload(NodeModel.concepts))
            .where(NodeModel.id == node_id)
        )
        node_res = await db.execute(node_stmt)
        node = node_res.scalar_one_or_none()
        if not node:
            raise ValueError(f"Node '{node_id}' not found")

        # Fetch concepts
        concepts_stmt = (
            select(ConceptModel)
            .options(selectinload(ConceptModel.nodes))
            .where(
                ConceptModel.id.in_(concept_ids),
                ConceptModel.workspace_id == node.workspace_id,
            )
        )
        concepts_res = await db.execute(concepts_stmt)
        concepts = list(concepts_res.scalars().all())

        existing_concept_ids = {c.id for c in node.concepts}
        for c in concepts:
            if c.id not in existing_concept_ids:
                node.concepts.append(c)

        await db.flush()
        logger.info("Linked node to concepts", node_id=node_id, count=len(concepts))
        return [_to_concept_response(c) for c in concepts]

    @staticmethod
    async def get_node_concepts(
        db: AsyncSession,
        node_id: str,
    ) -> List[ConceptResponse]:
        """
        Fetch all concepts associated with a given node.
        """
        node_stmt = (
            select(NodeModel)
            .options(
                selectinload(NodeModel.concepts).selectinload(ConceptModel.nodes)
            )
            .where(NodeModel.id == node_id)
        )
        node_res = await db.execute(node_stmt)
        node = node_res.scalar_one_or_none()
        if not node:
            return []
        return [_to_concept_response(c) for c in node.concepts]

    @staticmethod
    async def delete_concept(
        db: AsyncSession,
        concept_id: str,
    ) -> bool:
        """
        Delete a concept by ID.
        """
        stmt = select(ConceptModel).where(ConceptModel.id == concept_id)
        result = await db.execute(stmt)
        concept = result.scalar_one_or_none()
        if not concept:
            return False
        await db.delete(concept)
        await db.flush()
        logger.info("Deleted concept", concept_id=concept_id)
        return True
