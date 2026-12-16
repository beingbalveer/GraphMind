"""Prerequisite gates and the advisory concept prerequisite validator.

Gate state is always derived on read from the active revision's prerequisite
relations plus persisted evidence (completion, correct practice checks, explicit
self-assessment, and workspace concept mastery). No unlock table is persisted.
"""

import re
from dataclasses import dataclass
from typing import Literal

import structlog
from fastapi import HTTPException
from models.roadmap import (
    KnowledgeCheck,
    Roadmap,
    TopicProgress,
    TopicSelfAssessment,
    utc_now,
)
from models.workspace import ConceptModel
from schemas.curriculum import (
    CurriculumCandidate,
    CurriculumItemData,
    PrerequisiteRef,
    PrerequisiteValidationRequest,
    PrerequisiteValidationResult,
    TopicGateState,
    TopicSelfAssessmentData,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger()

MAX_VALIDATION_TOPICS = 5
MAX_MISSING_PREREQUISITES = 10
MAX_PROMPT_MATCH_TOKENS = 40
_STOPWORDS = {
    "a",
    "an",
    "and",
    "or",
    "the",
    "of",
    "to",
    "in",
    "on",
    "for",
    "with",
    "your",
    "my",
    "about",
    "how",
    "what",
    "why",
}


@dataclass
class PrerequisiteEvidence:
    completed_topics: set[str]
    correct_checks: set[str]
    ready_assessments: set[str]
    mastered_concepts: set[str]


def normalize_title(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def join_titles(titles: list[str]) -> str:
    if not titles:
        return ""
    if len(titles) == 1:
        return titles[0]
    if len(titles) == 2:
        return f"{titles[0]} and {titles[1]}"
    return ", ".join(titles[:-1]) + f", and {titles[-1]}"


def format_prerequisite_message(topic_title: str, missing_titles: list[str]) -> str:
    if not missing_titles:
        return ""
    return f"To fully understand {topic_title}, explore {join_titles(missing_titles)} first."


class PrerequisiteService:
    """Evaluates prerequisite gates and validates topic/chat prerequisite readiness."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def load_evidence(
        self, roadmap_id: str, workspace_id: str, owner_id: str
    ) -> PrerequisiteEvidence:
        completed = set(
            (
                await self.session.scalars(
                    select(TopicProgress.topic_id).where(
                        TopicProgress.roadmap_id == roadmap_id,
                        TopicProgress.owner_id == owner_id,
                        TopicProgress.status == "completed",
                    )
                )
            ).all()
        )
        checks = (
            await self.session.execute(
                select(KnowledgeCheck.topic_id, KnowledgeCheck.result).where(
                    KnowledgeCheck.roadmap_id == roadmap_id,
                    KnowledgeCheck.owner_id == owner_id,
                )
            )
        ).all()
        correct_checks = {
            topic_id
            for topic_id, result in checks
            if isinstance(result, dict) and result.get("correct") is True
        }
        ready_assessments = set(
            (
                await self.session.scalars(
                    select(TopicSelfAssessment.topic_id).where(
                        TopicSelfAssessment.roadmap_id == roadmap_id,
                        TopicSelfAssessment.owner_id == owner_id,
                        TopicSelfAssessment.status == "ready",
                    )
                )
            ).all()
        )
        concepts = (
            await self.session.execute(
                select(
                    ConceptModel.name,
                    ConceptModel.mastery_level,
                    ConceptModel.confidence_score,
                ).where(ConceptModel.workspace_id == workspace_id)
            )
        ).all()
        mastered_concepts = {
            normalize_title(name)
            for name, level, confidence in concepts
            if name
            and (
                level in ("mastered", "quizzed")
                or (confidence is not None and float(confidence) >= 0.8)
            )
        }
        return PrerequisiteEvidence(
            completed_topics=completed,
            correct_checks=correct_checks,
            ready_assessments=ready_assessments,
            mastered_concepts=mastered_concepts,
        )

    @staticmethod
    def _satisfied(
        topic_id: str, title: str, evidence: PrerequisiteEvidence
    ) -> bool:
        normalized = normalize_title(title)
        return (
            topic_id in evidence.completed_topics
            or topic_id in evidence.correct_checks
            or topic_id in evidence.ready_assessments
            or (bool(normalized) and normalized in evidence.mastered_concepts)
        )

    @classmethod
    def build_gates(
        cls, candidate: CurriculumCandidate, evidence: PrerequisiteEvidence
    ) -> dict[str, TopicGateState]:
        items_by_id = {item.id: item for item in candidate.items}
        prerequisites_by_target: dict[str, list[str]] = {}
        for relation in candidate.relations:
            if relation.kind == "prerequisite":
                prerequisites_by_target.setdefault(relation.target_id, []).append(
                    relation.source_id
                )
        gates: dict[str, TopicGateState] = {}
        for item in candidate.items:
            if item.kind != "topic" or item.participation != "active":
                continue
            direct: list[PrerequisiteRef] = []
            for prerequisite_id in prerequisites_by_target.get(item.id, []):
                prerequisite = items_by_id.get(prerequisite_id)
                if (
                    prerequisite is None
                    or prerequisite.kind != "topic"
                    or prerequisite.participation != "active"
                ):
                    # Archived/removed prerequisites must not crash or show dead actions.
                    continue
                direct.append(
                    PrerequisiteRef(topic_id=prerequisite.id, title=prerequisite.title)
                )
            missing = [
                prerequisite
                for prerequisite in direct
                if not cls._satisfied(
                    prerequisite.topic_id, prerequisite.title, evidence
                )
            ]
            gates[item.id] = TopicGateState(
                topic_id=item.id,
                locked=bool(missing),
                prerequisites=direct,
                missing_prerequisites=missing,
            )
        return gates

    async def evaluate_gates(
        self,
        roadmap_id: str,
        workspace_id: str,
        owner_id: str,
        candidate: CurriculumCandidate,
    ) -> dict[str, TopicGateState]:
        evidence = await self.load_evidence(roadmap_id, workspace_id, owner_id)
        return self.build_gates(candidate, evidence)

    async def set_self_assessment(
        self,
        workspace_id: str,
        topic_id: str,
        owner_id: str,
        status: Literal["ready", "needs_practice"],
    ) -> TopicSelfAssessmentData:
        from services.roadmap.curriculum_repository import CurriculumRepository
        from services.roadmap.progress import ProgressService

        await ProgressService(self.session).authorize(workspace_id, owner_id, write=True)
        roadmap = await self.session.scalar(
            select(Roadmap).where(Roadmap.workspace_id == workspace_id).with_for_update()
        )
        if roadmap is None:
            raise HTTPException(404, "Roadmap not found")
        try:
            brief = await CurriculumRepository(self.session, owner_id).read_brief(
                workspace_id, topic_id
            )
        except ValueError:
            raise HTTPException(404, "Topic not found") from None
        if brief.item.participation != "active":
            raise HTTPException(409, "This topic is archived and cannot be self-assessed.")
        row = await self.session.get(TopicSelfAssessment, (roadmap.id, topic_id, owner_id))
        now = utc_now()
        if row is None:
            row = TopicSelfAssessment(
                roadmap_id=roadmap.id,
                topic_id=topic_id,
                owner_id=owner_id,
                status=status,
                created_at=now,
                updated_at=now,
            )
            self.session.add(row)
        else:
            row.status = status
            row.updated_at = now
        await self.session.flush()
        logger.info(
            "topic_self_assessment_saved",
            roadmap_id=roadmap.id,
            topic_id=topic_id,
            status=status,
        )
        return TopicSelfAssessmentData.model_validate(
            {
                "topic_id": row.topic_id,
                "status": row.status,
                "updated_at": row.updated_at,
            }
        )

    @staticmethod
    def _prompt_matches(topic: CurriculumItemData, prompt: str, tokens: set[str]) -> bool:
        normalized_title = normalize_title(topic.title)
        if not normalized_title:
            return False
        padded_prompt = f" {prompt} "
        if f" {normalized_title} " in padded_prompt:
            return True
        title_tokens = [
            token for token in normalized_title.split() if token and token not in _STOPWORDS
        ]
        if not title_tokens:
            title_tokens = normalized_title.split()
        return all(token in tokens for token in title_tokens)

    async def validate(
        self,
        workspace_id: str,
        owner_id: str,
        request: PrerequisiteValidationRequest,
    ) -> PrerequisiteValidationResult:
        from services.roadmap.curriculum_repository import CurriculumRepository
        from services.roadmap.progress import ProgressService

        await ProgressService(self.session).authorize(workspace_id, owner_id, write=False)
        roadmap = await self.session.scalar(
            select(Roadmap).where(Roadmap.workspace_id == workspace_id)
        )
        if roadmap is None:
            raise HTTPException(404, "Roadmap not found")
        view = await CurriculumRepository(self.session, owner_id).read(workspace_id)
        if view is None:
            raise HTTPException(404, "Roadmap not found")
        active_topics = [
            item
            for item in view.candidate.items
            if item.kind == "topic" and item.participation == "active"
        ]
        active_by_id = {item.id: item for item in active_topics}

        explicit_ids: list[str] = []
        if request.topic_id:
            explicit_ids.append(request.topic_id)
        for topic_id in request.topic_ids:
            if topic_id not in explicit_ids:
                explicit_ids.append(topic_id)
        if any(topic_id not in active_by_id for topic_id in explicit_ids):
            raise HTTPException(404, "Topic not found")

        explicit_set = set(explicit_ids)
        matched_ids: list[str] = [
            topic.id for topic in active_topics if topic.id in explicit_set
        ]
        if request.prompt:
            normalized_prompt = normalize_title(request.prompt)
            prompt_tokens = set(normalized_prompt.split()[:MAX_PROMPT_MATCH_TOKENS])
            for topic in active_topics:
                if len(matched_ids) >= MAX_VALIDATION_TOPICS:
                    break
                if topic.id in matched_ids:
                    continue
                if self._prompt_matches(topic, normalized_prompt, prompt_tokens):
                    matched_ids.append(topic.id)
        matched_ids = matched_ids[:MAX_VALIDATION_TOPICS]
        if not matched_ids:
            return PrerequisiteValidationResult()

        missing: list[PrerequisiteRef] = []
        seen_missing: set[str] = set()
        clauses: list[str] = []
        for topic_id in matched_ids:
            gate = view.gates.get(topic_id)
            if gate is None or not gate.missing_prerequisites:
                continue
            topic = active_by_id[topic_id]
            missing_titles: list[str] = []
            for prerequisite in gate.missing_prerequisites:
                missing_titles.append(prerequisite.title)
                if (
                    prerequisite.topic_id not in seen_missing
                    and len(missing) < MAX_MISSING_PREREQUISITES
                ):
                    seen_missing.add(prerequisite.topic_id)
                    missing.append(prerequisite)
            clauses.append(
                format_prerequisite_message(topic.title, missing_titles)
            )
        if not missing:
            return PrerequisiteValidationResult(
                needs_attention=False,
                message="",
                topic_ids=matched_ids,
                missing_prerequisites=[],
            )
        return PrerequisiteValidationResult(
            needs_attention=True,
            message=" ".join(clauses)[:1000],
            topic_ids=matched_ids,
            missing_prerequisites=missing,
        )
