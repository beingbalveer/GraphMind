import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

import structlog
from models.weekly_report import (
    WeeklyKnowledgeReportItemModel,
    WeeklyKnowledgeReportModel,
)
from models.workspace import ConceptModel, EdgeModel, NodeModel, Workspace, node_concepts
from schemas.curator import KnowledgeGap
from schemas.mastery import ConceptResponse
from schemas.weekly_report import (
    WeeklyKnowledgeReportResponse,
    WeeklyReportAction,
    WeeklyReportActionResponse,
    WeeklyReportInsight,
    WeeklyReportItemResponse,
)
from schemas.workspace import NodeCreate
from services.curator_service import (
    DOMAIN_CONCEPTS_CATALOG,
    CuratorService,
    DomainConcept,
)
from services.mastery_service import DEFAULT_STALENESS_DAYS, MasteryService
from services.workspace_service import WorkspaceService
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

MAX_GAPS = 5
MAX_CONNECTIONS = 5
MAX_SHALLOW = 5

ACTION_ITEM_TYPE: Dict[str, str] = {
    "adopt_gap": "knowledge_gap",
    "create_link": "connection_suggestion",
    "explore": "shallow_exploration",
}
ACTION_STATUS: Dict[str, str] = {
    "adopt_gap": "adopted",
    "create_link": "linked",
    "explore": "explored",
}
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about", "your",
    "you", "are", "was", "were", "have", "has", "had", "but", "not", "can", "will",
    "how", "what", "when", "where", "which", "who", "why", "its", "their", "they",
    "them", "then", "than", "also", "more", "most", "some", "any", "all", "use",
    "using", "used", "one", "two", "our", "out", "over", "under", "between",
}


class WeeklyReportError(Exception):
    pass


class WeeklyReportNotFoundError(WeeklyReportError):
    pass


class WeeklyReportValidationError(WeeklyReportError):
    pass


class WeeklyReportConflictError(WeeklyReportError):
    pass


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _tokens(text: Optional[str]) -> Set[str]:
    if not text:
        return set()
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word for word in words if len(word) >= 3 and word not in STOPWORDS}


def _cosine(a: Any, b: Any) -> Optional[float]:
    if a is None or b is None:
        return None
    try:
        vec_a = [float(x) for x in a]
        vec_b = [float(x) for x in b]
    except (TypeError, ValueError):
        return None
    if not vec_a or len(vec_a) != len(vec_b):
        return None
    dot = sum(x * y for x, y in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(x * x for x in vec_a))
    norm_b = math.sqrt(sum(y * y for y in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return dot / (norm_a * norm_b)


def _node_title(node: NodeModel) -> str:
    metadata = node.metadata_payload if isinstance(node.metadata_payload, dict) else {}
    title = metadata.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()[:120]
    text = (node.content or "").strip()
    if not text:
        return "Untitled node"
    first_line = text.splitlines()[0]
    return first_line[:80] + ("…" if len(first_line) > 80 else "")


def _node_preview(node: NodeModel) -> str:
    text = (node.content or "").strip()
    if len(text) > 200:
        return text[:200] + "…"
    return text


class WeeklyReportService:
    @classmethod
    def current_week_start(cls, now: Optional[datetime] = None) -> datetime:
        reference = _aware(now or _utc_now())
        monday = reference.date() - timedelta(days=reference.weekday())
        return datetime(monday.year, monday.month, monday.day, tzinfo=timezone.utc)

    @classmethod
    def _item_response(cls, row: Any) -> WeeklyReportItemResponse:
        return WeeklyReportItemResponse(
            id=row.id,
            report_id=row.report_id,
            type=row.item_type,  # type: ignore[arg-type]
            status=row.status,  # type: ignore[arg-type]
            position=row.position,
            payload=dict(row.payload or {}),
            rationale=row.rationale or "",
            acted_at=row.acted_at,
            action_result=dict(row.action_result) if row.action_result else None,
        )

    @classmethod
    async def _report_response(cls, db: AsyncSession, report_row: Any) -> WeeklyKnowledgeReportResponse:
        item_rows = list(
            (
                await db.execute(
                    select(WeeklyKnowledgeReportItemModel)
                    .where(WeeklyKnowledgeReportItemModel.report_id == report_row.id)
                    .order_by(
                        WeeklyKnowledgeReportItemModel.position.asc(),
                        WeeklyKnowledgeReportItemModel.id.asc(),
                    )
                )
            ).scalars().all()
        )
        week_start = _aware(report_row.week_start)
        return WeeklyKnowledgeReportResponse(
            id=report_row.id,
            workspace_id=report_row.workspace_id,
            week_start=week_start,
            week_end=week_start + timedelta(days=6),
            generated_at=report_row.generated_at,
            dismissed_at=report_row.dismissed_at,
            dismissed=report_row.dismissed_at is not None,
            insight=(
                WeeklyReportInsight.model_validate(report_row.insight)
                if report_row.insight
                else None
            ),
            items=[cls._item_response(row) for row in item_rows],
        )

    @classmethod
    async def _find_report(
        cls,
        db: AsyncSession,
        workspace_id: str,
        week_start: datetime,
    ) -> Optional[WeeklyKnowledgeReportModel]:
        return (
            await db.execute(
                select(WeeklyKnowledgeReportModel).where(
                    WeeklyKnowledgeReportModel.workspace_id == workspace_id,
                    WeeklyKnowledgeReportModel.week_start == week_start,
                )
            )
        ).scalar_one_or_none()

    @classmethod
    async def _require_report(
        cls,
        db: AsyncSession,
        workspace_id: str,
        report_id: str,
        *,
        lock: bool = False,
    ) -> WeeklyKnowledgeReportModel:
        stmt = select(WeeklyKnowledgeReportModel).where(
            WeeklyKnowledgeReportModel.id == report_id,
            WeeklyKnowledgeReportModel.workspace_id == workspace_id,
        )
        if lock:
            stmt = stmt.with_for_update()
        report_row = (await db.execute(stmt)).scalar_one_or_none()
        if not report_row:
            raise WeeklyReportNotFoundError(
                f"Weekly report '{report_id}' not found in workspace '{workspace_id}'"
            )
        return report_row

    @classmethod
    def _gap_items(cls, gaps: List[KnowledgeGap]) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        for gap in gaps[:MAX_GAPS]:
            items.append(
                {
                    "item_type": "knowledge_gap",
                    "rationale": gap.rationale,
                    "payload": {
                        "gapId": gap.id,
                        "conceptName": gap.concept_name,
                        "domain": gap.domain,
                        "severity": gap.severity,
                        "status": gap.status,
                        "dependentConcepts": list(gap.dependent_concepts),
                        "suggestedAction": gap.suggested_action,
                        "foundationalImportance": gap.foundational_importance,
                        "prerequisiteIds": list(gap.prerequisite_ids),
                    },
                }
            )
        return items

    @classmethod
    def _build_node_context(
        cls,
        node: NodeModel,
        concepts_by_node: Dict[str, List[ConceptResponse]],
    ) -> Dict[str, Any]:
        linked = concepts_by_node.get(node.id, [])
        concept_ids = {concept.id for concept in linked}
        domain_ids: Set[str] = set()
        domains: Set[str] = set()
        for concept in linked:
            metadata = concept.metadata if isinstance(concept.metadata, dict) else {}
            domain_id = metadata.get("domain_concept_id")
            domain = metadata.get("domain")
            matched = CuratorService.find_matching_domain_concept(concept.name)
            if not domain_id and matched:
                domain_id = matched.id
            if not domain and matched:
                domain = matched.domain
            if isinstance(domain_id, str) and domain_id:
                domain_ids.add(domain_id)
            if isinstance(domain, str) and domain:
                domains.add(domain)
        if not domain_ids and not domains:
            content_lower = (node.content or "").lower()
            if content_lower:
                for domain_concept in DOMAIN_CONCEPTS_CATALOG:
                    if domain_concept.name.lower() in content_lower or any(
                        len(alias) >= 4 and alias.lower() in content_lower
                        for alias in domain_concept.aliases
                    ):
                        domain_ids.add(domain_concept.id)
                        domains.add(domain_concept.domain)
        return {
            "node": node,
            "concept_ids": concept_ids,
            "domain_ids": domain_ids,
            "domains": domains,
            "tokens": _tokens(node.content),
            "embedding": node.embedding,
        }

    @classmethod
    def _connection_items(
        cls,
        nodes: List[NodeModel],
        edges: List[EdgeModel],
        concepts_by_node: Dict[str, List[ConceptResponse]],
        concept_names: Dict[str, str],
        parent_map: Dict[str, Optional[str]],
        nodes_by_id: Dict[str, NodeModel],
    ) -> List[Dict[str, Any]]:
        incident: Set[str] = set()
        for edge in edges:
            incident.add(edge.source_id)
            incident.add(edge.target_id)
        isolated = [
            node
            for node in nodes
            if node.id not in incident and (node.content or "").strip()
        ]
        usable_nodes = [node for node in nodes if (node.content or "").strip()]
        if not isolated or len(usable_nodes) < 2:
            return []

        contexts = {
            node.id: cls._build_node_context(node, concepts_by_node)
            for node in usable_nodes
        }

        def chat_root(node_id: str) -> str:
            seen: Set[str] = set()
            current = node_id
            while (
                current not in seen
                and parent_map.get(current)
                and parent_map.get(current) in nodes_by_id
            ):
                seen.add(current)
                parent = parent_map.get(current)
                assert parent is not None
                current = parent
            return current

        items: List[Dict[str, Any]] = []
        for source in isolated:
            if len(items) >= MAX_CONNECTIONS:
                break
            source_context = contexts[source.id]
            candidates = sorted(
                (node for node in usable_nodes if node.id != source.id),
                key=lambda node: (_aware(node.created_at), node.id),
            )
            best_node: Optional[NodeModel] = None
            best_key: Optional[Tuple[Any, ...]] = None
            best_values: Dict[str, Any] = {}
            for candidate in candidates:
                candidate_context = contexts[candidate.id]
                shared_concept_ids = sorted(
                    source_context["concept_ids"] & candidate_context["concept_ids"]
                )
                shared_domain_ids = sorted(
                    source_context["domain_ids"] & candidate_context["domain_ids"]
                )
                shared_domains = sorted(
                    source_context["domains"] & candidate_context["domains"]
                )
                cosine = _cosine(
                    source_context["embedding"], candidate_context["embedding"]
                )
                source_tokens = source_context["tokens"]
                candidate_tokens = candidate_context["tokens"]
                union = source_tokens | candidate_tokens
                lexical = (
                    len(source_tokens & candidate_tokens) / len(union) if union else 0.0
                )
                recency = _aware(candidate.created_at).timestamp()
                key = (
                    len(shared_concept_ids),
                    len(shared_domain_ids),
                    len(shared_domains),
                    cosine if cosine is not None else -2.0,
                    lexical,
                    recency,
                )
                if best_key is None or key > best_key:
                    best_key = key
                    best_node = candidate
                    best_values = {
                        "shared_concept_ids": shared_concept_ids,
                        "shared_domains": shared_domains,
                        "cosine": cosine,
                        "lexical": lexical,
                        "shared_terms": sorted(source_tokens & candidate_tokens)[:5],
                    }

            if best_node is None:
                continue
            shared_concept_names = [
                concept_names.get(concept_id, concept_id)
                for concept_id in best_values["shared_concept_ids"]
            ]
            shared_domains = best_values["shared_domains"]
            cosine = best_values["cosine"]
            lexical = best_values["lexical"]
            shared_terms = best_values["shared_terms"]
            source_title = _node_title(source)
            target_title = _node_title(best_node)
            if shared_concept_names:
                rationale = (
                    f"Shares concept(s) {', '.join(shared_concept_names[:3])} with "
                    f"'{target_title}'. Compare how both notes treat the same idea."
                )
            elif shared_domains:
                rationale = (
                    f"Both touch {', '.join(shared_domains)}; compare how "
                    f"'{source_title}' and '{target_title}' connect."
                )
            elif cosine is not None and cosine > 0:
                rationale = (
                    f"Semantically similar content (cosine {cosine:.2f}); consider "
                    f"linking '{source_title}' with '{target_title}'."
                )
            elif lexical > 0:
                rationale = (
                    f"Overlapping terms ({', '.join(shared_terms)}) suggest a link "
                    f"between '{source_title}' and '{target_title}'."
                )
            else:
                rationale = (
                    f"Most recent other note in this workspace; review whether "
                    f"'{target_title}' connects to '{source_title}'."
                )
            items.append(
                {
                    "item_type": "connection_suggestion",
                    "rationale": rationale,
                    "payload": {
                        "sourceNodeId": source.id,
                        "sourceChatId": chat_root(source.id),
                        "sourceTitle": source_title,
                        "sourcePreview": _node_preview(source),
                        "targetNodeId": best_node.id,
                        "targetChatId": chat_root(best_node.id),
                        "targetTitle": target_title,
                        "targetPreview": _node_preview(best_node),
                        "sharedConceptIds": best_values["shared_concept_ids"],
                        "sharedConcepts": shared_concept_names,
                        "sharedDomains": shared_domains,
                        "embeddingSimilarity": (
                            round(cosine, 4) if cosine is not None else None
                        ),
                        "lexicalOverlap": round(lexical, 4),
                        "suggestedRelation": "connection",
                    },
                }
            )
        return items

    @classmethod
    def _shallow_items(
        cls,
        concepts: List[ConceptResponse],
        now: datetime,
    ) -> List[Dict[str, Any]]:
        shallow: List[Tuple[int, float, str, str, Dict[str, Any], str]] = []
        for concept in concepts:
            metadata = concept.metadata if isinstance(concept.metadata, dict) else {}
            last_reviewed = concept.last_reviewed_at
            stale = False
            if last_reviewed is not None and concept.mastery_level in (
                "mastered",
                "quizzed",
                "explored",
            ):
                reviewed_aware = _aware(last_reviewed)
                stale = (now - reviewed_aware).days >= DEFAULT_STALENESS_DAYS
            reason: Optional[str] = None
            if stale:
                reason = "stale_review"
            elif concept.mastery_level in ("explored", "quizzed"):
                if concept.times_quizzed == 0:
                    reason = "never_quizzed"
                elif concept.confidence_score < 0.5:
                    reason = "low_confidence"
            if reason is None:
                continue

            matched = CuratorService.find_matching_domain_concept(concept.name)
            domain = metadata.get("domain")
            if not isinstance(domain, str) or not domain:
                domain = matched.domain if matched else None
            suggested_prompt = (
                f"Go deeper on {concept.name}: explain the key idea in your own words, "
                "work through one example, and take a quiz to check what still feels shaky."
            )
            if reason == "stale_review" and last_reviewed is not None:
                days = max(0, (now - _aware(last_reviewed)).days)
                rationale = (
                    f"Last review was {days} days ago; revisit this concept with a quiz "
                    "or teach-back to refresh retention."
                )
                priority = 0
            elif reason == "low_confidence":
                rationale = (
                    f"Confidence is {round(concept.confidence_score * 100)}%; deepen "
                    "understanding with a quiz or explanation."
                )
                priority = 1
            else:
                rationale = (
                    "Marked explored but not yet quizzed; test it to find remaining gaps."
                )
                priority = 2
            payload = {
                "conceptId": concept.id,
                "conceptName": concept.name,
                "domain": domain,
                "masteryLevel": concept.mastery_level,
                "confidenceScore": concept.confidence_score,
                "timesQuizzed": concept.times_quizzed,
                "timesCorrect": concept.times_correct,
                "lastReviewedAt": (
                    _aware(last_reviewed).isoformat() if last_reviewed is not None else None
                ),
                "nodeIds": list(concept.node_ids),
                "reason": reason,
                "suggestedPrompt": suggested_prompt,
            }
            shallow.append(
                (
                    priority,
                    float(concept.confidence_score),
                    concept.name.lower(),
                    concept.id,
                    payload,
                    rationale,
                )
            )
        shallow.sort(key=lambda entry: (entry[0], entry[1], entry[2], entry[3]))
        return [
            {
                "item_type": "shallow_exploration",
                "rationale": entry[5],
                "payload": entry[4],
            }
            for entry in shallow[:MAX_SHALLOW]
        ]

    @classmethod
    def _insight(
        cls,
        concepts: List[ConceptResponse],
    ) -> Optional[Dict[str, Any]]:
        known = sorted(
            [
                concept
                for concept in concepts
                if concept.mastery_level in ("explored", "quizzed", "mastered")
            ],
            key=lambda concept: (concept.name.lower(), concept.id),
        )
        if len(known) < 2:
            return None

        matches: Dict[str, Optional[DomainConcept]] = {}
        catalog = CuratorService.get_domain_graph()
        for concept in known:
            metadata = concept.metadata if isinstance(concept.metadata, dict) else {}
            domain_concept_id = metadata.get("domain_concept_id")
            matched = catalog.get(domain_concept_id) if isinstance(domain_concept_id, str) else None
            if matched is None:
                matched = CuratorService.find_matching_domain_concept(concept.name)
            matches[concept.id] = matched

        best: Optional[Tuple[ConceptResponse, ConceptResponse, str, Optional[DomainConcept], Optional[DomainConcept]]] = None
        best_score = -1
        for index_a in range(len(known)):
            for index_b in range(index_a + 1, len(known)):
                concept_a = known[index_a]
                concept_b = known[index_b]
                dc_a = matches.get(concept_a.id)
                dc_b = matches.get(concept_b.id)
                relation = "knowledge_map"
                score = 1
                ordered_a, ordered_b = concept_a, concept_b
                if dc_a and dc_b:
                    if dc_a.id in dc_b.prerequisites:
                        relation = "prerequisite"
                        score = 3
                    elif dc_b.id in dc_a.prerequisites:
                        relation = "prerequisite"
                        score = 3
                        ordered_a, ordered_b = concept_b, concept_a
                    elif dc_a.domain == dc_b.domain:
                        relation = "shared_domain"
                        score = 2
                if score > best_score:
                    best_score = score
                    best = (ordered_a, ordered_b, relation, dc_a, dc_b)
        if best is None:
            return None

        first, second, relation, dc_first, dc_second = best
        first_meta = first.metadata if isinstance(first.metadata, dict) else {}
        second_meta = second.metadata if isinstance(second.metadata, dict) else {}
        first_domain = (
            dc_first.domain if dc_first else (
                first_meta.get("domain") if isinstance(first_meta.get("domain"), str) else None
            )
        )
        second_domain = (
            dc_second.domain if dc_second else (
                second_meta.get("domain") if isinstance(second_meta.get("domain"), str) else None
            )
        )
        if relation == "prerequisite":
            rationale = (
                f"You have explored {first.name} and {second.name}. {first.name} is a "
                f"prerequisite for {second.name} in the domain catalog; connecting them "
                "can show how one idea supports the other."
            )
        elif relation == "shared_domain":
            rationale = (
                f"You have explored {first.name} and {second.name}, both in "
                f"{first_domain or 'the same domain'}. Compare where each applies and "
                "how they differ to connect them in your knowledge map."
            )
        else:
            rationale = (
                f"You have explored {first.name} and {second.name}. Look for one concrete "
                "example that uses both concepts to connect them in your knowledge map."
            )
        return {
            "concept_a": {
                "id": first.id,
                "name": first.name,
                "domain": first_domain,
            },
            "concept_b": {
                "id": second.id,
                "name": second.name,
                "domain": second_domain,
            },
            "relation": relation,
            "rationale": rationale,
        }

    @classmethod
    async def _derive_report_data(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: datetime,
    ) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
        try:
            gap_analysis = await CuratorService.analyze_workspace_gaps(db, workspace_id)
        except ValueError as exc:
            raise WeeklyReportNotFoundError(str(exc)) from exc
        mastery = await MasteryService.get_workspace_mastery_summary(db, workspace_id)
        nodes = list(
            (
                await db.execute(
                    select(NodeModel)
                    .where(NodeModel.workspace_id == workspace_id)
                    .order_by(NodeModel.created_at.asc(), NodeModel.id.asc())
                )
            ).scalars().all()
        )
        edges = list(
            (
                await db.execute(
                    select(EdgeModel).where(EdgeModel.workspace_id == workspace_id)
                )
            ).scalars().all()
        )
        concepts_by_node: Dict[str, List[ConceptResponse]] = {}
        concept_names: Dict[str, str] = {}
        for concept in mastery.concepts:
            concept_names[concept.id] = concept.name
            for node_id in concept.node_ids:
                concepts_by_node.setdefault(node_id, []).append(concept)
        nodes_by_id = {node.id: node for node in nodes}
        parent_map = {node.id: node.parent_id for node in nodes}

        gap_items = cls._gap_items(gap_analysis.gaps)
        connection_items = cls._connection_items(
            nodes=nodes,
            edges=edges,
            concepts_by_node=concepts_by_node,
            concept_names=concept_names,
            parent_map=parent_map,
            nodes_by_id=nodes_by_id,
        )
        shallow_items = cls._shallow_items(mastery.concepts, now)
        items = gap_items + connection_items + shallow_items
        insight = cls._insight(mastery.concepts)
        return items, insight

    @classmethod
    async def get_weekly_report(
        cls,
        db: AsyncSession,
        workspace_id: str,
        now: Optional[datetime] = None,
    ) -> WeeklyKnowledgeReportResponse:
        workspace_exists = await db.scalar(
            select(Workspace.id).where(Workspace.id == workspace_id)
        )
        if not workspace_exists:
            raise WeeklyReportNotFoundError(f"Workspace '{workspace_id}' not found")

        reference_now = _aware(now or _utc_now())
        week_start = cls.current_week_start(reference_now)
        existing = await cls._find_report(db, workspace_id, week_start)
        if existing is not None:
            return await cls._report_response(db, existing)

        items_data, insight_data = await cls._derive_report_data(
            db, workspace_id, reference_now
        )
        report_row = WeeklyKnowledgeReportModel(
            workspace_id=workspace_id,
            week_start=week_start,
            generated_at=reference_now,
            insight=insight_data,
        )
        db.add(report_row)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raced = await cls._find_report(db, workspace_id, week_start)
            if raced is not None:
                return await cls._report_response(db, raced)
            raise

        for position, item_data in enumerate(items_data):
            db.add(
                WeeklyKnowledgeReportItemModel(
                    report_id=report_row.id,
                    item_type=item_data["item_type"],
                    position=position,
                    status="open",
                    payload=item_data["payload"],
                    rationale=item_data["rationale"],
                )
            )
        await db.flush()
        logger.info(
            "Weekly knowledge report generated",
            workspace_id=workspace_id,
            report_id=report_row.id,
            week_start=week_start.isoformat(),
            item_count=len(items_data),
            has_insight=insight_data is not None,
        )
        return await cls._report_response(db, report_row)

    @classmethod
    async def dismiss_report(
        cls,
        db: AsyncSession,
        workspace_id: str,
        report_id: str,
        now: Optional[datetime] = None,
    ) -> WeeklyKnowledgeReportResponse:
        report_row = await cls._require_report(
            db, workspace_id, report_id, lock=True
        )
        if report_row.dismissed_at is None:
            report_row.dismissed_at = _aware(now or _utc_now())
            await db.flush()
        return await cls._report_response(db, report_row)

    @classmethod
    async def _perform_action(
        cls,
        db: AsyncSession,
        workspace_id: str,
        report_row: Any,
        item_row: Any,
        action: WeeklyReportAction,
    ) -> Dict[str, Any]:
        payload = dict(item_row.payload or {})
        if action == "adopt_gap":
            gap_id = payload.get("gapId")
            if not isinstance(gap_id, str) or not gap_id:
                raise WeeklyReportValidationError("Gap item is missing a gap identifier")
            try:
                concept = await CuratorService.adopt_gap_concept(
                    db, workspace_id=workspace_id, gap_id=gap_id
                )
            except ValueError as exc:
                raise WeeklyReportValidationError(str(exc)) from exc
            return {
                "type": "concept",
                "conceptId": concept.id,
                "conceptName": concept.name,
            }

        if action == "create_link":
            source_id = payload.get("sourceNodeId")
            target_id = payload.get("targetNodeId")
            if (
                not isinstance(source_id, str)
                or not isinstance(target_id, str)
                or not source_id
                or not target_id
                or source_id == target_id
            ):
                raise WeeklyReportValidationError(
                    "Connection suggestion is missing valid node identifiers"
                )
            node_rows = list(
                (
                    await db.execute(
                        select(NodeModel).where(
                            NodeModel.id.in_([source_id, target_id]),
                            NodeModel.workspace_id == workspace_id,
                        )
                    )
                ).scalars().all()
            )
            if {node.id for node in node_rows} != {source_id, target_id}:
                raise WeeklyReportValidationError(
                    "Connection nodes were not found in this workspace"
                )
            existing_edge = (
                await db.execute(
                    select(EdgeModel).where(
                        EdgeModel.workspace_id == workspace_id,
                        EdgeModel.relation_type == "connection",
                        or_(
                            and_(
                                EdgeModel.source_id == source_id,
                                EdgeModel.target_id == target_id,
                            ),
                            and_(
                                EdgeModel.source_id == target_id,
                                EdgeModel.target_id == source_id,
                            ),
                        ),
                    )
                )
            ).scalars().first()
            if existing_edge is None:
                existing_edge = EdgeModel(
                    id=f"edge_conn_{uuid.uuid4().hex[:12]}",
                    workspace_id=workspace_id,
                    source_id=source_id,
                    target_id=target_id,
                    relation_type="connection",
                    highlighted_context=(item_row.rationale or "")[:500] or None,
                )
                db.add(existing_edge)
                await db.flush()
            return {
                "type": "edge",
                "edgeId": existing_edge.id,
                "sourceNodeId": existing_edge.source_id,
                "targetNodeId": existing_edge.target_id,
            }

        # explore
        concept_id = payload.get("conceptId")
        if not isinstance(concept_id, str) or not concept_id:
            raise WeeklyReportValidationError(
                "Shallow exploration item is missing a concept identifier"
            )
        concept = (
            await db.execute(
                select(ConceptModel).where(
                    ConceptModel.id == concept_id,
                    ConceptModel.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if concept is None:
            raise WeeklyReportValidationError(
                "Concept was not found in this workspace"
            )
        linked_node = (
            await db.execute(
                select(NodeModel)
                .join(node_concepts, NodeModel.id == node_concepts.c.node_id)
                .where(
                    node_concepts.c.concept_id == concept.id,
                    NodeModel.workspace_id == workspace_id,
                )
                .order_by(NodeModel.created_at.asc(), NodeModel.id.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if linked_node is not None:
            chat_id = linked_node.id
            seen: Set[str] = set()
            current: Optional[str] = linked_node.parent_id
            while current and current not in seen:
                seen.add(current)
                parent = await db.get(NodeModel, current)
                if parent is None or parent.workspace_id != workspace_id:
                    break
                chat_id = parent.id
                current = parent.parent_id
            return {
                "type": "node",
                "nodeId": linked_node.id,
                "chatId": chat_id,
                "created": False,
            }

        suggested_prompt = payload.get("suggestedPrompt")
        if not isinstance(suggested_prompt, str) or not suggested_prompt.strip():
            suggested_prompt = (
                f"Go deeper on {concept.name}: explain the key idea in your own words, "
                "work through one example, and take a quiz to check what still feels shaky."
            )
        node_response = await WorkspaceService.add_node_and_edge(
            db,
            workspace_id,
            NodeCreate(
                role="user",
                content=suggested_prompt.strip(),
                metadata={
                    "source": "weekly_knowledge_report",
                    "reportId": report_row.id,
                    "itemId": item_row.id,
                    "conceptId": concept.id,
                    "conceptName": concept.name,
                },
            ),
        )
        await MasteryService.link_node_concepts(
            db, node_id=node_response.id, concept_ids=[concept.id]
        )
        return {
            "type": "node",
            "nodeId": node_response.id,
            "chatId": node_response.id,
            "created": True,
        }

    @classmethod
    async def apply_item_action(
        cls,
        db: AsyncSession,
        workspace_id: str,
        report_id: str,
        item_id: str,
        action: WeeklyReportAction,
    ) -> WeeklyReportActionResponse:
        report_row = await cls._require_report(
            db, workspace_id, report_id, lock=True
        )
        item_row = (
            await db.execute(
                select(WeeklyKnowledgeReportItemModel)
                .where(
                    WeeklyKnowledgeReportItemModel.id == item_id,
                    WeeklyKnowledgeReportItemModel.report_id == report_row.id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item_row is None:
            raise WeeklyReportNotFoundError(
                f"Report item '{item_id}' not found in report '{report_id}'"
            )
        expected_type = ACTION_ITEM_TYPE[action]
        if item_row.item_type != expected_type:
            raise WeeklyReportValidationError(
                f"Action '{action}' cannot be applied to a {item_row.item_type} item"
            )
        desired_status = ACTION_STATUS[action]
        if item_row.status != "open":
            if item_row.status == desired_status and item_row.action_result:
                return WeeklyReportActionResponse(
                    item=cls._item_response(item_row),
                    result=dict(item_row.action_result),
                )
            raise WeeklyReportConflictError(
                "This report item was already resolved with a different action"
            )

        result = await cls._perform_action(
            db, workspace_id, report_row, item_row, action
        )
        item_row.status = desired_status
        item_row.acted_at = _utc_now()
        item_row.action_result = result
        await db.flush()
        await db.refresh(item_row)
        logger.info(
            "Weekly report item action applied",
            workspace_id=workspace_id,
            report_id=report_id,
            item_id=item_id,
            action=action,
            status=desired_status,
        )
        return WeeklyReportActionResponse(
            item=cls._item_response(item_row),
            result=dict(result),
        )
